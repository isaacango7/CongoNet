"""Consistent SQLite snapshot. Keep copies on a separate local disk."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services.platform.store import backup
if __name__ == '__main__':
    print(backup(sys.argv[1] if len(sys.argv) > 1 else None))
