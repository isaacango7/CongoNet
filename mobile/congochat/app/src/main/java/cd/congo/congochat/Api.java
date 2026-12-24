package cd.congo.congochat;

import android.content.Context;
import android.content.SharedPreferences;
import android.net.Uri;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.security.SecureRandom;

import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;
import javax.net.ssl.HttpsURLConnection;

/**
 * Session et requêtes vers le serveur CongoChat.
 *
 * Le jeton est remis par l'interface web (pont CongoChatNative.setSession). Il est gardé chiffré
 * (AES-GCM, clé dans AndroidKeyStore) pour que le service d'arrière-plan puisse écouter les messages
 * sans le WebView. La confiance TLS vient de res/xml/network_security_config.xml (autorité CongoNet).
 */
final class Api {
    static final String HOST = "congochat.congo.cd";
    static final String ACCOUNT_HOST = "compte.congo.cd";
    static final String BASE = "https://" + HOST;

    private static final String PREFS = "session";
    private static final String KEY_ALIAS = "congochat";
    private static final Object LOCK = new Object();

    /** Jeton en clair, en mémoire seulement. null : pas encore lu ; "" : aucune session. */
    private static String cached;
    /** Change à chaque connexion ou déconnexion : une réponse arrivée trop tard se reconnaît et s'ignore. */
    private static volatile int generation;

    private Api() {}

    /** Erreur renvoyée par le serveur (code HTTP ≥ 400). */
    static final class Failure extends IOException {
        private static final long serialVersionUID = 1L;
        final int status;

        Failure(int status, String message) {
            super(message);
            this.status = status;
        }
    }

    // ------------------------------------------------------------------ session

    static int generation() {
        return generation;
    }

    private static SharedPreferences prefs(Context c) {
        return c.getApplicationContext().getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    private static SecretKey key() throws Exception {
        KeyStore store = KeyStore.getInstance("AndroidKeyStore");
        store.load(null);
        if (store.containsAlias(KEY_ALIAS)) {
            return (SecretKey) store.getKey(KEY_ALIAS, null);
        }
        KeyGenerator generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
        generator.init(new KeyGenParameterSpec.Builder(KEY_ALIAS, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .build());
        return generator.generateKey();
    }

    /** Jeton de la session, ou "" s'il n'y en a pas (ou s'il n'est plus déchiffrable). */
    static String token(Context c) {
        synchronized (LOCK) {
            if (cached != null) {
                return cached;
            }
            cached = "";
            SharedPreferences p = prefs(c);
            if (p.contains("token")) {
                try {
                    Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
                    cipher.init(Cipher.DECRYPT_MODE, key(), new GCMParameterSpec(128, Base64.decode(p.getString("iv", ""), Base64.NO_WRAP)));
                    cached = new String(cipher.doFinal(Base64.decode(p.getString("token", ""), Base64.NO_WRAP)), StandardCharsets.UTF_8);
                } catch (Exception e) {
                    // Clé perdue (restauration, réinitialisation du coffre) : la session est inutilisable.
                    p.edit().remove("token").remove("iv").remove("cursor").apply();
                }
            }
            return cached;
        }
    }

    /** Enregistre le jeton chiffré. Renvoie false si l'enregistrement a échoué. */
    static boolean saveToken(Context c, String token) {
        synchronized (LOCK) {
            if (token.equals(token(c))) {
                return true;
            }
            try {
                Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
                cipher.init(Cipher.ENCRYPT_MODE, key());
                String sealed = Base64.encodeToString(cipher.doFinal(token.getBytes(StandardCharsets.UTF_8)), Base64.NO_WRAP);
                prefs(c).edit()
                        .putString("token", sealed)
                        .putString("iv", Base64.encodeToString(cipher.getIV(), Base64.NO_WRAP))
                        .remove("cursor")
                        .commit();
            } catch (Exception e) {
                return false;
            }
            cached = token;
            generation++;
            return true;
        }
    }

    static void forget(Context c) {
        synchronized (LOCK) {
            prefs(c).edit().remove("token").remove("iv").remove("cursor").commit();
            cached = "";
            generation++;
        }
    }

    /** Efface la session seulement si elle n'a pas changé depuis `seen` (réponse 401 d'un ancien jeton). */
    static boolean forgetIf(Context c, int seen) {
        synchronized (LOCK) {
            if (generation != seen) {
                return false;
            }
            forget(c);
            return true;
        }
    }

    /** Dernier événement déjà traité par le service d'arrière-plan ; -1 : partir de maintenant. */
    static long cursor(Context c) {
        return prefs(c).getLong("cursor", -1);
    }

    static void saveCursor(Context c, long cursor, int seen) {
        synchronized (LOCK) {
            if (generation == seen) {
                prefs(c).edit().putLong("cursor", cursor).apply();
            }
        }
    }

    /**
     * Secret propre à cette installation, joint aux intents que l'application se destine à elle-même.
     * MainActivity est exportée (lanceur, partage) : sans lui, une autre application pourrait lui demander
     * d'ouvrir une discussion ou de décrocher un appel.
     */
    static String intentKey(Context c) {
        synchronized (LOCK) {
            SharedPreferences p = c.getApplicationContext().getSharedPreferences("local", Context.MODE_PRIVATE);
            String value = p.getString("intent_key", "");
            if (value.isEmpty()) {
                value = random(24);
                p.edit().putString("intent_key", value).commit();
            }
            return value;
        }
    }

    // ------------------------------------------------------------------ outils

    static String random(int bytes) {
        byte[] b = new byte[bytes];
        new SecureRandom().nextBytes(b);
        return Base64.encodeToString(b, Base64.URL_SAFE | Base64.NO_WRAP | Base64.NO_PADDING);
    }

    static String version(Context c) {
        try {
            String name = c.getPackageManager().getPackageInfo(c.getPackageName(), 0).versionName;
            return name == null ? "" : name;
        } catch (Exception e) {
            return "";
        }
    }

    /** Vrai pour une adresse https de l'interface CongoChat (et d'aucun autre hôte). */
    static boolean isAppUrl(String url) {
        return url != null && isHost(Uri.parse(url), HOST);
    }

    static boolean isHost(Uri uri, String host) {
        return uri != null && "https".equalsIgnoreCase(uri.getScheme()) && host.equalsIgnoreCase(uri.getHost())
                && (uri.getPort() == -1 || uri.getPort() == 443);
    }

    static JSONObject obj(Object... pairs) {
        JSONObject value = new JSONObject();
        try {
            for (int i = 0; i + 1 < pairs.length; i += 2) {
                value.put(String.valueOf(pairs[i]), pairs[i + 1]);
            }
        } catch (JSONException e) {
            throw new IllegalArgumentException(e);
        }
        return value;
    }

    // ------------------------------------------------------------------ requêtes

    /**
     * Ouvre une connexion authentifiée vers le serveur CongoChat. `path` est toujours relatif :
     * le jeton ne part jamais vers un autre hôte, et les redirections ne sont pas suivies.
     * Aucun en-tête Origin n'est envoyé.
     */
    static HttpsURLConnection open(Context c, String path, String method, int readTimeoutMs) throws IOException {
        if (path == null || !path.startsWith("/") || path.startsWith("//") || path.indexOf('\\') >= 0) {
            throw new IOException("Adresse invalide");
        }
        for (int i = 0; i < path.length(); i++) {
            if (path.charAt(i) <= ' ' || path.charAt(i) == 0x7f) {
                throw new IOException("Adresse invalide");
            }
        }
        URL url = new URL(BASE + path);
        if (!HOST.equalsIgnoreCase(url.getHost()) || !"https".equals(url.getProtocol())) {
            throw new IOException("Adresse invalide");
        }
        String token = token(c);
        if (token.isEmpty()) {
            throw new Failure(401, "Session absente");
        }
        // Par le relais CongoNet : le serveur est trouvé sans dépendre du DNS du téléphone.
        HttpsURLConnection connection = (HttpsURLConnection) url.openConnection(cd.congo.net.CongoNet.get(c).proxy());
        connection.setInstanceFollowRedirects(false);
        connection.setConnectTimeout(10000);
        connection.setReadTimeout(readTimeoutMs);
        connection.setRequestMethod(method);
        connection.setUseCaches(false);
        connection.setRequestProperty("Authorization", "Bearer " + token);
        connection.setRequestProperty("User-Agent", "CongoChatAndroid/" + version(c));
        return connection;
    }

    static byte[] read(InputStream in, int max) throws IOException {
        if (in == null) {
            return new byte[0];
        }
        try (InputStream input = in; ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            byte[] buffer = new byte[16384];
            int n;
            while ((n = input.read(buffer)) != -1) {
                if (out.size() + n > max) {
                    throw new IOException("Réponse trop volumineuse");
                }
                out.write(buffer, 0, n);
            }
            return out.toByteArray();
        }
    }

    private static JSONObject answer(HttpsURLConnection connection) throws IOException {
        int code = connection.getResponseCode();
        String raw = new String(read(code < 400 ? connection.getInputStream() : connection.getErrorStream(), 8 * 1024 * 1024), StandardCharsets.UTF_8);
        JSONObject result;
        try {
            result = new JSONObject(raw);
        } catch (JSONException e) {
            if (code >= 400) {
                throw new Failure(code, "Erreur du serveur");
            }
            throw new IOException("Réponse illisible");
        }
        if (code >= 400) {
            throw new Failure(code, result.optString("error", "Erreur du serveur"));
        }
        return result;
    }

    static JSONObject get(Context c, String path, int readTimeoutMs) throws IOException {
        HttpsURLConnection connection = open(c, path, "GET", readTimeoutMs);
        try {
            connection.setRequestProperty("Accept", "application/json");
            return answer(connection);
        } finally {
            connection.disconnect();
        }
    }

    static JSONObject post(Context c, String path, JSONObject body, int readTimeoutMs) throws IOException {
        HttpsURLConnection connection = open(c, path, "POST", readTimeoutMs);
        try {
            byte[] bytes = body.toString().getBytes(StandardCharsets.UTF_8);
            connection.setRequestProperty("Content-Type", "application/json");
            connection.setRequestProperty("Accept", "application/json");
            connection.setDoOutput(true);
            connection.setFixedLengthStreamingMode(bytes.length);
            try (OutputStream out = connection.getOutputStream()) {
                out.write(bytes);
            }
            return answer(connection);
        } finally {
            connection.disconnect();
        }
    }

    /**
     * Création de compte ou connexion : requête sans jeton, signée du nom de l'application et sans en-tête
     * Origin. Le serveur n'accepte la création d'un compte que sous cette forme, jamais depuis une page.
     */
    static JSONObject postPublic(Context c, String path, JSONObject body) throws IOException {
        if (!"/api/auth/register".equals(path) && !"/api/auth/login".equals(path)) {
            throw new IOException("Adresse invalide");
        }
        HttpsURLConnection connection = (HttpsURLConnection) new URL(BASE + path).openConnection(cd.congo.net.CongoNet.get(c).proxy());
        try {
            byte[] bytes = body.toString().getBytes(StandardCharsets.UTF_8);
            connection.setInstanceFollowRedirects(false);
            connection.setConnectTimeout(10000);
            connection.setReadTimeout(20000);
            connection.setRequestMethod("POST");
            connection.setUseCaches(false);
            connection.setRequestProperty("User-Agent", "CongoChatAndroid/" + version(c));
            connection.setRequestProperty("X-CongoChat-App", "android/" + version(c));
            connection.setRequestProperty("Content-Type", "application/json");
            connection.setRequestProperty("Accept", "application/json");
            connection.setDoOutput(true);
            connection.setFixedLengthStreamingMode(bytes.length);
            try (OutputStream out = connection.getOutputStream()) {
                out.write(bytes);
            }
            return answer(connection);
        } finally {
            connection.disconnect();
        }
    }

    /** Contenu binaire (photo de profil…). Renvoie null si le serveur répond 404. */
    static byte[] bytes(Context c, String path, int max) throws IOException {
        HttpsURLConnection connection = open(c, path, "GET", 8000);
        try {
            int code = connection.getResponseCode();
            if (code == 404) {
                return null;
            }
            if (code != 200) {
                throw new Failure(code, "Erreur du serveur");
            }
            return read(connection.getInputStream(), max);
        } finally {
            connection.disconnect();
        }
    }
}
