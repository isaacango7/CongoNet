"""Persistent publication outbox and daily consistent local backups."""
import json
import subprocess
import sys
import threading
import time
from wanet_config import index_path
from . import store as s


def process_queue():
    with s.db() as connection:
        jobs = connection.execute('SELECT * FROM crawl_queue').fetchall()
    if not jobs:
        return 0
    result = subprocess.run([sys.executable, str(s.ROOT / 'wanetbot.py')], cwd=s.ROOT,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=180)
    if result.returncode != 0:
        print(json.dumps({'service':'worker','event':'index.retry','exit_code':result.returncode}))
        return 0
    indexed = {item.get('domain') for item in json.loads(index_path().read_text())}
    completed = 0
    with s.db(True) as connection:
        for job in jobs:
            service = connection.execute("SELECT domain,indexable,status FROM services WHERE owner_type='project' AND owner_id=?", (job['project_id'],)).fetchone()
            if service and (service['domain'] in indexed or not service['indexable'] or service['status'] != 'active'):
                completed += connection.execute('DELETE FROM crawl_queue WHERE project_id=? AND queued_at=?', (job['project_id'],job['queued_at'])).rowcount
    print(json.dumps({'service':'worker','event':'index.updated','completed':completed,'pending':len(jobs)-completed}))
    return completed


def run():
    last_backup = 0
    while True:
        try:
            if time.time() - last_backup > 86400:
                s.backup()
                last_backup = time.time()
            with s.db(True) as connection:
                connection.execute('DELETE FROM auth_codes WHERE expires_at<=?', (s.now(),))
                connection.execute('DELETE FROM audit_events WHERE created_at<?', (s.now()-90*86400,))
                connection.execute('DELETE FROM devices WHERE created_at<? AND id NOT IN (SELECT device_id FROM sessions)', (s.now()-86400,))
            process_queue()
        except Exception as error:
            print(json.dumps({'service':'worker','event':'job.failed','type':type(error).__name__}))
        time.sleep(30)


def start_worker():
    threading.Thread(target=run, name='wanet-background', daemon=True).start()
