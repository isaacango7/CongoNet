package cd.congo.search;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.drawable.BitmapDrawable;
import android.graphics.drawable.Drawable;
import android.util.LruCache;

import java.io.File;
import java.io.FileOutputStream;
import java.io.OutputStream;
import java.security.MessageDigest;
import java.util.HashSet;
import java.util.Set;

/**
 * Icônes des sites, par nom d'hôte : en mémoire, et sur le disque pour les retrouver au prochain lancement.
 * En navigation privée rien n'est écrit : le disque ne doit pas trahir les sites visités.
 */
final class Favicons {
    private static final int SIZE = 96;
    private static final LruCache<String, Bitmap> MEMORY = new LruCache<>(120);
    private static final Set<String> MISSING = new HashSet<>();

    private Favicons() {}

    private static File dir(Context c) {
        File dir = new File(c.getFilesDir(), "icones");
        dir.mkdirs();
        return dir;
    }

    private static File file(Context c, String host) {
        try {
            byte[] digest = MessageDigest.getInstance("SHA-1").digest(host.getBytes("UTF-8"));
            StringBuilder name = new StringBuilder();
            for (int i = 0; i < 10; i++) {
                name.append(String.format("%02x", digest[i]));
            }
            return new File(dir(c), name + ".png");
        } catch (Exception e) {
            return new File(dir(c), "x" + Math.abs(host.hashCode()) + ".png");
        }
    }

    static void put(Context c, String host, Bitmap icon, boolean persist) {
        if (host == null || host.isEmpty() || icon == null || icon.getWidth() < 8) {
            return;
        }
        Bitmap small = icon;
        if (icon.getWidth() > SIZE || icon.getHeight() > SIZE) {
            small = Bitmap.createScaledBitmap(icon, SIZE, SIZE, true);
        }
        Bitmap known = MEMORY.get(host);
        if (known != null && known.getWidth() > small.getWidth()) {
            return;  // on garde la meilleure version
        }
        MEMORY.put(host, small);
        synchronized (MISSING) {
            MISSING.remove(host);
        }
        if (persist) {
            final Bitmap saved = small;
            final File target = file(c.getApplicationContext(), host);
            new Thread(() -> {
                try (OutputStream out = new FileOutputStream(target)) {
                    saved.compress(Bitmap.CompressFormat.PNG, 100, out);
                } catch (Exception ignored) {
                    // Pas d'icône sur le disque : la pastille à initiale prendra le relais.
                }
            }, "icone").start();
        }
    }

    static Bitmap get(Context c, String host) {
        if (host == null || host.isEmpty()) {
            return null;
        }
        Bitmap known = MEMORY.get(host);
        if (known != null) {
            return known;
        }
        synchronized (MISSING) {
            if (MISSING.contains(host)) {
                return null;
            }
        }
        File file = file(c, host);
        Bitmap loaded = file.isFile() ? BitmapFactory.decodeFile(file.getPath()) : null;
        if (loaded != null) {
            MEMORY.put(host, loaded);
        } else {
            synchronized (MISSING) {
                MISSING.add(host);
            }
        }
        return loaded;
    }

    /** L'icône du site, ou une pastille portant son initiale. */
    static Drawable drawable(Context c, String host) {
        Bitmap icon = get(c, host);
        if (icon != null) {
            BitmapDrawable drawable = new BitmapDrawable(c.getResources(), icon);
            drawable.setFilterBitmap(true);
            return drawable;
        }
        return new Ui.LetterDrawable(Urls.site(host), 0.28f);
    }

    static void clear(Context c) {
        MEMORY.evictAll();
        synchronized (MISSING) {
            MISSING.clear();
        }
        File[] files = dir(c).listFiles();
        for (int i = 0; files != null && i < files.length; i++) {
            files[i].delete();
        }
    }
}
