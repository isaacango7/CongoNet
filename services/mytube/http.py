"""MyTube host routes; account sessions remain host-only and media is streamed."""
import html
import json
import re
import ssl
from urllib.parse import urlsplit,parse_qs
from . import store as t
from services.platform import store as s
from services.platform import http as auth

HOST='mytube.wanet.com'
ASSETS=s.ROOT/'services/mytube'
ID=r'[A-Za-z0-9_-]{20,40}'
AUTH_PATHS={'/login','/callback','/api/bootstrap','/api/account/logout','/api/account/switch'}


def send(handler,body,status=200,kind='application/json; charset=utf-8'):
    if isinstance(body,(dict,list)):body=json.dumps(body,ensure_ascii=False).encode()
    elif isinstance(body,str):body=body.encode()
    handler.send_response(status)
    handler.send_header('Content-Type',kind);handler.send_header('Content-Length',str(len(body)))
    handler.send_header('Cache-Control','no-store');handler.send_header('X-Content-Type-Options','nosniff')
    handler.send_header('Referrer-Policy','same-origin');handler.send_header('X-Frame-Options','DENY')
    handler.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; media-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'self'")
    try:
        handler.end_headers()
        if handler.command!='HEAD':handler.wfile.write(body)
    except (BrokenPipeError,ConnectionResetError,ssl.SSLError):
        pass


def csrf(handler,dev):
    if handler.headers.get('Origin')!=auth.origin(HOST) or not dev or not s.hmac.compare_digest(handler.headers.get('X-CSRF-Token','').encode(),dev['csrf'].encode()):raise s.Problem('Rechargez la page pour renouveler votre session de sécurité.',403)


def image(handler,identifier,kind):
    with s.db() as db:
        row=db.execute('SELECT name FROM tube_channels WHERE id=?',(identifier,)).fetchone()
        if not row:raise s.Problem('Image introuvable.',404)
    path=t.video_path(identifier,'.banner.jpg' if kind=='banner' else '.avatar.jpg')
    try:body=path.read_bytes()
    except FileNotFoundError:
        if kind=='banner':body=b'<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="360"><rect width="1600" height="360" fill="#202124"/><path d="M0 300L1600 80" stroke="#8ab4f8" stroke-width="3"/></svg>'
        else:
            initial=html.escape(row['name'][:1].upper())
            body=f'<svg xmlns="http://www.w3.org/2000/svg" width="400" height="400"><rect width="400" height="400" rx="200" fill="#353535"/><text x="200" y="245" text-anchor="middle" fill="white" font-family="Arial" font-size="180">{initial}</text></svg>'.encode()
        send(handler,body,kind='image/svg+xml');return
    send(handler,body,kind='image/jpeg')


def stream(handler,video_id,user_id,thumbnail=False):
    with s.db() as db:
        video=t.get_video(db,video_id,user_id)
        if video['status']!='ready':raise s.Problem('Média indisponible.',404)
    path=t.video_path(video_id,'.custom.jpg') if thumbnail and t.video_path(video_id,'.custom.jpg').exists() else t.video_path(video_id,'.jpg' if thumbnail else '.mp4')
    try:source=path.open('rb')
    except FileNotFoundError:raise s.Problem('Média indisponible.',404)
    with source:
        size=path.stat().st_size;start=0;end=size-1;status=200
        range_header=handler.headers.get('Range')
        if range_header and not thumbnail:
            matched=re.fullmatch(r'bytes=(\d*)-(\d*)',range_header)
            if matched and (matched[1] or matched[2]):
                if matched[1]:start=int(matched[1]);end=min(int(matched[2]) if matched[2] else end,end)
                else:start=max(0,size-int(matched[2]))
            else:start=size
            if start>=size or start>end:
                handler.send_response(416);handler.send_header('Content-Range',f'bytes */{size}');handler.send_header('Content-Length','0');handler.end_headers();return
            status=206
        handler.send_response(status);handler.send_header('Content-Type','image/jpeg' if thumbnail else 'video/mp4')
        handler.send_header('Content-Length',str(end-start+1));handler.send_header('Accept-Ranges','bytes')
        handler.send_header('Cache-Control','private, no-store');handler.send_header('X-Content-Type-Options','nosniff')
        handler.send_header('Cross-Origin-Resource-Policy','same-origin')
        if status==206:handler.send_header('Content-Range',f'bytes {start}-{end}/{size}')
        handler.end_headers()
        if handler.command=='HEAD':return
        source.seek(start);left=end-start+1
        try:
            while left:
                data=source.read(min(left,256*1024))
                if not data:break
                handler.wfile.write(data);left-=len(data)
        except (BrokenPipeError,ConnectionResetError,TimeoutError):pass


def handle(handler):
    host=handler.headers.get('Host','').split(':')[0].lower()
    parsed=urlsplit(handler.path);path=parsed.path;query=parse_qs(parsed.query)
    if host=='video.wanet.com':
        handler.send_response(308);handler.send_header('Location',auth.origin(HOST)+handler.path);handler.send_header('Content-Length','0');handler.end_headers();return True
    if host!=HOST:return False
    if path in AUTH_PATHS:return False
    try:
        dev,_=s.device(auth.cookies(handler).get(auth.COOKIE,''),host)
        session=s.current(dev,False);user_id=session['user_id'] if session else None
        if handler.command in ('GET','HEAD'):
            if path in ('/app.js','/app.css','/favicon.svg'):
                kind={'/app.js':'text/javascript; charset=utf-8','/app.css':'text/css; charset=utf-8','/favicon.svg':'image/svg+xml'}[path]
                send(handler,(ASSETS/path[1:]).read_bytes(),kind=kind)
            elif path=='/favicon.ico':send(handler,(ASSETS/'favicon.svg').read_bytes(),kind='image/svg+xml')
            elif path=='/robots.txt':send(handler,'User-agent: *\nDisallow: /api/\nDisallow: /login\nDisallow: /callback\nDisallow: /media/\nSitemap: '+auth.origin(HOST)+'/sitemap.xml\n',kind='text/plain')
            elif path=='/sitemap.xml':
                with s.db() as db:
                    rows=db.execute("SELECT id,kind FROM tube_videos WHERE status='ready' AND visibility='public' ORDER BY published_at DESC LIMIT 50000").fetchall()
                    channels=db.execute("SELECT DISTINCT channel_id FROM tube_videos WHERE status='ready' AND visibility='public'").fetchall()
                urls=[auth.origin(HOST)+path for path in ('/','/studio','/upload','/shorts')]
                urls += [auth.origin(HOST)+('/shorts?v=' if row['kind']=='short' else '/watch?v=')+row['id'] for row in rows]
                urls += [auth.origin(HOST)+'/channel?id='+row['channel_id'] for row in channels]
                send(handler,'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'+''.join('<url><loc>'+html.escape(url)+'</loc></url>' for url in urls)+'</urlset>',kind='application/xml')
            elif path=='/api/health':send(handler,{'status':'ok','service':'MyTube'})
            elif path=='/api/feed':
                offset=int(query.get('offset',['0'])[0]);offset=max(0,min(offset,10000))
                send(handler,t.listing(user_id,query.get('q',[''])[0][:200],query.get('category',[''])[0],query.get('scope',[''])[0],query.get('channel',[''])[0],query.get('sort',['recent'])[0],offset,query.get('kind',[''])[0]))
            elif re.fullmatch('/api/videos/'+ID,path):send(handler,t.detail(path.rsplit('/',1)[1],user_id))
            elif re.fullmatch('/api/videos/'+ID+'/comments',path):send(handler,{'comments':t.comments(path.split('/')[3],user_id)})
            elif re.fullmatch('/api/channels/'+ID,path):send(handler,t.channel_detail(path.rsplit('/',1)[1],user_id))
            elif re.fullmatch('/api/playlists/'+ID,path):send(handler,t.playlist_detail(path.rsplit('/',1)[1],user_id))
            elif re.fullmatch('/(banner|avatar)/'+ID,path):image(handler,path.rsplit('/',1)[1],path.split('/')[1])
            elif path=='/api/studio':
                s.current(dev);send(handler,t.studio(user_id))
            elif path=='/api/preferences':
                s.current(dev);send(handler,t.preferences(user_id))
            elif re.fullmatch('/(media|thumb)/'+ID,path):stream(handler,path.rsplit('/',1)[1],user_id,path.startswith('/thumb/'))
            elif path in ('/','/watch','/studio','/upload','/channel','/shorts','/playlist'):
                page=(ASSETS/'index.html').read_text();title='MyTube — Vos vidéos, votre réseau';description='Découvrez les vidéos et les créateurs du réseau WanetLink.';seo=''
                if path=='/watch' or path=='/shorts' and query.get('v'):
                    video=t.detail(query.get('v',[''])[0],user_id)
                    title=video['title']+' — MyTube';description=video['description'] or 'Une vidéo de '+video['channel_name']
                    if video['visibility']=='public':
                        seo='<h1>'+html.escape(video['title'])+'</h1><p>'+html.escape(description)+'</p><video src="/media/'+video['id']+'" controls></video>'
                page=page.replace('<!--TITLE-->',html.escape(title)).replace('<!--DESCRIPTION-->',html.escape(description,quote=True)).replace('<!--SEO-->',seo)
                send(handler,page,kind='text/html; charset=utf-8')
            else:raise s.Problem('Page introuvable.',404)
        elif handler.command in ('POST','PUT'):
            csrf(handler,dev)
            if handler.command=='PUT' and re.fullmatch('/api/studio/videos/'+ID+'/upload',path):
                s.current(dev);offset=int(query.get('offset',['-1'])[0]);send(handler,t.upload_chunk(handler,user_id,path.split('/')[4],offset))
            elif handler.command=='PUT' and re.fullmatch('/api/studio/(thumbnail|banner|avatar)/'+ID,path):
                s.current(dev);kind,identifier=path.split('/')[3:5];send(handler,t.save_image(user_id,kind,identifier,handler))
            else:
                if handler.command!='POST':raise s.Problem('Méthode invalide.',405)
                data=auth.read_json(handler,dev,host)
                s.limit('mytube-write:'+dev['id'],400)
                if re.fullmatch('/api/videos/'+ID+'/view',path):t.view(path.split('/')[3],dev['id'],user_id,data);send(handler,{'ok':True});return True
                s.current(dev)
                if path=='/api/channel':send(handler,t.save_channel(user_id,data))
                elif path=='/api/playlists':send(handler,t.save_playlist(user_id,data),201)
                elif re.fullmatch('/api/playlists/'+ID+'/items/'+ID,path):
                    playlist_id,video_id=path.split('/')[3],path.split('/')[5];t.playlist_item(user_id,playlist_id,video_id,data.get('active'));send(handler,{'ok':True})
                elif path=='/api/studio/videos':s.limit('mytube-upload:'+user_id,40);send(handler,t.create_upload(user_id,data),201)
                elif re.fullmatch('/api/studio/videos/'+ID+'/(finish|update|delete)',path):
                    video_id,action=path.split('/')[4:6]
                    if action=='finish':t.finish_upload(user_id,video_id);send(handler,{'ok':True})
                    elif action=='delete':t.delete_video(user_id,video_id);send(handler,{'ok':True})
                    else:send(handler,t.update_video(user_id,video_id,data))
                elif re.fullmatch('/api/videos/'+ID+'/(like|save|comments)',path):
                    video_id,action=path.split('/')[3:5]
                    if action=='comments':s.limit('mytube-comment:'+user_id,60);t.add_comment(user_id,video_id,data);send(handler,{'ok':True},201)
                    else:send(handler,t.interaction(user_id,video_id,action,data))
                elif re.fullmatch('/api/channels/'+ID+'/subscribe',path):t.subscribe(user_id,path.split('/')[3],data);send(handler,{'ok':True})
                elif re.fullmatch('/api/comments/'+ID+'/delete',path):t.delete_comment(user_id,path.split('/')[3]);send(handler,{'ok':True})
                elif path=='/api/preferences':send(handler,t.preferences(user_id,data))
                elif path=='/api/history/clear':t.clear_history(user_id);send(handler,{'ok':True})
                else:raise s.Problem('Action introuvable.',404)
        else:raise s.Problem('Méthode invalide.',405)
    except s.Problem as error:send(handler,{'error':error.message},error.status)
    except (ValueError,TypeError):send(handler,{'error':'Paramètre de requête invalide.'},400)
    except (OSError,s.sqlite3.Error):send(handler,{'error':'Service temporairement indisponible. Réessayez.'},503)
    return True
