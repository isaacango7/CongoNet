package cd.congo.gpt;

import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.provider.MediaStore;
import android.util.Log;
import android.webkit.JavascriptInterface;
import android.webkit.MimeTypeMap;
import android.widget.Toast;

import java.io.OutputStream;
import java.nio.charset.StandardCharsets;

/**
 * Pont entre la page Congo GPT et le téléphone (window.CongoGPTApp) : copier, partager, enregistrer un
 * fichier, teinte des barres système. Il n'obéit qu'à la page https://gpt.congo.cd, ne lit rien sur le
 * téléphone et ne demande aucune permission.
 */
final class Bridge {

    static final String NAME = "CongoGPTApp";
    private static final int MAX = 2 * 1024 * 1024;

    private final MainActivity activity;

    Bridge(MainActivity activity) {
        this.activity = activity;
    }

    private boolean refused(String text) {
        return !activity.trusted() || text == null || text.length() > MAX;
    }

    @JavascriptInterface
    public String version() {
        try {
            return activity.getPackageManager().getPackageInfo(activity.getPackageName(), 0).versionName;
        } catch (Exception e) {
            return "";
        }
    }

    @JavascriptInterface
    public void theme(boolean dark) {
        activity.runOnUiThread(() -> {
            if (activity.trusted()) {
                activity.webTheme(dark);
            }
        });
    }

    @JavascriptInterface
    public void copy(String text) {
        if (refused(text)) {
            return;
        }
        activity.runOnUiThread(() -> {
            ClipboardManager clipboard = activity.getSystemService(ClipboardManager.class);
            if (clipboard == null) {
                return;
            }
            try {
                clipboard.setPrimaryClip(ClipData.newPlainText(activity.getString(R.string.app_nom), text));
                if (Build.VERSION.SDK_INT < 33) {  // Android 13+ affiche déjà sa propre confirmation
                    Toast.makeText(activity, R.string.copie, Toast.LENGTH_SHORT).show();
                }
            } catch (RuntimeException e) {
                Log.w(MainActivity.TAG, "Copie impossible", e);  // texte trop volumineux pour le presse-papiers
            }
        });
    }

    @JavascriptInterface
    public void share(String text) {
        if (refused(text)) {
            return;
        }
        activity.runOnUiThread(() -> send(text, null));
    }

    /** Enregistre un fichier créé par la page (code, tableau CSV, discussion) dans Téléchargements/Congo GPT. */
    @JavascriptInterface
    public void save(String name, String mime, String text) {
        if (refused(text)) {
            return;
        }
        String clean = (name == null ? "" : name).replaceAll("[^\\p{L}\\p{N} ._-]", "_").trim();
        if (clean.isEmpty() || clean.startsWith(".")) {
            clean = "congo-gpt.txt";
        }
        final String file = clean.length() > 80 ? clean.substring(clean.length() - 80) : clean;
        if (Build.VERSION.SDK_INT < 29) {
            // Android 9 : pas d'enregistrement sans permission de stockage ; on propose de l'envoyer ailleurs.
            activity.runOnUiThread(() -> send(text, file));
            return;
        }
        new Thread(() -> {
            boolean saved = false;
            try {
                // Type déduit de l'extension : un type qui ne lui correspond pas ferait renommer le fichier par Android.
                int dot = file.lastIndexOf('.');
                String known = dot < 0 ? null : MimeTypeMap.getSingleton().getMimeTypeFromExtension(file.substring(dot + 1).toLowerCase(java.util.Locale.ROOT));
                ContentValues values = new ContentValues();
                values.put(MediaStore.MediaColumns.DISPLAY_NAME, file);
                values.put(MediaStore.MediaColumns.MIME_TYPE, known == null ? "application/octet-stream" : known);
                values.put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/Congo GPT");
                ContentResolver resolver = activity.getContentResolver();
                Uri target = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values);
                if (target != null) {
                    try (OutputStream out = resolver.openOutputStream(target)) {
                        if (out != null) {
                            out.write(text.getBytes(StandardCharsets.UTF_8));
                            saved = true;
                        }
                    }
                    if (!saved) {
                        resolver.delete(target, null, null);
                    }
                }
            } catch (Exception e) {
                Log.w(MainActivity.TAG, "Enregistrement impossible", e);
            }
            final boolean done = saved;
            activity.runOnUiThread(() -> Toast.makeText(activity, done ? activity.getString(R.string.enregistre, file)
                    : activity.getString(R.string.enregistrement_impossible), Toast.LENGTH_LONG).show());
        }, "congogpt-fichier").start();
    }

    private void send(String text, String subject) {
        Intent intent = new Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, text);
        if (subject != null) {
            intent.putExtra(Intent.EXTRA_SUBJECT, subject);
        }
        try {
            activity.startActivity(Intent.createChooser(intent, activity.getString(R.string.partager)));
        } catch (RuntimeException e) {
            Log.w(MainActivity.TAG, "Partage impossible", e);  // texte trop volumineux pour être transmis
        }
    }
}
