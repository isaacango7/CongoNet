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

from wanet_config import ROOT, PKI, index_path

PORT = int(os.environ.get("WANET_WEB_PORT", "443"))


# ============================================================
# SITES STATIQUES
# ============================================================

# Anciens noms du réseau : redirigés vers les nouveaux.
LEGACY_HOSTS = {
    "wanetlink.com": "congonet.com",
    "www.wanetlink.com": "congonet.com",
    "freechat.wanet.com": "congochat.wanet.com",
}

HOSTS = {

    # Site officiel du projet CongoNet
    "congonet.com":
        ROOT / "sites/main",

    "www.congonet.com":
        ROOT / "sites/main",

    # Services Wanet
    "chat.wanet.com":
        ROOT / "sites/chat",

    "video.wanet.com":
        ROOT / "sites/video",

    "files.wanet.com":
        ROOT / "sites/files",
}


# ============================================================
# ASSETS
# ============================================================

WANET_FAVICON = (
    ROOT
    / "assets"
    / "wanet-favicon.svg"
)

TIME_FAVICON = (
    ROOT
    / "assets"
    / "wanet-time-favicon.svg"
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
# INDEX WANETBOT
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
        import wanet_registry
        allowed = {item['domain'] for item in wanet_registry.get_services(True, True)}
        sites = [item for item in sites if item.get('domain') in allowed and item.get('domain') != 'registry.wanet.com' and not (item.get('domain') == 'mytube.wanet.com' and urlparse(item.get('url', '')).path in ('/watch','/shorts'))]
        direct = [
            ('Wanet Compte','compte.wanet.com','/','Créer votre adresse @wanet.com et gérer vos comptes.','Compte'),
            ('Wanet Console','console.wanet.com','/','Créer, vérifier et publier un projet Wanet.','Développeurs'),
            ('CongoChat — Messagerie et appels Wanet','congochat.wanet.com','/','CongoChat est la messagerie de CongoNet pour les discussions privées, les conversations de groupe, le partage de photos, vidéos et fichiers, ainsi que les appels audio et vidéo. Connectez-vous avec Wanet Compte et échangez sur le réseau local, sans dépendre de l’Internet extérieur.','Communication'),
            ('MyTube','mytube.wanet.com','/','Découvrir les vidéos et les créateurs Wanet.','Vidéo'),
            ('MyTube Studio','mytube.wanet.com','/studio','Gérer votre chaîne, vos vidéos et vos playlists.','Vidéo'),
            ('Publier sur MyTube','mytube.wanet.com','/upload','Envoyer une vidéo ou un Short et choisir une miniature.','Vidéo'),
            ('MyTube Shorts','mytube.wanet.com','/shorts','Regarder les vidéos courtes du réseau.','Vidéo'),
            ('CongoNet','congonet.com','/','Découvrir le réseau CongoNet.','CongoNet'),
            ('Écosystème CongoNet','congonet.com','/ecosysteme.html','Parcourir les services du réseau.','CongoNet'),
            ('Fonctionnement CongoNet','congonet.com','/fonctionnement.html','Comprendre le DNS, HTTPS et WanetBot.','CongoNet'),
            ('Développeurs CongoNet','congonet.com','/developpeurs.html','Publier votre service sur Wanet.','CongoNet'),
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
# CLASSEMENT WANET SEARCH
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
# WANET SEARCH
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
            "Site Wanet"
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
            "Wanet"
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
            Recherchez dans l’écosystème Wanet.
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
WanetSearch
</title>

<meta
name="description"
content="Moteur de recherche de l'écosystème Wanet"
>

<meta
name="keywords"
content="wanet, recherche, moteur de recherche, sites, applications"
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

    gap: 28px;

    overflow-x: auto;

    scrollbar-width: none;

    white-space: nowrap;
}}

.tabs::-webkit-scrollbar {{

    display: none;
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

    gap: 12px;
}}

.favicon-box {{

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

        Wanet<span class="search-word">Search</span>

    </div>

    <a class="profile" href="https://compte.wanet.com" title="Compte Wanet" aria-label="Gérer mon compte Wanet">👤</a>

</div>


<form
class="search"
action="/search"
method="get"
>

<input
name="q"
value="{safe_query}"
placeholder="Rechercher dans Wanet..."
autocomplete="off"
list="wanet-suggestions"
>

<datalist id="wanet-suggestions">{suggestions_markup}</datalist>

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
# WANET TIME
# ============================================================

def get_wanet_timezone():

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


def wanet_time_data():

    tz, timezone_name = (
        get_wanet_timezone()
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
            "Wanet Time",

        "server":
            "CongoNet",

        "version":
            "v1"
    }


def wanet_time_page():

    return """<!DOCTYPE html>

<html lang="fr">

<head>

<meta charset="UTF-8">

<meta
name="viewport"
content="width=device-width,initial-scale=1"
>

<title>Wanet Time</title>

<meta
name="description"
content="Service officiel de date et heure de l'écosystème Wanet."
>

<meta
name="keywords"
content="heure, date, time, wanet, api"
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

.status {

    display: flex;

    align-items: center;

    gap: 8px;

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
            Wanet<span>Time</span>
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
        API Wanet Time
    </div>


    <div class="api-description">

        Les applications Wanet peuvent
        obtenir l'heure officielle du réseau
        sans utiliser une API Internet externe.

    </div>


    <div class="endpoint">

GET https://time.wanet.com/api/v1/now

    </div>


    <a
        class="api-link"
        href="/api/v1/now"
    >
        Voir la réponse JSON
    </a>


    <div class="footer">

        Source V1 :
        horloge du serveur principal Wanet.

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
        legacy = LEGACY_HOSTS.get(self.headers.get('Host', '').split(':')[0].lower())
        if legacy:
            port = os.environ.get('WANET_WEB_PORT', '443')
            port = '' if port == '443' else ':' + port
            self.send_response(308)
            self.send_header('Location', f'https://{legacy}{port}{self.path}')
            self.send_header('Content-Length', '0')
            self.end_headers()
            return True
        from services.congochat.http import handle as handle_congochat
        if handle_congochat(self):
            return True
        from services.mytube.http import handle as handle_mytube
        if handle_mytube(self):
            return True
        from services.platform.http import handle
        from services.platform.gateway import route, proxy
        if handle(self):
            return True
        host = self.headers.get('Host', '').split(':')[0].lower()
        if host.endswith('.wanet.com'):
            project = route(host)
            if project:
                proxy(self, project)
                return True
        return False

    def do_POST(self):
        if not self.platform_request():
            self.send_error(404)

    do_PUT = do_POST
    do_PATCH = do_POST
    do_DELETE = do_POST
    do_OPTIONS = do_POST
    do_HEAD = do_POST

    def pki_transfer(self):
        """Remet les certificats, scellés, à une nouvelle machine qui présente le code de ./wanet code."""
        if self.path.split('?', 1)[0] != '/.well-known/congonet-pki':
            return False
        import wanet_pki
        sealed = wanet_pki.sealed_for(self.headers.get('Authorization'))
        if sealed is None:
            self.send_error(404)
        else:
            self.send_bytes(sealed, 'application/octet-stream')
        return True

    def do_GET(self):
        if self.pki_transfer() or self.platform_request():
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


        known_hosts = set(HOSTS) | {"wanet.com", "www.wanet.com", "search.wanet.com", "time.wanet.com", "registry.wanet.com"}
        if host in known_hosts and parsed.path == "/robots.txt":
            self.send_bytes(b"User-agent: *\nDisallow: /api/\n", "text/plain; charset=utf-8")
            return

        if host == "registry.wanet.com":
            self.proxy_registry()
            return

        # ====================================================
        # WANET SEARCH
        # ====================================================

        if host in (

            "wanet.com",
            "www.wanet.com",
            "search.wanet.com"

        ):

            if parsed.path in (

                "/favicon.svg",
                "/favicon.ico"

            ):

                self.send_file(
                    WANET_FAVICON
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
        # WANET TIME
        # ====================================================

        if host == "time.wanet.com":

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
                    wanet_time_data()
                )

                return


            if parsed.path == "/api/v1/health":

                self.send_json(
                    {
                        "status":
                            "ok",

                        "service":
                            "Wanet Time",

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
                    wanet_time_page()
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
                "Ressource Wanet Time introuvable"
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
                "Site Wanet inconnu"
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
            "registry.wanet.com", int(os.environ.get("WANET_REGISTRY_PORT", "8443")),
            timeout=8, context=ssl.create_default_context(cafile=str(PKI / "congonet-ca.crt")))
        connection._create_connection = lambda address, timeout, source_address=None: socket.create_connection(
            ("127.0.0.1", address[1]), timeout, source_address)
        try:
            connection.request("GET", self.path, headers={"Host": "registry.wanet.com"})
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
            self.send_error(502, "Wanet Registry indisponible")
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
            / "wanet-platform.crt"
        ),

        keyfile=str(
            PKI
            / "wanet-platform.key"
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
    print("          WANET PLATFORM")
    print("====================================")
    print("")
    print("🔎 https://wanet.com")
    print("🔎 https://search.wanet.com")
    print("")
    print("🕒 https://time.wanet.com")
    print("🕒 https://time.wanet.com/api/v1/now")
    print("")
    print("🌐 https://congonet.com")
    print("")
    print("💬 https://chat.wanet.com")
    print("🎬 https://mytube.wanet.com")
    print("📁 https://files.wanet.com")
    print("")
    print(f"🔐 HTTPS actif :{PORT}")
    print("👤 https://compte.wanet.com")
    print("🛠 https://console.wanet.com")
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

    try:

        server.serve_forever()


    except KeyboardInterrupt:

        print("")
        print(
            "Arrêt de Wanet..."
        )

        server.server_close()


if __name__ == "__main__":
    run_server()
