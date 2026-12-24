package cd.congo.search;

import android.text.Editable;
import android.text.InputType;
import android.text.TextWatcher;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.inputmethod.EditorInfo;
import android.widget.AbsListView;
import android.widget.BaseAdapter;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.Date;
import java.util.List;
import java.util.Locale;

/** Les trois listes du navigateur : favoris, historique, téléchargements. */
final class ListPanels {
    private ListPanels() {}

    interface TextChanged {
        void onText(String text);
    }

    /** Champ de recherche posé en haut d'une liste. */
    static View searchField(MainActivity a, String hint, TextChanged listener) {
        Ui ui = a.ui;
        LinearLayout field = Ui.row(a);
        field.setBackground(Ui.round(ui.field, 22));
        field.setPadding(Ui.dp(14), 0, Ui.dp(14), 0);
        field.addView(ui.icon(a, R.drawable.ic_search, ui.text2), Ui.lpm(Ui.dp(20), Ui.dp(20), 0, 0, Ui.dp(10), 0));
        EditText edit = new EditText(a);
        edit.setBackground(null);
        edit.setPadding(0, 0, 0, 0);
        edit.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
        edit.setTextColor(ui.text);
        edit.setHintTextColor(ui.text3);
        edit.setHint(hint);
        edit.setSingleLine(true);
        edit.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        edit.setImeOptions(EditorInfo.IME_ACTION_SEARCH | EditorInfo.IME_FLAG_NO_EXTRACT_UI);
        edit.setOnEditorActionListener((view, action, event) -> {
            a.hideKeyboard(edit);
            return true;
        });
        edit.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence text, int start, int count, int after) {
            }

            @Override
            public void onTextChanged(CharSequence text, int start, int before, int count) {
            }

            @Override
            public void afterTextChanged(Editable text) {
                listener.onText(text.toString());
            }
        });
        field.addView(edit, Ui.lp(0, Ui.dp(44), 1));
        FrameLayout wrap = new FrameLayout(a);
        wrap.setPadding(Ui.dp(12), Ui.dp(10), Ui.dp(12), Ui.dp(6));
        wrap.addView(field, Ui.fp(Ui.MATCH, Ui.dp(44)));
        return wrap;
    }

    static View empty(MainActivity a, int icon, String title, String text) {
        Ui ui = a.ui;
        LinearLayout box = Ui.column(a);
        box.setGravity(Gravity.CENTER);
        box.setPadding(Ui.dp(36), Ui.dp(48), Ui.dp(36), Ui.dp(48));
        box.addView(ui.icon(a, icon, ui.text3), Ui.lp(Ui.dp(44), Ui.dp(44)));
        TextView head = ui.labelBold(a, title, 17, ui.text);
        head.setGravity(Gravity.CENTER);
        box.addView(head, Ui.lpm(Ui.MATCH, Ui.WRAP, 0, Ui.dp(16), 0, 0));
        TextView body = ui.label(a, text, 14, ui.text2);
        body.setGravity(Gravity.CENTER);
        body.setLineSpacing(Ui.dp(3), 1f);
        box.addView(body, Ui.lpm(Ui.MATCH, Ui.WRAP, 0, Ui.dp(8), 0, 0));
        return box;
    }

    /** Ligne d'une page : icône du site, titre, adresse, bouton « Plus ». */
    static LinearLayout pageRow(MainActivity a, String title, String detail, String url, Runnable more) {
        Ui ui = a.ui;
        ImageView dots = more == null ? null : ui.iconButton(a, R.drawable.ic_menu, "Plus d'actions pour " + title, ui.text2, more);
        LinearLayout row = Sheet.row(a, ui, 0, 0, title, detail, dots);
        row.setPadding(Ui.dp(20), Ui.dp(6), Ui.dp(4), Ui.dp(6));
        if (dots != null) {
            dots.getLayoutParams().width = Ui.dp(48);
            dots.getLayoutParams().height = Ui.dp(48);
        }
        ImageView icon = new ImageView(a);
        icon.setImageDrawable(Favicons.drawable(a, Urls.host(url)));
        row.addView(icon, 0, Ui.lpm(Ui.dp(24), Ui.dp(24), 0, 0, Ui.dp(18), 0));
        return row;
    }

    // ------------------------------------------------------------------ favoris

    static final class BookmarksPanel extends Panel {
        private final LinearLayout list;
        private String filter = "";

        BookmarksPanel(MainActivity activity) {
            super(activity, "Favoris");
            LinearLayout layout = Ui.column(a);
            layout.addView(searchField(a, "Rechercher dans les favoris", text -> {
                filter = text;
                refresh();
            }), Ui.lp(Ui.MATCH, Ui.WRAP));
            ScrollView scroll = new ScrollView(a);
            scroll.setFillViewport(true);
            list = Ui.column(a);
            list.setPadding(0, Ui.dp(4), 0, Ui.dp(16));
            scroll.addView(list, new FrameLayout.LayoutParams(Ui.MATCH, Ui.WRAP));
            layout.addView(scroll, Ui.lp(Ui.MATCH, 0, 1));
            body.addView(layout, Ui.fp(Ui.MATCH, Ui.MATCH));
            refresh();
        }

        @Override
        void refresh() {
            list.removeAllViews();
            List<Store.Page> pages = a.store.bookmarks(filter);
            if (pages.isEmpty()) {
                list.addView(filter.trim().isEmpty()
                        ? empty(a, R.drawable.ic_star, "Aucun favori", "Pour garder une page sous la main, ouvrez le menu puis touchez « Ajouter aux favoris ».")
                        : empty(a, R.drawable.ic_search, "Aucun résultat", "Aucun favori ne correspond à « " + filter.trim() + " »."), Ui.lp(Ui.MATCH, Ui.WRAP));
                return;
            }
            for (Store.Page page : pages) {
                LinearLayout row = pageRow(a, page.title.isEmpty() ? Urls.display(page.url) : page.title, Urls.display(page.url), page.url, () -> actions(page));
                row.setOnClickListener(v -> a.open(page.url));
                row.setOnLongClickListener(v -> {
                    actions(page);
                    return true;
                });
                list.addView(row, Ui.lp(Ui.MATCH, Ui.WRAP));
            }
        }

        private void actions(Store.Page page) {
            Sheet sheet = new Sheet(a);
            sheet.title(page.title.isEmpty() ? Urls.display(page.url) : page.title);
            sheet.item(R.drawable.ic_open_new, "Ouvrir dans un nouvel onglet", () -> {
                a.closeOverlays();
                a.openInNewTab(page.url, null, true);
            });
            if (!a.privateMode) {
                sheet.item(R.drawable.ic_private, "Ouvrir en navigation privée", () -> a.switchMode(true, page.url));
            }
            sheet.item(R.drawable.ic_edit, "Modifier", () -> edit(page));
            sheet.item(R.drawable.ic_copy, "Copier le lien", () -> a.copy(page.url, "Lien copié"));
            sheet.item(R.drawable.ic_share, "Partager", () -> a.share(page.url, page.title));
            sheet.item(R.drawable.ic_trash, "Supprimer le favori", () -> {
                a.store.removeBookmark(page.url);
                refresh();
            });
            sheet.show();
        }

        private void edit(Store.Page page) {
            Sheet sheet = new Sheet(a);
            sheet.title("Modifier le favori");
            EditText name = a.menus.input("Nom", page.title, false);
            EditText address = a.menus.input("Adresse", page.url, false);
            address.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
            sheet.content.addView(name, Ui.lpm(Ui.MATCH, Ui.dp(50), Ui.dp(22), Ui.dp(8), Ui.dp(22), Ui.dp(6)));
            sheet.content.addView(address, Ui.lpm(Ui.MATCH, Ui.dp(50), Ui.dp(22), Ui.dp(4), Ui.dp(22), Ui.dp(6)));
            sheet.buttons("Annuler", null, "Enregistrer", () -> {
                String url = address.getText().toString().trim();
                if (!Urls.isHttp(url)) {
                    Toast.makeText(a, "L'adresse doit commencer par http:// ou https://", Toast.LENGTH_LONG).show();
                    return;
                }
                if (!a.store.updateBookmark(page.id, name.getText().toString().trim(), url)) {
                    Toast.makeText(a, "Un autre favori porte déjà cette adresse.", Toast.LENGTH_LONG).show();
                }
                refresh();
            });
            sheet.show();
            a.showKeyboard(name);
        }
    }

    // ------------------------------------------------------------------ historique

    static final class HistoryPanel extends Panel {
        private static final int PAGE = 150;
        private final List<Object> rows = new ArrayList<>();
        private final BaseAdapter adapter;
        private final ListView listView;
        private final FrameLayout emptyHolder;
        private String filter = "";
        private int loaded;
        private boolean complete;
        private String lastDay = "";

        HistoryPanel(MainActivity activity) {
            super(activity, "Historique");
            action(R.drawable.ic_trash, "Effacer les données de navigation", () -> SettingsPanel.clearDataSheet(a, this::refresh));
            LinearLayout layout = Ui.column(a);
            layout.addView(searchField(a, "Rechercher dans l'historique", text -> {
                filter = text;
                refresh();
            }), Ui.lp(Ui.MATCH, Ui.WRAP));
            FrameLayout holder = new FrameLayout(a);
            listView = new ListView(a);
            listView.setDivider(null);
            listView.setSelector(new android.graphics.drawable.ColorDrawable(0));
            listView.setPadding(0, Ui.dp(2), 0, Ui.dp(16));
            listView.setClipToPadding(false);
            adapter = new BaseAdapter() {
                @Override
                public int getCount() {
                    return rows.size();
                }

                @Override
                public Object getItem(int position) {
                    return rows.get(position);
                }

                @Override
                public long getItemId(int position) {
                    return position;
                }

                @Override
                public int getViewTypeCount() {
                    return 2;
                }

                @Override
                public int getItemViewType(int position) {
                    return rows.get(position) instanceof String ? 0 : 1;
                }

                @Override
                public boolean areAllItemsEnabled() {
                    return false;
                }

                @Override
                public boolean isEnabled(int position) {
                    return false;  // chaque ligne gère elle-même ses touches
                }

                @Override
                public View getView(int position, View recycled, ViewGroup parent) {
                    Object item = rows.get(position);
                    if (item instanceof String) {
                        TextView day = ui.labelBold(a, (String) item, 13, ui.text2);
                        day.setPadding(Ui.dp(20), Ui.dp(18), Ui.dp(20), Ui.dp(6));
                        return day;
                    }
                    Store.Page page = (Store.Page) item;
                    String time = new SimpleDateFormat("HH:mm", Locale.FRANCE).format(new Date(page.time));
                    LinearLayout row = pageRow(a, page.title.isEmpty() ? Urls.display(page.url) : page.title, time + " · " + Urls.display(page.url), page.url, () -> actions(page));
                    row.setOnClickListener(v -> a.open(page.url));
                    row.setOnLongClickListener(v -> {
                        actions(page);
                        return true;
                    });
                    return row;
                }
            };
            listView.setAdapter(adapter);
            listView.setOnScrollListener(new AbsListView.OnScrollListener() {
                @Override
                public void onScrollStateChanged(AbsListView view, int state) {
                    if (state != SCROLL_STATE_IDLE) {
                        a.hideKeyboard(view);
                    }
                }

                @Override
                public void onScroll(AbsListView view, int first, int visible, int total) {
                    if (!complete && total > 0 && first + visible >= total - 20) {
                        loadMore();
                    }
                }
            });
            holder.addView(listView, Ui.fp(Ui.MATCH, Ui.MATCH));
            emptyHolder = new FrameLayout(a);
            holder.addView(emptyHolder, Ui.fp(Ui.MATCH, Ui.WRAP));
            layout.addView(holder, Ui.lp(Ui.MATCH, 0, 1));
            body.addView(layout, Ui.fp(Ui.MATCH, Ui.MATCH));
            refresh();
        }

        @Override
        void refresh() {
            rows.clear();
            loaded = 0;
            complete = false;
            lastDay = "";
            loadMore();
            emptyHolder.removeAllViews();
            if (rows.isEmpty()) {
                emptyHolder.addView(filter.trim().isEmpty()
                        ? empty(a, R.drawable.ic_history, "Historique vide", "Les pages que vous visitez apparaîtront ici. La navigation privée n'y laisse rien.")
                        : empty(a, R.drawable.ic_search, "Aucun résultat", "Aucune page visitée ne correspond à « " + filter.trim() + " »."));
            }
        }

        private void loadMore() {
            List<Store.Page> pages = a.store.history(filter, PAGE, loaded);
            loaded += pages.size();
            complete = pages.size() < PAGE;
            for (Store.Page page : pages) {
                String day = day(page.time);
                if (!day.equals(lastDay)) {
                    lastDay = day;
                    rows.add(day);
                }
                rows.add(page);
            }
            adapter.notifyDataSetChanged();
        }

        private static String day(long time) {
            Calendar then = Calendar.getInstance();
            then.setTimeInMillis(time);
            Calendar now = Calendar.getInstance();
            if (then.get(Calendar.YEAR) == now.get(Calendar.YEAR) && then.get(Calendar.DAY_OF_YEAR) == now.get(Calendar.DAY_OF_YEAR)) {
                return "Aujourd'hui";
            }
            now.add(Calendar.DAY_OF_YEAR, -1);
            if (then.get(Calendar.YEAR) == now.get(Calendar.YEAR) && then.get(Calendar.DAY_OF_YEAR) == now.get(Calendar.DAY_OF_YEAR)) {
                return "Hier";
            }
            boolean sameYear = then.get(Calendar.YEAR) == Calendar.getInstance().get(Calendar.YEAR);
            String text = new SimpleDateFormat(sameYear ? "EEEE d MMMM" : "EEEE d MMMM yyyy", Locale.FRANCE).format(new Date(time));
            return text.substring(0, 1).toUpperCase(Locale.FRANCE) + text.substring(1);
        }

        private void actions(Store.Page page) {
            Sheet sheet = new Sheet(a);
            sheet.title(page.title.isEmpty() ? Urls.display(page.url) : page.title);
            sheet.item(R.drawable.ic_open_new, "Ouvrir dans un nouvel onglet", () -> {
                a.closeOverlays();
                a.openInNewTab(page.url, null, true);
            });
            if (!a.privateMode) {
                sheet.item(R.drawable.ic_private, "Ouvrir en navigation privée", () -> a.switchMode(true, page.url));
            }
            sheet.item(R.drawable.ic_copy, "Copier le lien", () -> a.copy(page.url, "Lien copié"));
            sheet.item(R.drawable.ic_share, "Partager", () -> a.share(page.url, page.title));
            sheet.item(R.drawable.ic_trash, "Supprimer de l'historique", () -> {
                a.store.deleteVisit(page.id);
                int position = listView.getFirstVisiblePosition();
                refresh();
                listView.setSelection(Math.min(position, Math.max(0, rows.size() - 1)));
            });
            sheet.show();
        }
    }

    // ------------------------------------------------------------------ téléchargements

    static final class DownloadsPanel extends Panel {
        private final LinearLayout list;
        private String signature = "";
        private final Runnable poll = new Runnable() {
            @Override
            public void run() {
                if (attached) {
                    refresh();
                    a.handler.postDelayed(this, 700);
                }
            }
        };

        DownloadsPanel(MainActivity activity) {
            super(activity, "Téléchargements");
            action(R.drawable.ic_trash, "Vider la liste", () -> a.menus.confirm("Vider la liste des téléchargements ?",
                    "Les fichiers déjà téléchargés restent sur le téléphone.", "Vider", () -> {
                        a.store.clearDownloads();
                        refresh();
                    }, null));
            ScrollView scroll = new ScrollView(a);
            scroll.setFillViewport(true);
            list = Ui.column(a);
            list.setPadding(0, Ui.dp(8), 0, Ui.dp(16));
            scroll.addView(list, new FrameLayout.LayoutParams(Ui.MATCH, Ui.WRAP));
            body.addView(scroll, Ui.fp(Ui.MATCH, Ui.MATCH));
            refresh();
        }

        @Override
        void animateIn() {
            super.animateIn();
            a.handler.postDelayed(poll, 700);
        }

        @Override
        void refresh() {
            List<Store.Download> downloads = a.store.downloads();
            StringBuilder now = new StringBuilder();
            for (Store.Download d : downloads) {
                now.append(d.id).append(':').append(d.status).append(':').append(d.received).append(':').append(d.total).append(':').append(d.name).append('\n');
            }
            if (now.toString().equals(signature) && list.getChildCount() > 0) {
                return;
            }
            signature = now.toString();
            list.removeAllViews();
            if (downloads.isEmpty()) {
                list.addView(empty(a, R.drawable.ic_download, "Aucun téléchargement", "Les fichiers que vous téléchargez apparaissent ici et dans le dossier « Téléchargements » du téléphone."), Ui.lp(Ui.MATCH, Ui.WRAP));
                return;
            }
            for (Store.Download download : downloads) {
                list.addView(row(download), Ui.lp(Ui.MATCH, Ui.WRAP));
            }
        }

        private View row(Store.Download d) {
            String detail;
            int tint = ui.text2;
            int icon = R.drawable.ic_file;
            String source = d.url == null || d.url.isEmpty() ? "" : " · " + Urls.site(Urls.host(d.url));
            if (d.status == Store.Download.RUNNING) {
                detail = d.total > 0
                        ? Downloads.size(d.received) + " sur " + Downloads.size(d.total) + " · " + (int) (d.received * 100 / d.total) + " %"
                        : (d.received > 0 ? Downloads.size(d.received) + " reçus" : "Connexion…");
                icon = R.drawable.ic_download;
                tint = ui.accent;
            } else if (d.status == Store.Download.DONE) {
                detail = Downloads.size(d.total > 0 ? d.total : d.received) + source;
            } else if (d.status == Store.Download.CANCELLED) {
                detail = "Annulé" + source;
                tint = ui.text3;
            } else {
                detail = "Échec du téléchargement" + source;
                icon = R.drawable.ic_alert;
                tint = ui.danger;
            }
            ImageView dots = ui.iconButton(a, R.drawable.ic_menu, "Plus d'actions pour " + d.name, ui.text2, () -> actions(d));
            LinearLayout row = Sheet.row(a, ui, icon, tint, d.name, detail, dots);
            row.setPadding(Ui.dp(20), Ui.dp(6), Ui.dp(4), Ui.dp(6));
            dots.getLayoutParams().width = Ui.dp(48);
            dots.getLayoutParams().height = Ui.dp(48);
            row.setOnClickListener(v -> {
                if (d.status == Store.Download.DONE) {
                    Downloads.open(a, d);
                } else {
                    actions(d);
                }
            });
            if (d.status != Store.Download.RUNNING) {
                return row;
            }
            LinearLayout box = Ui.column(a);
            box.addView(row, Ui.lp(Ui.MATCH, Ui.WRAP));
            ProgressBar bar = new ProgressBar(a, null, android.R.attr.progressBarStyleHorizontal);
            bar.setProgressTintList(Menus.tint(ui.accent));
            bar.setIndeterminateTintList(Menus.tint(ui.accent));
            bar.setMax(1000);
            if (d.total > 0) {
                bar.setProgress((int) (d.received * 1000 / d.total));
            } else {
                bar.setIndeterminate(true);
            }
            box.addView(bar, Ui.lpm(Ui.MATCH, Ui.dp(4), Ui.dp(62), 0, Ui.dp(20), Ui.dp(8)));
            return box;
        }

        private void actions(Store.Download d) {
            Sheet sheet = new Sheet(a);
            sheet.title(d.name);
            if (d.status == Store.Download.DONE) {
                sheet.item(R.drawable.ic_open_new, "Ouvrir", () -> Downloads.open(a, d));
            }
            if (d.status == Store.Download.RUNNING) {
                sheet.item(R.drawable.ic_close, "Annuler le téléchargement", () -> Downloads.cancel(a, d.id));
            }
            if ((d.status == Store.Download.FAILED || d.status == Store.Download.CANCELLED) && Urls.isHttp(d.url)) {
                sheet.item(R.drawable.ic_reload, "Réessayer", () -> {
                    a.store.deleteDownload(d.id);
                    a.download(d.url, null, null, d.mime, -1, null);
                });
            }
            if (Urls.isHttp(d.url)) {
                sheet.item(R.drawable.ic_copy, "Copier l'adresse du fichier", () -> a.copy(d.url, "Adresse copiée"));
            }
            if (d.status != Store.Download.RUNNING) {
                sheet.item(R.drawable.ic_close, "Retirer de la liste", "Le fichier reste sur le téléphone", () -> {
                    a.store.deleteDownload(d.id);
                    refresh();
                });
            }
            if (d.status == Store.Download.DONE) {
                sheet.item(R.drawable.ic_trash, "Supprimer le fichier", () -> {
                    Downloads.deleteFile(a, d);
                    a.store.deleteDownload(d.id);
                    refresh();
                });
            }
            sheet.show();
        }
    }
}
