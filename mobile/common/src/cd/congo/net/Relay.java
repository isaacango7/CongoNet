package cd.congo.net;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Relais HTTP local (127.0.0.1) par lequel passent les pages de l'application.
 *
 * - Site CongoNet : la connexion est ouverte vers le serveur trouvé par CongoNet, quel que soit le DNS
 *   du téléphone.
 * - Autre site : connexion directe vers Internet si l'application l'autorise (navigateur), refus sinon.
 *
 * Pour https, le relais ne fait que transporter des octets chiffrés (CONNECT) : il ne voit ni les
 * pages ni les mots de passe, et c'est toujours la page qui vérifie le certificat du serveur.
 */
final class Relay implements Runnable {

    private static final int HEAD_LIMIT = 16384;

    private final CongoNet net;
    private final ServerSocket listener;
    private final ExecutorService pool = Executors.newCachedThreadPool(runnable -> {
        Thread thread = new Thread(runnable, "congonet-relais");
        thread.setDaemon(true);
        return thread;
    });

    Relay(CongoNet net) throws IOException {
        this.net = net;
        listener = new ServerSocket(0, 128, InetAddress.getByAddress(new byte[]{127, 0, 0, 1}));
        Thread thread = new Thread(this, "congonet-relais-accueil");
        thread.setDaemon(true);
        thread.start();
    }

    int port() {
        return listener.getLocalPort();
    }

    @Override
    public void run() {
        while (!listener.isClosed()) {
            try {
                Socket client = listener.accept();
                pool.execute(() -> serve(client));
            } catch (IOException e) {
                if (listener.isClosed()) {
                    return;
                }
            }
        }
    }

    private void serve(Socket client) {
        Socket upstream = null;
        try {
            client.setTcpNoDelay(true);
            InputStream in = client.getInputStream();
            OutputStream out = client.getOutputStream();
            byte[] head = new byte[HEAD_LIMIT];
            int length = 0;
            int end = -1;
            while (end < 0) {
                if (length == head.length) {
                    reply(out, "431 Request Header Fields Too Large", "");
                    return;
                }
                int read = in.read(head, length, head.length - length);
                if (read < 0) {
                    return;
                }
                length += read;
                end = headEnd(head, length);
            }
            String[] lines = new String(head, 0, end - 4, StandardCharsets.ISO_8859_1).split("\r\n");
            String[] request = lines[0].split(" ");
            if (request.length != 3) {
                reply(out, "400 Bad Request", "");
                return;
            }
            if ("CONNECT".equals(request[0])) {
                String target = request[1];
                int colon = target.lastIndexOf(':');
                if (colon <= 0) {
                    reply(out, "400 Bad Request", "");
                    return;
                }
                String host = target.substring(0, colon).replace("[", "").replace("]", "");
                int port = number(target.substring(colon + 1));
                upstream = open(host, port, out);
                if (upstream == null) {
                    return;
                }
                out.write("HTTP/1.1 200 Connection established\r\n\r\n".getBytes(StandardCharsets.US_ASCII));
                out.flush();
                if (length > end) {
                    upstream.getOutputStream().write(head, end, length - end);
                }
            } else {
                URI uri;
                try {
                    uri = URI.create(request[1]);
                } catch (IllegalArgumentException e) {
                    reply(out, "400 Bad Request", "");
                    return;
                }
                if (!"http".equalsIgnoreCase(uri.getScheme()) || uri.getHost() == null) {
                    reply(out, "400 Bad Request", "");
                    return;
                }
                String path = (uri.getRawPath() == null || uri.getRawPath().isEmpty() ? "/" : uri.getRawPath())
                        + (uri.getRawQuery() == null ? "" : "?" + uri.getRawQuery());
                if (CongoNet.isCongoHost(uri.getHost())) {
                    // Les sites CongoNet ne parlent que https.
                    reply(out, "307 Temporary Redirect", "Location: https://" + uri.getHost() + path + "\r\n");
                    return;
                }
                upstream = open(uri.getHost(), uri.getPort() < 0 ? 80 : uri.getPort(), out);
                if (upstream == null) {
                    return;
                }
                StringBuilder forwarded = new StringBuilder(request[0]).append(' ').append(path).append(' ').append(request[2]).append("\r\n");
                for (int i = 1; i < lines.length; i++) {
                    String name = lines[i].substring(0, Math.max(0, lines[i].indexOf(':'))).trim().toLowerCase(Locale.ROOT);
                    if (name.isEmpty() || name.equals("proxy-connection") || name.equals("connection")
                            || name.equals("keep-alive") || name.equals("proxy-authorization")) {
                        continue;
                    }
                    forwarded.append(lines[i]).append("\r\n");
                }
                // Une requête par connexion : pas de découpage des réponses à faire ici.
                forwarded.append("Connection: close\r\n\r\n");
                OutputStream up = upstream.getOutputStream();
                up.write(forwarded.toString().getBytes(StandardCharsets.ISO_8859_1));
                if (length > end) {
                    up.write(head, end, length - end);
                }
                up.flush();
            }
            final Socket server = upstream;
            pool.execute(() -> copy(server, client));
            copy(client, server);
        } catch (IOException | RuntimeException e) {
            // Connexion abandonnée par la page ou par le serveur : rien à rattraper.
        } finally {
            close(client);
            close(upstream);
        }
    }

    /** Ouvre la connexion vers la destination, ou répond l'erreur à la page et rend null. */
    private Socket open(String host, int port, OutputStream out) throws IOException {
        if (port < 1 || port > 65535) {
            reply(out, "400 Bad Request", "");
            return null;
        }
        InetSocketAddress server = null;
        InetSocketAddress address;
        if (CongoNet.isCongoHost(host)) {
            server = net.awaitServer(9000);
            if (server == null) {
                reply(out, "502 Bad Gateway", "X-CongoNet: serveur-introuvable\r\n");
                return null;
            }
            address = new InetSocketAddress(server.getAddress(), port == 443 ? server.getPort() : port);
        } else if (net.internetAllowed()) {
            address = new InetSocketAddress(host, port);
            if (address.isUnresolved()) {
                reply(out, "502 Bad Gateway", "X-CongoNet: nom-inconnu\r\n");
                return null;
            }
        } else {
            reply(out, "403 Forbidden", "X-CongoNet: hors-reseau\r\n");
            return null;
        }
        Socket socket = new Socket();
        try {
            socket.connect(address, 10000);
            socket.setTcpNoDelay(true);
            return socket;
        } catch (IOException e) {
            close(socket);
            net.lost(server);
            reply(out, "502 Bad Gateway", "X-CongoNet: injoignable\r\n");
            return null;
        }
    }

    /** Transporte un sens de la conversation ; dès qu'il s'arrête, les deux connexions sont fermées. */
    private static void copy(Socket from, Socket to) {
        byte[] buffer = new byte[16384];
        try {
            InputStream in = from.getInputStream();
            OutputStream out = to.getOutputStream();
            int read;
            while ((read = in.read(buffer)) >= 0) {
                out.write(buffer, 0, read);
                out.flush();
            }
        } catch (IOException e) {
            // Fin de la conversation.
        } finally {
            close(from);
            close(to);
        }
    }

    private static void reply(OutputStream out, String status, String headers) throws IOException {
        out.write(("HTTP/1.1 " + status + "\r\n" + headers + "Content-Length: 0\r\nConnection: close\r\n\r\n").getBytes(StandardCharsets.US_ASCII));
        out.flush();
    }

    /** Position juste après la ligne vide qui termine l'en-tête, ou -1. */
    private static int headEnd(byte[] data, int length) {
        for (int i = 3; i < length; i++) {
            if (data[i] == '\n' && data[i - 1] == '\r' && data[i - 2] == '\n' && data[i - 3] == '\r') {
                return i + 1;
            }
        }
        return -1;
    }

    private static int number(String text) {
        try {
            return Integer.parseInt(text);
        } catch (NumberFormatException e) {
            return -1;
        }
    }

    private static void close(Socket socket) {
        if (socket != null) {
            try {
                socket.close();
            } catch (IOException ignored) {
                // Déjà fermée.
            }
        }
    }
}
