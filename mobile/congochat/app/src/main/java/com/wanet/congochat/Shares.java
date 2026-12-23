package com.wanet.congochat;

import android.content.ClipData;
import android.content.ContentResolver;
import android.content.Context;
import android.content.Intent;
import android.content.res.AssetFileDescriptor;
import android.database.Cursor;
import android.net.Uri;
import android.os.Parcelable;
import android.provider.OpenableColumns;
import android.util.Log;
import android.webkit.WebResourceResponse;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayInputStream;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * Partage reçu d'une autre application (« Envoyer vers CongoChat »).
 *
 * Le contenu n'est pas copié : l'interface web le lit au moment de l'envoi, par une adresse interne
 * https://congochat.wanet.com/__native/share/<jeton>/<i> que le WebView intercepte (jamais de requête réseau).
 * Le jeton est aléatoire et ne vaut que pour le partage en cours ; un nouveau partage ou une déconnexion l'annule.
 */
final class Shares {
    static final String PREFIX = "/__native/";
    private static final String SHARE_PREFIX = "/__native/share/";
    private static final int MAX_FILES = 30;
    private static final int MAX_TEXT = 8000;

    private static final class Item {
        final Uri uri;
        final String name;
        final String mime;
        final long size;

        Item(Uri uri, String name, String mime, long size) {
            this.uri = uri;
            this.name = name;
            this.mime = mime;
            this.size = size;
        }
    }

    private static final class Share {
        final String token = Api.random(18);
        String text = "";
        final List<Item> items = new ArrayList<>();
        boolean taken;
    }

    private static Share current;

    private Shares() {}

    /** Lit un intent ACTION_SEND / ACTION_SEND_MULTIPLE. Renvoie true si un partage attend l'interface. */
    static synchronized boolean accept(Context c, Intent intent) {
        String action = intent.getAction();
        if (!Intent.ACTION_SEND.equals(action) && !Intent.ACTION_SEND_MULTIPLE.equals(action)) {
            return false;
        }
        Share share = new Share();
        CharSequence text = intent.getCharSequenceExtra(Intent.EXTRA_TEXT);
        if (text == null) {
            text = intent.getCharSequenceExtra(Intent.EXTRA_SUBJECT);
        }
        if (text != null) {
            String value = text.toString().trim();
            share.text = value.length() > MAX_TEXT ? value.substring(0, MAX_TEXT) : value;
        }

        List<Uri> uris = new ArrayList<>();
        try {
            if (Intent.ACTION_SEND_MULTIPLE.equals(action)) {
                ArrayList<Parcelable> list = intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM);
                for (int i = 0; list != null && i < list.size(); i++) {
                    if (list.get(i) instanceof Uri) {
                        uris.add((Uri) list.get(i));
                    }
                }
            } else {
                Parcelable stream = intent.getParcelableExtra(Intent.EXTRA_STREAM);
                if (stream instanceof Uri) {
                    uris.add((Uri) stream);
                }
            }
            ClipData clip = intent.getClipData();
            for (int i = 0; uris.isEmpty() && clip != null && i < clip.getItemCount(); i++) {
                if (clip.getItemAt(i).getUri() != null) {
                    uris.add(clip.getItemAt(i).getUri());
                }
            }
        } catch (RuntimeException e) {
            Log.w(Notices.TAG, "Partage illisible : " + e);
        }

        ContentResolver resolver = c.getContentResolver();
        for (Uri uri : uris) {
            if (share.items.size() >= MAX_FILES) {
                break;
            }
            // Uniquement des contenus prêtés par une autre application : ni fichier brut, ni nos propres fichiers.
            if (!ContentResolver.SCHEME_CONTENT.equals(uri.getScheme()) || uri.getAuthority() == null
                    || uri.getAuthority().endsWith(LocalFiles.AUTHORITY) || uri.getAuthority().startsWith(c.getPackageName())) {
                continue;
            }
            Item item = describe(resolver, uri, intent.getType());
            if (item != null) {
                share.items.add(item);
            }
        }
        if (share.text.isEmpty() && share.items.isEmpty()) {
            return false;
        }
        current = share;
        return true;
    }

    private static Item describe(ContentResolver resolver, Uri uri, String fallbackMime) {
        String name = "";
        long size = -1;
        try (Cursor cursor = resolver.query(uri, new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE}, null, null, null)) {
            if (cursor != null && cursor.moveToFirst()) {
                int nameColumn = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME);
                int sizeColumn = cursor.getColumnIndex(OpenableColumns.SIZE);
                if (nameColumn >= 0 && !cursor.isNull(nameColumn)) {
                    name = cursor.getString(nameColumn);
                }
                if (sizeColumn >= 0 && !cursor.isNull(sizeColumn)) {
                    size = cursor.getLong(sizeColumn);
                }
            }
        } catch (RuntimeException e) {
            // Certaines applications ne décrivent pas leurs fichiers : on essaie quand même de les lire.
        }
        if (size < 0) {
            try (AssetFileDescriptor descriptor = resolver.openAssetFileDescriptor(uri, "r")) {
                if (descriptor != null) {
                    size = descriptor.getLength();
                }
            } catch (Exception e) {
                return null;  // illisible : l'autre application n'a pas donné l'accès
            }
        }
        String mime = null;
        try {
            mime = resolver.getType(uri);
        } catch (RuntimeException ignored) {
            // Type inconnu.
        }
        if (mime == null || mime.isEmpty()) {
            mime = fallbackMime != null && fallbackMime.indexOf('*') < 0 ? fallbackMime : "application/octet-stream";
        }
        if (name == null || name.trim().isEmpty()) {
            name = uri.getLastPathSegment() == null ? "fichier" : uri.getLastPathSegment();
        }
        return new Item(uri, Downloads.safeName(name), mime, size);
    }

    static synchronized boolean pending() {
        return current != null && !current.taken;
    }

    /** Remet le partage à l'interface, une seule fois. Renvoie "" s'il n'y en a pas. */
    static synchronized String take() {
        if (current == null || current.taken) {
            return "";
        }
        current.taken = true;
        try {
            JSONArray files = new JSONArray();
            for (int i = 0; i < current.items.size(); i++) {
                Item item = current.items.get(i);
                files.put(new JSONObject()
                        .put("name", item.name)
                        .put("mime", item.mime)
                        .put("size", item.size)
                        .put("url", Api.BASE + SHARE_PREFIX + current.token + "/" + i));
            }
            return new JSONObject().put("text", current.text).put("files", files).toString();
        } catch (JSONException e) {
            return "";
        }
    }

    static synchronized void clear() {
        current = null;
    }

    private static synchronized Item find(String path) {
        if (current == null || !current.taken || !path.startsWith(SHARE_PREFIX)) {
            return null;
        }
        String[] parts = path.substring(SHARE_PREFIX.length()).split("/");
        if (parts.length != 2 || !current.token.equals(parts[0])) {
            return null;
        }
        try {
            int index = Integer.parseInt(parts[1]);
            return index >= 0 && index < current.items.size() ? current.items.get(index) : null;
        } catch (NumberFormatException e) {
            return null;
        }
    }

    /**
     * Réponse à une requête du WebView vers /__native/… : le fichier partagé, ou 404.
     * Appelé hors du fil principal. Ne renvoie jamais null : ces adresses ne doivent pas partir sur le réseau.
     */
    static WebResourceResponse serve(Context c, Uri url, String method) {
        String path = url.getPath() == null ? "" : url.getPath();
        Item item = "GET".equalsIgnoreCase(method) ? find(path) : null;
        if (item != null) {
            try {
                InputStream in = c.getContentResolver().openInputStream(item.uri);
                if (in != null) {
                    Map<String, String> headers = new HashMap<>();
                    headers.put("Cache-Control", "no-store");
                    headers.put("X-Content-Type-Options", "nosniff");
                    // Un fichier HTML partagé ne doit jamais s'exécuter avec les droits de l'interface.
                    headers.put("Content-Security-Policy", "default-src 'none'; sandbox");
                    if (item.size >= 0) {
                        headers.put("Content-Length", String.valueOf(item.size));
                    }
                    return new WebResourceResponse(item.mime, null, 200, "OK", headers, in);
                }
            } catch (Exception e) {
                Log.w(Notices.TAG, "Fichier partagé illisible : " + e);
            }
        }
        Map<String, String> headers = new HashMap<>();
        headers.put("Cache-Control", "no-store");
        return new WebResourceResponse("text/plain", "utf-8", 404, "Not Found", headers, new ByteArrayInputStream(new byte[0]));
    }
}
