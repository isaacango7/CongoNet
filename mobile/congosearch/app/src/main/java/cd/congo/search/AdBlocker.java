package cd.congo.search;

import android.content.Context;
import android.webkit.WebResourceResponse;

import java.io.BufferedReader;
import java.io.ByteArrayInputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.HashSet;
import java.util.Locale;
import java.util.Set;

/**
 * Bloqueur de publicités et de traqueurs : une liste de domaines embarquée (res/raw/bloqueurs.txt).
 * Une requête vers l'un de ces domaines, ou l'un de leurs sous-domaines, reçoit une réponse vide —
 * sauf si elle vient du site lui-même (un site n'est jamais bloqué chez lui).
 */
final class AdBlocker {
    private static volatile Set<String> hosts = Collections.emptySet();
    private static boolean loading;

    private AdBlocker() {}

    static synchronized void load(Context context) {
        if (loading) {
            return;
        }
        loading = true;
        final Context app = context.getApplicationContext();
        Thread thread = new Thread(() -> {
            Set<String> set = new HashSet<>(1024);
            try (BufferedReader reader = new BufferedReader(new InputStreamReader(app.getResources().openRawResource(R.raw.bloqueurs), StandardCharsets.UTF_8))) {
                String line;
                while ((line = reader.readLine()) != null) {
                    line = line.trim();
                    if (!line.isEmpty() && line.charAt(0) != '#') {
                        set.add(line.toLowerCase(Locale.ROOT));
                    }
                }
            } catch (Exception e) {
                // Liste illisible : le navigateur fonctionne sans bloqueur.
            }
            hosts = set;
        }, "bloqueur");
        thread.setDaemon(true);
        thread.start();
    }

    static int size() {
        return hosts.size();
    }

    /** Vrai si `host` ou l'un de ses domaines parents est dans la liste. */
    static boolean listed(String host) {
        Set<String> set = hosts;
        String name = host;
        while (true) {
            if (set.contains(name)) {
                return true;
            }
            int dot = name.indexOf('.');
            if (dot < 0 || dot == name.length() - 1) {
                return false;
            }
            name = name.substring(dot + 1);
        }
    }

    /** Vrai s'il faut bloquer cette requête faite par la page de `pageHost`. */
    static boolean blocks(String requestHost, String pageHost) {
        if (requestHost == null || requestHost.isEmpty() || !listed(requestHost)) {
            return false;
        }
        return pageHost == null || pageHost.isEmpty() || !Urls.sameSite(requestHost, pageHost);
    }

    static WebResourceResponse empty() {
        return new WebResourceResponse("text/plain", "utf-8", new ByteArrayInputStream(new byte[0]));
    }
}
