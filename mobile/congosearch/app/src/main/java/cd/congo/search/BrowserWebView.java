package cd.congo.search;

import android.content.Context;
import android.view.MotionEvent;
import android.webkit.WebView;

/**
 * WebView qui sait dire si la page a buté contre son bord supérieur pendant le geste en cours :
 * c'est le seul signal fiable pour « tirer pour actualiser » (une zone défilante à l'intérieur de la page,
 * une carte ou un jeu ne le déclenchent pas).
 */
final class BrowserWebView extends WebView {
    private boolean topReached;

    BrowserWebView(Context context) {
        super(context);
    }

    boolean topReached() {
        return topReached && getScrollY() == 0;
    }

    @Override
    public boolean onTouchEvent(MotionEvent event) {
        if (event.getActionMasked() == MotionEvent.ACTION_DOWN) {
            topReached = false;
        }
        return super.onTouchEvent(event);
    }

    @Override
    protected void onOverScrolled(int scrollX, int scrollY, boolean clampedX, boolean clampedY) {
        super.onOverScrolled(scrollX, scrollY, clampedX, clampedY);
        if (clampedY && scrollY == 0) {
            topReached = true;
        }
    }
}
