package cd.congo.search;

import android.animation.ValueAnimator;
import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RectF;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewConfiguration;
import android.view.animation.DecelerateInterpolator;
import android.view.animation.LinearInterpolator;
import android.widget.FrameLayout;

/**
 * « Tirer pour actualiser » sans bibliothèque : quand la page est tout en haut et que le doigt continue de
 * descendre, une pastille suit le geste ; relâchée assez bas, elle déclenche le rechargement.
 */
final class PullRefreshLayout extends FrameLayout {

    interface Source {
        /** Vrai si la page affichée a buté contre son bord supérieur pendant ce geste. */
        boolean atTop();
    }

    private final int slop;
    private final float trigger = Ui.dp(72);
    private final float maxPull = Ui.dp(120);
    private final Spinner spinner;

    private Source source;
    private Runnable onRefresh;
    private boolean enabled = true;
    private float downX;
    private float downY;
    private float dragStartY;
    private boolean eligible;
    private boolean dragging;
    private boolean refreshing;
    private float pull;
    private ValueAnimator settle;
    private final Runnable giveUp = this::finish;

    PullRefreshLayout(Context context, int circleColor, int arcColor) {
        super(context);
        slop = ViewConfiguration.get(context).getScaledTouchSlop();
        spinner = new Spinner(context, circleColor, arcColor);
        spinner.setElevation(Ui.dp(4));
        spinner.setVisibility(INVISIBLE);
    }

    void setUp(Source source, Runnable onRefresh) {
        this.source = source;
        this.onRefresh = onRefresh;
        if (spinner.getParent() == null) {
            addView(spinner, new LayoutParams(Ui.dp(40), Ui.dp(40), Gravity.TOP | Gravity.CENTER_HORIZONTAL));
        }
    }

    void setPullEnabled(boolean value) {
        enabled = value;
        if (!value && !refreshing) {
            reset();
        }
    }

    /** La page a fini de se recharger : la pastille s'en va. */
    void finish() {
        removeCallbacks(giveUp);
        if (!refreshing) {
            return;
        }
        refreshing = false;
        spinner.spin(false);
        animateTo(0);
    }

    @Override
    public void onViewAdded(View child) {
        super.onViewAdded(child);
        if (child != spinner) {
            spinner.bringToFront();
        }
    }

    @Override
    public boolean onInterceptTouchEvent(MotionEvent event) {
        if (!enabled || refreshing || source == null) {
            return false;
        }
        switch (event.getActionMasked()) {
            case MotionEvent.ACTION_DOWN:
                downX = event.getX();
                downY = event.getY();
                eligible = true;
                dragging = false;
                break;
            case MotionEvent.ACTION_POINTER_DOWN:
                eligible = false;  // zoom à deux doigts : jamais d'actualisation
                break;
            case MotionEvent.ACTION_MOVE:
                if (!eligible || event.getPointerCount() > 1) {
                    return false;
                }
                float dy = event.getY() - downY;
                float dx = event.getX() - downX;
                if (dy < -slop) {
                    eligible = false;  // le geste a commencé vers le haut : c'est un défilement
                    return false;
                }
                if (dy > slop * 2 && dy > Math.abs(dx) * 1.5f && source.atTop()) {
                    dragging = true;
                    dragStartY = event.getY();
                    if (settle != null) {
                        settle.cancel();
                    }
                    spinner.setVisibility(VISIBLE);
                    return true;
                }
                break;
            default:
                break;
        }
        return false;
    }

    @Override
    public boolean onTouchEvent(MotionEvent event) {
        if (!dragging) {
            return false;
        }
        switch (event.getActionMasked()) {
            case MotionEvent.ACTION_MOVE:
                // Résistance : la pastille parcourt la moitié de la course du doigt, puis plafonne.
                setPull(Math.max(0, Math.min(maxPull, (event.getY() - dragStartY) * 0.5f)));
                return true;
            case MotionEvent.ACTION_UP:
                dragging = false;
                if (pull >= trigger) {
                    refreshing = true;
                    spinner.spin(true);
                    animateTo(trigger);
                    if (onRefresh != null) {
                        onRefresh.run();
                    }
                    // Filet de sécurité : une page qui ne finit jamais de charger ne garde pas la pastille.
                    postDelayed(giveUp, 8000);
                } else {
                    animateTo(0);
                }
                return true;
            case MotionEvent.ACTION_CANCEL:
                dragging = false;
                animateTo(0);
                return true;
            default:
                return true;
        }
    }

    private void reset() {
        dragging = false;
        if (settle != null) {
            settle.cancel();
        }
        setPull(0);
    }

    private void setPull(float value) {
        pull = value;
        spinner.setTranslationY(value - Ui.dp(40) + Math.min(value, trigger) * 0.25f);
        spinner.setProgress(Math.min(1f, value / trigger));
        spinner.setVisibility(value <= 0 && !refreshing ? INVISIBLE : VISIBLE);
    }

    private void animateTo(float target) {
        if (settle != null) {
            settle.cancel();
        }
        settle = ValueAnimator.ofFloat(pull, target);
        settle.setDuration(180);
        settle.setInterpolator(new DecelerateInterpolator());
        settle.addUpdateListener(animation -> setPull((float) animation.getAnimatedValue()));
        settle.start();
    }

    /** La pastille : un disque qui porte un arc, lequel tourne pendant le rechargement. */
    private static final class Spinner extends View {
        private final Paint circle = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint arc = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final RectF box = new RectF();
        private float progress;
        private float angle;
        private ValueAnimator rotation;

        Spinner(Context context, int circleColor, int arcColor) {
            super(context);
            circle.setColor(circleColor);
            arc.setColor(arcColor);
            arc.setStyle(Paint.Style.STROKE);
            arc.setStrokeWidth(Ui.dp(2.6f));
            arc.setStrokeCap(Paint.Cap.ROUND);
            setOutlineProvider(new android.view.ViewOutlineProvider() {
                @Override
                public void getOutline(View view, android.graphics.Outline outline) {
                    outline.setOval(0, 0, view.getWidth(), view.getHeight());
                }
            });
        }

        void setProgress(float value) {
            progress = value;
            invalidate();
        }

        void spin(boolean on) {
            if (rotation != null) {
                rotation.cancel();
                rotation = null;
            }
            if (on) {
                rotation = ValueAnimator.ofFloat(0, 360);
                rotation.setDuration(800);
                rotation.setRepeatCount(ValueAnimator.INFINITE);
                rotation.setInterpolator(new LinearInterpolator());
                rotation.addUpdateListener(animation -> {
                    angle = (float) animation.getAnimatedValue();
                    invalidate();
                });
                rotation.start();
            } else {
                angle = 0;
            }
        }

        @Override
        protected void onDetachedFromWindow() {
            super.onDetachedFromWindow();
            spin(false);
        }

        @Override
        protected void onDraw(Canvas canvas) {
            float w = getWidth();
            float h = getHeight();
            canvas.drawCircle(w / 2, h / 2, Math.min(w, h) / 2, circle);
            float inset = Ui.dp(11);
            box.set(inset, inset, w - inset, h - inset);
            boolean spinning = rotation != null;
            arc.setAlpha(spinning ? 255 : (int) (80 + 175 * progress));
            float sweep = spinning ? 270 : 300 * progress;
            canvas.drawArc(box, -90 + angle + (spinning ? 0 : 60 * progress), sweep, false, arc);
        }
    }
}
