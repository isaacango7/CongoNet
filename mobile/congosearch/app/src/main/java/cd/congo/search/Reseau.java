package cd.congo.search;

import android.content.Context;

import cd.congo.net.CongoNet;

import java.net.Proxy;

/**
 * Lien avec le réseau CongoNet (code commun mobile/common : cd.congo.net.CongoNet).
 * Les sites congo.cd et congonet.cd s'ouvrent sans aucun réglage du téléphone : toutes les pages passent par
 * un relais interne qui envoie ces sites vers le serveur CongoNet du réseau local, et le reste vers Internet.
 */
final class Reseau {
    static final int SEARCHING = 0;
    static final int CONNECTED = 1;
    static final int UNREACHABLE = 2;

    interface Listener {
        void onState(int state);
    }

    private static CongoNet net;

    private Reseau() {}

    /** Démarre la recherche du serveur et le relais. À appeler une fois par processus, avant tout WebView. */
    static synchronized void init(Context context) {
        if (net == null) {
            net = CongoNet.get(context);
            // Un navigateur : les sites hors CongoNet partent directement vers Internet.
            net.allowInternet(true);
        }
    }

    /** Fait passer les pages par le relais ; `ready` est appelé sur le fil principal quand c'est en place. */
    static void route(Runnable ready) {
        net.routeWebViews(ready);
    }

    static boolean isCongoHost(String host) {
        return CongoNet.isCongoHost(host);
    }

    static int state() {
        return code(net.state());
    }

    /** « adresse:port » du serveur CongoNet trouvé, ou null. */
    static String server() {
        return net.server();
    }

    static String manualServer() {
        return net.manualServer();
    }

    static void setManualServer(String hostPort) {
        net.setManualServer(hostPort);
    }

    static void retry() {
        net.retry();
    }

    /** Relais local, pour les téléchargements faits hors du WebView. */
    static Proxy proxy() {
        return net.proxy();
    }

    /** Suit l'état du réseau ; rend l'objet à passer à unlisten. */
    static Object listen(Listener listener) {
        CongoNet.Listener wrapped = state -> listener.onState(code(state));
        net.addListener(wrapped);
        return wrapped;
    }

    static void unlisten(Object handle) {
        if (handle instanceof CongoNet.Listener) {
            net.removeListener((CongoNet.Listener) handle);
        }
    }

    private static int code(CongoNet.State state) {
        if (state == CongoNet.State.CONNECTED) {
            return CONNECTED;
        }
        return state == CongoNet.State.UNREACHABLE ? UNREACHABLE : SEARCHING;
    }
}
