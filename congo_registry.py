import os
import html
import json
import ssl
import sqlite3
import sys
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urlparse, parse_qs
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler


# ============================================================
# CONFIGURATION
# ============================================================

from congo_config import ROOT, PKI

DATA_DIR = ROOT / "data"
DATA_DIR.mkdir(
    parents=True,
    exist_ok=True
)

DATABASE = DATA_DIR / "registry.db"

HOST = "0.0.0.0"
PORT = int(os.environ.get("CONGO_REGISTRY_PORT", "8443"))


# ============================================================
# TEMPS
# ============================================================

def now_iso():

    return datetime.now(
        timezone.utc
    ).isoformat()


# ============================================================
# DATABASE
# ============================================================

def get_db():

    connection = sqlite3.connect(
        DATABASE, timeout=15
    )

    connection.row_factory = (
        sqlite3.Row
    )

    return connection


def init_database():

    db = get_db()

    db.execute(
        """
        CREATE TABLE IF NOT EXISTS services (

            id INTEGER PRIMARY KEY AUTOINCREMENT,

            domain TEXT NOT NULL UNIQUE,

            name TEXT NOT NULL,

            description TEXT DEFAULT '',

            type TEXT NOT NULL DEFAULT 'webapp',

            category TEXT DEFAULT 'Service',

            scheme TEXT NOT NULL DEFAULT 'https',

            host TEXT NOT NULL DEFAULT '127.0.0.1',

            port INTEGER NOT NULL DEFAULT 443,

            status TEXT NOT NULL DEFAULT 'active',

            indexable INTEGER NOT NULL DEFAULT 1,

            system INTEGER NOT NULL DEFAULT 0,

            owner_type TEXT NOT NULL DEFAULT 'system',

            owner_id TEXT,

            created_at TEXT NOT NULL,

            updated_at TEXT NOT NULL

        )
        """
    )

    db.commit()

    db.close()


# ============================================================
# SERVICES SYSTEME INITIAUX
# ============================================================

SYSTEM_SERVICES = [

    {
        "domain":
            "congo.cd",

        "name":
            "CongoSearch",

        "description":
            "Moteur de recherche principal de l'écosystème CongoNet.",

        "type":
            "search",

        "category":
            "Recherche",

        "scheme":
            "https",

        "host":
            "127.0.0.1",

        "port":
            443,

        "status":
            "active",

        "indexable":
            1,

        "system":
            1,
    },


    {
        "domain":
            "congonet.cd",

        "name":
            "CongoNet",

        "description":
            "Site officiel du projet et de l'infrastructure CongoNet.",

        "type":
            "website",

        "category":
            "CongoNet",

        "scheme":
            "https",

        "host":
            "127.0.0.1",

        "port":
            443,

        "status":
            "active",

        "indexable":
            1,

        "system":
            1,
    },


    {
        "domain":
            "time.congo.cd",

        "name":
            "CongoTime",

        "description":
            "Service officiel de date et d'heure du réseau CongoNet.",

        "type":
            "system",

        "category":
            "Service système",

        "scheme":
            "https",

        "host":
            "127.0.0.1",

        "port":
            443,

        "status":
            "active",

        "indexable":
            1,

        "system":
            1,
    },


    {
        "domain":
            "registry.congo.cd",

        "name":
            "CongoNet Registry",

        "description":
            "Registre central des domaines, services et projets CongoNet.",

        "type":
            "system",

        "category":
            "Infrastructure",

        "scheme":
            "https",

        "host":
            "127.0.0.1",

        "port":
            8443,

        "status":
            "active",

        "indexable":
            0,

        "system":
            1,
    },


    {
        "domain":
            "chat.congo.cd",

        "name":
            "CongoNet Chat",

        "description":
            "Service de messagerie de l'écosystème CongoNet.",

        "type":
            "webapp",

        "category":
            "Communication",

        "scheme":
            "https",

        "host":
            "127.0.0.1",

        "port":
            443,

        "status":
            "active",

        "indexable":
            1,

        "system":
            1,
    },


    {
        "domain":
            "video.congo.cd",

        "name":
            "CongoNet Video",

        "description":
            "Plateforme vidéo de l'écosystème CongoNet.",

        "type":
            "webapp",

        "category":
            "Vidéo",

        "scheme":
            "https",

        "host":
            "127.0.0.1",

        "port":
            443,

        "status":
            "active",

        "indexable":
            1,

        "system":
            1,
    },


    {
        "domain":
            "files.congo.cd",

        "name":
            "CongoNet Files",

        "description":
            "Service de stockage et de partage de fichiers CongoNet.",

        "type":
            "webapp",

        "category":
            "Fichiers",

        "scheme":
            "https",

        "host":
            "127.0.0.1",

        "port":
            443,

        "status":
            "active",

        "indexable":
            1,

        "system":
            1,
    },

]


def seed_system_services():

    db = get_db()

    current_time = now_iso()

    for service in SYSTEM_SERVICES:

        existing = db.execute(
            """
            SELECT id
            FROM services
            WHERE domain = ?
            """,
            (
                service["domain"],
            )
        ).fetchone()


        if existing:

            continue


        db.execute(
            """
            INSERT OR IGNORE INTO services (

                domain,
                name,
                description,
                type,
                category,
                scheme,
                host,
                port,
                status,
                indexable,
                system,
                owner_type,
                created_at,
                updated_at

            )

            VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
            """,

            (

                service["domain"],

                service["name"],

                service["description"],

                service["type"],

                service["category"],

                service["scheme"],

                service["host"],

                service["port"],

                service["status"],

                service["indexable"],

                service["system"],

                "system",

                current_time,

                current_time,

            )
        )


    db.commit()

    db.close()


# ============================================================
# CONVERSION DB -> JSON
# ============================================================

def row_to_dict(row):

    return {

        "id":
            row["id"],

        "domain":
            row["domain"],

        "name":
            row["name"],

        "description":
            row["description"],

        "type":
            row["type"],

        "category":
            row["category"],

        "scheme":
            row["scheme"],

        "host":
            row["host"],

        "port":
            row["port"],

        "status":
            row["status"],

        "indexable":
            bool(
                row["indexable"]
            ),

        "system":
            bool(
                row["system"]
            ),

        "owner_type":
            row["owner_type"],

        "owner_id":
            row["owner_id"],

        "created_at":
            row["created_at"],

        "updated_at":
            row["updated_at"],

        "public_url":

            f"{row['scheme']}://{row['domain']}",

    }


# ============================================================
# LIRE LES SERVICES
# ============================================================

def get_services(
    only_active=False,
    only_indexable=False
):

    db = get_db()

    query = """
        SELECT *
        FROM services
    """

    conditions = ["(owner_type != 'project' OR status = 'active')"]

    params = []


    if only_active:

        conditions.append(
            "status = ?"
        )

        params.append(
            "active"
        )


    if only_indexable:

        conditions.append(
            "indexable = 1"
        )


    if conditions:

        query += (
            " WHERE "
            + " AND ".join(
                conditions
            )
        )


    query += """
        ORDER BY
            system DESC,
            name ASC
    """


    rows = db.execute(
        query,
        params
    ).fetchall()


    db.close()


    return [
        row_to_dict(
            row
        )
        for row in rows
    ]


def get_service_by_domain(
    domain
):

    db = get_db()

    row = db.execute(
        """
        SELECT *
        FROM services
        WHERE domain = ? AND (owner_type != 'project' OR status = 'active')
        """,
        (
            domain,
        )
    ).fetchone()

    db.close()


    if not row:

        return None


    return row_to_dict(
        row
    )


# ============================================================
# PAGE HTML
# ============================================================

def registry_page():

    services = get_services()

    active_count = len(
        [
            item
            for item in services
            if item["status"] == "active"
        ]
    )

    indexable_count = len(
        [
            item
            for item in services
            if item["indexable"]
        ]
    )


    cards = ""


    for service in services:

        service = {key: html.escape(value, quote=True) if isinstance(value, str) else value for key, value in service.items()}

        if service["status"] == "active":

            status_class = (
                "active"
            )

            status_text = (
                "Actif"
            )

        elif service["status"] == "reserved":

            status_class = (
                "reserved"
            )

            status_text = (
                "Réservé"
            )

        else:

            status_class = (
                "inactive"
            )

            status_text = (
                service[
                    "status"
                ].capitalize()
            )


        system_badge = ""

        if service["system"]:

            system_badge = """
            <span class="badge system">
                Système
            </span>
            """


        index_badge = ""

        if service["indexable"]:

            index_badge = """
            <span class="badge indexable">
                Indexable
            </span>
            """


        port_display = ""

        if service["port"] != 443:

            port_display = (
                f":{service['port']}"
            )


        cards += f"""
        <div class="service">

            <div class="service-top">

                <div>

                    <div class="service-name">
                        {service["name"]}
                    </div>

                    <div class="domain">
                        {service["domain"]}
                    </div>

                </div>


                <div class="status {status_class}">
                    <span></span>
                    {status_text}
                </div>

            </div>


            <p class="description">
                {service["description"]}
            </p>


            <div class="badges">

                <span class="badge">
                    {service["type"]}
                </span>

                <span class="badge">
                    {service["category"]}
                </span>

                {system_badge}

                {index_badge}

            </div>


            <div class="endpoint">

                <span>
                    Endpoint
                </span>

                <code>
                    {service["host"]}{port_display}
                </code>

            </div>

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
CongoNet Registry
</title>

<meta
name="description"
content="Registre central des services de l'écosystème CongoNet."
>

<style>

* {{
    box-sizing:
        border-box;
}}

html {{
    background:
        #080808;
}}

body {{

    margin:
        0;

    background:
        #080808;

    color:
        white;

    font-family:
        -apple-system,
        BlinkMacSystemFont,
        "Segoe UI",
        Arial,
        sans-serif;

}}


.wrapper {{

    width:
        min(
            900px,
            calc(
                100% - 40px
            )
        );

    margin:
        0 auto;

    padding:
        60px 0
        100px;

}}


.logo {{

    font-size:
        42px;

    font-weight:
        800;

    letter-spacing:
        -1.5px;

}}


.logo span {{

    color:
        #777;

}}


.subtitle {{

    color:
        #888;

    font-size:
        18px;

    line-height:
        1.5;

    margin-top:
        12px;

}}


.stats {{

    display:
        grid;

    grid-template-columns:
        repeat(
            3,
            1fr
        );

    gap:
        12px;

    margin:
        42px 0;

}}


.stat {{

    padding:
        20px;

    border:
        1px solid
        #262626;

    border-radius:
        18px;

    background:
        #111;

}}


.stat-value {{

    font-size:
        30px;

    font-weight:
        700;

}}


.stat-label {{

    color:
        #777;

    font-size:
        13px;

    margin-top:
        5px;

}}


.section-title {{

    font-size:
        21px;

    font-weight:
        700;

    margin:
        45px 0
        20px;

}}


.service {{

    padding:
        22px;

    border:
        1px solid
        #262626;

    border-radius:
        20px;

    margin-bottom:
        14px;

    background:
        #0d0d0d;

}}


.service-top {{

    display:
        flex;

    justify-content:
        space-between;

    align-items:
        flex-start;

    gap:
        20px;

}}


.service-name {{

    font-size:
        20px;

    font-weight:
        650;

}}


.domain {{

    color:
        #8ab4f8;

    margin-top:
        5px;

    font-size:
        14px;

}}


.description {{

    color:
        #999;

    line-height:
        1.5;

    margin:
        18px 0;

}}


.status {{

    display:
        flex;

    align-items:
        center;

    gap:
        7px;

    color:
        #aaa;

    font-size:
        13px;

    white-space:
        nowrap;

}}


.status span {{

    width:
        8px;

    height:
        8px;

    border-radius:
        50%;

    background:
        #777;

}}


.status.active span {{

    background:
        #8ab4f8;

}}


.status.reserved span {{

    background:
        #aaa;

}}


.status.inactive span {{

    background:
        #777;

}}


.badges {{

    display:
        flex;

    flex-wrap:
        wrap;

    gap:
        7px;

}}


.badge {{

    padding:
        6px 9px;

    border-radius:
        8px;

    background:
        #191919;

    color:
        #888;

    font-size:
        11px;

}}


.badge.system {{

    color:
        #ddd;

}}


.badge.indexable {{

    color:
        #8ab4f8;

}}


.endpoint {{

    display:
        flex;

    justify-content:
        space-between;

    align-items:
        center;

    border-top:
        1px solid
        #222;

    margin-top:
        20px;

    padding-top:
        16px;

    color:
        #666;

    font-size:
        12px;

}}


.endpoint code {{

    color:
        #aaa;

}}


.api-box {{

    margin-top:
        50px;

    padding:
        24px;

    border:
        1px solid
        #282828;

    border-radius:
        20px;

    background:
        #101010;

}}


.api-title {{

    font-size:
        20px;

    font-weight:
        700;

}}


.api-box p {{

    color:
        #888;

    line-height:
        1.5;

}}


.api-box code {{

    display:
        block;

    background:
        #080808;

    border:
        1px solid
        #252525;

    border-radius:
        12px;

    padding:
        15px;

    color:
        #aaa;

    margin-top:
        12px;

    overflow-x:
        auto;

}}


@media (
    max-width: 650px
) {{

    .wrapper {{

        width:
            calc(
                100% - 34px
            );

        padding-top:
            45px;

    }}


    .logo {{

        font-size:
            36px;

    }}


    .stats {{

        grid-template-columns:
            1fr;

    }}


    .service-top {{

        flex-direction:
            column;

        gap:
            12px;

    }}


    .endpoint {{

        align-items:
            flex-start;

        gap:
            8px;

        flex-direction:
            column;

    }}

}}


@media (prefers-color-scheme: light) {{
 html,body {{ background:#fff; color:#202124; }}
 .stat,.service,.api-box {{ background:#f8f9fa; border-color:#dadce0; }}
 .stat-label,.subtitle,.description,.status,.api-box p {{ color:#5f6368; }}
 .api-box code {{ background:#fff; border-color:#dadce0; color:#3c4043; }}
 .domain {{ color:#185abc; }}
}}
</style>

</head>


<body>


<div class="wrapper">


<div class="logo">

CongoNet<span>Registry</span>

</div>


<div class="subtitle">

Registre central des domaines,
services et projets disponibles
dans l'écosystème CongoNet.

</div>


<div class="stats">


<div class="stat">

<div class="stat-value">
{len(services)}
</div>

<div class="stat-label">
Services enregistrés
</div>

</div>


<div class="stat">

<div class="stat-value">
{active_count}
</div>

<div class="stat-label">
Services actifs
</div>

</div>


<div class="stat">

<div class="stat-value">
{indexable_count}
</div>

<div class="stat-label">
Services indexables
</div>

</div>


</div>


<div class="section-title">

Services CongoNet

</div>


{cards}


<div class="api-box">

<div class="api-title">

API Registry

</div>


<p>

Les services CongoNet peuvent consulter
le registre automatiquement.

</p>


<code>
GET /api/v1/services
</code>


<code>
GET /api/v1/services?active=1&indexable=1
</code>


<code>
GET /api/v1/services/time.congo.cd
</code>


<code>
GET /api/v1/health
</code>


</div>


</div>


</body>

</html>
"""


# ============================================================
# HTTP HANDLER
# ============================================================

class Handler(
    BaseHTTPRequestHandler
):


    def send_json(
        self,
        data,
        status=200
    ):

        body = json.dumps(
            data,
            ensure_ascii=False,
            indent=2
        ).encode(
            "utf-8"
        )


        self.send_response(
            status
        )

        self.send_header(
            "Content-Type",
            "application/json; charset=utf-8"
        )

        self.send_header(
            "Content-Length",
            str(
                len(body)
            )
        )

        self.send_header(
            "Cache-Control",
            "no-cache"
        )

        self.end_headers()

        self.wfile.write(
            body
        )


    def send_html(
        self,
        html_text
    ):

        body = html_text.encode(
            "utf-8"
        )


        self.send_response(
            200
        )

        self.send_header(
            "Content-Type",
            "text/html; charset=utf-8"
        )

        self.send_header(
            "Content-Length",
            str(
                len(body)
            )
        )

        self.send_header(
            "Cache-Control",
            "no-cache"
        )

        self.end_headers()

        self.wfile.write(
            body
        )


    def do_GET(self):

        parsed = urlparse(
            self.path
        )


        # ---------------------------------------------
        # PAGE PRINCIPALE
        # ---------------------------------------------

        if parsed.path == "/":

            self.send_html(
                registry_page()
            )

            return


        # ---------------------------------------------
        # HEALTH
        # ---------------------------------------------

        if parsed.path == "/api/v1/health":

            self.send_json(
                {
                    "service":
                        "CongoNet Registry",

                    "status":
                        "ok",

                    "time":
                        now_iso(),

                    "database":
                        str(
                            DATABASE
                        ),
                }
            )

            return


        # ---------------------------------------------
        # TOUS LES SERVICES
        # ---------------------------------------------

        if parsed.path == "/api/v1/services":

            params = parse_qs(
                parsed.query
            )


            active = (
                params.get(
                    "active",
                    ["0"]
                )[0]
                == "1"
            )


            indexable = (
                params.get(
                    "indexable",
                    ["0"]
                )[0]
                == "1"
            )


            services = get_services(

                only_active=active,

                only_indexable=indexable

            )


            self.send_json(
                {
                    "count":
                        len(
                            services
                        ),

                    "services":
                        services,
                }
            )

            return


        # ---------------------------------------------
        # SERVICE PAR DOMAINE
        # ---------------------------------------------

        prefix = (
            "/api/v1/services/"
        )


        if parsed.path.startswith(
            prefix
        ):

            domain = (
                parsed.path[
                    len(prefix):
                ]
                .strip()
                .lower()
            )


            service = get_service_by_domain(
                domain
            )


            if not service:

                self.send_json(
                    {
                        "error":
                            "service_not_found",

                        "domain":
                            domain,
                    },
                    status=404
                )

                return


            self.send_json(
                service
            )

            return


        # ---------------------------------------------
        # 404
        # ---------------------------------------------

        self.send_json(
            {
                "error":
                    "not_found"
            },
            status=404
        )


    def log_message(
        self,
        format,
        *args
    ):

        print(
            f"📚 Registry "
            f"{self.client_address[0]} "
            f"{self.path}"
        )


# ============================================================
# COMMANDES CLI
# ============================================================

def cli_list():

    services = get_services()

    print("")

    print(
        "Services CongoNet :"
    )

    print("")

    for service in services:

        print(
            f"{service['domain']:<28} "
            f"{service['status']:<10} "
            f"{service['type']}"
        )

    print("")


# ============================================================
# DEMARRAGE
# ============================================================

def run_server():

    server = ThreadingHTTPServer(

        (
            HOST,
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
    print(
        "===================================="
    )
    print(
        "          CONGO REGISTRY"
    )
    print(
        "===================================="
    )
    print("")
    print(
        "📚 https://registry.congo.cd:8443"
    )
    print("")
    print(
        "API :"
    )
    print(
        "/api/v1/services"
    )
    print(
        "/api/v1/health"
    )
    print("")
    print(
        "Database :"
    )
    print(
        DATABASE
    )
    print("")


    try:

        server.serve_forever()

    except KeyboardInterrupt:

        print("")
        print(
            "Arrêt de CongoNet Registry..."
        )

        server.server_close()


# ============================================================
# MAIN
# ============================================================

if __name__ == "__main__":

    init_database()

    seed_system_services()


    if (
        len(sys.argv) > 1
        and sys.argv[1] == "list"
    ):

        cli_list()

    else:

        run_server()
