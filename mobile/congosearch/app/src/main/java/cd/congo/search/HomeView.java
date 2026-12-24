package cd.congo.search;

import android.content.res.ColorStateList;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.text.SpannableString;
import android.text.Spanned;
import android.text.style.ForegroundColorSpan;
import android.view.Gravity;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.util.HashSet;
import java.util.List;
import java.util.Set;

/**
 * Page d'accueil d'un nouvel onglet, dessinée par l'application : la recherche CongoSearch, les services du
 * réseau CongoNet et les sites les plus visités. En navigation privée, elle rappelle ce qui n'est pas gardé.
 */
final class HomeView {
    /** Services du réseau CongoNet : nom, adresse, icône, couleur de la pastille, couleur de l'icône. */
    private static final Object[][] SERVICES = {
            {"Recherche", "https://congo.cd/", R.drawable.ic_search, Ui.AZURE, 0xFFFFFFFF},
            {"CongoChat", "https://congochat.congo.cd/", R.drawable.ic_chat, 0xFF2A8CFF, 0xFFFFFFFF},
            {"MyTube", "https://mytube.congo.cd/", R.drawable.ic_play, Ui.RED, 0xFFFFFFFF},
            {"Compte Congolais", "https://compte.congo.cd/", R.drawable.ic_person, Ui.GREEN, 0xFFFFFFFF},
            {"Console", "https://console.congo.cd/", R.drawable.ic_console, 0xFF334155, 0xFFFFFFFF},
            {"CongoNet", "https://congonet.cd/", R.drawable.ic_star_full, Ui.YELLOW, 0xFF0B2A55},
    };

    final ScrollView view;
    private final MainActivity a;
    private final Ui ui;
    private final LinearLayout column;
    private TextView status;
    private View statusDot;
    private LinearLayout statusChip;
    private LinearLayout topSites;

    HomeView(MainActivity activity) {
        a = activity;
        ui = activity.ui;
        view = new ScrollView(a);
        view.setFillViewport(true);
        view.setBackgroundColor(ui.bg);
        column = Ui.column(a);
        column.setPadding(Ui.dp(20), Ui.dp(14), Ui.dp(20), Ui.dp(24));
        view.addView(column, new FrameLayout.LayoutParams(Ui.MATCH, Ui.WRAP));
        build();
    }

    private void build() {
        // État du réseau CongoNet : un coup d'œil suffit pour savoir si les sites du réseau sont joignables.
        statusChip = Ui.row(a);
        statusChip.setPadding(Ui.dp(12), 0, Ui.dp(14), 0);
        statusChip.setBackground(ui.pressable(ui.surface, 16));
        statusChip.setClickable(true);
        statusChip.setFocusable(true);
        statusDot = new View(a);
        statusChip.addView(statusDot, Ui.lpm(Ui.dp(8), Ui.dp(8), 0, 0, Ui.dp(8), 0));
        status = ui.label(a, "", 13, ui.text2);
        statusChip.addView(status, Ui.lp(Ui.WRAP, Ui.WRAP));
        statusChip.setOnClickListener(v -> {
            if (Reseau.state() == Reseau.CONNECTED) {
                new SettingsPanel(a).show();
            } else {
                Reseau.retry();
            }
        });
        LinearLayout.LayoutParams chipParams = Ui.lp(Ui.WRAP, Ui.dp(32));
        chipParams.gravity = Gravity.CENTER_HORIZONTAL;
        column.addView(statusChip, chipParams);
        network(Reseau.state());

        if (ui.priv) {
            buildPrivateHeader();
        } else {
            buildHeader();
        }

        // Champ de recherche : il ouvre la barre d'adresse, en bas, là où se trouve le clavier.
        LinearLayout search = Ui.row(a);
        search.setBackground(ui.pressable(ui.field, 26));
        search.setPadding(Ui.dp(18), 0, Ui.dp(18), 0);
        search.setClickable(true);
        search.setFocusable(true);
        search.setContentDescription("Rechercher ou saisir une adresse");
        search.addView(ui.icon(a, R.drawable.ic_search, ui.text2), Ui.lpm(Ui.dp(22), Ui.dp(22), 0, 0, Ui.dp(12), 0));
        TextView hint = ui.label(a, ui.priv ? "Rechercher en privé" : "Rechercher sur CongoNet", 16, ui.text3);
        Ui.oneLine(hint);
        search.addView(hint, Ui.lp(0, Ui.WRAP, 1));
        search.setOnClickListener(v -> a.startEditing());
        column.addView(search, Ui.lpm(Ui.MATCH, Ui.dp(52), 0, Ui.dp(22), 0, 0));

        column.addView(section("Services CongoNet"), Ui.lpm(Ui.MATCH, Ui.WRAP, Ui.dp(4), Ui.dp(28), 0, Ui.dp(10)));
        LinearLayout line = null;
        for (int i = 0; i < SERVICES.length; i++) {
            if (i % 3 == 0) {
                line = Ui.row(a);
                line.setGravity(Gravity.TOP);
                column.addView(line, Ui.lpm(Ui.MATCH, Ui.WRAP, 0, 0, 0, Ui.dp(6)));
            }
            line.addView(serviceTile(SERVICES[i]), Ui.lp(0, Ui.WRAP, 1));
        }

        column.addView(section(ui.priv ? "Vos sites habituels" : "Les plus visités"), Ui.lpm(Ui.MATCH, Ui.WRAP, Ui.dp(4), Ui.dp(20), 0, Ui.dp(10)));
        topSites = Ui.column(a);
        column.addView(topSites, Ui.lp(Ui.MATCH, Ui.WRAP));
        refresh();
    }

    private void buildHeader() {
        ImageView logo = new ImageView(a);
        logo.setImageResource(R.drawable.ic_logo);
        LinearLayout.LayoutParams logoParams = Ui.lpm(Ui.dp(64), Ui.dp(64), 0, Ui.dp(30), 0, 0);
        logoParams.gravity = Gravity.CENTER_HORIZONTAL;
        column.addView(logo, logoParams);
        SpannableString name = new SpannableString("CongoSearch");
        name.setSpan(new ForegroundColorSpan(ui.accent), 5, 11, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        TextView word = ui.label(a, name, 28, ui.text);
        word.setTypeface(Typeface.create("sans-serif", Typeface.BOLD));
        word.setLetterSpacing(-0.01f);
        word.setGravity(Gravity.CENTER);
        column.addView(word, Ui.lpm(Ui.MATCH, Ui.WRAP, 0, Ui.dp(12), 0, 0));
    }

    private void buildPrivateHeader() {
        FrameLayout badge = new FrameLayout(a);
        badge.setBackground(Ui.round(ui.field, 32));
        badge.addView(ui.icon(a, R.drawable.ic_private, ui.accent), Ui.fp(Ui.dp(34), Ui.dp(34), Gravity.CENTER));
        LinearLayout.LayoutParams badgeParams = Ui.lpm(Ui.dp(64), Ui.dp(64), 0, Ui.dp(26), 0, 0);
        badgeParams.gravity = Gravity.CENTER_HORIZONTAL;
        column.addView(badge, badgeParams);
        TextView title = ui.labelBold(a, "Navigation privée", 24, ui.text);
        title.setGravity(Gravity.CENTER);
        column.addView(title, Ui.lpm(Ui.MATCH, Ui.WRAP, 0, Ui.dp(12), 0, 0));
        TextView text = ui.label(a, "CongoSearch ne garde ni l'historique, ni les cookies, ni les données des sites ouverts dans ces onglets : tout est effacé quand vous fermez le dernier. "
                + "Les fichiers téléchargés et les favoris ajoutés restent. Les sites visités et votre réseau voient toujours votre activité.", 14, ui.text2);
        text.setGravity(Gravity.CENTER);
        text.setLineSpacing(Ui.dp(3), 1f);
        column.addView(text, Ui.lpm(Ui.MATCH, Ui.WRAP, Ui.dp(6), Ui.dp(10), Ui.dp(6), 0));
    }

    private TextView section(String name) {
        return ui.labelBold(a, name, 14, ui.text2);
    }

    private View serviceTile(Object[] service) {
        String name = (String) service[0];
        String url = (String) service[1];
        LinearLayout tile = Ui.column(a);
        tile.setGravity(Gravity.CENTER_HORIZONTAL);
        tile.setPadding(Ui.dp(4), Ui.dp(10), Ui.dp(4), Ui.dp(10));
        tile.setBackground(ui.pressable(0, 16));
        tile.setClickable(true);
        tile.setFocusable(true);
        FrameLayout disc = new FrameLayout(a);
        GradientDrawable shape = Ui.round((Integer) service[3], 18);
        disc.setBackground(shape);
        ImageView icon = ui.icon(a, (Integer) service[2], (Integer) service[4]);
        disc.addView(icon, Ui.fp(Ui.dp(26), Ui.dp(26), Gravity.CENTER));
        tile.addView(disc, Ui.lp(Ui.dp(54), Ui.dp(54)));
        TextView label = ui.label(a, name, 13, ui.text);
        label.setGravity(Gravity.CENTER);
        label.setMaxLines(2);
        tile.addView(label, Ui.lpm(Ui.MATCH, Ui.WRAP, 0, Ui.dp(8), 0, 0));
        tile.setOnClickListener(v -> a.open(url));
        tile.setOnLongClickListener(v -> {
            a.menus.linkActions(name, url, false);
            return true;
        });
        return tile;
    }

    /** Relit les sites les plus visités. */
    void refresh() {
        if (topSites == null) {
            return;
        }
        topSites.removeAllViews();
        Set<String> known = new HashSet<>();
        for (Object[] service : SERVICES) {
            known.add(Urls.host((String) service[1]));
        }
        List<Store.Page> sites = a.store.topSites(8, known);
        if (sites.isEmpty()) {
            TextView empty = ui.label(a, "Les sites que vous ouvrez souvent apparaîtront ici.", 14, ui.text3);
            empty.setPadding(Ui.dp(4), Ui.dp(4), Ui.dp(4), Ui.dp(4));
            topSites.addView(empty, Ui.lp(Ui.MATCH, Ui.WRAP));
            return;
        }
        LinearLayout line = null;
        for (int i = 0; i < sites.size(); i++) {
            if (i % 4 == 0) {
                line = Ui.row(a);
                line.setGravity(Gravity.TOP);
                topSites.addView(line, Ui.lpm(Ui.MATCH, Ui.WRAP, 0, 0, 0, Ui.dp(6)));
            }
            line.addView(siteTile(sites.get(i)), Ui.lp(0, Ui.WRAP, 1));
        }
        // Complète la dernière ligne pour garder des colonnes égales.
        for (int i = sites.size(); i % 4 != 0; i++) {
            line.addView(Ui.space(a), Ui.lp(0, 1, 1));
        }
    }

    private View siteTile(Store.Page site) {
        String host = Urls.host(site.url);
        String name = Urls.site(host);
        LinearLayout tile = Ui.column(a);
        tile.setGravity(Gravity.CENTER_HORIZONTAL);
        tile.setPadding(Ui.dp(2), Ui.dp(8), Ui.dp(2), Ui.dp(8));
        tile.setBackground(ui.pressable(0, 16));
        tile.setClickable(true);
        tile.setFocusable(true);
        FrameLayout box = new FrameLayout(a);
        box.setBackground(Ui.round(ui.surface, 16));
        ImageView icon = new ImageView(a);
        icon.setImageDrawable(Favicons.drawable(a, host));
        box.addView(icon, Ui.fp(Ui.dp(26), Ui.dp(26), Gravity.CENTER));
        tile.addView(box, Ui.lp(Ui.dp(52), Ui.dp(52)));
        TextView label = ui.label(a, name, 12, ui.text);
        label.setGravity(Gravity.CENTER);
        Ui.oneLine(label);
        tile.addView(label, Ui.lpm(Ui.MATCH, Ui.WRAP, 0, Ui.dp(7), 0, 0));
        tile.setContentDescription(name);
        tile.setOnClickListener(v -> a.open(site.url));
        tile.setOnLongClickListener(v -> {
            a.menus.linkActions(name, site.url, true);
            return true;
        });
        return tile;
    }

    /** Affiche l'état du réseau CongoNet. */
    void network(int state) {
        if (status == null) {
            return;
        }
        int color;
        if (state == Reseau.CONNECTED) {
            status.setText("Réseau CongoNet connecté");
            color = ui.ok;
            statusChip.setContentDescription("Réseau CongoNet connecté. Ouvrir les réglages.");
        } else if (state == Reseau.UNREACHABLE) {
            status.setText("Réseau CongoNet introuvable · Réessayer");
            color = ui.text3;
            statusChip.setContentDescription("Réseau CongoNet introuvable. Réessayer.");
        } else {
            status.setText("Recherche du réseau CongoNet…");
            color = ui.warn;
            statusChip.setContentDescription("Recherche du réseau CongoNet");
        }
        statusDot.setBackground(Ui.round(color, 4));
        statusDot.setBackgroundTintList(ColorStateList.valueOf(color));
    }
}
