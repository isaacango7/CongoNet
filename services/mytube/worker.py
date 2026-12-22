"""One local encoder, durable queue, bounded memory and network-disabled demuxing."""
import atexit
import fcntl
import os
import re
import subprocess
import threading
import time
import imageio_ffmpeg
from . import store as t
from services.platform import store as s

ACTIVE = None
STOP = threading.Event()
MAX_DURATION = 7200


def shutdown():
    STOP.set()
    process = ACTIVE
    if process and process.poll() is None:
        process.terminate()
        try:process.wait(timeout=5)
        except subprocess.TimeoutExpired:process.kill()


atexit.register(shutdown)


def ffmpeg(arguments, progress_path, log_path, timeout=3600, on_progress=None):
    global ACTIVE
    executable=os.environ.get('MYTUBE_FFMPEG') or imageio_ffmpeg.get_ffmpeg_exe()
    with progress_path.open('wb') as out,log_path.open('wb') as error:
        ACTIVE=subprocess.Popen([executable,'-nostdin','-hide_banner','-loglevel','error','-y']+arguments,stdin=subprocess.DEVNULL,stdout=out,stderr=error)
        try:
            deadline=time.monotonic()+timeout
            last_activity=time.monotonic();previous_size=0
            while ACTIVE.poll() is None:
                size=progress_path.stat().st_size
                if size!=previous_size:
                    last_activity=time.monotonic();previous_size=size
                    if on_progress:
                        with progress_path.open('rb') as report:
                            report.seek(max(0,size-8192));content=report.read().decode(errors='replace')
                        times=re.findall(r'out_time_us=(\d+)',content)
                        if times:on_progress(int(times[-1])/1_000_000)
                if time.monotonic()>deadline or time.monotonic()-last_activity>180:
                    raise TimeoutError('Le convertisseur ne répond plus')
                time.sleep(.5)
            code=ACTIVE.returncode
            if code:raise ValueError('Conversion impossible')
        except BaseException:
            ACTIVE.kill();ACTIVE.wait()
            raise
        finally:ACTIVE=None


def process_one():
    with s.db(True) as db:
        row=db.execute("SELECT * FROM tube_videos WHERE status='queued' ORDER BY created_at LIMIT 1").fetchone()
        if not row:return False
        video=dict(row);token=s.uid()
        db.execute("UPDATE tube_videos SET status='processing',processing_progress=0,processing_token=?,error='',updated_at=? WHERE id=?",(token,s.now(),video['id']))
    identifier=video['id'];temporary=t.video_path(identifier,'.'+token+'.mp4');thumb=t.video_path(identifier,'.'+token+'.jpg')
    progress=t.video_path(identifier,'.'+token+'.progress');log=t.video_path(identifier,'.'+token+'.log')
    try:
        with t.video_lock(identifier):
            source=t.video_path(identifier,'.source')
            if not source.exists():raise ValueError('Source absente')
            executable=os.environ.get('MYTUBE_FFMPEG') or imageio_ffmpeg.get_ffmpeg_exe()
            probe=subprocess.run([executable,'-nostdin','-hide_banner','-protocol_whitelist','file,pipe','-format_whitelist','mov,matroska,webm','-i',str(source)],capture_output=True,timeout=30)
            duration_match=re.search(r'Duration: (\d+):(\d+):(\d+(?:\.\d+)?)',probe.stderr.decode(errors='replace'))
            expected=(int(duration_match[1])*3600+int(duration_match[2])*60+float(duration_match[3])) if duration_match else 0
            if expected>MAX_DURATION+.5:raise ValueError('Durée hors limites')
            if video.get('kind')=='short' and expected>60.5:raise ValueError('Un Short dure au maximum 60 secondes')
            last_percent=-1
            def update_progress(seconds):
                nonlocal last_percent
                percent=min(95,int(seconds/expected*95)) if expected else 0
                if percent!=last_percent:
                    with s.db(True) as db:db.execute("UPDATE tube_videos SET processing_progress=?,updated_at=? WHERE id=? AND processing_token=?",(percent,s.now(),identifier,token))
                    last_percent=percent
            # Restrict demuxers and protocols: uploaded playlists cannot fetch URLs or arbitrary files.
            ffmpeg(['-threads','2','-filter_threads','1','-protocol_whitelist','file,pipe','-format_whitelist','mov,matroska,webm','-i',str(source),
                '-map','0:v:0','-map','0:a:0?','-t',str(MAX_DURATION+1),
                '-vf',"scale=w='trunc(min(1920,iw)/2)*2':h=-2,format=yuv420p",'-c:v','libx264','-preset','veryfast','-crf','23',
                '-threads','2','-c:a','aac','-b:a','128k','-movflags','+faststart','-progress','pipe:1','-stats_period','2',str(temporary)],progress,log,on_progress=update_progress)
            with progress.open('rb') as report:
                report.seek(max(0,progress.stat().st_size-8192));content=report.read().decode(errors='replace')
            times=re.findall(r'out_time_us=(\d+)',content)
            duration=max(.04,int(times[-1])/1_000_000) if times else 0
            if not duration or duration>MAX_DURATION:raise ValueError('Durée hors limites')
            if video.get('kind')=='short' and duration>60:raise ValueError('Un Short dure au maximum 60 secondes')
            ffmpeg(['-i',str(temporary),'-ss',str(min(2,duration/3)),'-frames:v','1','-vf','scale=640:-2','-q:v','3',str(thumb)],progress,log,timeout=120)
            if not thumb.exists() or not temporary.exists() or temporary.stat().st_size==0:raise ValueError('Média incomplet')
            with s.db(True) as db:
                current=db.execute('SELECT status,processing_token FROM tube_videos WHERE id=?',(identifier,)).fetchone()
                if not current or current['status']!='processing' or current['processing_token']!=token:return True
                temporary.replace(t.video_path(identifier,'.mp4'));thumb.replace(t.video_path(identifier,'.jpg'))
                db.execute("UPDATE tube_videos SET status='ready',processing_progress=100,media_bytes=?,duration=?,version=version+1,updated_at=? WHERE id=?",(t.video_path(identifier,'.mp4').stat().st_size,duration,s.now(),identifier))
                s.audit(db,video['user_id'],'mytube.video.ready',detail=identifier)
            source.unlink(missing_ok=True)
    except s.Problem:
        with s.db(True) as db:db.execute("UPDATE tube_videos SET status='queued' WHERE id=? AND processing_token=? AND status='processing'",(identifier,token))
    except Exception:
        with s.db(True) as db:
            db.execute("UPDATE tube_videos SET status='failed',error=?,updated_at=? WHERE id=? AND processing_token=? AND status='processing'",('La vidéo ne peut pas être convertie. Vérifiez le fichier (MP4/MOV/WebM/MKV, 2 heures maximum), puis envoyez une nouvelle copie.',s.now(),identifier,token))
            s.audit(db,video['user_id'],'mytube.video.failed',detail=identifier)
    finally:
        for path in (temporary,thumb,progress,log):path.unlink(missing_ok=True)
    return True


def run():
    with (t.media_dir()/'encoder.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return
        with s.db(True) as db:
            db.execute("UPDATE tube_videos SET status='queued',processing_progress=0,processing_token=NULL WHERE status='processing'")
            rows=db.execute("SELECT id,expected_bytes FROM tube_videos WHERE status='uploading'").fetchall()
            for row in rows:
                source=t.video_path(row['id'],'.source')
                if source.exists() and source.stat().st_size==row['expected_bytes']:
                    db.execute("UPDATE tube_videos SET status='queued',received_bytes=expected_bytes WHERE id=?",(row['id'],))
            db.execute('DELETE FROM tube_views WHERE day<?',(s.now()//86400-30,))
        while not STOP.is_set():
            try:worked=process_one()
            except Exception:
                print('{"service":"mytube","event":"encoder.retry"}');worked=False
            STOP.wait(.2 if worked else 2)


def start_worker():
    thread=threading.Thread(target=run,name='mytube-encoder',daemon=True)
    thread.start()
    return thread
