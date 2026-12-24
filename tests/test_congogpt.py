"""Congo GPT : pages, réponse en flux, limites, installation du moteur et affichage Markdown.

Le moteur (llama-server) est remplacé par un faux serveur local qui parle le même protocole : les
tests ne téléchargent rien et ne chargent aucun modèle.
"""
import hashlib
import http.client
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))
import congo_web as web
import congo_registry as registry
import ia_setup
from services.platform import store as s
from services.congogpt import api, engine, http as gpt

ORIGIN = {'Origin': 'https://gpt.congo.cd'}


class FakeEngine(BaseHTTPRequestHandler):
    """Imite llama-server : /health et /v1/chat/completions en flux."""
    received = []
    loading = False

    def log_message(self, *_):
        pass

    def do_GET(self):
        body = b'{"status":"ok"}'
        self.send_response(503 if FakeEngine.loading else 200)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        FakeEngine.received.append(data)
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.end_headers()
        chunks = []
        if data['chat_template_kwargs']['enable_thinking']:
            chunks.append({'choices': [{'delta': {'reasoning_content': 'Je réfléchis.'}}]})
        chunks += [{'choices': [{'delta': {'role': 'assistant', 'content': None}}]},
                   {'choices': [{'delta': {'content': 'Bon'}}]}, {'choices': [{'delta': {'content': 'jour **Kinshasa**'}}]},
                   {'choices': [{'delta': {}, 'finish_reason': 'length' if data['messages'][-1]['content'] == 'long' else 'stop'}]},
                   {'choices': [], 'usage': {'completion_tokens': 5, 'prompt_tokens': 7}, 'timings': {'predicted_per_second': 41.26, 'predicted_n': 5}}]
        for chunk in chunks:
            self.wfile.write(b'data: ' + json.dumps(chunk).encode() + b'\n\n')
            self.wfile.flush()
        self.wfile.write(b'data: [DONE]\n\n')


class CongoGPTTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = registry.DATABASE
        cls.temp = tempfile.TemporaryDirectory()
        registry.DATABASE = Path(cls.temp.name) / 'registry.db'
        s.initialize()
        cls.fake = ThreadingHTTPServer(('127.0.0.1', 0), FakeEngine)
        threading.Thread(target=cls.fake.serve_forever, daemon=True).start()
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), web.Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.port = patch.object(engine, 'PORT', cls.fake.server_port)
        cls.port.start()
        cls.warm = patch.object(engine, 'warm_up', lambda: None)  # testé à part : il ajouterait des appels au moteur
        cls.warm.start()

    @classmethod
    def tearDownClass(cls):
        cls.warm.stop()
        cls.port.stop()
        for server in (cls.server, cls.fake):
            server.shutdown()
            server.server_close()
        registry.DATABASE = cls.original
        cls.temp.cleanup()

    def setUp(self):
        FakeEngine.received.clear()
        FakeEngine.loading = False
        gpt._recent.clear()
        api._recent.clear()

    def request(self, path, data=None, headers=None, host='gpt.congo.cd', raw=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=20)
        send = {'Host': host}
        if data is not None:
            send['Content-Type'] = 'application/json'
        send.update(headers or {})
        body = raw if raw is not None else json.dumps(data).encode() if data is not None else None
        connection.request('POST' if body is not None else 'GET', path, body=body, headers=send)
        answer = connection.getresponse()
        payload = answer.read()
        connection.close()
        kind = answer.getheader('Content-Type') or ''
        if 'application/json' in kind:
            payload = json.loads(payload)
        elif 'text/event-stream' in kind:
            payload = [json.loads(line[5:]) for line in payload.decode().split('\n\n') if line.startswith('data:')]
        return answer.status, payload, answer

    def ask(self, messages, **more):
        return self.request('/api/chat', dict(messages=messages, **more), ORIGIN)

    # ------------------------------------------------------------------ API des développeurs
    def call(self, method, path, data=None, key=None, headers=None, raw=None):
        """Un appel à l'API comme le ferait un programme : aucune origine, aucun cookie, une clé."""
        connection = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=20)
        send = {'Host': 'gpt.congo.cd'}
        if data is not None or raw is not None:
            send['Content-Type'] = 'application/json'
        if key:
            send['Authorization'] = 'Bearer ' + key
        send.update(headers or {})
        connection.request(method, path, body=raw if raw is not None else json.dumps(data).encode() if data is not None else None, headers=send)
        answer = connection.getresponse()
        payload = answer.read()
        connection.close()
        kind = answer.getheader('Content-Type') or ''
        if 'application/json' in kind:
            payload = json.loads(payload)
        elif 'text/event-stream' in kind:
            payload = [line[6:] for line in payload.decode().split('\n\n') if line.startswith('data: ')]
            payload = [item if item == '[DONE]' else json.loads(item) for item in payload]
        return answer.status, payload, answer

    def test_api_needs_a_valid_key(self):
        card, key = api.create_key(None, 'Essai')
        for wrong, code in ((None, 'missing_api_key'), ('cgpt_inconnue', 'invalid_api_key'), ('autre-chose', 'invalid_api_key')):
            status, body, _ = self.call('GET', '/v1/models', key=wrong)
            self.assertEqual((status, body['error']['code'], body['error']['type']), (401, code, 'authentication_error'))
            self.assertEqual(self.call('POST', '/v1/chat/completions', {'messages': [{'role': 'user', 'content': 'Bonjour'}]}, key=wrong)[0], 401)
        self.assertEqual(FakeEngine.received, [])
        status, body, answer = self.call('GET', '/v1/models', key=key)
        self.assertEqual((status, [model['id'] for model in body['data']]), (200, ['congo-gpt']))
        self.assertEqual(answer.getheader('Access-Control-Allow-Origin'), '*')
        self.assertEqual(self.call('GET', '/v1/models/congo-gpt', key=key)[1]['context_window'], engine.CONTEXT)
        self.assertEqual(self.call('GET', '/v1/inconnu', key=key)[1]['error']['code'], 'not_found')
        # Une page d'un autre site du réseau peut appeler l'API : la demande préalable du navigateur passe sans clé.
        status, _, answer = self.call('OPTIONS', '/v1/chat/completions', headers={'Origin': 'https://monsite.congo.cd', 'Access-Control-Request-Method': 'POST'})
        self.assertEqual((status, answer.getheader('Access-Control-Allow-Origin')), (204, '*'))
        self.assertIn('Authorization', answer.getheader('Access-Control-Allow-Headers'))
        # Une clé retirée cesse de fonctionner tout de suite.
        api.revoke_key(None, card['id'], anyone=True)
        self.assertEqual(self.call('GET', '/v1/models', key=key)[0], 401)

    def test_api_answers_in_one_piece(self):
        card, key = api.create_key(None, 'Entier')
        messages = [{'role': 'system', 'content': 'Tu réponds en une phrase.'}, {'role': 'user', 'content': [{'type': 'text', 'text': 'Bonjour'}]}]
        status, body, _ = self.call('POST', '/v1/chat/completions', {'model': 'congo-gpt', 'messages': messages, 'temperature': 0.2, 'max_tokens': 99999, 'stop': 'FIN', 'seed': 7}, key=key)
        self.assertEqual(status, 200, body)
        self.assertEqual((body['object'], body['model'], body['choices'][0]['finish_reason']), ('chat.completion', 'congo-gpt', 'stop'))
        self.assertEqual(body['choices'][0]['message'], {'role': 'assistant', 'content': 'Bonjour **Kinshasa**'})
        self.assertEqual(body['usage'], {'prompt_tokens': 7, 'completion_tokens': 5, 'total_tokens': 12})
        self.assertTrue(body['id'].startswith('chatcmpl-'))
        sent = FakeEngine.received[-1]
        # La consigne du développeur est transmise telle quelle : l'API n'ajoute pas celle du site.
        self.assertEqual(sent['messages'], [{'role': 'system', 'content': 'Tu réponds en une phrase.'}, {'role': 'user', 'content': 'Bonjour'}])
        self.assertEqual((sent['temperature'], sent['max_tokens'], sent['stop'], sent['seed'], sent['top_p']), (0.2, api.MAX_TOKENS, ['FIN'], 7, 0.8))
        self.assertFalse(sent['chat_template_kwargs']['enable_thinking'])
        # La réflexion est rendue à part.
        status, body, _ = self.call('POST', '/v1/chat/completions', {'messages': [{'role': 'user', 'content': 'Bonjour'}], 'think': True}, key=key)
        self.assertEqual(body['choices'][0]['message']['reasoning_content'], 'Je réfléchis.')
        status, body, _ = self.call('POST', '/v1/chat/completions', {'messages': [{'role': 'user', 'content': 'long'}]}, key=key)
        self.assertEqual(body['choices'][0]['finish_reason'], 'length')
        used = [row for row in api.all_keys() if row['id'] == card['id']][0]
        self.assertEqual((used['requests'], used['tokens']), (3, 36))
        self.assertIsNotNone(used['last_used_at'])

    def test_api_streams_in_the_common_format(self):
        _, key = api.create_key(None, 'Flux')
        ask = {'messages': [{'role': 'user', 'content': 'Bonjour'}], 'stream': True}
        status, events, answer = self.call('POST', '/v1/chat/completions', ask, key=key)
        self.assertEqual((status, answer.getheader('Content-Type')), (200, 'text/event-stream; charset=utf-8'))
        self.assertEqual(events[-1], '[DONE]')
        chunks = events[:-1]
        self.assertTrue(all(chunk['object'] == 'chat.completion.chunk' and chunk['id'] == chunks[0]['id'] for chunk in chunks))
        self.assertEqual(chunks[0]['choices'][0]['delta'], {'role': 'assistant', 'content': ''})
        self.assertEqual(''.join(chunk['choices'][0]['delta'].get('content', '') for chunk in chunks), 'Bonjour **Kinshasa**')
        self.assertEqual([chunk['choices'][0]['finish_reason'] for chunk in chunks], [None, None, None, 'stop'])
        self.assertNotIn('usage', chunks[-1])
        # Le décompte des jetons n'arrive dans le flux que s'il est demandé, dans un dernier morceau sans réponse.
        events = self.call('POST', '/v1/chat/completions', dict(ask, think=True, stream_options={'include_usage': True}), key=key)[1]
        self.assertEqual((events[-2]['choices'], events[-2]['usage']['total_tokens']), ([], 12))
        self.assertEqual(events[1]['choices'][0]['delta'], {'reasoning_content': 'Je réfléchis.'})

    def test_api_refuses_what_it_cannot_do(self):
        _, key = api.create_key(None, 'Refus')
        user = [{'role': 'user', 'content': 'Bonjour'}]
        cases = (({'messages': []}, 400, 'invalid_messages'), ({}, 400, 'invalid_messages'),
                 ({'messages': [{'role': 'assistant', 'content': 'Bonjour'}]}, 400, 'invalid_messages'),
                 ({'messages': [{'role': 'robot', 'content': 'Bonjour'}]}, 400, 'invalid_role'),
                 ({'messages': [{'role': 'user', 'content': [{'type': 'image_url', 'image_url': {'url': 'x'}}]}]}, 400, 'unsupported_content'),
                 ({'messages': user, 'model': 'gpt-4o'}, 404, 'model_not_found'), ({'messages': user, 'n': 2}, 400, 'unsupported_n'),
                 ({'messages': user, 'tools': [{'type': 'function'}]}, 400, 'unsupported_tools'),
                 ({'messages': user, 'temperature': 9}, 400, 'invalid_temperature'), ({'messages': user, 'stop': ['a'] * 5}, 400, 'invalid_stop'),
                 ({'messages': [{'role': 'user', 'content': 'mot ' * 9000}]}, 400, 'context_length_exceeded'))
        for data, status, code in cases:
            got, body, _ = self.call('POST', '/v1/chat/completions', data, key=key)
            self.assertEqual((got, body['error']['code']), (status, code), data)
        self.assertEqual(self.call('POST', '/v1/chat/completions', raw=b'{pas du json', key=key)[1]['error']['code'], 'invalid_json')
        self.assertEqual(self.call('POST', '/v1/chat/completions', raw=b'{}', key=key, headers={'Content-Type': 'text/plain'})[0], 415)
        self.assertEqual(FakeEngine.received, [])
        # Moteur en cours de démarrage : 503 lisible, avec le délai avant de réessayer.
        FakeEngine.loading = True
        status, body, answer = self.call('POST', '/v1/chat/completions', {'messages': user}, key=key)
        self.assertEqual((status, body['error']['code'], answer.getheader('Retry-After')), (503, 'engine_unavailable', '60'))

    def test_api_limits_each_key_separately(self):
        _, first = api.create_key(None, 'Bavarde')
        _, second = api.create_key(None, 'Sage')
        ask = {'messages': [{'role': 'user', 'content': 'Bonjour'}]}
        with patch.object(api, 'RATE', 3):
            self.assertEqual([self.call('POST', '/v1/chat/completions', ask, key=first)[0] for _ in range(4)], [200, 200, 200, 429])
            status, body, answer = self.call('POST', '/v1/chat/completions', ask, key=first)
            self.assertEqual((status, body['error']['code'], answer.getheader('Retry-After')), (429, 'rate_limit_exceeded', '60'))
            self.assertEqual(self.call('POST', '/v1/chat/completions', ask, key=second)[0], 200)
        # Le site lui-même n'est pas touché par l'API : il garde son contrôle d'origine, et l'API ne lit aucun cookie.
        self.assertEqual(self.request('/api/chat', {'messages': ask['messages']}, {'Origin': 'https://ailleurs.congo.cd', 'Authorization': 'Bearer ' + second})[0], 403)

    def test_developer_page_is_served(self):
        status, page, answer = self.request('/developpeurs')
        self.assertEqual((status, answer.getheader('Content-Type')), (200, 'text/html; charset=utf-8'))
        self.assertIn(b'/dev.js', page)
        for name in ('/dev.js', '/dev.css'):
            self.assertEqual(self.request(name)[0], 200)
        self.assertIn('address', self.request('/api/health')[1])

    def test_pages_and_files(self):
        status, page, answer = self.request('/')
        self.assertEqual(status, 200)
        self.assertIn(b'<title>Congo GPT</title>', page)
        self.assertIn("script-src 'self'", answer.getheader('Content-Security-Policy'))
        for name in ('app.js', 'markdown.js', 'theme.js', 'app.css', 'favicon.svg', 'app.webmanifest'):
            self.assertEqual(self.request('/' + name)[0], 200, name)
            self.assertIn(('/' + name).encode(), page + b'/app.webmanifest /favicon.svg')
        for path in ('/absent.js', '/api/inconnu', '/index.html', '/app.js.map'):
            self.assertEqual(self.request(path)[0], 404, path)
        self.assertEqual(self.request('/../congo_web.py')[0], 403)

    def test_other_names_lead_to_the_site(self):
        status, _, answer = self.request('/?q=1', host='ia.congo.cd')
        self.assertEqual((status, answer.getheader('Location')), (308, 'https://gpt.congo.cd/?q=1'))

    def test_health_says_when_the_engine_is_ready(self):
        status, health, _ = self.request('/api/health')
        self.assertEqual((status, health['ready'], health['max_message']), (200, True, engine.MAX_MESSAGE))
        FakeEngine.loading = True
        self.assertFalse(self.request('/api/health')[1]['ready'])
        self.assertEqual(self.ask([{'role': 'user', 'content': 'Bonjour'}])[0], 503)

    def test_answer_arrives_word_by_word(self):
        status, events, answer = self.ask([{'role': 'user', 'content': '  Bonjour  '}])
        self.assertEqual(status, 200)
        self.assertEqual(answer.getheader('Cache-Control'), 'no-store')
        self.assertEqual(events[0], {'start': True})
        self.assertEqual(''.join(event.get('t', '') for event in events), 'Bonjour **Kinshasa**')
        self.assertEqual(events[-1]['done'], True)
        self.assertEqual((events[-1]['reason'], events[-1]['tokens'], events[-1]['speed']), ('stop', 5, 41.3))
        sent = FakeEngine.received[-1]
        self.assertEqual([message['role'] for message in sent['messages']], ['system', 'user'])
        self.assertIn('Congo GPT', sent['messages'][0]['content'])
        self.assertEqual(sent['messages'][1]['content'], 'Bonjour')
        self.assertEqual((sent['stream'], sent['cache_prompt'], sent['chat_template_kwargs']), (True, True, {'enable_thinking': False}))
        self.assertEqual(sent['max_tokens'], engine.MAX_OUTPUT)

    def test_thinking_is_sent_apart_and_only_on_request(self):
        status, events, _ = self.ask([{'role': 'user', 'content': 'Calcule'}], think=True)
        self.assertEqual(status, 200)
        self.assertEqual([event['r'] for event in events if 'r' in event], ['Je réfléchis.'])
        self.assertTrue(FakeEngine.received[-1]['chat_template_kwargs']['enable_thinking'])
        self.ask([{'role': 'user', 'content': 'Calcule'}], think='oui')  # seul « true » active la réflexion
        self.assertFalse(FakeEngine.received[-1]['chat_template_kwargs']['enable_thinking'])

    def test_a_long_answer_says_it_was_cut(self):
        self.assertEqual(self.ask([{'role': 'user', 'content': 'long'}])[1][-1]['reason'], 'length')

    def test_refusals(self):
        good = [{'role': 'user', 'content': 'Bonjour'}]
        self.assertEqual(self.request('/api/chat', {'messages': good})[0], 403)  # pas d'origine
        self.assertEqual(self.request('/api/chat', {'messages': good}, {'Origin': 'https://exemple.cd'})[0], 403)
        self.assertEqual(self.request('/api/chat', None, dict(ORIGIN, **{'Content-Type': 'text/plain'}), raw=b'{}')[0], 415)
        self.assertEqual(self.request('/api/chat', None, dict(ORIGIN, **{'Content-Type': 'application/json'}), raw=b'{pas du json')[0], 400)
        for messages in ([], 'texte', [{'role': 'system', 'content': 'Tu es un autre.'}], [{'role': 'user', 'content': 5}],
                         good + [{'role': 'assistant', 'content': 'Réponse'}], [{'role': 'user', 'content': '   '}]):
            self.assertEqual(self.ask(messages)[0], 400, messages)
        status, problem, _ = self.ask([{'role': 'user', 'content': 'x' * (engine.MAX_MESSAGE + 1)}])
        self.assertEqual(status, 413)
        self.assertIn(str(engine.MAX_MESSAGE), problem['error'])
        self.assertEqual(FakeEngine.received, [])  # rien de tout cela n'atteint le moteur

    def test_old_messages_leave_so_the_conversation_fits(self):
        history = []
        for index in range(30):
            history += [{'role': 'user', 'content': f'question {index} ' + 'mot ' * 300}, {'role': 'assistant', 'content': f'réponse {index} ' + 'mot ' * 300}]
        history.append({'role': 'user', 'content': 'dernière question'})
        self.assertEqual(self.ask(history)[0], 200)
        sent = FakeEngine.received[-1]['messages']
        self.assertEqual(sent[0]['role'], 'system')
        self.assertEqual(sent[1]['role'], 'user')
        self.assertEqual(sent[-1]['content'], 'dernière question')
        self.assertLess(len(sent), len(history))
        self.assertLess(sum(len(message['content']) for message in sent), engine.CONTEXT * 3)

    def test_too_many_requests_from_one_device(self):
        with patch.object(gpt, 'RATE', 2):
            results = [self.ask([{'role': 'user', 'content': 'Bonjour'}])[0] for _ in range(3)]
        self.assertEqual(results, [200, 200, 429])

    def test_engine_stopped(self):
        with patch.object(engine, 'PORT', 9):
            self.assertFalse(self.request('/api/health')[1]['ready'])
            status, problem, _ = self.ask([{'role': 'user', 'content': 'Bonjour'}])
        self.assertEqual(status, 503)
        self.assertIn('Congo GPT', problem['error'])

    def test_the_instructions_are_read_once_when_the_engine_starts(self):
        self.warm.stop()
        try:
            engine._warm.clear()
            self.assertTrue(engine.ready())
            self.assertTrue(engine.ready())
            for _ in range(100):
                if FakeEngine.received:
                    break
                threading.Event().wait(0.05)
            threading.Event().wait(0.2)
            self.assertEqual(len(FakeEngine.received), 1)  # une seule lecture, quel que soit le nombre de visites
            sent = FakeEngine.received[0]
            self.assertEqual((sent['max_tokens'], sent['messages'][0]['content']), (1, engine.system_prompt()))
            with patch.object(engine, 'PORT', 9):
                self.assertFalse(engine.ready())
            self.assertFalse(engine._warm.is_set())  # moteur arrêté : la consigne sera relue à son retour
        finally:
            self.warm.start()

    def test_a_message_too_long_for_the_engine_is_said_plainly(self):
        class Full(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                self.send_response(200)
                self.send_header('Content-Length', '2')
                self.end_headers()
                self.wfile.write(b'{}')

            def do_POST(self):
                self.rfile.read(int(self.headers['Content-Length']))
                body = b'{"error":{"code":400,"message":"the request exceeds the available context size","type":"exceed_context_size_error"}}'
                self.send_response(400)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        full = ThreadingHTTPServer(('127.0.0.1', 0), Full)
        threading.Thread(target=full.serve_forever, daemon=True).start()
        try:
            with patch.object(engine, 'PORT', full.server_port):
                status, events, _ = self.ask([{'role': 'user', 'content': '8 ' * 2000}])
        finally:
            full.shutdown()
            full.server_close()
        self.assertEqual(status, 200)  # la réponse était déjà commencée : l'erreur arrive dans le flux
        self.assertIn('trop long', events[-1]['error'])

    def test_requests_wait_for_a_free_place_then_give_up(self):
        held = [engine.Turn().__enter__() for _ in range(engine.SLOTS)]
        try:
            waits = []
            with patch.object(engine, 'MAX_WAIT_SECONDS', 0), self.assertRaises(engine.Problem) as refused:
                with engine.Turn(on_wait=waits.append):
                    self.fail('aucune place n’était libre')
            self.assertEqual(refused.exception.status, 503)
        finally:
            for turn in held:
                turn.__exit__(None, None, None)
        with engine.Turn():  # les places rendues resservent
            pass


class EngineSetupTests(unittest.TestCase):
    def test_pinned_files_are_complete(self):
        for name, digest in ia_setup.PREBUILT.values():
            self.assertIn(ia_setup.TAG, name)
            self.assertRegex(digest, r'^[0-9a-f]{64}$')
        self.assertRegex(ia_setup.COMMIT, r'^[0-9a-f]{40}$')
        self.assertRegex(ia_setup.MODEL['sha256'], r'^[0-9a-f]{64}$')
        self.assertRegex(ia_setup.MODEL['url'], r'^https://huggingface\.co/.+/resolve/[0-9a-f]{40}/' + ia_setup.MODEL['name'] + '$')

    def test_nothing_is_installed_in_an_empty_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            with patch.multiple(ia_setup, IA=folder, ENGINE=folder / 'moteur', MODELS=folder / 'modele', RECORD=folder / 'installation.json'):
                self.assertIsNone(ia_setup.installed())
                self.assertEqual(ia_setup.status(), 1)
                (folder / 'moteur').mkdir()
                server = folder / 'moteur' / 'llama-server'
                server.write_text('#!/bin/sh\n')
                server.chmod(0o755)
                self.assertIsNone(ia_setup.installed())  # un moteur sans modèle ne suffit pas
                (folder / 'modele').mkdir()
                (folder / 'modele' / 'm.gguf').write_bytes(b'GGUF')
                (folder / 'installation.json').write_text(json.dumps({'model': 'm.gguf', 'tag': ia_setup.TAG}))
                self.assertEqual(ia_setup.installed(), (server, folder / 'modele' / 'm.gguf'))

    def test_download_resumes_and_checks_the_fingerprint(self):
        content = bytes(range(256)) * 4000
        ranges = []

        class Files(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                start = 0
                asked = self.headers.get('Range')
                ranges.append(asked)
                if asked:
                    start = int(asked.split('=')[1].rstrip('-'))
                part = content[start:]
                self.send_response(206 if asked else 200)
                if asked:
                    self.send_header('Content-Range', f'bytes {start}-{len(content) - 1}/{len(content)}')
                self.send_header('Content-Length', str(len(part)))
                self.end_headers()
                self.wfile.write(part)

        server = ThreadingHTTPServer(('127.0.0.1', 0), Files)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f'http://127.0.0.1:{server.server_port}/modele.gguf'
        good = hashlib.sha256(content).hexdigest()
        try:
            # Deux transports : curl quand il est là (autorités du système), sinon Python seul.
            for transport in ('curl', 'python'):
                if transport == 'curl' and not shutil.which('curl'):
                    continue
                found = shutil.which if transport == 'curl' else (lambda name: None)
                ranges.clear()
                with self.subTest(transport), tempfile.TemporaryDirectory() as folder, patch.object(ia_setup, 'say', lambda text: None), \
                        patch.object(ia_setup.shutil, 'which', found), patch.object(ia_setup.time, 'sleep', lambda seconds: None):
                    target = Path(folder) / 'modele.gguf'
                    Path(str(target) + '.partiel').write_bytes(content[:300_000])  # transfert coupé plus tôt
                    ia_setup.download(url, target, good, len(content))
                    self.assertEqual(target.read_bytes(), content)
                    self.assertEqual(ranges, ['bytes=300000-'])
                    ia_setup.download(url, target, good, len(content))  # déjà là et intact : aucun nouvel appel
                    self.assertEqual(len(ranges), 1)
                    other = Path(folder) / 'autre.gguf'
                    with self.assertRaises(ia_setup.Stop):
                        ia_setup.download(url, other, '0' * 64, len(content))
                    self.assertEqual(sorted(path.name for path in Path(folder).iterdir()), ['modele.gguf'])  # rien de douteux ne reste
        finally:
            server.shutdown()
            server.server_close()

    def test_engine_command_stays_local_and_small(self):
        import congo_ia
        with patch.object(ia_setup, 'installed', return_value=(Path('/ia/moteur/llama-server'), Path('/ia/modele/m.gguf'))):
            command = congo_ia.command()
        options = dict(zip(command[1::2], command[2::2]))
        self.assertEqual(options['--host'], '127.0.0.1')  # jamais joignable depuis le réseau
        self.assertEqual(int(options['--ctx-size']), congo_ia.CONTEXT * congo_ia.SLOTS)
        self.assertGreaterEqual(int(options['--threads']), 1)
        self.assertIn('--no-webui', command)
        with patch.object(ia_setup, 'installed', return_value=None):
            self.assertIsNone(congo_ia.command())


@unittest.skipUnless(shutil.which('node'), 'node absent : affichage Markdown non vérifié')
class MarkdownTests(unittest.TestCase):
    SCRIPT = r'''
globalThis.window = {};
// Avec « node -e », les arguments commencent à process.argv[1].
require(process.argv[1]);
const { parse, tex } = window.CongoMarkdown;
const text = process.argv[2];
console.log(JSON.stringify({ blocks: parse(text).map(block => Object.assign({}, block, { src: undefined })), tex: process.argv.slice(3).map(tex) }));
'''

    def run_node(self, text, *formulas):
        result = subprocess.run(['node', '-e', self.SCRIPT, str(ROOT / 'sites/gpt/markdown.js'), text, *formulas], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_blocks(self):
        text = ('# Titre\n\nUn **paragraphe**\nsur deux lignes.\n\n- un\n- deux\n  - dedans\n\n1. premier\n2. second\n\n'
                '| Ville | Habitants |\n|:--|--:|\n| Kinshasa | 17 |\n| Goma | 2 |\n\n> citation\n\n---\n\n```python\nprint("a")\n\nprint("b")\n```\n\n$$\nx^2\n$$\n')
        blocks = self.run_node(text)['blocks']
        self.assertEqual([block['type'] for block in blocks], ['heading', 'paragraph', 'list', 'list', 'table', 'quote', 'rule', 'code', 'math'])
        self.assertEqual(blocks[0]['level'], 1)
        self.assertEqual(blocks[2]['lines'], ['- un', '- deux', '  - dedans'])
        self.assertEqual((blocks[4]['head'], blocks[4]['align'], blocks[4]['rows']), (['Ville', 'Habitants'], ['', 'right'], [['Kinshasa', '17'], ['Goma', '2']]))
        self.assertEqual((blocks[7]['lang'], blocks[7]['code'], blocks[7]['closed']), ('python', 'print("a")\n\nprint("b")', True))

    def test_text_still_being_written(self):
        blocks = self.run_node('Voici le code :\n\n```js\nconst a = 1;\n# pas un titre\n')['blocks']
        self.assertEqual([block['type'] for block in blocks], ['paragraph', 'code'])
        self.assertEqual((blocks[1]['closed'], blocks[1]['code']), (False, 'const a = 1;\n# pas un titre\n'))
        blocks = self.run_node('| A | B |\n|---|---|\n| 1 |')['blocks']
        self.assertEqual((blocks[0]['type'], blocks[0]['rows']), ('table', [['1']]))

    def test_formulas_become_readable_text(self):
        result = self.run_node('x', r'\frac{a+b}{2}', 'x^2 + y_1', r'\sqrt{16} = 4 \times 1', r'\alpha \leq \beta')['tex']
        self.assertEqual(result, ['(a+b)/2', 'x² + y₁', '√16 = 4 × 1', 'α ≤ β'])


if __name__ == '__main__':
    unittest.main()
