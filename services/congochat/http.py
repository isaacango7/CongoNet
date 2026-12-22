"""Native bearer API. No cross-origin browser credentials or public relay."""
import json
import queue
import socket
import ssl
import select
import struct
import threading
import time
from urllib.parse import parse_qs, urlsplit, unquote
from services.platform import http as web
from services.platform import store as s
from . import store as f
from . import social, rtc

_peers={}
_connections={}
_lock=threading.Lock()


def body(h,maximum=16384):
    if h.headers.get('Transfer-Encoding'): raise s.Problem('Encodage refusé.',400)
    try: size=int(h.headers.get('Content-Length','0'))
    except ValueError: raise s.Problem('Taille invalide.')
    if not 0<size<=maximum: raise s.Problem('Requête vide ou trop volumineuse.',413)
    raw=h.rfile.read(size)
    if len(raw)!=size: raise s.Problem('Transfert interrompu.')
    return raw


def json_body(h,maximum=16384):
    if h.headers.get('Content-Type','').split(';')[0]!='application/json': raise s.Problem('JSON requis.',415)
    try:
        result=json.loads(body(h,maximum))
        if not isinstance(result,dict): raise ValueError()
        return result
    except (ValueError,UnicodeError): raise s.Problem('JSON invalide.')


def audio(h,user,cid):
    """One owner per SSL socket: simultaneous SSLSocket read/write is unsafe.

    Nonblocking framed IO also keeps slow playback from blocking recording.
    Queues are bounded; a replacement connection atomically supersedes the old.
    """
    with s.db() as c:
        call=f.call_for(c,user,cid)
        if call['state']!='accepted': raise s.Problem('Appel non connecté.',409)
    mine=queue.Queue(maxsize=10)
    modern=h.headers.get('Upgrade')=='CongoChatAudio/2'
    stop=threading.Event();key=(cid,user);conn=h.connection
    with _lock:
        if key in _peers:
            if not modern: raise s.Problem('Audio déjà connecté.',409)
            _connections[key][0].set()
        _peers[key]=mine;_connections[key]=(stop,conn)
    incoming=bytearray();outgoing=b'';last_sent=time.monotonic();received=last_sent
    reason='closed';activity=threading.Event()
    def monitor():
        # Database locks (e.g. a large media commit) must not interrupt PCM IO.
        while not stop.wait(2):
            try:
                f.authenticate(h.headers.get('Authorization','').removeprefix('Bearer '))
                with s.db(True) as c:
                    if f.call_for(c,user,cid)['state']!='accepted': stop.set();return
                    if activity.is_set():
                        activity.clear()
                        column='caller_seen' if user==call['caller_id'] else 'callee_seen'
                        c.execute(f'UPDATE congochat_calls SET updated_at=?,{column}=? WHERE id=?',(s.now(),s.now(),cid))
            except (s.Problem,s.sqlite3.Error):
                stop.set();return
    watcher=threading.Thread(target=monitor,name='congochat-call-monitor',daemon=True)
    watcher.start()
    try:
        h.send_response(101);h.send_header('Upgrade','CongoChatAudio/2' if modern else 'CongoChatAudio/1');h.send_header('Connection','Upgrade');h.end_headers();h.wfile.flush()
        conn.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1);conn.setblocking(False)
        peer=call['callee_id'] if user==call['caller_id'] else call['caller_id']
        while not stop.is_set():
            tick=time.monotonic()
            if tick-received>30: reason='peer_timeout';break
            if not outgoing:
                try:
                    packet=mine.get_nowait();outgoing=struct.pack('!H',len(packet))+packet
                except queue.Empty:
                    if modern and tick-last_sent>=1: outgoing=b'\x00\x00'
            readable,writable,_=select.select([conn],[conn] if outgoing else [],[],.01)
            if readable or conn.pending():
                try:
                    chunk=conn.recv(16384)
                    if not chunk: reason='peer_closed';break
                    incoming.extend(chunk);received=time.monotonic()
                except (ssl.SSLWantReadError,ssl.SSLWantWriteError): pass
                while len(incoming)>=2:
                    size=struct.unpack('!H',incoming[:2])[0]
                    if size not in ((0,640) if modern else (640,)):
                        raise s.Problem('Trame audio invalide.')
                    if len(incoming)<size+2: break
                    packet=bytes(incoming[2:size+2]);del incoming[:size+2];activity.set()
                    with _lock: target=_peers.get((cid,peer))
                    if target and packet:
                        try: target.put_nowait(packet)
                        except queue.Full:
                            try: target.get_nowait();target.put_nowait(packet)
                            except (queue.Empty,queue.Full): pass
            if outgoing and writable:
                try:
                    sent=conn.send(outgoing)
                    if not sent: reason='write_closed';break
                    outgoing=outgoing[sent:];last_sent=time.monotonic()
                except (ssl.SSLWantReadError,ssl.SSLWantWriteError): pass
    except (OSError,s.Problem) as error:
        reason=type(error).__name__
    finally:
        stop.set()
        with _lock:
            if _peers.get(key) is mine:
                _peers.pop(key,None);_connections.pop(key,None)
        h.close_connection=True
        watcher.join(timeout=1)
        print(json.dumps({'service':'congochat','event':'audio.transport.closed','reason':reason}))
        # Transport loss does not hang up: allow reconnection until the heartbeat
        # deadline. Explicit call-state ended still takes effect within two seconds.


def handle(h):
    host=h.headers.get('Host','').split(':')[0].lower()
    if host not in ('congochat.wanet.com','chat.wanet.com'): return False
    parsed=urlsplit(h.path);path=parsed.path;query=parse_qs(parsed.query)
    try:
        if '..' in unquote(path).split('/'):
            raise s.Problem('Chemin refusé.',403)
        if h.command=='GET' and path in ('/','/callback'):
            web.respond(h,(s.ROOT/'sites/chat/index.html').read_bytes(),content_type='text/html; charset=utf-8');return True
        if h.command=='GET' and path in ('/download','/download/'):
            web.respond(h,(s.ROOT/'sites/chat/download.html').read_bytes(),content_type='text/html; charset=utf-8');return True
        if h.command=='GET' and path=='/robots.txt':
            web.respond(h,b'User-agent: *\nAllow: /\nDisallow: /api/\nDisallow: /callback\nSitemap: https://congochat.wanet.com/sitemap.xml\n',content_type='text/plain; charset=utf-8');return True
        if h.command=='GET' and path=='/sitemap.xml':
            web.respond(h,b'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://congochat.wanet.com/</loc></url><url><loc>https://congochat.wanet.com/download</loc></url></urlset>',content_type='application/xml; charset=utf-8');return True
        if h.command=='GET' and path in ('/web.css','/web.js','/download.css','/favicon.svg'):
            name=path[1:]
            mime='text/javascript; charset=utf-8' if name.endswith('.js') else 'text/css; charset=utf-8' if name.endswith('.css') else 'image/svg+xml'
            web.respond(h,(s.ROOT/'sites/chat'/name).read_bytes(),content_type=mime);return True
        if h.command=='GET' and path in ('/downloads/CongoChat.apk','/downloads/CongoChat-mac.zip'):
            filename=path.rsplit('/',1)[1];asset=s.ROOT/'dist'/filename
            if not asset.is_file(): raise s.Problem('Cette version n’est pas encore disponible.',404)
            mime='application/vnd.android.package-archive' if filename.endswith('.apk') else 'application/zip'
            web.respond(h,asset.read_bytes(),content_type=mime);return True
        if h.command=='GET' and path=='/CongoChat.apk':
            apk=s.ROOT/'dist/CongoChat.apk'
            if not apk.is_file(): raise s.Problem('APK en cours de préparation.',404)
            web.respond(h,apk.read_bytes(),content_type='application/vnd.android.package-archive');return True
        if h.command=='GET' and path=='/api/health':
            web.respond(h,{'service':'CongoChat','version':1,'network':'CongoNet'});return True
        origin=h.headers.get('Origin','')
        expected='https://congochat.wanet.com'
        if s.os.environ.get('WANET_WEB_PORT') and s.os.environ.get('WANET_WEB_PORT')!='443': expected+=':'+s.os.environ['WANET_WEB_PORT']
        if origin and origin!=expected: raise s.Problem('Origine de requête refusée.',403)
        if h.command=='POST' and path=='/api/token':
            s.limit('congochat-token:'+h.client_address[0],60)
            web.respond(h,f.exchange(json_body(h)));return True
        auth=h.headers.get('Authorization','')
        user=f.authenticate(auth[7:] if auth.startswith('Bearer ') else '')
        if h.command=='GET' and path=='/api/sync':
            try: cursor=max(0,int(query.get('cursor',['0'])[0]))
            except ValueError: raise s.Problem('Curseur invalide.')
            web.respond(h,f.sync(user,cursor))
        elif h.command=='GET' and path.startswith('/api/thread/') and path.endswith('/messages'):
            thread_id=path[len('/api/thread/'):-len('/messages')].strip('/')
            web.respond(h,f.thread_messages(user,thread_id))
        elif h.command=='POST' and path=='/api/rtc':
            s.limit('congochat-rtc:'+user,600,60)
            web.respond(h,rtc.exchange(user,json_body(h,256*1024)))
        elif h.command=='GET' and path=='/api/feed':
            web.respond(h,social.feed(user,query.get('before',[''])[0],query.get('videos',['0'])[0]=='1'))
        elif h.command=='POST' and path=='/api/post-upload':
            s.limit('congochat-post-upload:'+user,60,3600)
            h.connection.settimeout(120)
            web.respond(h,social.publish(user,query.get('client',[''])[0],query.get('body',[''])[0],body(h,f.MAX_MEDIA),h.headers.get('Content-Type','').split(';')[0]),201)
        elif h.command=='GET' and path.startswith('/api/post-media/'):
            pid=path.rsplit('/',1)[1]
            with s.db() as c:
                post=social.post_for(c,user,pid)
                thumb=query.get('thumb',['0'])[0]=='1'
                filename=post['thumb_path'] if thumb else post['media_path']
                if not filename: raise s.Problem('Média introuvable.',404)
                payload=f.media_file(filename).read_bytes()
                mime='image/jpeg' if thumb or post['kind']=='image' else 'video/mp4'
            web.respond(h,payload,content_type=mime)
        elif h.command=='POST' and path.startswith('/api/post-'):
            s.limit('congochat-social:'+user,300,60)
            web.respond(h,social.action(user,path.removeprefix('/api/'),json_body(h)))
        elif h.command=='POST' and path=='/api/avatar':
            web.respond(h,f.set_avatar(user,body(h,256*1024)))
        elif h.command=='GET' and path.startswith('/api/avatar/'):
            target=path.rsplit('/',1)[1]
            with s.db() as c:
                if not f.profile(c,target,user).get('avatar_version'): raise s.Problem('Photo indisponible.',404)
                photo=c.execute('SELECT avatar FROM congochat_profiles WHERE user_id=?',(target,)).fetchone()
                if not photo or not photo[0]: raise s.Problem('Photo indisponible.',404)
            web.respond(h,photo[0],content_type='image/jpeg')
        elif h.command=='GET' and path.startswith('/api/media/'):
            mid=path.rsplit('/',1)[1]
            with s.db() as c:
                row=c.execute('SELECT * FROM congochat_messages WHERE id=?',(mid,)).fetchone()
                if not row: raise s.Problem('Fichier introuvable.',404)
                f.member(c,user,row['thread_id'])
                if not row['media_path'] or row['deleted_at']: raise s.Problem('Fichier déjà livré ou expiré.',410)
                payload=f.media_file(row['media_path']).read_bytes()
                mime=row['mime'] if row['mime'] in {'image/jpeg','image/png','image/webp','image/gif','video/mp4','video/webm','audio/mpeg','audio/ogg','audio/wav'} else 'application/octet-stream'
            web.respond(h,payload,content_type=mime)
        elif h.command=='GET' and path.startswith('/api/audio/'):
            audio(h,user,path.rsplit('/',1)[1])
        elif h.command=='POST' and path=='/api/upload':
            s.limit('congochat-upload:'+user,100,3600)
            web.respond(h,f.upload(user,query.get('thread',[''])[0],query.get('client',[''])[0],query.get('name',['fichier'])[0],h.headers.get('Content-Type','application/octet-stream'),body(h,f.MAX_MEDIA),query.get('caption',[''])[0]),201)
        elif h.command=='POST' and path=='/api/logout':
            with s.db(True) as c: c.execute('DELETE FROM congochat_tokens WHERE token_hash=?',(s.digest(auth[7:]),))
            web.respond(h,{'ok':True})
        elif h.command=='POST' and path.startswith('/api/'):
            s.limit('congochat-write:'+user,1200,60)
            web.respond(h,f.action(user,path.removeprefix('/api/'),json_body(h)))
        else: raise s.Problem('Ressource introuvable.',404)
    except s.Problem as e: web.respond(h,{'error':e.message},e.status)
    except (OSError,s.sqlite3.Error) as e:
        print(json.dumps({'service':'congochat','error':type(e).__name__}))
        web.respond(h,{'error':'Service indisponible.'},503)
    return True
