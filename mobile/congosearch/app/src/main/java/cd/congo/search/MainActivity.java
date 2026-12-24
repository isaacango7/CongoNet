package cd.congo.search;

import android.app.Activity;
import android.app.SearchManager;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.res.ColorStateList;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Insets;
import android.graphics.drawable.ColorDrawable;
import android.net.ConnectivityManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.MediaStore;
import android.text.Editable;
import android.text.InputType;
import android.text.SpannableStringBuilder;
import android.text.Spanned;
import android.text.TextUtils;
import android.text.TextWatcher;
import android.text.style.ForegroundColorSpan;
import android.text.style.RelativeSizeSpan;
import android.util.Base64;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.webkit.CookieManager;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import java.net.URLDecoder;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * La fenêtre du navigateur : la page de l'onglet courant, et en bas — sous le pouce — la barre d'adresse,
 * le bouton des onglets et le menu. Tout le reste (onglets, favoris, historique, réglages…) se pose par-dessus.
 */
public class MainActivity extends Activity {
    static final String ACTION_DOWNLOADS = "cd.congo.search.TELECHARGEMENTS";
    static final String EXTRA_INTERNAL = "cd.congo.search.interne";
    private static final int REQUEST_FILES = 41;
    private static final int MAX_LIVE_TABS = 5;
    private static final Pattern LINK = Pattern.compile("https?://[^\\s<>\"']+");

    final Handler handler = new Handler(Looper.getMainLooper());
    final List<Tab> tabs = new ArrayList<>();
    Ui ui;
    Store store;
    boolean privateMode;
    Menus menus;
    SitePermissions sitePermissions;

    private Tab current;
    private boolean started;
    private boolean resumed;
    private final Set<String> sslAllowedHosts = new HashSet<>();
    private final ArrayDeque<Overlay> overlays = new ArrayDeque<>();
    private Intent pendingIntent;
    private Object networkHandle;
    private String mobileAgent;
    private String desktopAgent;

    private FrameLayout root;
    private LinearLayout main;
    private FrameLayout contentFrame;
    private PullRefreshLayout pull;
    private HomeView homeView;
    private ErrorView errorView;
    private Suggestions suggestions;
    private FrameLayout overlayHost;
    private FrameLayout fullscreenHolder;
    private View progressFill;
    private LinearLayout bottomBar;
    private LinearLayout displayRow;
    private LinearLayout editRow;
    private ImageView securityIcon;
    private TextView urlText;
    private ImageView reloadButton;
    private EditText urlEdit;
    private ImageView tabsButton;
    private ImageView menuButton;
    private Ui.TabCountDrawable tabCount;
    private LinearLayout findBar;
    private EditText findEdit;
    private TextView findCountText;
    private boolean editing;
    private boolean finding;

    private View customView;
    private WebChromeClient.CustomViewCallback customViewCallback;
    private ValueCallback<Uri[]> fileCallback;
    private Uri captureUri;
    private final Session session = new Session(this);

    // ------------------------------------------------------------------ cycle de vie

    @Override
    protected void onCreate(Bundle state) {
        privateMode = this instanceof PrivateActivity;
        store = Store.get(this);
        boolean dark = wantsDark();
        setTheme(dark || privateMode ? R.style.Sombre : R.style.Clair);
        super.onCreate(state);
        ui = new Ui(this, dark, privateMode);
        menus = new Menus(this);
        sitePermissions = new SitePermissions(this);
        AdBlocker.load(this);
        if (privateMode && Build.VERSION.SDK_INT >= 33) {
            setRecentsScreenshotEnabled(false);
        }
        buildUi();
        pendingIntent = getIntent();
        if (!privateMode) {
            session.restore();
            new Thread(() -> {
                store.prune();
                LocalFiles.purgeCaptures(getApplicationContext());
            }, "menage").start();
        }
        networkHandle = Reseau.listen(this::networkChanged);
        // Les pages ne se chargent qu'une fois le relais CongoNet en place ; s'il tarde, on n'attend pas.
        Reseau.route(this::start);
        handler.postDelayed(this::start, 2500);
    }

    /** Première page : l'onglet restauré, ou le lien reçu d'une autre application, ou un nouvel onglet. */
    private void start() {
        if (started || isDestroyed()) {
            return;
        }
        started = true;
        Intent first = pendingIntent;
        pendingIntent = null;
        boolean opened = first != null && handleIntent(first);
        if (!opened) {
            if (tabs.isEmpty()) {
                select(newTab());
            } else {
                Tab wanted = session.restoredCurrent();
                select(wanted != null ? wanted : tabs.get(tabs.size() - 1));
            }
        }
        sync();
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        if (!started) {
            pendingIntent = intent;
            return;
        }
        handleIntent(intent);
    }

    @Override
    protected void onResume() {
        super.onResume();
        resumed = true;
        store.reloadSettings();
        if (current != null && current.web != null) {
            current.web.onResume();
        }
        for (Overlay overlay : overlays) {
            overlay.refresh();
        }
        if (homeView != null && current != null && current.home) {
            homeView.refresh();
        }
    }

    @Override
    protected void onPause() {
        resumed = false;
        if (current != null && current.web != null && customView == null) {
            current.web.onPause();
        }
        session.save();
        try {
            CookieManager.getInstance().flush();
        } catch (RuntimeException ignored) {
            // WebView pas encore prête.
        }
        super.onPause();
    }

    @Override
    protected void onStop() {
        session.save();
        super.onStop();
    }

    @Override
    protected void onDestroy() {
        handler.removeCallbacksAndMessages(null);
        Reseau.unlisten(networkHandle);
        if (fileCallback != null) {
            fileCallback.onReceiveValue(null);
            fileCallback = null;
        }
        sitePermissions.cancelAll();
        if (!privateMode && started) {
            session.save();
        }
        for (Tab tab : tabs) {
            tab.destroy();
        }
        tabs.clear();
        current = null;
        boolean finishing = isFinishing();
        super.onDestroy();
        if (privateMode && finishing) {
            endPrivateSession();
        }
    }

    @Override
    public void onConfigurationChanged(Configuration config) {
        super.onConfigurationChanged(config);
        // Thème du système changé pendant que l'application tourne : l'interface suit, les pages restent.
        if (wantsDark() != ui.dark) {
            applyTheme();
        }
    }

    @Override
    public void onLowMemory() {
        super.onLowMemory();
        freezeExtraTabs(1);
    }

    // ------------------------------------------------------------------ thème

    private boolean wantsDark() {
        if (privateMode) {
            return true;
        }
        String choice = store.setting("theme", "systeme");
        if (choice.equals("sombre")) {
            return true;
        }
        if (choice.equals("clair")) {
            return false;
        }
        return (getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES;
    }

    /** Reconstruit l'interface dans le bon thème sans toucher aux pages ouvertes. */
    void applyTheme() {
        boolean dark = wantsDark();
        setTheme(dark || privateMode ? R.style.Sombre : R.style.Clair);
        ui = new Ui(this, dark, privateMode);
        closeOverlays();
        if (customView != null) {
            exitFullscreen();
        }
        Tab shown = current;
        if (shown != null && shown.web != null && shown.web.getParent() != null) {
            ((ViewGroup) shown.web.getParent()).removeView(shown.web);
        }
        buildUi();
        for (Tab tab : tabs) {
            if (tab.web != null) {
                tab.web.setBackgroundColor(ui.dark ? ui.bg : 0xFFFFFFFF);
                tab.applySettings();
            }
        }
        if (shown != null) {
            attach(shown);
        }
        sync();
    }

    // ------------------------------------------------------------------ construction de l'écran

    private void buildUi() {
        Window window = getWindow();
        window.setBackgroundDrawable(new ColorDrawable(ui.surface));
        window.setStatusBarColor(ui.surface);
        window.setNavigationBarColor(ui.surface);
        int visibility = window.getDecorView().getSystemUiVisibility();
        int light = View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR;
        window.getDecorView().setSystemUiVisibility(ui.dark ? visibility & ~light : visibility | light);

        editing = false;
        finding = false;
        root = new FrameLayout(this);
        root.setBackgroundColor(ui.surface);

        main = Ui.column(this);
        contentFrame = new FrameLayout(this);
        contentFrame.setBackgroundColor(ui.bg);

        pull = new PullRefreshLayout(this, ui.dark ? ui.field : 0xFFFFFFFF, ui.accent);
        pull.setUp(() -> current != null && current.web != null && current.web.topReached(), () -> {
            if (current != null) {
                current.reload();
            }
        });
        contentFrame.addView(pull, Ui.fp(Ui.MATCH, Ui.MATCH));

        homeView = new HomeView(this);
        contentFrame.addView(homeView.view, Ui.fp(Ui.MATCH, Ui.MATCH));
        errorView = new ErrorView(this);
        errorView.view.setVisibility(View.GONE);
        contentFrame.addView(errorView.view, Ui.fp(Ui.MATCH, Ui.MATCH));
        suggestions = new Suggestions(this);
        suggestions.view.setVisibility(View.GONE);
        contentFrame.addView(suggestions.view, Ui.fp(Ui.MATCH, Ui.MATCH));
        main.addView(contentFrame, Ui.lp(Ui.MATCH, 0, 1));

        // Avancement du chargement : un trait sur le bord supérieur de la barre.
        FrameLayout progressTrack = new FrameLayout(this);
        progressTrack.setBackgroundColor(ui.line);
        progressFill = new View(this);
        progressFill.setBackgroundColor(ui.accent);
        progressFill.setPivotX(0);
        progressFill.setScaleX(0);
        progressTrack.addView(progressFill, Ui.fp(Ui.MATCH, Ui.MATCH));
        main.addView(progressTrack, Ui.lp(Ui.MATCH, Ui.dp(2)));

        buildFindBar();
        main.addView(findBar, Ui.lp(Ui.MATCH, Ui.dp(56)));
        buildBottomBar();
        main.addView(bottomBar, Ui.lp(Ui.MATCH, Ui.dp(56)));
        root.addView(main, Ui.fp(Ui.MATCH, Ui.MATCH));

        overlayHost = new FrameLayout(this);
        root.addView(overlayHost, Ui.fp(Ui.MATCH, Ui.MATCH));
        fullscreenHolder = new FrameLayout(this);
        fullscreenHolder.setBackgroundColor(0xFF000000);
        fullscreenHolder.setVisibility(View.GONE);
        fullscreenHolder.setClickable(true);

        FrameLayout outer = new FrameLayout(this);
        outer.setBackgroundColor(ui.surface);
        outer.addView(root, Ui.fp(Ui.MATCH, Ui.MATCH));
        outer.addView(fullscreenHolder, Ui.fp(Ui.MATCH, Ui.MATCH));
        setContentView(outer);

        if (Build.VERSION.SDK_INT >= 30) {
            // Bord à bord (imposé à partir d'Android 15) : l'interface se cale elle-même entre les barres et le clavier.
            window.setDecorFitsSystemWindows(false);
            root.setOnApplyWindowInsetsListener((view, insets) -> {
                Insets bars = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
                Insets keyboard = insets.getInsets(WindowInsets.Type.ime());
                view.setPadding(bars.left, bars.top, bars.right, Math.max(bars.bottom, keyboard.bottom));
                return WindowInsets.CONSUMED;
            });
            root.requestApplyInsets();
        }
    }

    private void buildBottomBar() {
        bottomBar = Ui.row(this);
        bottomBar.setBackgroundColor(ui.surface);
        bottomBar.setPadding(Ui.dp(8), 0, Ui.dp(2), 0);

        FrameLayout pill = new FrameLayout(this);
        pill.setBackground(Ui.round(ui.field, 22));

        displayRow = Ui.row(this);
        securityIcon = ui.icon(this, R.drawable.ic_search, ui.text2);
        securityIcon.setPadding(Ui.dp(11), Ui.dp(11), Ui.dp(7), Ui.dp(11));
        securityIcon.setBackground(ui.pressableRound());
        securityIcon.setOnClickListener(v -> {
            if (current != null && !current.home) {
                menus.siteInfo(current);
            } else {
                startEditing();
            }
        });
        displayRow.addView(securityIcon, Ui.lp(Ui.dp(42), Ui.dp(44)));
        urlText = ui.label(this, "", 16, ui.text);
        Ui.oneLine(urlText);
        urlText.setGravity(Gravity.CENTER_VERTICAL);
        urlText.setBackground(ui.pressable(0, 22));
        urlText.setClickable(true);
        urlText.setFocusable(true);
        urlText.setContentDescription("Barre d'adresse");
        urlText.setOnClickListener(v -> startEditing());
        urlText.setOnLongClickListener(v -> {
            if (current != null && !current.home) {
                menus.addressMenu(current);
                return true;
            }
            return false;
        });
        displayRow.addView(urlText, Ui.lp(0, Ui.dp(44), 1));
        reloadButton = ui.iconButton(this, R.drawable.ic_reload, "Actualiser", ui.text2, () -> {
            if (current == null) {
                return;
            }
            if (current.loading) {
                current.stop();
            } else {
                current.reload();
            }
        });
        reloadButton.setPadding(Ui.dp(10), Ui.dp(11), Ui.dp(10), Ui.dp(11));
        displayRow.addView(reloadButton, Ui.lp(Ui.dp(42), Ui.dp(44)));
        pill.addView(displayRow, Ui.fp(Ui.MATCH, Ui.MATCH));

        editRow = Ui.row(this);
        editRow.setVisibility(View.GONE);
        ImageView searchIcon = ui.icon(this, R.drawable.ic_search, ui.text2);
        searchIcon.setPadding(Ui.dp(11), Ui.dp(11), Ui.dp(7), Ui.dp(11));
        editRow.addView(searchIcon, Ui.lp(Ui.dp(42), Ui.dp(44)));
        urlEdit = new EditText(this);
        urlEdit.setBackground(null);
        urlEdit.setPadding(0, 0, 0, 0);
        urlEdit.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
        urlEdit.setTextColor(ui.text);
        urlEdit.setHintTextColor(ui.text3);
        urlEdit.setHint(privateMode ? "Recherche privée ou adresse" : "Recherche ou adresse");
        urlEdit.setSingleLine(true);
        urlEdit.setSelectAllOnFocus(true);
        urlEdit.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        urlEdit.setImeOptions(EditorInfo.IME_ACTION_GO | EditorInfo.IME_FLAG_NO_EXTRACT_UI | (privateMode ? EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING : 0));
        urlEdit.setOnEditorActionListener((view, action, event) -> {
            boolean enter = event != null && event.getKeyCode() == KeyEvent.KEYCODE_ENTER && event.getAction() == KeyEvent.ACTION_DOWN;
            if (action == EditorInfo.IME_ACTION_GO || enter) {
                submit(urlEdit.getText().toString());
                return true;
            }
            return false;
        });
        urlEdit.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence text, int start, int count, int after) {
            }

            @Override
            public void onTextChanged(CharSequence text, int start, int before, int count) {
            }

            @Override
            public void afterTextChanged(Editable text) {
                // Regroupé : une frappe rapide ne reconstruit pas la liste à chaque lettre.
                handler.removeCallbacks(suggester);
                if (editing) {
                    handler.postDelayed(suggester, 90);
                }
            }
        });
        editRow.addView(urlEdit, Ui.lp(0, Ui.dp(44), 1));
        ImageView clear = ui.iconButton(this, R.drawable.ic_close, "Effacer la saisie", ui.text2, () -> {
            if (urlEdit.getText().length() == 0) {
                stopEditing();
            } else {
                urlEdit.setText("");
            }
        });
        clear.setPadding(Ui.dp(10), Ui.dp(11), Ui.dp(10), Ui.dp(11));
        editRow.addView(clear, Ui.lp(Ui.dp(42), Ui.dp(44)));
        pill.addView(editRow, Ui.fp(Ui.MATCH, Ui.MATCH));
        bottomBar.addView(pill, Ui.lp(0, Ui.dp(44), 1));

        tabCount = new Ui.TabCountDrawable(ui.text);
        tabsButton = new ImageView(this);
        tabsButton.setImageDrawable(tabCount);
        tabsButton.setScaleType(ImageView.ScaleType.CENTER);
        tabsButton.setBackground(ui.pressableRound());
        tabsButton.setContentDescription("Onglets");
        tabsButton.setTooltipText("Onglets");
        tabsButton.setClickable(true);
        tabsButton.setFocusable(true);
        tabsButton.setOnClickListener(v -> showTabs());
        tabsButton.setOnLongClickListener(v -> {
            menus.tabsMenu();
            return true;
        });
        bottomBar.addView(tabsButton, Ui.lp(Ui.dp(48), Ui.dp(48)));
        menuButton = ui.iconButton(this, R.drawable.ic_menu, "Menu", ui.text, () -> menus.mainMenu());
        bottomBar.addView(menuButton, Ui.lp(Ui.dp(46), Ui.dp(48)));
    }

    private void buildFindBar() {
        findBar = Ui.row(this);
        findBar.setBackgroundColor(ui.surface);
        findBar.setPadding(Ui.dp(8), 0, Ui.dp(2), 0);
        findBar.setVisibility(View.GONE);
        LinearLayout field = Ui.row(this);
        field.setBackground(Ui.round(ui.field, 22));
        field.setPadding(Ui.dp(16), 0, Ui.dp(12), 0);
        findEdit = new EditText(this);
        findEdit.setBackground(null);
        findEdit.setPadding(0, 0, 0, 0);
        findEdit.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
        findEdit.setTextColor(ui.text);
        findEdit.setHintTextColor(ui.text3);
        findEdit.setHint("Rechercher dans la page");
        findEdit.setSingleLine(true);
        findEdit.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        findEdit.setImeOptions(EditorInfo.IME_ACTION_SEARCH | EditorInfo.IME_FLAG_NO_EXTRACT_UI);
        findEdit.setOnEditorActionListener((view, action, event) -> {
            findNext(true);
            return true;
        });
        findEdit.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence text, int start, int count, int after) {
            }

            @Override
            public void onTextChanged(CharSequence text, int start, int before, int count) {
            }

            @Override
            public void afterTextChanged(Editable text) {
                if (finding && current != null && current.web != null) {
                    if (text.length() == 0) {
                        current.web.clearMatches();
                        current.findCount = 0;
                        current.findIndex = 0;
                        findChanged(current);
                    } else {
                        current.web.findAllAsync(text.toString());
                    }
                }
            }
        });
        field.addView(findEdit, Ui.lp(0, Ui.dp(44), 1));
        findCountText = ui.label(this, "", 13, ui.text2);
        field.addView(findCountText, Ui.lp(Ui.WRAP, Ui.WRAP));
        findBar.addView(field, Ui.lp(0, Ui.dp(44), 1));
        findBar.addView(ui.iconButton(this, R.drawable.ic_up, "Résultat précédent", ui.text, () -> findNext(false)), Ui.lp(Ui.dp(44), Ui.dp(48)));
        findBar.addView(ui.iconButton(this, R.drawable.ic_down, "Résultat suivant", ui.text, () -> findNext(true)), Ui.lp(Ui.dp(44), Ui.dp(48)));
        findBar.addView(ui.iconButton(this, R.drawable.ic_close, "Fermer la recherche", ui.text, this::stopFind), Ui.lp(Ui.dp(44), Ui.dp(48)));
    }

    // ------------------------------------------------------------------ état de l'écran

    Tab current() {
        return current;
    }

    /** Un onglet a changé (adresse, titre, chargement, erreur…) : l'écran suit si c'est celui qu'on regarde. */
    void tabChanged(Tab tab) {
        if (tab == current) {
            sync();
        }
        scheduleSave();
        Overlay top = overlays.peek();
        if (top instanceof TabSwitcher) {
            top.refresh();
        }
    }

    void progressChanged(Tab tab) {
        if (tab == current) {
            syncProgress();
        }
    }

    void pageFinished(Tab tab) {
        if (tab == current) {
            pull.finish();
        }
    }

    void findChanged(Tab tab) {
        if (tab == current && finding) {
            findCountText.setText(findEdit.getText().length() == 0 ? "" : tab.findIndex + "/" + tab.findCount);
        }
    }

    /** Le moteur de rendu de l'onglet s'est arrêté : on le rouvre s'il est à l'écran. */
    void renderGone(Tab tab) {
        if (tab == current) {
            Toast.makeText(this, "La page a été rechargée après une erreur.", Toast.LENGTH_SHORT).show();
            if (!tab.home && Urls.isHttp(tab.url)) {
                tab.ensureWeb();
                attach(tab);
            }
            sync();
        }
    }

    /** Met toute l'interface d'accord avec l'onglet courant. */
    void sync() {
        Tab tab = current;
        if (tab == null || root == null) {
            return;
        }
        boolean failed = tab.failure != null && !tab.home;
        if (!tab.home && tab.web != null && tab.web.getParent() != pull) {
            attach(tab);
        }
        if (tab.home) {
            if (homeView.view.getVisibility() != View.VISIBLE) {
                homeView.view.setVisibility(View.VISIBLE);
                homeView.refresh();
            }
        } else {
            homeView.view.setVisibility(View.GONE);
        }
        pull.setVisibility(tab.home || failed || tab.veiled() ? View.INVISIBLE : View.VISIBLE);
        pull.setPullEnabled(!tab.home && !failed && !finding);
        errorView.show(failed ? tab : null);
        if (!tab.loading) {
            pull.finish();
        }

        int security = tab.security();
        int icon;
        int tint;
        String described;
        if (security == Tab.SECURITY_SECURE) {
            icon = R.drawable.ic_lock;
            tint = ui.ok;
            described = "Connexion sécurisée : informations sur le site";
        } else if (security == Tab.SECURITY_INSECURE) {
            icon = R.drawable.ic_warning;
            tint = ui.warn;
            described = "Non sécurisé : informations sur le site";
        } else if (security == Tab.SECURITY_BROKEN) {
            icon = R.drawable.ic_warning;
            tint = ui.danger;
            described = "Connexion dangereuse : informations sur le site";
        } else if (security == Tab.SECURITY_INTERNAL) {
            icon = R.drawable.ic_info;
            tint = ui.text2;
            described = "Informations sur la page";
        } else if (security == Tab.SECURITY_PENDING) {
            icon = R.drawable.ic_globe;
            tint = ui.text2;
            described = "Informations sur le site";
        } else {
            icon = privateMode ? R.drawable.ic_private : R.drawable.ic_search;
            tint = privateMode ? ui.accent : ui.text2;
            described = "Rechercher";
        }
        securityIcon.setImageResource(icon);
        securityIcon.setImageTintList(ColorStateList.valueOf(tint));
        securityIcon.setContentDescription(described);

        if (tab.home) {
            urlText.setText(privateMode ? "Recherche privée ou adresse" : "Recherche ou adresse");
            urlText.setTextColor(ui.text3);
        } else {
            urlText.setTextColor(ui.text);
            urlText.setText(pillText(tab.url, security));
        }
        reloadButton.setVisibility(tab.home ? View.GONE : View.VISIBLE);
        reloadButton.setImageResource(tab.loading ? R.drawable.ic_close : R.drawable.ic_reload);
        reloadButton.setContentDescription(tab.loading ? "Arrêter le chargement" : "Actualiser");
        reloadButton.setTooltipText(reloadButton.getContentDescription());
        tabCount.setCount(tabs.size());
        tabsButton.setContentDescription(tabs.size() + (tabs.size() > 1 ? " onglets ouverts" : " onglet ouvert"));
        syncProgress();
    }

    private void syncProgress() {
        Tab tab = current;
        boolean visible = tab != null && tab.loading && !tab.home && tab.failure == null;
        float target = visible ? Math.max(0.08f, tab.progress / 100f) : 0f;
        progressFill.animate().cancel();
        if (visible && target > progressFill.getScaleX()) {
            progressFill.setAlpha(1f);
            progressFill.animate().scaleX(target).setDuration(180).start();
        } else if (visible) {
            progressFill.setAlpha(1f);
            progressFill.setScaleX(target);
        } else if (progressFill.getScaleX() > 0) {
            progressFill.animate().scaleX(1f).alpha(0f).setDuration(220).withEndAction(() -> progressFill.setScaleX(0)).start();
        }
    }

    /** Texte de la barre d'adresse : le site en clair, le reste en retrait ; « Non sécurisé » devant une page http. */
    private CharSequence pillText(String url, int security) {
        SpannableStringBuilder text = new SpannableStringBuilder();
        if (security == Tab.SECURITY_INSECURE || security == Tab.SECURITY_BROKEN) {
            String label = security == Tab.SECURITY_BROKEN ? "Dangereux" : "Non sécurisé";
            text.append(label).append("  ");
            text.setSpan(new ForegroundColorSpan(security == Tab.SECURITY_BROKEN ? ui.danger : ui.warn), 0, label.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
            text.setSpan(new RelativeSizeSpan(0.82f), 0, label.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        }
        String shown = Urls.display(url);
        int start = text.length();
        text.append(shown);
        int slash = shown.indexOf('/');
        if (slash > 0 && Urls.isHttp(url)) {
            text.setSpan(new ForegroundColorSpan(ui.text3), start + slash, text.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        }
        return text;
    }

    // ------------------------------------------------------------------ onglets

    Tab newTab() {
        Tab tab = new Tab(this);
        tab.desktop = false;
        tabs.add(tab);
        return tab;
    }

    /** Onglet ouvert depuis un autre (lien, fenêtre demandée par la page) : rangé juste après son parent. */
    Tab newChildTab(Tab parent) {
        Tab tab = new Tab(this);
        tab.parentId = parent.id;
        tab.desktop = parent.desktop;
        tabs.add(Math.min(tabs.size(), tabs.indexOf(parent) + 1), tab);
        return tab;
    }

    void openInNewTab(String url, Tab parent, boolean foreground) {
        Tab tab = parent != null ? newChildTab(parent) : newTab();
        tab.fromHome = false;
        if (foreground) {
            select(tab);
            tab.load(url, null);
        } else {
            // En arrière-plan : la page se chargera quand on ira la voir.
            tab.home = false;
            tab.url = url;
            tab.title = "";
            Toast.makeText(this, "Onglet ouvert en arrière-plan", Toast.LENGTH_SHORT).show();
            sync();
            scheduleSave();
        }
    }

    void openNewHomeTab() {
        select(newTab());
    }

    /** Affiche cet onglet. */
    void select(Tab tab) {
        if (tab == null) {
            return;
        }
        if (editing) {
            stopEditing();
        }
        if (finding) {
            stopFind();
        }
        Tab previous = current;
        if (previous != null && previous != tab) {
            capture(previous);
            if (previous.web != null) {
                if (previous.web.getParent() != null) {
                    ((ViewGroup) previous.web.getParent()).removeView(previous.web);
                }
                previous.web.onPause();
            }
        }
        current = tab;
        tab.lastUsed = System.currentTimeMillis();
        if (!tab.home || tab.web != null) {
            if (!tab.home) {
                tab.ensureWeb();
            }
            attach(tab);
        }
        freezeExtraTabs(MAX_LIVE_TABS);
        sync();
        scheduleSave();
    }

    private void attach(Tab tab) {
        if (tab.web == null) {
            return;
        }
        if (tab.web.getParent() != pull) {
            if (tab.web.getParent() != null) {
                ((ViewGroup) tab.web.getParent()).removeView(tab.web);
            }
            pull.addView(tab.web, 0, Ui.fp(Ui.MATCH, Ui.MATCH));
        }
        if (resumed) {
            tab.web.onResume();
        }
        if (!editing && !finding && !tab.home) {
            tab.web.requestFocus();
        }
    }

    /** Ne garde en mémoire que les pages des onglets les plus récemment vus. */
    private void freezeExtraTabs(int keep) {
        List<Tab> live = new ArrayList<>();
        for (Tab tab : tabs) {
            if (tab.web != null && tab != current) {
                live.add(tab);
            }
        }
        live.sort((x, y) -> Long.compare(y.lastUsed, x.lastUsed));
        for (int i = Math.max(0, keep - 1); i < live.size(); i++) {
            live.get(i).freeze();
        }
    }

    void closeTab(Tab tab) {
        int index = tabs.indexOf(tab);
        if (index < 0) {
            return;
        }
        tabs.remove(index);
        boolean wasCurrent = tab == current;
        Tab parent = null;
        for (Tab other : tabs) {
            if (other.id == tab.parentId) {
                parent = other;
            }
        }
        if (wasCurrent) {
            current = null;
        }
        tab.destroy();
        session.forget(tab);
        if (tabs.isEmpty()) {
            if (privateMode) {
                // Dernier onglet privé fermé : la session privée s'arrête et tout est effacé.
                finishAndRemoveTask();
                return;
            }
            select(newTab());
        } else if (wasCurrent) {
            select(parent != null ? parent : tabs.get(Math.min(index, tabs.size() - 1)));
        } else {
            sync();
        }
        scheduleSave();
        Overlay top = overlays.peek();
        if (top instanceof TabSwitcher) {
            top.refresh();
        }
    }

    void closeAllTabs() {
        for (Tab tab : new ArrayList<>(tabs)) {
            tab.destroy();
            session.forget(tab);
        }
        tabs.clear();
        current = null;
        if (privateMode) {
            finishAndRemoveTask();
            return;
        }
        select(newTab());
    }

    /** Image de l'onglet pour l'écran des onglets. */
    void capture(Tab tab) {
        if (tab == null || contentFrame == null || tab != current) {
            return;
        }
        int width = contentFrame.getWidth();
        int height = contentFrame.getHeight();
        if (width <= 0 || height <= 0) {
            return;
        }
        try {
            float scale = Math.min(1f, Ui.dp(180) / (float) width);
            int w = Math.max(1, Math.round(width * scale));
            int h = Math.max(1, Math.round(Math.min(height, width * 1.25f) * scale));
            Bitmap bitmap = Bitmap.createBitmap(w, h, Bitmap.Config.RGB_565);
            Canvas canvas = new Canvas(bitmap);
            canvas.drawColor(ui.bg);
            canvas.scale(scale, scale);
            contentFrame.draw(canvas);
            tab.thumbnail = bitmap;
        } catch (RuntimeException | OutOfMemoryError e) {
            tab.thumbnail = null;
        }
    }

    void showTabs() {
        if (overlays.peek() instanceof TabSwitcher) {
            return;
        }
        if (editing) {
            stopEditing();
        }
        capture(current);
        new TabSwitcher(this).show();
    }

    /** Passe de la navigation normale à la navigation privée, ou l'inverse ; `url` s'y ouvre dans un nouvel onglet. */
    void switchMode(boolean toPrivate, String url) {
        Intent intent = new Intent(this, toPrivate ? PrivateActivity.class : MainActivity.class)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                .putExtra(EXTRA_INTERNAL, true);
        if (url != null) {
            intent.setAction(Intent.ACTION_VIEW).setData(Uri.parse(url));
        }
        startActivity(intent);
    }

    private void endPrivateSession() {
        // Rien ne doit survivre aux onglets privés : cookies, cache et stockage des sites sont effacés,
        // puis le processus s'arrête (il est aussi vidé à son prochain démarrage, par sécurité).
        try {
            CookieManager.getInstance().removeAllCookies(null);
            CookieManager.getInstance().flush();
            android.webkit.WebStorage.getInstance().deleteAllData();
        } catch (RuntimeException ignored) {
            // Le dossier entier est supprimé au prochain démarrage.
        }
        handler.postDelayed(() -> {
            App.wipePrivateData(getApplication());
            android.os.Process.killProcess(android.os.Process.myPid());
        }, 300);
    }

    private void scheduleSave() {
        if (privateMode) {
            return;
        }
        handler.removeCallbacks(saver);
        handler.postDelayed(saver, 1500);
    }

    private final Runnable saver = () -> session.save();
    private final Runnable suggester = () -> {
        if (editing && suggestions != null && urlEdit != null) {
            suggestions.update(urlEdit.getText().toString());
        }
    };

    // ------------------------------------------------------------------ barre d'adresse

    void startEditing() {
        if (editing || current == null) {
            return;
        }
        if (finding) {
            stopFind();
        }
        editing = true;
        displayRow.setVisibility(View.GONE);
        editRow.setVisibility(View.VISIBLE);
        tabsButton.setVisibility(View.GONE);
        menuButton.setVisibility(View.GONE);
        bottomBar.setPadding(Ui.dp(8), 0, Ui.dp(8), 0);
        String text = current.home ? "" : current.url;
        urlEdit.setText(text);
        suggestions.view.setVisibility(View.VISIBLE);
        suggestions.update(text);
        urlEdit.requestFocus();
        urlEdit.selectAll();
        InputMethodManager keyboard = (InputMethodManager) getSystemService(Context.INPUT_METHOD_SERVICE);
        urlEdit.post(() -> keyboard.showSoftInput(urlEdit, InputMethodManager.SHOW_IMPLICIT));
    }

    void stopEditing() {
        if (!editing) {
            return;
        }
        editing = false;
        hideKeyboard(urlEdit);
        urlEdit.clearFocus();
        editRow.setVisibility(View.GONE);
        displayRow.setVisibility(View.VISIBLE);
        tabsButton.setVisibility(View.VISIBLE);
        menuButton.setVisibility(View.VISIBLE);
        bottomBar.setPadding(Ui.dp(8), 0, Ui.dp(2), 0);
        suggestions.view.setVisibility(View.GONE);
        if (current != null && current.web != null && !current.home) {
            current.web.requestFocus();
        }
    }

    /** Remplit la barre d'adresse sans valider (flèche d'une suggestion). */
    void fillAddress(String text) {
        urlEdit.setText(text);
        urlEdit.setSelection(urlEdit.getText().length());
    }

    /** Valide une saisie : adresse ou recherche, dans l'onglet courant. */
    void submit(String input) {
        Urls.Target target = Urls.fromInput(input, store.setting("moteur", "congo"));
        stopEditing();
        if (target == null || current == null) {
            return;
        }
        String fallback = target.guessedHttps ? "http://" + target.url.substring("https://".length()) : null;
        current.load(target.url, fallback);
    }

    /** Ouvre une adresse connue (favori, historique, raccourci) dans l'onglet courant. */
    void open(String url) {
        stopEditing();
        closeOverlays();
        if (current == null) {
            select(newTab());
        }
        current.load(url, null);
    }

    void hideKeyboard(View view) {
        InputMethodManager keyboard = (InputMethodManager) getSystemService(Context.INPUT_METHOD_SERVICE);
        keyboard.hideSoftInputFromWindow(view.getWindowToken(), 0);
    }

    void showKeyboard(View view) {
        view.requestFocus();
        InputMethodManager keyboard = (InputMethodManager) getSystemService(Context.INPUT_METHOD_SERVICE);
        view.postDelayed(() -> keyboard.showSoftInput(view, InputMethodManager.SHOW_IMPLICIT), 120);
    }

    // ------------------------------------------------------------------ recherche dans la page

    void startFind() {
        if (current == null || current.home || current.web == null) {
            Toast.makeText(this, "Ouvrez d'abord une page.", Toast.LENGTH_SHORT).show();
            return;
        }
        if (editing) {
            stopEditing();
        }
        finding = true;
        bottomBar.setVisibility(View.GONE);
        findBar.setVisibility(View.VISIBLE);
        findEdit.setText("");
        findCountText.setText("");
        pull.setPullEnabled(false);
        showKeyboard(findEdit);
    }

    void stopFind() {
        if (!finding) {
            return;
        }
        finding = false;
        hideKeyboard(findEdit);
        findBar.setVisibility(View.GONE);
        bottomBar.setVisibility(View.VISIBLE);
        if (current != null && current.web != null) {
            current.web.clearMatches();
        }
        sync();
    }

    private void findNext(boolean forward) {
        if (current != null && current.web != null && findEdit.getText().length() > 0) {
            hideKeyboard(findEdit);
            current.web.findNext(forward);
        }
    }

    // ------------------------------------------------------------------ éléments posés par-dessus

    void showOverlay(Overlay overlay) {
        if (overlay.attached) {
            return;
        }
        View focused = getCurrentFocus();
        if (focused != null) {
            hideKeyboard(focused);
        }
        overlay.attached = true;
        overlays.push(overlay);
        overlayHost.addView(overlay.root, Ui.fp(Ui.MATCH, Ui.MATCH));
        main.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
        overlay.animateIn();
    }

    void dismissOverlay(Overlay overlay) {
        if (!overlay.attached) {
            return;
        }
        overlay.attached = false;
        overlays.remove(overlay);
        View focused = getCurrentFocus();
        if (focused != null) {
            hideKeyboard(focused);
        }
        final View view = overlay.root;
        final FrameLayout host = overlayHost;
        overlay.animateOut(() -> host.removeView(view));
        if (overlays.isEmpty()) {
            main.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_AUTO);
        }
        Runnable after = overlay.onDismiss;
        overlay.onDismiss = null;
        if (after != null) {
            after.run();
        }
    }

    void closeOverlays() {
        while (!overlays.isEmpty()) {
            Overlay overlay = overlays.peek();
            overlay.attached = false;
            overlays.pop();
            overlayHost.removeView(overlay.root);
            Runnable after = overlay.onDismiss;
            overlay.onDismiss = null;
            if (after != null) {
                after.run();
            }
        }
        if (main != null) {
            main.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_AUTO);
        }
    }

    Overlay topOverlay() {
        return overlays.peek();
    }

    // ------------------------------------------------------------------ bouton Retour

    @Override
    public void onBackPressed() {
        if (customView != null) {
            exitFullscreen();
            return;
        }
        Overlay top = overlays.peek();
        if (top != null) {
            top.onBack();
            return;
        }
        if (editing) {
            stopEditing();
            return;
        }
        if (finding) {
            stopFind();
            return;
        }
        Tab tab = current;
        if (tab == null) {
            moveTaskToBack(true);
            return;
        }
        if (tab.goBack()) {
            return;
        }
        // Plus rien derrière : un onglet ouvert depuis un autre (ou depuis une autre application) se referme.
        if (tab.parentId >= 0 && !tab.home) {
            closeTab(tab);
        } else if (tab.external) {
            closeTab(tab);
            moveTaskToBack(true);
        } else {
            moveTaskToBack(true);
        }
    }

    // ------------------------------------------------------------------ liens reçus et liens sortants

    /** Vrai si l'intent a ouvert quelque chose. */
    private boolean handleIntent(Intent intent) {
        if (intent == null || (intent.getFlags() & Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY) != 0) {
            return false;
        }
        String action = intent.getAction();
        if (ACTION_DOWNLOADS.equals(action)) {
            if (current == null) {
                select(tabs.isEmpty() ? newTab() : tabs.get(tabs.size() - 1));
            }
            closeOverlays();
            new ListPanels.DownloadsPanel(this).show();
            return true;
        }
        String url = null;
        if (Intent.ACTION_VIEW.equals(action) && intent.getData() != null) {
            String data = intent.getData().toString();
            if (Urls.isHttp(data)) {
                url = data;
            }
        } else if (Intent.ACTION_WEB_SEARCH.equals(action)) {
            String query = intent.getStringExtra(SearchManager.QUERY);
            Urls.Target target = Urls.fromInput(query, store.setting("moteur", "congo"));
            url = target == null ? null : target.url;
        } else if (Intent.ACTION_SEND.equals(action)) {
            String text = intent.getStringExtra(Intent.EXTRA_TEXT);
            if (text != null) {
                Matcher matcher = LINK.matcher(text);
                Urls.Target target = matcher.find() ? Urls.fromInput(matcher.group(), "congo") : Urls.fromInput(text, store.setting("moteur", "congo"));
                url = target == null ? null : target.url;
            }
        }
        if (url == null) {
            return false;
        }
        closeOverlays();
        Tab tab = newTab();
        tab.fromHome = false;
        // Un lien venu de notre propre fenêtre (navigation privée ↔ normale) n'est pas « externe ».
        tab.external = !intent.getBooleanExtra(EXTRA_INTERNAL, false);
        select(tab);
        tab.load(url, null);
        return true;
    }

    /** Adresse qui n'est pas une page web (tel:, mailto:, intent:, boutique…) : on la confie à l'application qui sait l'ouvrir. */
    void openExternal(Tab tab, String url, boolean gesture) {
        Intent intent;
        String fallback = null;
        try {
            intent = Intent.parseUri(url, Intent.URI_INTENT_SCHEME);
            fallback = intent.getStringExtra("browser_fallback_url");
        } catch (Exception e) {
            return;
        }
        // Une page ne choisit ni le composant ni les extras sensibles : seulement une adresse à ouvrir.
        intent.addCategory(Intent.CATEGORY_BROWSABLE);
        intent.setComponent(null);
        intent.setSelector(null);
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        final Intent launch = intent;
        final String fallbackUrl = fallback != null && Urls.isHttp(fallback) ? fallback : null;
        String scheme = Uri.parse(url).getScheme();
        boolean simple = scheme != null && (scheme.equals("tel") || scheme.equals("mailto") || scheme.equals("sms") || scheme.equals("smsto") || scheme.equals("geo"));
        Runnable run = () -> {
            try {
                startActivity(launch);
            } catch (ActivityNotFoundException | SecurityException e) {
                if (fallbackUrl != null && tab != null) {
                    tab.load(fallbackUrl, null);
                } else {
                    Toast.makeText(this, "Aucune application ne peut ouvrir ce lien.", Toast.LENGTH_LONG).show();
                }
            }
        };
        if (simple && gesture) {
            run.run();
        } else if (tab == current) {
            menus.confirm("Ouvrir dans une autre application ?", "Cette page veut quitter CongoSearch pour ouvrir un lien dans une autre application.", "Ouvrir", run, null);
        }
    }

    void share(String url, String title) {
        Intent send = new Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, url);
        if (title != null && !title.isEmpty()) {
            send.putExtra(Intent.EXTRA_SUBJECT, title);
        }
        try {
            startActivity(Intent.createChooser(send, "Partager le lien"));
        } catch (RuntimeException e) {
            Toast.makeText(this, "Partage impossible", Toast.LENGTH_SHORT).show();
        }
    }

    void copy(String text, String confirmation) {
        ClipboardManager clipboard = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
        clipboard.setPrimaryClip(ClipData.newPlainText("lien", text));
        if (Build.VERSION.SDK_INT < 33) {
            Toast.makeText(this, confirmation, Toast.LENGTH_SHORT).show();
        }
    }

    // ------------------------------------------------------------------ téléchargements

    void download(String url, String userAgent, String disposition, String mime, long length, String referer) {
        askNotifications();
        Downloads.start(this, url, userAgent == null ? userAgent(false) : userAgent, disposition, mime, length, referer, privateMode);
    }

    /** Contenu « blob: » lu par la page et remis sous forme d'adresse data:. */
    void saveDataUrl(String dataUrl, String name) {
        try {
            int comma = dataUrl == null ? -1 : dataUrl.indexOf(',');
            if (comma < 0 || !dataUrl.startsWith("data:")) {
                throw new IllegalArgumentException();
            }
            String head = dataUrl.substring(5, comma);
            String mime = head.split(";")[0].trim();
            byte[] bytes = head.toLowerCase(Locale.ROOT).endsWith(";base64")
                    ? Base64.decode(dataUrl.substring(comma + 1), Base64.DEFAULT)
                    : URLDecoder.decode(dataUrl.substring(comma + 1), "UTF-8").getBytes("UTF-8");
            askNotifications();
            Downloads.saveBytes(this, bytes, name == null || name.isEmpty() ? null : name, mime.isEmpty() ? "application/octet-stream" : mime);
        } catch (Exception e) {
            Toast.makeText(this, "Téléchargement impossible", Toast.LENGTH_LONG).show();
        }
    }

    private void askNotifications() {
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
                && !store.flag("notifications_demandees", false)) {
            store.setFlag("notifications_demandees", true);
            requestPermissions(new String[]{android.Manifest.permission.POST_NOTIFICATIONS}, SitePermissions.REQUEST_NOTIFICATIONS);
        }
    }

    // ------------------------------------------------------------------ envoi de fichiers

    boolean chooseFiles(ValueCallback<Uri[]> callback, WebChromeClient.FileChooserParams params) {
        if (fileCallback != null) {
            fileCallback.onReceiveValue(null);
        }
        fileCallback = callback;
        captureUri = null;
        Intent pick;
        try {
            pick = params.createIntent();
        } catch (RuntimeException e) {
            pick = new Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*");
        }
        if (params.getMode() == WebChromeClient.FileChooserParams.MODE_OPEN_MULTIPLE) {
            pick.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
        }
        String accept = TextUtils.join(",", params.getAcceptTypes() == null ? new String[0] : params.getAcceptTypes()).toLowerCase(Locale.ROOT);
        boolean images = accept.isEmpty() || accept.contains("image") || accept.contains("*/*");
        Intent chooser = Intent.createChooser(pick, "Choisir un fichier");
        // L'appareil photo n'est proposé que si la permission est déjà accordée (sinon Android refuse l'intent).
        if (images && checkSelfPermission(android.Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
            try {
                captureUri = LocalFiles.newCapture(this, "jpg");
                Intent camera = new Intent(MediaStore.ACTION_IMAGE_CAPTURE).putExtra(MediaStore.EXTRA_OUTPUT, captureUri);
                camera.setClipData(ClipData.newRawUri("photo", captureUri));
                camera.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
                chooser.putExtra(Intent.EXTRA_INITIAL_INTENTS, new Intent[]{camera});
            } catch (Exception e) {
                captureUri = null;
            }
        }
        try {
            startActivityForResult(chooser, REQUEST_FILES);
        } catch (ActivityNotFoundException e) {
            fileCallback = null;
            Toast.makeText(this, "Aucune application pour choisir un fichier.", Toast.LENGTH_LONG).show();
            return false;
        }
        return true;
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request != REQUEST_FILES || fileCallback == null) {
            return;
        }
        Uri[] files = null;
        if (result == RESULT_OK) {
            if (data != null && data.getClipData() != null && data.getClipData().getItemCount() > 0) {
                ClipData clip = data.getClipData();
                files = new Uri[clip.getItemCount()];
                for (int i = 0; i < files.length; i++) {
                    files[i] = clip.getItemAt(i).getUri();
                }
            } else if (data != null && data.getData() != null) {
                files = new Uri[]{data.getData()};
            } else if (captureUri != null) {
                java.io.File photo = LocalFiles.file(this, captureUri);
                if (photo != null && photo.length() > 0) {
                    files = new Uri[]{captureUri};
                }
            }
        }
        fileCallback.onReceiveValue(files);
        fileCallback = null;
        captureUri = null;
    }

    @Override
    public void onRequestPermissionsResult(int request, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(request, permissions, results);
        sitePermissions.onResult(request, permissions, results);
    }

    // ------------------------------------------------------------------ vidéo en plein écran

    void enterFullscreen(View view, WebChromeClient.CustomViewCallback callback) {
        if (customView != null) {
            callback.onCustomViewHidden();
            return;
        }
        customView = view;
        customViewCallback = callback;
        fullscreenHolder.addView(view, Ui.fp(Ui.MATCH, Ui.MATCH));
        fullscreenHolder.setVisibility(View.VISIBLE);
        Window window = getWindow();
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        if (Build.VERSION.SDK_INT >= 30) {
            WindowInsetsController controller = window.getInsetsController();
            if (controller != null) {
                controller.hide(WindowInsets.Type.systemBars());
                controller.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
            }
        } else {
            window.getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                    | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | View.SYSTEM_UI_FLAG_LAYOUT_STABLE);
        }
    }

    void exitFullscreen() {
        if (customView == null) {
            return;
        }
        fullscreenHolder.removeView(customView);
        fullscreenHolder.setVisibility(View.GONE);
        customView = null;
        WebChromeClient.CustomViewCallback callback = customViewCallback;
        customViewCallback = null;
        Window window = getWindow();
        window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        if (Build.VERSION.SDK_INT >= 30) {
            WindowInsetsController controller = window.getInsetsController();
            if (controller != null) {
                controller.show(WindowInsets.Type.systemBars());
            }
        } else {
            int light = View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR;
            window.getDecorView().setSystemUiVisibility(ui.dark ? 0 : light);
        }
        if (callback != null) {
            callback.onCustomViewHidden();
        }
    }

    // ------------------------------------------------------------------ divers

    boolean sslAllowed(String host) {
        return host != null && sslAllowedHosts.contains(host);
    }

    void allowSsl(String host) {
        if (host != null) {
            sslAllowedHosts.add(host);
        }
    }

    boolean online() {
        ConnectivityManager manager = getSystemService(ConnectivityManager.class);
        return manager != null && manager.getActiveNetwork() != null;
    }

    /** Identité annoncée aux sites : celle d'un navigateur Chromium ordinaire (les sites refusent souvent les « WebView »). */
    String userAgent(boolean desktop) {
        if (mobileAgent == null) {
            String base;
            try {
                base = WebSettings.getDefaultUserAgent(this);
            } catch (RuntimeException e) {
                base = "Mozilla/5.0 (Linux; Android " + Build.VERSION.RELEASE + ") AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36";
            }
            mobileAgent = base.replace("; wv)", ")").replace(" Version/4.0", "");
            Matcher version = Pattern.compile("Chrome/([0-9.]+)").matcher(base);
            desktopAgent = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/" + (version.find() ? version.group(1) : "120.0.0.0") + " Safari/537.36";
        }
        return desktop ? desktopAgent : mobileAgent;
    }

    /** Un réglage a changé : toutes les pages ouvertes le prennent en compte. */
    void settingsChanged() {
        for (Tab tab : tabs) {
            tab.applySettings();
        }
        if (wantsDark() != ui.dark) {
            applyTheme();
        }
    }

    private void networkChanged(int state) {
        if (homeView != null) {
            homeView.network(state);
        }
        for (Overlay overlay : overlays) {
            if (overlay instanceof SettingsPanel) {
                overlay.refresh();
            }
        }
        // Le réseau CongoNet vient d'être trouvé : la page CongoNet restée en échec se recharge toute seule.
        Tab tab = current;
        if (state == Reseau.CONNECTED && tab != null && !tab.home && tab.failure != null && tab.failure.congoNet && !tab.failure.certificate) {
            tab.reload();
        }
    }

    void refreshHome() {
        if (homeView != null && current != null && current.home) {
            homeView.refresh();
        }
    }
}
