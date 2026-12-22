import ast
import http.client
import json
from pathlib import Path
import ssl
import sys
import tempfile
import threading
import unittest
from html.parser import HTMLParser

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import wanet_registry as registry
import wanet_web as web


class PlatformTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        registry.DATABASE = Path(cls.temp.name) / 'registry.db'
        registry.init_database()
        registry.seed_system_services()
        from services.platform import store
        store.initialize()
        cls.servers = []
        for handler in (registry.Handler, web.Handler):
            server = web.ThreadingHTTPServer(('127.0.0.1', 0), handler)
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(web.PKI / 'wanet-platform.crt', web.PKI / 'wanet-platform.key')
            server.socket = context.wrap_socket(server.socket, server_side=True)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            cls.servers.append(server)
        web.os.environ['WANET_REGISTRY_PORT'] = str(cls.servers[0].server_port)

    @classmethod
    def tearDownClass(cls):
        for server in cls.servers:
            server.shutdown()
            server.server_close()
        cls.temp.cleanup()

    def request(self, host, path):
        context = ssl.create_default_context(cafile=str(web.PKI / 'wanetlink-ca.crt'))
        connection = http.client.HTTPSConnection(host, self.servers[1].server_port, context=context)
        import socket
        connection._create_connection = lambda address, timeout, source_address=None: socket.create_connection(('127.0.0.1', address[1]), timeout)
        connection.request('GET', path, headers={'Host': host})
        response = connection.getresponse()
        result = response.status, response.read()
        connection.close()
        return result

    def test_registry_gateway(self):
        status, body = self.request('registry.wanet.com', '/api/v1/services')
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(json.loads(body)['services']), 7)

    def test_time(self):
        status, body = self.request('time.wanet.com', '/api/v1/now')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['timezone'], 'Africa/Kinshasa')

    def test_search(self):
        status, body = self.request('wanet.com', '/?q=chat')
        self.assertEqual(status, 200)
        self.assertIn(b'chat.wanet.com', body)

    def test_paths_and_robots(self):
        self.assertEqual(self.request('chat.wanet.com', '/%2e%2e/%2e%2e/data/registry.db')[0], 403)
        self.assertIn(b'Disallow: /api/', self.request('wanet.com', '/robots.txt')[1])

    def test_parser_ignores_code(self):
        tree = ast.parse((web.ROOT / 'wanetbot.py').read_text())
        parser_class = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'PageParser')
        namespace = {'HTMLParser': HTMLParser}
        exec(compile(ast.Module(body=[parser_class], type_ignores=[]), '<parser>', 'exec'), namespace)
        parser = namespace['PageParser']()
        parser.feed('<title>Bonjour</title><style>bad-css</style><script>bad-js</script><p>Texte utile</p>')
        self.assertEqual(parser.title, 'Bonjour')
        self.assertEqual(' '.join(parser.text_parts), 'Bonjour Texte utile')


if __name__ == '__main__':
    unittest.main()
