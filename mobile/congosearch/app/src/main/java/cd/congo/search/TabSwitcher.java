package cd.congo.search;

import android.graphics.drawable.GradientDrawable;
import android.view.Gravity;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

/**
 * Écran des onglets : une grille de vignettes. Les actions — nouvel onglet, passage en navigation privée —
 * sont en bas, sous le pouce.
 */
final class TabSwitcher extends Panel {
    private final LinearLayout grid;
    private final ScrollView scroll;
    private String signature = "";

    TabSwitcher(MainActivity activity) {
        super(activity, activity.privateMode ? "Onglets privés" : "Onglets");
        action(R.drawable.ic_trash, "Fermer tous les onglets", () -> {
            int count = a.tabs.size();
            a.menus.confirm(count > 1 ? "Fermer les " + count + " onglets ?" : "Fermer cet onglet ?",
                    a.privateMode ? "La navigation privée sera terminée et ses données effacées." : null,
                    "Tout fermer", () -> {
                        dismiss();
                        a.closeAllTabs();
                    }, null);
        });

        LinearLayout layout = Ui.column(a);
        scroll = new ScrollView(a);
        scroll.setFillViewport(true);
        grid = Ui.column(a);
        grid.setPadding(Ui.dp(10), Ui.dp(12), Ui.dp(10), Ui.dp(12));
        scroll.addView(grid, new FrameLayout.LayoutParams(Ui.MATCH, Ui.WRAP));
        layout.addView(scroll, Ui.lp(Ui.MATCH, 0, 1));

        layout.addView(ui.divider(a), Ui.lp(Ui.MATCH, Ui.dp(1)));
        LinearLayout bar = Ui.row(a);
        bar.setBackgroundColor(ui.surface);
        bar.setPadding(Ui.dp(12), Ui.dp(8), Ui.dp(12), Ui.dp(8));
        TextView other = ui.button(a, a.privateMode ? "Onglets normaux" : "Navigation privée", false, () -> {
            dismiss();
            a.switchMode(!a.privateMode, null);
        });
        bar.addView(other, Ui.lp(0, Ui.dp(48), 1));
        TextView add = ui.button(a, a.privateMode ? "Nouvel onglet privé" : "Nouvel onglet", true, () -> {
            dismiss();
            a.openNewHomeTab();
        });
        bar.addView(add, Ui.lpm(0, Ui.dp(48), Ui.dp(10), 0, 0, 0));
        ((LinearLayout.LayoutParams) add.getLayoutParams()).weight = 1;
        layout.addView(bar, Ui.lp(Ui.MATCH, Ui.WRAP));
        body.addView(layout, Ui.fp(Ui.MATCH, Ui.MATCH));
        refresh();
        scroll.post(this::scrollToCurrent);
    }

    @Override
    void refresh() {
        StringBuilder now = new StringBuilder();
        for (Tab tab : a.tabs) {
            now.append(tab.id).append('|').append(tab.titleOrUrl()).append('|').append(tab == a.current()).append('|')
                    .append(tab.thumbnail == null ? 0 : tab.thumbnail.getGenerationId()).append('|').append(tab.favicon != null).append('\n');
        }
        if (now.toString().equals(signature)) {
            return;
        }
        signature = now.toString();
        titleView.setText((a.privateMode ? "Onglets privés" : "Onglets") + " · " + a.tabs.size());
        grid.removeAllViews();
        LinearLayout line = null;
        for (int i = 0; i < a.tabs.size(); i++) {
            if (i % 2 == 0) {
                line = Ui.row(a);
                line.setGravity(Gravity.TOP);
                grid.addView(line, Ui.lp(Ui.MATCH, Ui.WRAP));
            }
            line.addView(card(a.tabs.get(i)), Ui.lpm(0, Ui.WRAP, Ui.dp(6), Ui.dp(6), Ui.dp(6), Ui.dp(6)));
            ((LinearLayout.LayoutParams) line.getChildAt(line.getChildCount() - 1).getLayoutParams()).weight = 1;
        }
        if (a.tabs.size() % 2 == 1 && line != null) {
            line.addView(Ui.space(a), Ui.lpm(0, 1, Ui.dp(6), 0, Ui.dp(6), 0));
            ((LinearLayout.LayoutParams) line.getChildAt(1).getLayoutParams()).weight = 1;
        }
    }

    private void scrollToCurrent() {
        int index = a.tabs.indexOf(a.current());
        if (index >= 2 && grid.getChildCount() > index / 2) {
            scroll.scrollTo(0, grid.getChildAt(index / 2).getTop());
        }
    }

    private View card(Tab tab) {
        boolean selected = tab == a.current();
        LinearLayout card = Ui.column(a);
        GradientDrawable shape = Ui.round(ui.surface, 16);
        shape.setStroke(Ui.dp(selected ? 2 : 1), selected ? ui.accent : ui.line);
        card.setBackground(new android.graphics.drawable.RippleDrawable(android.content.res.ColorStateList.valueOf(ui.ripple), shape, Ui.round(0xFFFFFFFF, 16)));
        card.setClipToOutline(true);
        card.setClickable(true);
        card.setFocusable(true);
        card.setPadding(Ui.dp(2), Ui.dp(2), Ui.dp(2), Ui.dp(2));
        card.setContentDescription(tab.titleOrUrl() + (selected ? ", onglet affiché" : ""));

        LinearLayout head = Ui.row(a);
        head.setPadding(Ui.dp(10), 0, 0, 0);
        ImageView icon = new ImageView(a);
        if (tab.home) {
            icon.setImageResource(a.privateMode ? R.drawable.ic_private : R.drawable.ic_home);
            icon.setImageTintList(android.content.res.ColorStateList.valueOf(ui.text2));
        } else if (tab.favicon != null) {
            icon.setImageBitmap(tab.favicon);
        } else {
            icon.setImageDrawable(Favicons.drawable(a, Urls.host(tab.url)));
        }
        head.addView(icon, Ui.lp(Ui.dp(18), Ui.dp(18)));
        TextView title = ui.label(a, tab.titleOrUrl(), 13, ui.text);
        Ui.oneLine(title);
        head.addView(title, Ui.lpm(0, Ui.WRAP, Ui.dp(8), 0, 0, 0));
        ((LinearLayout.LayoutParams) title.getLayoutParams()).weight = 1;
        ImageView close = ui.iconButton(a, R.drawable.ic_close, "Fermer l'onglet " + tab.titleOrUrl(), ui.text2, () -> a.closeTab(tab));
        close.setPadding(Ui.dp(11), Ui.dp(11), Ui.dp(11), Ui.dp(11));
        head.addView(close, Ui.lp(Ui.dp(42), Ui.dp(42)));
        card.addView(head, Ui.lp(Ui.MATCH, Ui.dp(42)));

        FrameLayout preview = new FrameLayout(a);
        preview.setBackground(Ui.round(ui.bg, 13));
        preview.setClipToOutline(true);
        if (tab.thumbnail != null) {
            ImageView image = new ImageView(a);
            image.setImageBitmap(tab.thumbnail);
            image.setScaleType(ImageView.ScaleType.CENTER_CROP);
            preview.addView(image, Ui.fp(Ui.MATCH, Ui.MATCH));
        } else {
            ImageView big = new ImageView(a);
            if (tab.home) {
                big.setImageResource(R.drawable.ic_logo);
            } else {
                big.setImageDrawable(Favicons.drawable(a, Urls.host(tab.url)));
            }
            preview.addView(big, Ui.fp(Ui.dp(44), Ui.dp(44), Gravity.CENTER));
        }
        card.addView(preview, Ui.lp(Ui.MATCH, Ui.dp(170)));
        card.setOnClickListener(v -> {
            dismiss();
            a.select(tab);
        });
        return card;
    }
}
