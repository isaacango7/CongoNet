package cd.congo.search;

import android.view.Gravity;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

/**
 * Écran affiché à la place d'une page qui n'a pas pu s'ouvrir : site injoignable, réseau CongoNet introuvable,
 * ou certificat non reconnu (avec le choix, déconseillé, de continuer quand même).
 */
final class ErrorView {
    final ScrollView view;
    private final MainActivity a;
    private final Ui ui;
    private Tab.Failure shown;
    private String shownTitle;

    ErrorView(MainActivity activity) {
        a = activity;
        ui = activity.ui;
        view = new ScrollView(a);
        view.setFillViewport(true);
        view.setBackgroundColor(ui.bg);
        view.setClickable(true);
    }

    /** Montre l'échec de cet onglet, ou cache l'écran si `tab` est null. */
    void show(Tab tab) {
        Tab.Failure failure = tab == null ? null : tab.failure;
        if (failure == null) {
            shown = null;
            shownTitle = null;
            view.setVisibility(View.GONE);
            return;
        }
        view.setVisibility(View.VISIBLE);
        if (failure == shown && failure.title.equals(shownTitle)) {
            return;
        }
        shown = failure;
        shownTitle = failure.title;
        view.removeAllViews();
        view.scrollTo(0, 0);

        LinearLayout box = Ui.column(a);
        box.setGravity(Gravity.CENTER_VERTICAL);
        box.setPadding(Ui.dp(28), Ui.dp(32), Ui.dp(28), Ui.dp(32));

        FrameLayout badge = new FrameLayout(a);
        int tone = failure.certificate ? ui.danger : (failure.congoNet ? ui.accent : ui.text2);
        badge.setBackground(Ui.round((tone & 0x00FFFFFF) | 0x22000000, 28));
        badge.addView(ui.icon(a, failure.certificate ? R.drawable.ic_warning : (failure.congoNet ? R.drawable.ic_network : R.drawable.ic_alert), tone),
                Ui.fp(Ui.dp(30), Ui.dp(30), Gravity.CENTER));
        box.addView(badge, Ui.lp(Ui.dp(56), Ui.dp(56)));

        TextView title = ui.labelBold(a, failure.title, 22, ui.text);
        title.setLineSpacing(Ui.dp(2), 1f);
        box.addView(title, Ui.lpm(Ui.MATCH, Ui.WRAP, 0, Ui.dp(20), 0, 0));
        TextView message = ui.label(a, failure.message, 15, ui.text2);
        message.setLineSpacing(Ui.dp(4), 1f);
        box.addView(message, Ui.lpm(Ui.MATCH, Ui.WRAP, 0, Ui.dp(10), 0, 0));

        if (failure.certificate) {
            certificateActions(box, tab, failure);
        } else {
            LinearLayout buttons = Ui.row(a);
            buttons.addView(ui.button(a, "Réessayer", true, () -> {
                if (failure.congoNet && Reseau.state() != Reseau.CONNECTED) {
                    Reseau.retry();
                }
                tab.reload();
            }), Ui.lp(Ui.WRAP, Ui.dp(48)));
            if (failure.congoNet && Reseau.state() != Reseau.CONNECTED) {
                buttons.addView(ui.button(a, "Serveur CongoNet", false, () -> new SettingsPanel(a).congoNetSheet()),
                        Ui.lpm(Ui.WRAP, Ui.dp(48), Ui.dp(10), 0, 0, 0));
            }
            box.addView(buttons, Ui.lpm(Ui.MATCH, Ui.WRAP, 0, Ui.dp(26), 0, 0));
            if (failure.detail != null && !failure.detail.isEmpty()) {
                TextView detail = ui.label(a, Urls.display(failure.url) + "\n" + failure.detail, 12, ui.text3);
                detail.setLineSpacing(Ui.dp(2), 1f);
                detail.setTextIsSelectable(true);
                box.addView(detail, Ui.lpm(Ui.MATCH, Ui.WRAP, 0, Ui.dp(22), 0, 0));
            }
        }
        view.addView(box, new FrameLayout.LayoutParams(Ui.MATCH, Ui.WRAP));
    }

    private void certificateActions(LinearLayout box, Tab tab, Tab.Failure failure) {
        TextView reason = ui.label(a, failure.detail, 14, ui.text);
        reason.setLineSpacing(Ui.dp(3), 1f);
        reason.setBackground(Ui.round(ui.surface, 12));
        reason.setPadding(Ui.dp(14), Ui.dp(12), Ui.dp(14), Ui.dp(12));
        box.addView(reason, Ui.lpm(Ui.MATCH, Ui.WRAP, 0, Ui.dp(16), 0, 0));

        LinearLayout advanced = Ui.column(a);
        advanced.setVisibility(View.GONE);
        TextView warning = ui.label(a, "Si vous continuez, ce que vous envoyez à ce site (mots de passe, messages, paiements) pourra être lu ou modifié par un tiers. "
                + "Ne continuez que si vous savez pourquoi ce certificat n'est pas reconnu.", 14, ui.text2);
        warning.setLineSpacing(Ui.dp(3), 1f);
        advanced.addView(warning, Ui.lpm(Ui.MATCH, Ui.WRAP, 0, Ui.dp(14), 0, 0));
        TextView proceed = ui.labelBold(a, "Continuer vers " + Urls.site(failure.host) + " (dangereux)", 14, ui.danger);
        proceed.setPadding(0, Ui.dp(14), 0, Ui.dp(14));
        proceed.setBackground(ui.pressable(0, 8));
        proceed.setClickable(true);
        proceed.setFocusable(true);
        proceed.setOnClickListener(v -> tab.proceedDespiteCertificate());
        advanced.addView(proceed, Ui.lp(Ui.WRAP, Ui.WRAP));

        LinearLayout buttons = Ui.row(a);
        buttons.addView(ui.button(a, "Retour", true, a::onBackPressed), Ui.lp(Ui.WRAP, Ui.dp(48)));
        buttons.addView(ui.button(a, "Voir le certificat", false, () -> {
            if (failure.sslError != null) {
                a.menus.certificate(failure.sslError.getCertificate(), failure.host, false);
            }
        }), Ui.lpm(Ui.WRAP, Ui.dp(48), Ui.dp(10), 0, 0, 0));
        box.addView(buttons, Ui.lpm(Ui.MATCH, Ui.WRAP, 0, Ui.dp(24), 0, 0));

        TextView more = ui.labelBold(a, "Paramètres avancés", 14, ui.text2);
        more.setPadding(0, Ui.dp(14), 0, Ui.dp(6));
        more.setBackground(ui.pressable(0, 8));
        more.setClickable(true);
        more.setFocusable(true);
        more.setOnClickListener(v -> {
            advanced.setVisibility(advanced.getVisibility() == View.VISIBLE ? View.GONE : View.VISIBLE);
            view.post(() -> view.smoothScrollTo(0, view.getChildAt(0).getHeight()));
        });
        box.addView(more, Ui.lpm(Ui.WRAP, Ui.WRAP, 0, Ui.dp(12), 0, 0));
        box.addView(advanced, Ui.lp(Ui.MATCH, Ui.WRAP));
    }
}
