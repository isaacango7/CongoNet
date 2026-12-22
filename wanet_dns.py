import os
import ipaddress
import socket
import struct
import subprocess
import time


# ============================================================
# WANET DNS
# ============================================================

WANET_INTERFACE = os.environ.get("WANET_INTERFACE", "en0")


def get_local_ip():

    try:

        result = subprocess.check_output(
            [
                "ipconfig",
                "getifaddr",
                WANET_INTERFACE
            ],
            text=True
        ).strip()

        if result:
            return result

    except Exception:
        pass

    # Autre interface ou autre système (Linux) : adresse de la route locale.
    # Aucun paquet n'est émis, le socket UDP sert seulement à lire l'adresse.
    try:

        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

        try:
            probe.connect(("10.255.255.255", 1))
            result = probe.getsockname()[0]
        finally:
            probe.close()

        if result and not result.startswith("127."):
            return result

    except OSError:
        pass

    raise SystemExit(
        f"IP locale introuvable sur {WANET_INTERFACE}. "
        "Définir WANET_IP avec l’adresse du serveur ou WANET_INTERFACE avec "
        "l’interface réseau CongoNet."
    )


WANET_IP_OVERRIDE = os.environ.get("WANET_IP")
WANET_IP = str(ipaddress.IPv4Address(WANET_IP_OVERRIDE or get_local_ip()))
LAST_IP_CHECK = 0.0


def refresh_local_ip():
    """Follow DHCP address changes unless an operator pinned WANET_IP."""
    global WANET_IP, LAST_IP_CHECK
    if WANET_IP_OVERRIDE:
        return

    now = time.monotonic()
    if now - LAST_IP_CHECK < 5:
        return
    LAST_IP_CHECK = now

    try:
        current = str(ipaddress.IPv4Address(get_local_ip()))
    except (OSError, ValueError, SystemExit):
        return

    if current != WANET_IP:
        previous = WANET_IP
        WANET_IP = current
        print(f"Adresse DHCP mise à jour : {previous} -> {WANET_IP}", flush=True)


LOCAL_ZONES = (
    "wanet.com",
    "congonet.com",
    # Ancien nom : résolu pour rediriger vers congonet.com.
    "wanetlink.com"
)


sock = socket.socket(
    socket.AF_INET,
    socket.SOCK_DGRAM
)

sock.bind(
    (
        "0.0.0.0",
        int(os.environ.get("WANET_DNS_PORT", "53"))
    )
)


print("")
print("====================================")
print("            WANET DNS")
print("====================================")
print("")
print(f"Serveur local : {WANET_IP}")
print("")
print(f"wanet.com           -> {WANET_IP}")
print(f"*.wanet.com         -> {WANET_IP}")
print(f"congonet.com       -> {WANET_IP}")
print(f"*.congonet.com     -> {WANET_IP}")
print("")
print("DNS actif sur UDP :53")
print("")


def parse_question(data):

    position = 12
    labels = []

    while True:

        length = data[position]

        if length == 0:

            position += 1
            break

        position += 1

        labels.append(
            data[
                position:
                position + length
            ].decode(
                "utf-8",
                errors="ignore"
            )
        )

        position += length

    qtype = struct.unpack(
        "!H",
        data[
            position:
            position + 2
        ]
    )[0]

    question_end = (
        position + 4
    )

    return (
        ".".join(
            labels
        ).lower(),
        qtype,
        question_end
    )


def is_local_domain(domain):

    for zone in LOCAL_ZONES:

        if (
            domain == zone
            or domain.endswith(
                "." + zone
            )
        ):

            return True

    return False


while True:

    try:

        data, client = sock.recvfrom(
            512
        )

        domain, qtype, question_end = (
            parse_question(
                data
            )
        )

        # A Mac peut recevoir une nouvelle adresse du routeur sans que le
        # processus DNS soit redémarré. Rafraîchir avant de construire la réponse.
        refresh_local_ip()

        transaction_id = data[:2]

        question = data[
            12:
            question_end
        ]

        # IPv4 A record
        if (
            is_local_domain(
                domain
            )
            and qtype == 1
        ):

            header = (
                transaction_id
                + b"\x81\x80"
                + b"\x00\x01"
                + b"\x00\x01"
                + b"\x00\x00"
                + b"\x00\x00"
            )

            answer = (
                b"\xc0\x0c"
                + b"\x00\x01"
                + b"\x00\x01"
                + b"\x00\x00\x00\x05"
                + b"\x00\x04"
                + socket.inet_aton(
                    WANET_IP
                )
            )

            response = (
                header
                + question
                + answer
            )

            sock.sendto(
                response,
                client
            )

            print(
                f"✅ {client[0]} "
                f"{domain} "
                f"-> {WANET_IP}"
            )

        else:

            # Réponse vide pour les domaines
            # extérieurs dans notre réseau isolé.

            header = (
                transaction_id
                + b"\x81\x80"
                + b"\x00\x01"
                + b"\x00\x00"
                + b"\x00\x00"
                + b"\x00\x00"
            )

            response = (
                header
                + question
            )

            sock.sendto(
                response,
                client
            )

            print(
                f"⚪ {client[0]} "
                f"{domain}"
            )

    except KeyboardInterrupt:

        print("")
        print(
            "Arrêt de Wanet DNS..."
        )

        break

    except Exception as error:

        print(
            "Erreur DNS :",
            error
        )
