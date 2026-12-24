"""Disposable HTTPS platform for the real-browser smoke test."""
import json
import os
from pathlib import Path
import ssl
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import congo_registry as registry
import congo_web as web
from services.platform import store as s

with tempfile.TemporaryDirectory() as folder:
    registry.DATABASE=Path(folder)/'registry.db'
    s.initialize()
    extra = {}
    encoder = None
    if os.environ.get('MYTUBE_BROWSER_TEST'):
        import subprocess
        import imageio_ffmpeg
        from services.mytube.worker import start_worker
        encoder = start_worker()
        sample = Path(folder)/'mytube-browser.mp4'
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),'-hide_banner','-loglevel','error','-f','lavfi','-i','testsrc2=size=640x360:rate=24','-f','lavfi','-i','sine=frequency=440','-t','5','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-y',str(sample)],check=True)
        extra['sample_path'] = str(sample)
    class Developer(BaseHTTPRequestHandler):
        def do_GET(self):
            with s.db() as connection:
                project=connection.execute('SELECT * FROM projects ORDER BY created_at DESC LIMIT 1').fetchone()
            if not project:
                self.send_error(404);return
            if self.path=='/.well-known/congo-verification':body=project['verification_token'];kind='text/plain'
            elif self.path=='/congo.json':body=json.dumps(dict(name=project['name'],domain=project['domain'],type=project['type'],version='1.0',search={'index':True}));kind='application/json'
            else:body='<html><title>Projet navigateur CongoNet</title><h1>Application publiée avec succès</h1></html>';kind='text/html'
            payload=body.encode();self.send_response(200);self.send_header('Content-Type',kind+'; charset=utf-8');self.send_header('Content-Length',str(len(payload)));self.end_headers();self.wfile.write(payload)
        def log_message(self,*args):pass
    backend=ThreadingHTTPServer(('127.0.0.1',0),Developer)
    threading.Thread(target=backend.serve_forever,daemon=True).start()
    server=ThreadingHTTPServer(('127.0.0.1',0),web.Handler)
    context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(web.PKI/'congo-platform.crt',web.PKI/'congo-platform.key')
    server.socket=context.wrap_socket(server.socket,server_side=True)
    os.environ['CONGO_WEB_PORT']=str(server.server_port)
    print(json.dumps(dict(port=server.server_port,backend_port=backend.server_port,**extra)),flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:
        server.server_close();backend.shutdown();backend.server_close()
        if encoder:
            from services.mytube.worker import STOP
            STOP.set()
            encoder.join(timeout=10)

