package cd.congo.search;

import android.app.Application;
import android.webkit.WebView;

import java.io.File;

/**
 * Point d'entrée de chaque processus de CongoSearch.
 *
 * Le processus « :prive » (navigation privée) reçoit son propre dossier de données WebView : cookies, cache et
 * stockage des sites y sont séparés du reste, et effacés au démarrage du processus comme à la fermeture du
 * dernier onglet privé. Rien de ce qui s'y passe ne rejoint la navigation normale.
 */
public class App extends Application {
    static final String PRIVATE_SUFFIX = "prive";

    private static boolean privateProcess;

    static boolean isPrivateProcess() {
        return privateProcess;
    }

    @Override
    public void onCreate() {
        super.onCreate();
        String name = getProcessName();
        privateProcess = name != null && name.endsWith(":" + PRIVATE_SUFFIX);
        if (privateProcess) {
            wipePrivateData(this);
            WebView.setDataDirectorySuffix(PRIVATE_SUFFIX);
        }
        Reseau.init(this);
    }

    /** Efface tout ce que la navigation privée a pu laisser sur le disque. */
    static void wipePrivateData(Application app) {
        wipeMatching(app.getDataDir());
        wipeMatching(app.getCacheDir());
        File code = app.getCodeCacheDir();
        wipeMatching(code);
    }

    private static void wipeMatching(File dir) {
        File[] children = dir == null ? null : dir.listFiles();
        if (children == null) {
            return;
        }
        for (File child : children) {
            String name = child.getName().toLowerCase(java.util.Locale.ROOT);
            if (name.contains("webview_" + PRIVATE_SUFFIX) || name.endsWith("_" + PRIVATE_SUFFIX)) {
                delete(child);
            }
        }
    }

    static void delete(File file) {
        File[] children = file.listFiles();
        if (children != null) {
            for (File child : children) {
                delete(child);
            }
        }
        file.delete();
    }
}
