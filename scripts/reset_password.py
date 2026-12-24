"""Local operator recovery. Passwords are never accepted on the command line."""
import argparse
import getpass
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services.platform import store as s

parser = argparse.ArgumentParser(description='Réinitialiser un compte congolais depuis le serveur.')
parser.add_argument('username')
args = parser.parse_args()
with s.db() as connection:
    user = connection.execute('SELECT id FROM users WHERE username=?', (args.username,)).fetchone()
if not user:
    raise SystemExit('Compte introuvable.')
value = getpass.getpass('Nouveau mot de passe (12 caractères minimum) : ')
if value != getpass.getpass('Confirmer le nouveau mot de passe : '):
    raise SystemExit('Les mots de passe ne correspondent pas.')
try:
    encoded = s.hash_password(s.password({'password': value}))
except s.Problem as error:
    raise SystemExit(error.message)
snapshot = s.backup()
with s.db(True) as connection:
    connection.execute('UPDATE users SET password_hash=? WHERE id=?', (encoded, user['id']))
    connection.execute('UPDATE sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL', (s.now(), user['id']))
    s.audit(connection, user['id'], 'password.operator_reset')
print('Mot de passe réinitialisé, toutes les sessions révoquées.')
print('Sauvegarde :', snapshot)
