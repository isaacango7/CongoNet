import os
import json
import ssl
import html
import unicodedata

from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urlparse, parse_qs, unquote
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

try:
    from zoneinfo import ZoneInfo
except ImportError:
    ZoneInfo = None


# ============================================================
# CONFIGURATION
# ============================================================

from congo_config import ROOT, PKI, index_path

PORT = int(os.environ.get("CONGO_WEB_PORT", "443"))

# Découverte : les applications CongoNet trouvent ce serveur sans réglage DNS.
# Elles diffusent DISCOVERY_QUESTION sur le réseau local (UDP) ; le serveur
# répond d'où il est, puis l'application vérifie son certificat en HTTPS.
DISCOVERY_PORT = int(os.environ.get("CONGO_DISCOVERY_PORT", "24300"))
DISCOVERY_QUESTION = b"CONGONET?"
DISCOVERY_PATH = "/.well-known/congonet"


def answer_discovery():
    import socket
    answer = json.dumps({"network": "CongoNet", "https": PORT}).encode()
    try:
        listener = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("0.0.0.0", DISCOVERY_PORT))
    except OSError as error:
        print(json.dumps({"service": "web", "event": "discovery-off", "error": str(error)}), flush=True)
        return
    while True:
        try:
            question, sender = listener.recvfrom(64)
            if question.startswith(DISCOVERY_QUESTION):
                listener.sendto(answer, sender)
        except OSError:
            continue


# ============================================================
# PORTE D'INSTALLATION (HTTP simple)
# ============================================================
# Un téléphone qui n'a encore rien de CongoNet (ni application, ni certificat)
# ouvre http://ADRESSE-DU-SERVEUR dans son navigateur et y télécharge les
# applications. Rien d'autre n'est servi en clair : les noms CongoNet sont
# renvoyés vers HTTPS.

HTTP_PORT = int(os.environ.get("CONGO_HTTP_PORT", "80"))
INSTALL_FILES = {
    "/CongoChat.apk": ("dist/CongoChat.apk", "application/vnd.android.package-archive"),
    "/CongoSearch.apk": ("dist/CongoSearch.apk", "application/vnd.android.package-archive"),
    "/CongoGPT.apk": ("dist/CongoGPT.apk", "application/vnd.android.package-archive"),
    "/CongoNet-CA.crt": ("CongoNet-CA.crt", "application/x-x509-ca-cert"),
}
INSTALL_APPS = (
    ("CongoChat", "Messages, appels audio et vidéo, groupes et statuts. Votre compte, c’est votre numéro de téléphone."),
    ("CongoSearch", "Le navigateur du réseau : les sites en .cd s’ouvrent directement et les certificats CongoNet sont déjà reconnus."),
    ("CongoGPT", "Congo GPT, l’assistant du réseau : posez une question, demandez un texte, un tableau ou du code. Il répond sans Internet."),
)
INSTALL_NAMES = {"CongoGPT": "Congo GPT"}
INSTALL_HEAD = """<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#0A66D8"><title>Installer CongoNet</title><style>
*{box-sizing:border-box}body{margin:0;font:17px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:#0C1826;color:#EAF1FA}
header{background:#0A66D8;padding:36px 22px 30px}header div,main{max-width:720px;margin:0 auto}
h1{margin:0 0 8px;font-size:30px;line-height:1.15;letter-spacing:-.02em}header p{margin:0;color:#DCEAFF}
main{padding:22px}article{background:#132337;border-radius:18px;padding:20px;margin-bottom:16px}
h2{margin:0 0 4px;font-size:21px}article p{margin:0 0 16px;color:#B6C6DA}
.get{display:block;text-align:center;background:#FFC928;color:#10233B;font-weight:700;text-decoration:none;border-radius:999px;padding:14px 18px}
.get:focus-visible{outline:3px solid #fff;outline-offset:3px}small{display:block;margin-top:10px;color:#8FA3BC;text-align:center}
h3{margin:26px 0 0;font-size:18px}ol{margin:6px 0 0;padding-left:22px;color:#C9D6E6}li{margin-bottom:8px}
.more{color:#8FA3BC;font-size:15px;margin-top:26px}.more a{color:#9CC4FF}
.warn{background:#3A2A08;border:2px solid #FFC928;color:#FFE9A8}.warn h2{color:#FFC928}.warn p{color:#FFE9A8;margin:0}.warn code{font-size:15px}
</style></head><body><header><div><h1>Installer CongoNet sur ce téléphone</h1>
<p>Aucun réglage : une fois installées, les applications trouvent le réseau toutes seules dès que le téléphone est sur ce Wi-Fi.</p></div></header><main>"""
INSTALL_FOOT = """<h3>Comment faire</h3><ol>
<li>Appuyez sur « Télécharger ». Si le navigateur prévient que ce type de fichier peut être dangereux, choisissez « Télécharger quand même ».</li>
<li>Ouvrez le fichier téléchargé. Si Android le demande, autorisez l’installation depuis votre navigateur.</li>
<li>Ouvrez l’application en restant connecté à ce Wi-Fi.</li></ol>
<p class="more">Sur un ordinateur : réglez son DNS sur l’adresse de ce serveur, installez le <a href="/CongoNet-CA.crt">certificat CongoNet</a>, puis ouvrez https://congo.cd.</p>
</main></body></html>"""


INSTALL_WARNING = """<article class="warn"><h2>Ces applications ne reconnaîtront pas ce serveur</h2>
<p>Elles afficheront « réseau CongoNet introuvable » : elles ne font confiance qu’aux certificats du serveur d’origine, et ce serveur a créé les siens.
La personne qui gère ce serveur y tape <code>./congo info</code> pour voir comment les reprendre.</p></article>"""


def install_page():
    import congo_pki
    cards = [INSTALL_WARNING] if congo_pki.unknown_to_apps(ROOT / "dist") else []
    for name, text in INSTALL_APPS:
        apk = ROOT / "dist" / (name + ".apk")
        if not apk.is_file():
            continue
        version = ROOT / "dist" / (name + ".version")
        detail = "Android 9 ou plus récent, %s Ko" % format(round(apk.stat().st_size / 1024), ",d").replace(",", " ")
        if version.is_file():
            detail = "Version %s, %s" % (html.escape(version.read_text().strip()), detail)
        title = INSTALL_NAMES.get(name, name)
        cards.append('<article><h2>%s</h2><p>%s</p><a class="get" href="/%s.apk" download>Télécharger %s</a><small>%s</small></article>' % (title, text, name, title, detail))
    return (INSTALL_HEAD + "".join(cards) + INSTALL_FOOT).encode()


class InstallHandler(BaseHTTPRequestHandler):
    server_version = "CongoNet"

    def do_GET(self):
        host = self.headers.get("Host", "").split(":")[0].lower().rstrip(".")
        path = self.path.split("?", 1)[0]
        if host in ("congo.cd", "congonet.cd") or host.endswith((".congo.cd", ".congonet.cd")):
            self.send_response(308)
            self.send_header("Location", "https://%s%s%s" % (host, "" if PORT == 443 else ":%d" % PORT, self.path))
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if path in INSTALL_FILES:
            name, kind = INSTALL_FILES[path]
            target = ROOT / name
            body = None
            if path == "/CongoNet-CA.crt":
                # Toujours l'autorité de CE serveur, pas la copie publiée avec le code.
                import congo_pki
                body = congo_pki.authority()
            if body is None:
                if not target.is_file():
                    self.send_error(404)
                    return
                body = target.read_bytes()
            headers = {"Content-Disposition": 'attachment; filename="%s"' % path[1:]}
        elif path == "/":
            body, kind, headers = install_page(), "text/html; charset=utf-8", {}
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    do_HEAD = do_GET

    def log_error(self, format, *args):
        pass  # déjà noté par log_request

    def log_message(self, format, *args):
        print(json.dumps({"service": "web", "event": "install", "path": self.path.split("?", 1)[0], "timestamp": datetime.now(timezone.utc).isoformat()}), flush=True)


def open_install_door():
    """Écoute en HTTP simple ; sans effet si le port est pris ou désactivé (CONGO_HTTP_PORT=0)."""
    if not HTTP_PORT:
        return None
    try:
        return ThreadingHTTPServer(("0.0.0.0", HTTP_PORT), InstallHandler)
    except OSError as error:
        print(json.dumps({"service": "web", "event": "install-door-off", "port": HTTP_PORT, "error": str(error)}), flush=True)
        return None


# ============================================================
# SITES STATIQUES
# ============================================================

HOSTS = {
    "congonet.cd": "congonet.cd",
    "www.congonet.cd": "congonet.cd",
    "congochat.congo.cd": "congochat.congo.cd",
}

HOSTS = {

    # Site officiel du projet CongoNet
    "congonet.cd":
        ROOT / "sites/main",

    "www.congonet.cd":
        ROOT / "sites/main",

    # Services CongoNet
    "chat.congo.cd":
        ROOT / "sites/chat",

    "video.congo.cd":
        ROOT / "sites/video",

    "files.congo.cd":
        ROOT / "sites/files",
}


# ============================================================
# ASSETS
# ============================================================

CONGO_FAVICON = (
    ROOT
    / "assets"
    / "congo-favicon.svg"
)

TIME_FAVICON = (
    ROOT
    / "assets"
    / "congo-time-favicon.svg"
)


# ============================================================
# TYPES MIME
# ============================================================

CONTENT_TYPES = {

    ".html":
        "text/html; charset=utf-8",

    ".htm":
        "text/html; charset=utf-8",

    ".css":
        "text/css; charset=utf-8",

    ".js":
        "application/javascript; charset=utf-8",

    ".json":
        "application/json; charset=utf-8",

    ".svg":
        "image/svg+xml",

    ".png":
        "image/png",

    ".jpg":
        "image/jpeg",

    ".jpeg":
        "image/jpeg",

    ".gif":
        "image/gif",

    ".ico":
        "image/x-icon",

    ".webp":
        "image/webp",

    ".mp4":
        "video/mp4",

    ".mp3":
        "audio/mpeg",

    ".pdf":
        "application/pdf",
}


# ============================================================
# INDEX CONGOBOT
# ============================================================

def load_sites():

    index_file = index_path()

    try:

        if index_file.exists():
            with open(index_file, "r", encoding="utf-8") as file:
                sites = json.load(file)
        else:
            sites = []
        # Hide unpublished/non-indexable services immediately, even before a crawl.
        import congo_registry
        allowed = {item['domain'] for item in congo_registry.get_services(True, True)}
        sites = [item for item in sites if item.get('domain') in allowed and item.get('domain') != 'registry.congo.cd' and not (item.get('domain') == 'mytube.congo.cd' and urlparse(item.get('url', '')).path in ('/watch','/shorts'))]
        direct = [
            ('Compte Congolais','compte.congo.cd','/','Créer votre adresse @congo.cd et gérer vos comptes.','Compte'),
            ('CongoNet Console','console.congo.cd','/','Créer, vérifier et publier un projet CongoNet.','Développeurs'),
            ('CongoChat — Messagerie et appels CongoNet','congochat.congo.cd','/','CongoChat est la messagerie de CongoNet pour les discussions privées, les conversations de groupe, le partage de photos, vidéos et fichiers, ainsi que les appels audio et vidéo. Connectez-vous avec Compte Congolais et échangez sur le réseau local, sans dépendre de l’Internet extérieur.','Communication'),
            ('Congo GPT — Assistant du réseau CongoNet','gpt.congo.cd','/','Congo GPT répond à vos questions, écrit des textes, des tableaux et du code. Il fonctionne sur le serveur du réseau, sans Internet.','Assistant'),
            ('MyTube','mytube.congo.cd','/','Découvrir les vidéos et les créateurs CongoNet.','Vidéo'),
            ('MyTube Studio','mytube.congo.cd','/studio','Gérer votre chaîne, vos vidéos et vos playlists.','Vidéo'),
            ('Publier sur MyTube','mytube.congo.cd','/upload','Envoyer une vidéo ou un Short et choisir une miniature.','Vidéo'),
            ('MyTube Shorts','mytube.congo.cd','/shorts','Regarder les vidéos courtes du réseau.','Vidéo'),
            ('CongoNet','congonet.cd','/','Découvrir le réseau CongoNet.','CongoNet'),
            ('Écosystème CongoNet','congonet.cd','/ecosysteme.html','Parcourir les services du réseau.','CongoNet'),
            ('Fonctionnement CongoNet','congonet.cd','/fonctionnement.html','Comprendre le DNS, HTTPS et CongoBot.','CongoNet'),
            ('Développeurs CongoNet','congonet.cd','/developpeurs.html','Publier votre service sur CongoNet.','CongoNet'),
        ]
        seen = {item.get('url') for item in sites}
        for title,domain,path,description,category in direct:
            url = 'https://' + domain + path
            if domain in allowed and url not in seen:
                sites.append(dict(title=title,url=url,domain=domain,description=description,content=description,category=category,type='page',favicon='https://'+domain+'/favicon.svg'))
                seen.add(url)
        from services.mytube.store import channel_index_cards
        sites.extend(channel_index_cards())
        return sites

    except Exception as error:

        print(
            "Erreur chargement index :",
            error
        )

        return []


# ============================================================
# NORMALISATION RECHERCHE
# ============================================================

def normalize(text):

    if not text:
        return ""

    text = str(text).lower()

    text = unicodedata.normalize(
        "NFD",
        text
    )

    return "".join(
        char
        for char in text
        if unicodedata.category(char) != "Mn"
    )


# ============================================================
# CLASSEMENT CONGO SEARCH
# ============================================================

def score(site, query):

    words = normalize(query).split()

    title = normalize(
        site.get("title", "")
    )

    url = normalize(
        site.get("url", "")
    )

    description = normalize(
        site.get("description", "")
    )

    keywords = normalize(
        site.get("keywords", "")
    )

    category = normalize(
        site.get("category", "")
    )

    content = normalize(
        site.get("content", "")
    )

    total = 0

    for word in words:

        if word in title:
            total += 10

        if word in url:
            total += 8

        if word in description:
            total += 5

        if word in keywords:
            total += 4

        if word in category:
            total += 3

        if word in content:
            total += 1

    return total


# ============================================================
# CONGO SEARCH
# ============================================================

def search_page(query=""):

    sites = load_sites()
    if query.strip():
        from services.mytube.store import search_cards
        sites.extend(search_cards(query))

    results = []

    if query.strip():

        for site in sites:

            value = score(
                site,
                query
            )

            if value > 0:

                results.append(
                    (
                        value,
                        site
                    )
                )

        results.sort(
            key=lambda item: (
                -item[0],
                item[1].get(
                    "title",
                    ""
                )
            )
        )


    cards = ""


    for _, site in results:

        title = site.get(
            "title",
            "Site CongoNet"
        )

        url = site.get(
            "url",
            "#"
        )

        description = site.get(
            "description",
            ""
        )

        category = site.get(
            "category",
            "CongoNet"
        )

        favicon = site.get(
            "favicon"
        )

        if not favicon:

            favicon = (
                url.rstrip("/")
                + "/favicon.svg"
            )


        cards += f"""
        <div class="result">

            <div class="site-line">

                <div class="favicon-box">

                    <img
                        src="{html.escape(favicon)}"
                        alt=""
                    >

                </div>

                <div>

                    <div class="site-name">
                        {html.escape(title)}
                    </div>

                    <div class="url">
                        {html.escape(url)}
                    </div>

                </div>

            </div>


            <a
                class="result-title"
                href="{html.escape(url)}"
            >
                {html.escape(title)}
            </a>


            <p class="description">
                {html.escape(description)}
            </p>


            <span class="category">
                {html.escape(category)}
            </span>

        </div>
        """


    if query and not results:

        cards = """
        <div class="empty">

            <div class="empty-icon">
                🔎
            </div>

            Aucun résultat trouvé.

        </div>
        """


    safe_query = html.escape(
        query
    )

    suggestion_values = []
    for site in sites:
        suggestion_values.extend((site.get("title", ""), site.get("url", "")))
    suggestions_markup = "".join(
        f'<option value="{html.escape(value, quote=True)}"></option>'
        for value in dict.fromkeys(v.strip() for v in suggestion_values if v and v.strip())
    )


    if query:

        summary = f"""
        <div class="summary">
            {len(results)} résultat(s)
            pour « {safe_query} »
        </div>
        """

    else:

        summary = """
        <div class="summary">
            Recherchez dans l’écosystème CongoNet.
        </div>
        """


    return f"""<!DOCTYPE html>

<html lang="fr">

<head>

<meta charset="UTF-8">

<meta
name="viewport"
content="width=device-width, initial-scale=1.0"
>

<title>
{"Résultats pour " + safe_query + " - " if query else ""}
CongoSearch
</title>

<meta
name="description"
content="Moteur de recherche de l'écosystème CongoNet"
>

<meta
name="keywords"
content="congo, recherche, moteur de recherche, sites, applications"
>

<link
rel="icon"
type="image/svg+xml"
href="/favicon.svg"
>

<style>

* {{
    box-sizing: border-box;
}}

html {{
    background: #090b0d;
}}

body {{

    margin: 0;

    background:
        radial-gradient(ellipse 90% 32% at 60% -8%, #242729 0%, #111416 60%, transparent 100%),
        radial-gradient(ellipse 70% 34% at -5% 32%, #171a1c 0%, transparent 100%),
        #090b0d;

    color: #eeeeee;

    font-family:
        -apple-system,
        BlinkMacSystemFont,
        "Segoe UI",
        Arial,
        sans-serif;

    min-height: 100vh;
}}

header {{

    border-bottom: 1px solid #222;

    padding:
        38px
        34px
        34px;
}}

.header-inner {{

    max-width: 760px;

    margin: auto;
}}

.top-bar {{

    display: flex;

    align-items: center;

    justify-content: space-between;
}}

.logo {{

    font-size: 36px;

    font-weight: 750;

    letter-spacing: -2px;

    line-height: 1;
}}

.logo .search-word {{

    color: #888;
}}

.profile {{

    width: 44px;

    height: 44px;

    border-radius: 50%;

    background: #181818;

    border: 1px solid #333;

    display: flex;

    align-items: center;

    justify-content: center;

    font-size: 20px;
}}

.search {{

    width: 100%;

    height: 50px;

    margin-top: 26px;

    display: flex;

    align-items: center;

    background: #181818;

    border: 1px solid #393939;

    border-radius: 40px;

    overflow: hidden;
}}

.search:focus-within {{

    border-color: #666;

    background: #1c1c1c;
}}

.search input {{

    flex: 1;

    min-width: 0;

    height: 100%;

    padding:
        0
        24px;

    background: transparent;

    color: white;

    border: 0;

    outline: 0;

    font-size: 16px;
}}

.search input::placeholder {{

    color: #777;
}}

.search button {{

    width: 46px;

    min-width: 46px;

    height: 46px;

    margin-right: 2px;

    border: 0;

    border-radius: 50%;

    background: white;

    color: black;

    padding: 0;

    display: flex;

    align-items: center;

    justify-content: center;

    cursor: pointer;
}}

.tabs {{

    margin-top: 28px;

    display: flex;

    align-items: center;

    overflow-x: auto;

    scrollbar-width: none;

    white-space: nowrap;
}}

.tabs::-webkit-scrollbar {{

    display: none;
}}

.tab + .tab {{
    margin-left: 28px;
}}
.tab {{

    color: #777;

    font-size: 15px;

    padding-bottom: 10px;
}}

.tab.active {{

    color: white;

    border-bottom:
        2px solid
        white;
}}

main {{

    max-width: 760px;

    margin:
        42px
        auto;

    padding:
        0
        34px
        80px;
}}

.summary {{

    color: #777;

    font-size: 16px;

    margin-bottom: 40px;
}}

.result {{
    margin: 0 0 16px;
    padding: 22px;
    border: 1px solid #222628;
    border-radius: 24px;
    background: linear-gradient(135deg, #191c1e, #15181a);
}}

.site-line {{

    display: flex;

    align-items: center;
}}

.favicon-box {{

    margin-right: 12px;

    flex: none;

    width: 44px;

    height: 44px;

    border-radius: 13px;

    background: #151515;

    display: flex;

    align-items: center;

    justify-content: center;

    overflow: hidden;

    flex-shrink: 0;
}}

.favicon-box img {{

    width: 32px;

    height: 32px;

    object-fit: contain;
}}

.site-name {{

    font-size: 16px;

    color: #eee;
}}

.url {{

    color: #777;

    font-size: 14px;

    margin-top: 3px;

    word-break: break-all;
}}

.result-title {{

    display: block;

    color: #f1f3f4;

    font-size: 21px;

    line-height: 1.25;

    text-decoration: none;

    margin: 13px 0 9px;
}}

.description {{

    color: #b8b8b8;

    margin:
        7px
        0
        13px;

    line-height: 1.55;

    font-size: 17px;
}}

.category {{

    color: #666;

    font-size: 14px;
}}

.empty {{

    color: #888;

    padding:
        60px
        0;

    text-align: center;

    font-size: 18px;
}}

.empty-icon {{

    font-size: 34px;

    margin-bottom: 15px;
}}

@media (max-width: 600px) {{
    header {{ padding: 28px 20px 22px; }}
    main {{ margin: 26px auto; padding: 0 20px 60px; }}
    .result {{ padding: 18px; border-radius: 22px; }}
}}

</style>

</head>

<body>

<header>

<div class="header-inner">

<div class="top-bar">

    <div class="logo">

        Congo<span class="search-word">Search</span>

    </div>

    <a class="profile" href="https://compte.congo.cd" title="Compte Congolais" aria-label="Gérer mon compte congolais">👤</a>

</div>


<form
class="search"
action="/search"
method="get"
>

<input
name="q"
value="{safe_query}"
placeholder="Rechercher dans CongoNet..."
autocomplete="off"
list="congo-suggestions"
>

<datalist id="congo-suggestions">{suggestions_markup}</datalist>

<button
type="submit"
aria-label="Rechercher"
>

<svg
width="20"
height="20"
viewBox="0 0 24 24"
fill="none"
stroke="currentColor"
stroke-width="2.2"
stroke-linecap="round"
stroke-linejoin="round"
>

<circle
cx="11"
cy="11"
r="7">
</circle>

<line
x1="16.5"
y1="16.5"
x2="21"
y2="21">
</line>

</svg>

</button>

</form>


<div class="tabs">

<div class="tab active">
Tous
</div>

<div class="tab">
Images
</div>

<div class="tab">
Actualités
</div>

<div class="tab">
Vidéos
</div>

</div>

</div>

</header>


<main>

{summary}

{cards}

</main>

</body>

</html>
"""


# ============================================================
# CONGO TIME
# ============================================================

def get_congo_timezone():

    if ZoneInfo is not None:

        try:

            return (
                ZoneInfo(
                    "Africa/Kinshasa"
                ),
                "Africa/Kinshasa"
            )

        except Exception:

            pass

    return (
        timezone(
            timedelta(
                hours=1
            )
        ),
        "UTC+01:00"
    )


def congo_time_data():

    tz, timezone_name = (
        get_congo_timezone()
    )

    now = datetime.now(
        tz
    )

    return {

        "datetime":
            now.isoformat(
                timespec="milliseconds"
            ),

        "date":
            now.strftime(
                "%Y-%m-%d"
            ),

        "time":
            now.strftime(
                "%H:%M:%S"
            ),

        "timezone":
            timezone_name,

        "utc_offset":
            now.strftime(
                "%z"
            ),

        "unix":
            int(
                now.timestamp()
            ),

        "unix_ms":
            int(
                now.timestamp()
                * 1000
            ),

        "source":
            "CongoNet Time",

        "server":
            "CongoNet",

        "version":
            "v1"
    }


def congo_time_page():

    return """<!DOCTYPE html>

<html lang="fr">

<head>

<meta charset="UTF-8">

<meta
name="viewport"
content="width=device-width,initial-scale=1"
>

<title>CongoNet Time</title>

<meta
name="description"
content="Service officiel de date et heure de l'écosystème CongoNet."
>

<meta
name="keywords"
content="heure, date, time, congo, api"
>

<link
rel="icon"
type="image/svg+xml"
href="/favicon.svg"
>

<style>

* {
    box-sizing: border-box;
}

body {

    margin: 0;

    min-height: 100vh;

    background: #080808;

    color: white;

    font-family:
        -apple-system,
        BlinkMacSystemFont,
        "Segoe UI",
        Arial,
        sans-serif;

    display: flex;

    justify-content: center;

}

.container {

    width: 100%;

    max-width: 850px;

    padding:
        50px
        30px
        80px;
}

.top {

    display: flex;

    align-items: center;

    justify-content: space-between;

    margin-bottom: 90px;
}

.brand {

    font-size: 27px;

    font-weight: 750;
}

.brand span {

    color: #777;
}

.status > * + * {

    margin-left: 8px;
}

.status {

    display: flex;

    align-items: center;

    color: #888;

    font-size: 14px;
}

.dot {

    width: 9px;

    height: 9px;

    border-radius: 50%;

    background: #777;
}

.dot.online {

    background: #fff;
}

.clock {

    font-size: clamp(
        64px,
        15vw,
        120px
    );

    line-height: 1;

    font-weight: 650;

    letter-spacing: -5px;
}

.date {

    margin-top: 25px;

    font-size: 25px;

    color: #aaa;
}

.zone {

    margin-top: 12px;

    color: #666;

    font-size: 16px;
}

.divider {

    height: 1px;

    background: #222;

    margin:
        70px
        0
        35px;
}

.api-title {

    font-size: 21px;

    font-weight: 650;

    margin-bottom: 10px;
}

.api-description {

    color: #888;

    line-height: 1.6;

    margin-bottom: 20px;
}

.endpoint {

    background: #111;

    border: 1px solid #292929;

    border-radius: 15px;

    padding: 18px;

    color: #ddd;

    font-family: monospace;

    overflow-x: auto;
}

.api-link {

    display: inline-block;

    margin-top: 18px;

    color: #8ab4f8;

    text-decoration: none;
}

.footer {

    margin-top: 65px;

    color: #555;

    font-size: 13px;
}

</style>

</head>

<body>

<div class="container">

    <div class="top">

        <div class="brand">
            CongoNet<span>Time</span>
        </div>

        <div class="status">

            <div
                id="statusDot"
                class="dot"
            ></div>

            <span id="statusText">
                Synchronisation...
            </span>

        </div>

    </div>


    <div
        id="clock"
        class="clock"
    >
        --:--:--
    </div>


    <div
        id="date"
        class="date"
    >
        Chargement...
    </div>


    <div class="zone">

        Fuseau horaire :
        <span id="timezone">
            Africa/Kinshasa
        </span>

    </div>


    <div class="divider"></div>


    <div class="api-title">
        API CongoNet Time
    </div>


    <div class="api-description">

        Les applications CongoNet peuvent
        obtenir l'heure officielle du réseau
        sans utiliser une API Internet externe.

    </div>


    <div class="endpoint">

GET https://time.congo.cd/api/v1/now

    </div>


    <a
        class="api-link"
        href="/api/v1/now"
    >
        Voir la réponse JSON
    </a>


    <div class="footer">

        Source V1 :
        horloge du serveur principal CongoNet.

    </div>

</div>


<script>

let baseServerMs = null;
let basePerformance = null;

const clockElement =
    document.getElementById("clock");

const dateElement =
    document.getElementById("date");

const timezoneElement =
    document.getElementById("timezone");

const statusDot =
    document.getElementById("statusDot");

const statusText =
    document.getElementById("statusText");


async function synchronize() {

    try {

        const response =
            await fetch(
                "/api/v1/now",
                {
                    cache: "no-store"
                }
            );

        if (!response.ok) {
            throw new Error("API indisponible");
        }

        const data =
            await response.json();

        baseServerMs =
            data.unix_ms;

        basePerformance =
            performance.now();

        timezoneElement.textContent =
            data.timezone;

        statusDot.classList.add(
            "online"
        );

        statusText.textContent =
            "Synchronisé";

    }

    catch (error) {

        statusDot.classList.remove(
            "online"
        );

        statusText.textContent =
            "Non synchronisé";

    }

}


function currentServerDate() {

    if (
        baseServerMs === null
        ||
        basePerformance === null
    ) {

        return null;

    }

    const elapsed =
        performance.now()
        - basePerformance;

    return new Date(
        baseServerMs
        + elapsed
    );

}


function render() {

    const date =
        currentServerDate();

    if (!date) {
        return;
    }


    clockElement.textContent =
        new Intl.DateTimeFormat(
            "fr-FR",
            {
                timeZone:
                    "Africa/Kinshasa",

                hour:
                    "2-digit",

                minute:
                    "2-digit",

                second:
                    "2-digit",

                hour12:
                    false
            }
        ).format(
            date
        );


    dateElement.textContent =
        new Intl.DateTimeFormat(
            "fr-FR",
            {
                timeZone:
                    "Africa/Kinshasa",

                weekday:
                    "long",

                day:
                    "numeric",

                month:
                    "long",

                year:
                    "numeric"
            }
        ).format(
            date
        );

}


synchronize();

setInterval(
    render,
    250
);

setInterval(
    synchronize,
    30000
);

</script>

</body>

</html>
"""


# ============================================================
# SERVEUR
# ============================================================

class Handler(
    BaseHTTPRequestHandler
):


    def send_bytes(
        self,
        content,
        content_type,
        status=200
    ):

        self.send_response(
            status
        )

        self.send_header(
            "Content-Type",
            content_type
        )

        self.send_header(
            "Content-Length",
            str(
                len(content)
            )
        )

        self.send_header(
            "Cache-Control",
            "no-store"
        )

        self.end_headers()

        self.wfile.write(
            content
        )


    def send_file(
        self,
        filepath
    ):

        if not filepath.exists():

            self.send_error(
                404
            )

            return

        content = (
            filepath.read_bytes()
        )

        content_type = (
            CONTENT_TYPES.get(
                filepath.suffix.lower(),
                "application/octet-stream"
            )
        )

        self.send_bytes(
            content,
            content_type
        )


    def send_json(
        self,
        data,
        status=200
    ):

        content = json.dumps(
            data,
            ensure_ascii=False,
            indent=2
        ).encode(
            "utf-8"
        )

        self.send_bytes(
            content,
            "application/json; charset=utf-8",
            status
        )


    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def platform_request(self):
        from services.congochat.http import handle as handle_congochat
        if handle_congochat(self):
            return True
        from services.congogpt.http import handle as handle_congogpt
        if handle_congogpt(self):
            return True
        from services.mytube.http import handle as handle_mytube
        if handle_mytube(self):
            return True
        from services.platform.http import handle
        from services.platform.gateway import route, proxy
        if handle(self):
            return True
        host = self.headers.get('Host', '').split(':')[0].lower()
        if host.endswith('.congo.cd'):
            project = route(host)
            if project:
                proxy(self, project)
                return True
        return False

    def do_POST(self):
        if not (self.pki_request() or self.platform_request()):
            self.send_error(404)

    do_PUT = do_POST
    do_PATCH = do_POST
    do_DELETE = do_POST
    do_OPTIONS = do_POST
    do_HEAD = do_POST

    def network_card(self):
        """Carte de visite du réseau : une application vérifie ainsi qu'elle parle bien à un serveur CongoNet."""
        if self.path.split('?', 1)[0] != DISCOVERY_PATH:
            return False
        self.send_json({"network": "CongoNet", "https": PORT})
        return True

    def pki_request(self):
        """Une machine demande les certificats (POST), puis vient aux nouvelles (GET). L'administrateur
        répond sur ce serveur avec ./congo accepter : rien n'est remis sans son accord."""
        if self.path.split('?', 1)[0] != '/.well-known/congonet-pki/demande':
            return False
        import congo_pki
        status, content, result = 404, b'', None
        if self.command == 'POST':
            try:
                size = int(self.headers.get('Content-Length', '0'))
                body = json.loads(self.rfile.read(size)) if 0 < size <= 2048 else None
            except (ValueError, UnicodeError):
                body = None
            if body is None:
                self.close_connection = True  # rien n'a été lu de ce qui suit : la connexion ne resservira pas
            if congo_pki.register_request(body, self.client_address[0]):
                status, result = 201, 'demandés'
        elif self.command == 'GET':
            status, content = congo_pki.answer_request(self.headers.get('Authorization'))
            result = {200: 'remis', 403: 'refusés'}.get(status)
        if result:
            print(json.dumps({"service": "web", "event": "certificats", "result": result, "from": self.client_address[0],
                              "timestamp": datetime.now(timezone.utc).isoformat()}), flush=True)
        self.send_bytes(content, 'application/octet-stream', status)
        return True

    def pki_transfer(self):
        """Remet les certificats, scellés, à une nouvelle machine qui présente le code de ./congo code."""
        if self.path.split('?', 1)[0] != '/.well-known/congonet-pki':
            return False
        import congo_pki
        sealed = congo_pki.sealed_for(self.headers.get('Authorization'))
        # Qui a demandé les clés du réseau, et avec quel résultat : jamais le code ni sa preuve.
        print(json.dumps({"service": "web", "event": "certificats", "result": "refusés" if sealed is None else "remis",
                          "from": self.client_address[0], "timestamp": datetime.now(timezone.utc).isoformat()}), flush=True)
        if sealed is None:
            self.send_error(404)
        else:
            self.send_bytes(sealed, 'application/octet-stream')
        return True

    def do_GET(self):
        if self.network_card() or self.pki_request() or self.pki_transfer() or self.platform_request():
            return

        host = (
            self.headers
            .get(
                "Host",
                ""
            )
            .split(":")[0]
            .lower()
        )

        parsed = urlparse(
            self.path
        )


        known_hosts = set(HOSTS) | {"congo.cd", "www.congo.cd", "search.congo.cd", "time.congo.cd", "registry.congo.cd"}
        if host in known_hosts and parsed.path == "/robots.txt":
            self.send_bytes(b"User-agent: *\nDisallow: /api/\n", "text/plain; charset=utf-8")
            return

        if host == "registry.congo.cd":
            self.proxy_registry()
            return

        # ====================================================
        # CONGO SEARCH
        # ====================================================

        if host in (

            "congo.cd",
            "www.congo.cd",
            "search.congo.cd"

        ):

            if parsed.path in (

                "/favicon.svg",
                "/favicon.ico"

            ):

                self.send_file(
                    CONGO_FAVICON
                )

                return


            query = (
                parse_qs(
                    parsed.query
                )
                .get(
                    "q",
                    [""]
                )[0]
            )


            body = search_page(
                query
            ).encode(
                "utf-8"
            )


            self.send_bytes(
                body,
                "text/html; charset=utf-8"
            )

            return


        # ====================================================
        # CONGO TIME
        # ====================================================

        if host == "time.congo.cd":

            if parsed.path in (

                "/favicon.svg",
                "/favicon.ico"

            ):

                self.send_file(
                    TIME_FAVICON
                )

                return


            if parsed.path == "/api/v1/now":

                self.send_json(
                    congo_time_data()
                )

                return


            if parsed.path == "/api/v1/health":

                self.send_json(
                    {
                        "status":
                            "ok",

                        "service":
                            "CongoNet Time",

                        "version":
                            "v1"
                    }
                )

                return


            if parsed.path in (
                "",
                "/",
                "/index.html"
            ):

                body = (
                    congo_time_page()
                    .encode(
                        "utf-8"
                    )
                )

                self.send_bytes(
                    body,
                    "text/html; charset=utf-8"
                )

                return


            self.send_error(
                404,
                "Ressource CongoNet Time introuvable"
            )

            return


        # ====================================================
        # SITES STATIQUES
        # ====================================================

        directory = HOSTS.get(
            host
        )


        if not directory:

            self.send_error(
                404,
                "Site CongoNet inconnu"
            )

            return


        requested = unquote(parsed.path)


        if requested == "/":

            requested = (
                "/index.html"
            )


        if requested == "/favicon.ico":

            svg_favicon = (
                directory
                / "favicon.svg"
            )

            if svg_favicon.exists():

                self.send_file(
                    svg_favicon
                )

                return


        filepath = (
            directory
            / requested.lstrip("/")
        ).resolve()


        base = (
            directory.resolve()
        )


        if (
            filepath != base
            and base
            not in filepath.parents
        ):

            self.send_error(
                403
            )

            return


        if filepath.is_dir():

            filepath = (
                filepath
                / "index.html"
            )


        self.send_file(
            filepath
        )


    def proxy_registry(self):
        # TLS is verified against the local CA with the registry DNS identity.
        import http.client
        import socket
        connection = http.client.HTTPSConnection(
            "registry.congo.cd", int(os.environ.get("CONGO_REGISTRY_PORT", "8443")),
            timeout=8, context=ssl.create_default_context(cafile=str(PKI / "congonet-ca.crt")))
        connection._create_connection = lambda address, timeout, source_address=None: socket.create_connection(
            ("127.0.0.1", address[1]), timeout, source_address)
        try:
            connection.request("GET", self.path, headers={"Host": "registry.congo.cd"})
            response = connection.getresponse()
            body = response.read(4 * 1024 * 1024 + 1)
            if len(body) > 4 * 1024 * 1024:
                raise ValueError("Registry response too large")
            self.send_response(response.status)
            self.send_header("Content-Type", response.getheader("Content-Type", "application/octet-stream"))
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        except (OSError, ValueError, http.client.HTTPException):
            self.send_error(502, "CongoNet Registry indisponible")
        finally:
            connection.close()

    def log_message(
        self,
        format,
        *args
    ):

        # Never log query strings: SSO callbacks contain one-use credentials.
        print(json.dumps({"service": "web", "event": "request", "host": getattr(self, 'headers', {}).get('Host', ''),
            "path": urlparse(getattr(self, 'path', '')).path, "timestamp": datetime.now(timezone.utc).isoformat()}))


# ============================================================
# HTTPS
# ============================================================

def run_server():
    import threading
    threading.Thread(target=answer_discovery, daemon=True).start()
    door = open_install_door()
    if door:
        threading.Thread(target=door.serve_forever, daemon=True).start()
    server = ThreadingHTTPServer(
        (
            "0.0.0.0",
            PORT
        ),
        Handler
    )


    context = ssl.SSLContext(
        ssl.PROTOCOL_TLS_SERVER
    )


    context.load_cert_chain(

        certfile=str(
            PKI
            / "congo-platform.crt"
        ),

        keyfile=str(
            PKI
            / "congo-platform.key"
        )

    )


    server.socket = (
        context.wrap_socket(
            server.socket,
            server_side=True
        )
    )


    print("")
    print("====================================")
    print("          CONGO PLATFORM")
    print("====================================")
    print("")
    print("🔎 https://congo.cd")
    print("🔎 https://search.congo.cd")
    print("")
    print("🕒 https://time.congo.cd")
    print("🕒 https://time.congo.cd/api/v1/now")
    print("")
    print("🌐 https://congonet.cd")
    print("")
    print("💬 https://chat.congo.cd")
    print("🎬 https://mytube.congo.cd")
    print("✨ https://gpt.congo.cd")
    print("📁 https://files.congo.cd")
    print("")
    print(f"🔐 HTTPS actif :{PORT}")
    print("👤 https://compte.congo.cd")
    print("🛠 https://console.congo.cd")
    print("")


    # Binding :443 may require sudo; account data and requests run as the caller.
    if hasattr(os, 'geteuid') and os.geteuid() == 0 and os.environ.get('SUDO_UID'):
        import pwd
        user = pwd.getpwuid(int(os.environ['SUDO_UID']))
        os.initgroups(user.pw_name, user.pw_gid)
        os.setgid(user.pw_gid)
        os.setuid(user.pw_uid)
    from services.platform import store
    from services.platform.worker import start_worker
    from services.mytube.worker import start_worker as start_mytube_worker
    store.initialize()
    start_worker()
    start_mytube_worker()
    from services.congochat.worker import start as start_congochat_worker
    start_congochat_worker()
    # Congo GPT : dès que le moteur est prêt, il lit sa consigne une fois pour toutes.
    from services.congogpt import engine as congogpt_engine
    threading.Thread(target=congogpt_engine.wait_until_ready, daemon=True, name="congogpt-demarrage").start()

    try:

        server.serve_forever()


    except KeyboardInterrupt:

        print("")
        print(
            "Arrêt de CongoNet..."
        )

        server.server_close()


if __name__ == "__main__":
    run_server()
