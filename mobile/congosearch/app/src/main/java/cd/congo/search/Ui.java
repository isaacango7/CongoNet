package cd.congo.search;

import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.ColorFilter;
import android.graphics.Paint;
import android.graphics.PixelFormat;
import android.graphics.Rect;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.text.TextUtils;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

/**
 * Identité visuelle de CongoSearch : couleurs CongoNet (azur, étoile jaune, rouge, vert), thèmes clair et sombre,
 * et petites fabriques de vues. Toute l'interface est construite en code à partir d'ici : un changement de thème
 * reconstruit les barres sans toucher aux pages.
 */
final class Ui {
    static final int AZURE = 0xFF0A66D8;
    static final int AZURE_DARK = 0xFF0750C4;
    static final int AZURE_LIGHT = 0xFF5AA2FF;
    static final int YELLOW = 0xFFFFC21A;
    static final int RED = 0xFFD92D3A;
    static final int GREEN = 0xFF12925C;

    static final int MATCH = ViewGroup.LayoutParams.MATCH_PARENT;
    static final int WRAP = ViewGroup.LayoutParams.WRAP_CONTENT;

    private static float density = 2f;

    final boolean dark;
    final boolean priv;
    /** Fond des pages natives et des listes. */
    final int bg;
    /** Barres (adresse, en-têtes) et feuilles. */
    final int surface;
    /** Champs de saisie et pastilles posés sur une barre. */
    final int field;
    final int text;
    final int text2;
    final int text3;
    final int line;
    final int accent;
    final int onAccent;
    final int danger;
    final int ok;
    final int warn;
    final int scrim;
    final int ripple;

    Ui(Context context, boolean dark, boolean priv) {
        density = context.getResources().getDisplayMetrics().density;
        this.dark = dark;
        this.priv = priv;
        if (priv) {
            // Navigation privée : toujours sombre, teintée de violet nuit pour qu'on ne la confonde jamais avec le mode normal.
            bg = 0xFF12101F;
            surface = 0xFF1B1830;
            field = 0xFF2A2646;
            text = 0xFFEDEBFA;
            text2 = 0xFFB3AED0;
            text3 = 0xFF7F7A9E;
            line = 0xFF2F2B4C;
            accent = YELLOW;
            onAccent = 0xFF1B1830;
            danger = 0xFFFF6B76;
            ok = 0xFF3DD68C;
            warn = YELLOW;
            scrim = 0x99000000;
            ripple = 0x33FFFFFF;
        } else if (dark) {
            bg = 0xFF0E1621;
            surface = 0xFF141E2C;
            field = 0xFF202C3E;
            text = 0xFFE9EEF5;
            text2 = 0xFFA3B0C2;
            text3 = 0xFF6F7D90;
            line = 0xFF243145;
            accent = AZURE_LIGHT;
            onAccent = 0xFF06223F;
            danger = 0xFFFF6B76;
            ok = 0xFF3DD68C;
            warn = YELLOW;
            scrim = 0x99000000;
            ripple = 0x33FFFFFF;
        } else {
            bg = 0xFFFFFFFF;
            surface = 0xFFF3F6FA;
            field = 0xFFE4EAF2;
            text = 0xFF0F1B2D;
            text2 = 0xFF566579;
            text3 = 0xFF8A97A8;
            line = 0xFFDDE4ED;
            accent = AZURE;
            onAccent = 0xFFFFFFFF;
            danger = RED;
            ok = GREEN;
            warn = 0xFFB26A00;
            scrim = 0x66000A1A;
            ripple = 0x22001A3D;
        }
    }

    // ------------------------------------------------------------------ mesures

    static int dp(float value) {
        return Math.round(value * density);
    }

    static LinearLayout.LayoutParams lp(int width, int height) {
        return new LinearLayout.LayoutParams(width, height);
    }

    static LinearLayout.LayoutParams lp(int width, int height, float weight) {
        return new LinearLayout.LayoutParams(width, height, weight);
    }

    static LinearLayout.LayoutParams lpm(int width, int height, int left, int top, int right, int bottom) {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(width, height);
        params.setMargins(left, top, right, bottom);
        return params;
    }

    static FrameLayout.LayoutParams fp(int width, int height) {
        return new FrameLayout.LayoutParams(width, height);
    }

    static FrameLayout.LayoutParams fp(int width, int height, int gravity) {
        return new FrameLayout.LayoutParams(width, height, gravity);
    }

    // ------------------------------------------------------------------ fonds

    static GradientDrawable round(int color, float radiusDp) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(color);
        shape.setCornerRadius(dp(radiusDp));
        return shape;
    }

    static GradientDrawable roundTop(int color, float radiusDp) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(color);
        float r = dp(radiusDp);
        shape.setCornerRadii(new float[]{r, r, r, r, 0, 0, 0, 0});
        return shape;
    }

    static GradientDrawable outline(int color, int stroke, float radiusDp) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(color);
        shape.setCornerRadius(dp(radiusDp));
        shape.setStroke(dp(1), stroke);
        return shape;
    }

    /** Fond pressable : l'ondulation montre aussi le focus (clavier, télécommande). */
    Drawable pressable(int color, float radiusDp) {
        GradientDrawable mask = round(Color.WHITE, radiusDp);
        Drawable content = color == Color.TRANSPARENT ? null : round(color, radiusDp);
        return new RippleDrawable(ColorStateList.valueOf(ripple), content, mask);
    }

    /** Ondulation ronde sans fond, pour les boutons d'icône. */
    Drawable pressableRound() {
        RippleDrawable drawable = new RippleDrawable(ColorStateList.valueOf(ripple), null, null);
        drawable.setRadius(dp(22));
        return drawable;
    }

    Drawable pressableRow() {
        return new RippleDrawable(ColorStateList.valueOf(ripple), null, new ColorDrawable(Color.WHITE));
    }

    // ------------------------------------------------------------------ vues

    TextView label(Context c, CharSequence value, float sp, int color) {
        TextView view = new TextView(c);
        view.setText(value);
        view.setTextSize(TypedValue.COMPLEX_UNIT_SP, sp);
        view.setTextColor(color);
        view.setIncludeFontPadding(false);
        return view;
    }

    TextView labelBold(Context c, CharSequence value, float sp, int color) {
        TextView view = label(c, value, sp, color);
        view.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        return view;
    }

    static void oneLine(TextView view) {
        view.setSingleLine(true);
        view.setEllipsize(TextUtils.TruncateAt.END);
    }

    ImageView icon(Context c, int resource, int color) {
        ImageView view = new ImageView(c);
        view.setImageResource(resource);
        view.setImageTintList(ColorStateList.valueOf(color));
        view.setScaleType(ImageView.ScaleType.CENTER_INSIDE);
        return view;
    }

    /** Bouton d'icône : cible de 48 dp, nom lu par les lecteurs d'écran. */
    ImageView iconButton(Context c, int resource, String name, int color, Runnable action) {
        ImageView view = icon(c, resource, color);
        int pad = dp(12);
        view.setPadding(pad, pad, pad, pad);
        view.setBackground(pressableRound());
        view.setContentDescription(name);
        view.setClickable(true);
        view.setFocusable(true);
        view.setTooltipText(name);
        if (action != null) {
            view.setOnClickListener(v -> action.run());
        }
        return view;
    }

    /** Bouton plein (action principale) ou discret (action secondaire). */
    TextView button(Context c, String value, boolean primary, Runnable action) {
        TextView view = labelBold(c, value, 15, primary ? onAccent : accent);
        view.setGravity(Gravity.CENTER);
        view.setMinHeight(dp(48));
        view.setPadding(dp(22), 0, dp(22), 0);
        view.setBackground(primary ? pressable(accent, 24) : new RippleDrawable(ColorStateList.valueOf(ripple), outline(Color.TRANSPARENT, line, 24), round(Color.WHITE, 24)));
        view.setClickable(true);
        view.setFocusable(true);
        if (action != null) {
            view.setOnClickListener(v -> action.run());
        }
        return view;
    }

    View divider(Context c) {
        View view = new View(c);
        view.setBackgroundColor(line);
        return view;
    }

    static LinearLayout column(Context c) {
        LinearLayout layout = new LinearLayout(c);
        layout.setOrientation(LinearLayout.VERTICAL);
        return layout;
    }

    static LinearLayout row(Context c) {
        LinearLayout layout = new LinearLayout(c);
        layout.setOrientation(LinearLayout.HORIZONTAL);
        layout.setGravity(Gravity.CENTER_VERTICAL);
        return layout;
    }

    static View space(Context c) {
        return new View(c);
    }

    // ------------------------------------------------------------------ dessins

    /** Pastille portant l'initiale d'un site, quand il n'a pas (encore) d'icône. */
    static final class LetterDrawable extends Drawable {
        private static final int[] COLORS = {AZURE, GREEN, 0xFF8B5CF6, RED, 0xFF0E8FA8, 0xFFB26A00, AZURE_DARK};
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final String letter;
        private final int color;
        private final float radiusFraction;

        LetterDrawable(String name, float radiusFraction) {
            String clean = name == null ? "" : name.trim();
            letter = clean.isEmpty() ? "?" : clean.substring(0, clean.offsetByCodePoints(0, 1)).toUpperCase(java.util.Locale.ROOT);
            color = COLORS[Math.abs(clean.hashCode() % COLORS.length)];
            this.radiusFraction = radiusFraction;
            paint.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
            paint.setTextAlign(Paint.Align.CENTER);
        }

        @Override
        public void draw(Canvas canvas) {
            Rect b = getBounds();
            float size = Math.min(b.width(), b.height());
            paint.setColor(color);
            float r = size * radiusFraction;
            canvas.drawRoundRect(b.left, b.top, b.right, b.bottom, r, r, paint);
            paint.setColor(Color.WHITE);
            paint.setTextSize(size * 0.48f);
            Paint.FontMetrics metrics = paint.getFontMetrics();
            canvas.drawText(letter, b.exactCenterX(), b.exactCenterY() - (metrics.ascent + metrics.descent) / 2, paint);
        }

        @Override
        public void setAlpha(int alpha) {
            paint.setAlpha(alpha);
        }

        @Override
        public void setColorFilter(ColorFilter filter) {
            paint.setColorFilter(filter);
        }

        @Override
        public int getOpacity() {
            return PixelFormat.TRANSLUCENT;
        }
    }

    /** Bouton « onglets » : un carré arrondi qui porte le nombre d'onglets ouverts. */
    static final class TabCountDrawable extends Drawable {
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final int color;
        private String count = "1";

        TabCountDrawable(int color) {
            this.color = color;
            paint.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
            paint.setTextAlign(Paint.Align.CENTER);
        }

        void setCount(int value) {
            String next = value > 99 ? ":D" : String.valueOf(Math.max(value, 0));
            if (!next.equals(count)) {
                count = next;
                invalidateSelf();
            }
        }

        @Override
        public void draw(Canvas canvas) {
            Rect b = getBounds();
            float half = dp(9.5f);
            float cx = b.exactCenterX();
            float cy = b.exactCenterY();
            paint.setColor(color);
            paint.setStyle(Paint.Style.STROKE);
            paint.setStrokeWidth(dp(1.8f));
            canvas.drawRoundRect(cx - half, cy - half, cx + half, cy + half, dp(5), dp(5), paint);
            paint.setStyle(Paint.Style.FILL);
            paint.setTextSize(dp(count.length() > 1 ? 10.5f : 12));
            Paint.FontMetrics metrics = paint.getFontMetrics();
            canvas.drawText(count, cx, cy - (metrics.ascent + metrics.descent) / 2, paint);
        }

        @Override
        public int getIntrinsicWidth() {
            return dp(24);
        }

        @Override
        public int getIntrinsicHeight() {
            return dp(24);
        }

        @Override
        public void setAlpha(int alpha) {
            paint.setAlpha(alpha);
        }

        @Override
        public void setColorFilter(ColorFilter filter) {
            paint.setColorFilter(filter);
        }

        @Override
        public int getOpacity() {
            return PixelFormat.TRANSLUCENT;
        }
    }
}
