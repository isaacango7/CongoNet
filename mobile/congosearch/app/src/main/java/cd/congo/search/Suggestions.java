package cd.congo.search;

import android.graphics.drawable.Drawable;
import android.view.Gravity;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.util.Collections;
import java.util.HashSet;
import java.util.List;

/**
 * Suggestions de la barre d'adresse (historique et favoris). La barre étant en bas de l'écran, la liste se
 * remplit de bas en haut : la meilleure réponse est juste au-dessus du champ, sous le pouce.
 */
final class Suggestions {
    final FrameLayout view;
    private final MainActivity a;
    private final Ui ui;
    private final LinearLayout list;
    private final ScrollView scroll;

    Suggestions(MainActivity activity) {
        a = activity;
        ui = activity.ui;
        view = new FrameLayout(a);
        view.setBackgroundColor(ui.bg);
        view.setClickable(true);
        scroll = new ScrollView(a);
        scroll.setFillViewport(true);
        list = Ui.column(a);
        list.setGravity(Gravity.BOTTOM);
        list.setPadding(0, Ui.dp(8), 0, Ui.dp(4));
        scroll.addView(list, new FrameLayout.LayoutParams(Ui.MATCH, Ui.WRAP));
        view.addView(scroll, Ui.fp(Ui.MATCH, Ui.MATCH));
    }

    void update(String raw) {
        String text = raw == null ? "" : raw.trim();
        list.removeAllViews();
        if (text.isEmpty()) {
            List<Store.Page> sites = a.store.topSites(6, new HashSet<>());
            Collections.reverse(sites);
            if (!sites.isEmpty()) {
                TextView heading = ui.labelBold(a, "Les plus visités", 13, ui.text2);
                heading.setPadding(Ui.dp(22), Ui.dp(10), Ui.dp(22), Ui.dp(6));
                list.addView(heading, Ui.lp(Ui.MATCH, Ui.WRAP));
            }
            for (Store.Page site : sites) {
                String host = Urls.host(site.url);
                list.addView(row(Favicons.drawable(a, host), 0, Urls.site(host), null, site.url, false), Ui.lp(Ui.MATCH, Ui.WRAP));
            }
        } else {
            List<Store.Page> pages = a.store.suggest(text, 6);
            Collections.reverse(pages);
            for (Store.Page page : pages) {
                String title = page.title == null || page.title.isEmpty() ? Urls.display(page.url) : page.title;
                String detail = (page.bookmark ? "★ " : "") + Urls.display(page.url);
                list.addView(row(Favicons.drawable(a, Urls.host(page.url)), 0, title, detail, page.url, true), Ui.lp(Ui.MATCH, Ui.WRAP));
            }
            // Tout en bas, contre la barre : ce que fera la touche « Aller ».
            Urls.Target target = Urls.fromInput(text, a.store.setting("moteur", "congo"));
            if (target != null) {
                String engine = Urls.engineName(a.store.setting("moteur", "congo"));
                View first = target.search
                        ? row(null, R.drawable.ic_search, text, "Rechercher avec " + engine, null, false)
                        : row(null, R.drawable.ic_globe, text, "Ouvrir cette adresse", null, false);
                first.setOnClickListener(v -> a.submit(text));
                list.addView(first, Ui.lp(Ui.MATCH, Ui.WRAP));
            }
        }
        // scrollTo (et non fullScroll) : le curseur doit rester dans la barre d'adresse.
        scroll.post(() -> scroll.scrollTo(0, list.getHeight()));
    }

    private View row(Drawable image, int iconResource, String title, String detail, String url, boolean fill) {
        ImageView arrow = null;
        if (fill && url != null) {
            arrow = ui.iconButton(a, R.drawable.ic_fill_in, "Reprendre cette adresse dans la barre", ui.text3, () -> a.fillAddress(url));
        }
        LinearLayout row = Sheet.row(a, ui, iconResource, ui.text2, title, detail, arrow);
        if (arrow != null) {
            row.setPadding(Ui.dp(22), Ui.dp(4), Ui.dp(4), Ui.dp(4));
            LinearLayout.LayoutParams params = (LinearLayout.LayoutParams) arrow.getLayoutParams();
            params.width = Ui.dp(48);
            params.height = Ui.dp(48);
        }
        if (image != null) {
            ImageView icon = new ImageView(a);
            icon.setImageDrawable(image);
            row.addView(icon, 0, Ui.lpm(Ui.dp(24), Ui.dp(24), 0, 0, Ui.dp(20), 0));
        }
        if (url != null) {
            row.setOnClickListener(v -> a.open(url));
        }
        return row;
    }
}
