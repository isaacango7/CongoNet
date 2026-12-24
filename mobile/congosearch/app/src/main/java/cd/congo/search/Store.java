package cd.congo.search;

import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * Mémoire du navigateur : historique, favoris, téléchargements, réglages et autorisations des sites.
 * Une seule base SQLite, partagée entre le processus principal et celui de la navigation privée
 * (qui la lit, mais n'y écrit jamais d'historique).
 */
final class Store extends SQLiteOpenHelper {

    /** Une page de l'historique, un favori ou une suggestion. */
    static final class Page {
        long id;
        String url;
        String title;
        long time;
        int visits;
        boolean bookmark;
    }

    static final class Download {
        static final int RUNNING = 0;
        static final int DONE = 1;
        static final int FAILED = 2;
        static final int CANCELLED = 3;

        long id;
        String url;
        String name;
        String mime;
        long total;
        long received;
        int status;
        String uri;
        long time;
    }

    static final String CAMERA = "camera";
    static final String MIC = "micro";
    static final String LOCATION = "position";
    /** Site pour lequel le bloqueur est coupé (valeur 0). */
    static final String SHIELD = "protection";

    private static Store instance;

    private final Map<String, String> settings = new HashMap<>();

    static synchronized Store get(Context context) {
        if (instance == null) {
            instance = new Store(context.getApplicationContext());
        }
        return instance;
    }

    private Store(Context context) {
        super(context, "congosearch.db", null, 1);
        setWriteAheadLoggingEnabled(true);
        reloadSettings();
    }

    @Override
    public void onCreate(SQLiteDatabase db) {
        db.execSQL("CREATE TABLE historique (id INTEGER PRIMARY KEY AUTOINCREMENT, url TEXT NOT NULL, titre TEXT NOT NULL DEFAULT '', hote TEXT NOT NULL DEFAULT '', date INTEGER NOT NULL)");
        db.execSQL("CREATE INDEX historique_url ON historique (url)");
        db.execSQL("CREATE INDEX historique_date ON historique (date)");
        db.execSQL("CREATE INDEX historique_hote ON historique (hote)");
        db.execSQL("CREATE TABLE favoris (id INTEGER PRIMARY KEY AUTOINCREMENT, url TEXT NOT NULL UNIQUE, titre TEXT NOT NULL DEFAULT '', date INTEGER NOT NULL)");
        db.execSQL("CREATE TABLE telechargements (id INTEGER PRIMARY KEY AUTOINCREMENT, url TEXT NOT NULL, nom TEXT NOT NULL, mime TEXT NOT NULL DEFAULT '', total INTEGER NOT NULL DEFAULT -1, recu INTEGER NOT NULL DEFAULT 0, etat INTEGER NOT NULL DEFAULT 0, uri TEXT NOT NULL DEFAULT '', date INTEGER NOT NULL)");
        db.execSQL("CREATE TABLE reglages (cle TEXT PRIMARY KEY, valeur TEXT NOT NULL)");
        db.execSQL("CREATE TABLE autorisations (origine TEXT NOT NULL, nature TEXT NOT NULL, accord INTEGER NOT NULL, PRIMARY KEY (origine, nature))");
    }

    @Override
    public void onUpgrade(SQLiteDatabase db, int from, int to) {
        // Première version du schéma.
    }

    // ------------------------------------------------------------------ réglages

    /** Relit les réglages : l'autre processus (navigation privée ou normale) a pu les changer. */
    synchronized void reloadSettings() {
        settings.clear();
        try (Cursor c = getReadableDatabase().rawQuery("SELECT cle, valeur FROM reglages", null)) {
            while (c.moveToNext()) {
                settings.put(c.getString(0), c.getString(1));
            }
        }
    }

    synchronized String setting(String key, String fallback) {
        String value = settings.get(key);
        return value == null ? fallback : value;
    }

    boolean flag(String key, boolean fallback) {
        return "1".equals(setting(key, fallback ? "1" : "0"));
    }

    int number(String key, int fallback) {
        try {
            return Integer.parseInt(setting(key, String.valueOf(fallback)));
        } catch (NumberFormatException e) {
            return fallback;
        }
    }

    synchronized void set(String key, String value) {
        settings.put(key, value);
        ContentValues values = new ContentValues();
        values.put("cle", key);
        values.put("valeur", value);
        getWritableDatabase().insertWithOnConflict("reglages", null, values, SQLiteDatabase.CONFLICT_REPLACE);
    }

    void setFlag(String key, boolean value) {
        set(key, value ? "1" : "0");
    }

    // ------------------------------------------------------------------ historique

    /** Enregistre une visite. Un rechargement dans la demi-minute ne compte pas deux fois. */
    void visit(String url, String title) {
        if (url == null || !(url.startsWith("http://") || url.startsWith("https://"))) {
            return;
        }
        SQLiteDatabase db = getWritableDatabase();
        long now = System.currentTimeMillis();
        try (Cursor c = db.rawQuery("SELECT id, date FROM historique WHERE url = ? ORDER BY date DESC LIMIT 1", new String[]{url})) {
            if (c.moveToFirst() && now - c.getLong(1) < 30000) {
                ContentValues values = new ContentValues();
                values.put("date", now);
                db.update("historique", values, "id = ?", new String[]{String.valueOf(c.getLong(0))});
                return;
            }
        }
        ContentValues values = new ContentValues();
        values.put("url", url);
        values.put("titre", title == null ? "" : title);
        values.put("hote", Urls.host(url));
        values.put("date", now);
        db.insert("historique", null, values);
    }

    /** Le titre arrive après la visite : il complète la dernière ligne de cette adresse. */
    void title(String url, String title) {
        if (url == null || title == null || title.isEmpty()) {
            return;
        }
        getWritableDatabase().execSQL("UPDATE historique SET titre = ? WHERE id = (SELECT id FROM historique WHERE url = ? ORDER BY date DESC LIMIT 1)", new Object[]{title, url});
    }

    List<Page> history(String filter, int limit, int offset) {
        List<Page> pages = new ArrayList<>();
        String where = "";
        String[] args = null;
        if (filter != null && !filter.trim().isEmpty()) {
            String like = like(filter.trim());
            where = " WHERE url LIKE ? ESCAPE '\\' OR titre LIKE ? ESCAPE '\\'";
            args = new String[]{like, like};
        }
        try (Cursor c = getReadableDatabase().rawQuery("SELECT id, url, titre, date FROM historique" + where + " ORDER BY date DESC LIMIT " + limit + " OFFSET " + offset, args)) {
            while (c.moveToNext()) {
                Page page = new Page();
                page.id = c.getLong(0);
                page.url = c.getString(1);
                page.title = c.getString(2);
                page.time = c.getLong(3);
                pages.add(page);
            }
        }
        return pages;
    }

    void deleteVisit(long id) {
        getWritableDatabase().delete("historique", "id = ?", new String[]{String.valueOf(id)});
    }

    void deleteHost(String host) {
        getWritableDatabase().delete("historique", "hote = ?", new String[]{host});
    }

    /** Efface l'historique depuis `since` (0 : tout). */
    void clearHistory(long since) {
        getWritableDatabase().delete("historique", "date >= ?", new String[]{String.valueOf(since)});
    }

    /** Vieilles visites : au-delà de six mois, elles ne servent plus aux suggestions. */
    void prune() {
        long limit = System.currentTimeMillis() - 180L * 24 * 3600 * 1000;
        getWritableDatabase().delete("historique", "date < ?", new String[]{String.valueOf(limit)});
    }

    /** Sites les plus visités, un par nom d'hôte, sans ceux de `except` (déjà affichés ailleurs). */
    List<Page> topSites(int limit, Set<String> except) {
        List<Page> pages = new ArrayList<>();
        SQLiteDatabase db = getReadableDatabase();
        try (Cursor c = db.rawQuery("SELECT hote, COUNT(*) AS n, MAX(date) AS d FROM historique WHERE hote != '' GROUP BY hote ORDER BY n DESC, d DESC LIMIT " + (limit + except.size() + 4), null)) {
            while (c.moveToNext() && pages.size() < limit) {
                String host = c.getString(0);
                if (except.contains(host)) {
                    continue;
                }
                Page page = new Page();
                page.visits = c.getInt(1);
                page.time = c.getLong(2);
                page.title = host;
                page.url = "https://" + host + "/";
                try (Cursor last = db.rawQuery("SELECT url FROM historique WHERE hote = ? ORDER BY date DESC LIMIT 1", new String[]{host})) {
                    if (last.moveToFirst() && last.getString(0).startsWith("http://")) {
                        page.url = "http://" + host + "/";
                    }
                }
                pages.add(page);
            }
        }
        return pages;
    }

    /** Suggestions de la barre d'adresse : favoris d'abord, puis pages les plus visitées. */
    List<Page> suggest(String text, int limit) {
        List<Page> pages = new ArrayList<>();
        Set<String> seen = new HashSet<>();
        String like = like(text.trim());
        SQLiteDatabase db = getReadableDatabase();
        try (Cursor c = db.rawQuery("SELECT url, titre FROM favoris WHERE url LIKE ? ESCAPE '\\' OR titre LIKE ? ESCAPE '\\' ORDER BY date DESC LIMIT 3", new String[]{like, like})) {
            while (c.moveToNext()) {
                Page page = new Page();
                page.url = c.getString(0);
                page.title = c.getString(1);
                page.bookmark = true;
                if (seen.add(page.url)) {
                    pages.add(page);
                }
            }
        }
        try (Cursor c = db.rawQuery("SELECT url, MAX(titre), COUNT(*) AS n, MAX(date) AS d FROM historique WHERE url LIKE ? ESCAPE '\\' OR titre LIKE ? ESCAPE '\\' GROUP BY url ORDER BY n DESC, d DESC LIMIT " + (limit + 3), new String[]{like, like})) {
            while (c.moveToNext() && pages.size() < limit) {
                Page page = new Page();
                page.url = c.getString(0);
                page.title = c.getString(1);
                page.visits = c.getInt(2);
                if (seen.add(page.url)) {
                    pages.add(page);
                }
            }
        }
        return pages;
    }

    private static String like(String text) {
        return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%";
    }

    // ------------------------------------------------------------------ favoris

    boolean isBookmarked(String url) {
        if (url == null) {
            return false;
        }
        try (Cursor c = getReadableDatabase().rawQuery("SELECT 1 FROM favoris WHERE url = ?", new String[]{url})) {
            return c.moveToFirst();
        }
    }

    void addBookmark(String url, String title) {
        ContentValues values = new ContentValues();
        values.put("url", url);
        values.put("titre", title == null || title.isEmpty() ? Urls.display(url) : title);
        values.put("date", System.currentTimeMillis());
        getWritableDatabase().insertWithOnConflict("favoris", null, values, SQLiteDatabase.CONFLICT_REPLACE);
    }

    void removeBookmark(String url) {
        getWritableDatabase().delete("favoris", "url = ?", new String[]{url});
    }

    /** Vrai si le favori a pu être modifié (faux : un autre favori porte déjà cette adresse). */
    boolean updateBookmark(long id, String title, String url) {
        ContentValues values = new ContentValues();
        values.put("titre", title);
        values.put("url", url);
        try {
            return getWritableDatabase().updateWithOnConflict("favoris", values, "id = ?", new String[]{String.valueOf(id)}, SQLiteDatabase.CONFLICT_ABORT) > 0;
        } catch (android.database.SQLException e) {
            return false;
        }
    }

    List<Page> bookmarks(String filter) {
        List<Page> pages = new ArrayList<>();
        String where = "";
        String[] args = null;
        if (filter != null && !filter.trim().isEmpty()) {
            String like = like(filter.trim());
            where = " WHERE url LIKE ? ESCAPE '\\' OR titre LIKE ? ESCAPE '\\'";
            args = new String[]{like, like};
        }
        try (Cursor c = getReadableDatabase().rawQuery("SELECT id, url, titre, date FROM favoris" + where + " ORDER BY date DESC", args)) {
            while (c.moveToNext()) {
                Page page = new Page();
                page.id = c.getLong(0);
                page.url = c.getString(1);
                page.title = c.getString(2);
                page.time = c.getLong(3);
                page.bookmark = true;
                pages.add(page);
            }
        }
        return pages;
    }

    // ------------------------------------------------------------------ téléchargements

    long addDownload(String url, String name, String mime, long total) {
        ContentValues values = new ContentValues();
        values.put("url", url);
        values.put("nom", name);
        values.put("mime", mime == null ? "" : mime);
        values.put("total", total);
        values.put("date", System.currentTimeMillis());
        return getWritableDatabase().insert("telechargements", null, values);
    }

    void downloadProgress(long id, long received, long total) {
        ContentValues values = new ContentValues();
        values.put("recu", received);
        values.put("total", total);
        getWritableDatabase().update("telechargements", values, "id = ?", new String[]{String.valueOf(id)});
    }

    void downloadEnd(long id, int status, String uri, String name) {
        ContentValues values = new ContentValues();
        values.put("etat", status);
        if (uri != null) {
            values.put("uri", uri);
        }
        if (name != null) {
            values.put("nom", name);
        }
        getWritableDatabase().update("telechargements", values, "id = ?", new String[]{String.valueOf(id)});
    }

    /** Au démarrage du service : ce qui était « en cours » dans un processus disparu a échoué. */
    void failRunningDownloads(Set<Long> alive) {
        for (Download download : downloads()) {
            if (download.status == Download.RUNNING && !alive.contains(download.id)) {
                downloadEnd(download.id, Download.FAILED, null, null);
            }
        }
    }

    List<Download> downloads() {
        List<Download> list = new ArrayList<>();
        try (Cursor c = getReadableDatabase().rawQuery("SELECT id, url, nom, mime, total, recu, etat, uri, date FROM telechargements ORDER BY date DESC LIMIT 500", null)) {
            while (c.moveToNext()) {
                list.add(download(c));
            }
        }
        return list;
    }

    Download download(long id) {
        try (Cursor c = getReadableDatabase().rawQuery("SELECT id, url, nom, mime, total, recu, etat, uri, date FROM telechargements WHERE id = ?", new String[]{String.valueOf(id)})) {
            return c.moveToFirst() ? download(c) : null;
        }
    }

    private static Download download(Cursor c) {
        Download d = new Download();
        d.id = c.getLong(0);
        d.url = c.getString(1);
        d.name = c.getString(2);
        d.mime = c.getString(3);
        d.total = c.getLong(4);
        d.received = c.getLong(5);
        d.status = c.getInt(6);
        d.uri = c.getString(7);
        d.time = c.getLong(8);
        return d;
    }

    void deleteDownload(long id) {
        getWritableDatabase().delete("telechargements", "id = ?", new String[]{String.valueOf(id)});
    }

    void clearDownloads() {
        getWritableDatabase().delete("telechargements", "etat != ?", new String[]{String.valueOf(Download.RUNNING)});
    }

    // ------------------------------------------------------------------ autorisations des sites

    /** -1 : jamais demandé ; 0 : refusé ; 1 : autorisé. */
    int permission(String origin, String kind) {
        if (origin == null) {
            return -1;
        }
        try (Cursor c = getReadableDatabase().rawQuery("SELECT accord FROM autorisations WHERE origine = ? AND nature = ?", new String[]{origin, kind})) {
            return c.moveToFirst() ? c.getInt(0) : -1;
        }
    }

    void setPermission(String origin, String kind, int allow) {
        if (origin == null) {
            return;
        }
        if (allow < 0) {
            getWritableDatabase().delete("autorisations", "origine = ? AND nature = ?", new String[]{origin, kind});
            return;
        }
        ContentValues values = new ContentValues();
        values.put("origine", origin);
        values.put("nature", kind);
        values.put("accord", allow);
        getWritableDatabase().insertWithOnConflict("autorisations", null, values, SQLiteDatabase.CONFLICT_REPLACE);
    }

    void clearPermissions() {
        getWritableDatabase().delete("autorisations", null, null);
    }
}
