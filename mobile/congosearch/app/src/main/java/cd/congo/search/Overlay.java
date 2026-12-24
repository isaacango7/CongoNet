package cd.congo.search;

import android.view.View;

/**
 * Ce qui se pose par-dessus la navigation : une feuille montant du bas (Sheet) ou un écran entier (Panel).
 * MainActivity en tient la pile ; le bouton Retour referme celui du dessus.
 */
abstract class Overlay {
    final MainActivity a;
    final Ui ui;
    View root;
    /** Appelé une fois, quand l'élément est refermé (quelle que soit la manière). */
    Runnable onDismiss;
    boolean attached;

    Overlay(MainActivity activity) {
        a = activity;
        ui = activity.ui;
    }

    void show() {
        a.showOverlay(this);
    }

    void dismiss() {
        a.dismissOverlay(this);
    }

    /** Retour : par défaut, refermer. */
    void onBack() {
        dismiss();
    }

    void animateIn() {
    }

    void animateOut(Runnable end) {
        end.run();
    }

    /** L'activité revient au premier plan ou les données ont changé : rafraîchir si besoin. */
    void refresh() {
    }
}
