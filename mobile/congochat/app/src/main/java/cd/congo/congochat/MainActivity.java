package cd.congo.congochat;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.content.res.ColorStateList;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.graphics.Insets;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.Uri;
import android.net.http.SslError;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.Parcelable;
import android.provider.MediaStore;
import android.util.Log;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.webkit.CookieManager;
import android.webkit.GeolocationPermissions;
import android.webkit.MimeTypeMap;
import android.webkit.PermissionRequest;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.ServiceWorkerClient;
import android.webkit.ServiceWorkerController;
import android.webkit.SslErrorHandler;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONObject;

import java.io.File;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Pattern;

import cd.congo.net.CongoNet;

/**
 * Coquille de CongoChat : un WebView plein écran sur https://congochat.congo.cd/ et rien d'autre à l'écran.
 * L'interface est entièrement web ; le natif apporte ce qu'une page ne peut pas faire seule
 * (notifications en arrière-plan, partage depuis d'autres applications, téléchargements, appels en arrière-plan).
 *
 * Web → natif : window.CongoChatNative (voir Bridge).
 * Natif → web : uniquement par le fragment de l'adresse (#t=<discussion>, #call=<appel>[&accept=1], #share)
 *               et window.CongoChat.back() pour le bouton Retour.
 */
public class MainActivity extends Activity {
    private static final int REQ_NOTIFICATIONS = 1;
    private static final int REQ_WEB_MEDIA = 2;
    private static final int REQ_CHOOSER_CAMERA = 3;
    private static final int REQ_FILE = 10;

    /** Fragments qu'une notification peut demander. Rien d'autre n'est transmis à la page. */
    private static final Pattern FRAGMENT = Pattern.compile("t=[A-Za-z0-9_.:-]{1,80}|call=[A-Za-z0-9_.:-]{1,80}(&accept=1)?");

    private static volatile MainActivity instance;
    /** Activité à l'écran (entre onStart et onStop). */
    private static volatile boolean foreground;
    /** Interface CongoChat chargée, sans erreur : elle peut recevoir un fragment et sonner elle-même. */
    private static volatile boolean pageReady;

    /**
     * Adresse de la page principale affichée, tenue à jour sur le fil principal et lue par le pont
     * JavaScript (autre fil) pour refuser tout appel venu d'une page qui n'est pas CongoChat.
     */
    volatile String pageUrl = "";

    private final Handler handler = new Handler(Looper.getMainLooper());
    private FrameLayout root;
    private WebView web;

    // Écran natif posé sur le WebView : attente au démarrage, ou « connexion impossible ».
    private FrameLayout cover;
    private ProgressBar spinner;
    private ScrollView errorScroll;
    private LinearLayout errorBox;
    private TextView errorTitle;
    private TextView errorText;
    private TextView errorDetail;
    private Button retryButton;
    private Button serverButton;

    private boolean failed;
    /** Les pages passent par le relais CongoNet (réglé une fois, avant la première page). */
    private boolean routed;
    private final CongoNet.Listener congoNetListener = this::onCongoNetState;
    private String retryUrl = Api.BASE + "/";
    private ConnectivityManager.NetworkCallback networkCallback;

    // Couleur des barres demandée par l'interface (setTheme).
    private boolean hasWebTheme;
    private boolean webDark;
    private int webColor;

    // Vidéo plein écran.
    private View customView;
    private WebChromeClient.CustomViewCallback customCallback;

    // Sélecteur de fichiers.
    private ValueCallback<Uri[]> fileCallback;
    private WebChromeClient.FileChooserParams fileParams;
    private Uri photoUri;
    private Uri videoUri;
    private boolean cameraAsked;

    // Demande micro/caméra de la page en attente de la permission Android.
    private PermissionRequest mediaRequest;

    private int backTicket;
    private final Runnable unlockIfIdle = () -> {
        if (!CallService.active) {
            lockScreen(false);
        }
    };

    /** Vrai si l'interface web est à l'écran et en état de marche. */
    static boolean interfaceVisible() {
        return foreground && pageReady;
    }

    /** Un appel a cessé de sonner : sauf appel décroché entre-temps, l'écran verrouillé reprend ses droits. */
    static void ringingStopped() {
        MainActivity activity = instance;
        if (activity != null) {
            activity.handler.postDelayed(activity.unlockIfIdle, 15000);
        }
    }

    // ------------------------------------------------------------------ cycle de vie

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        instance = this;
        Notices.channels(this);
        LocalFiles.purgeCaptures(this);
        buildScreen();
        setupWindow();
        setupWebView();
        showCover(false);
        if (Build.VERSION.SDK_INT >= 33) {
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT, this::back);
        }

        // Activité recréée par le système : l'intent d'origine a déjà été traité.
        String fragment = state == null ? fragmentOf(getIntent()) : "";
        CongoNet.get(this).addListener(congoNetListener);
        load(Api.BASE + "/" + (fragment.isEmpty() ? "" : "#" + fragment));
        askNotifications();
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        String fragment = fragmentOf(intent);
        if (!fragment.isEmpty()) {
            navigate(fragment);
        }
    }

    @Override
    protected void onStart() {
        super.onStart();
        foreground = true;
        SyncService.start(this);
        SyncService.interfaceVisible(this);
        if (failed) {
            retry();
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        web.onResume();
    }

    @Override
    protected void onPause() {
        // Pendant un appel, la page doit continuer à tourner en arrière-plan.
        if (!CallService.active) {
            web.onPause();
        }
        CookieManager.getInstance().flush();
        super.onPause();
    }

    @Override
    protected void onStop() {
        foreground = false;
        super.onStop();
    }

    @Override
    protected void onDestroy() {
        if (instance == this) {
            instance = null;
            pageReady = false;
            foreground = false;
        }
        CongoNet.get(this).removeListener(congoNetListener);
        handler.removeCallbacksAndMessages(null);
        watchNetwork(false);
        if (fileCallback != null) {
            fileCallback.onReceiveValue(null);
            fileCallback = null;
        }
        if (mediaRequest != null) {
            mediaRequest.deny();
            mediaRequest = null;
        }
        // Sans page, plus d'appel ni de discussion affichée.
        CallService.stop(this);
        SyncService.activeThread = "";
        pageUrl = "";
        root.removeView(web);
        web.removeJavascriptInterface(Bridge.NAME);
        web.destroy();
        super.onDestroy();
    }

    @Override
    public void onConfigurationChanged(Configuration config) {
        super.onConfigurationChanged(config);
        // Thème clair/sombre du système changé sans recréer l'activité : l'écran natif suit.
        styleNative();
        refreshBars();
    }

    // ------------------------------------------------------------------ intents

    /**
     * Fragment à ouvrir pour cet intent : « share » pour un partage, « t=… » ou « call=… » pour une notification,
     * « » sinon. Les extras ne sont crus que s'ils portent le secret de l'installation (voir Api.intentKey).
     */
    private String fragmentOf(Intent intent) {
        if (intent == null || (intent.getFlags() & Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY) != 0) {
            return "";
        }
        String action = intent.getAction();
        if (Intent.ACTION_SEND.equals(action) || Intent.ACTION_SEND_MULTIPLE.equals(action)) {
            if (Shares.accept(this, intent)) {
                return "share";
            }
            Toast.makeText(this, R.string.partage_illisible, Toast.LENGTH_LONG).show();
            return "";
        }
        if (!Notices.ACTION_OPEN.equals(action)) {
            return "";
        }
        String key = intent.getStringExtra(Notices.EXTRA_KEY);
        String fragment = intent.getStringExtra(Notices.EXTRA_FRAGMENT);
        if (key == null || fragment == null || !key.equals(Api.intentKey(this)) || !FRAGMENT.matcher(fragment).matches()) {
            return "";
        }
        if (fragment.startsWith("call=")) {
            // Appel entrant : l'écran d'appel passe au-dessus de l'écran verrouillé, le temps de l'appel seulement.
            String call = fragment.substring(5).replace("&accept=1", "");
            Notices.cancelCall(this, call);
            lockScreen(true);
            handler.removeCallbacks(unlockIfIdle);
            handler.postDelayed(unlockIfIdle, 75000);
        }
        return fragment;
    }

    /** Transmet un fragment à l'interface : par JavaScript si elle est chargée, sinon en la (re)chargeant. */
    private void navigate(String fragment) {
        if (!failed && pageReady && Api.isAppUrl(pageUrl)) {
            web.evaluateJavascript("location.hash=" + JSONObject.quote(fragment), null);
        } else {
            load(Api.BASE + "/#" + fragment);
        }
    }

    private void lockScreen(boolean show) {
        setShowWhenLocked(show);
        setTurnScreenOn(show);
    }

    /** Appelé par le pont (callState) sur le fil principal. */
    void callChanged(boolean active, boolean video) {
        if (active && video) {
            getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        } else {
            getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        }
        if (!active) {
            handler.removeCallbacks(unlockIfIdle);
            lockScreen(false);
        }
    }

    // ------------------------------------------------------------------ écran

    private int dp(float value) {
        return Math.round(TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, value, getResources().getDisplayMetrics()));
    }

    private boolean night() {
        return (getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES;
    }

    private void buildScreen() {
        root = new FrameLayout(this);
        web = new WebView(this);
        root.addView(web, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        cover = new FrameLayout(this);
        cover.setClickable(true);  // rien ne traverse vers la page cachée dessous
        cover.setFocusable(true);

        spinner = new ProgressBar(this);
        spinner.setIndeterminate(true);
        cover.addView(spinner, new FrameLayout.LayoutParams(dp(40), dp(40), Gravity.CENTER));

        errorBox = new LinearLayout(this);
        errorBox.setOrientation(LinearLayout.VERTICAL);
        errorBox.setGravity(Gravity.CENTER);
        errorBox.setPadding(dp(32), dp(24), dp(32), dp(24));

        ImageView icon = new ImageView(this);
        icon.setImageResource(R.drawable.ic_logo);
        errorBox.addView(icon, new LinearLayout.LayoutParams(dp(88), dp(88)));

        errorTitle = new TextView(this);
        errorTitle.setText(R.string.erreur_titre);
        errorTitle.setTextSize(TypedValue.COMPLEX_UNIT_SP, 20);
        errorTitle.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        errorTitle.setGravity(Gravity.CENTER);
        LinearLayout.LayoutParams titleParams = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        titleParams.topMargin = dp(20);
        errorBox.addView(errorTitle, titleParams);

        errorText = new TextView(this);
        errorText.setText(R.string.erreur_texte);
        errorText.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        errorText.setGravity(Gravity.CENTER);
        errorText.setLineSpacing(dp(3), 1f);
        LinearLayout.LayoutParams textParams = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        textParams.topMargin = dp(10);
        errorBox.addView(errorText, textParams);

        retryButton = new Button(this);
        retryButton.setText(R.string.reessayer);
        retryButton.setAllCaps(false);
        retryButton.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
        retryButton.setTextColor(Color.WHITE);
        retryButton.setBackgroundResource(R.drawable.bouton);
        retryButton.setStateListAnimator(null);
        retryButton.setMinHeight(dp(48));
        retryButton.setMinimumHeight(dp(48));
        retryButton.setPadding(dp(36), 0, dp(36), 0);
        retryButton.setOnClickListener(v -> retry());
        LinearLayout.LayoutParams buttonParams = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        buttonParams.topMargin = dp(28);
        errorBox.addView(retryButton, buttonParams);

        errorDetail = new TextView(this);
        errorDetail.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        errorDetail.setGravity(Gravity.CENTER);
        LinearLayout.LayoutParams detailParams = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        detailParams.topMargin = dp(18);
        errorBox.addView(errorDetail, detailParams);

        // Dernier recours si la recherche automatique échoue (Wi-Fi qui isole les appareils, par exemple).
        serverButton = new Button(this);
        serverButton.setText(R.string.adresse_bouton);
        serverButton.setAllCaps(false);
        serverButton.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        serverButton.setBackgroundColor(Color.TRANSPARENT);
        serverButton.setStateListAnimator(null);
        serverButton.setMinHeight(dp(48));
        serverButton.setMinimumHeight(dp(48));
        serverButton.setOnClickListener(v -> askServer());
        LinearLayout.LayoutParams serverParams = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        serverParams.topMargin = dp(6);
        errorBox.addView(serverButton, serverParams);

        // Défilant : sur un petit écran couché, le bouton doit rester atteignable.
        errorScroll = new ScrollView(this);
        errorScroll.setFillViewport(true);
        errorScroll.addView(errorBox, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        cover.addView(errorScroll, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        root.addView(cover, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        styleNative();
        setContentView(root);
    }

    /** Couleurs de l'écran natif, relues à chaque changement de thème du système. */
    private void styleNative() {
        int background = getColor(R.color.fond);
        getWindow().setBackgroundDrawable(new ColorDrawable(background));
        cover.setBackgroundColor(background);
        web.setBackgroundColor(background);  // pas d'éclair blanc avant le premier affichage de la page
        spinner.setIndeterminateTintList(ColorStateList.valueOf(getColor(R.color.accent)));
        errorTitle.setTextColor(getColor(R.color.texte));
        errorText.setTextColor(getColor(R.color.texte_secondaire));
        errorDetail.setTextColor(getColor(R.color.texte_discret));
        serverButton.setTextColor(getColor(R.color.accent));
    }

    private void setupWindow() {
        Window window = getWindow();
        if (Build.VERSION.SDK_INT >= 30) {
            // Bord à bord (imposé à partir d'Android 15) : les barres sont transparentes et laissent voir le fond
            // de `root`, que l'on peint de la couleur voulue. Les marges reprennent barres, encoche et clavier.
            window.setDecorFitsSystemWindows(false);
            window.setStatusBarColor(Color.TRANSPARENT);
            window.setNavigationBarColor(Color.TRANSPARENT);
            window.setNavigationBarContrastEnforced(false);
            window.setStatusBarContrastEnforced(false);
            root.setOnApplyWindowInsetsListener((view, insets) -> {
                if (customView != null) {
                    view.setPadding(0, 0, 0, 0);
                } else {
                    Insets bars = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                    view.setPadding(bars.left, bars.top, bars.right, bars.bottom);
                }
                return WindowInsets.CONSUMED;
            });
        }
        refreshBars();
    }

    /** Barres système : couleur de l'interface si elle est affichée et l'a indiquée, sinon fond de l'application. */
    private void refreshBars() {
        boolean themed = hasWebTheme && cover.getVisibility() != View.VISIBLE && Api.isAppUrl(pageUrl);
        boolean dark = themed ? webDark : night();
        int color = themed ? webColor : getColor(R.color.fond);
        Window window = getWindow();
        root.setBackgroundColor(color);
        if (Build.VERSION.SDK_INT >= 30) {
            WindowInsetsController controller = window.getInsetsController();
            if (controller != null) {
                int light = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS | WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS;
                controller.setSystemBarsAppearance(dark ? 0 : light, light);
            }
        } else {
            window.setStatusBarColor(color);
            window.setNavigationBarColor(color);
            View decor = window.getDecorView();
            int flags = decor.getSystemUiVisibility();
            int light = View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR;
            decor.setSystemUiVisibility(dark ? flags & ~light : flags | light);
        }
    }

    /** Appelé par le pont (setTheme) sur le fil principal. */
    void webTheme(boolean dark, int color) {
        hasWebTheme = true;
        webDark = dark;
        webColor = color;
        refreshBars();
    }

    /** Écran natif par-dessus la page : attente (error=false) ou « connexion impossible » (error=true). */
    private void showCover(boolean error) {
        cover.setVisibility(View.VISIBLE);
        spinner.setVisibility(error ? View.GONE : View.VISIBLE);
        errorScroll.setVisibility(error ? View.VISIBLE : View.GONE);
        web.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
        refreshBars();
    }

    private void showWeb() {
        if (cover.getVisibility() != View.VISIBLE) {
            return;
        }
        cover.setVisibility(View.GONE);
        web.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_AUTO);
        web.requestFocus();
        refreshBars();
    }

    // ------------------------------------------------------------------ chargement et erreurs

    private void load(String url) {
        failed = false;
        retryUrl = url;
        watchNetwork(false);
        showCover(false);
        if (routed) {
            web.loadUrl(url);
        } else {
            // Première page : les pages passent d'abord par le relais CongoNet, qui trouve le serveur.
            CongoNet.get(this).routeWebViews(() -> {
                routed = true;
                if (!failed) {
                    web.loadUrl(retryUrl);
                }
            });
        }
    }

    private void retry() {
        CongoNet.get(this).retry();
        load(retryUrl);
    }

    /** Adresse du serveur saisie à la main (celle qu'affiche « ./congo info ») ; vide : retour à la recherche automatique. */
    private void askServer() {
        CongoNet net = CongoNet.get(this);
        EditText input = new EditText(this);
        input.setSingleLine(true);
        input.setKeyListener(android.text.method.DigitsKeyListener.getInstance("0123456789.:"));
        input.setHint(R.string.adresse_exemple);
        input.setText(net.manualServer());
        FrameLayout box = new FrameLayout(this);
        box.setPadding(dp(22), dp(4), dp(22), 0);
        box.addView(input);
        new AlertDialog.Builder(this)
                .setTitle(R.string.adresse_titre)
                .setMessage(R.string.adresse_texte)
                .setView(box)
                .setNegativeButton(R.string.adresse_annuler, null)
                .setPositiveButton(R.string.adresse_valider, (dialog, which) -> {
                    String value = input.getText().toString().trim();
                    if (!value.isEmpty() && !value.matches("[0-9]{1,3}(\\.[0-9]{1,3}){3}(:[0-9]{1,5})?")) {
                        Toast.makeText(this, R.string.adresse_invalide, Toast.LENGTH_LONG).show();
                        return;
                    }
                    errorDetail.setText(R.string.erreur_recherche);
                    net.setManualServer(value);  // relance la recherche ; la page se recharge dès que le serveur répond
                })
                .show();
    }

    /** Serveur retrouvé pendant l'écran d'erreur : la page se recharge toute seule. */
    private void onCongoNetState(CongoNet.State state) {
        if (!failed) {
            return;
        }
        if (state == CongoNet.State.CONNECTED && foreground) {
            load(retryUrl);
        } else {
            errorDetail.setText(state == CongoNet.State.SEARCHING ? R.string.erreur_recherche : R.string.erreur_introuvable);
        }
    }

    /** Serveur injoignable : écran natif à la place de la page d'erreur du WebView. */
    private void fail(Uri url, String detail) {
        if (failed) {
            return;
        }
        failed = true;
        pageReady = false;
        boolean internal = Api.isHost(url, Api.HOST) || Api.isHost(url, Api.ACCOUNT_HOST);
        retryUrl = internal ? url.toString() : Api.BASE + "/";
        CongoNet.State network = CongoNet.get(this).state();
        errorDetail.setText(network == CongoNet.State.CONNECTED ? (detail == null ? "" : detail)
                : getString(network == CongoNet.State.SEARCHING ? R.string.erreur_recherche : R.string.erreur_introuvable));
        Log.w(Notices.TAG, "Page injoignable : " + (url == null ? "" : url.getHost()) + " — " + detail);
        showCover(true);
        watchNetwork(true);
    }

    /** Pendant l'écran d'erreur : nouvel essai dès qu'un autre réseau (le Wi-Fi CongoNet) devient disponible. */
    private void watchNetwork(boolean on) {
        ConnectivityManager manager = getSystemService(ConnectivityManager.class);
        if (networkCallback != null) {
            try {
                manager.unregisterNetworkCallback(networkCallback);
            } catch (RuntimeException ignored) {
                // Déjà retiré.
            }
            networkCallback = null;
        }
        if (!on) {
            return;
        }
        final Network before = manager.getActiveNetwork();
        networkCallback = new ConnectivityManager.NetworkCallback() {
            @Override
            public void onAvailable(Network network) {
                if (network.equals(before)) {
                    return;  // réseau déjà là au moment de l'échec : réessayer aussitôt ne changerait rien
                }
                handler.postDelayed(() -> {
                    if (failed && foreground) {
                        retry();
                    }
                }, 800);
            }
        };
        try {
            manager.registerDefaultNetworkCallback(networkCallback);
        } catch (RuntimeException e) {
            networkCallback = null;
        }
    }

    /** Tient `pageUrl` à jour à chaque page validée. La page n'est dite « CongoChat » que si tout concorde. */
    private void committed(WebView view, String url) {
        String visible = view.getUrl();
        if (Api.isAppUrl(url) && Api.isAppUrl(visible)) {
            pageUrl = visible;
        } else if (Api.isAppUrl(visible)) {
            pageUrl = url == null ? "" : url;
        } else {
            pageUrl = visible == null ? "" : visible;
        }
        pageReady = !failed && Api.isAppUrl(pageUrl);
    }

    private boolean internal(Uri uri) {
        return Api.isHost(uri, Api.HOST) || Api.isHost(uri, Api.ACCOUNT_HOST);
    }

    private void openExternal(Uri uri) {
        String scheme = uri.getScheme() == null ? "" : uri.getScheme().toLowerCase(Locale.ROOT);
        if (!scheme.equals("https") && !scheme.equals("http") && !scheme.equals("mailto") && !scheme.equals("tel") && !scheme.equals("sms")) {
            return;
        }
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, uri).addCategory(Intent.CATEGORY_BROWSABLE).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        } catch (ActivityNotFoundException | SecurityException e) {
            Toast.makeText(this, R.string.lien_sans_application, Toast.LENGTH_SHORT).show();
        }
    }

    private WebResourceResponse intercept(WebResourceRequest request) {
        Uri url = request.getUrl();
        if (Api.isHost(url, Api.HOST) && url.getPath() != null && url.getPath().startsWith(Shares.PREFIX)) {
            return Shares.serve(getApplicationContext(), url, request.getMethod());
        }
        return null;
    }

    private void setupWebView() {
        boolean debuggable = (getApplicationInfo().flags & ApplicationInfo.FLAG_DEBUGGABLE) != 0;
        WebView.setWebContentsDebuggingEnabled(debuggable);

        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setMediaPlaybackRequiresUserGesture(false);
        settings.setSupportZoom(false);
        settings.setBuiltInZoomControls(false);
        settings.setDisplayZoomControls(false);
        settings.setSupportMultipleWindows(false);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setGeolocationEnabled(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setUserAgentString(settings.getUserAgentString() + " CongoChatAndroid/" + Api.version(this));

        CookieManager cookies = CookieManager.getInstance();
        cookies.setAcceptCookie(true);
        cookies.setAcceptThirdPartyCookies(web, false);

        web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        web.addJavascriptInterface(new Bridge(this), Bridge.NAME);

        // Un service worker de l'interface doit lui aussi trouver les fichiers partagés.
        ServiceWorkerController.getInstance().setServiceWorkerClient(new ServiceWorkerClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebResourceRequest request) {
                return intercept(request);
            }
        });

        web.setDownloadListener((url, userAgent, disposition, mime, length) -> {
            Uri uri = Uri.parse(url);
            if (Api.isHost(uri, Api.HOST) && Api.isAppUrl(pageUrl)) {
                String path = uri.getEncodedPath() + (uri.getEncodedQuery() == null ? "" : "?" + uri.getEncodedQuery());
                Downloads.start(this, path, android.webkit.URLUtil.guessFileName(url, disposition, mime), mime);
            } else if ("https".equalsIgnoreCase(uri.getScheme()) || "http".equalsIgnoreCase(uri.getScheme())) {
                openExternal(uri);
            } else {
                Toast.makeText(this, R.string.telechargement_non_pris_en_charge, Toast.LENGTH_SHORT).show();
            }
        });

        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri uri = request.getUrl();
                if (internal(uri)) {
                    return false;  // CongoChat et Compte Congolais (connexion) restent dans l'application
                }
                if (request.isForMainFrame()) {
                    openExternal(uri);  // tout autre lien : navigateur du téléphone
                }
                return true;
            }

            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                return intercept(request);
            }

            @Override
            public void onPageStarted(WebView view, String url, Bitmap favicon) {
                if (!Api.isAppUrl(url)) {
                    // On quitte CongoChat : le pont se ferme tout de suite, sans attendre la nouvelle page.
                    pageUrl = url == null ? "" : url;
                    pageReady = false;
                    hasWebTheme = false;
                    refreshBars();
                }
                // Nouveau document : l'ancien emporte avec lui son appel et sa discussion affichée.
                SyncService.activeThread = "";
                if (CallService.active) {
                    CallService.stop(MainActivity.this);
                    callChanged(false, false);
                }
            }

            @Override
            public void doUpdateVisitedHistory(WebView view, String url, boolean isReload) {
                committed(view, url);
            }

            @Override
            public void onPageCommitVisible(WebView view, String url) {
                if (!failed) {
                    showWeb();
                }
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                committed(view, url);
                if (!failed) {
                    Log.i(Notices.TAG, "Page chargée : " + Uri.parse(pageUrl).getHost() + Uri.parse(pageUrl).getPath());
                    showWeb();
                    if (pageReady && foreground) {
                        SyncService.interfaceVisible(MainActivity.this);
                    }
                }
                CookieManager.getInstance().flush();
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame()) {
                    fail(request.getUrl(), String.valueOf(error.getDescription()));
                }
            }

            @Override
            public void onReceivedHttpError(WebView view, WebResourceRequest request, WebResourceResponse response) {
                if (request.isForMainFrame() && response.getStatusCode() >= 500) {
                    fail(request.getUrl(), "HTTP " + response.getStatusCode());
                }
            }

            @Override
            public void onReceivedSslError(WebView view, SslErrorHandler handler, SslError error) {
                handler.cancel();  // jamais de certificat accepté à l'aveugle
                Uri url = Uri.parse(error.getUrl() == null ? "" : error.getUrl());
                Log.w(Notices.TAG, "Certificat refusé pour " + url.getHost() + " : " + error.getPrimaryError());
                if (!pageReady || cover.getVisibility() == View.VISIBLE) {
                    fail(url, getString(R.string.erreur_certificat));
                }
            }

            @Override
            public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
                // Le moteur de rendu s'est arrêté (mémoire…) : on repart d'une activité neuve plutôt que de planter.
                Log.w(Notices.TAG, "Moteur de rendu arrêté ; redémarrage de l'interface");
                handler.post(MainActivity.this::recreate);
                return true;
            }
        });

        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onShowCustomView(View view, CustomViewCallback callback) {
                if (customView != null) {
                    callback.onCustomViewHidden();
                    return;
                }
                customView = view;
                customCallback = callback;
                view.setBackgroundColor(Color.BLACK);
                root.addView(view, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
                fullscreen(true);
            }

            @Override
            public void onHideCustomView() {
                hideCustomView();
            }

            @Override
            public Bitmap getDefaultVideoPoster() {
                // Remplace l'icône grise par défaut des vidéos sans image d'attente.
                return Bitmap.createBitmap(1, 1, Bitmap.Config.ARGB_8888);
            }

            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
                if (fileCallback != null) {
                    fileCallback.onReceiveValue(null);
                }
                fileCallback = callback;
                fileParams = params;
                boolean camera = wantsCamera(params) && getPackageManager().hasSystemFeature(PackageManager.FEATURE_CAMERA_ANY);
                // La caméra étant déclarée dans le manifeste, Android exige la permission avant de lancer l'appareil photo.
                if (camera && checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED
                        && (!cameraAsked || params.isCaptureEnabled())) {
                    cameraAsked = true;
                    requestPermissions(new String[]{Manifest.permission.CAMERA}, REQ_CHOOSER_CAMERA);
                    return true;
                }
                openChooser();
                return true;
            }

            @Override
            public void onPermissionRequest(PermissionRequest request) {
                mediaPermission(request);
            }

            @Override
            public void onPermissionRequestCanceled(PermissionRequest request) {
                if (mediaRequest == request) {
                    mediaRequest = null;
                }
            }

            @Override
            public void onGeolocationPermissionsShowPrompt(String origin, GeolocationPermissions.Callback callback) {
                callback.invoke(origin, false, false);
            }
        });
    }

    // ------------------------------------------------------------------ bouton Retour

    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        back();
    }

    /** Retour : d'abord la vidéo plein écran, puis l'interface (CongoChat.back()), sinon l'application passe derrière. */
    private void back() {
        if (customView != null) {
            hideCustomView();
            return;
        }
        if (failed || cover.getVisibility() == View.VISIBLE) {
            moveTaskToBack(true);
            return;
        }
        if (!Api.isAppUrl(pageUrl)) {
            // Pages de connexion Compte Congolais : retour d'historique classique.
            if (web.canGoBack()) {
                web.goBack();
            } else {
                moveTaskToBack(true);
            }
            return;
        }
        final int ticket = ++backTicket;
        final boolean[] answered = {false};
        web.evaluateJavascript("window.CongoChat&&window.CongoChat.back()", result -> {
            if (answered[0] || ticket != backTicket) {
                return;
            }
            answered[0] = true;
            if (!"true".equals(result)) {
                moveTaskToBack(true);
            }
        });
        // Page bloquée : le bouton Retour doit quand même répondre.
        handler.postDelayed(() -> {
            if (!answered[0] && ticket == backTicket) {
                answered[0] = true;
                moveTaskToBack(true);
            }
        }, 1500);
    }

    // ------------------------------------------------------------------ vidéo plein écran

    private void fullscreen(boolean on) {
        Window window = getWindow();
        if (Build.VERSION.SDK_INT >= 30) {
            WindowInsetsController controller = window.getInsetsController();
            if (controller != null) {
                if (on) {
                    controller.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
                    controller.hide(WindowInsets.Type.systemBars());
                } else {
                    controller.show(WindowInsets.Type.systemBars());
                }
            }
            root.requestApplyInsets();
        } else {
            View decor = window.getDecorView();
            int hidden = View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY;
            int flags = decor.getSystemUiVisibility();
            decor.setSystemUiVisibility(on ? flags | hidden : flags & ~hidden);
        }
        if (on) {
            window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        } else if (!CallService.active) {
            window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        }
    }

    private void hideCustomView() {
        if (customView == null) {
            return;
        }
        root.removeView(customView);
        customView = null;
        fullscreen(false);
        WebChromeClient.CustomViewCallback callback = customCallback;
        customCallback = null;
        if (callback != null) {
            callback.onCustomViewHidden();
        }
        refreshBars();
    }

    // ------------------------------------------------------------------ sélecteur de fichiers

    /** Types acceptés par le champ de fichier, en types MIME (« .pdf » devient « application/pdf »). */
    private static String[] acceptedTypes(WebChromeClient.FileChooserParams params) {
        Set<String> types = new LinkedHashSet<>();
        String[] raw = params.getAcceptTypes();
        for (int i = 0; raw != null && i < raw.length; i++) {
            for (String part : raw[i] == null ? new String[0] : raw[i].split(",")) {
                String value = part.trim().toLowerCase(Locale.ROOT);
                if (value.startsWith(".")) {
                    value = MimeTypeMap.getSingleton().getMimeTypeFromExtension(value.substring(1));
                }
                if (value != null && value.indexOf('/') > 0) {
                    types.add(value);
                }
            }
        }
        return types.toArray(new String[0]);
    }

    private static boolean accepts(String[] types, String family) {
        if (types.length == 0) {
            return true;
        }
        for (String type : types) {
            if (type.equals("*/*") || type.startsWith(family + "/")) {
                return true;
            }
        }
        return false;
    }

    private static boolean wantsCamera(WebChromeClient.FileChooserParams params) {
        String[] types = acceptedTypes(params);
        return accepts(types, "image") || accepts(types, "video");
    }

    private Intent captureIntent(String action, Uri output) {
        Intent intent = new Intent(action);
        intent.putExtra(MediaStore.EXTRA_OUTPUT, output);
        // L'appareil photo écrit dans notre fichier grâce à cette autorisation ponctuelle.
        intent.setClipData(ClipData.newRawUri("", output));
        intent.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
        return intent;
    }

    /** Ouvre le choix de fichiers : documents du téléphone, et appareil photo (photo, vidéo) quand le champ l'accepte. */
    private void openChooser() {
        WebChromeClient.FileChooserParams params = fileParams;
        if (fileCallback == null || params == null) {
            return;
        }
        String[] types = acceptedTypes(params);
        photoUri = null;
        videoUri = null;
        List<Intent> captures = new ArrayList<>();
        boolean camera = getPackageManager().hasSystemFeature(PackageManager.FEATURE_CAMERA_ANY)
                && checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED;
        if (camera) {
            try {
                if (accepts(types, "image")) {
                    photoUri = LocalFiles.newCapture(this, "jpg");
                    captures.add(captureIntent(MediaStore.ACTION_IMAGE_CAPTURE, photoUri));
                }
                if (accepts(types, "video")) {
                    videoUri = LocalFiles.newCapture(this, "mp4");
                    captures.add(captureIntent(MediaStore.ACTION_VIDEO_CAPTURE, videoUri));
                }
            } catch (Exception e) {
                Log.w(Notices.TAG, "Capture indisponible : " + e);
            }
        }

        Intent launch;
        if (params.isCaptureEnabled() && !captures.isEmpty()) {
            launch = captures.get(0);  // <input capture> : directement l'appareil photo
        } else {
            Intent pick = new Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE);
            pick.setType(types.length == 1 ? types[0] : "*/*");
            if (types.length > 1) {
                pick.putExtra(Intent.EXTRA_MIME_TYPES, types);
            }
            if (params.getMode() == WebChromeClient.FileChooserParams.MODE_OPEN_MULTIPLE) {
                pick.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
            }
            CharSequence title = params.getTitle() != null ? params.getTitle() : getString(R.string.choisir_fichier);
            launch = Intent.createChooser(pick, title);
            launch.putExtra(Intent.EXTRA_INITIAL_INTENTS, captures.toArray(new Parcelable[0]));
        }
        try {
            startActivityForResult(launch, REQ_FILE);
        } catch (ActivityNotFoundException | SecurityException e) {
            Toast.makeText(this, R.string.fichiers_indisponibles, Toast.LENGTH_SHORT).show();
            chooserDone(null);
        }
    }

    /** Rend sa réponse au champ de fichier. Toujours appelé, même sans choix : sinon le champ reste bloqué. */
    private void chooserDone(Uri[] result) {
        ValueCallback<Uri[]> callback = fileCallback;
        fileCallback = null;
        fileParams = null;
        // Les fichiers de capture restés vides (photo annulée) sont retirés.
        for (Uri capture : new Uri[]{photoUri, videoUri}) {
            File file = LocalFiles.file(this, capture);
            if (file != null && file.length() == 0) {
                file.delete();
            }
        }
        photoUri = null;
        videoUri = null;
        if (callback != null) {
            callback.onReceiveValue(result == null || result.length == 0 ? null : result);
        }
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request != REQ_FILE) {
            return;
        }
        List<Uri> chosen = new ArrayList<>();
        if (result == RESULT_OK) {
            // Une photo ou une vidéo vient d'être prise : son fichier n'est plus vide.
            for (Uri capture : new Uri[]{photoUri, videoUri}) {
                File file = LocalFiles.file(this, capture);
                if (file != null && file.length() > 0) {
                    chosen.add(capture);
                }
            }
            if (chosen.isEmpty() && data != null) {
                ClipData clip = data.getClipData();
                for (int i = 0; clip != null && i < clip.getItemCount(); i++) {
                    if (clip.getItemAt(i).getUri() != null) {
                        chosen.add(clip.getItemAt(i).getUri());
                    }
                }
                if (chosen.isEmpty() && data.getData() != null) {
                    chosen.add(data.getData());
                }
            }
        }
        chooserDone(chosen.toArray(new Uri[0]));
    }

    // ------------------------------------------------------------------ permissions

    /** Notifications (Android 13+) : demandées une fois, au premier lancement. */
    private void askNotifications() {
        if (Build.VERSION.SDK_INT < 33 || checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED) {
            return;
        }
        android.content.SharedPreferences prefs = getSharedPreferences("local", Context.MODE_PRIVATE);
        if (prefs.getBoolean("notifications_demandees", false)) {
            return;
        }
        prefs.edit().putBoolean("notifications_demandees", true).apply();
        requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, REQ_NOTIFICATIONS);
    }

    /** Micro et caméra pour la page : uniquement pour https://congochat.congo.cd, après la permission Android. */
    private void mediaPermission(PermissionRequest request) {
        if (!Api.isHost(request.getOrigin(), Api.HOST)) {
            request.deny();
            return;
        }
        List<String> missing = new ArrayList<>();
        boolean known = false;
        for (String resource : request.getResources()) {
            String permission = androidPermission(resource);
            if (permission == null) {
                continue;
            }
            known = true;
            if (checkSelfPermission(permission) != PackageManager.PERMISSION_GRANTED && !missing.contains(permission)) {
                missing.add(permission);
            }
        }
        if (!known) {
            request.deny();
            return;
        }
        if (missing.isEmpty()) {
            answerMedia(request);
            return;
        }
        if (mediaRequest != null) {
            mediaRequest.deny();
        }
        mediaRequest = request;
        requestPermissions(missing.toArray(new String[0]), REQ_WEB_MEDIA);
    }

    private static String androidPermission(String resource) {
        if (PermissionRequest.RESOURCE_AUDIO_CAPTURE.equals(resource)) {
            return Manifest.permission.RECORD_AUDIO;
        }
        if (PermissionRequest.RESOURCE_VIDEO_CAPTURE.equals(resource)) {
            return Manifest.permission.CAMERA;
        }
        return null;  // MIDI, contenus protégés… : jamais accordés
    }

    /** Accorde à la page ce qu'Android autorise réellement ; refuse si rien ne l'est. */
    private void answerMedia(PermissionRequest request) {
        List<String> granted = new ArrayList<>();
        for (String resource : request.getResources()) {
            String permission = androidPermission(resource);
            if (permission != null && checkSelfPermission(permission) == PackageManager.PERMISSION_GRANTED) {
                granted.add(resource);
            }
        }
        if (granted.isEmpty()) {
            request.deny();
        } else {
            request.grant(granted.toArray(new String[0]));
        }
    }

    @Override
    public void onRequestPermissionsResult(int request, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(request, permissions, results);
        // L'état réel est relu (checkSelfPermission) : le tableau de résultats peut être vide si la demande a été interrompue.
        if (request == REQ_WEB_MEDIA) {
            PermissionRequest pending = mediaRequest;
            mediaRequest = null;
            if (pending != null) {
                answerMedia(pending);
            }
        } else if (request == REQ_CHOOSER_CAMERA) {
            openChooser();
        } else if (request == Phone.REQ_SIMS) {
            emit("sims", Phone.sims(getApplicationContext()));
        } else if (request == Phone.REQ_CONTACTS) {
            Phone.syncContacts(getApplicationContext());
        }
    }

    /** Remet un résultat natif à l'interface : window.CongoChat.native(nom, données). Rien si la page n'est pas CongoChat. */
    static void emit(String name, JSONObject data) {
        Phone.later(() -> {
            MainActivity activity = instance;
            if (activity == null || activity.web == null || !Api.isAppUrl(activity.pageUrl)) {
                return;
            }
            activity.web.evaluateJavascript("window.CongoChat&&window.CongoChat.native&&window.CongoChat.native("
                    + JSONObject.quote(name) + "," + data + ")", null);
        });
    }
}
