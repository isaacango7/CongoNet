import http.client
import threading
import unittest
from unittest.mock import patch

import congo_pki
import congo_web as web


class InstallDoorTests(unittest.TestCase):
    """La page d'installation en HTTP simple ne sert que les applications."""

    @classmethod
    def setUpClass(cls):
        cls.door = web.ThreadingHTTPServer(('127.0.0.1', 0), web.InstallHandler)
        threading.Thread(target=cls.door.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.door.shutdown()
        cls.door.server_close()

    def get(self, path, host='10.0.0.5', method='GET'):
        connection = http.client.HTTPConnection('127.0.0.1', self.door.server_address[1], timeout=5)
        connection.request(method, path, headers={'Host': host})
        response = connection.getresponse()
        body = response.read()
        connection.close()
        return response.status, dict(response.getheaders()), body

    def test_page_offers_the_applications_that_exist(self):
        status, headers, body = self.get('/')
        self.assertEqual((status, headers['Content-Type']), (200, 'text/html; charset=utf-8'))
        page = body.decode()
        for name in ('CongoChat', 'CongoSearch', 'CongoGPT'):
            self.assertEqual(f'href="/{name}.apk"' in page, (web.ROOT / 'dist' / f'{name}.apk').is_file())

    def test_only_the_applications_and_the_public_certificate_are_served(self):
        for path, (name, kind) in web.INSTALL_FILES.items():
            status, headers, body = self.get(path)
            # Le certificat servi est celui de ce serveur, pas la copie publiée avec le code.
            expected = congo_pki.authority() if path == '/CongoNet-CA.crt' else None
            if expected is None and not (web.ROOT / name).is_file():
                self.assertEqual(status, 404)
                continue
            self.assertEqual((status, headers['Content-Type'], body), (200, kind, expected or (web.ROOT / name).read_bytes()))
            self.assertIn('attachment', headers['Content-Disposition'])
            self.assertEqual(self.get(path, method='HEAD')[2], b'')
        for path in ('/data/registry.db', '/congo_config.py', '/dist/CongoChat.apk', '/api/health', '/../README.md', '//CongoChat.apk/..'):
            self.assertEqual(self.get(path)[0], 404, path)

    def test_page_warns_when_the_applications_will_refuse_this_server(self):
        with patch.object(congo_pki, 'unknown_to_apps', return_value=[]):
            self.assertNotIn('ne reconnaîtront pas ce serveur', self.get('/')[2].decode())
        with patch.object(congo_pki, 'unknown_to_apps', return_value=['CongoChat.apk', 'CongoSearch.apk']):
            page = self.get('/')[2].decode()
        self.assertIn('ne reconnaîtront pas ce serveur', page)
        self.assertIn('./congo info', page)
        with patch.object(congo_pki, 'authority', return_value=b'autorite de ce serveur'):
            self.assertEqual(self.get('/CongoNet-CA.crt')[2], b'autorite de ce serveur')

    def test_congonet_names_are_sent_to_https(self):
        for host, path in (('congo.cd', '/search?q=kin'), ('congochat.congo.cd:80', '/'), ('CONGONET.CD', '/reseau')):
            status, headers, _ = self.get(path, host=host)
            port = '' if web.PORT == 443 else f':{web.PORT}'
            self.assertEqual((status, headers['Location']), (308, f"https://{host.split(':')[0].lower()}{port}{path}"))
        self.assertEqual(self.get('/', host='pascongo.cd.exemple')[0], 200)


if __name__ == '__main__':
    unittest.main()
