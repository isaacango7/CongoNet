package cd.congo.search;

import android.content.Context;
import android.content.Intent;
import android.content.pm.ShortcutInfo;
import android.content.pm.ShortcutManager;
import android.content.res.ColorStateList;
import android.graphics.Bitmap;
import android.graphics.drawable.Icon;
import android.net.Uri;
import android.net.http.SslCertificate;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.Message;
import android.print.PrintAttributes;
import android.print.PrintManager;
import android.text.InputType;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.inputmethod.EditorInfo;
import android.webkit.HttpAuthHandler;
import android.webkit.JsPromptResult;
import android.webkit.JsResult;
import android.webkit.WebView;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.Switch;
import android.widget.TextView;
import android.widget.Toast;

import java.security.MessageDigest;
import java.security.cert.X509Certificate;
import java.text.DateFormat;
import java.util.Locale;

/** Les feuilles du navigateur : menu principal, informations sur le site, menu des liens, questions des pages. */
final class Menus {
    private final MainActivity a;

    Menus(MainActivity activity) {
        a = activity;
    }

    // ------------------------------------------------------------------ menu principal

    /** Menu en grille, en bas de l'écran : seize actions sous le pouce, sans défilement. */
    void mainMenu() {
        final Tab tab = a.current();
        if (tab == null) {
            return;
        }
        Ui ui = a.ui;
        Sheet sheet = new Sheet(a);
        boolean page = !tab.home && Urls.isHttp(tab.url);
        boolean bookmarked = page && a.store.isBookmarked(tab.url);

        if (page) {
            LinearLayout head = Ui.row(a);
            head.setPadding(Ui.dp(22), Ui.dp(6), Ui.dp(22), Ui.dp(10));
            ImageView icon = new ImageView(a);
            if (tab.favicon != null) {
                icon.setImageBitmap(tab.favicon);
            } else {
                icon.setImageDrawable(Favicons.drawable(a, Urls.host(tab.url)));
            }
            head.addView(icon, Ui.lpm(Ui.dp(22), Ui.dp(22), 0, 0, Ui.dp(14), 0));
            LinearLayout texts = Ui.column(a);
            TextView title = ui.labelBold(a, tab.titleOrUrl(), 15, ui.text);
            Ui.oneLine(title);
            texts.addView(title, Ui.lp(Ui.MATCH, Ui.WRAP));
            TextView host = ui.label(a, Urls.site(Urls.host(tab.url)), 13, ui.text2);
            Ui.oneLine(host);
            texts.addView(host, Ui.lpm(Ui.MATCH, Ui.WRAP, 0, Ui.dp(3), 0, 0));
            head.addView(texts, Ui.lp(0, Ui.WRAP, 1));
            sheet.add(head);
        }

        int blocked = tab.blockedCount();
        Object[][] tiles = {
                {R.drawable.ic_back, "Précédent", tab.canGoBack(), false, (Runnable) () -> tab.goBack()},
                {R.drawable.ic_forward, "Suivant", tab.canGoForward(), false, (Runnable) tab::goForward},
                {R.drawable.ic_home, "Accueil", !tab.home, false, (Runnable) tab::showHome},
                {R.drawable.ic_share, "Partager", page, false, (Runnable) () -> a.share(tab.url, tab.title)},

                {bookmarked ? R.drawable.ic_star_full : R.drawable.ic_star, bookmarked ? "Retirer des favoris" : "Ajouter aux favoris", page, bookmarked, (Runnable) () -> toggleBookmark(tab)},
                {R.drawable.ic_bookmark, "Favoris", true, false, (Runnable) () -> new ListPanels.BookmarksPanel(a).show()},
                {R.drawable.ic_history, "Historique", true, false, (Runnable) () -> new ListPanels.HistoryPanel(a).show()},
                {R.drawable.ic_download, "Téléchargements", true, false, (Runnable) () -> new ListPanels.DownloadsPanel(a).show()},

                {R.drawable.ic_plus, "Nouvel onglet", true, false, (Runnable) a::openNewHomeTab},
                {a.privateMode ? R.drawable.ic_globe : R.drawable.ic_private, a.privateMode ? "Onglets normaux" : "Navigation privée", true, false, (Runnable) () -> a.switchMode(!a.privateMode, null)},
                {R.drawable.ic_search, "Rechercher dans la page", page, false, (Runnable) a::startFind},
                {R.drawable.ic_desktop, "Version ordinateur", page, tab.desktop, (Runnable) () -> {
                    tab.setDesktop(!tab.desktop);
                    Toast.makeText(a, tab.desktop ? "Version pour ordinateur demandée" : "Version mobile demandée", Toast.LENGTH_SHORT).show();
                }},

                {R.drawable.ic_shield, blocked > 0 ? blocked + (blocked > 1 ? " bloqués" : " bloqué") : "Protection", page, page && tab.shieldActive(), (Runnable) () -> siteInfo(tab)},
                {R.drawable.ic_add_home, "Écran d'accueil", page, false, (Runnable) () -> addToHomeScreen(tab)},
                {R.drawable.ic_print, "Imprimer", page && tab.web != null, false, (Runnable) () -> print(tab)},
                {R.drawable.ic_settings, "Paramètres", true, false, (Runnable) () -> new SettingsPanel(a).show()},
        };
        LinearLayout line = null;
        for (int i = 0; i < tiles.length; i++) {
            if (i % 4 == 0) {
                line = Ui.row(a);
                line.setGravity(Gravity.TOP);
                line.setPadding(Ui.dp(8), 0, Ui.dp(8), 0);
                sheet.add(line);
            }
            line.addView(tile(sheet, (Integer) tiles[i][0], (String) tiles[i][1], (Boolean) tiles[i][2], (Boolean) tiles[i][3], (Runnable) tiles[i][4]), Ui.lp(0, Ui.WRAP, 1));
        }
        sheet.show();
    }

    private View tile(Sheet sheet, int icon, String label, boolean enabled, boolean active, Runnable action) {
        Ui ui = a.ui;
        LinearLayout tile = Ui.column(a);
        tile.setGravity(Gravity.CENTER_HORIZONTAL);
        tile.setPadding(Ui.dp(2), Ui.dp(12), Ui.dp(2), Ui.dp(8));
        tile.setMinimumHeight(Ui.dp(80));
        ImageView image = ui.icon(a, icon, active ? ui.accent : ui.text);
        tile.addView(image, Ui.lp(Ui.dp(24), Ui.dp(24)));
        // Césure permise au bon endroit pour le seul mot plus large que sa case.
        TextView text = ui.label(a, label.replace("Téléchargements", "Téléchar\u00ADgements"), 12, active ? ui.accent : ui.text2);
        text.setHyphenationFrequency(android.text.Layout.HYPHENATION_FREQUENCY_NORMAL);
        text.setGravity(Gravity.CENTER);
        text.setMaxLines(2);
        text.setLineSpacing(Ui.dp(1), 1f);
        tile.addView(text, Ui.lpm(Ui.MATCH, Ui.WRAP, 0, Ui.dp(8), 0, 0));
        tile.setContentDescription(label + (active ? ", activé" : ""));
        if (enabled) {
            tile.setBackground(ui.pressable(0, 14));
            tile.setClickable(true);
            tile.setFocusable(true);
            tile.setOnClickListener(v -> {
                sheet.dismiss();
                action.run();
            });
        } else {
            tile.setAlpha(0.35f);
        }
        return tile;
    }

    private void toggleBookmark(Tab tab) {
        if (a.store.isBookmarked(tab.url)) {
            a.store.removeBookmark(tab.url);
            Toast.makeText(a, "Retiré des favoris", Toast.LENGTH_SHORT).show();
        } else {
            a.store.addBookmark(tab.url, tab.title);
            Toast.makeText(a, "Ajouté aux favoris", Toast.LENGTH_SHORT).show();
        }
    }

    private void print(Tab tab) {
        try {
            PrintManager manager = (PrintManager) a.getSystemService(Context.PRINT_SERVICE);
            String name = tab.titleOrUrl();
            manager.print(name, tab.web.createPrintDocumentAdapter(name), new PrintAttributes.Builder().build());
        } catch (RuntimeException e) {
            Toast.makeText(a, "Impression impossible sur cet appareil", Toast.LENGTH_LONG).show();
        }
    }

    private void addToHomeScreen(Tab tab) {
        ShortcutManager manager = a.getSystemService(ShortcutManager.class);
        if (manager == null || !manager.isRequestPinShortcutSupported()) {
            Toast.makeText(a, "L'écran d'accueil de ce téléphone n'accepte pas les raccourcis.", Toast.LENGTH_LONG).show();
            return;
        }
        final String url = tab.url;
        final Bitmap favicon = tab.favicon;
        prompt("Ajouter à l'écran d'accueil", "Nom du raccourci", tab.titleOrUrl(), "Ajouter", name -> {
            String label = name.trim().isEmpty() ? Urls.site(Urls.host(url)) : name.trim();
            Intent intent = new Intent(a, MainActivity.class).setAction(Intent.ACTION_VIEW).setData(Uri.parse(url)).putExtra(MainActivity.EXTRA_INTERNAL, true);
            Icon icon = favicon != null && favicon.getWidth() >= 48
                    ? Icon.createWithBitmap(Bitmap.createScaledBitmap(favicon, 192, 192, true))
                    : Icon.createWithResource(a, R.mipmap.ic_launcher);
            ShortcutInfo info = new ShortcutInfo.Builder(a, "page-" + Integer.toHexString(url.hashCode()))
                    .setShortLabel(label.length() > 24 ? label.substring(0, 24) : label)
                    .setLongLabel(label)
                    .setIcon(icon)
                    .setIntent(intent)
                    .build();
            try {
                manager.requestPinShortcut(info, null);
            } catch (RuntimeException e) {
                Toast.makeText(a, "Raccourci impossible à créer", Toast.LENGTH_LONG).show();
            }
        });
    }

    // ------------------------------------------------------------------ petits menus

    /** Appui long sur la barre d'adresse. */
    void addressMenu(Tab tab) {
        Sheet sheet = new Sheet(a);
        TextView address = a.ui.label(a, tab.url, 14, a.ui.text2);
        address.setPadding(Ui.dp(22), Ui.dp(8), Ui.dp(22), Ui.dp(8));
        address.setMaxLines(3);
        address.setTextIsSelectable(true);
        sheet.add(address);
        sheet.item(R.drawable.ic_copy, "Copier l'adresse", () -> a.copy(tab.url, "Adresse copiée"));
        sheet.item(R.drawable.ic_share, "Partager", () -> a.share(tab.url, tab.title));
        sheet.item(R.drawable.ic_edit, "Modifier l'adresse", a::startEditing);
        sheet.show();
    }

    /** Appui long sur le bouton des onglets. */
    void tabsMenu() {
        Sheet sheet = new Sheet(a);
        sheet.item(R.drawable.ic_plus, a.privateMode ? "Nouvel onglet privé" : "Nouvel onglet", a::openNewHomeTab);
        sheet.item(a.privateMode ? R.drawable.ic_globe : R.drawable.ic_private, a.privateMode ? "Revenir aux onglets normaux" : "Navigation privée", () -> a.switchMode(!a.privateMode, null));
        sheet.item(R.drawable.ic_close, "Fermer cet onglet", () -> {
            if (a.current() != null) {
                a.closeTab(a.current());
            }
        });
        sheet.show();
    }

    /** Actions sur une adresse connue (raccourci de l'accueil, favori, ligne d'historique). */
    void linkActions(String name, String url, boolean removableFromTopSites) {
        Sheet sheet = new Sheet(a);
        sheet.title(name);
        TextView address = a.ui.label(a, Urls.display(url), 13, a.ui.text2);
        address.setPadding(Ui.dp(22), 0, Ui.dp(22), Ui.dp(8));
        Ui.oneLine(address);
        sheet.add(address);
        sheet.item(R.drawable.ic_open_new, "Ouvrir dans un nouvel onglet", () -> {
            a.closeOverlays();
            a.openInNewTab(url, null, true);
        });
        if (!a.privateMode) {
            sheet.item(R.drawable.ic_private, "Ouvrir en navigation privée", () -> a.switchMode(true, url));
        }
        sheet.item(R.drawable.ic_copy, "Copier le lien", () -> a.copy(url, "Lien copié"));
        sheet.item(R.drawable.ic_share, "Partager", () -> a.share(url, name));
        if (removableFromTopSites) {
            sheet.item(R.drawable.ic_trash, "Retirer des plus visités", "Efface ce site de l'historique", () -> {
                a.store.deleteHost(Urls.host(url));
                a.refreshHome();
            });
        }
        sheet.show();
    }

    /** Appui long dans la page : menu du lien ou de l'image touchés. Faux s'il n'y a ni l'un ni l'autre (sélection de texte). */
    boolean pageContextMenu(Tab tab) {
        if (tab.web == null) {
            return false;
        }
        WebView.HitTestResult hit = tab.web.getHitTestResult();
        int type = hit.getType();
        String extra = hit.getExtra();
        if (extra == null) {
            return false;
        }
        if (type == WebView.HitTestResult.SRC_ANCHOR_TYPE) {
            linkMenu(tab, extra, null);
            return true;
        }
        if (type == WebView.HitTestResult.IMAGE_TYPE) {
            linkMenu(tab, null, extra);
            return true;
        }
        if (type == WebView.HitTestResult.SRC_IMAGE_ANCHOR_TYPE) {
            // Image dans un lien : l'adresse du lien se demande à la page.
            final String image = extra;
            Handler handler = new Handler(Looper.getMainLooper()) {
                @Override
                public void handleMessage(Message message) {
                    String href = message.getData().getString("url");
                    linkMenu(tab, href, image);
                }
            };
            tab.web.requestFocusNodeHref(handler.obtainMessage());
            return true;
        }
        return false;
    }

    private void linkMenu(Tab tab, String link, String image) {
        if (a.current() != tab || a.topOverlay() != null) {
            return;
        }
        boolean hasLink = link != null && !link.isEmpty() && !link.startsWith("javascript:");
        boolean hasImage = image != null && !image.isEmpty();
        if (!hasLink && !hasImage) {
            return;
        }
        Sheet sheet = new Sheet(a);
        TextView address = a.ui.label(a, hasLink ? link : image, 13, a.ui.text2);
        address.setPadding(Ui.dp(22), Ui.dp(8), Ui.dp(22), Ui.dp(8));
        address.setMaxLines(2);
        address.setEllipsize(android.text.TextUtils.TruncateAt.END);
        sheet.add(address);
        if (hasLink && Urls.isHttp(link)) {
            sheet.item(R.drawable.ic_open_new, "Ouvrir dans un nouvel onglet", () -> a.openInNewTab(link, tab, true));
            sheet.item(R.drawable.ic_plus, "Ouvrir en arrière-plan", () -> a.openInNewTab(link, tab, false));
            if (!a.privateMode) {
                sheet.item(R.drawable.ic_private, "Ouvrir en navigation privée", () -> a.switchMode(true, link));
            }
        }
        if (hasLink) {
            sheet.item(R.drawable.ic_copy, "Copier le lien", () -> a.copy(link, "Lien copié"));
            sheet.item(R.drawable.ic_share, "Partager le lien", () -> a.share(link, null));
        }
        if (hasLink && Urls.isHttp(link)) {
            sheet.item(R.drawable.ic_download, "Télécharger le lien", () -> a.download(link, null, null, null, -1, tab.url));
        }
        if (hasImage) {
            if (hasLink) {
                sheet.separator();
            }
            if (Urls.isHttp(image) || image.startsWith("data:")) {
                sheet.item(R.drawable.ic_image, "Enregistrer l'image", () -> a.download(image, null, null, null, -1, tab.url));
            }
            if (Urls.isHttp(image)) {
                sheet.item(R.drawable.ic_open_new, "Ouvrir l'image dans un nouvel onglet", () -> a.openInNewTab(image, tab, true));
                sheet.item(R.drawable.ic_copy, "Copier l'adresse de l'image", () -> a.copy(image, "Adresse copiée"));
            }
        }
        sheet.show();
    }

    // ------------------------------------------------------------------ informations sur le site

    void siteInfo(Tab tab) {
        if (tab.home) {
            return;
        }
        Ui ui = a.ui;
        Sheet sheet = new Sheet(a);
        String host = Urls.host(tab.url);
        String origin = Urls.origin(tab.url);
        sheet.title(host.isEmpty() ? "Cette page" : Urls.site(host));

        int security = tab.security();
        SslCertificate certificate = tab.web == null ? null : tab.web.getCertificate();
        int icon;
        int tint;
        String headline;
        String text;
        if (security == Tab.SECURITY_SECURE) {
            icon = R.drawable.ic_lock;
            tint = ui.ok;
            headline = "Connexion sécurisée";
            text = Reseau.isCongoHost(host)
                    ? "Site du réseau CongoNet. Ce que vous lui envoyez est chiffré, et son certificat est reconnu par CongoSearch."
                    : "Ce que vous envoyez à ce site (mots de passe, messages, paiements) est chiffré, et son certificat est valide.";
        } else if (security == Tab.SECURITY_INSECURE) {
            icon = R.drawable.ic_warning;
            tint = ui.warn;
            headline = "Non sécurisé";
            text = "Ce site n'utilise pas de connexion chiffrée : ce que vous lui envoyez peut être lu par d'autres sur le réseau. N'y saisissez ni mot de passe ni carte bancaire.";
        } else if (security == Tab.SECURITY_BROKEN) {
            icon = R.drawable.ic_warning;
            tint = ui.danger;
            headline = "Connexion dangereuse";
            text = "Le certificat de ce site n'est pas reconnu. Quelqu'un peut lire ou modifier ce que vous échangez avec lui.";
        } else if (security == Tab.SECURITY_PENDING) {
            icon = R.drawable.ic_globe;
            tint = ui.text2;
            headline = tab.failure != null ? "Page non reçue" : "Connexion en cours";
            text = tab.failure != null ? "Le site n'a pas répondu : il n'y a pas de connexion à vérifier." : "La page n'est pas encore arrivée : la connexion sera vérifiée à sa réception.";
        } else {
            icon = R.drawable.ic_info;
            tint = ui.text2;
            headline = "Page interne";
            text = "Cette page ne vient pas d'un site web.";
        }
        LinearLayout row = Sheet.row(a, ui, icon, tint, headline, text, null);
        row.setClickable(false);
        row.setBackground(null);
        ((TextView) ((LinearLayout) row.getChildAt(1)).getChildAt(1)).setMaxLines(6);
        sheet.add(row);

        if (certificate != null && tab.url.startsWith("https://")) {
            final SslCertificate shown = certificate;
            final boolean valid = security == Tab.SECURITY_SECURE;
            String issuer = shown.getIssuedBy() == null ? "" : firstNonEmpty(shown.getIssuedBy().getOName(), shown.getIssuedBy().getCName());
            sheet.item(R.drawable.ic_file, "Certificat", issuer.isEmpty() ? "Voir le détail" : "Délivré par " + issuer, () -> certificate(shown, host, valid));
        }

        if (Urls.isHttp(tab.url)) {
            sheet.separator();
            boolean global = a.store.flag("bloqueur", true);
            Switch toggle = new Switch(a);
            toggle.setChecked(global && a.store.permission(host, Store.SHIELD) != 0);
            toggle.setEnabled(global);
            toggle.setClickable(false);
            int count = tab.blockedCount();
            String detail = !global ? "Le bloqueur est désactivé dans les paramètres."
                    : count == 0 ? "Aucune publicité ni traqueur bloqué sur cette page."
                    : count == 1 ? "1 publicité ou traqueur bloqué sur cette page." : count + " publicités et traqueurs bloqués sur cette page.";
            LinearLayout shield = Sheet.row(a, ui, R.drawable.ic_shield, ui.text2, "Bloquer les publicités et les traqueurs", detail, toggle);
            if (global) {
                shield.setOnClickListener(v -> {
                    boolean on = !toggle.isChecked();
                    toggle.setChecked(on);
                    a.store.setPermission(host, Store.SHIELD, on ? -1 : 0);
                    sheet.dismiss();
                    tab.reload();
                });
            }
            sheet.add(shield);

            String[][] kinds = {{Store.CAMERA, "Caméra"}, {Store.MIC, "Micro"}, {Store.LOCATION, "Position"}};
            int[] icons = {R.drawable.ic_camera, R.drawable.ic_mic, R.drawable.ic_location};
            for (int i = 0; i < kinds.length; i++) {
                final String kind = kinds[i][0];
                int decision = a.store.permission(origin, kind);
                if (decision < 0) {
                    continue;
                }
                sheet.item(icons[i], kinds[i][1] + " : " + (decision == 1 ? "autorisé" : "refusé"), "Toucher pour redemander la prochaine fois", () -> {
                    a.store.setPermission(origin, kind, -1);
                    Toast.makeText(a, "Autorisation réinitialisée", Toast.LENGTH_SHORT).show();
                });
            }
        }
        sheet.separator();
        sheet.item(R.drawable.ic_copy, "Copier l'adresse", () -> a.copy(tab.url, "Adresse copiée"));
        sheet.show();
    }

    private static String firstNonEmpty(String first, String second) {
        return first != null && !first.isEmpty() ? first : (second == null ? "" : second);
    }

    /** Détail d'un certificat : à qui il a été délivré, par qui, jusqu'à quand. */
    void certificate(SslCertificate certificate, String host, boolean valid) {
        if (certificate == null) {
            return;
        }
        Ui ui = a.ui;
        Sheet sheet = new Sheet(a);
        sheet.title("Certificat de " + Urls.site(host));
        DateFormat format = DateFormat.getDateInstance(DateFormat.LONG, Locale.FRANCE);
        StringBuilder to = new StringBuilder();
        if (certificate.getIssuedTo() != null) {
            to.append(firstNonEmpty(certificate.getIssuedTo().getCName(), certificate.getIssuedTo().getDName()));
            String organisation = certificate.getIssuedTo().getOName();
            if (organisation != null && !organisation.isEmpty()) {
                to.append("\n").append(organisation);
            }
        }
        StringBuilder by = new StringBuilder();
        if (certificate.getIssuedBy() != null) {
            by.append(firstNonEmpty(certificate.getIssuedBy().getCName(), certificate.getIssuedBy().getDName()));
            String organisation = certificate.getIssuedBy().getOName();
            if (organisation != null && !organisation.isEmpty() && by.indexOf(organisation) < 0) {
                by.append("\n").append(organisation);
            }
        }
        field(sheet, "Délivré à", to.toString());
        field(sheet, "Délivré par", by.toString());
        if (certificate.getValidNotBeforeDate() != null && certificate.getValidNotAfterDate() != null) {
            field(sheet, "Valable", "du " + format.format(certificate.getValidNotBeforeDate()) + "\nau " + format.format(certificate.getValidNotAfterDate()));
        }
        if (Build.VERSION.SDK_INT >= 29) {
            X509Certificate x509 = certificate.getX509Certificate();
            if (x509 != null) {
                try {
                    byte[] digest = MessageDigest.getInstance("SHA-256").digest(x509.getEncoded());
                    StringBuilder print = new StringBuilder();
                    for (int i = 0; i < digest.length; i++) {
                        print.append(String.format("%02X", digest[i])).append(i == 15 ? "\n" : (i < digest.length - 1 ? ":" : ""));
                    }
                    field(sheet, "Empreinte SHA-256", print.toString());
                } catch (Exception ignored) {
                    // Empreinte indisponible.
                }
            }
        }
        TextView state = ui.labelBold(a, valid ? "Certificat reconnu par CongoSearch" : "Certificat non reconnu", 14, valid ? ui.ok : ui.danger);
        state.setPadding(Ui.dp(22), Ui.dp(10), Ui.dp(22), Ui.dp(8));
        sheet.add(state);
        sheet.show();
    }

    private void field(Sheet sheet, String name, String value) {
        if (value == null || value.isEmpty()) {
            return;
        }
        Ui ui = a.ui;
        LinearLayout box = Ui.column(a);
        box.setPadding(Ui.dp(22), Ui.dp(8), Ui.dp(22), Ui.dp(8));
        box.addView(ui.label(a, name, 12, ui.text2), Ui.lp(Ui.MATCH, Ui.WRAP));
        TextView text = ui.label(a, value, 15, ui.text);
        text.setLineSpacing(Ui.dp(3), 1f);
        text.setTextIsSelectable(true);
        box.addView(text, Ui.lpm(Ui.MATCH, Ui.WRAP, 0, Ui.dp(4), 0, 0));
        sheet.add(box);
    }

    // ------------------------------------------------------------------ questions

    interface TextResult {
        void onText(String text);
    }

    interface Choice {
        void onChoice(int index);
    }

    /** Champ de saisie au style des feuilles. */
    EditText input(String hint, String value, boolean password) {
        Ui ui = a.ui;
        EditText field = new EditText(a);
        field.setBackground(Ui.round(ui.field, 14));
        field.setPadding(Ui.dp(16), 0, Ui.dp(16), 0);
        field.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
        field.setTextColor(ui.text);
        field.setHintTextColor(ui.text3);
        field.setHint(hint);
        field.setSingleLine(true);
        field.setInputType(password ? InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD : InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        field.setImeOptions(EditorInfo.IME_FLAG_NO_EXTRACT_UI);
        if (value != null) {
            field.setText(value);
            field.setSelection(field.getText().length());
        }
        return field;
    }

    private void addInput(Sheet sheet, EditText field) {
        sheet.content.addView(field, Ui.lpm(Ui.MATCH, Ui.dp(50), Ui.dp(22), Ui.dp(8), Ui.dp(22), Ui.dp(6)));
    }

    void confirm(String title, String message, String positive, Runnable onYes, Runnable onNo) {
        Sheet sheet = new Sheet(a);
        sheet.title(title);
        if (message != null) {
            sheet.message(message);
        }
        sheet.onDismiss = onNo;
        sheet.buttons("Annuler", onNo, positive, onYes);
        sheet.show();
    }

    void prompt(String title, String hint, String value, String positive, TextResult result) {
        Sheet sheet = new Sheet(a);
        sheet.title(title);
        EditText field = input(hint, value, false);
        addInput(sheet, field);
        sheet.buttons("Annuler", null, positive, () -> result.onText(field.getText().toString()));
        sheet.show();
        a.showKeyboard(field);
    }

    /** Choix unique dans une liste (réglages). */
    void choose(String title, String[] options, int selected, Choice choice) {
        Ui ui = a.ui;
        Sheet sheet = new Sheet(a);
        sheet.title(title);
        for (int i = 0; i < options.length; i++) {
            final int index = i;
            ImageView check = ui.icon(a, R.drawable.ic_check, ui.accent);
            check.setVisibility(i == selected ? View.VISIBLE : View.INVISIBLE);
            LinearLayout row = Sheet.row(a, ui, 0, 0, options[i], null, check);
            check.getLayoutParams().width = Ui.dp(24);
            check.getLayoutParams().height = Ui.dp(24);
            row.setContentDescription(options[i] + (i == selected ? ", sélectionné" : ""));
            row.setOnClickListener(v -> {
                sheet.dismiss();
                choice.onChoice(index);
            });
            sheet.add(row);
        }
        sheet.show();
    }

    /** alert(), confirm() et prompt() des pages. */
    boolean jsDialog(Tab tab, String pageUrl, String message, String defaultValue, JsResult result, JsPromptResult promptResult, boolean cancellable) {
        if (a.current() != tab || a.isFinishing()) {
            result.cancel();
            return true;
        }
        Sheet sheet = new Sheet(a);
        String site = Urls.site(Urls.host(pageUrl == null ? tab.url : pageUrl));
        sheet.title(site.isEmpty() ? "Cette page indique" : site + " indique");
        if (message != null && !message.isEmpty()) {
            String shown = message.length() > 2000 ? message.substring(0, 2000) + "…" : message;
            TextView body = a.ui.label(a, shown, 15, a.ui.text);
            body.setPadding(Ui.dp(22), Ui.dp(4), Ui.dp(22), Ui.dp(10));
            body.setLineSpacing(Ui.dp(3), 1f);
            sheet.add(body);
        }
        final EditText field = promptResult != null ? input("", defaultValue, false) : null;
        if (field != null) {
            addInput(sheet, field);
        }
        sheet.onDismiss = result::cancel;
        Runnable ok = () -> {
            if (promptResult != null) {
                promptResult.confirm(field.getText().toString());
            } else {
                result.confirm();
            }
        };
        if (cancellable) {
            sheet.buttons("Annuler", result::cancel, "OK", ok);
        } else {
            sheet.onDismiss = result::confirm;
            sheet.buttons(null, null, "OK", ok);
        }
        sheet.show();
        return true;
    }

    /** Identifiant et mot de passe demandés par le serveur (authentification HTTP). */
    void httpAuth(HttpAuthHandler handler, String host, String realm) {
        Sheet sheet = new Sheet(a);
        sheet.title("Connexion à " + Urls.site(host));
        sheet.message("Ce site demande un identifiant et un mot de passe." + (realm == null || realm.isEmpty() ? "" : "\n« " + realm + " »"));
        EditText user = input("Identifiant", "", false);
        EditText password = input("Mot de passe", "", true);
        addInput(sheet, user);
        addInput(sheet, password);
        sheet.onDismiss = handler::cancel;
        sheet.buttons("Annuler", handler::cancel, "Se connecter", () -> handler.proceed(user.getText().toString(), password.getText().toString()));
        sheet.show();
        a.showKeyboard(user);
    }

    /** Petit texte coloré « activé / désactivé » pour les lignes de réglage. */
    static ColorStateList tint(int color) {
        return ColorStateList.valueOf(color);
    }
}
