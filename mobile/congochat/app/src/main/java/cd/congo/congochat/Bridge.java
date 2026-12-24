package cd.congo.congochat;

import android.content.Context;
import android.graphics.Color;
import android.os.Build;
import android.util.Log;
import android.webkit.JavascriptInterface;

/**
 * Pont JavaScript exposé à l'interface web sous le nom window.CongoChatNative.
 *
 * SÉCURITÉ : le WebView injecte cet objet dans toute page qu'il charge, y compris compte.congo.cd
 * pendant la connexion. Chaque méthode vérifie donc d'abord que la page principale affichée est bien
 * https://congochat.congo.cd ; sinon elle ne fait rien (et renvoie "" quand elle a une valeur de retour).
 * Les méthodes sont appelées par le WebView sur un fil qui n'est pas le fil principal.
 */
final class Bridge {
    static final String NAME = "CongoChatNative";

    private final MainActivity activity;
    private final Context app;

    Bridge(MainActivity activity) {
        this.activity = activity;
        this.app = activity.getApplicationContext();
    }

    /** Vrai si l'appel vient de l'interface CongoChat. */
    private boolean trusted(String method) {
        if (Api.isAppUrl(activity.pageUrl)) {
            return true;
        }
        Log.w(Notices.TAG, "Pont refusé (" + method + ") : la page affichée n'est pas CongoChat");
        return false;
    }

    /** Enregistre le jeton de session (chiffré) et démarre l'écoute des messages en arrière-plan. */
    @JavascriptInterface
    public void setSession(String token) {
        if (!trusted("setSession") || token == null) {
            return;
        }
        String value = token.trim();
        if (value.isEmpty() || value.length() > 4096 || !value.matches("[\\x21-\\x7e]+")) {
            return;
        }
        if (!Api.saveToken(app, value)) {
            Log.w(Notices.TAG, "Session non enregistrée : coffre de clés indisponible");
            return;
        }
        activity.runOnUiThread(() -> SyncService.start(app));
    }

    /** Efface la session et arrête l'écoute. */
    @JavascriptInterface
    public void clearSession() {
        if (!trusted("clearSession")) {
            return;
        }
        Api.forget(app);
        SyncService.activeThread = "";
        Shares.clear();
        activity.runOnUiThread(() -> {
            SyncService.stop(app);
            CallService.stop(app);
            Notices.cancelAll(app);
            activity.callChanged(false, false);
        });
    }

    /** Discussion affichée (« » si aucune) : pas de notification pour elle tant que l'interface est à l'écran. */
    @JavascriptInterface
    public void setActiveThread(String threadId) {
        if (!trusted("setActiveThread")) {
            return;
        }
        String id = threadId == null ? "" : threadId.trim();
        if (id.length() > 120) {
            return;
        }
        SyncService.activeThread = id;
        if (!id.isEmpty() && MainActivity.interfaceVisible()) {
            Notices.cancelThread(app, id);
        }
    }

    /** Couleur des barres système ; `dark` : thème sombre, donc icônes claires. */
    @JavascriptInterface
    public void setTheme(boolean dark, String barColorHex) {
        if (!trusted("setTheme")) {
            return;
        }
        final int color;
        try {
            color = Color.parseColor(barColorHex == null ? "" : barColorHex.trim()) | 0xFF000000;
        } catch (RuntimeException e) {
            return;  // couleur illisible : on garde les barres actuelles
        }
        activity.runOnUiThread(() -> activity.webTheme(dark, color));
    }

    /** Télécharge `path` (relatif, ex. /api/media/<id>?download=1) vers « Téléchargements ». */
    @JavascriptInterface
    public void download(String path, String filename, String mime) {
        if (!trusted("download") || path == null) {
            return;
        }
        // Chemin relatif uniquement : le jeton ne doit jamais partir vers un autre hôte.
        if (!path.startsWith("/") || path.startsWith("//") || path.length() > 2000) {
            return;
        }
        Downloads.start(app, path, filename, mime);
    }

    /**
     * Partage reçu d'une autre application, remis une seule fois :
     * {"text":"…","files":[{"name":"…","mime":"…","size":123,"url":"https://congochat.congo.cd/__native/share/<jeton>/<i>"}]}
     * ou "" s'il n'y en a pas. `size` vaut -1 quand l'application d'origine ne l'indique pas.
     */
    @JavascriptInterface
    public String takeShare() {
        if (!trusted("takeShare")) {
            return "";
        }
        return Shares.take();
    }

    /** Début ou fin d'un appel : service « Appel en cours », mode communication, écran allumé en vidéo. */
    @JavascriptInterface
    public void callState(boolean active, boolean video) {
        if (!trusted("callState")) {
            return;
        }
        activity.runOnUiThread(() -> {
            if (active) {
                CallService.start(app, video);
            } else {
                CallService.stop(app);
            }
            activity.callChanged(active, video);
        });
    }

    @JavascriptInterface
    public void setSpeaker(boolean on) {
        if (!trusted("setSpeaker")) {
            return;
        }
        activity.runOnUiThread(() -> CallService.speaker(app, on));
    }

    // ------------------------------------------------------------------ numéro de téléphone et contacts
    // Les réponses arrivent dans la page par window.CongoChat.native(nom, données).

    /** Cartes SIM du téléphone et leurs numéros → « sims ». `ask` : demander la permission si elle manque. */
    @JavascriptInterface
    public void phoneSims(boolean ask) {
        if (!trusted("phoneSims")) {
            return;
        }
        activity.runOnUiThread(() -> {
            if (ask && !Phone.canReadSims(app)) {
                activity.requestPermissions(Phone.simPermissions(), Phone.REQ_SIMS);
            } else {
                MainActivity.emit("sims", Phone.sims(app));
            }
        });
    }

    /** Prouve que `number` (+243…) est bien un numéro de ce téléphone, par un SMS envoyé à soi-même → « verify ». */
    @JavascriptInterface
    public void phoneVerify(int sub, String number) {
        if (!trusted("phoneVerify")) {
            return;
        }
        MainActivity.emit("verify", Phone.startProof(activity, sub, number));
    }

    /** Création du compte ou connexion → « auth ». {"mode":"register"|"login","sub":1,"phone":"+243…","pin":"…","name":"…"} */
    @JavascriptInterface
    public void phoneAuth(String request) {
        if (!trusted("phoneAuth")) {
            return;
        }
        Phone.auth(app, request);
    }

    /** Envoie le répertoire au serveur pour retrouver les contacts qui ont CongoChat → « contacts ». */
    @JavascriptInterface
    public void contactsSync(boolean ask) {
        if (!trusted("contactsSync")) {
            return;
        }
        activity.runOnUiThread(() -> {
            if (ask && !Phone.has(app, android.Manifest.permission.READ_CONTACTS)) {
                activity.requestPermissions(new String[]{android.Manifest.permission.READ_CONTACTS}, Phone.REQ_CONTACTS);
            } else {
                Phone.syncContacts(app);
            }
        });
    }

    /** {"version":"1.0.0","sdk":35} : version de l'application et niveau d'API d'Android. */
    @JavascriptInterface
    public String appInfo() {
        if (!trusted("appInfo")) {
            return "";
        }
        return Api.obj("version", Api.version(app), "sdk", Build.VERSION.SDK_INT).toString();
    }
}
