#!/usr/bin/env python3
"""Prépare les certificats CongoNet sans jamais écraser une clé existante.

- Ancien dossier WanetLinkPKI présent et nouveau dossier absent : l'autorité et
  la clé OIDC sont reprises (copiées), l'ancien dossier reste intact.
- Autorité de certification absente : une nouvelle autorité est créée.
- Certificat serveur absent, ou ne couvrant pas tous les domaines : il est
  (ré)émis par l'autorité présente ; l'ancien est gardé en « .ancien ».
- Clé de signature OIDC absente : elle est créée.

Les clés privées restent dans le dossier PKI (0600), hors du dépôt.
"""
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import sys

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wanet_config import PKI

CA_KEY, CA_CERT = PKI / 'congonet-ca.key', PKI / 'congonet-ca.crt'
SERVER_KEY, SERVER_CERT = PKI / 'wanet-platform.key', PKI / 'wanet-platform.crt'
OIDC_KEY = Path(os.environ.get('WANET_OIDC_KEY', str(PKI / 'wanet-oidc-signing.pem')))
# Les anciens noms restent couverts : ils redirigent vers les nouveaux.
DOMAINS = ['wanet.com', '*.wanet.com', 'congonet.com', '*.congonet.com', 'wanetlink.com', '*.wanetlink.com']
LEGACY = PKI.parent / 'WanetLinkPKI'


def write(path, data, private=False):
    """Création exclusive : échoue plutôt que d'écraser."""
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600 if private else 0o644)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(data)


def pem_key(key):
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())


def create_ca():
    key = rsa.generate_private_key(public_exponent=65537, key_size=4096)
    name = x509.Name([x509.NameAttribute(NameOID.COUNTRY_NAME, 'CD'),
                      x509.NameAttribute(NameOID.ORGANIZATION_NAME, 'CongoNet'),
                      x509.NameAttribute(NameOID.COMMON_NAME, 'CongoNet Root CA')])
    now = datetime.now(timezone.utc)
    certificate = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
        .public_key(key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=3650))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=True, crl_sign=True,
            content_commitment=False, key_encipherment=False, data_encipherment=False,
            key_agreement=False, encipher_only=False, decipher_only=False), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .sign(key, hashes.SHA256()))
    write(CA_KEY, pem_key(key), private=True)
    write(CA_CERT, certificate.public_bytes(serialization.Encoding.PEM))
    return key, certificate


def create_server(ca_key, ca_certificate):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COUNTRY_NAME, 'CD'),
                      x509.NameAttribute(NameOID.ORGANIZATION_NAME, 'Wanet'),
                      x509.NameAttribute(NameOID.COMMON_NAME, 'wanet.com')])
    now = datetime.now(timezone.utc)
    # 820 jours : les appareils Apple refusent les certificats serveur de plus de 825 jours.
    certificate = (x509.CertificateBuilder().subject_name(name).issuer_name(ca_certificate.subject)
        .public_key(key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=820))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.KeyUsage(digital_signature=True, key_encipherment=True, key_cert_sign=False,
            crl_sign=False, content_commitment=False, data_encipherment=False,
            key_agreement=False, encipher_only=False, decipher_only=False), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(domain) for domain in DOMAINS]), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_certificate.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256()))
    write(SERVER_KEY, pem_key(key), private=True)
    write(SERVER_CERT, certificate.public_bytes(serialization.Encoding.PEM))


def adopt_legacy():
    """Reprend l'autorité de l'ancien réseau pour que les applications installées restent valides."""
    if CA_CERT.exists() or not (LEGACY / 'wanetlink-ca.crt').exists() or not (LEGACY / 'wanetlink-ca.key').exists():
        return
    write(CA_KEY, (LEGACY / 'wanetlink-ca.key').read_bytes(), private=True)
    write(CA_CERT, (LEGACY / 'wanetlink-ca.crt').read_bytes())
    old_oidc = LEGACY / 'wanet-oidc-signing.pem'
    if old_oidc.exists() and not OIDC_KEY.exists():
        write(OIDC_KEY, old_oidc.read_bytes(), private=True)
    print(f'Autorité reprise de {LEGACY} (dossier d’origine conservé).')


def covers_all_domains():
    certificate = x509.load_pem_x509_certificate(SERVER_CERT.read_bytes())
    try:
        names = certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName)
    except x509.ExtensionNotFound:
        return False
    return set(DOMAINS) <= set(names)


def main():
    PKI.mkdir(parents=True, exist_ok=True, mode=0o700)
    new_ca = False
    adopt_legacy()
    if SERVER_KEY.exists() != SERVER_CERT.exists():
        raise SystemExit(f'Certificat serveur incomplet dans {PKI} : conserver ou retirer la paire .key/.crt.')
    if SERVER_CERT.exists() and not covers_all_domains() and CA_CERT.exists() and CA_KEY.exists():
        SERVER_KEY.replace(SERVER_KEY.with_suffix('.key.ancien'))
        SERVER_CERT.replace(SERVER_CERT.with_suffix('.crt.ancien'))
        print('Certificat serveur réémis pour couvrir les domaines CongoNet.')
    if not SERVER_CERT.exists():
        if CA_CERT.exists() and CA_KEY.exists():
            ca_key = serialization.load_pem_private_key(CA_KEY.read_bytes(), password=None)
            ca_certificate = x509.load_pem_x509_certificate(CA_CERT.read_bytes())
        elif CA_CERT.exists() or CA_KEY.exists():
            raise SystemExit(f'Autorité incomplète dans {PKI} : il faut congonet-ca.crt et congonet-ca.key.')
        else:
            ca_key, ca_certificate = create_ca()
            new_ca = True
            print(f'Nouvelle autorité de certification : {CA_CERT}')
        create_server(ca_key, ca_certificate)
        print(f'Certificat serveur créé : {SERVER_CERT}')
    else:
        print(f'Certificats existants conservés : {PKI}')
    if not OIDC_KEY.exists():
        OIDC_KEY.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        write(OIDC_KEY, pem_key(rsa.generate_private_key(public_exponent=65537, key_size=3072)), private=True)
        print(f'Clé de connexion OIDC créée : {OIDC_KEY}')
    if new_ca:
        print('')
        print('ATTENTION : cette autorité est nouvelle. Les applications déjà compilées')
        print('(CongoChat, Wanet Search) font confiance à l’autorité du serveur d’origine.')
        print('Pour reprendre ses certificats : sur le serveur d’origine, « ./wanet code »')
        print('affiche la commande d’installation avec son code. Ici, renommer d’abord')
        print(f'le dossier {PKI}, puis lancer cette commande.')


if __name__ == '__main__':
    main()
