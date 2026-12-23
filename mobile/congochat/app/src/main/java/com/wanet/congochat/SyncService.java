package com.wanet.congochat;

import android.app.Notification;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.IBinder;
import android.os.PowerManager;
import android.os.SystemClock;
import android.util.Log;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.Map;
import java.util.Set;

/**
 * Écoute du serveur en arrière-plan : une requête en attente longue sur /api/sync, relancée sans fin.
 * Elle produit les notifications de messages et d'appels quand l'interface web n'est pas à l'écran.
 * L'interface, elle, se synchronise de son côté dans le WebView : ce service n'affiche rien d'autre.
 */
public class SyncService extends Service {
    /** Délai de lecture : le serveur garde la requête 25 s au plus, on lui laisse de la marge. */
    private static final int READ_TIMEOUT_MS = 45000;
    private static final int WAIT_SECONDS = 25;
    private static final long RING_SECONDS = 60;
    private static final long BACKOFF_MAX_MS = 60000;

    /** Discussion affichée par l'interface (« » si aucune), indiquée par CongoChatNative.setActiveThread. */
    static volatile String activeThread = "";

    private static volatile SyncService running;

    /** Faux dès que le service est détruit. */
    private volatile boolean alive;
    private Thread worker;
    private int lastStartId;
    private String status = "";
    private PowerManager.WakeLock wakeLock;

    /** Appels qui sonnent en ce moment (notification affichée ou non). */
    private final Set<String> ringing = new HashSet<>();
    /** Appels dont la notification est affichée. */
    private final Set<String> ringingShown = new HashSet<>();
    /** Messages déjà notifiés : le serveur renvoie le même message à chaque réaction, accusé ou modification. */
    private final Set<String> seen = new LinkedHashSet<>();

    static void start(Context c) {
        if (Api.token(c).isEmpty()) {
            return;
        }
        try {
            c.getApplicationContext().startForegroundService(new Intent(c.getApplicationContext(), SyncService.class));
        } catch (RuntimeException e) {
            // Android refuse de lancer un service depuis l'arrière-plan : il repartira à la prochaine ouverture.
            Log.w(Notices.TAG, "Service de synchronisation non démarré : " + e);
        }
    }

    static void stop(Context c) {
        c.getApplicationContext().stopService(new Intent(c.getApplicationContext(), SyncService.class));
    }

    /** L'interface vient de passer au premier plan (ou d'ouvrir une discussion) : elle prend le relais. */
    static void interfaceVisible(Context c) {
        Notices.cancelThread(c, activeThread);
        SyncService service = running;
        if (service != null) {
            service.hideRinging();
        }
    }

    @Override
    public void onCreate() {
        super.onCreate();
        Notices.channels(this);
        status = getString(R.string.etat_connexion);
        PowerManager power = getSystemService(PowerManager.class);
        wakeLock = power.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "CongoChat:sync");
        wakeLock.setReferenceCounted(false);
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        // Toujours passer au premier plan d'abord : Android l'exige après startForegroundService.
        try {
            if (Build.VERSION.SDK_INT >= 34) {
                startForeground(Notices.ID_CONNECTION, connection(), ServiceInfo.FOREGROUND_SERVICE_TYPE_REMOTE_MESSAGING);
            } else {
                startForeground(Notices.ID_CONNECTION, connection());
            }
        } catch (RuntimeException e) {
            Log.w(Notices.TAG, "Passage au premier plan refusé : " + e);
            if (intent != null) {
                stopSelf();
                return START_NOT_STICKY;
            }
            // Service relancé par Android après un arrêt du processus : l'écoute reprend quand même,
            // sans notification permanente, jusqu'à la prochaine ouverture de l'application.
        }
        if (Api.token(this).isEmpty()) {
            stopForeground(STOP_FOREGROUND_REMOVE);
            stopSelf();
            return START_NOT_STICKY;
        }
        synchronized (this) {
            lastStartId = startId;
            if (worker == null) {
                alive = true;
                running = this;
                worker = new Thread(this::loop, "CongoChat-sync");
                worker.start();
            }
        }
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
        alive = false;
        if (running == this) {
            running = null;
        }
        synchronized (this) {
            if (worker != null) {
                worker.interrupt();
            }
        }
        if (wakeLock.isHeld()) {
            wakeLock.release();
        }
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    private Notification connection() {
        return new Notification.Builder(this, Notices.CH_CONNECTION)
                .setSmallIcon(R.drawable.ic_notification)
                .setColor(Notices.ACCENT)
                .setContentTitle(getString(R.string.app_nom))
                .setContentText(status)
                .setContentIntent(Notices.open(this, ""))
                .setOngoing(true)
                .setOnlyAlertOnce(true)
                .setShowWhen(false)
                .setCategory(Notification.CATEGORY_SERVICE)
                .build();
    }

    private void status(int text) {
        String value = getString(text);
        if (!value.equals(status)) {
            status = value;
            try {
                getSystemService(NotificationManager.class).notify(Notices.ID_CONNECTION, connection());
            } catch (RuntimeException ignored) {
                // Notifications coupées par l'utilisateur : sans importance pour l'écoute.
            }
        }
    }

    // ------------------------------------------------------------------ boucle

    private void loop() {
        long backoff = 1000;
        while (alive) {
            int generation = Api.generation();
            if (Api.token(this).isEmpty()) {
                break;
            }
            long cursor = Api.cursor(this);
            long started = SystemClock.elapsedRealtime();
            try {
                JSONObject answer = Api.get(this, "/api/sync?cursor=" + cursor + "&wait=" + WAIT_SECONDS + "&background=1", READ_TIMEOUT_MS);
                // Le téléphone peut se rendormir aussitôt la réponse reçue : on le tient éveillé le temps de notifier.
                wakeLock.acquire(15000);
                if (!alive) {
                    break;
                }
                if (generation != Api.generation()) {
                    continue;  // session changée pendant l'attente : cette réponse ne concerne plus personne
                }
                handle(answer);
                Api.saveCursor(this, answer.optLong("cursor", cursor), generation);
                status(R.string.etat_connecte);
                backoff = 1000;
                // Jamais plus d'une requête par seconde, même si le serveur répond aussitôt.
                pause(Math.max(0, 1000 - (SystemClock.elapsedRealtime() - started)));
            } catch (Api.Failure e) {
                if (e.status == 401) {
                    if (Api.forgetIf(this, generation)) {
                        Log.i(Notices.TAG, "Session refusée par le serveur : écoute arrêtée");
                        Notices.cancelAll(this);
                        break;
                    }
                    continue;
                }
                status(R.string.etat_attente);
                backoff = retry(backoff);
            } catch (Exception e) {
                status(R.string.etat_attente);
                backoff = retry(backoff);
            }
        }
        // Fin d'écoute (déconnexion, session refusée). Si une nouvelle session est arrivée entre-temps,
        // onStartCommand a reçu un numéro plus récent et l'arrêt demandé ici est ignoré par Android.
        int id;
        synchronized (this) {
            worker = null;
            id = lastStartId;
        }
        if (alive) {
            stopSelfResult(id);
        }
    }

    /** Repli progressif : 1 s, 2 s, 4 s… jusqu'à une minute. */
    private long retry(long backoff) {
        pause(backoff);
        return Math.min(BACKOFF_MAX_MS, backoff * 2);
    }

    private void pause(long ms) {
        if (ms <= 0 || !alive) {
            return;
        }
        try {
            Thread.sleep(ms);
        } catch (InterruptedException e) {
            // Arrêt demandé : la boucle le constate.
        }
    }

    // ------------------------------------------------------------------ réponse du serveur

    private void handle(JSONObject answer) {
        JSONObject user = answer.optJSONObject("user");
        String me = Notices.text(user, "id");
        if (me.isEmpty()) {
            return;
        }
        long serverTime = answer.optLong("server_time", System.currentTimeMillis() / 1000L);
        boolean visible = MainActivity.interfaceVisible();

        Map<String, JSONObject> threads = new HashMap<>();
        JSONArray list = answer.optJSONArray("threads");
        for (int i = 0; list != null && i < list.length(); i++) {
            JSONObject thread = list.optJSONObject(i);
            if (thread != null) {
                threads.put(Notices.text(thread, "id"), thread);
            }
        }

        JSONArray delivered = new JSONArray();
        JSONArray events = answer.optJSONArray("events");
        for (int i = 0; events != null && i < events.length(); i++) {
            JSONObject event = events.optJSONObject(i);
            JSONObject message = event == null || !"message".equals(Notices.text(event, "kind")) ? null : event.optJSONObject("message");
            if (message == null) {
                continue;
            }
            String id = Notices.text(message, "id");
            String tid = Notices.text(message, "thread_id");
            if (id.isEmpty() || tid.isEmpty()) {
                continue;
            }
            if (me.equals(Notices.text(message, "sender_id"))) {
                // J'ai écrit depuis un autre appareil : la discussion est forcément lue.
                if (seen.add(id)) {
                    Notices.cancelThread(this, tid);
                }
                continue;
            }
            if (!message.isNull("deleted_at")) {
                Notices.removeMessage(this, tid, id);
                continue;
            }
            if (!seen.add(id)) {
                continue;
            }
            delivered.put(id);
            if ("system".equals(Notices.text(message, "kind")) || readByMe(message, me)) {
                continue;
            }
            JSONObject thread = threads.get(tid);
            JSONObject mine = thread == null ? null : thread.optJSONObject("me");
            if (mine != null && mine.optBoolean("muted")) {
                continue;
            }
            if (visible && tid.equals(activeThread)) {
                continue;
            }
            Notices.message(this, thread, message);
        }
        trim(seen, 600);

        if (delivered.length() > 0) {
            try {
                Api.post(this, "/api/delivered", Api.obj("message_ids", delivered), 10000);
            } catch (Exception e) {
                // L'accusé de réception n'est pas vital : l'interface le renverra à l'ouverture.
            }
        }

        // Discussion lue ailleurs (interface web, autre appareil) : sa notification n'a plus lieu d'être.
        for (JSONObject thread : threads.values()) {
            String tid = Notices.text(thread, "id");
            if (thread.optInt("unread", 1) == 0 && Notices.hasThread(tid)) {
                Notices.cancelThread(this, tid);
            }
        }

        calls(answer.optJSONArray("calls"), me, serverTime, visible);
    }

    /** Vrai si mon accusé de lecture figure déjà sur le message (lu sur un autre appareil). */
    private static boolean readByMe(JSONObject message, String me) {
        JSONArray receipts = message.optJSONArray("receipts");
        for (int i = 0; receipts != null && i < receipts.length(); i++) {
            JSONObject receipt = receipts.optJSONObject(i);
            if (receipt != null && me.equals(Notices.text(receipt, "user_id")) && !receipt.isNull("read_at")) {
                return true;
            }
        }
        return false;
    }

    private static void trim(Set<String> set, int max) {
        java.util.Iterator<String> it = set.iterator();
        while (set.size() > max && it.hasNext()) {
            it.next();
            it.remove();
        }
    }

    private void calls(JSONArray calls, String me, long serverTime, boolean visible) {
        Set<String> now = new HashSet<>();
        for (int i = 0; calls != null && i < calls.length(); i++) {
            JSONObject call = calls.optJSONObject(i);
            if (call == null || !"ringing".equals(Notices.text(call, "state")) || !me.equals(Notices.text(call, "callee_id"))) {
                continue;
            }
            String id = Notices.text(call, "id");
            long age = serverTime - call.optLong("created_at");
            if (id.isEmpty() || age < -30 || age > RING_SECONDS) {
                continue;  // appel ancien resté « ringing » : personne n'attend plus au bout du fil
            }
            now.add(id);
            synchronized (ringing) {
                ringing.add(id);
                if (visible) {
                    continue;  // l'interface est à l'écran : elle sonne elle-même
                }
                if (!ringingShown.add(id)) {
                    continue;
                }
            }
            Notices.incomingCall(this, call, (RING_SECONDS - age) * 1000L);
        }
        boolean ended = false;
        synchronized (ringing) {
            for (java.util.Iterator<String> it = ringing.iterator(); it.hasNext(); ) {
                String id = it.next();
                if (!now.contains(id)) {
                    it.remove();
                    ringingShown.remove(id);
                    Notices.cancelCall(this, id);
                    ended = true;
                }
            }
        }
        if (ended) {
            MainActivity.ringingStopped();
        }
    }

    /** L'interface est revenue à l'écran : elle affiche l'appel, la notification s'efface. */
    private void hideRinging() {
        synchronized (ringing) {
            for (String id : ringingShown) {
                Notices.cancelCall(this, id);
            }
            ringingShown.clear();
        }
    }
}
