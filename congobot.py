import os
from urllib.robotparser import RobotFileParser
import socket
import ssl
import json
import subprocess

from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse
from pathlib import Path


# ============================================================
# CONFIGURATION
# ============================================================

from congo_config import ROOT, PKI, index_path

REGISTRY_DOMAIN = (
    "registry.congo.cd"
)

REGISTRY_PORT = int(os.environ.get("CONGO_REGISTRY_PORT", "8443"))

MAX_PAGES = 500


# ============================================================
# IP CONGO
# ============================================================

def get_local_ip():

    try:

        ip = subprocess.check_output(
            [
                "ipconfig",
                "getifaddr",
                "en0"
            ],
            text=True
        ).strip()


        if ip:

            return ip


    except Exception:

        pass


    return "192.168.1.64"


SERVER_IP = os.environ.get("CONGO_IP", "127.0.0.1")


# ============================================================
# TLS
# ============================================================

TLS_CONTEXT = (
    ssl.create_default_context(

        cafile=str(
            PKI
            / "congonet-ca.crt"
        )

    )
)


# ============================================================
# HTTP HTTPS MANUEL
# ============================================================

def https_request(
    domain,
    port,
    path
):

    raw_socket = (
        socket.create_connection(

            (
                SERVER_IP,
                port
            ),

            timeout=8

        )
    )


    tls_socket = (
        TLS_CONTEXT.wrap_socket(

            raw_socket,

            server_hostname=domain

        )
    )


    request = (

        f"GET {path} HTTP/1.1\r\n"

        f"Host: {domain}\r\n"

        f"User-Agent: CongoBot/4.0\r\n"

        f"Accept: */*\r\n"

        f"Connection: close\r\n"

        f"\r\n"

    )


    tls_socket.sendall(
        request.encode(
            "utf-8"
        )
    )


    response = b""


    while True:

        chunk = tls_socket.recv(
            8192
        )


        if not chunk:

            break


        response += chunk


    tls_socket.close()


    header_end = (
        response.find(
            b"\r\n\r\n"
        )
    )


    if header_end == -1:

        raise Exception(
            "Réponse HTTP invalide"
        )


    headers_raw = (
        response[
            :header_end
        ]
    )


    body = (
        response[
            header_end + 4:
        ]
    )


    header_text = (
        headers_raw.decode(
            "iso-8859-1",
            errors="replace"
        )
    )


    lines = (
        header_text.split(
            "\r\n"
        )
    )


    status_line = (
        lines[0]
    )


    try:

        status = int(
            status_line
            .split(" ")[1]
        )

    except Exception:

        status = 0


    headers = {}


    for line in lines[1:]:

        if ":" not in line:

            continue


        key, value = line.split(
            ":",
            1
        )


        headers[
            key.strip().lower()
        ] = value.strip()


    return (

        status,

        headers,

        body

    )


# ============================================================
# LIRE LE REGISTRY
# ============================================================

def load_registry():

    print("")
    print(
        "📚 Lecture du CongoNet Registry..."
    )


    status, headers, body = (
        https_request(

            REGISTRY_DOMAIN,

            REGISTRY_PORT,

            "/api/v1/services?active=1&indexable=1"

        )
    )


    if status != 200:

        raise Exception(
            f"Registry HTTP {status}"
        )


    data = json.loads(
        body.decode(
            "utf-8"
        )
    )


    services = data.get(
        "services",
        []
    )


    print(
        "   ✅",
        len(services),
        "service(s) reçu(s)"
    )


    return services


# ============================================================
# PARSER
# ============================================================

class PageParser(
    HTMLParser
):


    def __init__(
        self
    ):

        super().__init__()

        self.title = ""

        self.description = ""

        self.keywords = ""

        self.favicon = ""

        self.links = []

        self.images = []

        self.videos = []

        self.text_parts = []

        self.in_title = False
        self.hidden_tags = []


    def handle_starttag(
        self,
        tag,
        attrs
    ):

        if tag in ("script", "style", "noscript", "template"):
            self.hidden_tags.append(tag)
        if self.hidden_tags:
            return
        attrs = dict(attrs)


        if tag == "title":

            self.in_title = True


        if tag == "meta":

            name = (
                attrs.get(
                    "name",
                    ""
                ).lower()
            )


            content = (
                attrs.get(
                    "content",
                    ""
                )
            )


            if name == "description":

                self.description = (
                    content
                )


            elif name == "keywords":

                self.keywords = (
                    content
                )


        if tag == "link":

            rel = (
                attrs.get(
                    "rel",
                    ""
                ).lower()
            )


            if "icon" in rel:

                self.favicon = (
                    attrs.get(
                        "href",
                        ""
                    )
                )


        if tag == "a":

            href = (
                attrs.get(
                    "href"
                )
            )


            if href:

                self.links.append(
                    href
                )


        if tag == "img":

            src = (
                attrs.get(
                    "src"
                )
            )


            if src:

                self.images.append(
                    {
                        "src":
                            src,

                        "alt":
                            attrs.get(
                                "alt",
                                ""
                            )
                    }
                )


        if tag == "video":

            src = (
                attrs.get(
                    "src"
                )
            )


            if src:

                self.videos.append(
                    src
                )


        if tag == "source":

            src = (
                attrs.get(
                    "src"
                )
            )


            media_type = (
                attrs.get(
                    "type",
                    ""
                ).lower()
            )


            if (
                src
                and media_type.startswith(
                    "video/"
                )
            ):

                self.videos.append(
                    src
                )


    def handle_endtag(
        self,
        tag
    ):

        if self.hidden_tags:
            if tag == self.hidden_tags[-1]:
                self.hidden_tags.pop()
            return
        if tag == "title":
            self.in_title = False


    def handle_data(
        self,
        data
    ):

        if self.hidden_tags:
            return

        clean = " ".join(
            data.split()
        )


        if not clean:

            return


        if self.in_title:

            self.title += clean


        self.text_parts.append(
            clean
        )


# ============================================================
# PAGE HTML ?
# ============================================================

def looks_like_html(
    content_type,
    body
):


    content_type = (
        content_type.lower()
    )


    if (
        "text/html"
        in content_type
    ):

        return True


    if (
        "application/xhtml+xml"
        in content_type
    ):

        return True


    preview = (

        body[:1500]

        .decode(
            "utf-8",
            errors="ignore"
        )

        .lower()

        .lstrip()

    )


    return (

        "<html"
        in preview

        or preview.startswith(
            "<!doctype html"
        )

    )


# ============================================================
# FETCH SERVICE
# ============================================================

def fetch_page(
    domain,
    port,
    path="/"
):


    status, headers, body = (
        https_request(

            domain,

            port,

            path

        )
    )


    content_type = (
        headers.get(
            "content-type",
            ""
        )
    )


    return (

        status,

        content_type,

        body

    )


# ============================================================
# SERVICE MAP
# ============================================================

# A manual crawl and the background worker must never overwrite each other.
import fcntl
index_path().parent.mkdir(parents=True, exist_ok=True)
index_lock = open(index_path().with_suffix('.lock'), 'a')
try:
    fcntl.flock(index_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    raise SystemExit("Une indexation est déjà en cours ; réessayez plus tard.")

services = load_registry()


SERVICE_MAP = {

    service["domain"]:
        service

    for service
    in services

}


# ============================================================
# QUEUE INITIALE
# ============================================================

queue = []


for service in services:

    queue.append(
        {
            "domain":
                service[
                    "domain"
                ],

            "port":
                int(os.environ.get("CONGO_WEB_PORT", "443")),

            "url":
                service[
                    "public_url"
                ]
                + "/"
        }
    )


robots_cache = {}

visited = set()

index = []


# ============================================================
# HEADER
# ============================================================

print("")
print(
    "===================================="
)
print(
    "            CONGOBOT 4.0"
)
print(
    "===================================="
)
print("")
print(
    "Source des sites : CongoNet Registry"
)
print(
    "Serveur :",
    SERVER_IP
)
print("")


# ============================================================
# CRAWL
# ============================================================

while (

    queue

    and len(
        visited
    ) < MAX_PAGES

):


    item = (
        queue.pop(
            0
        )
    )


    url = (
        item["url"]
    )


    domain = (
        item["domain"]
    )


    port = (
        item["port"]
    )


    if url in visited:

        continue


    visited.add(
        url
    )


    parsed_url = (
        urlparse(
            url
        )
    )


    if (
        parsed_url.path
        .startswith(
            "/api/"
        )
    ):

        continue


    path = (
        parsed_url.path
        or "/"
    )


    if parsed_url.query:

        path += (
            "?"
            + parsed_url.query
        )


    print("")
    print(
        "🕷️",
        url
    )


    try:
        if domain not in robots_cache:
            robots_status, _, robots_body = https_request(domain, port, "/robots.txt")
            rules = RobotFileParser()
            if robots_status == 200:
                rules.parse(robots_body.decode("utf-8", errors="replace").splitlines())
            elif robots_status in (404, 410):
                rules.parse([])
            else:
                rules.parse(["User-agent: *", "Disallow: /"])
            robots_cache[domain] = rules
        if not robots_cache[domain].can_fetch("CongoBot", url):
            print("   Ignoré par robots.txt")
            continue

        status, content_type, body = (
            fetch_page(

                domain,

                port,

                path

            )
        )


        print(
            "   HTTP",
            status
        )


        if not (
            200 <= status < 300
        ):

            print(
                "   ⚠️ Ignoré"
            )

            continue


        if not looks_like_html(

            content_type,

            body

        ):

            print(
                "   ⚠️ Pas HTML"
            )

            continue


        page_html = (
            body.decode(
                "utf-8",
                errors="ignore"
            )
        )


        parser = (
            PageParser()
        )


        parser.feed(
            page_html
        )


        title = (
            parser.title.strip()
            or domain
        )


        visible_text = (
            " ".join(
                parser.text_parts
            )
        )


        description = (
            parser.description.strip()
        )


        if not description:

            description = (
                visible_text[
                    :220
                ]
            )


        favicon = (
            parser.favicon.strip()
        )


        if favicon:

            favicon = urljoin(
                url,
                favicon
            )

        else:

            favicon = (
                f"https://{domain}"
                "/favicon.svg"
            )


        service = (
            SERVICE_MAP.get(
                domain,
                {}
            )
        )


        images = []


        for image in parser.images:

            images.append(
                {
                    "src":
                        urljoin(
                            url,
                            image.get(
                                "src",
                                ""
                            )
                        ),

                    "alt":
                        image.get(
                            "alt",
                            ""
                        )
                }
            )


        videos = []


        for video in parser.videos:

            videos.append(
                urljoin(
                    url,
                    video
                )
            )


        index.append(
            {

                "title":
                    title,

                "url":
                    url.rstrip(
                        "/"
                    ),

                "domain":
                    domain,

                "description":
                    description,

                "keywords":
                    parser.keywords,

                "favicon":
                    favicon,

                "content":
                    visible_text[
                        :15000
                    ],

                "category":
                    service.get(
                        "category",
                        "CongoNet"
                    ),

                "type":
                    service.get(
                        "type",
                        "website"
                    ),

                "images":
                    images,

                "videos":
                    videos,

                "registry_id":
                    service.get(
                        "id"
                    ),

            }
        )


        print(
            "   ✅",
            title
        )


        # ------------------------------------------
        # LIENS INTERNES
        # ------------------------------------------

        for href in parser.links:


            absolute = (
                urljoin(
                    url,
                    href
                )
            )


            parsed = (
                urlparse(
                    absolute
                )
            )


            linked_domain = (
                parsed.hostname
            )


            if not linked_domain:

                continue


            if (
                parsed.path
                .startswith(
                    "/api/"
                )
            ):

                continue


            linked_service = (
                SERVICE_MAP.get(
                    linked_domain
                )
            )


            # CongoBot ne sort plus
            # du Registry.
            if not linked_service:

                continue


            clean_url = (
                parsed
                ._replace(
                    fragment=""
                )
                .geturl()
            )


            if clean_url in visited:

                continue


            queue.append(
                {

                    "domain":
                        linked_domain,

                    "port":
                        int(os.environ.get("CONGO_WEB_PORT", "443")),

                    "url":
                        clean_url,

                }
            )


    except Exception as error:

        print(
            "   ❌",
            error
        )


# ============================================================
# INDEX
# ============================================================

output = index_path()


if not index:
    raise SystemExit("Aucune page indexée : index précédent conservé.")

with open(

    output.with_suffix(".tmp"),

    "w",

    encoding="utf-8"

) as file:


    json.dump(

        index,

        file,

        ensure_ascii=False,

        indent=2

    )


# ============================================================
# RAPPORT
# ============================================================

output.with_suffix(".tmp").replace(output)

print("")
print(
    "===================================="
)
print(
    "          INDEX TERMINÉ"
)
print(
    "===================================="
)
print("")
print(
    "Registry :",
    len(
        services
    ),
    "service(s)"
)
print(
    "Pages visitées :",
    len(
        visited
    )
)
print(
    "Pages indexées :",
    len(
        index
    )
)
print("")
print(
    "Index :",
    output
)
print("")


for page in index:

    print(
        "✅",
        page[
            "url"
        ]
    )


print("")
