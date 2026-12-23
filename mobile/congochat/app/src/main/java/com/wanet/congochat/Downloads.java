package com.wanet.congochat;

import android.app.Notification;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.provider.MediaStore;
import android.util.Log;
import android.widget.Toast;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicInteger;

import javax.net.ssl.HttpsURLConnection;

/**
 * Téléchargements demandés par l'interface (CongoChatNative.download).
 * Le fichier est lu sur le serveur CongoChat avec le jeton de la session, puis rangé dans « Téléchargements »
 * (MediaStore à partir d'Android 10 ; dossier de l'application sur Android 9, sans permission de stockage).
 */
final class Downloads {
    private static final ExecutorService QUEUE = Executors.newFixedThreadPool(2);
    private static final AtomicInteger COUNTER = new AtomicInteger();
    private static final Handler MAIN = new Handler(Looper.getMainLooper());

    private Downloads() {}

    static void start(Context context, String path, String filename, String mime) {
        final Context c = context.getApplicationContext();
        final String name = safeName(filename);
        final String type = mime == null || !mime.matches("[A-Za-z0-9!#$&^_.+-]{1,60}/[A-Za-z0-9!#$&^_.+-]{1,80}") ? LocalFiles.mime(name) : mime;
        final String tag = "d:" + COUNTER.incrementAndGet();
        toast(c, c.getString(R.string.telechargement_debut, name));
        QUEUE.execute(() -> run(c, path, name, type, tag));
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

    private static void run(Context c, String path, String name, String type, String tag) {
        NotificationManager manager = c.getSystemService(NotificationManager.class);
        Notification.Builder progress = new Notification.Builder(c, Notices.CH_DOWNLOADS)
                .setSmallIcon(android.R.drawable.stat_sys_download)
                .setColor(Notices.ACCENT)
                .setContentTitle(name)
                .setContentText(c.getString(R.string.telechargement_en_cours))
                .setOngoing(true)
                .setOnlyAlertOnce(true)
                .setProgress(0, 0, true);
        notify(manager, tag, progress.build());

        Uri target = null;
        File file = null;
        boolean done = false;
        HttpsURLConnection connection = null;
        try {
            connection = Api.open(c, path, "GET", 30000);
            int code = connection.getResponseCode();
            if (code != 200) {
                throw new IOException("HTTP " + code);
            }
            long total = connection.getContentLengthLong();
            OutputStream out;
            if (Build.VERSION.SDK_INT >= 29) {
                ContentValues values = new ContentValues();
                values.put(MediaStore.MediaColumns.DISPLAY_NAME, name);
                values.put(MediaStore.MediaColumns.MIME_TYPE, type);
                values.put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS);
                values.put(MediaStore.MediaColumns.IS_PENDING, 1);
                target = c.getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values);
                if (target == null) {
                    throw new IOException("Enregistrement impossible");
                }
                out = c.getContentResolver().openOutputStream(target);
                if (out == null) {
                    throw new IOException("Enregistrement impossible");
                }
            } else {
                file = unique(LocalFiles.directory(c, LocalFiles.DOWNLOADS), name);
                out = new FileOutputStream(file);
                target = LocalFiles.uri(LocalFiles.DOWNLOADS, file.getName());
            }
            try (InputStream in = connection.getInputStream(); OutputStream output = out) {
                byte[] buffer = new byte[65536];
                long count = 0;
                long shown = 0;
                int n;
                while ((n = in.read(buffer)) != -1) {
                    output.write(buffer, 0, n);
                    count += n;
                    long now = System.currentTimeMillis();
                    if (total > 0 && now - shown > 700) {
                        shown = now;
                        progress.setProgress(1000, (int) (count * 1000 / total), false);
                        notify(manager, tag, progress.build());
                    }
                }
            }
            if (Build.VERSION.SDK_INT >= 29) {
                ContentValues ready = new ContentValues();
                ready.put(MediaStore.MediaColumns.IS_PENDING, 0);
                c.getContentResolver().update(target, ready, null, null);
            }
            done = true;
        } catch (Exception e) {
            Log.w(Notices.TAG, "Téléchargement échoué : " + e);
        } finally {
            if (connection != null) {
                connection.disconnect();
            }
        }

        if (!done) {
            if (file != null) {
                file.delete();
            } else if (target != null) {
                try {
                    c.getContentResolver().delete(target, null, null);
                } catch (RuntimeException ignored) {
                    // Entrée déjà disparue.
                }
            }
            notify(manager, tag, new Notification.Builder(c, Notices.CH_DOWNLOADS)
                    .setSmallIcon(android.R.drawable.stat_notify_error)
                    .setColor(Notices.ACCENT)
                    .setContentTitle(name)
                    .setContentText(c.getString(R.string.telechargement_echec))
                    .setAutoCancel(true)
                    .build());
            toast(c, c.getString(R.string.telechargement_echec));
            return;
        }

        Intent view = new Intent(Intent.ACTION_VIEW)
                .setDataAndType(target, type)
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
        Intent chooser = Intent.createChooser(view, c.getString(R.string.ouvrir_avec)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        PendingIntent open = PendingIntent.getActivity(c, tag.hashCode(), chooser, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        notify(manager, tag, new Notification.Builder(c, Notices.CH_DOWNLOADS)
                .setSmallIcon(android.R.drawable.stat_sys_download_done)
                .setColor(Notices.ACCENT)
                .setContentTitle(c.getString(R.string.telecharge))
                .setContentText(name)
                .setContentIntent(open)
                .setAutoCancel(true)
                .build());
        toast(c, c.getString(R.string.telecharge_nom, name));
    }

    /** « photo.jpg », puis « photo (1).jpg »… pour ne rien écraser. */
    private static File unique(File dir, String name) {
        File file = new File(dir, name);
        int dot = name.lastIndexOf('.');
        String base = dot > 0 ? name.substring(0, dot) : name;
        String ext = dot > 0 ? name.substring(dot) : "";
        for (int i = 1; file.exists() && i < 1000; i++) {
            file = new File(dir, base + " (" + i + ")" + ext);
        }
        return file;
    }

    private static void notify(NotificationManager manager, String tag, Notification notification) {
        try {
            manager.notify(tag, Notices.ID_DOWNLOAD, notification);
        } catch (RuntimeException ignored) {
            // Notifications coupées : le message bref à l'écran suffit.
        }
    }

    private static void toast(Context c, String text) {
        MAIN.post(() -> Toast.makeText(c, text, Toast.LENGTH_SHORT).show());
    }
}
