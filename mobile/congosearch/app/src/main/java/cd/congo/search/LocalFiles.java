package cd.congo.search;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.Environment;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;
import android.webkit.MimeTypeMap;

import java.io.File;
import java.io.FileNotFoundException;
import java.io.IOException;
import java.util.List;
import java.util.Locale;

/**
 * Fournisseur de fichiers minimal (l'application n'embarque pas le FileProvider d'AndroidX).
 * Deux dossiers seulement :
 *   captures/         photos et vidéos prises pour un envoi de fichier (cache, écrites par l'appareil photo) ;
 *   telechargements/  fichiers téléchargés sur Android 9, où le dossier public demande une permission.
 * Jamais exporté : une autre application n'y accède qu'avec l'autorisation ponctuelle jointe à l'intent.
 */
public class LocalFiles extends ContentProvider {
    static final String AUTHORITY = "cd.congo.search.fichiers";
    static final String CAPTURES = "captures";
    static final String DOWNLOADS = "telechargements";

    static File directory(Context c, String root) {
        File dir;
        if (CAPTURES.equals(root)) {
            dir = new File(c.getCacheDir(), "captures");
        } else if (DOWNLOADS.equals(root)) {
            File external = c.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS);
            dir = external != null ? external : new File(c.getFilesDir(), "telechargements");
        } else {
            return null;
        }
        dir.mkdirs();
        return dir;
    }

    static Uri uri(String root, String name) {
        return new Uri.Builder().scheme("content").authority(AUTHORITY).appendPath(root).appendPath(name).build();
    }

    /** Fichier vide destiné à recevoir une photo ou une vidéo de l'appareil photo. */
    static Uri newCapture(Context c, String extension) throws IOException {
        File dir = directory(c, CAPTURES);
        String name = "capture-" + System.currentTimeMillis() + "-" + Integer.toHexString(new java.security.SecureRandom().nextInt()) + "." + extension;
        File file = new File(dir, name);
        if (!file.createNewFile()) {
            throw new IOException("Fichier de capture impossible à créer");
        }
        return uri(CAPTURES, name);
    }

    /** Fichier désigné par une adresse de ce fournisseur, ou null. */
    static File file(Context c, Uri uri) {
        if (uri == null || !"content".equals(uri.getScheme()) || !AUTHORITY.equals(uri.getAuthority())) {
            return null;
        }
        List<String> segments = uri.getPathSegments();
        if (segments.size() != 2) {
            return null;
        }
        String name = segments.get(1);
        if (name.isEmpty() || name.contains("/") || name.contains("\\") || name.equals(".") || name.equals("..")) {
            return null;
        }
        File dir = directory(c, segments.get(0));
        return dir == null ? null : new File(dir, name);
    }

    /** Efface les captures de plus d'un jour : elles ont été envoyées ou abandonnées. */
    static void purgeCaptures(Context c) {
        File[] files = directory(c, CAPTURES).listFiles();
        long limit = System.currentTimeMillis() - 24L * 3600 * 1000;
        for (int i = 0; files != null && i < files.length; i++) {
            if (files[i].lastModified() < limit) {
                files[i].delete();
            }
        }
    }

    static String mime(String name) {
        int dot = name.lastIndexOf('.');
        String type = dot < 0 ? null : MimeTypeMap.getSingleton().getMimeTypeFromExtension(name.substring(dot + 1).toLowerCase(Locale.ROOT));
        return type == null ? "application/octet-stream" : type;
    }

    @Override
    public boolean onCreate() {
        return true;
    }

    @Override
    public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        File file = file(getContext(), uri);
        if (file == null) {
            throw new FileNotFoundException();
        }
        boolean write = mode != null && mode.contains("w");
        // Seules les captures s'écrivent de l'extérieur (par l'appareil photo, dans un fichier déjà créé).
        if (write && !CAPTURES.equals(uri.getPathSegments().get(0))) {
            throw new FileNotFoundException();
        }
        if (!file.isFile()) {
            throw new FileNotFoundException();
        }
        return ParcelFileDescriptor.open(file, ParcelFileDescriptor.parseMode(mode == null ? "r" : mode));
    }

    @Override
    public Cursor query(Uri uri, String[] projection, String selection, String[] args, String order) {
        String[] columns = projection != null ? projection : new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE};
        MatrixCursor cursor = new MatrixCursor(columns);
        File file = file(getContext(), uri);
        if (file != null && file.isFile()) {
            Object[] row = new Object[columns.length];
            for (int i = 0; i < columns.length; i++) {
                if (OpenableColumns.DISPLAY_NAME.equals(columns[i])) {
                    row[i] = file.getName();
                } else if (OpenableColumns.SIZE.equals(columns[i])) {
                    row[i] = file.length();
                }
            }
            cursor.addRow(row);
        }
        return cursor;
    }

    @Override
    public String getType(Uri uri) {
        File file = file(getContext(), uri);
        return file == null ? null : mime(file.getName());
    }

    @Override
    public Uri insert(Uri uri, ContentValues values) {
        throw new UnsupportedOperationException();
    }

    @Override
    public int update(Uri uri, ContentValues values, String selection, String[] args) {
        throw new UnsupportedOperationException();
    }

    @Override
    public int delete(Uri uri, String selection, String[] args) {
        throw new UnsupportedOperationException();
    }
}
