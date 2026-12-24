package cd.congo.net;

import android.content.Context;
import android.content.SharedPreferences;
import android.net.ConnectivityManager;
import android.net.LinkProperties;
import android.net.Network;
import android.net.RouteInfo;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;

import androidx.webkit.ProxyConfig;
import androidx.webkit.ProxyController;
import androidx.webkit.WebViewFeature;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.InterfaceAddress;
import java.net.NetworkInterface;
import java.net.Proxy;
import java.net.Socket;
import java.net.SocketTimeoutException;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.security.cert.Certificate;
import java.security.cert.CertificateFactory;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;

import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLSocket;
import javax.net.ssl.SSLSocketFactory;
import javax.net.ssl.TrustManagerFactory;

/**
 * Accès au réseau CongoNet sans aucun réglage sur le téléphone.
 *
 * Les sites CongoNet (congo.cd, congonet.cd et leurs sous-domaines) n'existent que sur le serveur du
 * réseau local. Plutôt que de demander à chacun de changer le DNS de son téléphone, l'application
 * trouve ce serveur elle-même, puis fait passer ses pages par un petit relais interne (voir Relay) :
 *
 *  1. dernière adresse connue, DNS du téléphone, diffusion sur le Wi-Fi (UDP), passerelle du réseau ;
 *  2. chaque adresse candidate doit présenter, en HTTPS, un certificat signé par l'autorité CongoNet
 *     embarquée dans l'application (res/raw/congonet_ca) : un autre appareil ne peut pas se faire
 *     passer pour le serveur.
 *
 * Le chiffrement reste de bout en bout entre la page et le serveur : le relais ne lit rien.
 */
public final class CongoNet {

    public enum State { SEARCHING, CONNECTED, UNREACHABLE }

    /** Appelé sur le fil principal. */
    public interface Listener {
        void onCongoNetState(State state);
    }

    private static final String TAG = "CongoNet";
    private static final String[] ZONES = {"congo.cd", "congonet.cd"};
    private static final String PROBE_HOST = "congo.cd";
    private static final String CARD_PATH = "/.well-known/congonet";
    private static final int DISCOVERY_PORT = 24300;
    private static final byte[] QUESTION = "CONGONET?".getBytes(StandardCharsets.US_ASCII);
    private static final int HTTPS = 443;
    private static final long[] RETRY_DELAYS_MS = {3000, 6000, 12000, 30000, 60000};

    private static CongoNet instance;

    private final Context app;
    private final SharedPreferences prefs;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ExecutorService worker = Executors.newSingleThreadExecutor(runnable -> daemon(runnable, "congonet-recherche"));
    private final ExecutorService helpers = Executors.newCachedThreadPool(runnable -> daemon(runnable, "congonet-aide"));
    private final List<Listener> listeners = new CopyOnWriteArrayList<>();
    private final AtomicBoolean searching = new AtomicBoolean();
    private final Object change = new Object();
    private final Runnable scheduled = this::search;

    private Relay relay;
    private SSLSocketFactory trust;
    private volatile State state = State.SEARCHING;
    private volatile InetSocketAddress server;
    private volatile boolean internet;
    private int failures;

    public static synchronized CongoNet get(Context context) {
        if (instance == null) {
            instance = new CongoNet(context.getApplicationContext());
        }
        return instance;
    }

    private CongoNet(Context context) {
        app = context;
        prefs = context.getSharedPreferences("congonet", Context.MODE_PRIVATE);
        try {
            relay = new Relay(this);
        } catch (IOException e) {
            Log.e(TAG, "Relais local indisponible", e);
        }
        watchNetwork();
        search();
    }

    // ------------------------------------------------------------------ pour les applications

    /** Navigateur : les sites hors CongoNet passent tels quels vers Internet. Sinon ils sont refusés. */
    public void allowInternet(boolean allowed) {
        internet = allowed;
    }

    public State state() {
        return state;
    }

    public void addListener(Listener listener) {
        listeners.add(listener);
        main.post(() -> {
            if (listeners.contains(listener)) {
                listener.onCongoNetState(state);
            }
        });
    }

    public void removeListener(Listener listener) {
        listeners.remove(listener);
    }

    /** Relance la recherche du serveur tout de suite. */
    public void retry() {
        main.removeCallbacks(scheduled);
        failures = 0;
        search();
    }

    public static boolean isCongoHost(String host) {
        if (host == null) {
            return false;
        }
        String name = host.toLowerCase(Locale.ROOT);
        if (name.endsWith(".")) {
            name = name.substring(0, name.length() - 1);
        }
        for (String zone : ZONES) {
            if (name.equals(zone) || name.endsWith("." + zone)) {
                return true;
            }
        }
        return false;
    }

    /** « adresse:port » du serveur trouvé, ou null. */
    public String server() {
        InetSocketAddress found = server;
        return found == null ? null : text(found);
    }

    /** Adresse saisie à la main, ou "". */
    public String manualServer() {
        return prefs.getString("manual", "");
    }

    /** "" : retour à la recherche automatique. */
    public void setManualServer(String hostPort) {
        prefs.edit().putString("manual", hostPort == null ? "" : hostPort.trim()).apply();
        server = null;
        retry();
    }

    /** Relais local, pour HttpURLConnection : url.openConnection(proxy()). */
    public Proxy proxy() {
        return relay == null ? Proxy.NO_PROXY : new Proxy(Proxy.Type.HTTP, new InetSocketAddress("127.0.0.1", relay.port()));
    }

    public int proxyPort() {
        return relay == null ? 0 : relay.port();
    }

    /**
     * Fait passer toutes les WebView de l'application par le relais. `ready` est appelé sur le fil
     * principal une fois le réglage en place : charger la première page à ce moment-là.
     * WebView trop ancienne (avant la version 72) : rien n'est changé, les pages dépendent alors du
     * DNS du téléphone comme avant.
     */
    public void routeWebViews(Runnable ready) {
        main.post(() -> {
            boolean routed = false;
            try {
                if (relay != null && WebViewFeature.isFeatureSupported(WebViewFeature.PROXY_OVERRIDE)) {
                    ProxyConfig config = new ProxyConfig.Builder().addProxyRule("127.0.0.1:" + relay.port()).build();
                    ProxyController.getInstance().setProxyOverride(config, Runnable::run, () -> main.post(ready));
                    routed = true;
                }
            } catch (RuntimeException e) {
                Log.w(TAG, "Relais non appliqué aux pages", e);
            }
            if (!routed) {
                Log.w(TAG, "WebView sans relais : les pages dépendent du DNS du téléphone");
                ready.run();
            }
        });
    }

    // ------------------------------------------------------------------ pour le relais

    boolean internetAllowed() {
        return internet;
    }

    /** Le serveur, en attendant au plus `waitMs` qu'une recherche en cours aboutisse. */
    InetSocketAddress awaitServer(long waitMs) {
        InetSocketAddress found = server;
        if (found != null) {
            return found;
        }
        search();
        long deadline = System.currentTimeMillis() + waitMs;
        synchronized (change) {
            while (server == null && searching.get()) {
                long left = deadline - System.currentTimeMillis();
                if (left <= 0) {
                    break;
                }
                try {
                    change.wait(left);
                } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                    break;
                }
            }
        }
        return server;
    }

    /** Le relais n'a pas pu joindre le serveur : il a peut-être changé d'adresse. */
    void lost(InetSocketAddress address) {
        if (address != null && address.equals(server)) {
            server = null;
            search();
        }
    }

    // ------------------------------------------------------------------ recherche du serveur

    private void search() {
        if (!searching.compareAndSet(false, true)) {
            return;
        }
        worker.execute(() -> {
            InetSocketAddress found = null;
            try {
                if (server == null) {
                    publish(State.SEARCHING);
                }
                found = find();
            } catch (RuntimeException e) {
                Log.w(TAG, "Recherche interrompue", e);
            } finally {
                server = found;
                searching.set(false);
                synchronized (change) {
                    change.notifyAll();
                }
            }
            if (found != null) {
                prefs.edit().putString("server", text(found)).apply();
                failures = 0;
                Log.i(TAG, "Serveur CongoNet : " + text(found));
                publish(State.CONNECTED);
            } else {
                publish(State.UNREACHABLE);
                long delay = RETRY_DELAYS_MS[Math.min(failures, RETRY_DELAYS_MS.length - 1)];
                failures++;
                main.removeCallbacks(scheduled);
                main.postDelayed(scheduled, delay);
            }
        });
    }

    private InetSocketAddress find() {
        Set<InetSocketAddress> tried = new LinkedHashSet<>();
        String manual = manualServer();
        if (!manual.isEmpty()) {
            return firstValid(Collections.singletonList(parse(manual)), tried);
        }
        // 1. Ce qui ne coûte rien : dernière adresse connue, puis le DNS du téléphone.
        List<InetSocketAddress> first = new ArrayList<>();
        first.add(parse(prefs.getString("server", "")));
        first.addAll(fromDns());
        InetSocketAddress found = firstValid(first, tried);
        if (found != null) {
            return found;
        }
        // 2. Question diffusée sur le Wi-Fi : le serveur répond d'où il est.
        found = firstValid(fromBroadcast(), tried);
        if (found != null) {
            return found;
        }
        // 3. Le serveur est parfois aussi la passerelle ou le DNS du réseau (point d'accès, émulateur).
        return firstValid(fromLink(), tried);
    }

    private InetSocketAddress firstValid(List<InetSocketAddress> candidates, Set<InetSocketAddress> tried) {
        for (InetSocketAddress candidate : candidates) {
            if (candidate != null && !candidate.isUnresolved() && tried.add(candidate) && verify(candidate)) {
                return candidate;
            }
        }
        return null;
    }

    private List<InetSocketAddress> fromDns() {
        List<InetSocketAddress> result = new ArrayList<>();
        Future<InetAddress[]> lookup = helpers.submit(() -> InetAddress.getAllByName(PROBE_HOST));
        try {
            for (InetAddress address : lookup.get(2500, TimeUnit.MILLISECONDS)) {
                if (address instanceof Inet4Address) {
                    result.add(new InetSocketAddress(address, HTTPS));
                }
            }
        } catch (Exception e) {
            lookup.cancel(true);  // pas de DNS, ou nom inconnu ici : cas normal hors réglage manuel
        }
        return result;
    }

    private List<InetSocketAddress> fromBroadcast() {
        List<InetSocketAddress> result = new ArrayList<>();
        try (DatagramSocket socket = new DatagramSocket()) {
            socket.setBroadcast(true);
            Set<InetAddress> targets = new LinkedHashSet<>();
            targets.add(InetAddress.getByAddress(new byte[]{(byte) 255, (byte) 255, (byte) 255, (byte) 255}));
            for (NetworkInterface network : Collections.list(NetworkInterface.getNetworkInterfaces())) {
                if (!network.isUp() || network.isLoopback()) {
                    continue;
                }
                for (InterfaceAddress address : network.getInterfaceAddresses()) {
                    if (address.getBroadcast() != null) {
                        targets.add(address.getBroadcast());
                    }
                }
            }
            for (int round = 0; round < 2; round++) {
                for (InetAddress target : targets) {
                    try {
                        socket.send(new DatagramPacket(QUESTION, QUESTION.length, target, DISCOVERY_PORT));
                    } catch (IOException ignored) {
                        // Interface sans diffusion possible : on essaie les autres.
                    }
                }
                long deadline = System.currentTimeMillis() + 700;
                byte[] buffer = new byte[256];
                while (true) {
                    long left = deadline - System.currentTimeMillis();
                    if (left <= 0) {
                        break;
                    }
                    socket.setSoTimeout((int) left);
                    DatagramPacket answer = new DatagramPacket(buffer, buffer.length);
                    try {
                        socket.receive(answer);
                    } catch (SocketTimeoutException e) {
                        break;
                    }
                    int port = HTTPS;
                    try {
                        JSONObject card = new JSONObject(new String(answer.getData(), 0, answer.getLength(), StandardCharsets.UTF_8));
                        if (!"CongoNet".equals(card.optString("network"))) {
                            continue;
                        }
                        port = card.optInt("https", HTTPS);
                    } catch (Exception e) {
                        continue;
                    }
                    InetSocketAddress candidate = new InetSocketAddress(answer.getAddress(), port);
                    if (!result.contains(candidate)) {
                        result.add(candidate);
                    }
                }
                if (!result.isEmpty()) {
                    break;
                }
            }
        } catch (IOException | RuntimeException e) {
            Log.w(TAG, "Diffusion impossible : " + e);
        }
        return result;
    }

    private List<InetSocketAddress> fromLink() {
        List<InetSocketAddress> result = new ArrayList<>();
        try {
            ConnectivityManager manager = app.getSystemService(ConnectivityManager.class);
            Network network = manager.getActiveNetwork();
            LinkProperties link = network == null ? null : manager.getLinkProperties(network);
            if (link != null) {
                for (RouteInfo route : link.getRoutes()) {
                    if (route.isDefaultRoute() && route.getGateway() instanceof Inet4Address) {
                        result.add(new InetSocketAddress(route.getGateway(), HTTPS));
                    }
                }
                for (InetAddress dns : link.getDnsServers()) {
                    if (dns instanceof Inet4Address) {
                        result.add(new InetSocketAddress(dns, HTTPS));
                    }
                }
            }
        } catch (RuntimeException e) {
            Log.w(TAG, "Réseau actif illisible : " + e);
        }
        return result;
    }

    /** Vrai seulement si cette adresse présente un certificat CongoNet valide pour congo.cd et sa carte de visite. */
    private boolean verify(InetSocketAddress address) {
        try (Socket plain = new Socket()) {
            plain.connect(address, 2500);
            plain.setSoTimeout(5000);
            try (SSLSocket tls = (SSLSocket) trust().createSocket(plain, PROBE_HOST, address.getPort(), true)) {
                tls.startHandshake();
                if (!HttpsURLConnection.getDefaultHostnameVerifier().verify(PROBE_HOST, tls.getSession())) {
                    return false;
                }
                OutputStream out = tls.getOutputStream();
                out.write(("GET " + CARD_PATH + " HTTP/1.1\r\nHost: " + PROBE_HOST + "\r\nConnection: close\r\n\r\n").getBytes(StandardCharsets.US_ASCII));
                out.flush();
                InputStream in = tls.getInputStream();
                ByteArrayOutputStream answer = new ByteArrayOutputStream();
                byte[] buffer = new byte[1024];
                int read;
                while (answer.size() < 4096 && (read = in.read(buffer)) >= 0) {
                    answer.write(buffer, 0, read);
                }
                String text = answer.toString("UTF-8");
                int line = text.indexOf("\r\n");
                return line > 0 && text.startsWith("HTTP/1.") && text.substring(0, line).contains(" 200") && text.contains("\"CongoNet\"");
            }
        } catch (Exception e) {
            return false;
        }
    }

    private synchronized SSLSocketFactory trust() throws Exception {
        if (trust == null) {
            int resource = app.getResources().getIdentifier("congonet_ca", "raw", app.getPackageName());
            Certificate authority;
            try (InputStream stream = app.getResources().openRawResource(resource)) {
                authority = CertificateFactory.getInstance("X.509").generateCertificate(stream);
            }
            KeyStore store = KeyStore.getInstance(KeyStore.getDefaultType());
            store.load(null, null);
            store.setCertificateEntry("congonet", authority);
            TrustManagerFactory factory = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm());
            factory.init(store);
            SSLContext context = SSLContext.getInstance("TLS");
            context.init(null, factory.getTrustManagers(), null);
            trust = context.getSocketFactory();
        }
        return trust;
    }

    private void watchNetwork() {
        try {
            app.getSystemService(ConnectivityManager.class).registerDefaultNetworkCallback(new ConnectivityManager.NetworkCallback() {
                @Override
                public void onAvailable(Network network) {
                    recheck();
                }

                @Override
                public void onLinkPropertiesChanged(Network network, LinkProperties link) {
                    recheck();
                }
            });
        } catch (RuntimeException e) {
            Log.w(TAG, "Suivi du réseau indisponible : " + e);
        }
    }

    /** Changement de réseau : l'adresse connue ne vaut peut-être plus rien. */
    private void recheck() {
        main.removeCallbacks(scheduled);
        main.postDelayed(() -> {
            InetSocketAddress known = server;
            if (known == null) {
                retry();
            } else {
                helpers.execute(() -> {
                    if (!verify(known)) {
                        lost(known);
                    }
                });
            }
        }, 600);
    }

    private void publish(State next) {
        state = next;
        main.post(() -> {
            for (Listener listener : listeners) {
                listener.onCongoNetState(next);
            }
        });
    }

    private static InetSocketAddress parse(String hostPort) {
        if (hostPort == null || hostPort.trim().isEmpty()) {
            return null;
        }
        String value = hostPort.trim();
        int port = HTTPS;
        int colon = value.lastIndexOf(':');
        if (colon > 0 && value.indexOf(':') == colon) {
            try {
                port = Integer.parseInt(value.substring(colon + 1));
                value = value.substring(0, colon);
            } catch (NumberFormatException e) {
                return null;
            }
        }
        if (port < 1 || port > 65535 || !value.matches("[0-9]{1,3}(\\.[0-9]{1,3}){3}")) {
            return null;  // une adresse IP : pas de résolution de nom ici
        }
        try {
            return new InetSocketAddress(InetAddress.getByName(value), port);
        } catch (IOException e) {
            return null;
        }
    }

    private static String text(InetSocketAddress address) {
        return address.getAddress().getHostAddress() + ":" + address.getPort();
    }

    private static Thread daemon(Runnable runnable, String name) {
        Thread thread = new Thread(runnable, name);
        thread.setDaemon(true);
        return thread;
    }
}
