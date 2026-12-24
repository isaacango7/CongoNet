package cd.congo.search;

import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.util.Base64;
import android.webkit.CookieManager;
import android.webkit.MimeTypeMap;
import android.webkit.URLUtil;
import android.widget.Toast;

import java.io.File;
import java.io.FileOutputStream;
import java.io.OutputStream;
import java.net.URLDecoder;
import java.util.Locale;

/**
 * Téléchargements du navigateur. Le travail est fait par DownloadService, dans le processus principal,
 * pour continuer quand la fenêtre passe en arrière-plan ; cette classe prépare la demande et ouvre les fichiers.
 * Tous les fichiers sont lus par le navigateur lui-même (et non par le gestionnaire d'Android) : c'est ce qui
 * permet de télécharger depuis les sites CongoNet, avec leur certificat et à travers le relais.
 */
final class Downloads {
    static final String ACTION_START = "cd.congo.search.TELECHARGER";
    static final String ACTION_CANCEL = "cd.congo.search.ANNULER";
    static final String EXTRA_ID = "id";
    static final String EXTRA_URL = "url";
    static final String EXTRA_NAME = "nom";
    static final String EXTRA_MIME = "mime";
    static final String EXTRA_LENGTH = "taille";
    static final String EXTRA_AGENT = "agent";
    static final String EXTRA_COOKIE = "cookie";
    static final String EXTRA_REFERER = "provenance";
    static final String EXTRA_DISPOSITION = "disposition";
    static final String EXTRA_PRIVATE = "prive";
    /** Fichier déjà complet dans le cache (adresse data: ou blob:) : il n'y a plus qu'à le ranger. */
    static final String EXTRA_LOCAL = "fichier";

    private Downloads() {}

    /** Lance le téléchargement d'une adresse http(s). */
    static void start(Context c, String url, String userAgent, String disposition, String mime, long length, String referer, boolean priv) {
        if (url == null) {
            return;
        }
        if (url.startsWith("data:")) {
            startData(c, url);
            return;
        }
        if (!Urls.isHttp(url)) {
            Toast.makeText(c, "Ce téléchargement n'est pas pris en charge.", Toast.LENGTH_LONG).show();
            return;
        }
        String cookie = null;
        try {
            cookie = CookieManager.getInstance().getCookie(url);
        } catch (RuntimeException ignored) {
            // Pas de cookies disponibles : le téléchargement part sans.
        }
        Intent intent = new Intent(c, DownloadService.class).setAction(ACTION_START)
                .putExtra(EXTRA_URL, url)
                .putExtra(EXTRA_NAME, fileName(url, disposition, mime))
                .putExtra(EXTRA_MIME, mime == null ? "" : mime)
                .putExtra(EXTRA_LENGTH, length)
                .putExtra(EXTRA_AGENT, userAgent)
                .putExtra(EXTRA_COOKIE, cookie)
                .putExtra(EXTRA_REFERER, referer)
                .putExtra(EXTRA_DISPOSITION, disposition)
                .putExtra(EXTRA_PRIVATE, priv);
        launch(c, intent);
    }

    /** Adresse « data: » : le contenu est dans l'adresse elle-même. */
    private static void startData(Context c, String url) {
        try {
            int comma = url.indexOf(',');
            if (comma < 0) {
                throw new IllegalArgumentException();
            }
            String head = url.substring(5, comma);
            String mime = head.split(";")[0].trim();
            if (mime.isEmpty()) {
                mime = "text/plain";
            }
            byte[] bytes = head.toLowerCase(Locale.ROOT).endsWith(";base64")
                    ? Base64.decode(url.substring(comma + 1), Base64.DEFAULT)
                    : URLDecoder.decode(url.substring(comma + 1), "UTF-8").getBytes("UTF-8");
            saveBytes(c, bytes, null, mime);
        } catch (Exception e) {
            Toast.makeText(c, "Téléchargement impossible", Toast.LENGTH_LONG).show();
        }
    }

    /** Range dans « Téléchargements » un contenu déjà en mémoire (data:, blob:). */
    static void saveBytes(Context c, byte[] bytes, String name, String mime) throws java.io.IOException {
        File dir = new File(c.getCacheDir(), "depot");
        dir.mkdirs();
        File temp = File.createTempFile("contenu", ".tmp", dir);
        try (OutputStream out = new FileOutputStream(temp)) {
            out.write(bytes);
        }
        String finalName = name;
        if (finalName == null || finalName.trim().isEmpty()) {
            String extension = MimeTypeMap.getSingleton().getExtensionFromMimeType(mime);
            finalName = "telechargement" + (extension == null ? "" : "." + extension);
        }
        Intent intent = new Intent(c, DownloadService.class).setAction(ACTION_START)
                .putExtra(EXTRA_URL, "")
                .putExtra(EXTRA_NAME, safeName(finalName))
                .putExtra(EXTRA_MIME, mime == null ? "" : mime)
                .putExtra(EXTRA_LENGTH, (long) bytes.length)
                .putExtra(EXTRA_LOCAL, temp.getPath());
        launch(c, intent);
    }

    private static void launch(Context c, Intent intent) {
        try {
            c.startForegroundService(intent);
        } catch (RuntimeException e) {
            Toast.makeText(c, "Téléchargement impossible pour le moment", Toast.LENGTH_LONG).show();
        }
    }

    static void cancel(Context c, long id) {
        try {
            c.startService(new Intent(c, DownloadService.class).setAction(ACTION_CANCEL).putExtra(EXTRA_ID, id));
        } catch (RuntimeException ignored) {
            // Service arrêté : il n'y a plus rien à annuler.
        }
    }

    static String fileName(String url, String disposition, String mime) {
        String type = mime == null || mime.isEmpty() || mime.equals("application/octet-stream") ? null : mime;
        return safeName(URLUtil.guessFileName(url, disposition, type));
    }

    /** Nom de fichier sans chemin ni caractère piégé. */
    static String safeName(String raw) {
        String name = raw == null ? "" : raw.replaceAll("[\\\\/:*?\"<>|\\p{Cntrl}]", "_").trim();
        while (name.startsWith(".")) {
            name = name.substring(1);
        }
        if (name.length() > 120) {
            int dot = name.lastIndexOf('.');
            String ext = dot > 0 && name.length() - dot <= 12 ? name.substring(dot) : "";
            name = name.substring(0, 120 - ext.length()) + ext;
        }
        return name.isEmpty() ? "fichier" : name;
    }

    static String mimeOf(Store.Download download) {
        if (download.mime != null && !download.mime.isEmpty() && !download.mime.equals("application/octet-stream")) {
            return download.mime;
        }
        return LocalFiles.mime(download.name);
    }

    static Intent viewIntent(String uri, String mime) {
        return new Intent(Intent.ACTION_VIEW)
                .setDataAndType(Uri.parse(uri), mime)
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
    }

    /** Ouvre un fichier téléchargé avec l'application qui sait le lire (un APK lance l'installation). */
    static void open(Context c, Store.Download download) {
        if (download.status != Store.Download.DONE || download.uri == null || download.uri.isEmpty()) {
            return;
        }
        try {
            c.startActivity(viewIntent(download.uri, mimeOf(download)));
        } catch (ActivityNotFoundException e) {
            Toast.makeText(c, "Aucune application ne peut ouvrir ce fichier.", Toast.LENGTH_LONG).show();
        } catch (RuntimeException e) {
            Toast.makeText(c, "Ce fichier n'existe plus.", Toast.LENGTH_LONG).show();
        }
    }

    /** Supprime le fichier lui-même (pas seulement la ligne de la liste). */
    static void deleteFile(Context c, Store.Download download) {
        if (download.uri == null || download.uri.isEmpty()) {
            return;
        }
        try {
            Uri uri = Uri.parse(download.uri);
            File local = LocalFiles.file(c, uri);
            if (local != null) {
                local.delete();
            } else {
                c.getContentResolver().delete(uri, null, null);
            }
        } catch (RuntimeException ignored) {
            // Fichier déjà supprimé depuis une autre application.
        }
    }

    static String size(long bytes) {
        if (bytes < 0) {
            return "";
        }
        if (bytes < 1024) {
            return bytes + " o";
        }
        double value = bytes / 1024.0;
        String[] units = {"Ko", "Mo", "Go", "To"};
        int unit = 0;
        while (value >= 1024 && unit < units.length - 1) {
            value /= 1024;
            unit++;
        }
        return String.format(Locale.FRANCE, value >= 100 ? "%.0f %s" : "%.1f %s", value, units[unit]);
    }
}
