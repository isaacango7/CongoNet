"""Expire temporary data even when no phones are connected."""
import threading
from .store import cleanup

def start():
    def run():
        while True:
            try: cleanup()
            except Exception as error:
                print({'service':'congochat','event':'cleanup.failed','type':type(error).__name__})
            threading.Event().wait(30)
    thread=threading.Thread(target=run,name='congochat-retention',daemon=True)
    thread.start()
    return thread
