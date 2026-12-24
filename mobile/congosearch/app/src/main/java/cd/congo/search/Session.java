package cd.congo.search;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;

/**
 * Session de navigation : la liste des onglets et l'historique de chacun, écrits sur le disque pour les retrouver
 * après la fermeture de l'application (ou son arrêt par Android). La navigation privée n'écrit jamais rien.
 */
final class Session {
    private final MainActivity a;
    private long restoredCurrentId = -1;

    Session(MainActivity activity) {
        a = activity;
    }

    private File dir() {
        File dir = new File(a.getFilesDir(), "session");
        dir.mkdirs();
        return dir;
    }

    private File stateFile(long id) {
        return new File(dir(), "etat-" + id + ".bin");
    }

    void save() {
        if (a.privateMode || a.tabs.isEmpty()) {
            return;
        }
        try {
            JSONArray list = new JSONArray();
            for (Tab tab : a.tabs) {
                JSONObject entry = new JSONObject();
                entry.put("id", tab.id);
                entry.put("url", tab.url);
                entry.put("titre", tab.title);
                entry.put("accueil", tab.home);
                entry.put("depuisAccueil", tab.fromHome);
                entry.put("ordinateur", tab.desktop);
                entry.put("parent", tab.parentId);
                list.put(entry);
                // L'historique de la page (précédent/suivant) : seulement pour les onglets qui en ont un en mémoire.
                if (tab.web != null || tab.saved != null) {
                    byte[] bytes = tab.stateBytes();
                    if (bytes != null && bytes.length > 0 && bytes.length < 2 * 1024 * 1024) {
                        write(stateFile(tab.id), bytes);
                    }
                }
            }
            JSONObject session = new JSONObject();
            session.put("courant", a.current() == null ? -1 : a.current().id);
            session.put("onglets", list);
            File target = new File(dir(), "onglets.json");
            File temp = new File(dir(), "onglets.json.tmp");
            write(temp, session.toString().getBytes(StandardCharsets.UTF_8));
            if (!temp.renameTo(target)) {
                write(target, session.toString().getBytes(StandardCharsets.UTF_8));
                temp.delete();
            }
        } catch (Exception ignored) {
            // Session non enregistrée : au pire, le prochain lancement ouvre un nouvel onglet.
        }
    }

    /** Recrée les onglets enregistrés, endormis : chacun se réveille quand on l'affiche. */
    void restore() {
        File file = new File(dir(), "onglets.json");
        if (!file.isFile()) {
            return;
        }
        try {
            JSONObject session = new JSONObject(new String(read(file), StandardCharsets.UTF_8));
            JSONArray list = session.getJSONArray("onglets");
            restoredCurrentId = session.optLong("courant", -1);
            java.util.Set<String> keep = new java.util.HashSet<>();
            for (int i = 0; i < list.length() && i < 200; i++) {
                JSONObject entry = list.getJSONObject(i);
                Tab tab = new Tab(a, entry.getLong("id"));
                tab.url = entry.optString("url", "");
                tab.title = entry.optString("titre", "");
                tab.home = entry.optBoolean("accueil", true) || !Urls.isHttp(tab.url);
                tab.fromHome = entry.optBoolean("depuisAccueil", true);
                tab.desktop = entry.optBoolean("ordinateur", false);
                tab.parentId = entry.optLong("parent", -1);
                tab.favicon = Favicons.get(a, Urls.host(tab.url));
                File state = stateFile(tab.id);
                if (state.isFile()) {
                    tab.restoreBytes(read(state));
                    keep.add(state.getName());
                }
                a.tabs.add(tab);
            }
            // États d'onglets qui n'existent plus.
            File[] files = dir().listFiles();
            for (int i = 0; files != null && i < files.length; i++) {
                if (files[i].getName().startsWith("etat-") && !keep.contains(files[i].getName())) {
                    files[i].delete();
                }
            }
        } catch (Exception e) {
            a.tabs.clear();
        }
    }

    Tab restoredCurrent() {
        for (Tab tab : a.tabs) {
            if (tab.id == restoredCurrentId) {
                return tab;
            }
        }
        return null;
    }

    void forget(Tab tab) {
        if (!a.privateMode) {
            stateFile(tab.id).delete();
        }
    }

    /** « Effacer les données de navigation » : la session enregistrée part avec le reste. */
    void clear() {
        File[] files = dir().listFiles();
        for (int i = 0; files != null && i < files.length; i++) {
            files[i].delete();
        }
    }

    private static void write(File file, byte[] bytes) throws java.io.IOException {
        try (OutputStream out = new FileOutputStream(file)) {
            out.write(bytes);
        }
    }

    private static byte[] read(File file) throws java.io.IOException {
        try (InputStream in = new FileInputStream(file); ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            byte[] buffer = new byte[16384];
            int n;
            while ((n = in.read(buffer)) != -1) {
                out.write(buffer, 0, n);
            }
            return out.toByteArray();
        }
    }
}
