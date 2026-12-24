"""Controlled routing to developer servers, with proof of endpoint ownership."""
import http.client
import ipaddress
import json
import os
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit

from . import store as s

MAX_RESPONSE = 8 * 1024 * 1024


def validate_endpoint(value):
    try:
        parsed = urlsplit(value)
        address = ipaddress.IPv4Address(parsed.hostname)
        port = parsed.port or 80
        networks = [ipaddress.ip_network(item.strip()) for item in os.environ.get('CONGO_UPSTREAM_NETWORKS', '127.0.0.1/32').split(',')]
        blocked = {int(os.environ.get('CONGO_WEB_PORT', '443')), int(os.environ.get('CONGO_REGISTRY_PORT', '8443'))}
        if (parsed.scheme != 'http' or parsed.username or parsed.password or parsed.path not in ('','/')
                or parsed.query or parsed.fragment or port < 1024 or port in blocked
                or not any(address in network for network in networks)
                or address.is_multicast or address.is_unspecified):
            raise ValueError()
    except (ValueError, TypeError):
        raise s.Problem('Endpoint attendu : http://IP:port (port ≥ 1024), dans un réseau autorisé par CONGO_UPSTREAM_NETWORKS. Les ports CongoNet sont interdits.')
    return f'http://{address}:{port}'


def request(endpoint, path, method='GET', body=None, headers=None, maximum=MAX_RESPONSE):
    parsed = urlsplit(validate_endpoint(endpoint))
    connection = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=5)
    try:
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        payload = response.read(maximum + 1)
        if len(payload) > maximum:
            raise ValueError('Réponse trop volumineuse.')
        return response.status, response.getheaders(), payload
    finally:
        connection.close()


class DependencyParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.external = set()

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        values = [attributes.get('src', ''), attributes.get('poster', '')]
        if tag == 'link':
            values.append(attributes.get('href', ''))
        for value in values:
            parsed = urlsplit(value)
            host = (parsed.hostname or '').lower()
            if host and not (host == 'congo.cd' or host.endswith('.congo.cd') or host == 'congonet.cd' or host.endswith('.congonet.cd')):
                self.external.add(host)


def check_project(user_id, project_id, publish=False):
    with s.db() as connection:
        project, _ = s.project_for(connection, user_id, project_id, write=True)
    if not project['domain'] or not project['endpoint']:
        raise s.Problem('Réservez un domaine et configurez un endpoint avant la vérification.')
    report = dict(ownership=False, manifest=False, reachable=False, external_dependencies=[], errors=[])
    try:
        status, _, body = request(project['endpoint'], '/.well-known/congo-verification', maximum=4096)
        report['ownership'] = status == 200 and body.decode('utf-8').strip() == project['verification_token']
        if not report['ownership']:
            report['errors'].append('La preuve de propriété de l’endpoint est absente ou incorrecte.')
        else:
            status, _, body = request(project['endpoint'], '/congo.json', maximum=65536)
            manifest = json.loads(body) if status == 200 else {}
            report['manifest'] = (isinstance(manifest, dict) and manifest.get('domain') == project['domain']
                and isinstance(manifest.get('name'), str) and bool(manifest['name'].strip())
                and manifest.get('type') == project['type'] and isinstance(manifest.get('version'), str)
                and isinstance(manifest.get('search'), dict) and isinstance(manifest['search'].get('index'), bool))
            if not report['manifest']:
                report['errors'].append('congo.json doit indiquer name, domain, type, version et search.index ; domaine et type doivent correspondre au projet.')
            status, headers, body = request(project['endpoint'], '/', maximum=1024 * 1024)
            report['reachable'] = 200 <= status < 300
            if not report['reachable']:
                report['errors'].append('La page d’accueil ne répond pas avec un statut 2xx.')
            if 'text/html' in dict((key.lower(), value) for key, value in headers).get('content-type', ''):
                parser = DependencyParser()
                parser.feed(body.decode('utf-8', errors='replace'))
                report['external_dependencies'] = sorted(parser.external)
                if parser.external:
                    report['errors'].append('La page d’accueil charge des ressources hors CongoNet.')
    except (OSError, ValueError, UnicodeError, http.client.HTTPException):
        report['errors'].append('Endpoint inaccessible, réponse invalide ou trop volumineuse.')
    report['ready'] = all(report[key] for key in ('ownership','manifest','reachable')) and not report['errors']
    report['scope'] = 'Contrôle de l’endpoint, du manifeste et des ressources HTML de l’accueil ; les dépendances JavaScript/CSS transitives ne sont pas analysées.'
    with s.db(True) as connection:
        latest, _ = s.project_for(connection, user_id, project_id, write=True)
        if latest['version'] != project['version']:
            raise s.Problem('Le projet a changé pendant la vérification. Recommencez.', 409)
        connection.execute('UPDATE projects SET check_result=?,checked_at=? WHERE id=?', (json.dumps(report, ensure_ascii=False), s.now(), project_id))
        if publish and report['ready']:
            connection.execute("UPDATE projects SET status='active',version=version+1,updated_at=? WHERE id=?", (s.now(), project_id))
            indexable = project['indexable'] and manifest['search']['index']
            connection.execute("UPDATE services SET name=?,description=?,status='active',indexable=?,updated_at=? WHERE owner_id=? AND owner_type='project'",
                (project['name'], project['description'], int(indexable), s.registry.now_iso(), project_id))
            connection.execute('INSERT INTO crawl_queue VALUES (?,?) ON CONFLICT(project_id) DO UPDATE SET queued_at=excluded.queued_at', (project_id, s.time.time_ns()))
            s.audit(connection, user_id, 'project.published', project_id, project['domain'])
        else:
            s.audit(connection, user_id, 'project.checked', project_id, 'ready' if report['ready'] else 'failed')
    return report


def route(host):
    with s.db() as connection:
        row = connection.execute("SELECT p.* FROM projects p JOIN services r ON r.domain=p.domain WHERE p.domain=? AND p.status='active' AND r.status='active' AND r.owner_id=p.id AND r.system=0", (host,)).fetchone()
    return dict(row) if row else None


def proxy(handler, project):
    # No credential used by CongoNet itself is sent to a developer endpoint.
    excluded = {'host','connection','keep-alive','transfer-encoding','te','trailer','upgrade','proxy-authorization','proxy-authenticate','content-length'}
    excluded.update(part.strip().lower() for part in handler.headers.get('Connection', '').split(','))
    headers = {key: value for key, value in handler.headers.items() if key.lower() not in excluded and not key.lower().startswith('x-forwarded-')}
    cookies = headers.pop('Cookie', headers.pop('cookie', ''))
    if cookies:
        headers['Cookie'] = '; '.join(part for part in cookies.split(';') if not part.strip().startswith('__Host-congo'))
    headers['Host'] = project['domain']
    headers['X-Forwarded-Proto'] = 'https'
    headers['X-Forwarded-Host'] = project['domain']
    try:
        if handler.headers.get('Transfer-Encoding'):
            handler.send_error(400, 'Transfer-Encoding non accepté')
            return
        length = int(handler.headers.get('Content-Length', '0'))
        if length < 0 or length > 2 * 1024 * 1024:
            handler.send_error(413)
            return
        body = handler.rfile.read(length) if length else None
        status, response_headers, payload = request(project['endpoint'], handler.path, handler.command, body, headers)
        handler.send_response(status)
        hop = {item.strip().lower() for key,value in response_headers if key.lower() == 'connection' for item in value.split(',')}
        for key, value in response_headers:
            if key.lower() in excluded | hop | {'server','date'}:
                continue
            if key.lower() == 'set-cookie' and (re.search(r'(?:^|;)\s*domain\s*=', value, re.I) or value.lstrip().startswith('__Host-congo')):
                continue
            handler.send_header(key, value)
        handler.send_header('Content-Length', str(len(payload)))
        handler.end_headers()
        if handler.command != 'HEAD':
            handler.wfile.write(payload)
    except (OSError, ValueError, s.Problem, http.client.HTTPException):
        handler.send_error(502, 'Application CongoNet indisponible')
