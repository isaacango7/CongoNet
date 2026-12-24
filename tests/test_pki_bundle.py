from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import congo_pki
import congo_web as web

SCRIPT = ROOT / 'scripts' / 'pki_bundle.py'
NAMES = ['congonet-ca.crt', 'congonet-ca.key', 'congo-platform.crt', 'congo-platform.key', 'congo-oidc-signing.pem']
CODE_FORMAT = r'^([A-Z2-9]{5}-){3}[A-Z2-9]{5}$'


def fill(folder):
    folder.mkdir(parents=True)
    for name in NAMES:
        (folder / name).write_bytes(f'contenu de {name}\n'.encode() + os.urandom(64))


class Base(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.base = Path(self.temporary.name)
        self.origin = self.base / 'origine' / 'CongoNetPKI'
        self.target = self.base / 'nouvelle' / 'CongoNetPKI'
        fill(self.origin)

    def tearDown(self):
        self.temporary.cleanup()

    def run_script(self, pki, *arguments, **settings):
        environment = {key: value for key, value in os.environ.items() if not key.startswith('CONGO_')}
        # Dossier personnel vide : aucun fichier copié n'y est trouvé par hasard.
        environment.update(CONGO_PKI=str(pki), HOME=str(self.base / 'maison'))
        environment.update({key: str(value) for key, value in settings.items()})
        return subprocess.run([sys.executable, '-B', str(SCRIPT), *arguments], env=environment,
                              capture_output=True, text=True, timeout=180)

    def assert_same_certificates(self):
        for name in NAMES:
            self.assertEqual((self.target / name).read_bytes(), (self.origin / name).read_bytes())
            self.assertEqual((self.target / name).stat().st_mode & 0o777, 0o644 if name.endswith('.crt') else 0o600)
        self.assertFalse((self.target / 'code-installation.txt').exists())


class CopiedFileTests(Base):
    def export(self):
        self.bundle = self.base / 'cle-usb' / 'CongoNet-PKI.enc'
        self.bundle.parent.mkdir(exist_ok=True)
        result = self.run_script(self.origin, 'export', str(self.bundle))
        self.assertEqual(result.returncode, 0, result.stderr)
        return (self.origin / 'code-installation.txt').read_text().strip()

    def test_round_trip_keeps_every_file_and_protects_keys(self):
        code = self.export()
        self.assertRegex(code, CODE_FORMAT)
        self.assertEqual((self.origin / 'code-installation.txt').stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.bundle.stat().st_mode & 0o777, 0o600)
        sealed = self.bundle.read_bytes()
        for name in NAMES:
            self.assertNotIn((self.origin / name).read_bytes()[:20], sealed)
        self.assertEqual(self.run_script(self.target, 'import', '--check', CONGO_PKI_BUNDLE=self.bundle).returncode, 0)
        # Le code se tape aussi en minuscules et sans tirets.
        result = self.run_script(self.target, 'import', CONGO_PKI_BUNDLE=self.bundle, CONGO_PKI_CODE=code.replace('-', '').lower())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_same_certificates()

    def test_wrong_code_writes_nothing(self):
        self.export()
        result = self.run_script(self.target, 'import', CONGO_PKI_BUNDLE=self.bundle, CONGO_PKI_CODE='AAAAA-AAAAA-AAAAA-AAAAA')
        self.assertEqual(result.returncode, 2)
        self.assertFalse(self.target.exists())

    def test_existing_certificates_are_never_replaced(self):
        code = self.export()
        self.target.mkdir(parents=True)
        (self.target / 'congonet-ca.key').write_bytes(b'cle deja la')
        self.assertEqual(self.run_script(self.target, 'import', '--check', CONGO_PKI_BUNDLE=self.bundle, CONGO_PKI_CODE=code).returncode, 1)
        self.assertEqual(self.run_script(self.target, 'import', CONGO_PKI_BUNDLE=self.bundle, CONGO_PKI_CODE=code).returncode, 1)
        self.assertEqual((self.target / 'congonet-ca.key').read_bytes(), b'cle deja la')
        self.assertEqual(sorted(path.name for path in self.target.iterdir()), ['congonet-ca.key'])

    def test_altered_file_is_refused(self):
        code = self.export()
        sealed = bytearray(self.bundle.read_bytes())
        sealed[-5] ^= 1
        self.bundle.write_bytes(bytes(sealed))
        self.assertNotEqual(self.run_script(self.target, 'import', CONGO_PKI_BUNDLE=self.bundle, CONGO_PKI_CODE=code).returncode, 0)
        self.assertFalse(self.target.exists())

    def test_nothing_is_attempted_without_a_request(self):
        self.assertEqual(self.run_script(self.target, 'import', '--check').returncode, 1)
        result = self.run_script(self.target, 'import', CONGO_PKI_CODE='AAAAA-AAAAA-AAAAA-AAAAA')
        self.assertEqual(result.returncode, 1)
        self.assertIn('CONGO_PKI_FROM', result.stderr)

    def test_export_refuses_the_project_folder(self):
        result = self.run_script(self.origin, 'export', str(ROOT / 'CongoNet-PKI.enc'))
        self.assertEqual(result.returncode, 1)
        self.assertFalse((ROOT / 'CongoNet-PKI.enc').exists())

    def test_command_names_the_origin_and_creates_the_code_once(self):
        first = self.run_script(self.origin, 'command', '192.0.2.7', '443')
        self.assertEqual(first.returncode, 0, first.stderr)
        code = (self.origin / 'code-installation.txt').read_text().strip()
        self.assertRegex(code, CODE_FORMAT)
        self.assertIn(f'CONGO_PKI_FROM=192.0.2.7 CONGO_PKI_CODE={code} bash', first.stdout)
        second = self.run_script(self.origin, 'command', '192.0.2.7', '8443')
        self.assertIn(f'CONGO_PKI_FROM=192.0.2.7:8443 CONGO_PKI_CODE={code} bash', second.stdout)


class NetworkTests(Base):
    """La nouvelle machine demande les certificats au serveur d'origine en marche."""

    def setUp(self):
        super().setUp()
        self.saved = congo_pki.PKI
        congo_pki.PKI = self.origin
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'essai')])
        now = datetime.now(timezone.utc)
        certificate = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                       .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=5))
                       .not_valid_after(now + timedelta(days=1)).sign(key, hashes.SHA256()))
        (self.base / 'tls.crt').write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
        (self.base / 'tls.key').write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                            serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        self.server = web.ThreadingHTTPServer(('127.0.0.1', 0), web.Handler)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(self.base / 'tls.crt', self.base / 'tls.key')
        self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.address = f'127.0.0.1:{self.server.server_port}'

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        congo_pki.PKI = self.saved
        super().tearDown()

    def test_new_machine_receives_the_certificates_with_the_code(self):
        code = congo_pki.pretty(congo_pki.ensure_code())
        self.assertEqual(self.run_script(self.target, 'import', '--check', CONGO_PKI_FROM=self.address).returncode, 0)
        result = self.run_script(self.target, 'import', CONGO_PKI_FROM=self.address, CONGO_PKI_CODE=code)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_same_certificates()

    def test_wrong_code_gets_nothing_from_the_server(self):
        congo_pki.ensure_code()
        with self.assertRaises(congo_pki.WrongCode):
            congo_pki.fetch(self.address, 'AAAAA-AAAAA-AAAAA-AAAAA')
        result = self.run_script(self.target, 'import', CONGO_PKI_FROM=self.address, CONGO_PKI_CODE='AAAAA-AAAAA-AAAAA-AAAAA')
        self.assertEqual(result.returncode, 2)
        self.assertFalse(self.target.exists())

    def test_server_gives_nothing_before_a_code_exists(self):
        self.assertFalse((self.origin / 'code-installation.txt').exists())
        for proof in ('', 'Bearer ', 'Bearer ' + congo_pki.transfer_token('')):
            self.assertIsNone(congo_pki.sealed_for(proof))
        with self.assertRaises(congo_pki.WrongCode):
            congo_pki.fetch(self.address, '')

    def test_unreachable_origin_is_reported(self):
        self.server.shutdown()
        self.server.server_close()
        result = self.run_script(self.target, 'import', CONGO_PKI_FROM=self.address, CONGO_PKI_CODE='AAAAA-AAAAA-AAAAA-AAAAA')
        self.assertEqual(result.returncode, 1)
        self.assertIn('injoignable', result.stderr)
        self.assertFalse(self.target.exists())
        # tearDown referme sans erreur un serveur déjà arrêté.
        self.server = web.ThreadingHTTPServer(('127.0.0.1', 0), web.Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


if __name__ == '__main__':
    unittest.main()
