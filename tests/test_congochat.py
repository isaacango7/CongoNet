"""CongoChat : discussions conservées, confidentialité, groupes, statuts et appels, sur le vrai TLS CongoNet."""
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
from unittest.mock import patch
from http.server import ThreadingHTTPServer
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import congo_web as web
import congo_registry as registry
from services.platform import store as s
from services.congochat import store as f


class CongoChatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = registry.DATABASE
        cls.temp = tempfile.TemporaryDirectory()
        registry.DATABASE = Path(cls.temp.name) / 'registry.db'
        s.initialize()
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), web.Handler)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(web.PKI / 'congo-platform.crt', web.PKI / 'congo-platform.key')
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
        c = http.client.HTTPSConnection('congochat.congo.cd', self.server.server_port, context=context, timeout=40)
        c._create_connection = lambda address, timeout, source_address=None: socket.create_connection(('127.0.0.1', address[1]), timeout)
        headers = {'Host': 'congochat.congo.cd'}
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

    APP = {'X-CongoChat-App': 'android/test'}
    PIN = '482915'

    def login(self, account, pin=None, extra=None):
        """Un nouvel appareil du même compte (web ou Mac) : numéro + code secret."""
        status, result, response = self.request('/api/auth/login', {'phone': account['phone'], 'pin': pin or self.PIN}, extra=extra, full=True)
        self.assertEqual(status, 200, result)
        self.cookie = response.getheader('Set-Cookie')
        return result

    def account(self, name='Compte de test'):
        """Compte créé comme le fait l'application Android, une fois le numéro vérifié sur la carte SIM."""
        CongoChatTests.counter = getattr(CongoChatTests, 'counter', 0) + 1
        number = '+24381%07d' % (int(time.time() * 1000) % 1000000 * 10 + CongoChatTests.counter % 10)
        status, result = self.request('/api/auth/register', {'phone': number, 'proof': 'sim', 'pin': self.PIN, 'name': name, 'device': 'Téléphone de test'}, extra=self.APP)
        self.assertEqual(status, 201, result)
        user = result['user']
        return dict(id=user['id'], username=user['username'], phone=number), result['token'], None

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
        self.assertEqual(self.request('/api/sync', token=self.at, extra={'Origin': 'https://evil.congo.cd'})[0], 403)
        tid = self.thread()
        status, value = self.request('/api/upload?thread=' + tid + '&client=cookie-media-1&name=photo.jpg', token=self.at, raw=b'photo', extra={'Content-Type': 'image/jpeg'})
        self.assertEqual(status, 201, value)
        mid = value['message']['id']
        fresh = self.login(self.a)
        self.assertIn('HttpOnly', self.cookie)
        self.assertIn('SameSite=Strict', self.cookie)
        cookie = {'Cookie': self.cookie.split(';')[0]}
        # Le cookie affiche les médias, il ne permet aucune action ni lecture de discussion.
        self.assertEqual(self.request('/api/media/' + mid, extra=cookie), (200, b'photo'))
        self.assertEqual(self.request('/api/sync', extra=cookie)[0], 401)
        self.assertEqual(self.request('/api/messages', {'thread_id': tid, 'body': 'x', 'client_id': 'cookie-post-1'}, extra=cookie)[0], 401)
        self.assertEqual(self.request('/api/logout', {}, fresh['token'])[0], 200)
        self.assertEqual(self.request('/api/sync', token=fresh['token'])[0], 401)
        # Déconnecter un appareil ne touche pas les autres.
        self.assertEqual(self.request('/api/sync?cursor=-1', token=self.at)[0], 200)
        # L'ancienne connexion par Compte Congolais n'existe plus.
        self.assertEqual(self.request('/api/token', {'code': 'x' * 20, 'verifier': 'y' * 40})[0], 401)

    # ------------------------------------------------------------ numéro de téléphone
    def test_account_is_created_only_by_the_android_app(self):
        data = {'phone': '0899 000 111', 'country': 'cd', 'proof': 'sim', 'pin': self.PIN, 'name': 'Mado'}
        # Un navigateur (en-tête Origin) ou un client sans la marque de l'application ne crée pas de compte.
        self.assertEqual(self.request('/api/auth/register', data)[0], 403)
        self.assertEqual(self.request('/api/auth/register', data, extra=dict(self.APP, Origin='https://congochat.congo.cd'))[0], 403)
        self.assertEqual(self.request('/api/auth/register', dict(data, proof='aucune'), extra=self.APP)[0], 403)
        self.assertEqual(self.request('/api/auth/register', dict(data, pin='111111'), extra=self.APP)[0], 400)
        self.assertEqual(self.request('/api/auth/register', dict(data, pin='12345'), extra=self.APP)[0], 400)
        checked = self.request('/api/auth/check', {'phone': '0899000111', 'country': 'cd'})[1]
        self.assertEqual({key: checked[key] for key in ('phone', 'phone_text', 'registered')}, {'phone': '+243899000111', 'phone_text': '+243 899 000 111', 'registered': False})
        status, made = self.request('/api/auth/register', data, extra=self.APP)
        self.assertEqual((status, made['user']['phone'], made['user']['display_name'], made['created']), (201, '+243899000111', 'Mado', True))
        self.assertTrue(self.request('/api/auth/check', {'phone': '+243 899 000 111'})[1]['registered'])
        # Un numéro = un compte : même une application qui mentirait ne reprend pas un numéro déjà inscrit.
        self.assertEqual(self.request('/api/auth/register', dict(data, phone='+243899000111', pin='775310'), extra=self.APP)[0], 409)
        self.assertEqual(self.request('/api/sync?cursor=-1', token=made['token'])[1]['user']['phone_text'], '+243 899 000 111')
        with s.db(True) as c:
            c.execute("DELETE FROM congochat_tokens WHERE user_id=?", (made['user']['id'],))
            c.execute("DELETE FROM congochat_devices WHERE user_id=?", (made['user']['id'],))
            c.execute("DELETE FROM congochat_phones WHERE user_id=?", (made['user']['id'],))

    def test_invitation_code_creates_an_account_without_sms(self):
        from services.congochat import phone
        import os
        port = os.environ.get('CONGO_WEB_PORT')
        origin = 'https://congochat.congo.cd' + (':' + port if port and port != '443' else '')
        browser = {'Origin': origin, 'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1'}
        data = {'phone': '+243 899 000 222', 'pin': self.PIN, 'name': 'Invitée', 'proof': 'invite'}
        join = lambda extra=browser, **more: self.request('/api/auth/register', dict(data, **more), extra=extra)
        def forget_limits():
            with s.db(True) as c:
                c.execute('DELETE FROM login_limits')
        forget_limits()
        # Sans invitation de l'administrateur, un code inventé ne crée rien ; le message dit quoi faire, et où.
        status, refused = join(invite='12345678')
        self.assertEqual(status, 403)
        import congo_lan
        self.assertIn('Aucune invitation pour +243 899 000 222 sur le serveur « ' + congo_lan.name() + ' »', refused['error'])
        self.assertIn('./congo chat inviter +243899000222', refused['error'])
        self.assertIn('sur une autre machine', refused['error'])
        # L'écran du code affiche le serveur auquel l'appareil est relié : la réponse de « check » le donne.
        status, seen = self.request('/api/auth/check', {'phone': '+243 899 000 222'}, extra=browser)
        self.assertEqual((status, seen['server']['name'], seen['registered']), (200, congo_lan.name(), False))
        number, code = phone.admin_invite('0899 000 222')
        self.assertEqual((number, len(code), code.isdigit()), ('243899000222', 8, True))
        self.assertEqual([(i['phone'], i['attempts']) for i in phone.admin_invites()], [('243899000222', 0)])
        with s.db() as c:
            self.assertNotIn(code, c.execute('SELECT code_hash FROM congochat_invites').fetchone()[0])  # seule l'empreinte est gardée
        # Le code ne vaut que pour ce numéro, et doit être exact.
        self.assertEqual(join(phone='+243899000333', invite=code)[0], 403)
        status, wrong = join(invite='%08d' % ((int(code) + 1) % 10 ** 8))
        self.assertEqual((status, 'incorrect' in wrong['error'], 'Encore 4 essais' in wrong['error']), (403, True, True))
        self.assertEqual(join(invite='1234')[0], 400)
        # Le zéro national recopié après l'indicatif désigne le même numéro.
        self.assertEqual(phone.normalize('+243 0899 000 222'), '243899000222')
        self.assertEqual(phone.normalize('2430899000222'), '243899000222')
        self.assertEqual(phone.normalize('+39 06 1234 5678'), '390612345678')  # Italie : le zéro fait partie du numéro
        self.assertEqual(self.request('/api/auth/check', {'phone': '+243899000222'})[1]['registered'], False)
        # Depuis un navigateur (iPhone, ordinateur), sans application ni SMS ; espaces tolérés dans le code.
        status, made = join(invite=code[:4] + ' ' + code[4:])
        self.assertEqual((status, made['user']['phone'], made['user']['display_name'], made['created']), (201, '+243899000222', 'Invitée', True))
        self.assertEqual([(d['name'], d['kind']) for d in self.request('/api/devices', token=made['token'])[1]['devices']], [('Safari sur iPhone', 'web')])
        self.assertEqual([a['proof'] for a in phone.admin_accounts() if a['phone'] == '243899000222'], ['admin'])
        # Usage unique, puis connexion ordinaire par le code secret.
        self.assertEqual(phone.admin_invites(), [])
        self.assertEqual(join(invite=code)[0], 403)
        self.assertEqual(self.request('/api/auth/login', {'phone': '+243899000222', 'pin': self.PIN})[0], 200)
        with self.assertRaises(s.Problem):
            phone.admin_invite('+243899000222')  # ce numéro a déjà un compte
        # Les autres preuves restent réservées à l'application Android.
        self.assertEqual(join(phone='+243899000777', proof='sms')[0], 403)
        # Dans l'application Android, la page crée le compte elle-même : appareil reconnu comme tel.
        _, code = phone.admin_invite('+243899000333')
        inside = dict(browser, **{'User-Agent': 'Mozilla/5.0 (Linux; Android 11; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/83.0 Mobile Safari/537.36 CongoChatAndroid/1.1.0'})
        status, second = join(extra=inside, phone='+243899000333', invite=code)
        self.assertEqual(status, 201, second)
        self.assertEqual([(d['name'], d['kind']) for d in self.request('/api/devices', token=second['token'])[1]['devices']], [('Application Android', 'android')])
        # Cinq erreurs annulent le code : même le bon ne passe plus.
        forget_limits()
        _, code = phone.admin_invite('+243899000444')
        for _ in range(phone.INVITE_TRIES):
            self.assertEqual(join(phone='+243899000444', invite='%08d' % ((int(code) + 7) % 10 ** 8))[0], 403)
        status, dead = join(phone='+243899000444', invite=code)
        self.assertEqual((status, 'plus valable' in dead['error']), (403, True))
        # Un nouveau code remplace l'ancien ; un code expiré ou annulé ne vaut plus rien.
        _, fresh = phone.admin_invite('+243899000444')
        with s.db(True) as c:
            c.execute('UPDATE congochat_invites SET expires_at=? WHERE phone=?', (s.now() - 1, '243899000444'))
        self.assertEqual(join(phone='+243899000444', invite=fresh)[0], 403)
        self.assertEqual(phone.admin_invites(), [])
        _, last = phone.admin_invite('+243899000444')
        self.assertEqual(phone.admin_cancel_invite('0899000444'), '243899000444')
        self.assertEqual(join(phone='+243899000444', invite=last)[0], 403)
        with self.assertRaises(s.Problem):
            phone.admin_cancel_invite('+243899000444')
        self.assertEqual(self.request('/api/auth/check', {'phone': '+243899000444'})[1]['registered'], False)
        with s.db(True) as c:
            for user in (made['user']['id'], second['user']['id']):
                c.execute('DELETE FROM congochat_tokens WHERE user_id=?', (user,))
                c.execute('DELETE FROM congochat_devices WHERE user_id=?', (user,))
                c.execute('DELETE FROM congochat_phones WHERE user_id=?', (user,))
            c.execute('DELETE FROM login_limits')

    def test_login_needs_the_secret_code_and_devices_are_listed(self):
        self.assertEqual(self.request('/api/auth/login', {'phone': self.a['phone'], 'pin': '000001'})[0], 403)
        self.assertEqual(self.request('/api/auth/login', {'phone': '+243810000000', 'pin': self.PIN})[0], 403)
        web_token = self.login(self.a, extra={'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Chrome/120 Safari/537'})['token']
        listed = self.request('/api/devices', token=web_token)[1]['devices']
        self.assertEqual(sorted((d['name'], d['kind'], d['current']) for d in listed), [('Chrome sur Mac', 'web', True), ('Téléphone de test', 'android', False)])
        # Le téléphone retire l'ordinateur : son jeton ne vaut plus rien.
        target = next(d['id'] for d in listed if d['current'])
        self.assertEqual(self.request('/api/device-remove', {'id': target}, self.bt)[0], 404)
        self.assertEqual(self.request('/api/device-remove', {'id': target}, self.at)[0], 200)
        self.assertEqual(self.request('/api/sync', token=web_token)[0], 401)
        # Changer de code : il faut l'ancien, et les autres appareils sont déconnectés.
        other = self.login(self.a)['token']
        self.assertEqual(self.request('/api/pin', {'current': '999999', 'pin': '640271'}, self.at)[0], 403)
        self.assertEqual(self.request('/api/pin', {'current': self.PIN, 'pin': '640271'}, self.at)[1], {'ok': True, 'signed_out': 1})
        self.assertEqual(self.request('/api/sync', token=other)[0], 401)
        self.assertEqual(self.request('/api/sync?cursor=-1', token=self.at)[0], 200)
        self.assertEqual(self.request('/api/auth/login', {'phone': self.a['phone'], 'pin': self.PIN})[0], 403)
        self.login(self.a, pin='640271')
        # Trop d'essais sur un numéro : il est bloqué un quart d'heure, même avec le bon code.
        for _ in range(8):
            self.request('/api/auth/login', {'phone': self.b['phone'], 'pin': '135790'})
        self.assertEqual(self.request('/api/auth/login', {'phone': self.b['phone'], 'pin': self.PIN})[0], 429)

    def test_phone_contacts_show_who_uses_congochat(self):
        book = [[self.b['phone'].replace('+243', '0'), 'Tantine Béa'], ['0810 000 000', 'Pas inscrit'], ['numéro illisible', 'x'], [self.a['phone'], 'Moi']]
        self.assertEqual(self.request('/api/contacts', {'contacts': book}, self.at)[1], {'ok': True, 'matched': 1, 'received': 3})
        people = self.request('/api/users', token=self.at)[1]['users']
        self.assertEqual([(p['id'], p['contact_name'], p['phone'], p['saved']) for p in people], [(self.b['id'], 'Tantine Béa', self.b['phone'], True)])
        self.assertEqual([p['id'] for p in self.request('/api/users?q=tantine', token=self.at)[1]['users']], [self.b['id']])
        self.assertEqual(self.request('/api/users?q=zzz', token=self.at)[1]['users'], [])
        # Seuls les contacts inscrits sont gardés par le serveur ; B ne voit pas A tant qu'il ne l'a pas enregistré.
        with s.db() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM congochat_contacts WHERE owner_id=?', (self.a['id'],)).fetchone()[0], 1)
        self.assertEqual(self.request('/api/users', token=self.bt)[1]['users'], [])
        # Le nom du répertoire suit le contact dans les discussions.
        tid = self.thread()
        member = next(m for m in self.view(self.at, tid)['members'] if m['id'] == self.b['id'])
        self.assertEqual((member['contact_name'], member['phone_text']), ('Tantine Béa', '+243 ' + ' '.join(self.b['phone'][4:][i:i + 3] for i in (0, 3, 6))))
        # Un répertoire vidé retire les contacts enregistrés.
        self.assertEqual(self.request('/api/contacts', {'contacts': []}, self.at)[1]['matched'], 0)
        self.assertNotIn('contact_name', self.request('/api/users', token=self.at)[1]['users'][0])

    def test_network_admin_resets_a_code_or_frees_a_number(self):
        from services.congochat import phone
        tid = self.thread()
        # Code oublié : l'administrateur en pose un nouveau, les appareils sont déconnectés.
        self.assertEqual(phone.admin_set_pin(self.a['phone'], '905162'), self.a['phone'][1:])
        self.assertEqual(self.request('/api/sync', token=self.at)[0], 401)
        fresh = self.login(self.a, pin='905162')['token']
        self.assertEqual([t['id'] for t in self.request('/api/sync?cursor=-1', token=fresh)[1]['threads']], [tid])
        # Numéro pris par quelqu'un d'autre : il est libéré, son vrai titulaire s'inscrit avec un compte neuf.
        phone.admin_release(self.b['phone'])
        self.assertEqual(self.request('/api/sync', token=self.bt)[0], 401)
        self.assertEqual(self.request('/api/auth/login', {'phone': self.b['phone'], 'pin': self.PIN})[0], 403)
        status, owner = self.request('/api/auth/register', {'phone': self.b['phone'], 'proof': 'sms', 'pin': '271846', 'name': 'Vrai titulaire'}, extra=self.APP)
        self.assertEqual(status, 201, owner)
        self.assertNotEqual(owner['user']['id'], self.b['id'])
        self.assertEqual(self.request('/api/sync?cursor=-1', token=owner['token'])[1]['threads'], [])
        with self.assertRaises(s.Problem):
            phone.admin_release('+243810000001')

    def test_old_account_keeps_its_discussions_when_it_gets_a_number(self):
        with s.db(True) as c:
            old = s.uid()
            c.execute('INSERT INTO users VALUES (?,?,?,?,?,?,?)', (old, 'ancienne', 'Awa', 'Ilunga', s.hash_password('mot de passe ancien'), 'fr', s.now()))
        data = {'phone': '+243897000222', 'proof': 'sms', 'pin': self.PIN, 'name': 'Awa', 'link_username': 'ancienne@congo.cd', 'link_password': 'faux mot de passe'}
        self.assertEqual(self.request('/api/auth/register', data, extra=self.APP)[0], 403)
        status, made = self.request('/api/auth/register', dict(data, link_password='mot de passe ancien'), extra=self.APP)
        self.assertEqual((status, made['user']['id'], made['user']['first_name']), (201, old, 'Awa'))
        self.assertEqual(self.request('/api/auth/register', dict(data, phone='+243897000333', link_password='mot de passe ancien'), extra=self.APP)[0], 409)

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
        second_device = self.login(self.b)['token']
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
        # Pas d'annuaire public : un inconnu ne trouve personne par son nom, seulement par son numéro complet.
        self.assertEqual(self.request('/api/users?q=kabongo', token=self.ct)[1]['users'], [])
        found = self.request('/api/users?q=' + self.b['phone'].replace('+243', '0'), token=self.ct)[1]['users']
        self.assertEqual([(u['id'], u['about'], u['contact'], u['phone']) for u in found], [(self.b['id'], '', False, self.b['phone'])])
        self.assertEqual([u['id'] for u in self.request('/api/users?q=kabongo', token=self.at)[1]['users']], [self.b['id']])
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
        self.assertEqual(self.request('/api/users?q=' + self.b['phone'][1:], token=self.at)[1]['users'], [])
        self.assertEqual(self.request('/api/users', token=self.at)[1]['users'], [])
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


if __name__ == '__main__':
    unittest.main()
