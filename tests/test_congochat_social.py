"""Publications, real media normalization and participant-only RTC signalling."""
import hashlib
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch
import unittest
import test_congochat as fixture
from services.congochat import social,rtc
from services.platform import store as s
from services.congochat import store as f

# Reuse the TLS/accounts fixture without inheriting the original test methods.
class SocialTests(unittest.TestCase):
    setUpClass=classmethod(fixture.CongoChatTests.setUpClass.__func__)
    tearDownClass=classmethod(fixture.CongoChatTests.tearDownClass.__func__)
    setUp=fixture.CongoChatTests.setUp
    request=fixture.CongoChatTests.request
    account=fixture.CongoChatTests.account
    login=fixture.CongoChatTests.login
    APP=fixture.CongoChatTests.APP
    PIN=fixture.CongoChatTests.PIN
    thread=fixture.CongoChatTests.thread

    def post(self,body='Bonjour le fil',client='post-test-client-0001'):
        code,r=self.request('/api/post-create',dict(body=body,client_id=client),self.at)
        self.assertEqual(code,200,r);return r['post']

    def test_contact_feed_idempotence_and_private_actions(self):
        self.thread();p=self.post();pid=p['id']
        self.assertEqual(self.post()['id'],pid)
        self.assertEqual(self.request('/api/feed',token=self.bt)[1]['posts'][0]['id'],pid)
        self.assertEqual(self.request('/api/feed',token=self.ct)[1]['posts'],[])
        for action in ('post-like','post-comments','post-comment','post-delete'):
            self.assertEqual(self.request('/api/'+action,dict(post_id=pid,liked=True,body='hello',client_id='comment-123456'),self.ct)[0],404)
        self.assertEqual(self.request('/api/post-delete',dict(post_id=pid),self.bt)[0],403)
        for _ in range(2):self.assertEqual(self.request('/api/post-like',dict(post_id=pid,liked=True),self.bt)[1]['post']['likes'],1)
        for _ in range(2):self.assertEqual(self.request('/api/post-comment',dict(post_id=pid,body='Super',client_id='comment-test-12345'),self.bt)[0],200)
        comments=self.request('/api/post-comments',dict(post_id=pid),self.at)[1]['comments'];self.assertEqual(len(comments),1)
        self.assertEqual(comments[0]['body'],'Super')
        self.request('/api/privacy',dict(status_visibility='nobody'),self.at)
        self.assertEqual(self.request('/api/feed',token=self.bt)[1]['posts'],[])
        self.assertEqual(self.request('/api/post-like',dict(post_id=pid,liked=True),self.bt)[0],404)
        self.assertEqual(len(self.request('/api/feed',token=self.at)[1]['posts']),1)

    def test_feed_pagination_and_block(self):
        self.thread()
        for i in range(23):self.post(str(i),'page-client-'+str(i))
        first=self.request('/api/feed',token=self.bt)[1];self.assertEqual(len(first['posts']),20)
        second=self.request('/api/feed?before='+first['next'],token=self.bt)[1]
        self.assertEqual(len(second['posts']),3)
        self.assertFalse(set(p['id'] for p in first['posts'])&set(p['id'] for p in second['posts']))
        self.request('/api/block',dict(user_id=self.a['id']),self.bt)
        self.assertEqual(self.request('/api/feed',token=self.bt)[1]['posts'],[])

    def sample(self,video=False):
        import imageio_ffmpeg
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/('sample.mp4' if video else 'sample.jpg')
            args=[imageio_ffmpeg.get_ffmpeg_exe(),'-nostdin','-loglevel','error','-y','-f','lavfi','-i','color=c=green:s=1280x720:r=24','-threads','1']
            args+=['-t','1','-c:v','libx264','-pix_fmt','yuv420p'] if video else ['-frames:v','1']
            subprocess.run(args+[str(path)],check=True,capture_output=True,timeout=30)
            return path.read_bytes()

    def test_real_image_video_compression_and_deletion(self):
        self.thread()
        for video in (False,True):
            mime='video/mp4' if video else 'image/jpeg';payload=self.sample(video)
            code,r=self.request('/api/post-upload?client=media-post-'+str(video)+'&body=Bonjour',token=self.at,raw=payload,extra={'Content-Type':mime})
            self.assertEqual(code,201,r);p=r['post'];pid=p['id']
            status,data=self.request('/api/post-media/'+pid,token=self.bt)
            self.assertEqual(status,200);self.assertEqual(hashlib.sha256(data).hexdigest(),p['sha256'])
            self.assertLess(len(data),social.MAX_POST)
            self.assertEqual(self.request('/api/post-media/'+pid,token=self.ct)[0],404)
            self.assertEqual(self.request('/api/post-media/'+pid+'?thumb=1',token=self.bt)[0],200)
            self.assertEqual(self.request('/api/post-media/'+pid,token=self.bt),(200,data))
            with s.db() as c:paths=[Path(c.execute('SELECT '+key+' FROM congochat_posts WHERE id=?',(pid,)).fetchone()[0]) for key in ('media_path','thumb_path')]
            self.assertEqual(self.request('/api/post-delete',dict(post_id=pid),self.at)[0],200)
            self.assertTrue(all(not p.exists() for p in paths));self.assertEqual(self.request('/api/post-media/'+pid,token=self.bt)[0],404)

    def test_bad_media_and_quota(self):
        playlist=b'#EXTM3U\n#EXT-X-TARGETDURATION:1\n#EXTINF:1,\nfile:///private/tmp/other-user.mp4\n#EXT-X-ENDLIST\n'
        self.assertEqual(self.request('/api/post-upload?client=playlist-client',token=self.at,raw=playlist,extra={'Content-Type':'video/mp4'})[0],422)
        self.assertEqual(self.request('/api/post-upload?client=invalid-client',token=self.at,raw=b'not an image',extra={'Content-Type':'image/jpeg'})[0],422)
        self.assertEqual(self.request('/api/post-upload?client=invalid-client',token=self.at,raw=b'bad',extra={'Content-Type':'application/octet-stream'})[0],415)
        with patch.object(social,'USER_QUOTA',1):
            code,r=self.request('/api/post-upload?client=quota-post-client',token=self.at,raw=self.sample(),extra={'Content-Type':'image/jpeg'})
            self.assertEqual(code,413,r)
        with s.db() as c:self.assertEqual(c.execute('SELECT count(*) FROM congochat_posts WHERE user_id=?',(self.a['id'],)).fetchone()[0],0)

    def test_video_signals_authorization_retry_cursor_and_heartbeat(self):
        tid=self.thread();code,r=self.request('/api/call',dict(thread_id=tid,mode='video'),self.at);self.assertEqual(code,200);cid=r['id']
        data=dict(call_id=cid,cursor=0,signals=[])
        self.assertEqual(self.request('/api/rtc',data,self.ct)[0],404)
        signal={'id':'offer-client-12345','payload':{'type':'offer','sdp':'v=0\r\n'}}
        self.assertEqual(self.request('/api/rtc',dict(data,signals=[signal]),self.at)[0],409)
        self.request('/api/call-state',dict(call_id=cid,state='accepted'),self.bt)
        self.assertEqual(self.request('/api/rtc',dict(data,signals=[signal]),self.at)[0],200)
        self.assertEqual(self.request('/api/rtc',dict(data,signals=[signal]),self.at)[0],200)
        r=self.request('/api/rtc',data,self.bt)[1];self.assertEqual(len(r['signals']),1);self.assertFalse(r['caller'])
        self.assertEqual(self.request('/api/rtc',dict(data,cursor=r['cursor']),self.bt)[1]['signals'],[])
        self.assertEqual(self.request('/api/rtc',data,self.at)[1]['signals'],[])
        with s.db() as c:
            row=f.call_for(c,self.a['id'],cid);self.assertEqual(row['mode'],'video');self.assertGreater(row['caller_seen'],0)
        self.request('/api/call-state',dict(call_id=cid,state='ended'),self.at)
        self.assertEqual(self.request('/api/rtc',data,self.bt)[1]['state'],'ended')

    def test_message_edit_window_is_server_enforced(self):
        tid=self.thread();r=self.request('/api/messages',dict(thread_id=tid,body='initial',client_id='edit-window-12345'),self.at)[1];mid=r['message']['id'];created=r['message']['created_at']
        with patch.object(s,'now',return_value=created+900):self.assertEqual(self.request('/api/edit',dict(message_id=mid,body='à la limite'),self.at)[0],200)
        with patch.object(s,'now',return_value=created+901):self.assertEqual(self.request('/api/edit',dict(message_id=mid,body='trop tard'),self.at)[0],400)

if __name__=='__main__':unittest.main()
