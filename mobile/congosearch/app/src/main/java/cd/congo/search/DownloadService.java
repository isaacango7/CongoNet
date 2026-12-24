package cd.congo.search;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.provider.MediaStore;
import android.util.Log;
import android.webkit.CookieManager;
import android.widget.Toast;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.Proxy;
import java.net.URL;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Service au premier plan qui télécharge les fichiers : il survit au passage du navigateur en arrière-plan
 * et montre l'avancement dans une notification. Les sites CongoNet sont lus à travers le relais local
 * (Reseau.proxy) ; leur certificat est reconnu grâce à la configuration réseau de l'application.
 */
public class DownloadService extends Service {
    private static final String TAG = "CongoSearch";
    private static final String CHANNEL = "telechargements";
    private static final int ID_PROGRESS = 1;
    private static final int ID_DONE_BASE = 1000;

    private final ExecutorService pool = Executors.newFixedThreadPool(3);
    private final Map<Long, Job> jobs = new ConcurrentHashMap<>();
    private final Handler main = new Handler(Looper.getMainLooper());
    private Store store;
    private NotificationManager notifications;
    private long lastNotice;

    @Override
    public void onCreate() {
        super.onCreate();
        store = Store.get(this);
        notifications = getSystemService(NotificationManager.class);
        NotificationChannel channel = new NotificationChannel(CHANNEL, "Téléchargements", NotificationManager.IMPORTANCE_LOW);
        channel.setShowBadge(false);
        notifications.createNotificationChannel(channel);
        // Lignes restées « en cours » après un arrêt brutal : elles ne reprendront pas.
        store.failRunningDownloads(jobs.keySet());
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        foreground();
        String action = intent == null ? null : intent.getAction();
        if (Downloads.ACTION_START.equals(action)) {
            Job job = new Job(intent);
            job.id = store.addDownload(job.url, job.name, job.mime, job.total);
            jobs.put(job.id, job);
            pool.execute(job);
            toast("Téléchargement de " + job.name + "…");
        } else if (Downloads.ACTION_CANCEL.equals(action)) {
            Job job = jobs.get(intent.getLongExtra(Downloads.EXTRA_ID, -1));
            if (job != null) {
                job.cancel();
            }
        }
        stopIfIdle();
        return START_NOT_STICKY;
    }

    @Override
    public void onTimeout(int startId, int fgsType) {
        // Android 15 limite la durée d'un service de ce type : on arrête proprement ce qui reste.
        for (Job job : jobs.values()) {
            job.cancel();
        }
        stopSelf();
    }

    @Override
    public void onDestroy() {
        for (Job job : jobs.values()) {
            job.cancel();
        }
        pool.shutdownNow();
        super.onDestroy();
    }

    private void foreground() {
        Notification notification = progressNotice();
        try {
            if (Build.VERSION.SDK_INT >= 29) {
                startForeground(ID_PROGRESS, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC);
            } else {
                startForeground(ID_PROGRESS, notification);
            }
        } catch (RuntimeException e) {
            Log.w(TAG, "Service de téléchargement sans premier plan : " + e);
        }
    }

    private void stopIfIdle() {
        if (jobs.isEmpty()) {
            stopForeground(true);
            stopSelf();
        }
    }

    private Notification progressNotice() {
        long total = 0;
        long received = 0;
        boolean known = !jobs.isEmpty();
        String title = "Téléchargement en cours";
        for (Job job : jobs.values()) {
            if (job.total <= 0) {
                known = false;
            }
            total += Math.max(job.total, 0);
            received += job.received;
            title = jobs.size() == 1 ? job.name : jobs.size() + " téléchargements en cours";
        }
        Intent open = new Intent(this, MainActivity.class).setAction(MainActivity.ACTION_DOWNLOADS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        Notification.Builder builder = new Notification.Builder(this, CHANNEL)
                .setSmallIcon(R.drawable.ic_notification)
                .setColor(Ui.AZURE)
                .setContentTitle(title)
                .setOngoing(true)
                .setOnlyAlertOnce(true)
                .setContentIntent(PendingIntent.getActivity(this, 0, open, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
        if (known && total > 0) {
            builder.setProgress(1000, (int) (received * 1000 / total), false);
            builder.setContentText(Downloads.size(received) + " sur " + Downloads.size(total));
        } else {
            builder.setProgress(0, 0, true);
            builder.setContentText(received > 0 ? Downloads.size(received) : "Connexion…");
        }
        return builder.build();
    }

    private void refreshNotice(boolean force) {
        long now = System.currentTimeMillis();
        if (!force && now - lastNotice < 600) {
            return;
        }
        lastNotice = now;
        if (!jobs.isEmpty()) {
            try {
                notifications.notify(ID_PROGRESS, progressNotice());
            } catch (RuntimeException ignored) {
                // Notifications coupées : la liste des téléchargements montre l'avancement.
            }
        }
    }

    private void toast(String text) {
        main.post(() -> Toast.makeText(getApplicationContext(), text, Toast.LENGTH_SHORT).show());
    }

    /** Un téléchargement. */
    private final class Job implements Runnable {
        long id;
        final String url;
        String name;
        String mime;
        volatile long total;
        volatile long received;
        final String agent;
        final String cookie;
        final String referer;
        final String local;
        final boolean priv;
        private volatile boolean cancelled;
        private volatile HttpURLConnection connection;

        Job(Intent intent) {
            url = text(intent.getStringExtra(Downloads.EXTRA_URL));
            name = Downloads.safeName(intent.getStringExtra(Downloads.EXTRA_NAME));
            mime = text(intent.getStringExtra(Downloads.EXTRA_MIME));
            total = intent.getLongExtra(Downloads.EXTRA_LENGTH, -1);
            agent = intent.getStringExtra(Downloads.EXTRA_AGENT);
            cookie = intent.getStringExtra(Downloads.EXTRA_COOKIE);
            referer = intent.getStringExtra(Downloads.EXTRA_REFERER);
            local = intent.getStringExtra(Downloads.EXTRA_LOCAL);
            priv = intent.getBooleanExtra(Downloads.EXTRA_PRIVATE, false);
        }

        private String text(String value) {
            return value == null ? "" : value;
        }

        void cancel() {
            cancelled = true;
            final HttpURLConnection open = connection;
            if (open != null) {
                // Hors du fil principal : fermer une connexion peut attendre le réseau.
                new Thread(open::disconnect, "annulation").start();
            }
        }

        @Override
        public void run() {
            Uri target = null;
            File file = null;
            int status = Store.Download.FAILED;
            try {
                InputStream in;
                if (local != null) {
                    File source = safeLocal(local);
                    total = source.length();
                    in = new FileInputStream(source);
                } else {
                    in = open();
                }
                if (mime.isEmpty() || mime.equals("application/octet-stream")) {
                    mime = LocalFiles.mime(name);
                }
                OutputStream out;
                if (Build.VERSION.SDK_INT >= 29) {
                    ContentValues values = new ContentValues();
                    values.put(MediaStore.MediaColumns.DISPLAY_NAME, name);
                    values.put(MediaStore.MediaColumns.MIME_TYPE, mime);
                    values.put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS);
                    values.put(MediaStore.MediaColumns.IS_PENDING, 1);
                    target = getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values);
                    out = target == null ? null : getContentResolver().openOutputStream(target);
                    if (out == null) {
                        throw new IOException("Enregistrement impossible");
                    }
                } else {
                    file = unique(LocalFiles.directory(DownloadService.this, LocalFiles.DOWNLOADS), name);
                    name = file.getName();
                    out = new FileOutputStream(file);
                    target = LocalFiles.uri(LocalFiles.DOWNLOADS, file.getName());
                }
                try (InputStream input = in; OutputStream output = out) {
                    byte[] buffer = new byte[65536];
                    long saved = 0;
                    int n;
                    while (!cancelled && (n = input.read(buffer)) != -1) {
                        output.write(buffer, 0, n);
                        received += n;
                        long now = System.currentTimeMillis();
                        if (now - saved > 500) {
                            saved = now;
                            store.downloadProgress(id, received, total);
                            refreshNotice(false);
                        }
                    }
                }
                if (cancelled) {
                    status = Store.Download.CANCELLED;
                } else if (total > 0 && received < total) {
                    throw new IOException("Fichier incomplet");
                } else {
                    if (Build.VERSION.SDK_INT >= 29) {
                        ContentValues ready = new ContentValues();
                        ready.put(MediaStore.MediaColumns.IS_PENDING, 0);
                        getContentResolver().update(target, ready, null, null);
                    }
                    status = Store.Download.DONE;
                }
            } catch (Exception e) {
                status = cancelled ? Store.Download.CANCELLED : Store.Download.FAILED;
                Log.w(TAG, "Téléchargement échoué : " + e);
            } finally {
                HttpURLConnection open = connection;
                if (open != null) {
                    open.disconnect();
                }
                if (local != null) {
                    new File(local).delete();
                }
            }

            if (status != Store.Download.DONE) {
                if (file != null) {
                    file.delete();
                } else if (target != null) {
                    try {
                        getContentResolver().delete(target, null, null);
                    } catch (RuntimeException ignored) {
                        // Entrée déjà disparue.
                    }
                }
                target = null;
            }
            store.downloadProgress(id, received, total > 0 ? total : (status == Store.Download.DONE ? received : total));
            store.downloadEnd(id, status, target == null ? "" : target.toString(), name);
            jobs.remove(id);
            finished(status, target);
        }

        private void finished(int status, Uri target) {
            final int result = status;
            final Uri saved = target;
            main.post(() -> {
                try {
                    if (result == Store.Download.DONE) {
                        PendingIntent open = PendingIntent.getActivity(DownloadService.this, (int) id,
                                Downloads.viewIntent(saved.toString(), mime), PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
                        notifications.notify(ID_DONE_BASE + (int) (id % 100000), new Notification.Builder(DownloadService.this, CHANNEL)
                                .setSmallIcon(R.drawable.ic_notification)
                                .setColor(Ui.AZURE)
                                .setContentTitle(name)
                                .setContentText("Téléchargé · " + Downloads.size(received))
                                .setContentIntent(open)
                                .setAutoCancel(true)
                                .build());
                        Toast.makeText(getApplicationContext(), "Téléchargé : " + name, Toast.LENGTH_SHORT).show();
                    } else if (result == Store.Download.FAILED) {
                        Toast.makeText(getApplicationContext(), "Téléchargement impossible : " + name, Toast.LENGTH_LONG).show();
                    }
                } catch (RuntimeException ignored) {
                    // Notifications coupées.
                }
                refreshNotice(true);
                stopIfIdle();
            });
        }

        /** Le fichier temporaire doit se trouver dans le dépôt du cache, nulle part ailleurs. */
        private File safeLocal(String path) throws IOException {
            File depot = new File(getCacheDir(), "depot").getCanonicalFile();
            File source = new File(path).getCanonicalFile();
            if (!depot.equals(source.getParentFile()) || !source.isFile()) {
                throw new IOException("Fichier temporaire refusé");
            }
            return source;
        }

        /** Ouvre l'adresse en suivant les redirections ; choisit le relais CongoNet ou Internet à chaque étape. */
        private InputStream open() throws IOException {
            String current = url;
            String firstHost = Urls.host(url);
            for (int hop = 0; hop < 10; hop++) {
                if (cancelled) {
                    throw new IOException("Annulé");
                }
                URL address = new URL(current);
                String host = address.getHost();
                Proxy proxy = Reseau.isCongoHost(host) ? Reseau.proxy() : Proxy.NO_PROXY;
                HttpURLConnection c = (HttpURLConnection) address.openConnection(proxy);
                connection = c;
                c.setInstanceFollowRedirects(false);
                c.setConnectTimeout(20000);
                c.setReadTimeout(45000);
                if (agent != null && !agent.isEmpty()) {
                    c.setRequestProperty("User-Agent", agent);
                }
                c.setRequestProperty("Accept", "*/*");
                c.setRequestProperty("Accept-Encoding", "identity");
                if (referer != null && Urls.isHttp(referer)) {
                    c.setRequestProperty("Referer", referer);
                }
                String cookies = hop == 0 ? cookie : cookiesFor(current, firstHost);
                if (cookies != null && !cookies.isEmpty()) {
                    c.setRequestProperty("Cookie", cookies);
                }
                int code = c.getResponseCode();
                if (code == 301 || code == 302 || code == 303 || code == 307 || code == 308) {
                    String location = c.getHeaderField("Location");
                    c.disconnect();
                    if (location == null) {
                        throw new IOException("Redirection sans adresse");
                    }
                    current = new URL(address, location).toString();
                    if (!Urls.isHttp(current)) {
                        throw new IOException("Redirection refusée");
                    }
                    continue;
                }
                if (code != 200) {
                    throw new IOException("HTTP " + code);
                }
                long length = c.getContentLengthLong();
                if (length > 0) {
                    total = length;
                }
                // Le serveur connaît mieux le nom et le type du fichier que le lien.
                String disposition = c.getHeaderField("Content-Disposition");
                String type = c.getContentType();
                if (type != null) {
                    int semicolon = type.indexOf(';');
                    type = (semicolon < 0 ? type : type.substring(0, semicolon)).trim();
                }
                if (disposition != null || mime.isEmpty()) {
                    name = Downloads.fileName(current, disposition, type);
                }
                if (type != null && !type.isEmpty() && (mime.isEmpty() || mime.equals("application/octet-stream"))) {
                    mime = type;
                }
                return c.getInputStream();
            }
            throw new IOException("Trop de redirections");
        }

        private String cookiesFor(String address, String firstHost) {
            if (priv) {
                // Les cookies privés vivent dans l'autre processus : seuls ceux du premier site sont connus.
                return Urls.host(address).equals(firstHost) ? cookie : null;
            }
            try {
                return CookieManager.getInstance().getCookie(address);
            } catch (RuntimeException e) {
                return null;
            }
        }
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

    static void ensureChannel(Context context) {
        NotificationChannel channel = new NotificationChannel(CHANNEL, "Téléchargements", NotificationManager.IMPORTANCE_LOW);
        channel.setShowBadge(false);
        context.getSystemService(NotificationManager.class).createNotificationChannel(channel);
    }
}
