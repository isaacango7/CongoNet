"""Serve an actual local developer project for the console publication flow."""
import argparse
import html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services.platform import store

parser = argparse.ArgumentParser()
parser.add_argument('--project', required=True)
parser.add_argument('--port', type=int, default=9000)
args = parser.parse_args()
with store.db() as connection:
    project = connection.execute('SELECT * FROM projects WHERE id=?', (args.project,)).fetchone()
if not project or not project['domain']:
    raise SystemExit('Créez le projet et réservez son domaine dans la console avant de lancer cette commande.')
project = dict(project)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/.well-known/congo-verification':
            body, kind = project['verification_token'], 'text/plain'
        elif self.path == '/congo.json':
            body, kind = json.dumps(dict(name=project['name'],domain=project['domain'],type=project['type'],version='1.0.0',search={'index':bool(project['indexable'])})), 'application/json'
        elif self.path == '/robots.txt':
            body, kind = 'User-agent: *\nAllow: /\nDisallow: /.well-known/\n', 'text/plain'
        elif self.path == '/':
            name = html.escape(project['name'])
            description = html.escape(project['description'], quote=True)
            body = f'''<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{name}</title><meta name="description" content="{description}"><style>body{{background:#111815;color:#ecf4e8;font:18px system-ui;max-width:750px;margin:90px auto;padding:25px}}h1{{font-size:55px}}a{{color:#b9ef8b}}</style></head><body><p>MON PROJET CONGO</p><h1>{name}</h1><p>{description}</p><p>Cette application est hébergée sur mon serveur et publiée via CongoNet Console.</p><a href="https://congo.cd">Retour à CongoSearch</a></body></html>'''
            kind = 'text/html'
        else:
            self.send_error(404)
            return
        encoded = body.encode()
        self.send_response(200)
        self.send_header('Content-Type', kind + '; charset=utf-8')
        self.send_header('Content-Length', str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)


server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
print(f"Projet {project['name']} : http://127.0.0.1:{args.port} — Ctrl+C pour arrêter")
try:
    server.serve_forever()
except KeyboardInterrupt:
    server.server_close()
