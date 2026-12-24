package cd.congo.search;

import android.graphics.Bitmap;
import android.net.Uri;
import android.net.http.SslError;
import android.os.Build;
import android.os.Bundle;
import android.os.Message;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.ConsoleMessage;
import android.webkit.CookieManager;
import android.webkit.GeolocationPermissions;
import android.webkit.HttpAuthHandler;
import android.webkit.JavascriptInterface;
import android.webkit.JsPromptResult;
import android.webkit.JsResult;
import android.webkit.PermissionRequest;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.SslErrorHandler;
import android.webkit.ValueCallback;
import android.webkit.WebBackForwardList;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import androidx.webkit.WebSettingsCompat;
import androidx.webkit.WebViewFeature;

import org.json.JSONObject;

import java.security.SecureRandom;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * Un onglet : sa page (WebView), son état (adresse, titre, sécurité, erreur) et tout ce que la page demande
 * au navigateur (nouvelle fenêtre, fichier, permission, téléchargement…).
 *
 * Un onglet peut être « endormi » : sa WebView est détruite et son historique gardé dans `saved`, pour ne pas
 * garder en mémoire des dizaines de pages. Il se réveille quand on y revient.
 */
final class Tab {
    static final int SECURITY_NONE = 0;
    static final int SECURITY_SECURE = 1;
    static final int SECURITY_INSECURE = 2;
    static final int SECURITY_BROKEN = 3;
    static final int SECURITY_INTERNAL = 4;
    /** Page pas encore reçue, ou qui n'a pas pu l'être : rien à dire de la connexion. */
    static final int SECURITY_PENDING = 5;

    /** Ce qui s'affiche à la place de la page quand elle n'a pas pu s'ouvrir. */
    static final class Failure {
        boolean certificate;
        String url;
        String host;
        String title;
        String message;
        String detail;
        boolean congoNet;
        SslErrorHandler handler;
        SslError sslError;
    }

    private static final String STATE_KEY = "WEBVIEW_CHROMIUM_STATE";
    private static final String BRIDGE = "CongoSearchNatif";
    private static final SecureRandom RANDOM = new SecureRandom();
    private static long nextId = System.currentTimeMillis();

    final MainActivity a;
    final long id;
    BrowserWebView web;
    String url = "";
    String title = "";
    Bitmap favicon;
    Bitmap thumbnail;
    /** La page d'accueil native est affichée (la WebView, s'il y en a une, attend dessous). */
    boolean home = true;
    /** L'onglet a commencé sur la page d'accueil : Retour y ramène après la première page. */
    boolean fromHome = true;
    boolean loading;
    int progress;
    boolean desktop;
    long parentId = -1;
    boolean external;
    Failure failure;
    long lastUsed;
    /** Historique sauvegardé d'un onglet endormi. */
    Bundle saved;
    /** Recherche dans la page : résultat courant et total. */
    int findIndex;
    int findCount;

    private String httpFallback;
    private boolean ignoreNextError;
    /** Adresse en échec dont la WebView affiche sa propre page d'erreur : notre écran d'erreur reste devant. */
    private String failedUrl;
    /** Page masquée le temps du repli de https vers http. */
    private boolean veil;
    /** La page affichée a bien été reçue du site (le cadenas ne s'affiche pas avant). */
    private boolean committed;
    /** Adresses https devinées qui n'ont pas répondu : « Retour » et « Suivant » les sautent. */
    private final Set<String> deadEnds = new HashSet<>();
    private boolean sslBypassed;
    private String blobToken;
    private volatile String mainFrameUrl = "";
    private volatile String pageHost = "";
    private volatile boolean shield = true;
    private final AtomicInteger blocked = new AtomicInteger();
    private boolean blockedNoticePending;

    Tab(MainActivity activity) {
        a = activity;
        id = nextId++;
        lastUsed = System.currentTimeMillis();
    }

    Tab(MainActivity activity, long savedId) {
        a = activity;
        id = savedId;
        if (savedId >= nextId) {
            nextId = savedId + 1;
        }
    }

    // ------------------------------------------------------------------ navigation

    /** Ouvre une adresse dans cet onglet. `httpFallbackUrl` : adresse http à essayer si le https deviné échoue. */
    void load(String address, String httpFallbackUrl) {
        dismissFailure(false);
        home = false;
        httpFallback = httpFallbackUrl;
        failedUrl = null;
        veil = false;
        committed = false;
        url = address;
        title = "";
        loading = true;
        progress = 5;
        boolean created = web == null;
        if (created) {
            saved = null;
            createWeb();
        }
        web.loadUrl(address);
        a.tabChanged(this);
    }

    void showHome() {
        dismissFailure(false);
        if (web != null) {
            web.stopLoading();
        }
        home = true;
        loading = false;
        a.tabChanged(this);
    }

    /** Vrai si une page attend sous la page d'accueil (« Suivant » y retourne). */
    boolean hasPageUnderHome() {
        return home && ((web != null && web.copyBackForwardList().getSize() > 0) || saved != null);
    }

    boolean canGoBack() {
        if (home) {
            return false;
        }
        return steps(-1) != 0 || fromHome;
    }

    boolean canGoForward() {
        if (home) {
            return hasPageUnderHome();
        }
        return steps(1) != 0;
    }

    /** Nombre de pas jusqu'à la page utile précédente (-1) ou suivante (+1) ; 0 s'il n'y en a pas. */
    private int steps(int direction) {
        if (web == null) {
            return 0;
        }
        WebBackForwardList list = web.copyBackForwardList();
        int from = list.getCurrentIndex();
        int index = from + direction;
        while (index >= 0 && index < list.getSize() && deadEnds.contains(list.getItemAtIndex(index).getUrl())) {
            index += direction;
        }
        return index < 0 || index >= list.getSize() ? 0 : index - from;
    }

    /** Vrai pendant le repli de https vers http : la page d'erreur de la WebView ne doit pas se voir. */
    boolean veiled() {
        return veil;
    }

    /** Retour dans l'historique de la page, puis vers la page d'accueil de l'onglet. Faux s'il n'y a plus rien. */
    boolean goBack() {
        if (home) {
            return false;
        }
        boolean pending = failure != null && failure.handler != null;
        dismissFailure(true);
        if (pending) {
            // Avertissement de certificat : la page précédente est toujours là, dessous.
            if (web != null && web.getUrl() != null && web.copyBackForwardList().getSize() > 0) {
                url = web.getUrl();
                title = web.getTitle() == null ? "" : web.getTitle();
                loading = false;
                a.tabChanged(this);
                return true;
            }
        } else if (steps(-1) != 0) {
            failedUrl = null;
            web.goBackOrForward(steps(-1));
            return true;
        }
        if (fromHome) {
            showHome();
            return true;
        }
        return false;
    }

    void goForward() {
        if (home) {
            if (hasPageUnderHome()) {
                home = false;
                ensureWeb();
                if (web.getUrl() != null) {
                    url = web.getUrl();
                    title = web.getTitle() == null ? "" : web.getTitle();
                }
                a.tabChanged(this);
            }
        } else if (steps(1) != 0) {
            dismissFailure(true);
            failedUrl = null;
            web.goBackOrForward(steps(1));
        }
    }

    void reload() {
        if (home) {
            return;
        }
        Failure failed = failure;
        dismissFailure(true);
        ensureWeb();
        failedUrl = null;
        if (failed != null && failed.url != null) {
            committed = false;
            // La page en échec n'est pas toujours dans l'historique : on redemande son adresse.
            loading = true;
            progress = 5;
            web.loadUrl(failed.url);
            a.tabChanged(this);
        } else {
            web.reload();
        }
    }

    void stop() {
        if (web != null) {
            web.stopLoading();
        }
        loading = false;
        a.tabChanged(this);
    }

    int security() {
        if (home) {
            return SECURITY_NONE;
        }
        if (failure != null) {
            return failure.certificate ? SECURITY_BROKEN : SECURITY_PENDING;
        }
        if (!committed && Urls.isHttp(url)) {
            return SECURITY_PENDING;
        }
        if (url.startsWith("https://")) {
            return sslBypassed || a.sslAllowed(Urls.host(url)) ? SECURITY_BROKEN : SECURITY_SECURE;
        }
        if (url.startsWith("http://")) {
            return SECURITY_INSECURE;
        }
        return SECURITY_INTERNAL;
    }

    int blockedCount() {
        return blocked.get();
    }

    boolean shieldActive() {
        return shield;
    }

    String titleOrUrl() {
        if (home) {
            return a.privateMode ? "Navigation privée" : "Nouvel onglet";
        }
        return title == null || title.isEmpty() ? Urls.display(url) : title;
    }

    // ------------------------------------------------------------------ vie de la WebView

    /** Réveille l'onglet : recrée sa WebView et y remet son historique. */
    void ensureWeb() {
        if (web != null) {
            return;
        }
        createWeb();
        Bundle state = saved;
        saved = null;
        boolean restored = false;
        if (state != null) {
            try {
                restored = web.restoreState(state) != null;
            } catch (RuntimeException e) {
                restored = false;
            }
        }
        if (!restored && Urls.isHttp(url)) {
            web.loadUrl(url);
        }
    }

    /** Endort l'onglet : la mémoire de la page est rendue, son historique gardé. */
    void freeze() {
        if (web == null) {
            return;
        }
        dismissFailure(true);
        saved = saveState();
        destroyWeb();
        loading = false;
    }

    Bundle saveState() {
        if (web == null) {
            return saved;
        }
        Bundle state = new Bundle();
        try {
            if (web.saveState(state) == null) {
                return null;
            }
        } catch (RuntimeException e) {
            return null;
        }
        return state;
    }

    /** Octets de l'historique de la page, pour le garder sur le disque ; null s'il n'y en a pas. */
    byte[] stateBytes() {
        Bundle state = saveState();
        return state == null ? null : state.getByteArray(STATE_KEY);
    }

    void restoreBytes(byte[] bytes) {
        if (bytes != null && bytes.length > 0) {
            saved = new Bundle();
            saved.putByteArray(STATE_KEY, bytes);
        }
    }

    void destroy() {
        dismissFailure(true);
        destroyWeb();
        saved = null;
        thumbnail = null;
    }

    private void destroyWeb() {
        if (web == null) {
            return;
        }
        BrowserWebView old = web;
        web = null;
        ViewGroup parent = (ViewGroup) old.getParent();
        if (parent != null) {
            parent.removeView(old);
        }
        old.stopLoading();
        old.setWebChromeClient(null);
        old.setDownloadListener(null);
        old.setFindListener(null);
        old.removeJavascriptInterface(BRIDGE);
        old.destroy();
    }

    private void createWeb() {
        web = new BrowserWebView(a);
        web.setLayoutParams(new ViewGroup.LayoutParams(Ui.MATCH, Ui.MATCH));
        web.setBackgroundColor(a.ui.dark ? a.ui.bg : 0xFFFFFFFF);
        web.setFocusable(true);
        web.setFocusableInTouchMode(true);
        applySettings();
        web.setWebViewClient(new Client());
        web.setWebChromeClient(new Chrome());
        web.setDownloadListener((address, userAgent, disposition, mime, length) -> onDownload(address, userAgent, disposition, mime, length));
        web.setOnLongClickListener(view -> a.menus.pageContextMenu(this));
        web.setFindListener((active, count, done) -> {
            findIndex = count == 0 ? 0 : active + 1;
            findCount = count;
            a.findChanged(this);
        });
        web.addJavascriptInterface(new Bridge(), BRIDGE);
    }

    /** Applique les réglages du navigateur à la page (à refaire quand un réglage change). */
    void applySettings() {
        if (web == null) {
            return;
        }
        Store store = a.store;
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(store.flag("javascript", true));
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setSupportMultipleWindows(true);
        s.setJavaScriptCanOpenWindowsAutomatically(false);
        s.setSupportZoom(true);
        s.setBuiltInZoomControls(true);
        s.setDisplayZoomControls(false);
        s.setUseWideViewPort(true);
        s.setLoadWithOverviewMode(true);
        s.setMediaPlaybackRequiresUserGesture(true);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE);
        s.setAllowFileAccess(false);
        s.setGeolocationEnabled(true);
        s.setTextZoom(Math.max(50, Math.min(250, store.number("zoom", 100))));
        s.setUserAgentString(a.userAgent(desktop));
        CookieManager cookies = CookieManager.getInstance();
        cookies.setAcceptCookie(true);
        cookies.setAcceptThirdPartyCookies(web, !store.flag("cookies_tiers", true));
        applyDarkening(s);
    }

    /** Thème sombre des pages : les sites qui en ont un le montrent ; l'assombrissement forcé des autres est un réglage. */
    private void applyDarkening(WebSettings s) {
        boolean dark = a.ui.dark;
        boolean force = dark && a.store.flag("pages_sombres", false);
        try {
            if (WebViewFeature.isFeatureSupported(WebViewFeature.ALGORITHMIC_DARKENING)) {
                WebSettingsCompat.setAlgorithmicDarkeningAllowed(s, force);
            } else if (WebViewFeature.isFeatureSupported(WebViewFeature.FORCE_DARK)) {
                boolean strategy = WebViewFeature.isFeatureSupported(WebViewFeature.FORCE_DARK_STRATEGY);
                if (dark && (force || strategy)) {
                    WebSettingsCompat.setForceDark(s, WebSettingsCompat.FORCE_DARK_ON);
                    if (strategy) {
                        WebSettingsCompat.setForceDarkStrategy(s, force
                                ? WebSettingsCompat.DARK_STRATEGY_PREFER_WEB_THEME_OVER_USER_AGENT_DARKENING
                                : WebSettingsCompat.DARK_STRATEGY_WEB_THEME_DARKENING_ONLY);
                    }
                } else {
                    WebSettingsCompat.setForceDark(s, WebSettingsCompat.FORCE_DARK_OFF);
                }
            }
        } catch (RuntimeException ignored) {
            // WebView sans cette fonction : les pages gardent leur thème clair.
        }
    }

    void setDesktop(boolean value) {
        desktop = value;
        if (web != null) {
            web.getSettings().setUserAgentString(a.userAgent(value));
            if (!home) {
                web.reload();
            }
        }
    }

    // ------------------------------------------------------------------ échecs

    /** Retire l'écran d'erreur. Un avertissement de certificat en attente est refusé. */
    void dismissFailure(boolean silent) {
        Failure failed = failure;
        failure = null;
        if (failed != null && failed.handler != null) {
            ignoreNextError = true;
            failed.handler.cancel();
        }
        if (failed != null && !silent) {
            a.tabChanged(this);
        }
    }

    /** « Continuer malgré tout » sur un avertissement de certificat. */
    void proceedDespiteCertificate() {
        Failure failed = failure;
        if (failed == null || failed.handler == null) {
            return;
        }
        failure = null;
        sslBypassed = true;
        a.allowSsl(failed.host);
        failed.handler.proceed();
        a.tabChanged(this);
    }

    private void fail(Failure failed) {
        failure = failed;
        veil = false;
        loading = false;
        home = false;
        a.tabChanged(this);
    }

    private Failure networkFailure(String failingUrl, int code, String description) {
        Failure failed = new Failure();
        failed.url = failingUrl;
        failed.host = Urls.host(failingUrl);
        failed.detail = description == null ? "" : description;
        String site = Urls.site(failed.host);
        // Derrière le relais, tout échec https arrive sous le même nom : le code de la WebView ne dit rien de plus.
        boolean tunnel = failed.detail.contains("ERR_TUNNEL_CONNECTION_FAILED") || failed.detail.contains("ERR_PROXY_CONNECTION_FAILED");
        boolean unknownName = failed.detail.contains("nom-inconnu") || failed.detail.contains("ERR_NAME_NOT_RESOLVED") || code == WebViewClient.ERROR_HOST_LOOKUP;
        if (Reseau.isCongoHost(failed.host)) {
            failed.congoNet = true;
            if (Reseau.state() == Reseau.CONNECTED) {
                failed.title = "Ce site CongoNet ne répond pas";
                failed.message = site + " est momentanément indisponible. Réessayez dans un instant.";
            } else {
                failed.title = "Réseau CongoNet introuvable";
                failed.message = "Connectez ce téléphone au Wi-Fi du réseau CongoNet, puis réessayez. CongoSearch trouve le serveur tout seul : aucun réglage à faire.";
            }
        } else if (!a.online()) {
            failed.title = "Pas de connexion";
            failed.message = "Ce téléphone n'est relié à aucun réseau. Activez le Wi-Fi ou les données mobiles, puis réessayez.";
        } else if (unknownName) {
            unknownSite(failed);
        } else if (code == WebViewClient.ERROR_TIMEOUT && !tunnel) {
            failed.title = "Le site met trop de temps à répondre";
            failed.message = site + " n'a pas répondu à temps. Réessayez dans un instant.";
        } else if (code == WebViewClient.ERROR_FAILED_SSL_HANDSHAKE && !tunnel) {
            failed.title = "Connexion sécurisée impossible";
            failed.message = site + " n'a pas pu établir de connexion chiffrée.";
        } else if (code == WebViewClient.ERROR_UNSUPPORTED_SCHEME || code == WebViewClient.ERROR_BAD_URL) {
            failed.title = "Adresse non reconnue";
            failed.message = "CongoSearch ne sait pas ouvrir cette adresse.";
        } else {
            failed.title = "Site inaccessible";
            failed.message = "CongoSearch n'a pas pu joindre " + site + ". Vérifiez l'adresse et votre connexion.";
            if (tunnel) {
                diagnose(failed);
            }
        }
        return failed;
    }

    private static void unknownSite(Failure failed) {
        failed.title = "Site introuvable";
        failed.message = "Aucun site ne répond à l'adresse " + Urls.site(failed.host) + ". Vérifiez qu'elle est bien écrite.";
    }

    /** Le relais ne dit pas pourquoi un site https n'a pas répondu : on vérifie si son nom existe. */
    private void diagnose(Failure failed) {
        final String host = failed.host;
        if (host == null || host.isEmpty()) {
            return;
        }
        Thread thread = new Thread(() -> {
            boolean unknown = false;
            try {
                java.net.InetAddress.getByName(host);
            } catch (java.net.UnknownHostException e) {
                unknown = true;
            } catch (RuntimeException ignored) {
                // Nom mal formé : le message général convient.
            }
            if (unknown) {
                a.runOnUiThread(() -> {
                    if (failure == failed) {
                        unknownSite(failed);
                        a.tabChanged(Tab.this);
                    }
                });
            }
        }, "congosearch-diagnostic");
        thread.setDaemon(true);
        thread.start();
    }

    private static boolean sameAddress(String first, String second) {
        if (first == null || second == null) {
            return false;
        }
        return trimAddress(first).equals(trimAddress(second));
    }

    private static String trimAddress(String address) {
        int hash = address.indexOf('#');
        String trimmed = hash < 0 ? address : address.substring(0, hash);
        return trimmed.endsWith("/") ? trimmed.substring(0, trimmed.length() - 1) : trimmed;
    }

    private static boolean fallbackWorthy(int code, String description) {
        if (code == WebViewClient.ERROR_CONNECT || code == WebViewClient.ERROR_FAILED_SSL_HANDSHAKE || code == WebViewClient.ERROR_TIMEOUT
                || code == WebViewClient.ERROR_IO || code == WebViewClient.ERROR_PROXY_AUTHENTICATION) {
            return true;
        }
        return description != null && (description.contains("ERR_TUNNEL") || description.contains("ERR_CONNECTION") || description.contains("ERR_SSL_PROTOCOL"));
    }

    // ------------------------------------------------------------------ téléchargements

    private void onDownload(String address, String userAgent, String disposition, String mime, long length) {
        if (address != null && address.startsWith("blob:")) {
            fetchBlob(address);
        } else {
            a.download(address, userAgent, disposition, mime, length, url);
        }
        // Un onglet ouvert seulement pour ce téléchargement n'a plus rien à montrer.
        if (web != null && web.copyBackForwardList().getSize() == 0 && parentId >= 0) {
            a.closeTab(this);
        }
    }

    /** Adresse « blob: » : seule la page peut lire ce contenu, elle le remet au navigateur par le pont. */
    private void fetchBlob(String address) {
        byte[] bytes = new byte[16];
        RANDOM.nextBytes(bytes);
        StringBuilder token = new StringBuilder();
        for (byte b : bytes) {
            token.append(String.format("%02x", b));
        }
        blobToken = token.toString();
        String script = "(function(u,t){try{var a=document.querySelector('a[href=\"'+u+'\"]');var n=a&&a.getAttribute('download')||'';"
                + "var x=new XMLHttpRequest();x.open('GET',u,true);x.responseType='blob';"
                + "x.onload=function(){var r=new FileReader();r.onloadend=function(){" + BRIDGE + ".blob(t,n,String(r.result||''));};r.readAsDataURL(x.response);};"
                + "x.onerror=function(){" + BRIDGE + ".blob(t,n,'');};x.send();}catch(e){" + BRIDGE + ".blob(t,'','');}})("
                + JSONObject.quote(address) + "," + JSONObject.quote(blobToken) + ");";
        web.evaluateJavascript(script, null);
    }

    /** Pont minimal exposé aux pages : il ne sert qu'à remettre un contenu « blob: » dont le navigateur a demandé la lecture. */
    private final class Bridge {
        @JavascriptInterface
        public void blob(String token, String name, String dataUrl) {
            a.runOnUiThread(() -> {
                if (blobToken == null || !blobToken.equals(token)) {
                    return;  // personne n'a demandé ce contenu
                }
                blobToken = null;
                a.saveDataUrl(dataUrl, name);
            });
        }
    }

    // ------------------------------------------------------------------ ce que la page signale

    private final class Client extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            Uri target = request.getUrl();
            String scheme = target.getScheme() == null ? "" : target.getScheme().toLowerCase(java.util.Locale.ROOT);
            if (scheme.equals("http") || scheme.equals("https") || scheme.equals("about") || scheme.equals("data") || scheme.equals("blob") || scheme.equals("javascript")) {
                if (request.isForMainFrame()) {
                    httpFallback = null;
                }
                return false;
            }
            if (scheme.equals("file") || scheme.equals("content")) {
                return true;  // une page web n'ouvre pas les fichiers du téléphone
            }
            if (request.isForMainFrame()) {
                a.openExternal(Tab.this, target.toString(), request.hasGesture());
            }
            return true;
        }

        @Override
        public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
            // Fil du réseau : ne toucher qu'aux champs « volatile ».
            Uri target = request.getUrl();
            String scheme = target.getScheme();
            if (scheme == null || !(scheme.equals("http") || scheme.equals("https"))) {
                return null;
            }
            String host = target.getHost();
            if (request.isForMainFrame()) {
                mainFrameUrl = target.toString();
                pageHost = host == null ? "" : host.toLowerCase(java.util.Locale.ROOT);
                return null;
            }
            if (shield && host != null && AdBlocker.blocks(host.toLowerCase(java.util.Locale.ROOT), pageHost)) {
                blocked.incrementAndGet();
                noticeBlocked();
                return AdBlocker.empty();
            }
            return null;
        }

        @Override
        public void onPageStarted(WebView view, String address, Bitmap icon) {
            if (view != web) {
                return;
            }
            if (sameAddress(failedUrl, address)) {
                return;  // page d'erreur interne de la WebView : notre écran d'erreur (ou le repli http) reste en place
            }
            failedUrl = null;
            veil = false;
            committed = true;
            failure = null;
            loading = true;
            progress = Math.max(progress, 10);
            if (address != null && !address.startsWith("chrome-error:")) {
                url = address;
                pageHost = Urls.host(address);
            }
            findIndex = 0;
            findCount = 0;
            favicon = Favicons.get(a, Urls.host(url));
            blocked.set(0);
            shield = a.store.flag("bloqueur", true) && a.store.permission(Urls.host(url), Store.SHIELD) != 0;
            sslBypassed = false;
            a.tabChanged(Tab.this);
        }

        @Override
        public void onPageFinished(WebView view, String address) {
            if (view != web) {
                return;
            }
            if (veil) {
                return;  // repli vers http en cours : la vraie page arrive
            }
            if (sameAddress(failedUrl, address)) {
                failedUrl = null;
            }
            loading = false;
            progress = 100;
            if (failure == null) {
                String current = view.getUrl();
                if (current != null && !current.startsWith("chrome-error:") && !current.equals("about:blank")) {
                    url = current;
                }
                String pageTitle = view.getTitle();
                if (pageTitle != null && !pageTitle.isEmpty() && !pageTitle.equals(url) && !Urls.isHttp(pageTitle)) {
                    title = pageTitle;
                }
            }
            if (!a.privateMode) {
                CookieManager.getInstance().flush();
            }
            a.tabChanged(Tab.this);
            a.pageFinished(Tab.this);
        }

        @Override
        public void doUpdateVisitedHistory(WebView view, String address, boolean isReload) {
            if (view != web || address == null || address.startsWith("chrome-error:") || sameAddress(failedUrl, address) || veil) {
                return;
            }
            if (failure == null) {
                url = address;
            }
            if (!isReload && !a.privateMode && failure == null) {
                a.store.visit(address, "");
            }
            a.tabChanged(Tab.this);
        }

        @Override
        public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
            if (view != web || !request.isForMainFrame()) {
                return;
            }
            String description = error.getDescription() == null ? "" : error.getDescription().toString();
            if (ignoreNextError) {
                ignoreNextError = false;
                return;
            }
            if (description.contains("ERR_ABORTED") || description.contains("ERR_CACHE_MISS") || description.contains("ERR_BLOCKED_BY_RESPONSE")) {
                return;
            }
            String failing = request.getUrl().toString();
            if (httpFallback != null && fallbackWorthy(error.getErrorCode(), description)) {
                // Adresse tapée sans protocole : le site n'a peut-être pas de https.
                // Demandé après coup : la WebView installe d'abord sa page d'erreur, qui annulerait ce chargement.
                String fallback = httpFallback;
                httpFallback = null;
                deadEnds.add(failing);
                failedUrl = failing;
                veil = true;
                view.post(() -> {
                    if (web == view && veil) {
                        url = fallback;
                        web.loadUrl(fallback);
                        a.tabChanged(Tab.this);
                    }
                });
                a.tabChanged(Tab.this);
                return;
            }
            failedUrl = failing;
            committed = false;
            fail(networkFailure(failing, error.getErrorCode(), description));
        }

        @Override
        public void onReceivedHttpError(WebView view, WebResourceRequest request, WebResourceResponse response) {
            if (view != web || !request.isForMainFrame() || response.getStatusCode() != 502) {
                return;
            }
            // Le relais CongoNet répond 502 (avec un en-tête X-CongoNet) quand il n'a pas pu joindre un site http.
            Map<String, String> headers = response.getResponseHeaders();
            if (headers != null) {
                for (Map.Entry<String, String> header : headers.entrySet()) {
                    if ("x-congonet".equalsIgnoreCase(header.getKey())) {
                        failedUrl = request.getUrl().toString();
                        committed = false;
                        fail(networkFailure(failedUrl, ERROR_CONNECT, "relais : " + header.getValue()));
                        return;
                    }
                }
            }
        }

        @Override
        public void onReceivedSslError(WebView view, SslErrorHandler handler, SslError error) {
            String failing = error.getUrl();
            String host = Urls.host(failing);
            if (a.sslAllowed(host)) {
                handler.proceed();
                return;
            }
            boolean mainFrame = view == web && failing != null && (failing.equals(mainFrameUrl) || host.equals(Urls.host(mainFrameUrl)) && host.equals(pageHost));
            if (!mainFrame) {
                handler.cancel();
                return;
            }
            if (failure != null && failure.handler != null) {
                failure.handler.cancel();
            }
            httpFallback = null;
            Failure failed = new Failure();
            failed.certificate = true;
            failed.url = failing;
            failed.host = host;
            failed.handler = handler;
            failed.sslError = error;
            failed.congoNet = Reseau.isCongoHost(host);
            failed.title = "Votre connexion n'est pas privée";
            failed.message = "CongoSearch ne peut pas vérifier que vous êtes bien sur " + Urls.site(host)
                    + ". Quelqu'un tente peut-être de se faire passer pour ce site : n'y saisissez ni mot de passe ni information personnelle.";
            failed.detail = sslReason(error);
            url = failing;
            fail(failed);
        }

        @Override
        public void onReceivedHttpAuthRequest(WebView view, HttpAuthHandler handler, String host, String realm) {
            if (view != web || a.current() != Tab.this) {
                handler.cancel();
                return;
            }
            a.menus.httpAuth(handler, host, realm);
        }

        @Override
        public void onFormResubmission(WebView view, Message dontResend, Message resend) {
            if (a.current() != Tab.this) {
                dontResend.sendToTarget();
                return;
            }
            a.menus.confirm("Renvoyer le formulaire ?", "Cette page a été obtenue en envoyant un formulaire. La recharger renvoie les mêmes informations (un achat ou un message peut être fait deux fois).",
                    "Renvoyer", resend::sendToTarget, dontResend::sendToTarget);
        }

        @Override
        public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
            // Le moteur de rendu de cette page s'est arrêté : sans cette prise en charge, Android fermerait tout le navigateur.
            if (view == web) {
                Bundle state = null;
                String lost = url;
                destroyWeb();
                saved = state;
                loading = false;
                url = lost;
                a.renderGone(Tab.this);
            } else {
                ViewGroup parent = (ViewGroup) view.getParent();
                if (parent != null) {
                    parent.removeView(view);
                }
                view.destroy();
            }
            return true;
        }
    }

    private static String sslReason(SslError error) {
        switch (error.getPrimaryError()) {
            case SslError.SSL_EXPIRED:
                return "Le certificat du site a expiré.";
            case SslError.SSL_NOTYETVALID:
                return "Le certificat du site n'est pas encore valable (vérifiez la date du téléphone).";
            case SslError.SSL_IDMISMATCH:
                return "Le certificat présenté appartient à un autre site.";
            case SslError.SSL_UNTRUSTED:
                return "Le certificat du site n'est signé par aucune autorité reconnue.";
            case SslError.SSL_DATE_INVALID:
                return "La date du certificat est invalide.";
            default:
                return "Le certificat du site est invalide.";
        }
    }

    private void noticeBlocked() {
        // Fil du réseau : une seule mise à jour de l'interface par demi-seconde.
        synchronized (blocked) {
            if (blockedNoticePending) {
                return;
            }
            blockedNoticePending = true;
        }
        a.handler.postDelayed(() -> {
            synchronized (blocked) {
                blockedNoticePending = false;
            }
            a.tabChanged(Tab.this);
        }, 500);
    }

    private final class Chrome extends WebChromeClient {
        @Override
        public void onProgressChanged(WebView view, int value) {
            if (view != web) {
                return;
            }
            progress = value;
            if (value >= 100) {
                loading = false;
            }
            a.progressChanged(Tab.this);
        }

        @Override
        public void onReceivedTitle(WebView view, String pageTitle) {
            if (view != web || failure != null || pageTitle == null) {
                return;
            }
            if (pageTitle.isEmpty() || Urls.isHttp(pageTitle) || pageTitle.startsWith("chrome-error:")) {
                return;
            }
            title = pageTitle;
            if (!a.privateMode) {
                a.store.title(view.getUrl(), pageTitle);
            }
            a.tabChanged(Tab.this);
        }

        @Override
        public void onReceivedIcon(WebView view, Bitmap icon) {
            if (view != web || icon == null || failure != null) {
                return;
            }
            favicon = icon;
            Favicons.put(a, Urls.host(url), icon, !a.privateMode);
            a.tabChanged(Tab.this);
        }

        @Override
        public boolean onCreateWindow(WebView view, boolean isDialog, boolean isUserGesture, Message resultMsg) {
            if (!isUserGesture || resultMsg == null) {
                return false;  // fenêtre surgissante non demandée : refusée
            }
            Tab child = a.newChildTab(Tab.this);
            child.home = false;
            child.fromHome = false;
            child.createWeb();
            WebView.WebViewTransport transport = (WebView.WebViewTransport) resultMsg.obj;
            transport.setWebView(child.web);
            resultMsg.sendToTarget();
            a.select(child);
            return true;
        }

        @Override
        public void onCloseWindow(WebView window) {
            if (window == web) {
                a.closeTab(Tab.this);
            }
        }

        @Override
        public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
            return a.chooseFiles(callback, params);
        }

        @Override
        public void onShowCustomView(View view, CustomViewCallback callback) {
            a.enterFullscreen(view, callback);
        }

        @Override
        public void onHideCustomView() {
            a.exitFullscreen();
        }

        @Override
        public Bitmap getDefaultVideoPoster() {
            // Évite l'image grise par défaut du WebView avant la première image d'une vidéo.
            return Bitmap.createBitmap(1, 1, Bitmap.Config.ARGB_8888);
        }

        @Override
        public void onPermissionRequest(PermissionRequest request) {
            if (a.current() != Tab.this) {
                request.deny();
                return;
            }
            a.sitePermissions.media(request);
        }

        @Override
        public void onPermissionRequestCanceled(PermissionRequest request) {
            a.sitePermissions.cancel(request);
        }

        @Override
        public void onGeolocationPermissionsShowPrompt(String origin, GeolocationPermissions.Callback callback) {
            if (a.current() != Tab.this) {
                callback.invoke(origin, false, false);
                return;
            }
            a.sitePermissions.location(origin, callback);
        }

        @Override
        public void onGeolocationPermissionsHidePrompt() {
            a.sitePermissions.cancelLocation();
        }

        @Override
        public boolean onJsAlert(WebView view, String page, String message, JsResult result) {
            return a.menus.jsDialog(Tab.this, page, message, null, result, null, false);
        }

        @Override
        public boolean onJsConfirm(WebView view, String page, String message, JsResult result) {
            return a.menus.jsDialog(Tab.this, page, message, null, result, null, true);
        }

        @Override
        public boolean onJsPrompt(WebView view, String page, String message, String defaultValue, JsPromptResult result) {
            return a.menus.jsDialog(Tab.this, page, message, defaultValue == null ? "" : defaultValue, result, result, true);
        }

        @Override
        public boolean onJsBeforeUnload(WebView view, String page, String message, JsResult result) {
            if (a.current() != Tab.this) {
                result.confirm();
                return true;
            }
            a.menus.confirm("Quitter cette page ?", "Les modifications que vous avez faites ne seront peut-être pas enregistrées.", "Quitter", result::confirm, result::cancel);
            return true;
        }

        @Override
        public boolean onConsoleMessage(ConsoleMessage message) {
            return true;
        }
    }

    /** Version du moteur, pour la page « À propos ». */
    static String engineVersion(MainActivity a) {
        try {
            if (Build.VERSION.SDK_INT >= 26) {
                android.content.pm.PackageInfo info = WebView.getCurrentWebViewPackage();
                if (info != null) {
                    return info.versionName;
                }
            }
        } catch (RuntimeException ignored) {
            // Version inconnue.
        }
        return "";
    }
}
