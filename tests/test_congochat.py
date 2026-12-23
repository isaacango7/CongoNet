"""CongoChat : discussions conservées, confidentialité, groupes, statuts et appels, sur le vrai TLS Wanet."""
import hashlib
import http.client
import json
from pathlib import Path
import socket
import ssl
import tempfile
import threading
import time
import unittest
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch
from http.server import ThreadingHTTPServer
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import wanet_web as web
import wanet_registry as registry
from services.platform import store as s
from services.congochat import store as f
from test_accounts_console import Browser


class CongoChatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = registry.DATABASE
        cls.temp = tempfile.TemporaryDirectory()
        registry.DATABASE = Path(cls.temp.name) / 'registry.db'
        s.initialize()
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), web.Handler)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(web.PKI / 'wanet-platform.crt', web.PKI / 'wanet-platform.key')
        cls.server.socket = context.wrap_socket(cls.server.socket, server_side=True)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        registry.DATABASE = cls.original
        cls.temp.cleanup()

    def setUp(self):
        with s.db(True) as c:
            c.execute('DELETE FROM login_limits')
        self.a, self.at, self.ab = self.account()
        self.b, self.bt, self.bb = self.account()
        self.c, self.ct, self.cb = self.account()

    def request(self, path, data=None, token='', raw=None, extra=None, full=False):
        context = ssl.create_default_context(cafile=str(web.PKI / 'congonet-ca.crt'))
        c = http.client.HTTPSConnection('congochat.wanet.com', self.server.server_port, context=context, timeout=40)
        c._create_connection = lambda address, timeout, source_address=None: socket.create_connection(('127.0.0.1', address[1]), timeout)
        headers = {'Host': 'congochat.wanet.com'}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        if data is not None:
            headers['Content-Type'] = 'application/json'
        headers.update(extra or {})
        c.request('POST' if data is not None or raw is not None else 'GET', path, body=raw if raw is not None else json.dumps(data).encode() if data is not None else None, headers=headers)
        r = c.getresponse()
        payload = r.read()
        value = json.loads(payload) if 'application/json' in (r.getheader('Content-Type') or '') else payload
        c.close()
        return (r.status, value, r) if full else (r.status, value)

    def login(self, browser):
        """Un nouvel appareil du même compte : échange d'un code Wanet Compte contre un jeton CongoChat."""
        verifier = s.uid() + s.uid()
        status, value, _ = browser.request('compte.wanet.com', '/api/account/authorize', {'audience': 'congochat.wanet.com', 'state': s.digest(s.uid()), 'challenge': s.digest(verifier)})
        self.assertEqual(status, 200, value)
        self.assertTrue(value['redirect'].startswith('https://congochat.wanet.com/callback?'))
        code = parse_qs(urlsplit(value['redirect']).query)['code'][0]
        status, result, response = self.request('/api/token', {'code': code, 'verifier': verifier}, full=True)
        self.assertEqual(status, 200, result)
        self.assertEqual(self.request('/api/token', {'code': code, 'verifier': verifier})[0], 403)
        self.cookie = response.getheader('Set-Cookie')
        return result

    def account(self):
        browser = Browser(self.server)
        name = 'cc' + s.uid().replace('_', '').replace('-', '').lower()[:12]
        info = browser.register(name)
        return dict(id=info['user']['user_id'], username=name), self.login(browser)['token'], browser

    def thread(self, group=False):
        data = {'usernames': [self.b['username']] + ([self.c['username']] if group else []), 'group': group, 'title': 'Équipe'}
        status, result = self.request('/api/threads', data, self.at)
        self.assertEqual(status, 200, result)
        return result['id']

    def send(self, tid, body, token=None, **more):
        status, result = self.request('/api/messages', dict(thread_id=tid, body=body, client_id='client-' + s.uid(), **more), token or self.at)
        self.assertEqual(status, 200, result)
        return result['message']

    def view(self, token, tid):
        return next(t for t in self.request('/api/sync?cursor=-1', token=token)[1]['threads'] if t['id'] == tid)

    def history(self, token, tid, extra=''):
        return self.request(f'/api/thread/{tid}/messages' + extra, token=token)[1]

    # ------------------------------------------------------------ session
    def test_session_origin_revocation_and_media_cookie(self):
        self.assertEqual(self.request('/api/sync')[0], 401)
        self.assertEqual(self.request('/api/sync', token=self.at, extra={'Origin': 'https://evil.wanet.com'})[0], 403)
        tid = self.thread()
        status, value = self.request('/api/upload?thread=' + tid + '&client=cookie-media-1&name=photo.jpg', token=self.at, raw=b'photo', extra={'Content-Type': 'image/jpeg'})
        self.assertEqual(status, 201, value)
        mid = value['message']['id']
        fresh = self.login(self.ab)
        self.assertIn('HttpOnly', self.cookie)
        self.assertIn('SameSite=Strict', self.cookie)
        cookie = {'Cookie': self.cookie.split(';')[0]}
        # Le cookie affiche les médias, il ne permet aucune action ni lecture de discussion.
        self.assertEqual(self.request('/api/media/' + mid, extra=cookie), (200, b'photo'))
        self.assertEqual(self.request('/api/sync', extra=cookie)[0], 401)
        self.assertEqual(self.request('/api/messages', {'thread_id': tid, 'body': 'x', 'client_id': 'cookie-post-1'}, extra=cookie)[0], 401)
        self.assertEqual(self.request('/api/logout', {}, fresh['token'])[0], 200)
        self.assertEqual(self.request('/api/sync', token=fresh['token'])[0], 401)
        self.ab.request('compte.wanet.com', '/api/account/logout', {})
        self.assertEqual(self.request('/api/sync', token=self.at)[0], 401)

    # ------------------------------------------------------------ messages
    def test_history_is_kept_for_every_device(self):
        tid = self.thread()
        first = self.send(tid, 'bonjour')
        data = {'thread_id': tid, 'body': 'idempotent', 'client_id': 'same-client-id'}
        mid = self.request('/api/messages', data, self.at)[1]['message']['id']
        self.assertEqual(self.request('/api/messages', data, self.at)[1]['message']['id'], mid)
        self.assertEqual(self.request('/api/messages', dict(data, client_id='stranger-01'), self.ct)[0], 404)
        self.assertEqual(self.view(self.bt, tid)['unread'], 2)
        self.assertEqual(self.request('/api/read', {'thread_id': tid}, self.bt)[0], 200)
        self.assertEqual(self.view(self.bt, tid)['unread'], 0)
        # Lu et distribué : le texte reste disponible, y compris sur un second appareil.
        second_device = self.login(self.bb)['token']
        messages = self.history(second_device, tid)['messages']
        self.assertEqual([m['body'] for m in messages], ['bonjour', 'idempotent'])
        receipt = self.history(self.at, tid)['messages'][0]['receipts'][0]
        self.assertTrue(receipt['delivered_at'] and receipt['read_at'])
        self.assertEqual(self.history(self.ct, tid).get('error'), 'Discussion inaccessible.')
        self.assertEqual(first['seq'], messages[0]['seq'])

    def test_pagination_and_search(self):
        tid = self.thread()
        for index in range(7):
            self.send(tid, f'message numéro {index}')
        page = self.history(self.bt, tid, '?limit=3')
        self.assertEqual([m['body'][-1] for m in page['messages']], ['4', '5', '6'])
        self.assertTrue(page['has_more'])
        older = self.history(self.bt, tid, f'?limit=10&before={page["messages"][0]["seq"]}')
        self.assertEqual([m['body'][-1] for m in older['messages']], ['0', '1', '2', '3'])
        self.assertFalse(older['has_more'])
        found = self.request('/api/search?q=num%C3%A9ro%205', token=self.bt)[1]['messages']
        self.assertEqual([m['body'] for m in found], ['message numéro 5'])
        self.assertEqual(self.request('/api/search?q=num%C3%A9ro', token=self.ct)[1]['messages'], [])

    def test_read_receipts_respect_privacy(self):
        tid = self.thread()
        self.request('/api/privacy', {'read_receipts': False}, self.bt)
        self.send(tid, 'discret')
        self.request('/api/read', {'thread_id': tid}, self.bt)
        receipt = self.history(self.at, tid)['messages'][0]['receipts'][0]
        self.assertTrue(receipt['delivered_at'])
        self.assertIsNone(receipt['read_at'])
        self.assertEqual(self.view(self.bt, tid)['unread'], 0)

    def test_delivered_ack_and_sync_events(self):
        tid = self.thread()
        cursor = self.request('/api/sync?cursor=-1', token=self.bt)[1]['cursor']
        message = self.send(tid, 'à distribuer')
        result = self.request(f'/api/sync?cursor={cursor}', token=self.bt)[1]
        self.assertEqual(result['events'][-1]['message']['body'], 'à distribuer')
        self.assertEqual(self.request('/api/delivered', {'message_ids': [message['id']]}, self.bt)[0], 200)
        self.assertEqual(self.request('/api/delivered', {'message_ids': [message['id']]}, self.ct)[0], 200)
        receipt = self.history(self.at, tid)['messages'][0]['receipts'][0]
        self.assertTrue(receipt['delivered_at'])
        self.assertIsNone(receipt['read_at'])

    def test_long_poll_wakes_on_new_message(self):
        tid = self.thread()
        cursor = self.request('/api/sync?cursor=-1', token=self.bt)[1]['cursor']
        threading.Timer(0.6, lambda: self.send(tid, 'réveil')).start()
        started = time.monotonic()
        result = self.request(f'/api/sync?cursor={cursor}&wait=25', token=self.bt)[1]
        self.assertLess(time.monotonic() - started, 8)
        self.assertEqual(result['events'][-1]['message']['body'], 'réveil')

    def test_reply_reaction_star_and_edit(self):
        tid = self.thread()
        first = self.send(tid, 'question ?')
        answer = self.send(tid, 'réponse', self.bt, reply_to=first['id'])
        self.assertEqual(answer['reply']['body'], 'question ?')
        self.assertEqual(self.request('/api/messages', {'thread_id': tid, 'body': 'x', 'client_id': 'bad-reply-01', 'reply_to': 'inconnu'}, self.at)[0], 400)
        self.assertEqual(self.request('/api/react', {'message_id': first['id'], 'emoji': '👍'}, self.bt)[0], 200)
        self.assertEqual(self.request('/api/react', {'message_id': first['id'], 'emoji': '❤️'}, self.bt)[0], 200)
        self.assertEqual(self.request('/api/react', {'message_id': first['id'], 'emoji': '👍'}, self.ct)[0], 404)
        seen = self.history(self.at, tid)['messages'][0]
        self.assertEqual(seen['reactions'], [{'user_id': self.b['id'], 'emoji': '❤️'}])
        self.request('/api/react', {'message_id': first['id'], 'emoji': ''}, self.bt)
        self.assertEqual(self.history(self.at, tid)['messages'][0]['reactions'], [])
        self.request('/api/star', {'message_id': first['id']}, self.bt)
        self.assertEqual([m['id'] for m in self.request('/api/starred', token=self.bt)[1]['messages']], [first['id']])
        self.assertEqual(self.request('/api/starred', token=self.at)[1]['messages'], [])
        self.request('/api/star', {'message_id': first['id'], 'starred': False}, self.bt)
        self.assertEqual(self.request('/api/starred', token=self.bt)[1]['messages'], [])
        self.assertEqual(self.request('/api/edit', {'message_id': first['id'], 'body': 'pirate'}, self.bt)[0], 403)
        self.assertEqual(self.request('/api/edit', {'message_id': first['id'], 'body': 'question modifiée ?'}, self.at)[0], 200)
        edited = self.history(self.bt, tid)['messages'][0]
        self.assertEqual(edited['body'], 'question modifiée ?')
        self.assertTrue(edited['edited_at'])
        with patch.object(s, 'now', return_value=first['created_at'] + 901):
            self.assertEqual(self.request('/api/edit', {'message_id': first['id'], 'body': 'trop tard'}, self.at)[0], 400)

    def test_delete_for_me_and_for_everyone(self):
        tid = self.thread()
        one, two = self.send(tid, 'un'), self.send(tid, 'deux')
        self.assertEqual(self.request('/api/hide', {'message_ids': [one['id']]}, self.bt)[0], 200)
        self.assertEqual([m['body'] for m in self.history(self.bt, tid)['messages']], ['deux'])
        self.assertEqual([m['body'] for m in self.history(self.at, tid)['messages']], ['un', 'deux'])
        self.assertEqual(self.request('/api/delete', {'message_id': two['id']}, self.bt)[0], 403)
        self.assertEqual(self.request('/api/delete', {'message_id': two['id']}, self.at)[0], 200)
        gone = self.history(self.bt, tid)['messages'][0]
        self.assertTrue(gone['deleted_at'])
        self.assertEqual(gone['body'], '')

    def test_forward_copies_text_and_media(self):
        source, target = self.thread(), self.thread(True)
        text = self.send(source, 'à transférer', self.bt)
        status, value = self.request('/api/upload?thread=' + source + '&client=forward-media-1&name=image.jpg&caption=vue', token=self.bt, raw=b'pixels', extra={'Content-Type': 'image/jpeg'})
        media = value['message']
        status, result = self.request('/api/forward', {'message_ids': [text['id'], media['id']], 'thread_ids': [target]}, self.at)
        self.assertEqual(status, 200, result)
        copies = result['messages']
        self.assertEqual([m['body'] for m in copies], ['à transférer', 'vue'])
        self.assertTrue(all(m['forwarded'] and m['sender_id'] == self.a['id'] for m in copies))
        self.assertEqual(self.request('/api/media/' + copies[1]['id'], token=self.ct), (200, b'pixels'))
        # Supprimer l'original ne retire pas la copie.
        self.request('/api/delete', {'message_id': media['id']}, self.bt)
        self.assertEqual(self.request('/api/media/' + copies[1]['id'], token=self.ct), (200, b'pixels'))
        self.assertEqual(self.request('/api/forward', {'message_ids': [text['id']], 'thread_ids': [target]}, self.ct)[0], 404)

    # ------------------------------------------------------------ médias
    def test_media_access_ranges_and_voice_notes(self):
        tid = self.thread()
        payload = bytes(range(256)) * 40
        meta = json.dumps({'voice': True, 'duration': 4, 'wave': [1, 5, 9]})
        from urllib.parse import quote
        status, value = self.request('/api/upload?thread=' + tid + '&client=voice-note-001&name=vocal.webm&meta=' + quote(meta), token=self.at, raw=payload, extra={'Content-Type': 'audio/webm;codecs=opus'})
        self.assertEqual(status, 201, value)
        message = value['message']
        self.assertEqual((message['kind'], message['mime'], message['meta']['duration']), ('audio', 'audio/webm', 4))
        self.assertEqual(self.request('/api/upload?thread=' + tid + '&client=voice-note-001&name=vocal.webm', token=self.at, raw=payload, extra={'Content-Type': 'audio/webm'})[1]['message']['id'], message['id'])
        self.assertEqual(self.request('/api/media/' + message['id'], token=self.ct)[0], 404)
        status, part, response = self.request('/api/media/' + message['id'], token=self.bt, extra={'Range': 'bytes=10-19'}, full=True)
        self.assertEqual((status, part), (206, payload[10:20]))
        self.assertEqual(response.getheader('Content-Range'), f'bytes 10-19/{len(payload)}')
        self.assertEqual(self.request('/api/media/' + message['id'], token=self.bt, extra={'Range': 'bytes=-5'})[1], payload[-5:])
        self.assertEqual(self.request('/api/media/' + message['id'], token=self.bt, extra={'Range': 'bytes=999999-'})[0], 416)
        self.assertEqual(self.request('/api/played', {'message_id': message['id']}, self.bt)[0], 200)
        self.assertTrue(self.history(self.at, tid)['messages'][0]['receipts'][0]['played_at'])
        only_media = self.history(self.bt, tid, '?kinds=image,video')['messages']
        self.assertEqual(only_media, [])
        self.assertEqual(len(self.history(self.bt, tid, '?kinds=audio')['messages']), 1)
        self.request('/api/delete', {'message_id': message['id']}, self.at)
        self.assertFalse((f.media_root() / message['id']).exists())
        self.assertEqual(self.request('/api/media/' + message['id'], token=self.bt)[0], 410)

    # ------------------------------------------------------------ réglages de discussion
    def test_pin_archive_mute_clear_and_delete(self):
        tid = self.thread()
        self.send(tid, 'ancien')
        self.assertEqual(self.request('/api/thread-settings', {'thread_id': tid, 'pinned': True, 'muted': True, 'archived': True}, self.bt)[0], 200)
        mine = self.view(self.bt, tid)['me']
        self.assertEqual((mine['pinned'], mine['muted'], mine['archived']), (True, True, True))
        self.assertFalse(self.view(self.at, tid)['me']['pinned'])
        self.assertEqual(self.request('/api/thread-settings', {'thread_id': tid, 'pinned': 'oui'}, self.bt)[0], 400)
        self.assertEqual(self.request('/api/thread-clear', {'thread_id': tid}, self.bt)[0], 200)
        self.assertEqual(self.history(self.bt, tid)['messages'], [])
        self.assertIsNone(self.view(self.bt, tid)['last'])
        self.assertEqual(len(self.history(self.at, tid)['messages']), 1)
        self.assertEqual(self.request('/api/thread-delete', {'thread_id': tid}, self.bt)[0], 200)
        self.assertFalse(any(t['id'] == tid for t in self.request('/api/sync?cursor=-1', token=self.bt)[1]['threads']))
        # Un nouveau message fait revenir la discussion, sans l'ancien historique.
        self.send(tid, 'nouveau')
        self.assertEqual([m['body'] for m in self.history(self.bt, tid)['messages']], ['nouveau'])
        self.assertEqual(self.view(self.bt, tid)['unread'], 1)
        self.assertEqual(self.request('/api/threads', {'user_ids': [self.b['id']]}, self.at)[1]['id'], tid)

    # ------------------------------------------------------------ groupes
    def test_group_roles_announcements_and_succession(self):
        tid = self.thread(True)
        roles = {m['id']: m['role'] for m in self.view(self.at, tid)['members']}
        self.assertEqual(roles, {self.a['id']: 'admin', self.b['id']: 'member', self.c['id']: 'member'})
        self.assertEqual(self.request('/api/group', {'thread_id': tid, 'action': 'rename', 'title': 'Pirates'}, self.bt)[0], 403)
        self.assertEqual(self.request('/api/group', {'thread_id': tid, 'action': 'rename', 'title': 'Famille'}, self.at)[0], 200)
        self.assertEqual(self.request('/api/group', {'thread_id': tid, 'action': 'describe', 'description': 'Nouvelles du dimanche'}, self.at)[0], 200)
        self.assertEqual(self.request('/api/group', {'thread_id': tid, 'action': 'promote', 'user_id': self.b['id']}, self.at)[0], 200)
        self.assertEqual(self.request('/api/group', {'thread_id': tid, 'action': 'announce', 'on': True}, self.bt)[0], 200)
        self.assertEqual(self.request('/api/messages', {'thread_id': tid, 'body': 'interdit', 'client_id': 'announce-denied'}, self.ct)[0], 403)
        self.send(tid, 'annonce', self.bt)
        self.request('/api/group', {'thread_id': tid, 'action': 'announce', 'on': False}, self.at)
        # Un administrateur peut supprimer le message d'un membre.
        intrus = self.send(tid, 'hors sujet', self.ct)
        self.assertEqual(self.request('/api/delete', {'message_id': intrus['id']}, self.bt)[0], 200)
        group = self.view(self.ct, tid)
        self.assertEqual((group['title'], group['description']), ('Famille', 'Nouvelles du dimanche'))
        events = [m['meta'].get('e') for m in self.history(self.ct, tid)['messages'] if m['kind'] == 'system']
        self.assertEqual(events, ['created', 'renamed', 'description', 'admin', 'announce', 'announce'])
        self.assertEqual(self.request('/api/group', {'thread_id': tid, 'action': 'remove', 'user_id': self.a['id']}, self.bt)[0], 400)
        self.assertEqual(self.request('/api/group', {'thread_id': tid, 'action': 'remove', 'user_id': self.c['id']}, self.bt)[0], 200)
        self.assertEqual(self.history(self.ct, tid).get('error'), 'Discussion inaccessible.')
        self.assertEqual(self.request('/api/group', {'thread_id': tid, 'action': 'add', 'user_ids': [self.c['id']]}, self.at)[0], 200)
        # Le créateur part : un administrateur restant reprend le groupe.
        self.request('/api/group', {'thread_id': tid, 'action': 'demote', 'user_id': self.b['id']}, self.at)
        self.assertEqual(self.request('/api/group', {'thread_id': tid, 'action': 'leave'}, self.at)[0], 200)
        after = self.view(self.bt, tid)
        self.assertEqual({m['id']: m['role'] for m in after['members']}, {self.b['id']: 'admin', self.c['id']: 'member'})
        self.assertEqual(after['created_by'], self.b['id'])
        self.assertEqual(self.request('/api/messages', {'thread_id': tid, 'body': 'parti', 'client_id': 'left-group-01'}, self.at)[0], 404)
        self.assertEqual(self.request('/api/call', {'thread_id': tid}, self.bt)[0], 400)

    def test_group_photo_is_admin_only(self):
        tid = self.thread(True)
        photo = b'\xff\xd8\xff' + b'0' * 64 + b'\xff\xd9'
        self.assertEqual(self.request('/api/thread-avatar?thread=' + tid, token=self.bt, raw=photo, extra={'Content-Type': 'image/jpeg'})[0], 403)
        self.assertEqual(self.request('/api/thread-avatar?thread=' + tid, token=self.at, raw=photo, extra={'Content-Type': 'image/jpeg'})[0], 200)
        self.assertTrue(self.view(self.bt, tid)['avatar_version'])
        self.assertEqual(self.request('/api/thread-avatar/' + tid, token=self.ct), (200, photo))
        stranger, token, _ = self.account()
        self.assertEqual(self.request('/api/thread-avatar/' + tid, token=token)[0], 404)

    # ------------------------------------------------------------ profil, annuaire, blocage
    def test_profile_directory_and_block(self):
        tid = self.thread()
        photo = b'\xff\xd8\xff' + b'1' * 64 + b'\xff\xd9'
        self.assertEqual(self.request('/api/profile', {'display_name': 'Awa Kabongo', 'about': 'Au travail'}, self.bt)[0], 200)
        self.assertEqual(self.request('/api/avatar', token=self.bt, raw=photo, extra={'Content-Type': 'image/jpeg'})[0], 200)
        self.assertEqual(self.request('/api/avatar/' + self.b['id'], token=self.at), (200, photo))
        self.assertEqual(self.request('/api/avatar/' + self.b['id'], token=self.ct)[0], 404)
        found = self.request('/api/users?q=kabongo', token=self.ct)[1]['users']
        self.assertEqual([(u['id'], u['about'], u['contact']) for u in found], [(self.b['id'], '', False)])
        self.assertEqual([u['id'] for u in self.request('/api/users', token=self.at)[1]['users']], [self.b['id']])
        self.assertEqual(self.request('/api/users', token=self.ct)[1]['users'], [])
        self.assertEqual(self.request('/api/avatar-remove', {}, self.bt)[0], 200)
        self.assertEqual(self.request('/api/avatar/' + self.b['id'], token=self.at)[0], 404)
        self.request('/api/presence', {'thread_id': tid, 'typing': True}, self.at)
        person = next(m for m in self.view(self.bt, tid)['members'] if m['id'] == self.a['id'])
        self.assertGreater(person['typing_at'], 0)
        self.request('/api/privacy', {'presence_visibility': 'nobody'}, self.at)
        person = next(m for m in self.view(self.bt, tid)['members'] if m['id'] == self.a['id'])
        self.assertEqual((person['typing_at'], person['seen_at']), (0, None))
        self.request('/api/block', {'user_id': self.a['id']}, self.bt)
        self.assertEqual(self.request('/api/messages', {'thread_id': tid, 'body': 'non', 'client_id': 'blocked-message'}, self.at)[0], 403)
        self.assertEqual(self.request('/api/call', {'thread_id': tid}, self.at)[0], 403)
        self.assertEqual(self.request('/api/users?q=' + self.b['username'], token=self.at)[1]['users'], [])
        self.assertEqual([u['id'] for u in self.request('/api/sync?cursor=-1', token=self.bt)[1]['blocks']], [self.a['id']])
        self.request('/api/block', {'user_id': self.a['id'], 'blocked': False}, self.bt)
        self.send(tid, 'de nouveau possible')

    # ------------------------------------------------------------ statuts
    def test_status_colors_views_and_privacy(self):
        self.thread()
        status, value = self.request('/api/status', {'body': 'Bonne journée', 'color': '#C2410C'}, self.at)
        self.assertEqual(status, 200, value)
        sid = value['id']
        self.assertEqual(self.request('/api/status', {'body': 'x', 'color': 'rouge'}, self.at)[0], 400)
        seen_by_b = self.request('/api/sync?cursor=-1', token=self.bt)[1]['statuses']
        self.assertEqual([(x['id'], x['color'], x['seen'], x['kind']) for x in seen_by_b], [(sid, '#C2410C', False, 'text')])
        self.assertEqual(self.request('/api/sync?cursor=-1', token=self.ct)[1]['statuses'], [])
        self.assertEqual(self.request('/api/status-view', {'status_id': sid}, self.ct)[0], 403)
        self.assertEqual(self.request('/api/status-view', {'status_id': sid}, self.bt)[0], 200)
        self.assertTrue(self.request('/api/sync?cursor=-1', token=self.bt)[1]['statuses'][0]['seen'])
        self.assertEqual(self.request('/api/sync?cursor=-1', token=self.at)[1]['statuses'][0]['views'], 1)
        views = self.request('/api/status-views', {'status_id': sid}, self.at)[1]['views']
        self.assertEqual([v['user']['id'] for v in views], [self.b['id']])
        self.assertEqual(self.request('/api/status-views', {'status_id': sid}, self.bt)[0], 403)
        self.assertEqual(self.request('/api/status-delete', {'status_id': sid}, self.bt)[0], 403)
        self.request('/api/privacy', {'status_visibility': 'nobody'}, self.at)
        self.assertEqual(self.request('/api/sync?cursor=-1', token=self.bt)[1]['statuses'], [])
        self.assertEqual(self.request('/api/status-delete', {'status_id': sid}, self.at)[0], 200)

    def test_status_reply_quotes_the_status(self):
        tid = self.thread()
        sid = self.request('/api/status', {'body': 'En route'}, self.at)[1]['id']
        reply = self.send(tid, 'Bon voyage !', self.bt, meta={'status': {'id': sid, 'body': 'En route', 'kind': 'text'}})
        self.assertEqual(self.history(self.at, tid)['messages'][0]['meta']['status']['body'], 'En route')
        self.assertEqual(self.request('/api/messages', {'thread_id': tid, 'body': 'x', 'client_id': 'huge-meta-0001', 'meta': {'x': 'y' * 5000}}, self.bt)[0], 400)
        self.assertEqual(reply['meta']['status']['id'], sid)

    # ------------------------------------------------------------ appels
    def test_call_lifecycle_presence_and_history(self):
        tid = self.thread()
        status, value = self.request('/api/call', {'thread_id': tid, 'mode': 'video'}, self.at)
        self.assertEqual(status, 200, value)
        cid = value['id']
        self.assertEqual(self.request('/api/call', {'thread_id': tid}, self.bt)[0], 409)
        self.assertEqual(self.request('/api/call-state', {'call_id': cid, 'state': 'accepted'}, self.at)[0], 409)
        self.request('/api/sync?cursor=-1&background=1', token=self.bt)
        call = next(x for x in self.request('/api/sync?cursor=-1', token=self.at)[1]['calls'] if x['id'] == cid)
        self.assertTrue(call['callee_online'])
        self.assertEqual((call['mode'], call['peer']['id']), ('video', self.b['id']))
        self.request('/api/privacy', {'presence_visibility': 'nobody'}, self.bt)
        call = next(x for x in self.request('/api/sync?cursor=-1', token=self.at)[1]['calls'] if x['id'] == cid)
        self.assertFalse(call['callee_online'])
        self.assertEqual(self.request('/api/call-state', {'call_id': cid, 'state': 'accepted'}, self.bt)[0], 200)
        self.assertEqual(self.request('/api/call-state', {'call_id': cid, 'state': 'accepted'}, self.ct)[0], 404)
        call = next(x for x in self.request('/api/sync?cursor=-1', token=self.at)[1]['calls'] if x['id'] == cid)
        self.assertGreater(call['accepted_at'], 0)
        self.assertEqual(self.request('/api/call-state', {'call_id': cid, 'state': 'ended'}, self.bt)[0], 200)
        self.assertEqual(self.request('/api/call-state', {'call_id': cid, 'state': 'ended'}, self.at)[0], 409)

    def test_incoming_call_wakes_a_background_device(self):
        tid = self.thread()
        cursor = self.request('/api/sync?cursor=-1&background=1', token=self.bt)[1]['cursor']
        threading.Timer(0.6, lambda: self.request('/api/call', {'thread_id': tid}, self.at)).start()
        started = time.monotonic()
        result = self.request(f'/api/sync?cursor={cursor}&wait=25&background=1', token=self.bt)[1]
        self.assertLess(time.monotonic() - started, 8)
        self.assertEqual([x['state'] for x in result['calls']], ['ringing'])
        # Un appareil en arrière-plan reste joignable sans apparaître « en ligne ».
        person = next(m for m in self.view(self.at, tid)['members'] if m['id'] == self.b['id'])
        self.assertFalse(person['seen_at'])

    # ------------------------------------------------------------ entretien
    def test_retention_expires_old_messages_statuses_and_calls(self):
        tid = self.thread()
        status, value = self.request('/api/upload?thread=' + tid + '&client=expiry-media-123&name=video.mp4', token=self.at, raw=b'expire', extra={'Content-Type': 'video/mp4'})
        mid = value['message']['id']
        self.send(tid, 'réponse', self.bt, reply_to=mid)
        sid = self.request('/api/status', {'body': 'éphémère'}, self.at)[1]['id']
        cid = self.request('/api/call', {'thread_id': tid}, self.at)[1]['id']
        with patch.object(f, '_last_cleanup', 0):
            f.cleanup()
        self.assertTrue((f.media_root() / mid).exists())
        with patch.object(s, 'now', return_value=s.now() + f.RETENTION + 1), patch.object(f, '_last_cleanup', 0):
            f.cleanup()
        self.assertFalse((f.media_root() / mid).exists())
        with s.db() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM congochat_messages WHERE thread_id=?', (tid,)).fetchone()[0], 0)
            self.assertIsNone(c.execute('SELECT 1 FROM congochat_statuses WHERE id=?', (sid,)).fetchone())
            self.assertEqual(c.execute('SELECT state FROM congochat_calls WHERE id=?', (cid,)).fetchone()[0], 'ended')

    def test_backups_keep_discussions_but_no_sessions(self):
        import sqlite3
        tid = self.thread()
        mid = self.send(tid, 'conservé dans la sauvegarde')['id']
        self.request('/api/status', {'body': 'statut éphémère'}, self.at)
        snapshot = s.backup()
        with sqlite3.connect(snapshot) as c:
            self.assertEqual(c.execute('SELECT body FROM congochat_messages WHERE id=?', (mid,)).fetchone()[0], 'conservé dans la sauvegarde')
            self.assertEqual(c.execute('SELECT count(*) FROM congochat_tokens').fetchone()[0], 0)
            self.assertEqual(c.execute('SELECT count(*) FROM congochat_statuses').fetchone()[0], 0)

    def test_old_addresses_redirect_to_the_new_ones(self):
        context = ssl.create_default_context(cafile=str(web.PKI / 'congonet-ca.crt'))
        for old, new in (('freechat.wanet.com', 'congochat.wanet.com'), ('wanetlink.com', 'congonet.com')):
            c = http.client.HTTPSConnection(old, self.server.server_port, context=context, timeout=15)
            c._create_connection = lambda address, timeout, source_address=None: socket.create_connection(('127.0.0.1', address[1]), timeout)
            c.request('GET', '/download?x=1', headers={'Host': old})
            r = c.getresponse()
            r.read()
            self.assertEqual(r.status, 308)
            self.assertTrue(r.getheader('Location').startswith(f'https://{new}'), r.getheader('Location'))
            self.assertTrue(r.getheader('Location').endswith('/download?x=1'))
            c.close()


if __name__ == '__main__':
    unittest.main()
