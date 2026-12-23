package com.wanet.congochat;

import android.Manifest;
import android.app.Notification;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ServiceInfo;
import android.media.AudioAttributes;
import android.media.AudioDeviceInfo;
import android.media.AudioFocusRequest;
import android.media.AudioManager;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.PowerManager;
import android.util.Log;

/**
 * « Appel en cours » : service de premier plan tenu pendant un appel WebRTC de l'interface web
 * (CongoChatNative.callState). Il garde le micro et la caméra du WebView utilisables en arrière-plan,
 * règle le téléphone en mode communication et choisit l'écouteur ou le haut-parleur.
 */
public class CallService extends Service {
    private static final String EXTRA_VIDEO = "video";
    private static final String EXTRA_SPEAKER = "haut_parleur";
    private static final String ACTION_SPEAKER = "com.wanet.congochat.HAUT_PARLEUR";

    /** Vrai tant qu'un appel est annoncé par l'interface. */
    static volatile boolean active;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private AudioManager audio;
    private AudioFocusRequest focus;
    private PowerManager.WakeLock cpuLock;
    private PowerManager.WakeLock proximityLock;
    private boolean started;
    private boolean video;
    private boolean speaker;
    /** Faux si un casque décide déjà de la sortie : on ne force alors rien. */
    private boolean routing;

    /** Reprend la main sur la sortie audio : le moteur WebRTC du WebView la règle aussi en ouvrant le micro. */
    private final Runnable reroute = this::route;

    static void start(Context context, boolean video) {
        Context c = context.getApplicationContext();
        active = true;
        Intent intent = new Intent(c, CallService.class).putExtra(EXTRA_VIDEO, video);
        try {
            if (c.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
                c.startForegroundService(intent);
            } else {
                // Sans micro autorisé, Android interdit un service de premier plan « microphone ».
                c.startService(intent);
            }
        } catch (RuntimeException e) {
            Log.w(Notices.TAG, "Service d'appel non démarré : " + e);
        }
    }

    static void stop(Context context) {
        active = false;
        Context c = context.getApplicationContext();
        c.stopService(new Intent(c, CallService.class));
    }

    static void speaker(Context context, boolean on) {
        if (!active) {
            return;
        }
        Context c = context.getApplicationContext();
        try {
            c.startService(new Intent(c, CallService.class).setAction(ACTION_SPEAKER).putExtra(EXTRA_SPEAKER, on));
        } catch (RuntimeException e) {
            Log.w(Notices.TAG, "Haut-parleur non réglé : " + e);
        }
    }

    @Override
    public void onCreate() {
        super.onCreate();
        Notices.channels(this);
        audio = getSystemService(AudioManager.class);
        PowerManager power = getSystemService(PowerManager.class);
        cpuLock = power.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "CongoChat:appel");
        cpuLock.setReferenceCounted(false);
        if (power.isWakeLockLevelSupported(PowerManager.PROXIMITY_SCREEN_OFF_WAKE_LOCK)) {
            proximityLock = power.newWakeLock(PowerManager.PROXIMITY_SCREEN_OFF_WAKE_LOCK, "CongoChat:proximite");
            proximityLock.setReferenceCounted(false);
        }
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null && ACTION_SPEAKER.equals(intent.getAction())) {
            if (!started) {
                stopSelf();  // réglage arrivé après la fin de l'appel
                return START_NOT_STICKY;
            }
            speaker = intent.getBooleanExtra(EXTRA_SPEAKER, false);
            routing = true;  // choix explicite de l'utilisateur
            apply();
            return START_NOT_STICKY;
        }
        if (intent == null || !active) {
            stopSelf();
            return START_NOT_STICKY;
        }
        video = intent.getBooleanExtra(EXTRA_VIDEO, false);
        foreground();
        if (!started) {
            started = true;
            enter();
        }
        apply();
        return START_NOT_STICKY;
    }

    private void foreground() {
        Notification notification = new Notification.Builder(this, Notices.CH_ONGOING_CALL)
                .setSmallIcon(R.drawable.ic_notification)
                .setColor(Notices.ACCENT)
                .setContentTitle(getString(video ? R.string.appel_video_en_cours : R.string.appel_en_cours))
                .setContentText(getString(R.string.appel_revenir))
                .setContentIntent(Notices.open(this, ""))
                .setCategory(Notification.CATEGORY_CALL)
                .setOngoing(true)
                .setUsesChronometer(true)
                .setOnlyAlertOnce(true)
                .build();
        int types = 0;
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
            types |= ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE;
        }
        if (video && checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
            types |= ServiceInfo.FOREGROUND_SERVICE_TYPE_CAMERA;
        }
        try {
            if (Build.VERSION.SDK_INT >= 30) {
                if (types != 0) {
                    startForeground(Notices.ID_ONGOING_CALL, notification, types);
                }
            } else {
                startForeground(Notices.ID_ONGOING_CALL, notification);
            }
        } catch (RuntimeException e) {
            Log.w(Notices.TAG, "Appel sans service de premier plan : " + e);
        }
    }

    /** Début d'appel : mode communication, priorité audio, sortie par défaut. */
    private void enter() {
        focus = new AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT)
                .setAudioAttributes(new AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_VOICE_COMMUNICATION)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                        .build())
                .build();
        audio.requestAudioFocus(focus);
        audio.setMode(AudioManager.MODE_IN_COMMUNICATION);
        cpuLock.acquire(6L * 3600 * 1000);
        // Vidéo : haut-parleur ; audio : écouteur. Un casque (filaire ou Bluetooth) garde la main.
        routing = !headset();
        speaker = video;
        // Le WebView ouvre le micro peu après et choisit alors sa propre sortie : on repasse derrière lui.
        handler.postDelayed(reroute, 1200);
        handler.postDelayed(reroute, 3500);
    }

    private boolean headset() {
        for (AudioDeviceInfo device : audio.getDevices(AudioManager.GET_DEVICES_OUTPUTS)) {
            int type = device.getType();
            if (type == AudioDeviceInfo.TYPE_WIRED_HEADSET || type == AudioDeviceInfo.TYPE_WIRED_HEADPHONES
                    || type == AudioDeviceInfo.TYPE_USB_HEADSET || type == AudioDeviceInfo.TYPE_BLUETOOTH_SCO
                    || type == AudioDeviceInfo.TYPE_BLUETOOTH_A2DP) {
                return true;
            }
        }
        return false;
    }

    private void apply() {
        route();
        // Écouteur contre l'oreille : l'écran s'éteint pour éviter les appuis involontaires.
        boolean nearEar = !video && !speaker && routing;
        if (proximityLock != null) {
            if (nearEar && !proximityLock.isHeld()) {
                proximityLock.acquire(6L * 3600 * 1000);
            } else if (!nearEar && proximityLock.isHeld()) {
                proximityLock.release();
            }
        }
    }

    private void route() {
        if (!started || !routing) {
            return;
        }
        try {
            if (Build.VERSION.SDK_INT >= 31) {
                int wanted = speaker ? AudioDeviceInfo.TYPE_BUILTIN_SPEAKER : AudioDeviceInfo.TYPE_BUILTIN_EARPIECE;
                for (AudioDeviceInfo device : audio.getAvailableCommunicationDevices()) {
                    if (device.getType() == wanted) {
                        audio.setCommunicationDevice(device);
                        return;
                    }
                }
                // Tablette sans écouteur : rien à choisir.
            } else {
                audio.setSpeakerphoneOn(speaker);
            }
        } catch (RuntimeException e) {
            Log.w(Notices.TAG, "Sortie audio non réglée : " + e);
        }
    }

    @Override
    public void onDestroy() {
        handler.removeCallbacks(reroute);
        if (started) {
            started = false;
            try {
                if (Build.VERSION.SDK_INT >= 31) {
                    audio.clearCommunicationDevice();
                } else {
                    audio.setSpeakerphoneOn(false);
                }
                audio.setMode(AudioManager.MODE_NORMAL);
                if (focus != null) {
                    audio.abandonAudioFocusRequest(focus);
                }
            } catch (RuntimeException e) {
                Log.w(Notices.TAG, "Fin d'appel : audio non rétabli : " + e);
            }
        }
        if (cpuLock.isHeld()) {
            cpuLock.release();
        }
        if (proximityLock != null && proximityLock.isHeld()) {
            proximityLock.release();
        }
        // `active` n'est pas touché ici : un nouvel appel a pu commencer pendant l'arrêt de celui-ci.
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
