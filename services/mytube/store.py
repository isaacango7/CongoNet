from contextlib import contextmanager
import fcntl
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import imageio_ffmpeg
from services.platform import store as s

CATEGORIES = ['Musique','Technologie','Éducation','Jeux vidéo','Sport','Actualités','Divertissement','Voyages','Cuisine','Autres']
CHUNK_BYTES = 8 * 1024 * 1024


def media_dir():
    path = Path(os.environ.get('MYTUBE_MEDIA_DIR', str(Path(s.registry.DATABASE).parent / 'mytube')))
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


def video_path(video_id, suffix):
    if not re.fullmatch(r'[A-Za-z0-9_-]{20,40}', video_id):
        raise s.Problem('Vidéo introuvable.',404)
    return media_dir() / (video_id + suffix)


@contextmanager
def video_lock(video_id):
    with video_path(video_id,'.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise s.Problem('Cette vidéo est en cours de traitement. Réessayez.',409)
        yield


def channel(user_id):
    with s.db() as db:
        row=db.execute('SELECT * FROM tube_channels WHERE user_id=?',(user_id,)).fetchone()
        return dict(row) if row else None


def save_channel(user_id,data):
    name=s.text(data,'name',1,80);description=s.text(data,'description',0,2000)
    handle=s.text(data,'handle',3,32).lower().removeprefix('@')
    if not re.fullmatch(r'[a-z][a-z0-9_-]{2,31}',handle):raise s.Problem('Identifiant de chaîne : 3 à 32 lettres, chiffres, tirets ou underscores.')
    try:
        with s.db(True) as db:
            row=db.execute('SELECT id FROM tube_channels WHERE user_id=?',(user_id,)).fetchone()
            if row:db.execute('UPDATE tube_channels SET name=?,description=?,handle=?,updated_at=? WHERE user_id=?',(name,description,handle,s.now(),user_id))
            else:db.execute('INSERT INTO tube_channels VALUES (?,?,?,?,?,?,?)',(s.uid(),user_id,handle,name,description,s.now(),s.now()))
            s.audit(db,user_id,'mytube.channel.updated')
    except s.sqlite3.IntegrityError:raise s.Problem('Cet identifiant de chaîne est déjà utilisé.',409)
    return channel(user_id)


def get_video(db,video_id,user_id=None,owner=False):
    row=db.execute('''SELECT v.*,c.name AS channel_name,c.handle AS channel_handle,
        (SELECT count(*) FROM tube_likes WHERE video_id=v.id) AS likes,
        (SELECT count(*) FROM tube_subscriptions WHERE channel_id=v.channel_id) AS subscribers
        FROM tube_videos v JOIN tube_channels c ON c.id=v.channel_id WHERE v.id=? AND v.status!='deleted' ''',(video_id,)).fetchone()
    if not row or (owner and row['user_id']!=user_id) or (not owner and row['user_id']!=user_id and (row['status']!='ready' or row['visibility']=='private')):
        raise s.Problem('Vidéo introuvable.',404)
    return dict(row)


def public_video(db,video,user_id=None):
    fields=('id','channel_id','title','description','category','visibility','status','kind','duration','views','created_at','published_at','channel_name','channel_handle','likes','subscribers')
    result={key:video[key] for key in fields if key in video}
    result.update(owner=video['user_id']==user_id,liked=False,saved=False,subscribed=False)
    if user_id:
        for field,table,column,value in [('liked','tube_likes','video_id',video['id']),('saved','tube_saved','video_id',video['id']),('subscribed','tube_subscriptions','channel_id',video['channel_id'])]:
            result[field]=bool(db.execute(f'SELECT 1 FROM {table} WHERE user_id=? AND {column}=?',(user_id,value)).fetchone())
    if result['owner']:
        for key in ('error','version','expected_bytes','received_bytes','original_name','fingerprint','media_bytes','processing_progress'):
            result[key]=video[key]
        if video['status']=='uploading':
            path=video_path(video['id'],'.part')
            result['received_bytes']=path.stat().st_size if path.exists() else 0
    return result


def detail(video_id,user_id=None):
    with s.db() as db:return public_video(db,get_video(db,video_id,user_id),user_id)


def listing(user_id=None,query='',category='',scope='',channel_id='',sort='recent',offset=0,kind=''):
    conditions=["v.status='ready'","v.visibility='public'"];parameters=[]
    if scope=='mine':
        if not user_id:raise s.Problem('Connectez-vous pour retrouver vos vidéos.',401)
        conditions[1]='v.user_id=?';parameters.append(user_id)
    if channel_id and user_id:
        with s.db() as db:
            owner=db.execute('SELECT user_id FROM tube_channels WHERE id=?',(channel_id,)).fetchone()
        if owner and owner['user_id']==user_id:
            conditions[1]="(v.visibility='public' OR v.user_id=?)";parameters.append(user_id)
    if scope in ('saved','liked','subscriptions','history'):
        if not user_id:raise s.Problem('Connectez-vous pour retrouver vos vidéos.',401)
        if scope in ('saved','liked','history'):
            # Saved and historical unlisted videos stay accessible to their viewers.
            conditions[1]="(v.visibility!='private' OR v.user_id=?)";parameters.append(user_id)
            table={'saved':'tube_saved','liked':'tube_likes','history':'tube_history'}[scope]
            conditions.append(f'EXISTS (SELECT 1 FROM {table} x WHERE x.video_id=v.id AND x.user_id=?)');parameters.append(user_id)
        else:
            conditions.append('EXISTS (SELECT 1 FROM tube_subscriptions x WHERE x.channel_id=v.channel_id AND x.user_id=?)');parameters.append(user_id)
    if query.strip():
        terms = ' AND '.join('"' + word.replace('"', '""') + '"' for word in query[:200].strip().split()[:8])
        conditions.append('v.id IN (SELECT video_id FROM tube_search WHERE tube_search MATCH ?)')
        parameters.append(terms)
    if category in CATEGORIES:conditions.append('v.category=?');parameters.append(category)
    if kind in ('video','short'):conditions.append('v.kind=?');parameters.append(kind)
    if channel_id:conditions.append('c.id=?');parameters.append(channel_id)
    order='v.views DESC,v.published_at DESC' if sort=='popular' else 'v.published_at DESC,v.id DESC'
    if scope=='history':
        order='(SELECT updated_at FROM tube_history h WHERE h.video_id=v.id AND h.user_id=?) DESC';parameters.append(user_id)
    with s.db() as db:
        rows=db.execute(f'''SELECT v.*,c.name AS channel_name,c.handle AS channel_handle FROM tube_videos v
            JOIN tube_channels c ON c.id=v.channel_id WHERE {' AND '.join(conditions)} ORDER BY {order} LIMIT 25 OFFSET ?''',parameters+[offset]).fetchall()
        return dict(videos=[public_video(db,dict(row),user_id) for row in rows[:24]],has_more=len(rows)>24)


def channel_detail(channel_id,user_id=None):
    with s.db() as db:
        row=db.execute('''SELECT c.*,(SELECT count(*) FROM tube_subscriptions WHERE channel_id=c.id) AS subscribers,
            (SELECT count(*) FROM tube_videos WHERE channel_id=c.id AND status='ready' AND visibility='public') AS videos
            FROM tube_channels c WHERE c.id=?''',(channel_id,)).fetchone()
        if not row:raise s.Problem('Chaîne introuvable.',404)
        result=dict(row);result['owner']=row['user_id']==user_id;result.pop('user_id')
        if result['owner']:
            result['videos']=db.execute("SELECT count(*) FROM tube_videos WHERE channel_id=? AND status='ready'",(channel_id,)).fetchone()[0]
        result['subscribed']=bool(db.execute('SELECT 1 FROM tube_subscriptions WHERE channel_id=? AND user_id=?',(channel_id,user_id)).fetchone()) if user_id else False
        result['playlists']=playlists(channel_id,user_id)
        return result


def studio(user_id):
    with s.db() as db:
        rows=db.execute("SELECT id FROM tube_videos WHERE user_id=? AND status!='deleted' ORDER BY created_at DESC LIMIT 200",(user_id,)).fetchall()
        videos=[public_video(db,get_video(db,row['id'],user_id,True),user_id) for row in rows]
        total=db.execute("SELECT COALESCE(sum(CASE WHEN status='ready' THEN media_bytes ELSE expected_bytes END),0) FROM tube_videos WHERE user_id=? AND status!='deleted'",(user_id,)).fetchone()[0]
    creator=channel(user_id)
    if creator:creator['playlists']=playlists(creator['id'],user_id)
    return dict(channel=creator,videos=videos,storage_bytes=total,quota_bytes=int(os.environ.get('MYTUBE_USER_QUOTA',str(10*1024**3))),max_upload_bytes=int(os.environ.get('MYTUBE_MAX_UPLOAD',str(2*1024**3))))


def create_upload(user_id,data):
    creator=channel(user_id)
    if not creator:raise s.Problem('Créez votre chaîne avant de publier une vidéo.',409)
    title=s.text(data,'title',1,150);filename=s.text(data,'filename',1,200)
    fingerprint=s.text(data,'fingerprint',64,64)
    if not re.fullmatch('[0-9a-f]{64}',fingerprint):raise s.Problem('Empreinte de fichier invalide.')
    size=data.get('size')
    if isinstance(size,bool) or not isinstance(size,int) or not 1<=size<=int(os.environ.get('MYTUBE_MAX_UPLOAD',str(2*1024**3))):raise s.Problem('Fichier trop volumineux ou vide.',413)
    if Path(filename).suffix.lower() not in ('.mp4','.m4v','.mov','.webm','.mkv'):raise s.Problem('Formats acceptés : MP4, MOV, WebM et MKV.')
    kind=data.get('kind','video')
    if kind not in ('video','short'):raise s.Problem('Format de publication invalide.')
    with s.db(True) as db:
        total=db.execute("SELECT COALESCE(sum(CASE WHEN status='ready' THEN media_bytes ELSE expected_bytes END),0) FROM tube_videos WHERE user_id=? AND status!='deleted'",(user_id,)).fetchone()[0]
        reserved=db.execute("SELECT COALESCE(sum(expected_bytes*2-received_bytes),0) FROM tube_videos WHERE status IN ('uploading','queued','processing')").fetchone()[0]
        if total+size>int(os.environ.get('MYTUBE_USER_QUOTA',str(10*1024**3))):raise s.Problem('Quota de stockage atteint. Supprimez une vidéo avant de continuer.',413)
        if shutil.disk_usage(media_dir()).free < reserved+size*2+1024**3:raise s.Problem('Espace disque insuffisant sur le serveur.',507)
        video_id=s.uid()
        db.execute('''INSERT INTO tube_videos(id,channel_id,user_id,title,original_name,fingerprint,expected_bytes,created_at,updated_at)
            VALUES (?,?,?,?,?,?,?,?,?)''',(video_id,creator['id'],user_id,title,filename,fingerprint,size,s.now(),s.now()))
        db.execute('UPDATE tube_videos SET kind=? WHERE id=?',(kind,video_id))
        s.audit(db,user_id,'mytube.upload.created',detail=video_id)
    return detail(video_id,user_id)


def upload_chunk(handler,user_id,video_id,offset):
    if handler.headers.get('Transfer-Encoding') or handler.headers.get('Content-Type','').split(';')[0]!='application/octet-stream':raise s.Problem('Flux binaire attendu.',415)
    try:length=int(handler.headers.get('Content-Length','0'))
    except ValueError:raise s.Problem('Taille invalide.')
    if not 0<length<=CHUNK_BYTES:raise s.Problem('Bloc trop volumineux ou vide.',413)
    with video_lock(video_id):
        with s.db() as db:video=get_video(db,video_id,user_id,True)
        path=video_path(video_id,'.part')
        actual=path.stat().st_size if path.exists() else 0
        if video['status']!='uploading' or offset!=actual:raise s.Problem('Position de reprise différente. Rechargez le studio pour reprendre.',409)
        if actual+length>video['expected_bytes']:raise s.Problem('Le contenu dépasse la taille annoncée.',413)
        handler.connection.settimeout(60)
        try:
            with path.open('ab') as target:
                left=length
                try:
                    while left:
                        chunk=handler.rfile.read(min(left,65536))
                        if not chunk:raise s.Problem('Envoi interrompu : vous pouvez reprendre.',400)
                        target.write(chunk);left-=len(chunk)
                    target.flush();os.fsync(target.fileno())
                except BaseException:
                    target.truncate(actual)
                    raise
            with s.db(True) as db:
                db.execute('UPDATE tube_videos SET received_bytes=?,updated_at=? WHERE id=?',(actual+length,s.now(),video_id))
        finally:handler.connection.settimeout(15)
    return {'received_bytes':actual+length}


def finish_upload(user_id,video_id):
    with video_lock(video_id):
        with s.db() as db:video=get_video(db,video_id,user_id,True)
        if video['status'] in ('queued','processing','ready'):return
        path=video_path(video_id,'.part')
        if video['status']!='uploading' or not path.exists() or path.stat().st_size!=video['expected_bytes']:raise s.Problem('Le fichier n’est pas encore entièrement envoyé.',409)
        with path.open('rb') as source:signature=source.read(16)
        if signature[4:8] not in (b'ftyp',b'wide',b'mdat',b'moov') and not signature.startswith(b'\x1a\x45\xdf\xa3'):
            raise s.Problem('Ce fichier n’est pas une vidéo MP4, MOV ou WebM/MKV valide.',415)
        path.replace(video_path(video_id,'.source'))
        with s.db(True) as db:
            db.execute("UPDATE tube_videos SET status='queued',received_bytes=expected_bytes,updated_at=? WHERE id=?",(s.now(),video_id))
            s.audit(db,user_id,'mytube.upload.completed',detail=video_id)


def update_video(user_id,video_id,data):
    title=s.text(data,'title',1,150);description=s.text(data,'description',0,5000)
    category=data.get('category');visibility=data.get('visibility')
    if category not in CATEGORIES or visibility not in ('public','unlisted','private'):raise s.Problem('Catégorie ou visibilité invalide.')
    with s.db(True) as db:
        video=get_video(db,video_id,user_id,True)
        if data.get('version')!=video['version']:raise s.Problem('La vidéo a changé. Rechargez le studio.',409)
        if visibility!='private' and video['status']!='ready':raise s.Problem('Attendez la fin du traitement avant de publier.',409)
        published=video['published_at'] or (s.now() if visibility!='private' else None)
        db.execute('''UPDATE tube_videos SET title=?,description=?,category=?,visibility=?,published_at=?,version=version+1,updated_at=? WHERE id=?''',(title,description,category,visibility,published,s.now(),video_id))
        s.audit(db,user_id,'mytube.video.updated',detail=video_id+':'+visibility)
    return detail(video_id,user_id)


def delete_video(user_id,video_id):
    with video_lock(video_id):
        with s.db(True) as db:
            get_video(db,video_id,user_id,True)
            db.execute("UPDATE tube_videos SET status='deleted',visibility='private',updated_at=? WHERE id=?",(s.now(),video_id))
            s.audit(db,user_id,'mytube.video.deleted',detail=video_id)
        for suffix in ('.part','.source','.mp4','.jpg','.custom.jpg'):video_path(video_id,suffix).unlink(missing_ok=True)


def interaction(user_id,video_id,action,data):
    with s.db(True) as db:
        video=get_video(db,video_id,user_id)
        if video['status']!='ready':raise s.Problem('La vidéo n’est pas encore prête.',409)
        active=data.get('active')
        if not isinstance(active,bool):raise s.Problem('État invalide.')
        table={'like':'tube_likes','save':'tube_saved'}.get(action)
        if not table:raise s.Problem('Action invalide.')
        if active:db.execute(f'INSERT OR IGNORE INTO {table} VALUES (?,?,?)',(user_id,video_id,s.now()))
        else:db.execute(f'DELETE FROM {table} WHERE user_id=? AND video_id=?',(user_id,video_id))
    return detail(video_id,user_id)


def subscribe(user_id,channel_id,data):
    active=data.get('active')
    if not isinstance(active,bool):raise s.Problem('État invalide.')
    with s.db(True) as db:
        channel=db.execute('SELECT * FROM tube_channels WHERE id=?',(channel_id,)).fetchone()
        if not channel:raise s.Problem('Chaîne introuvable.',404)
        if channel['user_id']==user_id:raise s.Problem('Vous êtes déjà propriétaire de cette chaîne.')
        if active:db.execute('INSERT OR IGNORE INTO tube_subscriptions VALUES (?,?,?)',(user_id,channel_id,s.now()))
        else:db.execute('DELETE FROM tube_subscriptions WHERE user_id=? AND channel_id=?',(user_id,channel_id))


def comments(video_id,user_id=None):
    with s.db() as db:
        video=get_video(db,video_id,user_id)
        rows=db.execute('''SELECT c.id,c.body,c.created_at,c.user_id,u.first_name,u.last_name,
            t.name AS channel_name,t.id AS channel_id FROM tube_comments c JOIN users u ON u.id=c.user_id
            LEFT JOIN tube_channels t ON t.user_id=c.user_id WHERE c.video_id=? ORDER BY c.created_at DESC,c.id DESC LIMIT 100''',(video_id,)).fetchall()
        return [dict(id=row['id'],body=row['body'],created_at=row['created_at'],name=row['channel_name'] or row['first_name']+' '+row['last_name'],channel_id=row['channel_id'],can_delete=user_id in (row['user_id'],video['user_id'])) for row in rows]


def add_comment(user_id,video_id,data):
    body=s.text(data,'body',1,2000)
    with s.db(True) as db:
        get_video(db,video_id,user_id)
        db.execute('INSERT INTO tube_comments VALUES (?,?,?,?,?)',(s.uid(),user_id,video_id,body,s.now()))


def delete_comment(user_id,comment_id):
    with s.db(True) as db:
        row=db.execute('SELECT c.*,v.user_id AS owner FROM tube_comments c JOIN tube_videos v ON v.id=c.video_id WHERE c.id=?',(comment_id,)).fetchone()
        if not row or user_id not in (row['user_id'],row['owner']):raise s.Problem('Commentaire introuvable.',404)
        db.execute('DELETE FROM tube_comments WHERE id=?',(comment_id,))


def preferences(user_id,data=None):
    with s.db(True) as db:
        if data is not None:
            enabled=data.get('history_enabled')
            if not isinstance(enabled,bool):raise s.Problem('Préférence invalide.')
            db.execute('INSERT INTO tube_preferences VALUES (?,?) ON CONFLICT(user_id) DO UPDATE SET history_enabled=excluded.history_enabled',(user_id,int(enabled)))
        row=db.execute('SELECT history_enabled FROM tube_preferences WHERE user_id=?',(user_id,)).fetchone()
        return {'history_enabled':bool(row and row[0])}


def view(video_id,device_id,user_id,data):
    position=data.get('position',0)
    if isinstance(position,bool) or not isinstance(position,(int,float)) or not math.isfinite(position) or position<0:raise s.Problem('Position invalide.')
    with s.db(True) as db:
        video=get_video(db,video_id,user_id)
        if video['status']!='ready':raise s.Problem('Vidéo en cours de traitement.',409)
        key=s.digest(device_id+':'+str(s.now()//86400))
        if db.execute('INSERT OR IGNORE INTO tube_views VALUES (?,?,?)',(video_id,key,s.now()//86400)).rowcount:
            db.execute('UPDATE tube_videos SET views=views+1 WHERE id=?',(video_id,))
        preference=db.execute('SELECT history_enabled FROM tube_preferences WHERE user_id=?',(user_id,)).fetchone() if user_id else None
        if preference and preference[0]:
            db.execute('INSERT INTO tube_history VALUES (?,?,?,?) ON CONFLICT(user_id,video_id) DO UPDATE SET position=excluded.position,updated_at=excluded.updated_at',(user_id,video_id,min(position,video['duration']),s.now()))


def clear_history(user_id):
    with s.db(True) as db:db.execute('DELETE FROM tube_history WHERE user_id=?',(user_id,))


def search_cards(query,limit=8):
    rows=listing(query=query)['videos'][:limit]
    return [dict(title=row['title'],url='https://mytube.wanet.com'+('/shorts?v=' if row['kind']=='short' else '/watch?v=')+row['id'],domain='mytube.wanet.com',description=row['description'] or 'Vidéo de '+row['channel_name'],content=row['title']+' '+row['channel_name'],category='Short' if row['kind']=='short' else 'Vidéo',type='video',favicon='https://mytube.wanet.com/favicon.svg',images=[],videos=['https://mytube.wanet.com/media/'+row['id']]) for row in rows]


def channel_index_cards():
    with s.db() as db:
        rows=db.execute('''SELECT c.id,c.name,c.handle,c.description FROM tube_channels c
          WHERE EXISTS (SELECT 1 FROM tube_videos v WHERE v.channel_id=c.id AND v.status='ready' AND v.visibility='public')''').fetchall()
    return [dict(title='Chaîne MyTube · '+r['name'],url='https://mytube.wanet.com/channel?id='+r['id'],domain='mytube.wanet.com',description=r['description'] or 'Vidéos de '+r['name'],content=r['name']+' '+r['handle'],category='Vidéo',type='channel',favicon='https://mytube.wanet.com/favicon.svg') for r in rows]


def playlists(channel_id,user_id=None):
    with s.db() as db:
        rows=db.execute('''SELECT p.id,p.title,p.description,p.channel_id,p.created_at,p.user_id,
          (SELECT count(*) FROM tube_playlist_items i JOIN tube_videos v ON v.id=i.video_id
           WHERE i.playlist_id=p.id AND v.status='ready' AND (v.visibility='public' OR v.user_id=?)) AS videos
          FROM tube_playlists p WHERE p.channel_id=? ORDER BY p.created_at DESC''',(user_id,channel_id)).fetchall()
        return [dict(id=r['id'],title=r['title'],description=r['description'],channel_id=r['channel_id'],created_at=r['created_at'],videos=r['videos'],owner=r['user_id']==user_id) for r in rows]


def playlist_detail(playlist_id,user_id=None):
    with s.db() as db:
        row=db.execute('SELECT * FROM tube_playlists WHERE id=?',(playlist_id,)).fetchone()
        if not row:raise s.Problem('Playlist introuvable.',404)
        items=db.execute('''SELECT v.id FROM tube_playlist_items i JOIN tube_videos v ON v.id=i.video_id
          WHERE i.playlist_id=? AND v.status='ready' AND (v.visibility='public' OR v.user_id=?) ORDER BY i.added_at DESC''',(playlist_id,user_id)).fetchall()
        return dict(id=row['id'],title=row['title'],description=row['description'],channel_id=row['channel_id'],owner=row['user_id']==user_id,videos=[public_video(db,get_video(db,r['id'],user_id),user_id) for r in items])


def save_playlist(user_id,data):
    title=s.text(data,'title',1,100);description=s.text(data,'description',0,1000)
    creator=channel(user_id)
    if not creator:raise s.Problem('Créez votre chaîne.',409)
    with s.db(True) as db:
        identifier=s.uid()
        db.execute('INSERT INTO tube_playlists VALUES (?,?,?,?,?,?)',(identifier,creator['id'],user_id,title,description,s.now()))
    return playlist_detail(identifier,user_id)


def playlist_item(user_id,playlist_id,video_id,active):
    if not isinstance(active,bool):raise s.Problem('État invalide.')
    with s.db(True) as db:
        row=db.execute('SELECT user_id FROM tube_playlists WHERE id=?',(playlist_id,)).fetchone()
        if not row or row['user_id']!=user_id:raise s.Problem('Playlist introuvable.',404)
        video=get_video(db,video_id,user_id)
        if video['status']!='ready':raise s.Problem('Vidéo indisponible.',409)
        if active:db.execute('INSERT OR IGNORE INTO tube_playlist_items VALUES (?,?,?)',(playlist_id,video_id,s.now()))
        else:db.execute('DELETE FROM tube_playlist_items WHERE playlist_id=? AND video_id=?',(playlist_id,video_id))


def save_image(user_id,kind,identifier,handler):
    if kind=='thumbnail':
        with s.db() as db:
            video=get_video(db,identifier,user_id,True)
            if video['status']!='ready':raise s.Problem('Attendez la conversion de la vidéo.',409)
        target=video_path(identifier,'.custom.jpg');width,height=1280,720
    else:
        creator=channel(user_id)
        if not creator or creator['id']!=identifier:raise s.Problem('Chaîne introuvable.',404)
        target=video_path(identifier,'.banner.jpg' if kind=='banner' else '.avatar.jpg')
        width,height=(1600,360) if kind=='banner' else (400,400)
    try:length=int(handler.headers.get('Content-Length','0'))
    except ValueError:raise s.Problem('Image invalide.')
    if not 0<length<=5*1024*1024 or handler.headers.get('Transfer-Encoding'):
        raise s.Problem('Image vide ou supérieure à 5 Mo.',413)
    if handler.headers.get('Content-Type','').split(';')[0] not in ('image/jpeg','image/png','image/webp'):
        raise s.Problem('Choisissez une image JPEG, PNG ou WebP.',415)
    payload=handler.rfile.read(length)
    if len(payload)!=length or not (payload.startswith(b'\xff\xd8\xff') or payload.startswith(b'\x89PNG\r\n\x1a\n') or payload.startswith(b'RIFF') and payload[8:12]==b'WEBP'):
        raise s.Problem('Image invalide.',415)
    source=video_path(identifier,'.'+s.uid()+'.image');converted=video_path(identifier,'.'+s.uid()+'.jpg')
    try:
        source.write_bytes(payload)
        command=[imageio_ffmpeg.get_ffmpeg_exe(),'-nostdin','-hide_banner','-loglevel','error','-protocol_whitelist','file,pipe','-i',str(source),'-frames:v','1','-vf',f'scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2','-q:v','3','-y',str(converted)]
        subprocess.run(command,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=20,check=True)
        if converted.stat().st_size>3*1024*1024:raise s.Problem('Image trop volumineuse.',413)
        converted.replace(target)
    except (subprocess.SubprocessError,OSError):raise s.Problem('Cette image ne peut pas être traitée.',415)
    finally:
        source.unlink(missing_ok=True);converted.unlink(missing_ok=True)
    return {'ok':True}
