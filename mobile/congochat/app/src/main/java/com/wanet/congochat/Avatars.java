package com.wanet.congochat;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.BitmapShader;
import android.graphics.Canvas;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.Shader;
import android.graphics.Typeface;
import android.util.LruCache;

import org.json.JSONObject;

/** Photos de profil des notifications : rondes, lues sur /api/avatar/<id>, ou pastille avec l'initiale. */
final class Avatars {
    private static final int SIZE = 144;
    private static final int[] COLORS = {0xFF0A66D8, 0xFF0E8F6E, 0xFFB7590B, 0xFF8A3FC7, 0xFFC2335B, 0xFF2F7D95};
    private static final LruCache<String, Bitmap> CACHE = new LruCache<>(48);

    private Avatars() {}

    /**
     * Photo de `person` (profil renvoyé par le serveur). À appeler hors du fil principal : une photo absente
     * du cache est téléchargée. `avatar_version` vide signifie « pas de photo visible » : aucune requête.
     */
    static Bitmap of(Context c, JSONObject person, String name) {
        String id = Notices.text(person, "id");
        String version = Notices.text(person, "avatar_version");
        String key = id + "/" + version + "/" + name;
        Bitmap cached = CACHE.get(key);
        if (cached != null) {
            return cached;
        }
        Bitmap result = null;
        if (!id.isEmpty() && !version.isEmpty() && id.matches("[A-Za-z0-9_.:-]{1,80}")) {
            try {
                byte[] jpeg = Api.bytes(c, "/api/avatar/" + id, 4 * 1024 * 1024);
                if (jpeg != null) {
                    result = round(decode(jpeg));
                }
            } catch (Exception e) {
                // Réseau indisponible : pastille pour cette fois, nouvel essai à la prochaine notification.
                return initial(name, id);
            }
        }
        if (result == null) {
            result = initial(name, id);
        }
        CACHE.put(key, result);
        return result;
    }

    private static Bitmap decode(byte[] data) {
        BitmapFactory.Options bounds = new BitmapFactory.Options();
        bounds.inJustDecodeBounds = true;
        BitmapFactory.decodeByteArray(data, 0, data.length, bounds);
        BitmapFactory.Options options = new BitmapFactory.Options();
        options.inSampleSize = 1;
        while (Math.min(bounds.outWidth, bounds.outHeight) / (options.inSampleSize * 2) >= SIZE) {
            options.inSampleSize *= 2;
        }
        return BitmapFactory.decodeByteArray(data, 0, data.length, options);
    }

    /** Recadre au centre et arrondit. Renvoie null si l'image est illisible. */
    private static Bitmap round(Bitmap source) {
        if (source == null || source.getWidth() <= 0 || source.getHeight() <= 0) {
            return null;
        }
        Bitmap out = Bitmap.createBitmap(SIZE, SIZE, Bitmap.Config.ARGB_8888);
        float scale = SIZE / (float) Math.min(source.getWidth(), source.getHeight());
        Matrix matrix = new Matrix();
        matrix.setScale(scale, scale);
        matrix.postTranslate((SIZE - source.getWidth() * scale) / 2f, (SIZE - source.getHeight() * scale) / 2f);
        BitmapShader shader = new BitmapShader(source, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP);
        shader.setLocalMatrix(matrix);
        Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
        paint.setShader(shader);
        new Canvas(out).drawCircle(SIZE / 2f, SIZE / 2f, SIZE / 2f, paint);
        return out;
    }

    /** Pastille colorée portant l'initiale du nom. */
    static Bitmap initial(String name, String seed) {
        Bitmap out = Bitmap.createBitmap(SIZE, SIZE, Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(out);
        Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        paint.setColor(COLORS[Math.floorMod((seed == null || seed.isEmpty() ? String.valueOf(name) : seed).hashCode(), COLORS.length)]);
        canvas.drawCircle(SIZE / 2f, SIZE / 2f, SIZE / 2f, paint);
        String letter = "?";
        if (name != null && !name.trim().isEmpty()) {
            String trimmed = name.trim();
            letter = new String(Character.toChars(trimmed.codePointAt(0))).toUpperCase();
        }
        paint.setColor(0xFFFFFFFF);
        paint.setTextAlign(Paint.Align.CENTER);
        paint.setTypeface(Typeface.create(Typeface.DEFAULT, Typeface.BOLD));
        paint.setTextSize(SIZE * 0.46f);
        Paint.FontMetrics metrics = paint.getFontMetrics();
        canvas.drawText(letter, SIZE / 2f, SIZE / 2f - (metrics.ascent + metrics.descent) / 2f, paint);
        return out;
    }
}
