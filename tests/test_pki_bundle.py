from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import ssl
import subprocess
import sys
import json
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import zipfile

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
        # Aucune application distribuée, sauf si le test en fournit : les vraies de dist/ ne s'en mêlent pas.
        environment.update(CONGO_PKI=str(pki), HOME=str(self.base / 'maison'), CONGO_DIST=str(self.base / 'sans-applications'))
        environment.update({key: str(value) for key, value in settings.items()})
        keyboard = environment.pop('keyboard', None)
        return subprocess.run([sys.executable, '-B', str(SCRIPT), *arguments], env=environment, input=keyboard,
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

    def test_existing_certificates_are_kept_unless_the_origin_is_named(self):
        # Un fichier scellé qui traîne dans le dossier personnel ne suffit pas à échanger des certificats.
        code = self.export()
        home = self.base / 'maison'
        home.mkdir()
        (home / 'CongoNet-PKI.enc').write_bytes(self.bundle.read_bytes())
        self.target.mkdir(parents=True)
        (self.target / 'congonet-ca.key').write_bytes(b'cle deja la')
        self.assertEqual(self.run_script(self.target, 'import', '--check', CONGO_PKI_CODE=code).returncode, 1)
        self.assertEqual(self.run_script(self.target, 'import', CONGO_PKI_CODE=code).returncode, 1)
        self.assertEqual((self.target / 'congonet-ca.key').read_bytes(), b'cle deja la')
        self.assertEqual(sorted(path.name for path in self.target.iterdir()), ['congonet-ca.key'])

    def test_named_origin_replaces_other_certificates_and_keeps_the_old_ones(self):
        # Machine installée sans le code : elle a créé ses propres certificats, que les applications refusent.
        code = self.export()
        fill(self.target)
        own = {name: (self.target / name).read_bytes() for name in NAMES}
        named = dict(CONGO_PKI_BUNDLE=self.bundle)
        self.assertEqual(self.run_script(self.target, 'import', '--check', **named).returncode, 0)
        # Mauvais code : rien ne bouge.
        self.assertEqual(self.run_script(self.target, 'import', CONGO_PKI_CODE='AAAAA-AAAAA-AAAAA-AAAAA', **named).returncode, 2)
        self.assertEqual({name: (self.target / name).read_bytes() for name in NAMES}, own)
        self.assertEqual(sorted(path.name for path in self.target.iterdir()), sorted(NAMES))
        # Bon code : certificats du serveur d'origine en place, les anciens rangés à part, intacts.
        result = self.run_script(self.target, 'import', CONGO_PKI_CODE=code, **named)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_same_certificates()
        self.assertIn('./congo restart', result.stdout)
        kept = [path for path in self.target.iterdir() if path.name.startswith('ancien-')]
        self.assertEqual(len(kept), 1)
        self.assertEqual({path.name: path.read_bytes() for path in kept[0].iterdir()}, own)
        self.assertEqual(kept[0].stat().st_mode & 0o777, 0o700)
        # Relancer la même commande ne change plus rien.
        again = self.run_script(self.target, 'import', CONGO_PKI_CODE=code, **named)
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn('rien à changer', again.stdout)
        self.assertEqual(len([path for path in self.target.iterdir() if path.name.startswith('ancien-')]), 1)
        self.assert_same_certificates()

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


def authority_pair():
    """Une autorité d'essai, en PEM et en DER."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'autorité d’essai')])
    now = datetime.now(timezone.utc)
    certificate = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                   .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=5))
                   .not_valid_after(now + timedelta(days=1)).sign(key, hashes.SHA256()))
    return certificate.public_bytes(serialization.Encoding.PEM), certificate.public_bytes(serialization.Encoding.DER)


class AppsTrustTests(Base):
    """Un serveur doit savoir si les applications Android qu'il distribue le reconnaîtront."""

    def setUp(self):
        super().setUp()
        self.pem, self.der = authority_pair()
        self.dist = self.base / 'dist'
        self.dist.mkdir()

    def apk(self, name, authority, entry='res/raw/congonet_ca.crt'):
        with zipfile.ZipFile(self.dist / name, 'w') as archive:
            archive.writestr('classes.dex', b'dex')
            if authority is not None:
                archive.writestr(entry, authority)

    def test_same_authority_is_recognised_whatever_its_format(self):
        (self.origin / 'congonet-ca.crt').write_bytes(self.pem)
        self.apk('CongoChat.apk', self.der)
        self.apk('CongoSearch.apk', self.pem)
        with patch.object(congo_pki, 'PKI', self.origin):
            self.assertEqual(congo_pki.unknown_to_apps(self.dist), [])
            self.assertEqual(congo_pki.authority(), self.der)

    def test_another_authority_is_reported_for_each_application(self):
        other_pem, other_der = authority_pair()
        (self.origin / 'congonet-ca.crt').write_bytes(other_pem)
        self.apk('CongoChat.apk', self.der)
        self.apk('CongoSearch.apk', other_der)
        with patch.object(congo_pki, 'PKI', self.origin):
            self.assertEqual(congo_pki.unknown_to_apps(self.dist), ['CongoChat.apk'])
            self.apk('CongoSearch.apk', self.der)
            self.assertEqual(congo_pki.unknown_to_apps(self.dist), ['CongoChat.apk', 'CongoSearch.apk'])

    def test_nothing_is_claimed_without_certificates_or_applications(self):
        with patch.object(congo_pki, 'PKI', self.base / 'vide'):
            self.apk('CongoChat.apk', self.der)
            self.assertEqual(congo_pki.unknown_to_apps(self.dist), [])  # serveur sans certificats
        (self.origin / 'congonet-ca.crt').write_bytes(self.pem)
        (self.dist / 'CongoChat.apk').write_bytes(b'pas une archive')
        self.apk('CongoSearch.apk', None)
        with patch.object(congo_pki, 'PKI', self.origin):
            self.assertEqual(congo_pki.unknown_to_apps(self.dist), [])  # fichiers absents ou illisibles
            self.assertEqual(congo_pki.unknown_to_apps(self.base / 'absent'), [])

    def test_command_warns_only_on_a_server_the_applications_refuse(self):
        # Les vraies applications de dist/ face à une autorité d'essai, puis sans certificats.
        if not (ROOT / 'dist' / 'CongoChat.apk').is_file():
            self.skipTest('dist/CongoChat.apk absent')
        (self.origin / 'congonet-ca.crt').write_bytes(self.pem)
        refused = self.run_script(self.origin, 'apps', CONGO_DIST=ROOT / 'dist')
        self.assertEqual(refused.returncode, 3)
        self.assertIn('ne reconnaîtront pas ce serveur', refused.stdout)
        self.assertIn('./congo certificats', refused.stdout)
        self.assertIn('./congo accepter', refused.stdout)
        self.assertEqual(self.run_script(self.base / 'vide', 'apps', CONGO_DIST=ROOT / 'dist').returncode, 0)

    def test_code_is_shown_only_by_the_server_the_applications_recognise(self):
        # Deux machines, deux codes : celui d'une machine que les applications refusent ne sert à rien,
        # et le taper sur l'autre machine fait croire que « le code est refusé ».
        (self.origin / 'congonet-ca.crt').write_bytes(self.pem)
        other_pem, other_der = authority_pair()
        self.apk('CongoChat.apk', other_der)
        wrong = self.run_script(self.origin, 'command', '192.0.2.7', '443', CONGO_DIST=self.dist)
        self.assertEqual(wrong.returncode, 3)
        self.assertIn('n’est pas le serveur d’origine', wrong.stderr)
        self.assertIn('./congo certificats', wrong.stderr)
        self.assertFalse((self.origin / 'code-installation.txt').exists())
        self.apk('CongoChat.apk', self.der)
        right = self.run_script(self.origin, 'command', '192.0.2.7', '443', CONGO_DIST=self.dist)
        self.assertEqual(right.returncode, 0, right.stderr)
        code = (self.origin / 'code-installation.txt').read_text().strip()
        self.assertIn(code, right.stdout)
        self.assertIn('à dicter :  ' + congo_pki.spell(code), right.stdout)
        self.assertIn('./congo certificats CHEMIN-DU-DOSSIER', right.stdout)

    def test_typed_code_is_read_back_and_explained(self):
        good = 'ABCDE-FGHJK-MNPQR-STVW2'
        for typed in (good, 'abcdefghjkmnpqrstvw2', ' ABCDE FGHJK MNPQR STVW2 ', 'ABCDE.FGHJK.MNPQR.STVW2'):
            self.assertEqual(congo_pki.reading(typed), ('ABCDEFGHJKMNPQRSTVW2', ''))
        code, blame = congo_pki.reading('ABCDE-FGHJK-MNPQR-STVW')
        self.assertIn('19 ont été compris : ABCDE-FGHJK-MNPQR-STVW.', blame)
        # Clavier français sans la touche Majuscule : « é » au lieu de 2. Le caractère était ignoré en silence.
        code, blame = congo_pki.reading('ABCDE-FGHJK-MNPQR-STVWé')
        self.assertIn('Caractères ignorés : É.', blame)
        self.assertIn('touche Majuscule', blame)
        # Zéro et lettre O ne font pas partie du code.
        code, blame = congo_pki.reading('ABCDE-FGHJK-MNPQR-STV0O')
        self.assertIn('vous avez tapé : 0 O.', blame)
        self.assertIn('aucun n’a été compris', congo_pki.reading('')[1])
        self.assertEqual(congo_pki.spell('AB2DE5GHJK8NPQR9TVWX'), 'A B deux D E  –  cinq G H J K  –  huit N P Q R  –  neuf T V W X')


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

    def test_installed_machine_takes_the_certificates_of_the_named_origin(self):
        code = congo_pki.pretty(congo_pki.ensure_code())
        fill(self.target)
        own = {name: (self.target / name).read_bytes() for name in NAMES}
        self.assertEqual(self.run_script(self.target, 'import', '--check', CONGO_PKI_FROM=self.address).returncode, 0)
        result = self.run_script(self.target, 'import', CONGO_PKI_FROM=self.address, CONGO_PKI_CODE=code)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_same_certificates()
        kept = [path for path in self.target.iterdir() if path.name.startswith('ancien-')]
        self.assertEqual({path.name: path.read_bytes() for path in kept[0].iterdir()}, own)
        # Le serveur d'origine qui lance sa propre commande ne perd rien.
        same = self.run_script(self.origin, 'import', CONGO_PKI_FROM=self.address, CONGO_PKI_CODE=code)
        self.assertEqual(same.returncode, 0, same.stderr)
        self.assertIn('rien à changer', same.stdout)
        self.assertEqual([path.name for path in self.origin.iterdir() if path.name.startswith('ancien-')], [])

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

    def typed(self, pki, *arguments, keyboard=''):
        """./congo certificats, avec ce que la personne tape au clavier."""
        return self.run_script(pki, 'adopt', *arguments, keyboard=keyboard)

    def test_installed_machine_adopts_the_certificates_by_typing_only_the_code(self):
        code = congo_pki.pretty(congo_pki.ensure_code())
        fill(self.target)
        own = {name: (self.target / name).read_bytes() for name in NAMES}
        # Une faute de frappe, puis le bon code, en minuscules et sans tirets : la deuxième réponse suffit.
        result = self.typed(self.target, self.address, keyboard='AAAAA-AAAAA-AAAAA-AAAAA\n' + code.replace('-', '').lower() + '\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Recommencez', result.stderr)
        # Sans application pour reconnaître le serveur d'origine, pas de demande à accepter : il reste le code.
        self.assertIn('Demande sans code impossible', result.stdout)
        # Le refus dit où regarder, et le code compris est affiché pour être comparé à l'écran du serveur d'origine.
        self.assertIn(f'Le serveur d’origine {self.address} refuse ce code.', result.stderr)
        self.assertIn('et non sur cette machine', result.stderr)
        self.assertIn('Code compris : ' + code, result.stdout)
        self.assertIn('Certificats du serveur d’origine installés', result.stdout)
        self.assertIn('./congo stop', result.stdout)
        self.assert_same_certificates()
        kept = [path for path in self.target.iterdir() if path.name.startswith('ancien-')]
        self.assertEqual({path.name: path.read_bytes() for path in kept[0].iterdir()}, own)
        # Recommencer ne change plus rien, et le dit (code de sortie 4 : pas de redémarrage inutile).
        again = self.typed(self.target, self.address, code)
        self.assertEqual((again.returncode, 'rien à changer' in again.stdout), (4, True))
        self.assertEqual(len([path for path in self.target.iterdir() if path.name.startswith('ancien-')]), 1)

    def test_installed_machine_adopts_a_copied_folder_without_any_code(self):
        fill(self.target)
        own = {name: (self.target / name).read_bytes() for name in NAMES}
        incomplete = self.base / 'cle-usb' / 'CongoNetPKI'
        incomplete.mkdir(parents=True)
        (incomplete / 'congonet-ca.crt').write_bytes((self.origin / 'congonet-ca.crt').read_bytes())
        refused = self.typed(self.target, str(incomplete))
        self.assertEqual(refused.returncode, 1)
        self.assertIn('il y manque congonet-ca.key', refused.stderr)
        self.assertEqual({name: (self.target / name).read_bytes() for name in NAMES}, own)
        for name in NAMES:
            (incomplete / name).write_bytes((self.origin / name).read_bytes())
        # Le dossier qui contient CongoNetPKI convient aussi (la clé USB elle-même).
        result = self.typed(self.target, str(incomplete.parent))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_same_certificates()
        kept = [path for path in self.target.iterdir() if path.name.startswith('ancien-')]
        self.assertEqual({path.name: path.read_bytes() for path in kept[0].iterdir()}, own)
        self.assertEqual(self.typed(self.target, str(incomplete)).returncode, 4)

    def test_adoption_changes_nothing_without_the_right_code(self):
        congo_pki.ensure_code()
        fill(self.target)
        own = {name: (self.target / name).read_bytes() for name in NAMES}
        refused = self.typed(self.target, self.address, keyboard='AAAAA-AAAAA-AAAAA-AAAAA\n' * 3)
        self.assertEqual(refused.returncode, 2)
        self.assertIn('rois codes refusés', refused.stderr)
        self.assertIn('./congo certificats CHEMIN-DU-DOSSIER', refused.stderr)
        gave_up = self.typed(self.target, self.address, keyboard='\n')
        self.assertEqual(gave_up.returncode, 1)
        # Un code mal tapé n'est pas envoyé au serveur : la machine dit elle-même ce qui cloche, et attend le bon.
        code = congo_pki.pretty(congo_pki.read_code())
        unreadable = self.typed(self.target, self.address, keyboard=code[:-1] + '\n' + code[:-1] + 'é\n' + code[:-1] + '0\n\n')
        self.assertEqual(unreadable.returncode, 1)
        self.assertIn('19 ont été compris', unreadable.stderr)
        self.assertIn('touche Majuscule', unreadable.stderr)
        self.assertIn('vous avez tapé : 0.', unreadable.stderr)
        self.assertNotIn('refuse ce code', unreadable.stderr)
        self.assertEqual({name: (self.target / name).read_bytes() for name in NAMES}, own)
        self.assertEqual([path.name for path in self.target.iterdir() if path.name.startswith('ancien-')], [])


def origin_identity(folder):
    """Une autorité et le certificat de serveur qu'elle signe pour congo.cd, comme sur un serveur d'origine."""
    now = datetime.now(timezone.utc)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'autorité des applications')])
    ca = (x509.CertificateBuilder().subject_name(ca_name).issuer_name(ca_name).public_key(ca_key.public_key())
          .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=1))
          .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True).sign(ca_key, hashes.SHA256()))
    key = ec.generate_private_key(ec.SECP256R1())
    leaf = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'congo.cd')])).issuer_name(ca_name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName('congo.cd'), x509.DNSName('*.congo.cd')]), critical=False)
            .sign(ca_key, hashes.SHA256()))
    chain = folder / 'origine.pem'
    chain.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
                      + leaf.public_bytes(serialization.Encoding.PEM))
    return ca.public_bytes(serialization.Encoding.PEM), ca.public_bytes(serialization.Encoding.DER), chain


class RequestTests(Base):
    """Sans code à recopier : la machine demande, l'administrateur du serveur d'origine accepte chez lui."""

    def setUp(self):
        super().setUp()
        self.saved = congo_pki.PKI
        congo_pki.PKI = self.origin
        pem, der, chain = origin_identity(self.base)
        (self.origin / 'congonet-ca.crt').write_bytes(pem)
        # Les applications distribuées embarquent l'autorité du serveur d'origine : c'est à elle qu'on le reconnaît.
        self.dist = self.base / 'dist'
        self.dist.mkdir()
        with zipfile.ZipFile(self.dist / 'CongoChat.apk', 'w') as archive:
            archive.writestr('res/raw/congonet_ca.crt', der)
        self.server = web.ThreadingHTTPServer(('127.0.0.1', 0), web.Handler)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(chain)
        self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.address = f'127.0.0.1:{self.server.server_port}'

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        congo_pki.PKI = self.saved
        super().tearDown()

    def ask_for_certificates(self):
        """Lance ./congo certificats sur la machine à réparer et attend que sa demande arrive au serveur d'origine."""
        outcome = {}
        thread = threading.Thread(target=lambda: outcome.update(result=self.run_script(self.target, 'adopt', self.address, CONGO_DIST=self.dist)))
        thread.start()
        deadline = time.monotonic() + 60
        while not congo_pki.waiting_requests() and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.1)
        return thread, outcome

    def test_request_accepted_on_the_origin_installs_its_certificates(self):
        fill(self.target)
        own = {name: (self.target / name).read_bytes() for name in NAMES}
        thread, outcome = self.ask_for_certificates()
        waiting = congo_pki.waiting_requests()
        self.assertEqual(len(waiting), 1, outcome)
        self.assertEqual(waiting[0]['from'], '127.0.0.1')
        # Le serveur d'origine ne garde ni le ticket ni rien qui permette de le refaire.
        self.assertRegex(waiting[0]['proof'], r'^[0-9a-f]{64}$')
        self.assertEqual((self.origin / 'demandes.json').stat().st_mode & 0o777, 0o600)
        approval = self.run_script(self.origin, 'approve', keyboard='oui\n', CONGO_DIST=self.dist)
        self.assertEqual(approval.returncode, 0, approval.stderr)
        thread.join(60)
        result = outcome['result']
        self.assertEqual(result.returncode, 0, result.stderr)
        # Le même numéro sur les deux écrans : c'est ce que l'administrateur compare avant de répondre oui.
        number = waiting[0]['number'][:3] + ' ' + waiting[0]['number'][3:]
        self.assertIn(number, result.stdout)
        self.assertIn(number, approval.stdout)
        self.assertIn('./congo accepter', result.stdout)
        self.assertIn('Demande acceptée', result.stdout)
        self.assertNotIn('Code affiché', result.stdout)
        self.assert_same_certificates()
        self.assertFalse((self.target / 'demandes.json').exists())
        kept = [path for path in self.target.iterdir() if path.name.startswith('ancien-')]
        self.assertEqual({path.name: path.read_bytes() for path in kept[0].iterdir()}, own)
        # Une réponse ne sert qu'une fois : il ne reste rien à redemander.
        self.assertEqual(json.loads((self.origin / 'demandes.json').read_text()), [])

    def test_request_refused_on_the_origin_changes_nothing(self):
        fill(self.target)
        own = {name: (self.target / name).read_bytes() for name in NAMES}
        thread, outcome = self.ask_for_certificates()
        refusal = self.run_script(self.origin, 'approve', keyboard='non\n', CONGO_DIST=self.dist)
        self.assertEqual(refusal.returncode, 0, refusal.stderr)
        self.assertIn('Refusé', refusal.stdout)
        thread.join(60)
        result = outcome['result']
        self.assertEqual(result.returncode, 1)
        self.assertIn('emande refusée sur le serveur d’origine', result.stderr)
        self.assertEqual({name: (self.target / name).read_bytes() for name in NAMES}, own)
        self.assertEqual([path.name for path in self.target.iterdir() if path.name.startswith('ancien-')], [])

    def test_only_the_server_the_applications_recognise_is_asked(self):
        # Une machine qui se ferait passer pour le serveur d'origine ne reçoit aucune demande : son certificat
        # ne vient pas de l'autorité des applications. Il reste le code, comme avant.
        (self.base / 'autre').mkdir()
        _, other_der, _ = origin_identity(self.base / 'autre')
        with zipfile.ZipFile(self.dist / 'CongoChat.apk', 'w') as archive:
            archive.writestr('res/raw/congonet_ca.crt', other_der)
        with self.assertRaises(congo_pki.NotOffered):
            with patch.dict(os.environ, {'CONGO_DIST': str(self.dist)}):
                congo_pki.request_certificates(self.address, 'essai')
        self.assertEqual(congo_pki.waiting_requests(), [])
        result = self.run_script(self.target, 'adopt', self.address, CONGO_DIST=self.dist, keyboard='\n')
        self.assertEqual(result.returncode, 1)
        self.assertIn('n’est pas le serveur d’origine', result.stdout)
        self.assertIn('Il reste le code', result.stdout)
        self.assertFalse(self.target.exists())

    def test_origin_keeps_strict_account_of_requests(self):
        proof = congo_pki.ticket_proof('A' * congo_pki.TICKET_LENGTH)
        good = {'proof': proof, 'number': '123456', 'name': 'Poste de <b>Marie</b>\x1b[2J'}
        for bad in (None, [], {}, {**good, 'proof': 'abc'}, {**good, 'number': '12345'}, {**good, 'number': 123456}, {**good, 'proof': proof.upper()}):
            self.assertFalse(congo_pki.register_request(bad, '192.0.2.9'))
        self.assertEqual(congo_pki.waiting_requests(), [])
        self.assertTrue(congo_pki.register_request(good, '192.0.2.9'))
        # Le nom s'affichera dans le terminal de l'administrateur : rien qui puisse le piéger.
        self.assertEqual(congo_pki.waiting_requests()[0]['name'], 'Poste de bMarieb2J')
        bearer = 'Bearer ' + 'A' * congo_pki.TICKET_LENGTH
        self.assertEqual(congo_pki.answer_request(bearer), (202, b''))
        for unknown in (None, '', 'Bearer ', 'Bearer ' + 'B' * congo_pki.TICKET_LENGTH, 'A' * congo_pki.TICKET_LENGTH):
            self.assertEqual(congo_pki.answer_request(unknown), (404, b''))
        # Une demande par machine : la dernière remplace la précédente ; cinq demandes au plus.
        second = congo_pki.ticket_proof('B' * congo_pki.TICKET_LENGTH)
        self.assertTrue(congo_pki.register_request({'proof': second, 'number': '654321'}, '192.0.2.9'))
        self.assertEqual([item['number'] for item in congo_pki.waiting_requests()], ['654321'])
        self.assertEqual(congo_pki.answer_request(bearer), (404, b''))
        for last in range(10, 17):
            congo_pki.register_request({'proof': congo_pki.ticket_proof('C' * 38 + str(last)), 'number': '000000'}, f'192.0.2.{last}')
        self.assertEqual(len(congo_pki.waiting_requests()), congo_pki.MAX_REQUESTS)
        # Refusée : rien n'est remis, et la réponse ne sert qu'une fois.
        kept = 'Bearer ' + 'C' * 38 + '16'
        self.assertTrue(congo_pki.decide(congo_pki.ticket_proof('C' * 38 + '16'), False))
        self.assertFalse(congo_pki.decide(congo_pki.ticket_proof('C' * 38 + '16'), True))
        self.assertEqual(congo_pki.answer_request(kept), (403, b''))
        self.assertEqual(congo_pki.answer_request(kept), (404, b''))
        # Acceptée : les certificats, scellés par le ticket que seule la machine connaît.
        self.assertTrue(congo_pki.decide(congo_pki.ticket_proof('C' * 38 + '15'), True))
        status, sealed = congo_pki.answer_request('Bearer ' + 'C' * 38 + '15')
        self.assertEqual(status, 200)
        self.assertEqual(set(congo_pki.unseal(sealed, 'C' * 38 + '15')), set(NAMES))
        with self.assertRaises(congo_pki.WrongCode):
            congo_pki.unseal(sealed, 'C' * 38 + '14')
        # Un fichier abîmé ne bloque ni le serveur ni l'administrateur.
        for damaged in ('{"proof": 1}', '[1, {"proof": "x"}, null]', 'pas du JSON'):
            (self.origin / 'demandes.json').write_text(damaged)
            self.assertEqual(congo_pki.waiting_requests(), [])
            self.assertEqual(congo_pki.answer_request('Bearer ' + 'C' * 38 + '14'), (404, b''))
        self.assertTrue(congo_pki.register_request({'proof': congo_pki.ticket_proof('C' * 38 + '14'), 'number': '111111'}, '192.0.2.14'))
        # Une demande sans réponse s'efface d'elle-même au bout de dix minutes.
        with patch.object(congo_pki.time, 'time', return_value=time.time() + congo_pki.REQUEST_LIFE + 1):
            self.assertEqual(congo_pki.waiting_requests(), [])
            self.assertEqual(congo_pki.answer_request('Bearer ' + 'C' * 38 + '14'), (404, b''))

    def test_a_server_without_certificates_takes_no_request(self):
        (self.origin / 'congonet-ca.key').unlink()
        self.assertFalse(congo_pki.register_request({'proof': congo_pki.ticket_proof('A' * 40), 'number': '123456'}, '192.0.2.9'))
        refused = self.run_script(self.origin, 'approve', CONGO_DIST=self.dist)
        self.assertEqual(refused.returncode, 1)
        self.assertIn('rien à remettre', refused.stderr)


if __name__ == '__main__':
    unittest.main()
