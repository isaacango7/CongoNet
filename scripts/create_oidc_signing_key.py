#!/usr/bin/env python3
"""Create the CongoNet OIDC RSA signing key outside the source tree."""
import os
from pathlib import Path
import sys
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from congo_config import PKI

target = Path(os.environ.get('CONGO_OIDC_KEY', str(PKI / 'congo-oidc-signing.pem')))
target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
if target.exists():
    raise SystemExit(f'Refusing to overwrite existing key: {target}')
key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
data = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
with os.fdopen(fd, 'wb') as stream:
    stream.write(data)
print(f'Clé OIDC créée avec permissions 0600 : {target}')
