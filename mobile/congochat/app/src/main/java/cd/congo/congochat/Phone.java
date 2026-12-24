package cd.congo.congochat;

import android.Manifest;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.net.Uri;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.provider.ContactsContract;
import android.telephony.SmsManager;
import android.telephony.SubscriptionInfo;
import android.telephony.SubscriptionManager;
import android.telephony.TelephonyManager;
import android.util.Log;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;
import java.util.List;
import java.util.Locale;

/**
 * Compte CongoChat par numéro de téléphone.
 *
 * Aucun service extérieur : c'est le téléphone qui prouve que le numéro est le sien.
 *  - soit l'opérateur indique lui-même le numéro de la carte SIM (preuve « sim ») ;
 *  - soit le téléphone s'envoie un SMS : s'il le reçoit, venant de ce numéro, le numéro est le sien
 *    (preuve « sms »). Ce SMS porte un jeton donné par Android pour cette seule application : il arrive
 *    directement ici, sans permission de lire les SMS et sans apparaître dans la messagerie.
 *
 * Le compte se crée seulement avec l'une de ces preuves. Le code secret, lui, protège le compte existant.
 */
final class Phone {
    static final int REQ_SIMS = 20;
    static final int REQ_CONTACTS = 21;
    static final String ACTION_PROOF = "cd.congo.congochat.SMS_PROOF";

    private static final String PREFS = "congochat.phone";
    private static final long PROOF_MS = 15 * 60 * 1000L;
    private static final int MAX_CONTACTS = 10000;
    private static final Handler MAIN = new Handler(Looper.getMainLooper());

    private Phone() {
    }

    private static SharedPreferences prefs(Context c) {
        return c.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    static boolean has(Context c, String permission) {
        return c.checkSelfPermission(permission) == PackageManager.PERMISSION_GRANTED;
    }

    static String[] simPermissions() {
        return new String[]{Manifest.permission.READ_PHONE_STATE, Manifest.permission.READ_PHONE_NUMBERS};
    }

    static boolean canReadSims(Context c) {
        return has(c, Manifest.permission.READ_PHONE_STATE) && has(c, Manifest.permission.READ_PHONE_NUMBERS);
    }

    // ------------------------------------------------------------------ cartes SIM

    /**
     * {"granted":true,"sims":[{"sub":1,"slot":1,"carrier":"Vodacom","country":"cd","number":"+243…","trusted":false,"verified":true}]}
     * `trusted` : numéro donné par l'opérateur. `verified` : numéro déjà prouvé par SMS sur ce téléphone.
     */
    static JSONObject sims(Context c) {
        JSONArray list = new JSONArray();
        boolean granted = canReadSims(c);
        if (granted) {
            try {
                SubscriptionManager manager = c.getSystemService(SubscriptionManager.class);
                List<SubscriptionInfo> active = manager == null ? null : manager.getActiveSubscriptionInfoList();
                if (active != null) {
                    for (SubscriptionInfo info : active) {
                        list.put(sim(c, manager, info));
                    }
                }
            } catch (SecurityException | JSONException e) {
                Log.w(Notices.TAG, "Cartes SIM illisibles : " + e);
            }
        }
        return Api.obj("granted", granted, "sims", list);
    }

    private static JSONObject sim(Context c, SubscriptionManager manager, SubscriptionInfo info) throws JSONException {
        int sub = info.getSubscriptionId();
        String number = "";
        boolean trusted = false;
        try {
            if (Build.VERSION.SDK_INT >= 33) {
                number = clean(manager.getPhoneNumber(sub, SubscriptionManager.PHONE_NUMBER_SOURCE_CARRIER));
                if (number.isEmpty()) {
                    number = clean(manager.getPhoneNumber(sub, SubscriptionManager.PHONE_NUMBER_SOURCE_IMS));
                }
                trusted = !number.isEmpty();
                if (number.isEmpty()) {
                    // Numéro inscrit sur la carte SIM : modifiable sur certains téléphones, donc à vérifier par SMS.
                    number = clean(manager.getPhoneNumber(sub, SubscriptionManager.PHONE_NUMBER_SOURCE_UICC));
                }
            } else {
                number = clean(info.getNumber());
                if (number.isEmpty()) {
                    TelephonyManager telephony = c.getSystemService(TelephonyManager.class);
                    number = telephony == null ? "" : clean(telephony.createForSubscriptionId(sub).getLine1Number());
                }
            }
        } catch (SecurityException | UnsupportedOperationException e) {
            number = "";
        }
        String proved = prefs(c).getString("sub:" + sub, "");
        boolean verified = !proved.isEmpty() && (number.isEmpty() || same(number, proved));
        if (verified) {
            number = proved;
        }
        CharSequence carrier = info.getCarrierName() != null && info.getCarrierName().length() > 0 ? info.getCarrierName() : info.getDisplayName();
        String country = info.getCountryIso() == null ? "" : info.getCountryIso().toLowerCase(Locale.ROOT);
        return new JSONObject().put("sub", sub).put("slot", info.getSimSlotIndex() + 1).put("carrier", carrier == null ? "" : carrier.toString())
                .put("country", country).put("number", number).put("trusted", trusted).put("verified", verified);
    }

    private static String clean(String number) {
        if (number == null) {
            return "";
        }
        String value = number.trim();
        return digits(value).length() < 7 ? "" : value;
    }

    private static String digits(String value) {
        return value == null ? "" : value.replaceAll("[^0-9]", "");
    }

    /** Même numéro, écrit avec ou sans indicatif : « 0812345678 » et « +243812345678 ». */
    static boolean same(String a, String b) {
        String x = digits(a).replaceFirst("^0+", "");
        String y = digits(b).replaceFirst("^0+", "");
        if (x.length() < 7 || y.length() < 7) {
            return false;
        }
        return x.length() >= y.length() ? x.endsWith(y) : y.endsWith(x);
    }

    /** Ce numéro est-il prouvé pour cette carte SIM (opérateur ou SMS) ? Rend la preuve, ou "". */
    static String proof(Context c, int sub, String number) {
        String proved = prefs(c).getString("sub:" + sub, "");
        if (!proved.isEmpty() && same(proved, number) && digits(proved).length() >= digits(number).length()) {
            return "sms";
        }
        if (canReadSims(c)) {
            try {
                JSONArray list = sims(c).getJSONArray("sims");
                for (int i = 0; i < list.length(); i++) {
                    JSONObject sim = list.getJSONObject(i);
                    if (sim.getInt("sub") == sub && sim.getBoolean("trusted") && same(sim.getString("number"), number)) {
                        return "sim";
                    }
                }
            } catch (JSONException e) {
                // Liste illisible : pas de preuve.
            }
        }
        return "";
    }

    // ------------------------------------------------------------------ preuve par SMS

    /**
     * Prépare un SMS vers `number` (format international) et ouvre la messagerie du téléphone : l'utilisateur
     * l'envoie lui-même, depuis la carte SIM choisie. Le résultat arrive par SmsProofReceiver.
     */
    static JSONObject startProof(MainActivity activity, int sub, String number) {
        Context c = activity.getApplicationContext();
        if (number == null || !number.matches("\\+[0-9]{8,15}")) {
            return Api.obj("ok", false, "error", "Numéro invalide.");
        }
        try {
            SmsManager sms = sub >= 0 ? SmsManager.getSmsManagerForSubscriptionId(sub) : SmsManager.getDefault();
            int flags = PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0);
            PendingIntent arrival = PendingIntent.getBroadcast(c, 1, new Intent(c, SmsProofReceiver.class).setAction(ACTION_PROOF), flags);
            String token = sms.createAppSpecificSmsToken(arrival);
            if (token == null || token.isEmpty()) {
                return Api.obj("ok", false, "error", "Ce téléphone ne permet pas la vérification par SMS.");
            }
            prefs(c).edit().putString("proof.token", token).putString("proof.number", number).putInt("proof.sub", sub)
                    .putLong("proof.until", System.currentTimeMillis() + PROOF_MS).apply();
            Intent composer = new Intent(Intent.ACTION_SENDTO, Uri.parse("smsto:" + Uri.encode(number)));
            composer.putExtra("sms_body", "CongoChat - verification de mon numero : " + token);
            activity.runOnUiThread(() -> {
                try {
                    activity.startActivity(composer);
                } catch (RuntimeException e) {
                    MainActivity.emit("verify", Api.obj("ok", false, "error", "Aucune application de SMS sur ce téléphone."));
                }
            });
            return Api.obj("ok", true, "waiting", true, "phone", number);
        } catch (RuntimeException e) {
            Log.w(Notices.TAG, "Vérification par SMS impossible : " + e);
            return Api.obj("ok", false, "error", "Ce téléphone ne permet pas la vérification par SMS.");
        }
    }

    /** SMS reçu avec le jeton d'Android : la preuve tient si le SMS vient bien du numéro vérifié. */
    static void proofArrived(Context c, String body, String sender) {
        SharedPreferences store = prefs(c);
        String token = store.getString("proof.token", "");
        String number = store.getString("proof.number", "");
        int sub = store.getInt("proof.sub", -1);
        if (token.isEmpty() || System.currentTimeMillis() > store.getLong("proof.until", 0) || body == null || !body.contains(token)) {
            return;
        }
        store.edit().remove("proof.token").remove("proof.number").remove("proof.sub").remove("proof.until").apply();
        if (!same(sender, number)) {
            Log.w(Notices.TAG, "SMS de vérification venu d'un autre numéro");
            MainActivity.emit("verify", Api.obj("ok", false, "phone", number,
                    "error", "Le SMS reçu ne vient pas de ce numéro. Envoyez-le depuis la carte SIM qui porte ce numéro."));
            return;
        }
        store.edit().putString("sub:" + sub, number).apply();
        MainActivity.emit("verify", Api.obj("ok", true, "phone", number, "sub", sub));
    }

    // ------------------------------------------------------------------ compte

    /** Création ou connexion, faite par l'application elle-même (jamais par la page) puis remise à l'interface. */
    static void auth(Context c, String request) {
        new Thread(() -> {
            JSONObject result;
            try {
                JSONObject data = new JSONObject(request == null ? "" : request);
                String number = data.optString("phone");
                JSONObject body = new JSONObject().put("phone", number).put("pin", data.optString("pin")).put("device", deviceName());
                String path = "/api/auth/login";
                if ("register".equals(data.optString("mode"))) {
                    String proof = proof(c, data.optInt("sub", -1), number);
                    if (proof.isEmpty()) {
                        MainActivity.emit("auth", Api.obj("ok", false, "error", "Vérifiez d'abord ce numéro sur ce téléphone.", "unverified", true));
                        return;
                    }
                    path = "/api/auth/register";
                    body.put("proof", proof).put("name", data.optString("name"));
                    if (!data.optString("link_username").isEmpty()) {
                        body.put("link_username", data.optString("link_username")).put("link_password", data.optString("link_password"));
                    }
                }
                result = Api.postPublic(c, path, body).put("ok", true);
            } catch (Api.Failure e) {
                result = Api.obj("ok", false, "error", e.getMessage(), "status", e.status);
            } catch (IOException e) {
                result = Api.obj("ok", false, "error", "Réseau CongoNet injoignable. Vérifiez votre connexion.", "network", true);
            } catch (JSONException e) {
                result = Api.obj("ok", false, "error", "Demande invalide.");
            }
            MainActivity.emit("auth", result);
        }, "congochat-compte").start();
    }

    private static String deviceName() {
        String maker = Build.MANUFACTURER == null ? "" : Build.MANUFACTURER.trim();
        String model = Build.MODEL == null ? "" : Build.MODEL.trim();
        String name = model.toLowerCase(Locale.ROOT).startsWith(maker.toLowerCase(Locale.ROOT)) ? model : (maker + " " + model).trim();
        if (name.isEmpty()) {
            return "Téléphone Android";
        }
        return name.substring(0, 1).toUpperCase(Locale.ROOT) + name.substring(1);
    }

    // ------------------------------------------------------------------ contacts

    /** Envoie les numéros du répertoire ; le serveur ne garde que ceux qui ont CongoChat. */
    static void syncContacts(Context c) {
        if (!has(c, Manifest.permission.READ_CONTACTS)) {
            MainActivity.emit("contacts", Api.obj("ok", false, "granted", false));
            return;
        }
        new Thread(() -> {
            JSONObject result;
            try {
                JSONArray list = new JSONArray();
                String[] columns = {ContactsContract.CommonDataKinds.Phone.NUMBER, ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME};
                try (Cursor cursor = c.getContentResolver().query(ContactsContract.CommonDataKinds.Phone.CONTENT_URI, columns, null, null, null)) {
                    while (cursor != null && cursor.moveToNext() && list.length() < MAX_CONTACTS) {
                        String number = cursor.getString(0);
                        if (digits(number).length() >= 7) {
                            list.put(new JSONArray().put(number).put(cursor.getString(1) == null ? "" : cursor.getString(1)));
                        }
                    }
                }
                JSONObject answer = Api.post(c, "/api/contacts", new JSONObject().put("contacts", list), 30000);
                result = Api.obj("ok", true, "granted", true, "matched", answer.optInt("matched"), "read", list.length());
            } catch (IOException | JSONException | RuntimeException e) {
                Log.w(Notices.TAG, "Contacts non synchronisés : " + e);
                result = Api.obj("ok", false, "granted", true, "error", "Contacts non synchronisés. Réessayez.");
            }
            MainActivity.emit("contacts", result);
        }, "congochat-contacts").start();
    }

    static void later(Runnable action) {
        MAIN.post(action);
    }
}
