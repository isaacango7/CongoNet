package cd.congo.congochat;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Person;
import android.app.RemoteInput;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.drawable.Icon;
import android.media.AudioAttributes;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;
import android.util.Log;

import org.json.JSONObject;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.Iterator;
import java.util.List;
import java.util.Map;

/**
 * Notifications de CongoChat : messages regroupés par discussion (MessagingStyle) et appels entrants.
 * Chaque notification porte une étiquette (« t:<discussion> » ou « c:<appel> ») pour être retirée précisément.
 */
final class Notices {
    static final String TAG = "CongoChat";
    static final int ACCENT = 0xFF0A66D8;

    static final String CH_CONNECTION = "connexion";
    static final String CH_MESSAGES = "messages";
    static final String CH_CALLS = "appels";
    static final String CH_ONGOING_CALL = "appel_en_cours";
    static final String CH_DOWNLOADS = "telechargements";

    static final int ID_CONNECTION = 1;
    static final int ID_ONGOING_CALL = 2;
    static final int ID_MESSAGE = 10;
    static final int ID_CALL = 11;
    static final int ID_DOWNLOAD = 12;

    static final String ACTION_OPEN = "cd.congo.congochat.OUVRIR";
    static final String EXTRA_FRAGMENT = "fragment";
    static final String EXTRA_KEY = "cle";

    private static final int MAX_LINES = 8;

    /** Une ligne d'une notification de discussion. */
    private static final class Line {
        final String id;
        final CharSequence text;
        final long time;
        final Person person;

        Line(String id, CharSequence text, long time, Person person) {
            this.id = id;
            this.text = text;
            this.time = time;
            this.person = person;
        }
    }

    /** Ce qui est affiché pour une discussion. */
    private static final class Thread {
        String title = "";
        boolean group;
        Bitmap picture;
        final List<Line> lines = new ArrayList<>();
    }

    private static final Map<String, Thread> THREADS = new HashMap<>();

    private Notices() {}

    static void channels(Context c) {
        NotificationManager manager = c.getSystemService(NotificationManager.class);

        NotificationChannel connection = new NotificationChannel(CH_CONNECTION, c.getString(R.string.canal_connexion), NotificationManager.IMPORTANCE_LOW);
        connection.setShowBadge(false);
        manager.createNotificationChannel(connection);

        NotificationChannel messages = new NotificationChannel(CH_MESSAGES, c.getString(R.string.canal_messages), NotificationManager.IMPORTANCE_HIGH);
        messages.enableVibration(true);
        messages.enableLights(true);
        messages.setLightColor(ACCENT);
        manager.createNotificationChannel(messages);

        NotificationChannel calls = new NotificationChannel(CH_CALLS, c.getString(R.string.canal_appels), NotificationManager.IMPORTANCE_HIGH);
        calls.setSound(Settings.System.DEFAULT_RINGTONE_URI, new AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_NOTIFICATION_RINGTONE)
                .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
                .build());
        calls.enableVibration(true);
        calls.setVibrationPattern(new long[]{0, 900, 700, 900, 700});
        calls.setLockscreenVisibility(Notification.VISIBILITY_PUBLIC);
        manager.createNotificationChannel(calls);

        NotificationChannel ongoing = new NotificationChannel(CH_ONGOING_CALL, c.getString(R.string.canal_appel_en_cours), NotificationManager.IMPORTANCE_LOW);
        ongoing.setShowBadge(false);
        manager.createNotificationChannel(ongoing);

        NotificationChannel downloads = new NotificationChannel(CH_DOWNLOADS, c.getString(R.string.canal_telechargements), NotificationManager.IMPORTANCE_LOW);
        manager.createNotificationChannel(downloads);
    }

    /** Intent qui ouvre l'interface sur `fragment` (« t=… », « call=… », « call=…&accept=1 » ou « »). */
    static PendingIntent open(Context c, String fragment) {
        Intent intent = new Intent(c, MainActivity.class)
                .setAction(ACTION_OPEN)
                // L'adresse distingue les intents entre eux ; elle n'est jamais résolue.
                .setData(Uri.parse("congochat://ouvrir/" + Uri.encode(fragment)))
                .putExtra(EXTRA_FRAGMENT, fragment)
                .putExtra(EXTRA_KEY, Api.intentKey(c))
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        return PendingIntent.getActivity(c, 0, intent, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    private static PendingIntent action(Context c, String action, String kind, String id, boolean mutable) {
        Intent intent = new Intent(c, ReplyReceiver.class)
                .setAction(action)
                .setData(Uri.parse("congochat://" + kind + "/" + Uri.encode(id)))
                .putExtra(ReplyReceiver.EXTRA_ID, id);
        // Seule l'action « Répondre » doit rester modifiable : le système y dépose le texte saisi.
        return PendingIntent.getBroadcast(c, 0, intent, PendingIntent.FLAG_UPDATE_CURRENT | (mutable ? PendingIntent.FLAG_MUTABLE : PendingIntent.FLAG_IMMUTABLE));
    }

    private static void post(Context c, String tag, int id, Notification notification) {
        try {
            c.getSystemService(NotificationManager.class).notify(tag, id, notification);
        } catch (RuntimeException e) {
            Log.w(TAG, "Notification refusée par le système", e);
        }
    }

    // ------------------------------------------------------------------ messages

    /** Nom affiché d'un compte, comme dans l'interface : nom du répertoire du téléphone, sinon nom du profil, sinon numéro. */
    static String display(JSONObject person) {
        if (person == null) {
            return "";
        }
        String name = text(person, "contact_name");
        if (name.isEmpty()) {
            name = text(person, "display_name");
        }
        if (name.isEmpty()) {
            name = (text(person, "first_name") + " " + text(person, "last_name")).trim();
        }
        if (name.isEmpty()) {
            name = text(person, "phone_text");
        }
        if (name.isEmpty()) {
            name = text(person, "username");
        }
        return name;
    }

    /** Chaîne d'un champ JSON, "" s'il est absent ou nul. */
    static String text(JSONObject o, String key) {
        return o == null || o.isNull(key) ? "" : o.optString(key, "").trim();
    }

    /** Aperçu d'un message selon son type. */
    static String preview(Context c, JSONObject message) {
        String kind = text(message, "kind");
        switch (kind) {
            case "image":
                return c.getString(R.string.apercu_photo);
            case "video":
                return c.getString(R.string.apercu_video);
            case "audio": {
                JSONObject meta = message.optJSONObject("meta");
                return c.getString(meta != null && meta.optBoolean("voice") ? R.string.apercu_vocal : R.string.apercu_audio);
            }
            case "file": {
                String name = text(message, "filename");
                return "📄 " + (name.isEmpty() ? c.getString(R.string.apercu_fichier) : name);
            }
            default: {
                String body = text(message, "body");
                return body.isEmpty() ? c.getString(R.string.apercu_message) : body;
            }
        }
    }

    /**
     * Ajoute un message à la notification de sa discussion.
     * `thread` peut être nul si le serveur n'a pas (encore) décrit la discussion : le nom de l'expéditeur sert de titre.
     */
    static void message(Context c, JSONObject thread, JSONObject message) {
        String tid = text(message, "thread_id");
        JSONObject sender = message.optJSONObject("sender");
        String senderName = display(sender);
        if (senderName.isEmpty()) {
            senderName = c.getString(R.string.app_nom);
        }
        Bitmap face = Avatars.of(c, sender, senderName);
        boolean group = thread != null && "group".equals(text(thread, "kind"));
        String title = group ? text(thread, "title") : senderName;
        if (title.isEmpty()) {
            title = c.getString(R.string.groupe_sans_nom);
        }
        Person person = new Person.Builder()
                .setName(senderName)
                .setKey(text(message, "sender_id"))
                .setIcon(Icon.createWithBitmap(face))
                .build();
        Line line = new Line(text(message, "id"), preview(c, message), message.optLong("created_at") * 1000L, person);
        synchronized (THREADS) {
            Thread state = THREADS.get(tid);
            if (state == null) {
                state = new Thread();
                THREADS.put(tid, state);
            }
            state.title = title;
            state.group = group;
            state.picture = group ? null : face;
            state.lines.add(line);
            while (state.lines.size() > MAX_LINES) {
                state.lines.remove(0);
            }
            show(c, tid, state, false);
        }
    }

    /** Un message a été supprimé pour tous : il disparaît aussi de la notification. */
    static void removeMessage(Context c, String tid, String messageId) {
        synchronized (THREADS) {
            Thread state = THREADS.get(tid);
            if (state == null) {
                return;
            }
            boolean changed = false;
            for (Iterator<Line> it = state.lines.iterator(); it.hasNext(); ) {
                if (it.next().id.equals(messageId)) {
                    it.remove();
                    changed = true;
                }
            }
            if (!changed) {
                return;
            }
            if (state.lines.isEmpty()) {
                cancelThread(c, tid);
            } else {
                show(c, tid, state, true);
            }
        }
    }

    /** La réponse rapide n'est pas partie : la notification revient, avec la raison, pour ne pas laisser croire le contraire. */
    static void replyFailed(Context c, String tid) {
        synchronized (THREADS) {
            Thread state = THREADS.get(tid);
            if (state == null) {
                state = new Thread();
                state.title = c.getString(R.string.app_nom);
                THREADS.put(tid, state);
            }
            Person system = new Person.Builder().setName(c.getString(R.string.app_nom)).build();
            state.lines.add(new Line("", c.getString(R.string.reponse_echec), System.currentTimeMillis(), system));
            show(c, tid, state, true);
        }
    }

    private static void show(Context c, String tid, Thread state, boolean silent) {
        Person self = new Person.Builder().setName(c.getString(R.string.vous)).build();
        Notification.MessagingStyle style = new Notification.MessagingStyle(self);
        if (state.group) {
            style.setConversationTitle(state.title);
            style.setGroupConversation(true);
        }
        long last = System.currentTimeMillis();
        CharSequence lastText = "";
        for (Line line : state.lines) {
            style.addMessage(line.text, line.time, line.person);
            last = line.time;
            lastText = line.text;
        }
        Notification.Action reply = new Notification.Action.Builder(
                Icon.createWithResource(c, R.drawable.ic_notification), c.getString(R.string.action_repondre),
                action(c, ReplyReceiver.REPLY, "fil", tid, true))
                .addRemoteInput(new RemoteInput.Builder(ReplyReceiver.KEY_TEXT).setLabel(c.getString(R.string.reponse_invite)).build())
                .setAllowGeneratedReplies(true)
                .setSemanticAction(Notification.Action.SEMANTIC_ACTION_REPLY)
                .build();
        Notification.Action read = new Notification.Action.Builder(
                Icon.createWithResource(c, R.drawable.ic_notification), c.getString(R.string.action_lu),
                action(c, ReplyReceiver.READ, "fil", tid, false))
                .setSemanticAction(Notification.Action.SEMANTIC_ACTION_MARK_AS_READ)
                .build();
        Notification.Builder builder = new Notification.Builder(c, CH_MESSAGES)
                .setSmallIcon(R.drawable.ic_notification)
                .setColor(ACCENT)
                .setStyle(style)
                .setContentTitle(state.title)
                .setContentText(lastText)
                .setCategory(Notification.CATEGORY_MESSAGE)
                .setVisibility(Notification.VISIBILITY_PRIVATE)
                .setWhen(last)
                .setShowWhen(true)
                .setAutoCancel(true)
                .setOnlyAlertOnce(silent)
                .setContentIntent(open(c, "t=" + tid))
                .setDeleteIntent(action(c, ReplyReceiver.DISMISS, "fil", tid, false))
                .addAction(reply)
                .addAction(read);
        if (state.picture != null) {
            builder.setLargeIcon(state.picture);
        }
        post(c, "t:" + tid, ID_MESSAGE, builder.build());
    }

    /** Vrai si une notification est affichée (ou gardée en mémoire) pour cette discussion. */
    static boolean hasThread(String tid) {
        synchronized (THREADS) {
            return THREADS.containsKey(tid);
        }
    }

    /** L'utilisateur a écarté la notification : son historique repart de zéro. */
    static void forgetThread(String tid) {
        synchronized (THREADS) {
            THREADS.remove(tid);
        }
    }

    static void cancelThread(Context c, String tid) {
        if (tid == null || tid.isEmpty()) {
            return;
        }
        forgetThread(tid);
        c.getSystemService(NotificationManager.class).cancel("t:" + tid, ID_MESSAGE);
    }

    // ------------------------------------------------------------------ appels

    /** Notification d'appel entrant : sonne et vibre jusqu'à la réponse, le refus ou la fin de l'appel. */
    static void incomingCall(Context c, JSONObject call, long remainingMs) {
        String id = text(call, "id");
        JSONObject peer = call.optJSONObject("peer");
        String name = display(peer);
        if (name.isEmpty()) {
            name = c.getString(R.string.app_nom);
        }
        boolean video = "video".equals(text(call, "mode"));
        Bitmap face = Avatars.of(c, peer, name);
        PendingIntent show = open(c, "call=" + id);
        PendingIntent answer = open(c, "call=" + id + "&accept=1");
        PendingIntent decline = action(c, ReplyReceiver.DECLINE, "appel", id, false);
        Notification.Builder builder = new Notification.Builder(c, CH_CALLS)
                .setSmallIcon(R.drawable.ic_notification)
                .setColor(ACCENT)
                .setContentTitle(name)
                .setContentText(c.getString(video ? R.string.appel_video_entrant : R.string.appel_audio_entrant))
                .setLargeIcon(face)
                .setCategory(Notification.CATEGORY_CALL)
                .setVisibility(Notification.VISIBILITY_PUBLIC)
                .setOngoing(true)
                .setAutoCancel(false)
                .setTimeoutAfter(Math.max(5000L, remainingMs))
                .setContentIntent(show)
                .setFullScreenIntent(show, true);
        Notification notification = null;
        if (Build.VERSION.SDK_INT >= 31) {
            Person person = new Person.Builder().setName(name).setIcon(Icon.createWithBitmap(face)).setImportant(true).build();
            try {
                Notification.Builder styled = builder.setStyle(Notification.CallStyle.forIncomingCall(person, decline, answer).setIsVideo(video));
                notification = styled.build();
            } catch (RuntimeException e) {
                notification = null;
            }
        }
        if (notification == null) {
            builder.setStyle(null)
                    .addAction(new Notification.Action.Builder(Icon.createWithResource(c, R.drawable.ic_notification), c.getString(R.string.action_refuser), decline).build())
                    .addAction(new Notification.Action.Builder(Icon.createWithResource(c, R.drawable.ic_notification), c.getString(R.string.action_repondre), answer).build());
            notification = builder.build();
        }
        // La sonnerie se répète tant que la notification est là.
        notification.flags |= Notification.FLAG_INSISTENT;
        post(c, "c:" + id, ID_CALL, notification);
    }

    static void cancelCall(Context c, String id) {
        if (id != null && !id.isEmpty()) {
            c.getSystemService(NotificationManager.class).cancel("c:" + id, ID_CALL);
        }
    }

    /** Déconnexion : plus rien de ce compte ne doit rester affiché. */
    static void cancelAll(Context c) {
        synchronized (THREADS) {
            THREADS.clear();
        }
        NotificationManager manager = c.getSystemService(NotificationManager.class);
        for (android.service.notification.StatusBarNotification shown : manager.getActiveNotifications()) {
            if (shown.getId() == ID_MESSAGE || shown.getId() == ID_CALL) {
                manager.cancel(shown.getTag(), shown.getId());
            }
        }
    }
}
