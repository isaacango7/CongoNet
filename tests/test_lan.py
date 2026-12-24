"""Ce serveur vu du réseau : son nom, et les autres serveurs CongoNet présents."""
import json
import os
import socket
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import congo_lan  # noqa: E402


class Responder:
    """Faux serveur de découverte, sur la boucle locale."""

    def __init__(self, answer):
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.socket.bind(('127.0.0.1', 0))
        self.socket.settimeout(0.2)
        self.port = self.socket.getsockname()[1]
        self.answer, self.asked, self.stop = answer, [], threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self):
        while not self.stop.is_set():
            try:
                question, sender = self.socket.recvfrom(64)
            except socket.timeout:
                continue
            except OSError:
                return
            self.asked.append(question)
            self.socket.sendto(self.answer, sender)

    def close(self):
        self.stop.set()
        self.thread.join(2)
        self.socket.close()


class LanTests(unittest.TestCase):
    def ask(self, answer, foreign=True):
        responder = Responder(answer)
        try:
            with patch.object(congo_lan, 'local', lambda ip: not foreign):
                return congo_lan.others(wait=0.3, rounds=1, targets=['127.0.0.1'], port=responder.port), responder.asked
        finally:
            responder.close()

    def test_another_server_on_the_network_is_found(self):
        found, asked = self.ask(json.dumps({'network': 'CongoNet', 'https': 443}).encode())
        self.assertEqual((found, asked), ([('127.0.0.1', 443)], [b'CONGONET?']))
        self.assertEqual(self.ask(json.dumps({'network': 'CongoNet', 'https': 8443}).encode())[0], [('127.0.0.1', 8443)])
        self.assertEqual(self.ask(json.dumps({'network': 'CongoNet', 'https': 'x'}).encode())[0], [('127.0.0.1', 443)])

    def test_this_server_and_strangers_are_not_counted(self):
        self.assertEqual(self.ask(json.dumps({'network': 'CongoNet', 'https': 443}).encode(), foreign=False)[0], [])  # sa propre réponse
        self.assertEqual(self.ask(json.dumps({'network': 'AutreChose'}).encode())[0], [])
        self.assertEqual(self.ask(b'pas du json')[0], [])
        self.assertEqual(self.ask(b'[1, 2]')[0], [])

    def test_nobody_answers(self):
        quiet = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        quiet.bind(('127.0.0.1', 0))
        try:
            self.assertEqual(congo_lan.others(wait=0.2, rounds=1, targets=['127.0.0.1'], port=quiet.getsockname()[1]), [])
        finally:
            quiet.close()

    def test_local_addresses(self):
        self.assertTrue(congo_lan.local('127.0.0.1'))
        self.assertFalse(congo_lan.local('192.0.2.77'))  # adresse réservée à la documentation : jamais la nôtre

    def test_name_and_warning(self):
        congo_lan.name.cache_clear()
        try:
            with patch.dict(os.environ, {'CONGO_SERVER_NAME': '  Serveur   du salon  '}):
                self.assertEqual(congo_lan.name(), 'Serveur du salon')
                self.assertIn('« Serveur du salon »', congo_lan.label())
                self.assertEqual(congo_lan.warning([]), '')
                text = congo_lan.warning([('10.0.0.7', 443)], check=lambda address, port: True)
                self.assertIn('un autre serveur CongoNet répond sur ce réseau.', text)
                self.assertIn('10.0.0.7 : reconnu par les applications', text)
                self.assertIn('« Serveur du salon »', text)
                self.assertIn('./congo stop', text)
                self.assertNotIn('./congo certificats', text)
                text = congo_lan.warning([('10.0.0.7', 443), ('10.0.0.9', 443)], check=lambda address, port: address != '10.0.0.9')
                self.assertIn('d’autres serveurs CongoNet répondent', text)
                self.assertIn('10.0.0.9 : PAS reconnu par les applications', text)
                self.assertIn('Pour que 10.0.0.9 soit reconnu par les applications : y taper  ./congo certificats', text)
        finally:
            congo_lan.name.cache_clear()
        self.assertTrue(congo_lan.name())

    def test_sweep_finds_a_server_the_broadcast_does_not_reach(self):
        # Partage de connexion d'un téléphone : l'annonce par diffusion ne passe pas d'un appareil à l'autre.
        listener = socket.socket()
        listener.bind(('127.0.0.1', 0))
        listener.listen(8)
        try:
            port = listener.getsockname()[1]
            self.assertIn(('127.0.0.1', port), congo_lan.sweep(port, timeout=0.3, own='127.0.0.2'))
            # La machine elle-même n'est pas comptée, et rien n'est balayé hors d'un réseau local.
            self.assertNotIn(('127.0.0.1', port), congo_lan.sweep(port, timeout=0.3, own='127.0.0.1'))
            self.assertEqual(congo_lan.sweep(port, own='8.8.8.8'), [])
        finally:
            listener.close()

    def test_a_server_is_recognized_only_with_the_applications_authority(self):
        import datetime
        import ssl
        import tempfile
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import NameOID

        def authority(label):
            key = ec.generate_private_key(ec.SECP256R1())
            subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, label)])
            now = datetime.datetime.now(datetime.timezone.utc)
            certificate = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key())
                           .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
                           .not_valid_after(now + datetime.timedelta(days=2))
                           .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True).sign(key, hashes.SHA256()))
            return key, certificate

        ca_key, ca = authority('Autorité des applications')
        _, other = authority('Autre autorité')
        key = ec.generate_private_key(ec.SECP256R1())
        now = datetime.datetime.now(datetime.timezone.utc)
        leaf = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'congo.cd')])).issuer_name(ca.subject)
                .public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
                .not_valid_after(now + datetime.timedelta(days=2))
                .add_extension(x509.SubjectAlternativeName([x509.DNSName('congo.cd'), x509.DNSName('*.congo.cd')]), critical=False)
                .sign(ca_key, hashes.SHA256()))
        with tempfile.TemporaryDirectory() as folder:
            pem = Path(folder) / 'serveur.pem'
            pem.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
                            + leaf.public_bytes(serialization.Encoding.PEM))
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(pem)
        listener = socket.socket()
        listener.bind(('127.0.0.1', 0))
        listener.listen(4)
        port, stop = listener.getsockname()[1], threading.Event()

        def serve():
            listener.settimeout(0.2)
            while not stop.is_set():
                try:
                    raw, _ = listener.accept()
                except OSError:
                    continue
                try:
                    context.wrap_socket(raw, server_side=True).close()
                except OSError:
                    raw.close()

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        try:
            der = lambda certificate: certificate.public_bytes(serialization.Encoding.DER)
            self.assertIs(congo_lan.recognized('127.0.0.1', port, authority=der(ca)), True)
            self.assertIs(congo_lan.recognized('127.0.0.1', port, authority=der(other)), False)  # autres certificats : « introuvable » sur les téléphones
            self.assertIsNone(congo_lan.recognized('127.0.0.1', port, authority=b'illisible'))
        finally:
            stop.set()
            thread.join(2)
            listener.close()
        self.assertIsNone(congo_lan.recognized('127.0.0.1', port, authority=der(ca)))  # serveur éteint : on ne sait pas


if __name__ == '__main__':
    unittest.main()
