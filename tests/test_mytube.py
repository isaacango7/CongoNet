from pathlib import Path
import hashlib
import json
import os
import ssl
import subprocess
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.parse import urlsplit,parse_qs
import imageio_ffmpeg
from test_accounts_console import Browser
import wanet_web as web
import wanet_registry as registry
from services.platform import store as s,http as auth
from services.mytube import store as t,worker

HOST='mytube.wanet.com'


class MyTubeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.previous_db=registry.DATABASE;cls.old_port=os.environ.get('WANET_WEB_PORT')
        cls.temp=tempfile.TemporaryDirectory();registry.DATABASE=Path(cls.temp.name)/'registry.db';s.initialize()
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),web.Handler)
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);context.load_cert_chain(web.PKI/'wanet-platform.crt',web.PKI/'wanet-platform.key')
        cls.server.socket=context.wrap_socket(cls.server.socket,server_side=True)
        threading.Thread(target=cls.server.serve_forever,daemon=True).start();os.environ['WANET_WEB_PORT']=str(cls.server.server_port)
        sample=Path(cls.temp.name)/'sample.mp4'
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),'-hide_banner','-loglevel','error','-f','lavfi','-i','testsrc2=size=320x180:rate=15','-f','lavfi','-i','sine=frequency=440','-t','2','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-y',str(sample)],check=True)
        cls.sample=sample.read_bytes()
        poster=Path(cls.temp.name)/'poster.png'
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),'-hide_banner','-loglevel','error','-i',str(sample),'-frames:v','1','-y',str(poster)],check=True)
        cls.poster=poster.read_bytes()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();registry.DATABASE=cls.previous_db
        if cls.old_port is None:os.environ.pop('WANET_WEB_PORT',None)
        else:os.environ['WANET_WEB_PORT']=cls.old_port
        cls.temp.cleanup()

    def setUp(self):
        with s.db(True) as db:db.execute('DELETE FROM login_limits')
        self.browser=Browser(self.server);self.name='tube'+s.uid().lower().replace('-','').replace('_','')[:12]
        self.info=self.browser.register(self.name);self.user=self.info['user']['user_id']
        self.connect(self.browser)
        response=self.browser.request(HOST,'/api/channel',{'name':'Atelier '+self.name,'handle':self.name,'description':'Créations locales'})
        self.assertEqual(response[0],200,response);self.channel=response[1]

    def connect(self,browser):
        status,_,headers=browser.request(HOST,'/login');self.assertEqual(status,303)
        params={k:v[0] for k,v in parse_qs(urlsplit(headers['Location']).query).items()}
        self.assertEqual(params['audience'],HOST);browser.bootstrap()
        status,result,_=browser.request('compte.wanet.com','/api/account/authorize',params);self.assertEqual(status,200,result)
        callback=urlsplit(result['redirect']);status,_,_=browser.request(HOST,callback.path+'?'+callback.query)
        self.assertEqual(status,303);browser.bootstrap(HOST)

    def outsider(self):
        other=Browser(self.server);other.register('other'+self.name);self.connect(other);return other

    def create(self,payload=None):
        payload=self.sample if payload is None else payload
        status,value,_=self.browser.request(HOST,'/api/studio/videos',dict(title='Éducation Python '+self.name,filename='video.mp4',size=len(payload),fingerprint=hashlib.sha256(payload[:1024*1024]).hexdigest()))
        self.assertEqual(status,201,value);return value

    def chunk(self,browser,identifier,payload,offset=0,**kwargs):
        return browser.request(HOST,f'/api/studio/videos/{identifier}/upload?offset={offset}',raw=payload,method='PUT',extra={'Content-Type':'application/octet-stream'},**kwargs)

    def ready(self,visibility='private'):
        video=self.create();identifier=video['id'];self.assertEqual(self.chunk(self.browser,identifier,self.sample)[0],200)
        self.assertEqual(self.browser.request(HOST,f'/api/studio/videos/{identifier}/finish',{})[0],200)
        self.assertTrue(worker.process_one());video=t.detail(identifier,self.user);self.assertEqual(video['status'],'ready',video)
        if visibility!='private':
            video=t.update_video(self.user,identifier,dict(title=video['title'],description='Apprendre les bases du langage Python.',category='Éducation',visibility=visibility,version=video['version']))
        return video

    def test_publish_button_endpoint_makes_video_visible_in_home_feed(self):
        video=self.ready();guest=Browser(self.server)
        self.assertNotIn(video['id'],[item['id'] for item in guest.request(HOST,'/api/feed')[1]['videos']])
        status,result,_=self.browser.request(HOST,'/api/studio/videos/'+video['id']+'/update',dict(title=video['title'],description='',category='Éducation',visibility='public',version=video['version']))
        self.assertEqual(status,200,result)
        self.assertIn(video['id'],[item['id'] for item in guest.request(HOST,'/api/feed')[1]['videos']])
        self.assertEqual(t.detail(video['id'],self.user)['processing_progress'],100)

    def test_resumable_upload_and_processing(self):
        v=self.create();mid=len(self.sample)//2
        self.assertEqual(self.chunk(self.browser,v['id'],self.sample[:mid])[0],200)
        self.assertEqual(self.chunk(self.browser,v['id'],self.sample[:mid],offset=0)[0],409)
        fresh=self.browser.request(HOST,'/api/studio')[1]['videos'][0];self.assertEqual(fresh['received_bytes'],mid)
        self.assertEqual(self.chunk(self.browser,v['id'],self.sample[mid:],offset=mid)[0],200)
        self.browser.request(HOST,f"/api/studio/videos/{v['id']}/finish",{})
        self.assertTrue(worker.process_one());result=t.detail(v['id'],self.user)
        self.assertEqual(result['status'],'ready');self.assertGreater(result['duration'],1)
        self.assertTrue(t.video_path(v['id'],'.jpg').exists());self.assertFalse(t.video_path(v['id'],'.source').exists())

    def test_privacy_and_range_streaming(self):
        video=self.ready();identifier=video['id'];guest=Browser(self.server)
        self.assertEqual(guest.request(HOST,'/media/'+identifier)[0],404)
        self.assertEqual(guest.request(HOST,'/thumb/'+identifier)[0],404)
        self.assertEqual(guest.request(HOST,'/api/videos/'+identifier)[0],404)
        t.update_video(self.user,identifier,dict(title=video['title'],description='',category='Éducation',visibility='public',version=video['version']))
        content=t.video_path(identifier,'.mp4').read_bytes()
        status,body,headers=guest.request(HOST,'/media/'+identifier,extra={'Range':'bytes=10-35'})
        self.assertEqual(status,206);self.assertEqual(body,content[10:36]);self.assertEqual(headers['Content-Range'],f'bytes 10-35/{len(content)}')
        self.assertEqual(guest.request(HOST,'/media/'+identifier,extra={'Range':'bytes=-19'})[1],content[-19:])
        for value in ('bytes=99999999-','bytes=4-2','bytes=0-1,5-7'):
            self.assertEqual(guest.request(HOST,'/media/'+identifier,extra={'Range':value})[0],416)
        status,body,headers=guest.request(HOST,'/media/'+identifier,method='HEAD')
        self.assertEqual(status,200);self.assertEqual(body,b'');self.assertEqual(int(headers['Content-Length']),len(content))

    def test_unlisted_and_search_visibility(self):
        video=self.ready('unlisted');guest=Browser(self.server)
        self.assertEqual(guest.request(HOST,'/api/videos/'+video['id'])[0],200)
        ids=[v['id'] for v in t.listing(query=self.name)['videos']];self.assertNotIn(video['id'],ids)
        updated=t.update_video(self.user,video['id'],dict(title=video['title'],description='',category='Éducation',visibility='public',version=video['version']))
        self.assertIn(video['id'],[v['id'] for v in t.listing(query='education '+self.name)['videos']])
        self.assertIn(video['id'],web.search_page(self.name))
        t.update_video(self.user,video['id'],dict(title=video['title'],description='',category='Éducation',visibility='private',version=updated['version']))
        self.assertNotIn(video['id'],web.search_page(self.name))
        self.assertEqual(guest.request(HOST,'/watch?v='+video['id'])[0],404)

    def test_owner_checks_and_csrf(self):
        video=self.create();other=self.outsider()
        self.assertEqual(self.chunk(other,video['id'],self.sample)[0],404)
        self.assertEqual(other.request(HOST,f"/api/studio/videos/{video['id']}/delete",{})[0],404)
        self.assertEqual(self.chunk(self.browser,video['id'],self.sample,origin=auth.origin('evil.wanet.com'))[0],403)
        self.assertEqual(self.browser.request(HOST,'/api/channel',dict(name='Forged',handle=self.name,description=''),csrf='invalid')[0],403)
        self.assertFalse(t.video_path(video['id'],'.part').exists())

    def test_validation_quota_and_publication_guard(self):
        video=self.create(b'#EXTM3U\nhttp://127.0.0.1/private')
        self.chunk(self.browser,video['id'],b'#EXTM3U\nhttp://127.0.0.1/private')
        self.assertEqual(self.browser.request(HOST,f"/api/studio/videos/{video['id']}/finish",{})[0],415)
        with self.assertRaises(s.Problem):t.update_video(self.user,video['id'],dict(title='bad',description='',category='Autres',visibility='public',version=video['version']))
        with patch.dict(os.environ,{'MYTUBE_USER_QUOTA':'10'}):
            self.assertEqual(self.browser.request(HOST,'/api/studio/videos',dict(title='Limit',filename='a.mp4',size=100,fingerprint='a'*64))[0],413)

    def test_likes_subscriptions_comments_and_saved(self):
        video=self.ready('public');other=self.outsider();other_user=other.bootstrap(HOST)['user']['user_id']
        for _ in range(2):self.assertEqual(other.request(HOST,f"/api/videos/{video['id']}/like",{'active':True})[0],200)
        self.assertEqual(t.detail(video['id'])['likes'],1)
        other.request(HOST,f"/api/videos/{video['id']}/save",{'active':True})
        other.request(HOST,f"/api/channels/{self.channel['id']}/subscribe",{'active':True})
        self.assertIn(video['id'],[v['id'] for v in t.listing(other_user,scope='subscriptions')['videos']])
        self.assertIn(video['id'],[v['id'] for v in t.listing(other_user,scope='saved')['videos']])
        other.request(HOST,f"/api/videos/{video['id']}/comments",{'body':'<script>interdit()</script> Un cours utile.'})
        comments=self.browser.request(HOST,f"/api/videos/{video['id']}/comments")[1]['comments']
        self.assertEqual(len(comments),1);self.assertTrue(comments[0]['can_delete'])
        self.browser.request(HOST,f"/api/comments/{comments[0]['id']}/delete",{})
        self.assertEqual(t.comments(video['id']),[])

    def test_views_deduplicated_and_history_opt_in(self):
        video=self.ready('public')
        for _ in range(2):self.browser.request(HOST,f"/api/videos/{video['id']}/view",{'position':1})
        self.assertEqual(t.detail(video['id'])['views'],1)
        self.assertEqual(t.listing(self.user,scope='history')['videos'],[])
        self.browser.request(HOST,'/api/preferences',{'history_enabled':True})
        self.browser.request(HOST,f"/api/videos/{video['id']}/view",{'position':1.5})
        self.assertEqual(len(t.listing(self.user,scope='history')['videos']),1)
        self.browser.request(HOST,'/api/history/clear',{})
        self.assertEqual(t.listing(self.user,scope='history')['videos'],[])

    def test_delete_removes_files_and_public_access(self):
        video=self.ready('public');identifier=video['id'];self.browser.request(HOST,f'/api/studio/videos/{identifier}/delete',{})
        self.assertFalse(t.video_path(identifier,'.mp4').exists());self.assertFalse(t.video_path(identifier,'.jpg').exists())
        self.assertEqual(Browser(self.server).request(HOST,'/media/'+identifier)[0],404)
        self.assertNotIn(identifier,[v['id'] for v in t.listing()['videos']])

    def test_sso_revocation(self):
        self.assertEqual(self.browser.request(HOST,'/api/studio')[0],200)
        self.browser.request('compte.wanet.com','/api/account/logout',{})
        self.assertEqual(self.browser.request(HOST,'/api/studio')[0],401)

    def test_alias_and_assets(self):
        self.assertEqual(self.browser.request('video.wanet.com','/')[0],308)
        for path in ('/','/app.js','/app.css','/favicon.svg','/api/health','/robots.txt','/sitemap.xml','/studio','/upload','/shorts'):
            self.assertEqual(self.browser.request(HOST,path)[0],200,path)
        self.assertIn('console.wanet.com',web.search_page('console'))
        self.assertIn('mytube.wanet.com/studio',web.search_page('studio'))
        self.assertNotIn('registry.wanet.com',web.search_page('registry'))
        for path in ('/','/ecosysteme.html','/fonctionnement.html','/developpeurs.html'):
            self.assertEqual(self.browser.request('wanetlink.com',path)[0],200,path)

    def test_channel_playlists_shorts_and_custom_images(self):
        video=self.ready('private');identifier=video['id']
        owner_feed=self.browser.request(HOST,'/api/feed?channel='+self.channel['id'])[1]['videos']
        self.assertIn(identifier,[item['id'] for item in owner_feed])
        self.assertNotIn(identifier,[item['id'] for item in t.listing(channel_id=self.channel['id'])['videos']])
        playlist=self.browser.request(HOST,'/api/playlists',{'title':'Cours Wanet','description':'Leçons locales'})
        self.assertEqual(playlist[0],201,playlist)
        playlist_id=playlist[1]['id']
        self.assertEqual(self.browser.request(HOST,f'/api/playlists/{playlist_id}/items/{identifier}',{'active':True})[0],200)
        self.assertIn(identifier,[item['id'] for item in self.browser.request(HOST,f'/api/playlists/{playlist_id}')[1]['videos']])
        for kind,target in [('thumbnail',identifier),('avatar',self.channel['id']),('banner',self.channel['id'])]:
            status,body,_=self.browser.request(HOST,f'/api/studio/{kind}/{target}',raw=self.poster,method='PUT',extra={'Content-Type':'image/png'})
            self.assertEqual(status,200,(kind,body))
        self.assertEqual(self.browser.request(HOST,'/thumb/'+identifier)[0],200)
        self.assertEqual(self.browser.request(HOST,'/avatar/'+self.channel['id'])[0],200)
        short=self.browser.request(HOST,'/api/studio/videos',dict(title='Short Wanet',filename='short.mp4',size=len(self.sample),fingerprint=hashlib.sha256(self.sample[:1024*1024]).hexdigest(),kind='short'))
        self.assertEqual(short[0],201,short)
        self.assertEqual(short[1]['kind'],'short')
        short_id=short[1]['id']
        self.assertEqual(self.chunk(self.browser,short_id,self.sample)[0],200)
        self.assertEqual(self.browser.request(HOST,f'/api/studio/videos/{short_id}/finish',{})[0],200)
        self.assertTrue(worker.process_one())
        ready=t.detail(short_id,self.user)
        t.update_video(self.user,short_id,dict(title=ready['title'],description='',category='Divertissement',visibility='public',version=ready['version']))
        self.assertIn(short_id,[item['id'] for item in self.browser.request(HOST,'/api/feed?kind=short')[1]['videos']])
        self.assertEqual(self.browser.request(HOST,'/shorts?v='+short_id)[0],200)
        self.assertIn(playlist_id,[p['id'] for p in self.browser.request(HOST,'/api/channels/'+self.channel['id'])[1]['playlists']])


if __name__=='__main__':unittest.main()
