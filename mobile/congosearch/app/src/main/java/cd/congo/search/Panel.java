package cd.congo.search;

import android.view.Gravity;
import android.view.View;
import android.view.animation.DecelerateInterpolator;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

/** Écran entier posé sur la navigation : favoris, historique, téléchargements, réglages, onglets. */
class Panel extends Overlay {
    final LinearLayout column;
    final LinearLayout header;
    final LinearLayout actions;
    final TextView titleView;
    final FrameLayout body;

    Panel(MainActivity activity, String title) {
        super(activity);
        column = Ui.column(a);
        column.setBackgroundColor(ui.bg);
        column.setClickable(true);

        header = Ui.row(a);
        header.setBackgroundColor(ui.surface);
        header.setPadding(Ui.dp(4), 0, Ui.dp(4), 0);
        header.addView(ui.iconButton(a, R.drawable.ic_arrow_left, "Retour", ui.text, this::onBack), Ui.lp(Ui.dp(48), Ui.dp(48)));
        titleView = ui.labelBold(a, title, 19, ui.text);
        Ui.oneLine(titleView);
        titleView.setPadding(Ui.dp(8), 0, Ui.dp(8), 0);
        header.addView(titleView, Ui.lp(0, Ui.WRAP, 1));
        actions = Ui.row(a);
        actions.setGravity(Gravity.END | Gravity.CENTER_VERTICAL);
        header.addView(actions, Ui.lp(Ui.WRAP, Ui.dp(48)));
        column.addView(header, Ui.lp(Ui.MATCH, Ui.dp(56)));
        column.addView(ui.divider(a), Ui.lp(Ui.MATCH, Ui.dp(1)));

        body = new FrameLayout(a);
        column.addView(body, Ui.lp(Ui.MATCH, 0, 1));
        root = column;
    }

    View action(int icon, String name, Runnable run) {
        View button = ui.iconButton(a, icon, name, ui.text, run);
        actions.addView(button, Ui.lp(Ui.dp(48), Ui.dp(48)));
        return button;
    }

    @Override
    void animateIn() {
        column.setAlpha(0f);
        column.setTranslationY(Ui.dp(24));
        column.animate().alpha(1f).translationY(0).setDuration(160).setInterpolator(new DecelerateInterpolator()).start();
    }

    @Override
    void animateOut(Runnable end) {
        column.animate().alpha(0f).translationY(Ui.dp(24)).setDuration(120).withEndAction(end).start();
    }
}
