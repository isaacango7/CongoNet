"""Contact-scoped publications; bounded media are normalized before publication."""
import hashlib
import subprocess
import tempfile
import threading
from pathlib import Path
from services.platform import store as s
from . import store as f

ENCODERS = threading.BoundedSemaphore(1)
MAX_POST = 32 * 1024 * 1024
USER_QUOTA = 256 * 1024 * 1024
TOTAL_QUOTA = 4 * 1024 * 1024 * 1024


def allowed(c, user, author):
    return user == author or (f.contacts(c, user, author) and not f.blocked(c, user, author)
        and f.preferences(c, author)['status_visibility'] != 'nobody')


def post_for(c, user, pid):
    row = c.execute('SELECT * FROM congochat_posts WHERE id=?', (pid,)).fetchone()
    if not row or not allowed(c, user, row['user_id']):
        raise s.Problem('Publication inaccessible.', 404)
    return row


def public(c, user, row):
    value = dict(row)
    value.pop('media_path'); value.pop('thumb_path')
    value['user'] = f.profile(c, row['user_id'], user)
    value['likes'] = c.execute('SELECT count(*) FROM congochat_post_likes WHERE post_id=?', (row['id'],)).fetchone()[0]
    value['liked'] = bool(c.execute('SELECT 1 FROM congochat_post_likes WHERE post_id=? AND user_id=?', (row['id'], user)).fetchone())
    value['comments'] = c.execute('SELECT count(*) FROM congochat_post_comments WHERE post_id=?', (row['id'],)).fetchone()[0]
    return value


def feed(user, before='', videos=False):
    with s.db() as c:
        args=[]; where="kind='video'" if videos else '1=1'
        if before:
            pivot=c.execute('SELECT created_at,id FROM congochat_posts WHERE id=?',(before,)).fetchone()
            if not pivot: raise s.Problem('Page expirée, actualisez le fil.',409)
            where+=' AND (created_at,id)<(?,?)';args.extend(pivot)
        # Filter visibility in SQL so a page cannot be exhausted by hidden authors.
        where+=''' AND (user_id=? OR (EXISTS(SELECT 1 FROM congochat_members a JOIN congochat_members b ON a.thread_id=b.thread_id WHERE a.user_id=? AND b.user_id=congochat_posts.user_id)
          AND NOT EXISTS(SELECT 1 FROM congochat_blocks WHERE (user_id=? AND blocked_id=congochat_posts.user_id) OR (blocked_id=? AND user_id=congochat_posts.user_id))
          AND NOT EXISTS(SELECT 1 FROM congochat_profiles WHERE user_id=congochat_posts.user_id AND status_visibility='nobody')))'''
        args.extend([user]*4)
        rows=c.execute('SELECT * FROM congochat_posts WHERE '+where+' ORDER BY created_at DESC,id DESC LIMIT 21',args).fetchall()
        return {'posts':[public(c,user,r) for r in rows[:20]],'next':rows[19]['id'] if len(rows)>20 else ''}


def transcode(payload, mime, folder):
    import imageio_ffmpeg
    exe=imageio_ffmpeg.get_ffmpeg_exe();source=folder/'source';source.write_bytes(payload)
    image=mime.startswith('image/');out=folder/('media.jpg' if image else 'media.mp4');thumb=folder/'thumb.jpg'
    # Never auto-detect an uploaded playlist: it could reference other local media.
    codec={'image/jpeg':'mjpeg','image/png':'png','image/webp':'webp'}.get(mime)
    input_args=(['-f','image2pipe','-c:v',codec] if codec else
                ['-f','matroska'] if mime=='video/webm' else
                ['-f','mov','-enable_drefs','0','-use_absolute_path','0'])
    base=[exe,'-nostdin','-hide_banner','-loglevel','error','-y','-threads','2','-filter_threads','1','-protocol_whitelist','file,pipe']+input_args+['-i',str(source)]
    if image:
        args=['-frames:v','1','-vf',"scale=w='min(1600,iw)':h='min(1600,ih)':force_original_aspect_ratio=decrease",'-q:v','4','-map_metadata','-1',str(out)]
    else:
        args=['-t','181','-map','0:v:0','-map','0:a:0?','-vf',"scale=w='min(720,iw)':h='min(720,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2,fps=24",'-c:v','libx264','-threads','2','-preset','veryfast','-crf','28','-maxrate','1200k','-bufsize','2400k','-pix_fmt','yuv420p','-c:a','aac','-b:a','64k','-movflags','+faststart','-map_metadata','-1',str(out)]
    try:
        subprocess.run(base+args,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=240)
        if not out.is_file() or not 0<out.stat().st_size<=MAX_POST: raise s.Problem('Média compressé trop volumineux.',413)
        # Do not silently truncate long videos: inspect the input duration.
        if not image:
            probe=subprocess.run([exe,'-nostdin','-hide_banner','-protocol_whitelist','file,pipe']+input_args+['-i',str(source)],capture_output=True,timeout=15)
            import re
            match=re.search(rb'Duration: (\d+):(\d+):(\d+(?:\.\d+)?)',probe.stderr)
            if not match or int(match[1])*3600+int(match[2])*60+float(match[3])>180.5:
                raise s.Problem('Vidéos limitées à 3 minutes. Raccourcissez la vidéo avant publication.')
        subprocess.run([exe,'-nostdin','-loglevel','error','-y','-threads','2','-filter_threads','1','-i',str(out),'-frames:v','1','-vf','scale=360:-2','-q:v','5',str(thumb)],check=True,capture_output=True,timeout=30)
    except (subprocess.SubprocessError,OSError):
        raise s.Problem('Média illisible ou compression impossible. Essayez un autre fichier.',422)
    return out,thumb,'image' if image else 'video'


def publish(user, client, body, payload=b'', mime=''):
    if not isinstance(client,str) or not 8<=len(client)<=100: raise s.Problem('Identifiant invalide.')
    if not isinstance(body,str) or len(body)>4000 or (not body.strip() and not payload): raise s.Problem('Texte ou média requis (4 000 caractères maximum).')
    if len(payload)>f.MAX_MEDIA: raise s.Problem('Fichier source limité à 64 Mo.',413)
    if payload and mime not in ('image/jpeg','image/png','image/webp','image/heic','image/heif','video/mp4','video/webm','video/quicktime','video/3gpp'): raise s.Problem('Photo ou vidéo requise.',415)
    with s.db() as c:
        old=c.execute('SELECT * FROM congochat_posts WHERE user_id=? AND client_id=?',(user,client)).fetchone()
        if old: return {'post':public(c,user,old)}
    if payload and not ENCODERS.acquire(False): raise s.Problem('Compression occupée, envoi conservé en attente.',503)
    final=[]
    try:
        with tempfile.TemporaryDirectory(prefix='post-',dir=f.media_root()) as tmp:
            out=thumb=None;kind='text'
            if payload: out,thumb,kind=transcode(payload,mime,Path(tmp))
            size=(out.stat().st_size+thumb.stat().st_size) if out else 0
            with s.db(True) as c:
                old=c.execute('SELECT * FROM congochat_posts WHERE user_id=? AND client_id=?',(user,client)).fetchone()
                if old: return {'post':public(c,user,old)}
                total=c.execute('SELECT COALESCE(SUM(media_size),0) FROM congochat_posts').fetchone()[0]
                own=c.execute('SELECT COALESCE(SUM(media_size),0) FROM congochat_posts WHERE user_id=?',(user,)).fetchone()[0]
                count=c.execute('SELECT count(*) FROM congochat_posts WHERE user_id=?',(user,)).fetchone()[0]
                if own+size>USER_QUOTA or total+size>TOTAL_QUOTA or count>=1000: raise s.Problem('Quota de publications atteint. Supprimez d’anciennes publications.',413)
                pid=s.uid();media_path=thumb_path=sha=''
                if out:
                    media=f.media_root()/('post-'+pid+out.suffix);thumbnail=f.media_root()/('post-'+pid+'-thumb.jpg')
                    sha=hashlib.sha256(out.read_bytes()).hexdigest();out.replace(media);final.append(media);thumb.replace(thumbnail);final.append(thumbnail)
                    for p in final:p.chmod(0o600)
                    media_path=str(media);thumb_path=str(thumbnail)
                c.execute('INSERT INTO congochat_posts VALUES (?,?,?,?,?,?,?,?,?,?)',(pid,user,client,body.strip(),kind,media_path,thumb_path,size,sha,s.now()))
                result={'post':public(c,user,c.execute('SELECT * FROM congochat_posts WHERE id=?',(pid,)).fetchone())}
            final=[]
            return result
    finally:
        for path in final:path.unlink(missing_ok=True)
        if payload: ENCODERS.release()


def action(user,path,data):
    if path=='post-create': return publish(user,s.text(data,'client_id',8,100),s.text(data,'body',1,4000))
    with s.db(True) as c:
        pid=s.text(data,'post_id');row=post_for(c,user,pid)
        if path=='post-like':
            if not isinstance(data.get('liked'),bool): raise s.Problem('Action invalide.')
            if data['liked']:c.execute('INSERT OR IGNORE INTO congochat_post_likes VALUES (?,?)',(pid,user))
            else:c.execute('DELETE FROM congochat_post_likes WHERE post_id=? AND user_id=?',(pid,user))
        elif path=='post-comment':
            client=s.text(data,'client_id',8,100);body=s.text(data,'body',1,1000)
            if c.execute('SELECT count(*) FROM congochat_post_comments WHERE post_id=?',(pid,)).fetchone()[0]>=1000:raise s.Problem('Limite de commentaires atteinte.',409)
            c.execute('INSERT OR IGNORE INTO congochat_post_comments VALUES (?,?,?,?,?,?)',(s.uid(),pid,user,client,body,s.now()))
        elif path=='post-comments':
            rows=c.execute('SELECT * FROM congochat_post_comments WHERE post_id=? ORDER BY created_at DESC,id DESC LIMIT 100',(pid,)).fetchall()
            return {'comments':[dict(r,user=f.profile(c,r['user_id'],user)) for r in reversed(rows) if not f.blocked(c,user,r['user_id'])]}
        elif path=='post-delete':
            if row['user_id']!=user:raise s.Problem('Cette publication ne vous appartient pas.',403)
            c.execute('DELETE FROM congochat_posts WHERE id=?',(pid,))
            for key in ('media_path','thumb_path'):
                if row[key]:f.media_file(row[key]).unlink(missing_ok=True)
            return {'ok':True}
        else:raise s.Problem('Action inconnue.',404)
        return {'post':public(c,user,row)}
