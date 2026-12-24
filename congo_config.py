"""Shared paths, including when binding privileged ports through sudo."""
import os
from pathlib import Path
import pwd

ROOT = Path(__file__).resolve().parent
CALLER_HOME = Path(pwd.getpwuid(int(os.environ['SUDO_UID'])).pw_dir) if os.environ.get('SUDO_UID') else Path.home()
PKI = Path(os.environ.get('CONGO_PKI') or str(CALLER_HOME / 'CongoNetPKI'))


def index_path():
    return Path(os.environ.get('CONGO_INDEX_PATH', str(ROOT / 'data/sites.json')))
