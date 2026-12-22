"""Delivery/privacy invariants and native authentication over real Wanet TLS."""
import hashlib
import http.client
import json
from pathlib import Path
import socket
import ssl
import struct
import tempfile
import threading
import unittest
from urllib.parse import parse_qs,urlsplit
from unittest.mock import patch
from http.server import ThreadingHTTPServer
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import wanet_web as web
import wanet_registry as registry
from services.platform import store as s
from services.congochat import store as f
from test_accounts_console import Browser

class CongoChatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original=registry.DATABASE;cls.temp=tempfile.TemporaryDirectory();registry.DATABASE=Path(cls.temp.name)/'registry.db';s.initialize()
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),web.Handler)
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);context.load_cert_chain(web.PKI/'wanet-platform.crt',web.PKI/'wanet-platform.key')
        cls.server.socket=context.wrap_socket(cls.server.socket,server_side=True);threading.Thread(target=cls.server.serve_forever,daemon=True).start()
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();registry.DATABASE=cls.original;cls.temp.cleanup()
    def setUp(self):
        with s.db(True) as c:c.execute('DELETE FROM login_limits')
        self.a,self.at,self.ab=self.account();self.b,self.bt,self.bb=self.account();self.c,self.ct,self.cb=self.account()
    def request(self,path,data=None,token='',raw=None,extra=None):
        context=ssl.create_default_context(cafile=str(web.PKI/'congonet-ca.crt'))
        c=http.client.HTTPSConnection('congochat.wanet.com',self.server.server_port,context=context,timeout=15)
        c._create_connection=lambda address,timeout,source_address=None:socket.create_connection(('127.0.0.1',address[1]),timeout)
        headers={'Host':'congochat.wanet.com','Authorization':'Bearer '+token}
        if data is not None:headers['Content-Type']='application/json'
        headers.update(extra or {})
        c.request('POST' if data is not None or raw is not None else 'GET',path,body=raw if raw is not None else json.dumps(data).encode() if data is not None else None,headers=headers)
        r=c.getresponse();payload=r.read();status=r.status;typ=r.getheader('Content-Type');c.close();return status,json.loads(payload) if 'application/json' in typ else payload
    def account(self):
        browser=Browser(self.server);name='fc'+s.uid().replace('_','').replace('-','').lower()[:12];info=browser.register(name)
        verifier=s.uid()+s.uid();status,value,_=browser.request('compte.wanet.com','/api/account/authorize',{'audience':'congochat.android','state':s.digest(s.uid()),'challenge':s.digest(verifier)})
        self.assertEqual(status,200);u=urlsplit(value['redirect']);self.assertEqual(u.scheme,'congochat');code=parse_qs(u.query)['code'][0]
        status,result=self.request('/api/token',{'code':code,'verifier':verifier});self.assertEqual(status,200,result)
        self.assertEqual(self.request('/api/token',{'code':code,'verifier':verifier})[0],403)
        return dict(id=info['user']['user_id'],username=name),result['token'],browser
    def thread(self,group=False):
        data={'usernames':[self.b['username']]+([self.c['username']] if group else []),'group':group,'title':'Équipe'}
        status,result=self.request('/api/threads',data,self.at);self.assertEqual(status,200,result);return result['id']
    def test_auth_revocation_and_origin(self):
        self.assertEqual(self.request('/api/sync')[0],401)
        self.assertEqual(self.request('/api/sync',token=self.at,extra={'Origin':'https://evil.wanet.com'})[0],403)
        self.ab.request('compte.wanet.com','/api/account/logout',{})
        self.assertEqual(self.request('/api/sync',token=self.at)[0],401)
    def test_web_account_exchange_and_message_window(self):
        verifier=s.uid()+s.uid();challenge=s.digest(verifier)
        status,value,_=self.ab.request('compte.wanet.com','/api/account/authorize',{'audience':'congochat.wanet.com','state':s.digest(verifier+':state'),'challenge':challenge})
        self.assertEqual(status,200,value);self.assertTrue(value['redirect'].startswith('https://congochat.wanet.com/callback?'))
        status,web_session=self.request('/api/token',{'code':parse_qs(urlsplit(value['redirect']).query)['code'][0],'verifier':verifier},extra={'Origin':'https://congochat.wanet.com'})
        self.assertEqual(status,200,web_session)
        tid=self.thread();payload={'thread_id':tid,'body':'Message web','client_id':'web-client-001'}
        self.assertEqual(self.request('/api/messages',payload,web_session['token'])[0],200)
        status,history=self.request(f'/api/thread/{tid}/messages',token=self.bt)
        self.assertEqual(status,200);self.assertEqual(history['messages'][0]['body'],'Message web')
        self.assertEqual(self.request(f'/api/thread/{tid}/messages',token=self.ct)[0],404)
        self.assertEqual(self.request('/api/sync',token=web_session['token'],extra={'Origin':'https://evil.example'})[0],403)
    def test_text_idempotence_private_receipts_and_local_delivery(self):
        tid=self.thread();data={'thread_id':tid,'body':'bonjour privé','client_id':'text-client-123'}
        status,result=self.request('/api/messages',data,self.at);self.assertEqual(status,200);mid=result['message']['id']
        self.assertEqual(self.request('/api/messages',data,self.at)[1]['message']['id'],mid)
        self.assertEqual(self.request('/api/messages',dict(data,client_id='wrong-client'),self.ct)[0],404)
        events=self.request('/api/sync',token=self.bt)[1]['events'];self.assertEqual(events[-1]['message']['body'],'bonjour privé')
        self.assertEqual(self.request('/api/ack',{'message_id':mid},self.ct)[0],404)
        self.assertEqual(self.request('/api/ack',{'message_id':mid,'read':True},self.bt)[0],200)
        with s.db() as c:
            self.assertEqual(c.execute('SELECT body FROM congochat_messages WHERE id=?',(mid,)).fetchone()[0],'')
            receipt=c.execute('SELECT * FROM congochat_receipts WHERE message_id=?',(mid,)).fetchone();self.assertIsNotNone(receipt['read_at'])
        self.assertEqual(self.request('/api/edit',{'message_id':mid,'body':'modifié'},self.bt)[0],403)
        self.assertEqual(self.request('/api/edit',{'message_id':mid,'body':'modifié'},self.at)[0],200)
        self.assertEqual(self.request('/api/delete',{'message_id':mid},self.at)[0],200)
    def test_group_media_deleted_only_after_all_verified_downloads(self):
        tid=self.thread(True);payload=b'video-test'*10000
        status,value=self.request('/api/upload?thread='+tid+'&client=media-unique-123&name=video.mp4',token=self.at,raw=payload,extra={'Content-Type':'video/mp4'})
        self.assertEqual(status,201,value);mid=value['message']['id'];sha=hashlib.sha256(payload).hexdigest()
        self.assertEqual(self.request('/api/media/'+mid,token=self.bt),(200,payload))
        self.assertEqual(self.request('/api/ack',{'message_id':mid,'downloaded':True,'sha256':'bad'},self.bt)[0],400)
        self.assertEqual(self.request('/api/ack',{'message_id':mid,'downloaded':True,'sha256':sha},self.bt)[0],200)
        self.assertEqual(self.request('/api/media/'+mid,token=self.ct),(200,payload))
        self.assertTrue((f.media_root()/mid).is_file())
        self.assertEqual(self.request('/api/ack',{'message_id':mid,'downloaded':True,'sha256':sha},self.ct)[0],200)
        self.assertFalse((f.media_root()/mid).exists());self.assertEqual(self.request('/api/media/'+mid,token=self.bt)[0],410)
    def test_media_member_checks_and_no_delete_on_http_get(self):
        tid=self.thread();status,value=self.request('/api/upload?thread='+tid+'&client=private-media-123&name=image.jpg',token=self.at,raw=b'photo',extra={'Content-Type':'image/jpeg'});mid=value['message']['id']
        self.assertEqual(self.request('/api/media/'+mid,token=self.ct)[0],404)
        self.assertEqual(self.request('/api/media/'+mid,token=self.bt)[0],200)
        self.assertTrue((f.media_root()/mid).exists())
    def test_presence_status_expiry_and_block(self):
        tid=self.thread();self.request('/api/presence',{'thread_id':tid,'typing':True},self.at)
        result=self.request('/api/sync',token=self.bt)[1];p=next(p for p in result['threads'][0]['members'] if p['id']==self.a['id']);self.assertGreater(p['typing_at'],0)
        status,st=self.request('/api/status',{'body':'Un moment partagé'},self.at);self.assertEqual(status,200)
        self.assertEqual(len(self.request('/api/sync',token=self.bt)[1]['statuses']),1);self.assertEqual(len(self.request('/api/sync',token=self.ct)[1]['statuses']),0)
        self.assertEqual(self.request('/api/status-delete',{'status_id':st['id']},self.bt)[0],403)
        self.request('/api/block',{'user_id':self.a['id']},self.bt)
        self.assertEqual(self.request('/api/messages',{'thread_id':tid,'body':'non','client_id':'blocked-message'},self.at)[0],403)
        self.assertEqual(self.request('/api/call',{'thread_id':tid},self.at)[0],403)
        with patch.object(s,'now',return_value=s.now()+86401):self.assertEqual(self.request('/api/sync',token=self.bt)[0],401)
    def test_call_transitions_and_audio_roundtrip(self):
        tid=self.thread();status,r=self.request('/api/call',{'thread_id':tid},self.at);self.assertEqual(status,200);cid=r['id']
        self.assertEqual(self.request('/api/call-state',{'call_id':cid,'state':'accepted'},self.at)[0],409)
        self.assertEqual(self.request('/api/call-state',{'call_id':cid,'state':'accepted'},self.ct)[0],404)
        self.assertEqual(self.request('/api/call-state',{'call_id':cid,'state':'accepted'},self.bt)[0],200)
        sockets=[]
        try:
            for token in (self.at,self.bt):
                ctx=ssl.create_default_context(cafile=str(web.PKI/'congonet-ca.crt'));conn=ctx.wrap_socket(socket.create_connection(('127.0.0.1',self.server.server_port)),server_hostname='congochat.wanet.com');conn.settimeout(5)
                conn.sendall(('GET /api/audio/'+cid+' HTTP/1.1\r\nHost: congochat.wanet.com\r\nAuthorization: Bearer '+token+'\r\n\r\n').encode());header=b''
                while not header.endswith(b'\r\n\r\n'):header+=conn.recv(1)
                self.assertIn(b'101 Switching Protocols',header);sockets.append(conn)
            frame=struct.pack('!H',640)+b'\x01\x00'*320;sockets[0].sendall(frame)
            received=b''
            while len(received)<len(frame):received+=sockets[1].recv(len(frame)-len(received))
            self.assertEqual(received,frame)
            sockets[1].sendall(frame);received=b''
            while len(received)<len(frame):received+=sockets[0].recv(len(frame)-len(received))
            self.assertEqual(received,frame)
        finally:
            for conn in sockets:conn.close()
        self.request('/api/call-state',{'call_id':cid,'state':'ended'},self.at)

    def test_call_sync_reports_live_callee_presence_respecting_privacy(self):
        tid=self.thread();cid=self.request('/api/call',{'thread_id':tid},self.at)[1]['id']
        self.request('/api/sync',token=self.bt)
        calls=self.request('/api/sync',token=self.at)[1]['calls']
        self.assertTrue(next(call for call in calls if call['id']==cid)['callee_online'])
        self.request('/api/privacy',{'presence_visibility':'nobody'},self.bt)
        calls=self.request('/api/sync',token=self.at)[1]['calls']
        self.assertFalse(next(call for call in calls if call['id']==cid)['callee_online'])

    def test_call_history_records_when_callee_answers(self):
        tid=self.thread();cid=self.request('/api/call',{'thread_id':tid},self.at)[1]['id']
        self.assertEqual(self.request('/api/call-state',{'call_id':cid,'state':'accepted'},self.bt)[0],200)
        calls=self.request('/api/sync',token=self.at)[1]['calls']
        self.assertGreater(next(call for call in calls if call['id']==cid)['accepted_at'],0)

    def test_edit_ack_revision_prevents_erasing_unread_edit(self):
        tid=self.thread();mid=self.request('/api/messages',{'thread_id':tid,'body':'original','client_id':'revision-unique'},self.at)[1]['message']['id']
        self.request('/api/edit',{'message_id':mid,'body':'correction'},self.at)
        self.assertTrue(self.request('/api/ack',{'message_id':mid,'revision':0},self.bt)[1]['stale'])
        with s.db() as c:self.assertEqual(f.message(c,mid)['body'],'correction')
        self.request('/api/ack',{'message_id':mid,'revision':1},self.bt)
        with s.db() as c:self.assertEqual(f.message(c,mid)['body'],'')
    def test_group_owner_permissions_and_membership_revocation(self):
        tid=self.thread(True)
        self.assertEqual(self.request('/api/group',{'thread_id':tid,'action':'rename','title':'Nouveau'},self.bt)[0],403)
        self.assertEqual(self.request('/api/group',{'thread_id':tid,'action':'rename','title':'Nouveau'},self.at)[0],200)
        self.request('/api/messages',{'thread_id':tid,'client_id':'group-permission','body':'message groupe'},self.at)
        self.assertEqual(self.request('/api/group',{'thread_id':tid,'action':'remove','user_id':self.c['id']},self.at)[0],200)
        data=self.request('/api/sync',token=self.ct)[1];self.assertEqual(data['threads'],[]);self.assertEqual(data['events'],[])
        self.assertEqual(self.request('/api/messages',{'thread_id':tid,'client_id':'removed-message','body':'non'},self.ct)[0],404)
    def test_retention_worker_expires_media_status_and_calls(self):
        tid=self.thread();status,value=self.request('/api/upload?thread='+tid+'&client=expiry-media-123&name=video.mp4',token=self.at,raw=b'expire',extra={'Content-Type':'video/mp4'});mid=value['message']['id']
        sid=self.request('/api/status',{'body':'éphémère'},self.at)[1]['id']
        cid=self.request('/api/call',{'thread_id':tid},self.at)[1]['id']
        with patch.object(s,'now',return_value=s.now()+f.RETENTION+1),patch.object(f,'_last_cleanup',0):f.cleanup()
        self.assertFalse((f.media_root()/mid).exists())
        with s.db() as c:
            self.assertIsNone(c.execute('SELECT 1 FROM congochat_statuses WHERE id=?',(sid,)).fetchone())
            self.assertEqual(c.execute('SELECT state FROM congochat_calls WHERE id=?',(cid,)).fetchone()[0],'ended')
    def test_backups_exclude_temporary_content_and_mobile_tokens(self):
        import sqlite3
        tid=self.thread();mid=self.request('/api/messages',{'thread_id':tid,'body':'pas dans sauvegarde','client_id':'backup-private'},self.at)[1]['message']['id']
        self.request('/api/status',{'body':'statut privé'},self.at)
        snapshot=s.backup()
        self.assertFalse(b'pas dans sauvegarde' in snapshot.read_bytes(), 'La sauvegarde conserve un corps temporaire')
        with sqlite3.connect(snapshot) as c:
            self.assertEqual(c.execute('SELECT body FROM congochat_messages WHERE id=?',(mid,)).fetchone()[0],'')
            self.assertEqual(c.execute('SELECT count(*) FROM congochat_tokens').fetchone()[0],0)
            self.assertEqual(c.execute('SELECT count(*) FROM congochat_statuses').fetchone()[0],0)
        with s.db() as c:self.assertEqual(f.message(c,mid)['body'],'pas dans sauvegarde')
    def audio_link(self,token,cid):
        ctx=ssl.create_default_context(cafile=str(web.PKI/'congonet-ca.crt'))
        conn=ctx.wrap_socket(socket.create_connection(('127.0.0.1',self.server.server_port)),server_hostname='congochat.wanet.com');conn.settimeout(15)
        conn.sendall(('GET /api/audio/'+cid+' HTTP/1.1\r\nHost: congochat.wanet.com\r\nUpgrade: CongoChatAudio/2\r\nAuthorization: Bearer '+token+'\r\n\r\n').encode());header=b''
        while not header.endswith(b'\r\n\r\n'):header+=conn.recv(1)
        self.assertIn(b'101 Switching Protocols',header)
        return conn
    def next_frame(self,conn):
        def read(n):
            data=b''
            while len(data)<n:
                part=conn.recv(n-len(data))
                if not part:raise EOFError('Audio fermé prématurément')
                data+=part
            return data
        while True:
            size=struct.unpack('!H',read(2))[0]
            if size:return read(size)
    def test_audio_survives_silence_fragmentation_and_reconnect(self):
        import time
        tid=self.thread();cid=self.request('/api/call',{'thread_id':tid},self.at)[1]['id'];self.request('/api/call-state',{'call_id':cid,'state':'accepted'},self.bt)
        left=self.audio_link(self.at,cid);right=self.audio_link(self.bt,cid);replacement=None
        try:
            # Reproduces the previous five-second idle cutoff before both devices are ready.
            time.sleep(7)
            samples=b'\x23\x01'*320;packet=struct.pack('!H',len(samples))+samples
            left.sendall(packet[:1]);time.sleep(.03);left.sendall(packet[1:200]);time.sleep(.03);left.sendall(packet[200:])
            self.assertEqual(self.next_frame(right),samples)
            right.sendall(packet);self.assertEqual(self.next_frame(left),samples)
            replacement=self.audio_link(self.at,cid)
            replacement.sendall(packet);self.assertEqual(self.next_frame(right),samples)
            right.sendall(packet);self.assertEqual(self.next_frame(replacement),samples)
            with s.db() as c:self.assertEqual(f.call_for(c,self.a['id'],cid)['state'],'accepted')
        finally:
            left.close();right.close()
            if replacement:replacement.close()
            self.request('/api/call-state',{'call_id':cid,'state':'ended'},self.at)
    def test_audio_continuous_duplex_one_minute(self):
        import time
        tid=self.thread();cid=self.request('/api/call',{'thread_id':tid},self.at)[1]['id'];self.request('/api/call-state',{'call_id':cid,'state':'accepted'},self.bt)
        left=self.audio_link(self.at,cid);right=self.audio_link(self.bt,cid)
        try:
            start=time.monotonic();frames=0
            while time.monotonic()-start<60:
                pcm=struct.pack('<h',frames%30000)*320;packet=struct.pack('!H',640)+pcm
                left.sendall(packet);right.sendall(packet)
                self.assertEqual(self.next_frame(left),pcm);self.assertEqual(self.next_frame(right),pcm)
                frames+=1;time.sleep(.02)
            self.assertGreater(frames,100)
            with s.db() as c:self.assertEqual(f.call_for(c,self.a['id'],cid)['state'],'accepted')
        finally:
            left.close();right.close();self.request('/api/call-state',{'call_id':cid,'state':'ended'},self.at)
    def test_profile_avatar_and_server_side_privacy(self):
        tid=self.thread()
        result=self.request('/api/profile',{'display_name':'Alice locale','about':'Bonjour Wanet'},self.at)
        self.assertEqual(result[0],200);self.assertEqual(result[1]['user']['display_name'],'Alice locale')
        avatar=b'\xff\xd8\xff'+b'jpeg-fixture'*20+b'\xff\xd9'
        self.assertEqual(self.request('/api/avatar',token=self.at,raw=avatar,extra={'Content-Type':'image/jpeg'})[0],200)
        self.assertEqual(self.request('/api/avatar/'+self.a['id'],token=self.bt),(200,avatar))
        self.assertEqual(self.request('/api/avatar/'+self.a['id'],token=self.ct)[0],404)
        self.request('/api/presence',{'thread_id':tid,'typing':True},self.at)
        self.request('/api/status',{'body':'statut privé'},self.at)
        self.assertEqual(self.request('/api/privacy',{'presence_visibility':'nobody','avatar_visibility':'nobody','status_visibility':'nobody','read_receipts':False},self.at)[0],200)
        data=self.request('/api/sync',token=self.bt)[1];peer=next(p for p in data['threads'][0]['members'] if p['id']==self.a['id'])
        self.assertIsNone(peer['seen_at']);self.assertEqual(peer['typing_at'],0);self.assertEqual(peer['avatar_version'],'');self.assertEqual(peer['about'],'');self.assertEqual(data['statuses'],[])
        self.assertEqual(self.request('/api/avatar/'+self.a['id'],token=self.bt)[0],404)
        self.assertEqual(self.request('/api/avatar/'+self.a['id'],token=self.at)[0],200)
        self.assertEqual(self.request('/api/privacy',{'read_receipts':'false'},self.at)[0],400)
    def test_audio_listened_receipt_requires_download_and_respects_privacy(self):
        tid=self.thread();payload=b'vocal';status,value=self.request('/api/upload?thread='+tid+'&client=voice-quality-test&name=Vocal.m4a&caption=Bonjour',token=self.at,raw=payload,extra={'Content-Type':'audio/mp4'})
        self.assertEqual(status,201);m=value['message'];mid=m['id'];self.assertEqual(m['body'],'Bonjour')
        self.request('/api/ack',{'message_id':mid,'played':True},self.bt)
        with s.db() as c:self.assertIsNone(f.message(c,mid)['receipts'][0]['played_at'])
        self.request('/api/ack',{'message_id':mid,'downloaded':True,'sha256':m['sha256'],'played':True,'read':True},self.bt)
        with s.db() as c:self.assertIsNotNone(f.message(c,mid)['receipts'][0]['played_at'])
        self.request('/api/privacy',{'read_receipts':False},self.bt)
        with s.db() as c:self.assertIsNone(f.message(c,mid,self.a['id'])['receipts'][0]['played_at'])
    def test_one_missing_call_participant_expires_despite_other_heartbeat(self):
        tid=self.thread();cid=self.request('/api/call',{'thread_id':tid},self.at)[1]['id'];self.request('/api/call-state',{'call_id':cid,'state':'accepted'},self.bt)
        with s.db(True) as c:c.execute('UPDATE congochat_calls SET callee_seen=?,caller_seen=?,updated_at=? WHERE id=?',(s.now()-46,s.now(),s.now(),cid))
        with patch.object(f,'_last_cleanup',0):f.cleanup()
        with s.db() as c:self.assertEqual(f.call_for(c,self.a['id'],cid)['state'],'ended')
    def test_slow_session_check_does_not_block_audio_io(self):
        import time
        tid=self.thread();cid=self.request('/api/call',{'thread_id':tid},self.at)[1]['id'];self.request('/api/call-state',{'call_id':cid,'state':'accepted'},self.bt)
        left=self.audio_link(self.at,cid);right=self.audio_link(self.bt,cid)
        hold=threading.Event();entered=threading.Event();original=f.authenticate
        def slow(token):
            entered.set();hold.wait(8);return original(token)
        try:
            with patch.object(f,'authenticate',side_effect=slow):
                self.assertTrue(entered.wait(4))
                left.settimeout(3);right.settimeout(3)
                pcm=b'\x42\x00'*320;packet=struct.pack('!H',640)+pcm
                left.sendall(packet);right.sendall(packet)
                self.assertEqual(self.next_frame(left),pcm);self.assertEqual(self.next_frame(right),pcm)
                hold.set()
        finally:
            hold.set();left.close();right.close();self.request('/api/call-state',{'call_id':cid,'state':'ended'},self.at)
