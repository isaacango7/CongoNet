package cd.congo.search;

import android.net.Uri;

import java.io.UnsupportedEncodingException;
import java.net.URLEncoder;
import java.util.Arrays;
import java.util.HashSet;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Pattern;

/** Adresses : ce que l'on tape devient une adresse ou une recherche ; ce que l'on affiche est raccourci. */
final class Urls {
    /** Moteurs proposés : clé du réglage, nom affiché, adresse de recherche. CongoSearch est le moteur par défaut. */
    static final String[][] ENGINES = {
            {"congo", "CongoSearch", "https://congo.cd/search?q="},
            {"duckduckgo", "DuckDuckGo", "https://duckduckgo.com/?q="},
            {"google", "Google", "https://www.google.com/search?q="},
            {"bing", "Bing", "https://www.bing.com/search?q="},
    };

    private static final Pattern SPACE = Pattern.compile("\\s");
    private static final Pattern IPV4 = Pattern.compile("[0-9]{1,3}(\\.[0-9]{1,3}){3}");
    private static final Pattern LABEL = Pattern.compile("[\\p{L}\\p{N}]([\\p{L}\\p{N}-]{0,61}[\\p{L}\\p{N}])?");
    private static final Pattern TLD = Pattern.compile("\\p{L}{2,24}");
    /** Fins de mots qui ressemblent à un domaine mais désignent un fichier : « rapport.pdf » est une recherche. */
    private static final Set<String> FILE_ENDINGS = new HashSet<>(Arrays.asList(
            "txt", "pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "jpg", "jpeg", "png", "gif", "webp", "svg",
            "mp3", "mp4", "mkv", "avi", "apk", "zip", "rar", "exe", "html", "htm", "php", "js", "css", "json", "xml", "csv"));

    private Urls() {}

    /** Résultat de la lecture d'une saisie. */
    static final class Target {
        final String url;
        /** Adresse devinée en https sans que le protocole ait été tapé : repli possible sur http. */
        final boolean guessedHttps;
        final boolean search;

        Target(String url, boolean guessedHttps, boolean search) {
            this.url = url;
            this.guessedHttps = guessedHttps;
            this.search = search;
        }
    }

    /** Une adresse si la saisie y ressemble (« congo.cd », « 10.0.0.1:8080/x », « https://… »), sinon une recherche. */
    static Target fromInput(String raw, String engine) {
        String text = raw == null ? "" : raw.trim();
        if (text.isEmpty()) {
            return null;
        }
        String lower = text.toLowerCase(Locale.ROOT);
        if (lower.startsWith("http://") || lower.startsWith("https://")) {
            return new Target(text.replace(" ", "%20"), false, false);
        }
        if (lower.equals("about:blank")) {
            return new Target("about:blank", false, false);
        }
        if (!SPACE.matcher(text).find() && !text.contains("@")) {
            int cut = text.length();
            for (char stop : new char[]{'/', '?', '#'}) {
                int at = text.indexOf(stop);
                if (at >= 0 && at < cut) {
                    cut = at;
                }
            }
            String authority = text.substring(0, cut);
            String host = authority;
            boolean port = false;
            int colon = authority.lastIndexOf(':');
            if (colon > 0 && authority.substring(colon + 1).matches("[0-9]{1,5}")) {
                host = authority.substring(0, colon);
                port = true;
            }
            boolean local = IPV4.matcher(host).matches() || host.equalsIgnoreCase("localhost");
            if (local || isHostName(host, cut < text.length() || port)) {
                if (Reseau.isCongoHost(host)) {
                    return new Target("https://" + text, false, false);
                }
                // Adresse locale : presque toujours un service sans certificat.
                return local ? new Target("http://" + text, false, false) : new Target("https://" + text, true, false);
            }
        }
        return new Target(search(engine, text), false, true);
    }

    private static boolean isHostName(String host, boolean hasMore) {
        if (!host.contains(".") || host.length() > 253) {
            return false;
        }
        String[] labels = host.split("\\.", -1);
        for (String label : labels) {
            if (!LABEL.matcher(label).matches()) {
                return false;
            }
        }
        String last = labels[labels.length - 1].toLowerCase(Locale.ROOT);
        if (!TLD.matcher(last).matches()) {
            return false;
        }
        return hasMore || !FILE_ENDINGS.contains(last);
    }

    static String search(String engine, String query) {
        String base = ENGINES[0][2];
        for (String[] candidate : ENGINES) {
            if (candidate[0].equals(engine)) {
                base = candidate[2];
            }
        }
        try {
            return base + URLEncoder.encode(query, "UTF-8");
        } catch (UnsupportedEncodingException e) {
            return base;
        }
    }

    static String engineName(String engine) {
        for (String[] candidate : ENGINES) {
            if (candidate[0].equals(engine)) {
                return candidate[1];
            }
        }
        return ENGINES[0][1];
    }

    static boolean isHttp(String url) {
        return url != null && (url.startsWith("http://") || url.startsWith("https://"));
    }

    static boolean isHttps(String url) {
        return url != null && url.startsWith("https://");
    }

    /** Nom d'hôte en minuscules, ou "". */
    static String host(String url) {
        if (url == null) {
            return "";
        }
        try {
            String host = Uri.parse(url).getHost();
            return host == null ? "" : host.toLowerCase(Locale.ROOT);
        } catch (RuntimeException e) {
            return "";
        }
    }

    /** « https://exemple.cd » ou « https://exemple.cd:8443 » : l'origine au sens du web, ou null. */
    static String origin(String url) {
        if (!isHttp(url)) {
            return null;
        }
        try {
            Uri uri = Uri.parse(url);
            String host = uri.getHost();
            if (host == null || host.isEmpty()) {
                return null;
            }
            int port = uri.getPort();
            boolean usual = port < 0 || (port == 443 && "https".equals(uri.getScheme())) || (port == 80 && "http".equals(uri.getScheme()));
            return uri.getScheme() + "://" + host.toLowerCase(Locale.ROOT) + (usual ? "" : ":" + port);
        } catch (RuntimeException e) {
            return null;
        }
    }

    /** Nom de site lisible : sans « www. ». */
    static String site(String host) {
        if (host == null) {
            return "";
        }
        return host.startsWith("www.") ? host.substring(4) : host;
    }

    /** Adresse courte pour les listes : sans protocole, sans « www. », sans barre finale. */
    static String display(String url) {
        if (url == null) {
            return "";
        }
        String text = url;
        if (text.startsWith("https://")) {
            text = text.substring(8);
        } else if (text.startsWith("http://")) {
            text = text.substring(7);
        }
        if (text.startsWith("www.")) {
            text = text.substring(4);
        }
        if (text.endsWith("/") && text.indexOf('/') == text.length() - 1) {
            text = text.substring(0, text.length() - 1);
        }
        return text;
    }

    /** Deux noms d'hôte du même site (même domaine enregistrable, à peu de chose près) : « a.exemple.cd » et « exemple.cd ». */
    static boolean sameSite(String hostA, String hostB) {
        return base(hostA).equals(base(hostB));
    }

    private static String base(String host) {
        if (host == null) {
            return "";
        }
        String[] labels = host.split("\\.");
        int n = labels.length;
        if (n <= 2 || IPV4.matcher(host).matches()) {
            return host;
        }
        // « exemple.co.uk », « exemple.com.cd » : le suffixe public tient en deux étiquettes courtes.
        String second = labels[n - 2];
        boolean compound = labels[n - 1].length() == 2 && (second.length() <= 3 || second.equals("gouv"))
                && Arrays.asList("co", "com", "org", "net", "gov", "gouv", "ac", "edu", "or", "ne", "go").contains(second);
        int keep = compound ? 3 : 2;
        StringBuilder out = new StringBuilder();
        for (int i = Math.max(0, n - keep); i < n; i++) {
            if (out.length() > 0) {
                out.append('.');
            }
            out.append(labels[i]);
        }
        return out.toString();
    }
}
