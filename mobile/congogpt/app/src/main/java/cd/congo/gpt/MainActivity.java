package cd.congo.gpt;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.Intent;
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
import android.text.method.DigitsKeyListener;
import android.util.Log;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.webkit.CookieManager;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.SslErrorHandler;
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

import cd.congo.net.CongoNet;

/**
 * Congo GPT pour Android : la page https://gpt.congo.cd dans un WebView.
 *
 * L'application trouve seule le serveur CongoNet sur le Wi-Fi (voir cd.congo.net.CongoNet) et ne fait
 * confiance qu'au certificat de l'autorité CongoNet embarquée. Les discussions restent dans le
 * stockage de la page (localStorage), donc sur le téléphone.
 */
public final class MainActivity extends Activity {

    static final String TAG = "CongoGPT";
    static final String HOST = "gpt.congo.cd";
    private static final String HOME = "https://" + HOST + "/";
    private static final int DARK = 0xFF0E141C;
    private static final int LIGHT = 0xFFFFFFFF;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private final CongoNet.Listener networkListener = this::onCongoNetState;

    private FrameLayout root;
    private WebView web;
    private FrameLayout cover;
    private ProgressBar spinner;
    private ScrollView errorScroll;
    private TextView errorTitle;
    private TextView errorText;
    private TextView errorDetail;
    private Button serverButton;

    /** Les pages passent par le relais CongoNet (réglé une fois, avant la première page). */
    private boolean routed;
    private boolean failed;
    private boolean foreground;
    private boolean hasWebTheme;
    private boolean webDark;
    /** Vrai seulement quand la page affichée est celle de Congo GPT : le pont n'obéit qu'à elle. */
    private volatile boolean trusted;
    private ConnectivityManager.NetworkCallback networkCallback;

    // ------------------------------------------------------------------ cycle de vie

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        buildScreen();
        setupWindow();
        setupWebView();
        showCover(false);
        if (Build.VERSION.SDK_INT >= 33) {
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT, this::back);
        }
        CongoNet.get(this).addListener(networkListener);
        load();
    }

    @Override
    protected void onResume() {
        super.onResume();
        foreground = true;
        web.onResume();
        if (failed) {
            retry();
        }
    }

    @Override
    protected void onPause() {
        foreground = false;
        web.onPause();
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        CongoNet.get(this).removeListener(networkListener);
        watchNetwork(false);
        handler.removeCallbacksAndMessages(null);
        root.removeView(web);
        web.destroy();
        super.onDestroy();
    }

    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        back();
    }

    /** Retour : la page ferme d'abord ce qui est ouvert (menu, fenêtre, panneau) ; sinon l'application passe en arrière-plan. */
    private void back() {
        if (cover.getVisibility() == View.VISIBLE || !trusted) {
            moveTaskToBack(true);
            return;
        }
        web.evaluateJavascript("(function(){try{return window.CongoGPTBack?window.CongoGPTBack()===true:false}catch(e){return false}})()", value -> {
            if (!"true".equals(value)) {
                moveTaskToBack(true);  // la discussion affichée reste telle quelle au retour
            }
        });
    }

    boolean trusted() {
        return trusted;
    }

    // ------------------------------------------------------------------ écran

    private int dp(int value) {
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

        LinearLayout errorBox = new LinearLayout(this);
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
        errorBox.addView(errorTitle, below(20));

        errorText = new TextView(this);
        errorText.setText(R.string.erreur_texte);
        errorText.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        errorText.setGravity(Gravity.CENTER);
        errorText.setLineSpacing(dp(3), 1f);
        errorBox.addView(errorText, below(10));

        Button retryButton = new Button(this);
        retryButton.setText(R.string.reessayer);
        retryButton.setAllCaps(false);
        retryButton.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
        retryButton.setTextColor(Color.WHITE);
        retryButton.setBackgroundResource(R.drawable.bouton);
        retryButton.setStateListAnimator(null);
        retryButton.setMinHeight(dp(48));
        retryButton.setMinimumHeight(dp(48));
        retryButton.setPadding(dp(36), 0, dp(36), 0);
        retryButton.setOnClickListener(view -> retry());
        errorBox.addView(retryButton, below(28));

        errorDetail = new TextView(this);
        errorDetail.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        errorDetail.setGravity(Gravity.CENTER);
        errorBox.addView(errorDetail, below(18));

        // Dernier recours si la recherche automatique échoue (Wi-Fi qui isole les appareils, par exemple).
        serverButton = new Button(this);
        serverButton.setText(R.string.adresse_bouton);
        serverButton.setAllCaps(false);
        serverButton.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        serverButton.setBackgroundColor(Color.TRANSPARENT);
        serverButton.setStateListAnimator(null);
        serverButton.setMinHeight(dp(48));
        serverButton.setMinimumHeight(dp(48));
        serverButton.setOnClickListener(view -> askServer());
        errorBox.addView(serverButton, below(6));

        // Défilant : sur un petit écran couché, le bouton doit rester atteignable.
        errorScroll = new ScrollView(this);
        errorScroll.setFillViewport(true);
        errorScroll.addView(errorBox, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        cover.addView(errorScroll, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        root.addView(cover, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        int background = getColor(R.color.fond);
        getWindow().setBackgroundDrawable(new ColorDrawable(background));
        cover.setBackgroundColor(background);
        web.setBackgroundColor(background);  // pas d'éclair blanc avant le premier affichage de la page
        spinner.setIndeterminateTintList(ColorStateList.valueOf(getColor(R.color.accent)));
        errorTitle.setTextColor(getColor(R.color.texte));
        errorText.setTextColor(getColor(R.color.texte_secondaire));
        errorDetail.setTextColor(getColor(R.color.texte_discret));
        serverButton.setTextColor(getColor(R.color.accent));
        setContentView(root);
    }

    private LinearLayout.LayoutParams below(int marginDp) {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        params.topMargin = dp(marginDp);
        return params;
    }

    private void setupWindow() {
        Window window = getWindow();
        if (Build.VERSION.SDK_INT >= 30) {
            // Bord à bord (imposé à partir d'Android 15) : les barres sont transparentes et laissent voir le fond
            // de `root`. Les marges reprennent barres, encoche et clavier.
            window.setDecorFitsSystemWindows(false);
            window.setStatusBarColor(Color.TRANSPARENT);
            window.setNavigationBarColor(Color.TRANSPARENT);
            window.setNavigationBarContrastEnforced(false);
            window.setStatusBarContrastEnforced(false);
            root.setOnApplyWindowInsetsListener((view, insets) -> {
                Insets bars = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                view.setPadding(bars.left, bars.top, bars.right, bars.bottom);
                return WindowInsets.CONSUMED;
            });
        }
        refreshBars();
    }

    /** Barres système : teinte de la page si elle est affichée et l'a indiquée, sinon fond de l'application. */
    @SuppressWarnings("deprecation")
    private void refreshBars() {
        boolean themed = hasWebTheme && cover.getVisibility() != View.VISIBLE;
        boolean dark = themed ? webDark : night();
        int color = themed ? (webDark ? DARK : LIGHT) : getColor(R.color.fond);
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

    /** Appelé par le pont sur le fil principal : la page indique si elle est en thème sombre. */
    void webTheme(boolean dark) {
        hasWebTheme = true;
        webDark = dark;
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

    private void load() {
        failed = false;
        watchNetwork(false);
        showCover(false);
        if (routed) {
            web.loadUrl(HOME);
        } else {
            // Première page : les pages passent d'abord par le relais CongoNet, qui trouve le serveur.
            CongoNet.get(this).routeWebViews(() -> {
                routed = true;
                if (!failed) {
                    web.loadUrl(HOME);
                }
            });
        }
    }

    private void retry() {
        CongoNet.get(this).retry();
        load();
    }

    /** Adresse du serveur saisie à la main (celle qu'affiche « ./congo info ») ; vide : retour à la recherche automatique. */
    private void askServer() {
        CongoNet net = CongoNet.get(this);
        EditText input = new EditText(this);
        input.setSingleLine(true);
        input.setKeyListener(DigitsKeyListener.getInstance("0123456789.:"));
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
            load();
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
        trusted = false;
        CongoNet.State network = CongoNet.get(this).state();
        errorDetail.setText(network == CongoNet.State.CONNECTED ? (detail == null ? "" : detail)
                : getString(network == CongoNet.State.SEARCHING ? R.string.erreur_recherche : R.string.erreur_introuvable));
        Log.w(TAG, "Page injoignable : " + (url == null ? "" : url.getHost()) + " — " + detail);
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

    private static boolean internal(Uri uri) {
        return uri != null && "https".equalsIgnoreCase(uri.getScheme()) && HOST.equalsIgnoreCase(uri.getHost())
                && (uri.getPort() == -1 || uri.getPort() == 443);
    }

    /** Lien cité dans une réponse : il s'ouvre dans le navigateur du téléphone, jamais dans l'application. */
    private void openExternal(Uri uri) {
        String scheme = uri.getScheme() == null ? "" : uri.getScheme().toLowerCase(java.util.Locale.ROOT);
        if (!scheme.equals("https") && !scheme.equals("http") && !scheme.equals("mailto") && !scheme.equals("tel")) {
            return;
        }
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, uri).addCategory(Intent.CATEGORY_BROWSABLE));
        } catch (ActivityNotFoundException | SecurityException e) {
            Toast.makeText(this, R.string.lien_impossible, Toast.LENGTH_SHORT).show();
        }
    }

    // ------------------------------------------------------------------ WebView

    private String versionName() {
        try {
            return getPackageManager().getPackageInfo(getPackageName(), 0).versionName;
        } catch (Exception e) {
            return "";
        }
    }

    @SuppressWarnings("SetJavaScriptEnabled")
    private void setupWebView() {
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);  // les discussions sont gardées par la page, sur le téléphone
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setSupportMultipleWindows(false);
        settings.setMediaPlaybackRequiresUserGesture(true);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setUserAgentString(settings.getUserAgentString() + " CongoGPTAndroid/" + versionName());

        CookieManager.getInstance().setAcceptThirdPartyCookies(web, false);
        web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        web.addJavascriptInterface(new Bridge(this), Bridge.NAME);
        // Aucun téléchargement direct : les fichiers créés par la page passent par le pont (Bridge.save).
        web.setDownloadListener((url, userAgent, disposition, mime, length) -> { });

        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri uri = request.getUrl();
                if (internal(uri)) {
                    return false;
                }
                if (request.isForMainFrame()) {
                    openExternal(uri);
                }
                return true;
            }

            @Override
            public void onPageStarted(WebView view, String url, Bitmap favicon) {
                trusted = false;  // le pont se ferme pendant tout changement de page
                if (!internal(Uri.parse(url == null ? "" : url))) {
                    hasWebTheme = false;
                    refreshBars();
                }
            }

            @Override
            public void doUpdateVisitedHistory(WebView view, String url, boolean isReload) {
                trusted = !failed && internal(Uri.parse(url == null ? "" : url)) && internal(Uri.parse(view.getUrl() == null ? "" : view.getUrl()));
            }

            @Override
            public void onPageCommitVisible(WebView view, String url) {
                if (!failed) {
                    showWeb();
                }
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                trusted = !failed && internal(Uri.parse(view.getUrl() == null ? "" : view.getUrl()));
                if (!failed) {
                    showWeb();
                }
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
            public void onReceivedSslError(WebView view, SslErrorHandler sslHandler, SslError error) {
                sslHandler.cancel();  // jamais de certificat accepté à l'aveugle
                Uri url = Uri.parse(error.getUrl() == null ? "" : error.getUrl());
                Log.w(TAG, "Certificat refusé pour " + url.getHost() + " : " + error.getPrimaryError());
                if (!trusted || cover.getVisibility() == View.VISIBLE) {
                    fail(url, getString(R.string.erreur_certificat));
                }
            }

            @Override
            public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
                // Le moteur de rendu s'est arrêté (mémoire…) : on repart d'une activité neuve plutôt que de planter.
                Log.w(TAG, "Moteur de rendu arrêté ; redémarrage de l'interface");
                handler.post(MainActivity.this::recreate);
                return true;
            }
        });
    }
}
