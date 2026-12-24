package cd.congo.search;

import android.app.role.RoleManager;
import android.content.Intent;
import android.os.Build;
import android.provider.Settings;
import android.text.InputType;
import android.view.View;
import android.webkit.CookieManager;
import android.webkit.WebStorage;
import android.webkit.WebView;
import android.webkit.WebViewDatabase;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Switch;
import android.widget.TextView;
import android.widget.Toast;

/** Paramètres du navigateur. Chaque réglage s'applique tout de suite, sans bouton « Enregistrer ». */
final class SettingsPanel extends Panel {
    private static final int[] ZOOMS = {85, 100, 115, 130, 150, 175, 200};
    private static final String[][] THEMES = {{"systeme", "Comme le téléphone"}, {"clair", "Clair"}, {"sombre", "Sombre"}};
    private static final int REQUEST_ROLE = 71;

    private final LinearLayout list;

    SettingsPanel(MainActivity activity) {
        super(activity, "Paramètres");
        ScrollView scroll = new ScrollView(a);
        list = Ui.column(a);
        list.setPadding(0, Ui.dp(4), 0, Ui.dp(28));
        scroll.addView(list, new FrameLayout.LayoutParams(Ui.MATCH, Ui.WRAP));
        body.addView(scroll, Ui.fp(Ui.MATCH, Ui.MATCH));
        refresh();
    }

    @Override
    void refresh() {
        Store store = a.store;
        list.removeAllViews();

        section("Recherche");
        String engine = store.setting("moteur", "congo");
        row(R.drawable.ic_search, "Moteur de recherche", Urls.engineName(engine), () -> {
            String[] names = new String[Urls.ENGINES.length];
            int selected = 0;
            for (int i = 0; i < names.length; i++) {
                names[i] = Urls.ENGINES[i][1] + (i == 0 ? " (réseau CongoNet)" : "");
                if (Urls.ENGINES[i][0].equals(engine)) {
                    selected = i;
                }
            }
            a.menus.choose("Moteur de recherche", names, selected, index -> {
                store.set("moteur", Urls.ENGINES[index][0]);
                refresh();
            });
        });

        section("Apparence");
        String theme = store.setting("theme", "systeme");
        String themeName = THEMES[0][1];
        int themeIndex = 0;
        for (int i = 0; i < THEMES.length; i++) {
            if (THEMES[i][0].equals(theme)) {
                themeName = THEMES[i][1];
                themeIndex = i;
            }
        }
        if (a.privateMode) {
            row(R.drawable.ic_theme, "Thème", "La navigation privée est toujours sombre", null);
        } else {
            final int current = themeIndex;
            row(R.drawable.ic_theme, "Thème", themeName, () -> {
                String[] names = new String[THEMES.length];
                for (int i = 0; i < names.length; i++) {
                    names[i] = THEMES[i][1];
                }
                a.menus.choose("Thème", names, current, index -> {
                    store.set("theme", THEMES[index][0]);
                    a.settingsChanged();
                    if (!attached) {
                        // Le changement de thème a reconstruit l'écran : on revient aux paramètres.
                        new SettingsPanel(a).show();
                    } else {
                        refresh();
                    }
                });
            });
        }
        int zoom = store.number("zoom", 100);
        row(R.drawable.ic_text_size, "Taille du texte des pages", zoom + " %", () -> {
            String[] names = new String[ZOOMS.length];
            int selected = 1;
            for (int i = 0; i < ZOOMS.length; i++) {
                names[i] = ZOOMS[i] + " %" + (ZOOMS[i] == 100 ? " (normale)" : "");
                if (ZOOMS[i] == zoom) {
                    selected = i;
                }
            }
            a.menus.choose("Taille du texte des pages", names, selected, index -> {
                store.set("zoom", String.valueOf(ZOOMS[index]));
                a.settingsChanged();
                refresh();
            });
        });
        toggle(R.drawable.ic_theme, "Assombrir toutes les pages", "En thème sombre, assombrit aussi les sites qui n'ont pas de version sombre", "pages_sombres", false);

        section("Confidentialité");
        toggle(R.drawable.ic_shield, "Bloquer les publicités et les traqueurs", AdBlocker.size() + " domaines de publicité et de pistage sont bloqués", "bloqueur", true);
        toggle(R.drawable.ic_cookie, "Bloquer les cookies tiers", "Empêche les sites de vous suivre d'un site à l'autre", "cookies_tiers", true);
        row(R.drawable.ic_trash, "Effacer les données de navigation", "Historique, cookies, cache, autorisations", () -> clearDataSheet(a, this::refresh));

        section("Sites");
        toggle(R.drawable.ic_code, "JavaScript", "Nécessaire à la plupart des sites", "javascript", true);
        row(R.drawable.ic_camera, "Autorisations des sites", "Caméra, micro, position, exceptions du bloqueur", () -> a.menus.confirm("Réinitialiser les autorisations ?",
                "Les sites devront redemander l'accès à la caméra, au micro et à la position. Les exceptions du bloqueur sont aussi retirées.", "Réinitialiser", () -> {
                    store.clearPermissions();
                    Toast.makeText(a, "Autorisations réinitialisées", Toast.LENGTH_SHORT).show();
                }, null));

        section("Réseau CongoNet");
        int state = Reseau.state();
        String server = Reseau.server();
        String manual = Reseau.manualServer();
        String detail = state == Reseau.CONNECTED ? "Connecté · " + server + (manual.isEmpty() ? " (trouvé automatiquement)" : " (adresse saisie)")
                : state == Reseau.SEARCHING ? "Recherche du serveur…"
                : manual.isEmpty() ? "Introuvable sur ce réseau" : "Injoignable à l'adresse " + manual;
        row(R.drawable.ic_network, "Serveur CongoNet", detail, this::congoNetSheet);

        section("Application");
        if (!a.privateMode) {
            row(R.drawable.ic_globe, "Navigateur par défaut", isDefaultBrowser() ? "CongoSearch ouvre les liens des autres applications" : "Faire de CongoSearch le navigateur du téléphone", this::askDefaultBrowser);
        }
        String version = "1.0.0";
        try {
            version = a.getPackageManager().getPackageInfo(a.getPackageName(), 0).versionName;
        } catch (Exception ignored) {
            // Version par défaut.
        }
        String engineVersion = Tab.engineVersion(a);
        row(R.drawable.ic_info, "CongoSearch " + version, "Navigateur du réseau CongoNet" + (engineVersion.isEmpty() ? "" : " · moteur Chromium " + engineVersion), null);
    }

    private void section(String name) {
        TextView title = ui.labelBold(a, name, 13, ui.accent);
        title.setPadding(Ui.dp(22), Ui.dp(22), Ui.dp(22), Ui.dp(6));
        list.addView(title, Ui.lp(Ui.MATCH, Ui.WRAP));
    }

    private LinearLayout row(int icon, String label, String detail, Runnable action) {
        LinearLayout row = Sheet.row(a, ui, icon, ui.text2, label, detail, null);
        if (action != null) {
            row.setOnClickListener(v -> action.run());
        } else {
            row.setClickable(false);
            row.setFocusable(false);
            row.setBackground(null);
        }
        list.addView(row, Ui.lp(Ui.MATCH, Ui.WRAP));
        return row;
    }

    private void toggle(int icon, String label, String detail, String key, boolean fallback) {
        Switch control = new Switch(a);
        control.setChecked(a.store.flag(key, fallback));
        control.setClickable(false);
        control.setFocusable(false);
        LinearLayout row = Sheet.row(a, ui, icon, ui.text2, label, detail, control);
        row.setContentDescription(label + (control.isChecked() ? ", activé" : ", désactivé"));
        row.setOnClickListener(v -> {
            boolean on = !control.isChecked();
            control.setChecked(on);
            a.store.setFlag(key, on);
            row.setContentDescription(label + (on ? ", activé" : ", désactivé"));
            a.settingsChanged();
        });
        list.addView(row, Ui.lp(Ui.MATCH, Ui.WRAP));
    }

    // ------------------------------------------------------------------ serveur CongoNet

    /** État du réseau CongoNet et adresse du serveur : automatique par défaut, saisie à la main en dépannage. */
    void congoNetSheet() {
        Sheet sheet = new Sheet(a);
        sheet.title("Serveur CongoNet");
        int state = Reseau.state();
        String server = Reseau.server();
        String status = state == Reseau.CONNECTED ? "Connecté au serveur " + server + "."
                : state == Reseau.SEARCHING ? "Recherche du serveur en cours…" : "Aucun serveur CongoNet trouvé sur ce réseau.";
        sheet.message(status + "\n\nCongoSearch trouve le serveur tout seul quand le téléphone est sur le Wi-Fi du réseau CongoNet. "
                + "Ne saisissez une adresse que si on vous l'a indiquée (exemple : 192.168.1.10 ou 192.168.1.10:443).");
        EditText field = a.menus.input("Adresse du serveur (vide : automatique)", Reseau.manualServer(), false);
        field.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        sheet.content.addView(field, Ui.lpm(Ui.MATCH, Ui.dp(50), Ui.dp(22), Ui.dp(4), Ui.dp(22), Ui.dp(6)));
        sheet.buttons("Rechercher à nouveau", () -> {
            Reseau.retry();
            Toast.makeText(a, "Recherche du serveur CongoNet…", Toast.LENGTH_SHORT).show();
            refreshLater();
        }, "Enregistrer", () -> {
            String value = field.getText().toString().trim();
            if (!value.isEmpty() && !value.matches("[0-9]{1,3}(\\.[0-9]{1,3}){3}(:[0-9]{1,5})?")) {
                Toast.makeText(a, "Adresse attendue : quatre nombres séparés par des points, par exemple 192.168.1.10", Toast.LENGTH_LONG).show();
                return;
            }
            Reseau.setManualServer(value);
            Toast.makeText(a, value.isEmpty() ? "Recherche automatique du serveur" : "Adresse enregistrée", Toast.LENGTH_SHORT).show();
            refreshLater();
        });
        sheet.show();
    }

    private void refreshLater() {
        if (attached) {
            refresh();
            a.handler.postDelayed(() -> {
                if (attached) {
                    refresh();
                }
            }, 2500);
        }
    }

    // ------------------------------------------------------------------ navigateur par défaut

    private boolean isDefaultBrowser() {
        if (Build.VERSION.SDK_INT >= 29) {
            RoleManager roles = a.getSystemService(RoleManager.class);
            return roles != null && roles.isRoleHeld(RoleManager.ROLE_BROWSER);
        }
        Intent probe = new Intent(Intent.ACTION_VIEW, android.net.Uri.parse("https://congo.cd/"));
        android.content.pm.ResolveInfo info = a.getPackageManager().resolveActivity(probe, android.content.pm.PackageManager.MATCH_DEFAULT_ONLY);
        return info != null && info.activityInfo != null && a.getPackageName().equals(info.activityInfo.packageName);
    }

    private void askDefaultBrowser() {
        try {
            if (Build.VERSION.SDK_INT >= 29) {
                RoleManager roles = a.getSystemService(RoleManager.class);
                if (roles != null && roles.isRoleAvailable(RoleManager.ROLE_BROWSER) && !roles.isRoleHeld(RoleManager.ROLE_BROWSER)) {
                    a.startActivityForResult(roles.createRequestRoleIntent(RoleManager.ROLE_BROWSER), REQUEST_ROLE);
                    return;
                }
            }
            a.startActivity(new Intent(Settings.ACTION_MANAGE_DEFAULT_APPS_SETTINGS));
        } catch (RuntimeException e) {
            Toast.makeText(a, "Ouvrez les réglages d'Android, puis « Applications par défaut ».", Toast.LENGTH_LONG).show();
        }
    }

    // ------------------------------------------------------------------ effacer les données

    /** « Effacer les données de navigation » : on coche ce qui doit partir. */
    static void clearDataSheet(MainActivity a, Runnable done) {
        Ui ui = a.ui;
        Sheet sheet = new Sheet(a);
        sheet.title("Effacer les données de navigation");
        final long[] periods = {3600L * 1000, 24L * 3600 * 1000, 7L * 24 * 3600 * 1000, 0};
        final String[] periodNames = {"Dernière heure", "Dernières 24 heures", "7 derniers jours", "Toute la période"};
        final int[] period = {3};

        final CheckBox history = check(a, "Historique de navigation", true);
        sheet.add(padded(a, history));
        LinearLayout periodRow = Sheet.row(a, ui, 0, 0, "Période de l'historique à effacer", periodNames[period[0]], null);
        periodRow.setPadding(Ui.dp(58), Ui.dp(2), Ui.dp(16), Ui.dp(6));
        periodRow.setMinimumHeight(Ui.dp(48));
        final TextView periodValue = (TextView) ((LinearLayout) periodRow.getChildAt(0)).getChildAt(1);
        periodValue.setTextColor(ui.accent);
        periodRow.setOnClickListener(v -> a.menus.choose("Période de l'historique à effacer", periodNames, period[0], index -> {
            period[0] = index;
            periodValue.setText(periodNames[index]);
        }));
        sheet.add(periodRow);
        final CheckBox cookies = check(a, "Cookies et données des sites (vous serez déconnecté des sites)", false);
        final CheckBox cache = check(a, "Images et fichiers en cache", true);
        final CheckBox permissions = check(a, "Autorisations accordées aux sites", false);
        final CheckBox downloads = check(a, "Liste des téléchargements (les fichiers restent)", false);
        sheet.add(padded(a, cookies)).add(padded(a, cache)).add(padded(a, permissions)).add(padded(a, downloads));
        TextView note = ui.label(a, a.privateMode ? "Les cookies et le cache concernés sont ceux de la navigation privée." : "Les cookies et le cache sont toujours effacés en entier, quelle que soit la période.", 12, ui.text3);
        note.setPadding(Ui.dp(22), Ui.dp(6), Ui.dp(22), Ui.dp(4));
        sheet.add(note);
        sheet.buttons("Annuler", null, "Effacer", () -> {
            if (history.isChecked()) {
                long since = periods[period[0]] == 0 ? 0 : System.currentTimeMillis() - periods[period[0]];
                a.store.clearHistory(since);
                if (since == 0) {
                    Favicons.clear(a);
                }
            }
            if (cookies.isChecked()) {
                try {
                    CookieManager.getInstance().removeAllCookies(null);
                    CookieManager.getInstance().flush();
                    WebStorage.getInstance().deleteAllData();
                    WebViewDatabase.getInstance(a).clearHttpAuthUsernamePassword();
                } catch (RuntimeException ignored) {
                    // Rien à effacer.
                }
            }
            if (cache.isChecked()) {
                try {
                    // Le cache est commun à toutes les pages : une WebView suffit pour le vider.
                    WebView any = a.current() != null && a.current().web != null ? a.current().web : null;
                    if (any != null) {
                        any.clearCache(true);
                    } else {
                        WebView temporary = new WebView(a);
                        temporary.clearCache(true);
                        temporary.destroy();
                    }
                } catch (RuntimeException ignored) {
                    // Cache déjà vide.
                }
            }
            if (permissions.isChecked()) {
                a.store.clearPermissions();
            }
            if (downloads.isChecked()) {
                a.store.clearDownloads();
            }
            a.refreshHome();
            Toast.makeText(a, "Données effacées", Toast.LENGTH_SHORT).show();
            if (done != null) {
                done.run();
            }
        });
        sheet.show();
    }

    private static CheckBox check(MainActivity a, String label, boolean checked) {
        CheckBox box = new CheckBox(a);
        box.setText(label);
        box.setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, 16);
        box.setTextColor(a.ui.text);
        box.setChecked(checked);
        box.setMinHeight(Ui.dp(48));
        box.setPadding(Ui.dp(12), 0, Ui.dp(16), 0);
        box.setButtonTintList(Menus.tint(a.ui.accent));
        return box;
    }

    private static View padded(MainActivity a, View view) {
        FrameLayout frame = new FrameLayout(a);
        frame.setPadding(Ui.dp(14), 0, Ui.dp(14), 0);
        frame.addView(view, Ui.fp(Ui.MATCH, Ui.WRAP));
        return frame;
    }
}
