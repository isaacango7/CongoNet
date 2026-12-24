package cd.congo.search;

import android.content.Context;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.View;
import android.view.animation.DecelerateInterpolator;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

/**
 * Feuille qui monte du bas de l'écran : menus, questions et confirmations y sont à portée de pouce.
 * Toucher le voile ou faire Retour la referme (sauf si `cancellable` est faux).
 */
class Sheet extends Overlay {
    final LinearLayout content;
    boolean cancellable = true;
    private final FrameLayout scrim;
    private final LinearLayout card;

    Sheet(MainActivity activity) {
        super(activity);
        scrim = new FrameLayout(a);
        scrim.setBackgroundColor(ui.scrim);
        scrim.setOnClickListener(v -> {
            if (cancellable) {
                dismiss();
            }
        });
        scrim.setContentDescription("Fermer");

        card = Ui.column(a);
        card.setBackground(Ui.roundTop(ui.surface, 22));
        card.setClickable(true);
        card.setElevation(Ui.dp(12));
        card.setClipToOutline(true);

        View grabber = new View(a);
        grabber.setBackground(Ui.round(ui.line, 2));
        LinearLayout.LayoutParams grabberParams = Ui.lpm(Ui.dp(36), Ui.dp(4), 0, Ui.dp(8), 0, Ui.dp(4));
        grabberParams.gravity = Gravity.CENTER_HORIZONTAL;
        card.addView(grabber, grabberParams);

        content = Ui.column(a);
        content.setPadding(0, Ui.dp(4), 0, Ui.dp(10));
        BoundedScroll scroll = new BoundedScroll(a);
        scroll.addView(content, new FrameLayout.LayoutParams(Ui.MATCH, Ui.WRAP));
        card.addView(scroll, Ui.lp(Ui.MATCH, Ui.WRAP));

        FrameLayout.LayoutParams cardParams = Ui.fp(Ui.MATCH, Ui.WRAP, Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL);
        scrim.addView(card, cardParams);
        root = scrim;
    }

    Sheet title(CharSequence text) {
        TextView view = ui.labelBold(a, text, 18, ui.text);
        view.setPadding(Ui.dp(22), Ui.dp(10), Ui.dp(22), Ui.dp(6));
        view.setLineSpacing(Ui.dp(2), 1f);
        content.addView(view, Ui.lp(Ui.MATCH, Ui.WRAP));
        return this;
    }

    Sheet message(CharSequence text) {
        TextView view = ui.label(a, text, 15, ui.text2);
        view.setPadding(Ui.dp(22), Ui.dp(4), Ui.dp(22), Ui.dp(10));
        view.setLineSpacing(Ui.dp(3), 1f);
        view.setTextIsSelectable(false);
        content.addView(view, Ui.lp(Ui.MATCH, Ui.WRAP));
        return this;
    }

    /** Ligne d'action : icône, libellé, éventuellement une précision dessous. La feuille se referme avant l'action. */
    View item(int icon, CharSequence label, CharSequence detail, Runnable action) {
        View row = row(a, ui, icon, ui.text2, label, detail, null);
        row.setOnClickListener(v -> {
            dismiss();
            if (action != null) {
                action.run();
            }
        });
        content.addView(row, Ui.lp(Ui.MATCH, Ui.WRAP));
        return row;
    }

    View item(int icon, CharSequence label, Runnable action) {
        return item(icon, label, null, action);
    }

    Sheet add(View view) {
        content.addView(view, Ui.lp(Ui.MATCH, Ui.WRAP));
        return this;
    }

    Sheet separator() {
        content.addView(ui.divider(a), Ui.lpm(Ui.MATCH, Ui.dp(1), Ui.dp(22), Ui.dp(6), Ui.dp(22), Ui.dp(6)));
        return this;
    }

    /** Boutons du bas : l'action principale à droite, sous le pouce. L'un ou l'autre referme la feuille. */
    Sheet buttons(String secondary, Runnable onSecondary, String primary, Runnable onPrimary) {
        LinearLayout bar = Ui.row(a);
        bar.setGravity(Gravity.END | Gravity.CENTER_VERTICAL);
        bar.setPadding(Ui.dp(18), Ui.dp(10), Ui.dp(18), Ui.dp(6));
        if (secondary != null) {
            bar.addView(ui.button(a, secondary, false, () -> {
                dismissQuietly();
                if (onSecondary != null) {
                    onSecondary.run();
                }
            }), Ui.lpm(Ui.WRAP, Ui.dp(48), 0, 0, Ui.dp(10), 0));
        }
        if (primary != null) {
            bar.addView(ui.button(a, primary, true, () -> {
                dismissQuietly();
                if (onPrimary != null) {
                    onPrimary.run();
                }
            }), Ui.lp(Ui.WRAP, Ui.dp(48)));
        }
        content.addView(bar, Ui.lp(Ui.MATCH, Ui.WRAP));
        return this;
    }

    /** Referme sans prévenir `onDismiss` : un bouton a déjà répondu. */
    void dismissQuietly() {
        onDismiss = null;
        dismiss();
    }

    @Override
    void onBack() {
        if (cancellable) {
            dismiss();
        }
    }

    @Override
    void animateIn() {
        scrim.setAlpha(0f);
        scrim.animate().alpha(1f).setDuration(140).start();
        card.post(() -> {
            card.setTranslationY(card.getHeight());
            card.animate().translationY(0).setDuration(200).setInterpolator(new DecelerateInterpolator(1.6f)).start();
        });
        card.setTranslationY(Ui.dp(400));
    }

    @Override
    void animateOut(Runnable end) {
        scrim.animate().alpha(0f).setDuration(130).start();
        card.animate().translationY(card.getHeight()).setDuration(130).withEndAction(end).start();
    }

    /** Ligne standard des feuilles et des listes : icône à gauche, deux lignes de texte, accessoire à droite. */
    static LinearLayout row(Context c, Ui ui, int icon, int iconColor, CharSequence label, CharSequence detail, View accessory) {
        LinearLayout row = Ui.row(c);
        row.setMinimumHeight(Ui.dp(54));
        row.setPadding(Ui.dp(22), Ui.dp(8), Ui.dp(16), Ui.dp(8));
        row.setBackground(ui.pressableRow());
        row.setClickable(true);
        row.setFocusable(true);
        if (icon != 0) {
            ImageView image = ui.icon(c, icon, iconColor);
            row.addView(image, Ui.lpm(Ui.dp(24), Ui.dp(24), 0, 0, Ui.dp(20), 0));
        }
        LinearLayout texts = Ui.column(c);
        TextView main = ui.label(c, label, 16, ui.text);
        main.setMaxLines(2);
        main.setEllipsize(TextUtils.TruncateAt.END);
        texts.addView(main, Ui.lp(Ui.MATCH, Ui.WRAP));
        if (detail != null && detail.length() > 0) {
            TextView sub = ui.label(c, detail, 13, ui.text2);
            sub.setMaxLines(2);
            sub.setEllipsize(TextUtils.TruncateAt.END);
            texts.addView(sub, Ui.lpm(Ui.MATCH, Ui.WRAP, 0, Ui.dp(3), 0, 0));
        }
        row.addView(texts, Ui.lp(0, Ui.WRAP, 1));
        if (accessory != null) {
            row.addView(accessory, Ui.lpm(Ui.WRAP, Ui.WRAP, Ui.dp(12), 0, 0, 0));
        }
        return row;
    }

    /** Zone défilante qui ne dépasse jamais 86 % de la hauteur disponible : la feuille laisse voir la page. */
    private static final class BoundedScroll extends ScrollView {
        BoundedScroll(Context context) {
            super(context);
            setOverScrollMode(OVER_SCROLL_IF_CONTENT_SCROLLS);
        }

        @Override
        protected void onMeasure(int widthSpec, int heightSpec) {
            View parent = (View) getParent().getParent();
            int available = parent == null || parent.getHeight() == 0 ? MeasureSpec.getSize(heightSpec) : parent.getHeight();
            int limit = (int) (available * 0.86f) - Ui.dp(16);
            if (limit <= 0) {
                limit = Ui.dp(400);
            }
            super.onMeasure(widthSpec, MeasureSpec.makeMeasureSpec(limit, MeasureSpec.AT_MOST));
        }
    }
}
