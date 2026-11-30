/* Playlists: the editor, New, Delete and More, the hold menu's Add to Playlist picker and Playlist
 * View's covers. */
#include "ui/core/navigation.h"
#include "playlist_art.h"

/* Entry IDs are stock's order. Keep our records separate from browsing and the live queue. */
static struct {
    widget_t *page, *view;
    void *songs, *picker;
    widget_t *edit;
    void **match;
    int dest, mode, selected, pending, nmatch;
    unsigned key, timer, gen; /* gen: library_gen when picker was read */
    char name[128], query[128];
} ple __attribute__((section(".scratch")));

/* One private selection for demo's lifetime, so a covered stock picker keeps its batch intact. */
static void *ple_add_select __attribute__((section(".scratch")));
struct ple_check {
    void *a, *b;
    int seen;
};
static int ple_checked(void *ctx, int n, char **v, char **names) {
    struct ple_check *c = ctx;
    if (n != 4 || !v[0] || !v[1]) return 1;
    int id = atoi(v[0]);
    void *r = id == I(c->a, REC_ID) ? c->a : c->b;
    if (!r || id != I(r, REC_ID) || tk_strcmp(v[1], P(r, REC_PATH)) ||
        (v[2] ? atoi(v[2]) : 0) != I(r, REC_CUE_START) ||
        (v[3] ? atoi(v[3]) : 0) != I(r, REC_CUE_END))
        return 1;
    c->seen++;
    return 0;
}
/* One song into playlist dest through stock's add (batch_add_file, 0x4ff344), as class cls: in a
 * list of its own, since stock rewrites the added record's ID and cd_num, under ple_add_select.
 * 0 with no memory for the list. Stock's insert fails without a word. */
static int pl_add_one(int cls, void *r, int dest) {
    void *one = _create_deque("stSongInfo");
    if (!one) return 0;
    deque_init(one);
    _deque_push_back(one, r);
    if (!ple_add_select && (ple_add_select = _create_vector("int"))) {
        vector_init(ple_add_select);
        _vector_push_back(ple_add_select, 1);
    }
    if (ple_add_select) batch_add_file(cls, 0xf00b, one, ple_add_select, dest);
    deque_destroy(one);
    return 1;
}
static int ple_changed(void *ctx, int n, char **v, char **names) {
    return n != 1 || !v[0] || atoi(v[0]) != 1;
}
static int ple_number(void *ctx, int n, char **v, char **names) {
    if (n != 1 || !v[0]) return 1;
    *(int *)ctx = atoi(v[0]);
    return 0;
}

/* Stock's shared connection, opened lazily and again after any error (0x5c8d30's jalr
 * sqlite3_open, tools/build.py), and ours (pl_db): the same wait, so Import, Add to Playlist and
 * Rename don't fail (stock's writers drop songs silently) while the art worker reads.
 * ponytail: a stock write that meets Home's or the update dialog's count (a read of the whole
 * songtable) now holds the UI up to 500 ms per statement before it fails as before; a shorter
 * timeout is the knob if that shows. */
int stock_db_open(const char *path, void **db) {
    int bad = sqlite3_open(path, db);
    if (!bad) sqlite3_exec(*db, "PRAGMA busy_timeout=500", 0, 0, 0);
    return bad;
}
/* The library database on a connection of the caller's, with its pragmas run (one exec); nonzero
 * when it won't open or a pragma fails. */
int lib_db_open(void **db, const char *pragmas) {
    return sqlite3_open("/mnt/data/database.db", db) || sqlite3_exec(*db, pragmas, 0, 0, 0);
}
/* The database for a write that waits out a reader, playlist_art.c's worker reading the table,
 * instead of failing with SQLITE_BUSY; nonzero when it won't open. */
static int pl_db(void **db) { return stock_db_open("/mnt/data/database.db", db); }

/* Revalidate under the write lock; the temporary ID is above every occupied ID. */
static int ple_mutate(int dest, void *a, void *b) {
    void *db = 0;
    int ok = 0, temp = 0;
    char sql[512];
    struct ple_check check = { a, b, 0 };
    if (dest < 0 || dest >= 100 || !a || I(a, REC_ID) <= 100 ||
        (b && (I(b, REC_ID) <= 100 || I(a, REC_ID) == I(b, REC_ID))))
        return 0;
    if (pl_db(&db)) goto done;
    if (sqlite3_exec(db, "begin immediate", 0, 0, 0)) goto done;
    tk_snprintf(sql, sizeof sql,
                "select id,fileurl,time,time_end from playlist where cd_num=%d and id in (%d,%d)",
                dest, I(a, REC_ID), b ? I(b, REC_ID) : I(a, REC_ID));
    if (sqlite3_exec(db, sql, ple_checked, &check, 0) || check.seen != (b ? 2 : 1)) goto rollback;
    if (b) {
        /* No HAVING: the firmware's SQLite (3.19.3) refuses one without GROUP BY. The top id gives
         * NULL, which ple_number refuses. */
        if (sqlite3_exec(db,
                         "select case when ifnull(max(id),100)<2147483647 "
                         "then max(100,ifnull(max(id),100))+1 end from playlist",
                         ple_number, &temp, 0) ||
            temp <= 100)
            goto rollback;
        tk_snprintf(sql, sizeof sql,
                    "update playlist set id=%d where cd_num=%d and id=%d;select changes();"
                    "update playlist set id=%d where cd_num=%d and id=%d;select changes();"
                    "update playlist set id=%d where cd_num=%d and id=%d;select changes()",
                    temp, dest, I(a, REC_ID), I(a, REC_ID), dest, I(b, REC_ID), I(b, REC_ID), dest,
                    temp);
    } else
        tk_snprintf(sql, sizeof sql,
                    "delete from playlist where cd_num=%d and id=%d;select changes()", dest,
                    I(a, REC_ID));
    if (sqlite3_exec(db, sql, ple_changed, 0, 0) || sqlite3_exec(db, "commit", 0, 0, 0))
        goto rollback;
    ok = 1;
    goto done;
rollback:
    sqlite3_exec(db, "rollback", 0, 0, 0);
done:
    if (db) sqlite3_close(db);
    return ok;
}

/* The stored order (stock V1.36's Time added, V1.32's only one), not getMusicByPlayList's: a move
 * swaps two neighbours' ids, which means nothing in a list sorted by name. */
static int ple_query(void *ctx) { return sort_playlist_addtime(ple.dest); }
/* The editor shows the playlist's songs in that order (mode 0), not the A to Z Add Songs picker. */
int ple_listing(void) { return ple.page && !ple.mode; }
static void ple_reload(void) {
    int n;
    void *songs = staged(ple_query, 0, &n);
    if (ple.songs) deque_destroy(ple.songs);
    ple.songs = songs;
    int size = (int)deque_size(songs);
    if (ple.selected >= size) ple.selected = size ? size - 1 : 0;
}
/* The Add Songs picker's Search row filters by title, artist or album, ASCII case-insensitively.
 * ple.match holds the matching records only; the picker keeps every song, so clearing the query
 * restores the list without re-staging it. */
static int ple_has(const char *text, const char *query) { return text && strcasestr(text, query); }
static void ple_filter(void) {
    free(ple.match);
    ple.match = 0;
    ple.nmatch = 0;
    int n = ple.picker ? (int)deque_size(ple.picker) : 0;
    if (!n || !(ple.match = calloc((unsigned)n, sizeof *ple.match))) return;
    for (int i = 0; i < n; ++i) {
        void *r = deque_at(ple.picker, (unsigned)i);
        char name[512];
        const char *fields[] = { track_name(name, sizeof name, r), P(r, REC_ARTIST),
                                 P(r, REC_ALBUM) };
        for (unsigned f = 0; f < sizeof fields / sizeof *fields; ++f)
            if (ple_has(fields[f], ple.query)) {
                ple.match[ple.nmatch++] = r;
                break;
            }
    }
}
/* Stock's "select" check at the row's end, as the Shuffle and Repeat menus; the caption stops short
 * of it. */
static widget_t *ple_tick(widget_t *item) {
    widget_t *label = item ? widget_get_child(item, 0) : 0;
    if (!label) return 0;
    widget_move_resize(label, I(label, W_X), I(label, W_Y), 330 - I(label, W_X), I(label, W_H));
    widget_t *tick = image_create(item, 340, 0, 24, I(item, W_H));
    image_base_set_image(tick, "select");
    return tick;
}
static void ple_show(void);
static int ple_closed(void *ctx, event_t *event) {
    if (ple.timer) timer_remove(ple.timer);
    if (ple.songs) deque_destroy(ple.songs);
    if (ple.picker) deque_destroy(ple.picker);
    free(ple.match);
    unsigned key = ple.key; /* swallow the release even if the page closed during the press */
    memset(&ple, 0, sizeof ple);
    ple.key = key;
    return 0;
}
static void ple_move(int at, int dir) {
    int n = (int)deque_size(ple.songs), next = at + dir;
    if (at < 0 || at >= n || next < 0 || next >= n) return;
    if (ple_mutate(ple.dest, deque_at(ple.songs, (unsigned)at),
                   deque_at(ple.songs, (unsigned)next))) {
        ple.selected = next;
        ple_reload();
        ple_show();
    } else
        toast(tr("Could not save playlist"));
}
/* phase: press, release, or native delivery/long press. A repeat never moves twice. */
int ple_key(unsigned key, int phase) {
    if (key != KEY_BACK_BTN && key != KEY_FWD_BTN) return 0;
    unsigned bit = key == KEY_FWD_BTN ? 2 : 1;
    int live = ple.page && window_manager_get_top_window(window_manager()) == ple.page;
    if (!ple.page && !(ple.key & bit)) return 0;
    if (phase == 1 && !(ple.key & bit)) {
        ple.key |= bit;
        if (live && !ple.mode && !ple.timer && usable())
            ple_move(widget_get_prop_int(ple.view, SEL, ple.selected + 2) - 2,
                     key == KEY_FWD_BTN ? 1 : -1);
    }
    if (phase == 2) ple.key &= ~bit;
    return 1;
}
static int ple_run(const void *unused);
static int ple_back(void *ctx, event_t *event) {
    if (I(event, EVENT_KEY) != KEY_RETURN) return 0;
    /* The search box's text is applied by the next loop pass, never under its own key event. */
    if (ple.mode == 4) {
        if (!ple.timer) ple.timer = timer_add(ple_run, 0, 0);
        return STOP;
    }
    stop_timer(&ple.timer);
    if (ple.mode) {
        ple.mode = 0;
        ple_reload();
        ple_show();
    } else
        navigator_back();
    return STOP;
}

/* Rebuilds and closes run after click delivery, as the queue menu does. */
static int ple_run(const void *unused) {
    ple.timer = 0;
    if (!ple.page) return 0;
    int action = ple.pending, mode = ple.mode;
    if (!mode) {
        if (action == 1) {
            navigator_back();
            return 0;
        }
        if (!action) {
            /* A later Add Songs in this edit reuses the picker: the whole-library read and name
             * sort run again only when songtable changed since. The generation is taken before the
             * read, so one a scan moves meanwhile is never current (as cf.albums_gen), and a failed
             * read is retried. */
            unsigned gen = library_gen;
            if (!ple.picker || ple.gen != gen) {
                int n;
                if (ple.picker) deque_destroy(ple.picker);
                ple.picker = staged_music(all_songs, (void *)1, &n);
                ple.gen = n < 0 ? ~gen : gen;
            }
            ple_filter();
            ple.mode = 1;
        } else {
            ple.selected = action - 2;
            ple.mode = 2;
        }
    } else if (mode == 1) {
        if (!action)
            ple.mode = 4;
        else if ((unsigned)(action - 1) >= (unsigned)ple.nmatch)
            return 0;
        else {
            void *r = ple.match[action - 1];
            if (checkPlayListExist(r, ple.dest))
                toast(tr("Already in playlist"));
            else {
                int before = (int)deque_size(ple.songs);
                if (!pl_add_one(0xf001, r, ple.dest)) {
                    toast(tr("Could not save playlist"));
                    return 0;
                }
                ple_reload();
                int added = (int)deque_size(ple.songs) > before;
                if (added) ple_tick(widget_get_child(ple.view, (unsigned)action));
                toast(added ? tr("Added to Playlist") : tr("Could not save playlist"));
            }
            return 0; /* picker stays on its selected song */
        }
    } else if (mode == 4) {
        if (!ple.edit || widget_get_text_utf8(ple.edit, ple.query, sizeof ple.query))
            ple.query[0] = 0;
        ple.mode = 1;
        ple_filter();
    } else if (mode == 2) {
        if (action == 2)
            ple.mode = 3;
        else {
            ple.mode = 0;
            ple_move(ple.selected, action ? 1 : -1);
        }
    } else {
        if (!action && (unsigned)ple.selected < deque_size(ple.songs)) {
            if (ple_mutate(ple.dest, deque_at(ple.songs, (unsigned)ple.selected), 0))
                ple_reload();
            else
                toast(tr("Could not save playlist"));
        }
        ple.mode = 0;
    }
    ple_show();
    return 0;
}
static int ple_pick(void *ctx, event_t *event) {
    if (!ple.timer) {
        ple.pending = (int)(long)ctx;
        ple.timer = timer_add(ple_run, 0, 0);
    }
    return 0;
}
/* ponytail: Add Songs builds every row it lists at once, a list_item and an hscroll_label each, so
 * it lists the first PLE_ROWS matches, under ringnav's MAX_ENTRIES (512) as Photos' and Up Next's
 * 500, then a row that opens Search for the rest. A table_client page would list every song.
 * An edit's first Add Songs, and the first after library_gen moves, still reads and name-sorts the
 * whole library on the UI thread, and the list is held until the editor closes. */
#define PLE_ROWS 500
/* That row opens the Search box, as row 0 does; picked by its own index, as a song's row is, it
 * would add the first match not listed. */
static int ple_more(void *ctx, event_t *event) { return ple_pick(0, event); }
/* The T9 box over the title, as a list's pull-down: page children go so the keyboard has
 * room. Its widget is named search_edit, so navigation.c's search_key closes the keyboard before
 * Return can destroy the edit under it. */
static int ple_searched(void *ctx, event_t *event) {
    widget_set_focused(ple.edit, 0);
    input_method_request(input_method(), 0); /* Detach the keyboard before rebuilding its owner. */
    if (!ple.timer) ple.timer = timer_add(ple_run, 0, 0);
    return 0;
}
static void ple_search_show(void) {
    widget_destroy_children(ple.page);
    ple.view = 0;
    ple.edit = edit_create(ple.page, "text", 2, 26);
    widget_set_name(ple.edit, "search_edit");
    widget_set_prop_str(ple.edit, "tips", tr("Search songs"));
    if (*ple.query) widget_set_text_utf8(ple.edit, ple.query);
    widget_on(ple.edit, EVT_IM_ACTION, ple_searched, 0);
    widget_set_focused(ple.edit, 1);
}
static void ple_show(void) {
    int mode = ple.mode;
    if (mode == 4) {
        ple_search_show();
        return;
    }
    ple.edit = 0;
    int shown = ple.nmatch < PLE_ROWS ? ple.nmatch : PLE_ROWS, rest = ple.nmatch > shown;
    int n = mode == 0   ? (int)deque_size(ple.songs) + 2
            : mode == 1 ? (ple.nmatch ? shown + 1 + rest : 2)
            : mode == 2 ? 3
                        : 2;
    char title[256], name[512];
    tk_snprintf(title, sizeof title,
                mode == 0   ? tr("Editing: %s")
                : mode == 1 ? tr("Add Songs: %s")
                : mode == 2 ? tr("Song Actions: %s")
                            : tr("Remove song?: %s"),
                ple.name);
    /* a bar that holds captions has room for the task's name alone, and no first line for it */
    ple.view = page_list(ple.page, ple.page, 0, title, n, 48);
    static const char *const actions[] = { N_("Move Up"), N_("Move Down"),
                                           N_("Remove from Playlist") };
    if (mode == 1) {
        char search[192];
        tk_snprintf(search, sizeof search, tr("Search: %s"), ple.query);
        page_row_detail(ple.view, 0, *ple.query ? search : tr("Search"), 0, ple_pick);
        /* a tick on a song the playlist already holds: same path and CUE segment */
        unsigned mask = 0, *in = ple.nmatch ? rec_index(ple.songs, &mask) : 0;
        if (!ple.nmatch)
            page_row_detail(ple.view, 1, tr("No songs match"), 0, 0);
        else
            for (int i = 0; i < shown; i++) {
                widget_t *row = page_row_detail(
                    ple.view, i + 1, track_name(name, sizeof name, ple.match[i]), 0, ple_pick);
                if (in && rec_find(ple.songs, in, mask, ple.match[i])) ple_tick(row);
            }
        if (rest) page_row_detail(ple.view, shown + 1, tr("Search for more songs"), 0, ple_more);
        free(in);
    } else
        for (int i = 0; i < n; i++) {
            const char *caption =
                mode == 0 && i < 2 ? (i ? tr("Done") : tr("Add Songs"))
                : mode == 2        ? tr(actions[i])
                : mode == 3 ? (i ? tr("Cancel") : tr("Remove from Playlist"))
                            : track_name(name, sizeof name,
                                         deque_at(ple.songs, (unsigned)(i - (mode == 0 ? 2 : 0))));
            page_row_detail(ple.view, i, caption, 0, ple_pick);
        }
    /* the song the list was on; Remove song? on its Cancel, as every confirm opens */
    if (n)
        ringnav_select(ple.view,
                       mode == 0 ? ple.selected + 2 < n ? ple.selected + 2 : 0 : mode == 3, n);
}
static int ple_open(void *ctx, event_t *event) {
    if (ple.page) return 0;
    unsigned at = (unsigned)(long)ctx;
    void *lists = P(p_deque_playlist, 0);
    if (!lists || at >= deque_size(lists)) return 0;
    void *r = deque_at(lists, at);
    ple.dest = I(r, REC_DISC);
    if (ple.dest < 0 || ple.dest >= 100) return 0;
    tk_snprintf(ple.name, sizeof ple.name, "%s", P(r, REC_TITLE));
    ple.page = page_open("playlistedit_page", ple_closed, ple_back);
    if (ple.page) {
        ple_reload();
        ple_show();
    }
    return 0;
}
extern int stock_playlistsmore_trampoline(widget_t *, void *);
/* Stock's allocator assumes ID order; Library presents headers in name order. Allocate under
 * the database lock instead, and report a failed insert instead of pretending it succeeded. */
static int playlist_used(void *ctx, int n, char **v, char **names) {
    if (n != 1 || !v[0]) return 1;
    int id = atoi(v[0]);
    if (id >= 0 && id < 100) ((unsigned char *)ctx)[id] = 1;
    return 0;
}
int ringnav_playlist_create(void *list, const char *name) {
    void *db = 0;
    unsigned char used[100] = { 0 };
    char title[64], quoted[127], sql[512];
    int result = -1, id = 0;
    if (!list || pl_db(&db)) goto done;
    if (sqlite3_exec(db, "begin immediate", 0, 0, 0)) goto done;
    if (sqlite3_exec(db, "select id from playlist where id <= 100", playlist_used, used, 0))
        goto rollback;
    for (; id < 100 && used[id]; ++id) {}
    if (id == 100) goto rollback;
    if (name && *name)
        tk_snprintf(title, sizeof title, "%s", name);
    else
        tk_snprintf(title, sizeof title, "Playlist%d", id);
    unsigned j = 0;
    for (unsigned i = 0; title[i]; ++i) {
        quoted[j++] = title[i];
        if (title[i] == '\'') quoted[j++] = '\'';
    }
    quoted[j] = 0;
    int exists = 0;
    tk_snprintf(sql, sizeof sql, "select count(*) from playlist where id <= 100 and filename='%s'",
                quoted);
    /* As stock, the whole name: a cut one matching would make importPlayList file its songs
     * under -2. */
    if ((!name || strlen(name) < sizeof title) && sqlite3_exec(db, sql, ple_number, &exists, 0))
        goto rollback;
    if (exists) {
        result = -2;
        goto rollback;
    }
    tk_snprintf(sql, sizeof sql,
                "insert into playlist values (%d,'%s','','','','','%s','','',0,0,%d,0,0,0,0,0,0);"
                "select changes()",
                id, quoted, quoted, id);
    if (sqlite3_exec(db, sql, ple_changed, 0, 0) || sqlite3_exec(db, "commit", 0, 0, 0))
        goto rollback;
    result = id;
    goto done;
rollback:
    sqlite3_exec(db, "rollback", 0, 0, 0);
done:
    if (db) sqlite3_close(db);
    return result;
}

/* A confirm whose second cell says verb, dressed as the tray (a row action's: the prompt's own text
 * isn't read) or the page. A newline in text starts a second line: stock's
 * two-line prompt, kind 2, which reads that line at its context's 0x208. */
int confirm_over(const char *text, const char *verb, int tray) {
    struct {
        int kind, ms;
        char text[0x400];
    } prompt = { 1, 0, "" };
    unsigned cut = 0;
    while (text[cut] && text[cut] != '\n') ++cut;
    tk_snprintf(prompt.text, sizeof prompt.text, "%s", text);
    if (text[cut] && cut < 0x200) {
        prompt.kind = 2;
        prompt.text[cut] = 0;
        tk_snprintf(prompt.text + 0x200, 0x200, "%s", text + cut + 1);
    }
    st.confirm_verb = verb;
    st.confirm_tray = tray;
    int answer = navigator_to_with_context("dialog/confirminfo_dialog", &prompt);
    st.confirm_verb = (const char *)0;
    st.confirm_win = (void *)0;
    return answer;
}
/* The playlist of name (stock's whole name, as an import names it after its file) deleted, its
 * header and its songs, as Delete Playlist does: 1 when one was (the Tether link's commit of a
 * playlist's file removed, link_ui.c) */
int playlist_drop_named(const char *name) {
    char quoted[2 * 64 + 1], sql[512];
    unsigned j = 0;
    for (unsigned i = 0; name[i] && j + 2 < sizeof quoted; ++i) {
        quoted[j++] = name[i];
        if (name[i] == '\'') quoted[j++] = '\'';
    }
    quoted[j] = 0;
    void *db = 0;
    int changed = 0;
    if (pl_db(&db)) return 0;
    tk_snprintf(sql, sizeof sql,
                "delete from playlist where id>100 and cd_num in "
                "(select id from playlist where id<=100 and filename='%s');"
                "delete from playlist where id<=100 and filename='%s';select changes()",
                quoted, quoted);
    if (sqlite3_exec(db, "begin immediate", 0, 0, 0) ||
        sqlite3_exec(db, sql, ple_number, &changed, 0) || sqlite3_exec(db, "commit", 0, 0, 0)) {
        sqlite3_exec(db, "rollback", 0, 0, 0);
        changed = 0;
    }
    sqlite3_close(db);
    return changed > 0;
}
int ringnav_playlist_delete(widget_t *win, event_t *event) {
    void *list = P(p_deque_playlist, 0), *db = 0;
    int row = widget_get_prop_int(win, "_playlist", -1), ok = 0;
    if (!list || row < 0 || (unsigned)row >= deque_size(list)) return 0;
    int id = I(deque_at(list, (unsigned)row), REC_ID);
    if (id < 0 || id >= 100) return 0;
    if (confirm_over(tr("Delete Playlist?"), tr("Delete"), 1) != 10) return 0;
    char sql[256];
    if (pl_db(&db)) goto done;
    if (sqlite3_exec(db, "begin immediate", 0, 0, 0)) goto done;
    tk_snprintf(sql, sizeof sql,
                "delete from playlist where id=%d;select changes();"
                "delete from playlist where id>100 and cd_num=%d",
                id, id);
    if (sqlite3_exec(db, sql, ple_changed, 0, 0) || sqlite3_exec(db, "commit", 0, 0, 0)) {
        sqlite3_exec(db, "rollback", 0, 0, 0);
        goto done;
    }
    ok = 1;
done:
    if (db) sqlite3_close(db);
    if (ok) {
        g_delete_flag = 1;
        navigator_back();
    }
    toast(ok ? tr("Playlist deleted") : tr("Could not delete playlist"));
    return 0;
}

int ringnav_playlistsmore(widget_t *win, void *ctx) {
    int result = stock_playlistsmore_trampoline(win, ctx);
    if (win) {
        widget_set_prop_int(win, "_playlist", (int)ctx);
        /* Stock's row says Delete Song; this page deletes the whole playlist. Rename only this
         * label, as Now Playing's Delete Song still deletes the song. As its translation key, so a
         * re-translation keeps it (stock's tables lack the key, so it reads as given or as a
         * language pack's line for it). */
        widget_t *del = widget_lookup(win, "label_del", 1);
        if (del) widget_set_tr_text(del, N_("Delete Playlist"));
        /* A row like this page's stock Rename and Delete: a 375 px list_item, the set's pitch high
         * (SET0 72), holding a 335 px s_btn_listitem, its body high (68), its 52px icon at x 10 and
         * its 20px label at x 72. Edit Playlist follows the Delete row at the same spacing. */
        int h = geom(G_PITCH), inner = geom(G_BODY);
        widget_t *item = list_item_create(win, 0, 10 + 2 * h, 375, h);
        widget_use_style(item, "s_listitem_black");
        widget_t *button = button_create(item, 20, 0, 335, inner);
        widget_use_style(button, "s_btn_listitem");
        widget_on(button, EVT_CLICK, ple_open, ctx);
        widget_t *image = image_create(button, 10, 0, 52, inner);
        image_base_set_image(image, "rename");
        image_set_draw_type(image, IMAGE_DRAW_CENTER);
        widget_t *label = hscroll_label_create(button, 72, 0, 253, inner);
        widget_use_style(label, "s_scrlabel_white20l");
        set_hscroll_label_attribute(label);
        widget_set_text_utf8(label, tr("Edit Playlist"));
        /* A set without settings icons: none here either, the text at its column */
        widget_t *const rows[][2] = { { widget_lookup(win, "img_rename", 1),
                                        widget_lookup(win, "label_rename", 1) },
                                      { widget_lookup(win, "img_del", 1), del },
                                      { image, label } };
        for (unsigned i = 0; !geom_val(V_SET_ICON) && i < 3; ++i) {
            widget_t *c = rows[i][1];
            if (rows[i][0]) widget_set_visible(rows[i][0], 0, 0);
            if (!c) continue;
            /* the row's whole width, so its chevron is the theme's: on all but Delete */
            widget_t *row = P(c, W_PARENT), *row_item = row ? P(row, W_PARENT) : (void *)0;
            int x = geom_val(V_TEXT_X) - SET_STOCK_X;
            if (row_item) {
                widget_move_resize(row, 0, 0, 375, h);
                x = geom_val(V_TEXT_X);
                if (i != 1) widget_set_visible(image_create(row_item, 302, 0, 50, 0), 0, 0);
            }
            widget_move_resize(c, x, I(c, W_Y), I(c, W_W), I(c, W_H));
            theme_font(c, ROLE_TITLE, FONT_ROW);
        }
    }
    return result;
}

/* The row alone selected in the stock batch record, as player_addplayList (0x517d68) does. Never
 * an index outside the record just sized: stock's batch_set_selectitem (0x4ff0c8) writes there
 * unchecked, and a record of none has no storage (a write through NULL). A cover's hold names no
 * row, so its menu leaves qm_idx and qm_rows as they were: both 0 after boot. */
void qm_select(void) {
    batch_init_selectrecord((int)st.qm_rows);
    if (st.qm_idx < st.qm_rows) batch_set_selectitem((int)st.qm_idx);
}

/* Stock playlist rows use the queue in add mode 2. Guard their final dispatch as well. */
#define PLAYLIST_PICK ((int (*)(void *, event_t *))0x4b4840)
static void *pl_record(widget_t *button);
/* A row of songs' own (qm_own_songs, taken as the picker opened: qm_songs) into the picked
 * playlist, in qm_collect's order. The pick starts the add and writes nothing; pl_add_pass adds a
 * slice of the songs a pass of the UI's loop, each as the editor adds one (pl_add_one) as class
 * cls, so the loop paints, takes keys, runs stock's idle tick (0x51f958: a song that ends plays
 * the next) and feeds the watchdog between slices. pa is the add under way: its timer (0 none),
 * the next song, the first there was to add, the playlist's cd_num, the class and the playlist's
 * count before.
 * The pick is refused, with nothing written, for a row that is no playlist of the list (its index,
 * and a cd_num of 0-99: the table's rows above them are songs), a scan running (it writes on
 * stock's shared connection from its own thread), a count that can't be read, no song to add, or
 * no timer; one while an add is under way does nothing. A song is a record of type 8 whose file
 * is there: stock's add reads a folder file's tags without a look at the file (0x522e30) and
 * writes a NULL path as text (0x5da894).
 * A pass adds songs until PL_ADD_SLICE_MS is used, one at least, and asks for the next after
 * PL_ADD_GAP_MS; under a scan it adds none and looks again after PL_ADD_WAIT_MS, and so does the
 * end, which asks stock of the first song on that connection (checkPlayListExist). The picker going
 * (qm_playlist_gone) stops the add: what was written stays, and nothing is said. No menu opens
 * while the picker is up (qm_hold), so no other add starts and nothing else frees the songs.
 * The end waits, a look every PL_ADD_WAIT_MS, for the picker on top and still: under a lock
 * screen, another's toast or its own close's slide the toast would nest and the close meet a
 * window that is going. Stock's insert fails without a word, so the count before and after tells,
 * as the editor's add: grown, Added to Playlist and the picker closes; unread, the same when the
 * playlist has the first song; else Already in playlist when it has it, or Could not save
 * playlist, the picker left with the songs for another playlist. The songs go before the toast,
 * whose loop may close the picker or bring a second pick. The title reads Working… meanwhile
 * (pl_title).
 * ponytail: an add that wrote only some of its songs reads as added, as does one whose count
 * can't be read after when the playlist had the first song before. The slice and the gap are feel
 * numbers, to tune on a Q2: a longer slice adds sooner and answers the wheel later. */
#define PL_ADD_SLICE_MS 100
#define PL_ADD_GAP_MS 10
#define PL_ADD_WAIT_MS 250
static struct {
    unsigned timer, at, first;
    int dest, cls, before;
} pa __attribute__((section(".scratch")));
static int pl_song(void *t) {
    return I(t, REC_TYPE) == 8 && P(t, REC_PATH) && !access(P(t, REC_PATH), 0);
}
static int pl_count(int dest) {
    char sql[80];
    tk_snprintf(sql, sizeof sql, "select count(*) from playlist where id>100 and cd_num=%d", dest);
    return library_count(sql);
}
/* The picker's title, Working… while an add runs, else stock's (0x4b4ecc). */
static void pl_title(widget_t *win, int adding) {
    widget_t *title = widget_lookup(win, "scrlabel_title", 1);
    if (adding)
        widget_set_text_utf8(title, tr("Working…"));
    else
        widget_set_tr_text(title, "local_playlist");
}
static int pl_add_pass(const void *unused) {
    void *songs = qm_songs();
    widget_t *wm = window_manager(), *win = st.qm_playlist;
    unsigned start = (unsigned)time_now_ms(), n = songs ? deque_size(songs) : 0;
    if (!songs) return 0; /* the picker went */
    while (!library_scanning() && pa.at < n) {
        void *t = deque_at(songs, pa.at++);
        if (pl_song(t)) pl_add_one(pa.cls, t, pa.dest);
        if ((unsigned)time_now_ms() - start >= PL_ADD_SLICE_MS) break;
    }
    /* nothing to add this pass: it waits for the scan's end, or the picker on top and still */
    int scan = library_scanning(), wait = scan || pa.at >= n;
    widget_t *top = window_manager_get_top_window(wm);
    int blocked = scan || top != win || window_manager_is_animating(wm);
    if (blocked || pa.at < n) {
        unsigned next = timer_add(pl_add_pass, (void *)0, wait ? PL_ADD_WAIT_MS : PL_ADD_GAP_MS);
        if (next) {
            pa.timer = next;
            return 0;
        }
        if (blocked) return 8; /* RET_REPEAT: keep this timer until finishing is safe */
    }
    pa.timer = 0;
    int after = pl_count(pa.dest), in = checkPlayListExist(deque_at(songs, pa.first), pa.dest);
    int added = after > pa.before || (after < 0 && in);
    const char *said = added ? tr("Added to Playlist")
                       : in  ? tr("Already in playlist")
                             : tr("Could not save playlist");
    if (added)
        qm_songs_free();
    else
        pl_title(win, 0);
    toast(said);
    if (added && st.qm_playlist) window_close(st.qm_playlist);
    return 0;
}
static int pl_add_songs(widget_t *button, int cls) {
    void *songs = qm_songs(), *r = pl_record(button);
    unsigned n = songs ? deque_size(songs) : 0;
    if (!songs || pa.timer) return 0; /* added already, under its toast; or an add under way */
    pa.dest = r ? I(r, REC_DISC) : -1;
    pa.cls = cls;
    pa.at = (unsigned)pa.dest < 100 && !library_scanning() ? 0 : n; /* else no song is looked for */
    while (pa.at < n && !pl_song(deque_at(songs, pa.at))) ++pa.at;
    pa.first = pa.at;
    if (pa.at < n && (pa.before = pl_count(pa.dest)) >= 0 &&
        (pa.timer = timer_add(pl_add_pass, (void *)0, PL_ADD_GAP_MS)))
        pl_title(st.qm_playlist, 1);
    else
        toast(tr("Could not save playlist"));
    return 0;
}
int qm_playlist_pick(void *ctx, event_t *event) {
    int cls = qm_own_songs();
    if (cls) return pl_add_songs(ctx, cls);
    if (!qm_record()) {
        toast(tr("Queue unchanged"));
        return 0; /* a STOP would leave the list's scroll_view holding its grab */
    }
    qm_select();
    return PLAYLIST_PICK(ctx, event);
}

int qm_playlist_gone(void *ctx, event_t *event) {
    st.qm_playlist = 0;
    stop_timer(&pa.timer);
    qm_songs_free();
    return 0;
}

/* w's live EVT_CLICK handler item, as its emitter holds it (ctx @0, fn @12): fn 0 takes any
 * handler. A tap target has one. V1.36 widget emitter @0x60; emitter_on_with_tag items are {ctx,
 * id, type @8, handler, tag, working @0x14, pending_remove @0x15, next @0x20}. */
void *click_bound(widget_t *w, const void *fn) {
    void *emitter = w ? P(w, W_EMITTER) : (void *)0;
    for (void *item = emitter ? P(emitter, 0) : 0; item; item = P(item, EMIT_NEXT))
        if (I(item, EMIT_TYPE) == EVT_CLICK && (!fn || P(item, 12) == fn) &&
            !B(item, EMIT_PENDING_REMOVE))
            return item;
    return (void *)0;
}

void qm_playlist_bind(widget_t *w, int depth, int (*pick)(void *, event_t *)) {
    if (!w || depth == 16) return;
    void *item = click_bound(w, (void *)PLAYLIST_PICK);
    if (item) {
        void *ctx = P(item, 0), *fn = P(item, 12);
        widget_off_by_func(w, EVT_CLICK, fn, ctx);
        widget_on(w, EVT_CLICK, pick, ctx);
    }
    for (unsigned i = 0, n = widget_count_children(w); i < n; ++i)
        qm_playlist_bind(widget_get_child(w, i), depth + 1, pick);
}

/* Stock's New Playlist handler on the playlist page's toolbar (0x4b45a4), which a playlist cover's
 * hold clicks (playlists_new), next pass: stock's handler may rebuild the page under it (a
 * dialog's close does) and it finds its widget by handler, as nothing stock names. */
#define PL_NEW_FN 0x4b45a4u
static widget_t *pl_target(widget_t *parent) {
    for (unsigned i = 0, n = parent ? widget_count_children(parent) : 0; i < n; ++i)
        if (click_bound(widget_get_child(parent, i), (void *)PL_NEW_FN))
            return widget_get_child(parent, i);
    return (void *)0;
}
static unsigned pl_timer __attribute__((section(".scratch"))); /* pl_due's */
static int pl_due(const void *info) {
    widget_t *win = window_manager_get_top_window(window_manager());
    char click[0x30];
    pl_timer = 0;
    if (!(win && !tk_strcmp(widget_get_prop_str(win, "name", ""), "playlist_page"))) return 0;
    widget_t *w = pl_target(widget_lookup(win, "view_navbar", 1));
    if (w) stock_dispatch_trampoline(w, pointer_event_init(click, EVT_CLICK, w, 0, 0));
    return 0;
}
/* The page whose covers' art builds run (playlist_art.c), stopped with it. */
static widget_t *pl_art_page __attribute__((section(".scratch")));
/* The row's index in p_deque_playlist: stock names its button by it (our action rows and its
 * tile row by none, -1: AWTK gives an unnamed widget's name as NULL, not the default). */
static int pl_at(widget_t *button) {
    const char *name = widget_get_prop_str(button, "name", "");
    return name && *name >= '0' && *name <= '9' ? atoi(name) : -1;
}
/* The row's playlist */
static void *pl_record(widget_t *button) {
    void *lists = P(p_deque_playlist, 0);
    int at = pl_at(button);
    return lists && at >= 0 && at < (int)deque_size(lists) ? deque_at(lists, (unsigned)at) : 0;
}
/* Playlist cd_num's index in the live list (p_deque_playlist), its size when it is gone: the list
 * may have been read again since Cover Flow copied it. */
unsigned playlist_index(int cd_num) {
    void *lists = P(p_deque_playlist, 0);
    unsigned at = 0, n = lists ? deque_size(lists) : 0;
    while (at < n && I(deque_at(lists, at), REC_DISC) != cd_num) ++at;
    return at;
}
/* Display's Playlist View: Cover Flow: the page, opened unseen, gets the playlists' covers over it
 * on the next pass (coverflow_playlists), then shows under them for their Return (navigation.c's
 * Artist View, cf_veil). The page pending them: */
static widget_t *pl_cf_win __attribute__((section(".scratch")));
static unsigned pl_cf_timer __attribute__((section(".scratch")));
static int pl_cf_open(const void *unused) {
    widget_t *win = pl_cf_win;
    pl_cf_timer = 0;
    pl_cf_win = 0;
    if (win == window_manager_get_top_window(window_manager()))
        coverflow_playlists(P(p_deque_playlist, 0));
    if (win) cf_veil(win, 0);
    return 0;
}
/* Cover Flow's Centre on playlist cd_num:
 * its row's open, a tap at x 0, on this page under the covers, its list opening over them. Stock's
 * click reads its one add mode global, which an Add to Playlist picker over the covers leaves at 1
 * or 2 (it would add to the playlist, not open it): this page's own goes back first, as
 * ringnav_playlist does. Stock finds the row by its place in the live list, in name order, read
 * again by any Playlists page since (the picker's too), and this page's rows are the list as it
 * was built: a playlist whose place is past them (one added since sorts in by name and pushes the
 * last ones past) has no row, and the covers close for the page, which builds its rows again as
 * it comes to the front. */
void playlist_open(widget_t *win, int cd_num) {
    widget_t *view = widget_lookup(win, "scroll_view", 1);
    int at = (int)playlist_index(cd_num);
    char click[0x30];
    I(PLAYLIST_ADD_MODE, 0) = widget_get_prop_int(win, PL_MODE, 0);
    for (unsigned i = 0, n = view ? widget_count_children(view) : 0; i < n; ++i) {
        widget_t *item = widget_get_child(view, i);
        widget_t *button = widget_count_children(item) ? widget_get_child(item, 0) : 0;
        if (button && pl_at(button) == at) {
            stock_dispatch_trampoline(button, pointer_event_init(click, EVT_CLICK, button, 0, 0));
            return;
        }
    }
    coverflow_playlists_close();
}

/* A playlist cover's hold: New Playlist on this page, the covers closed over it. */
void playlists_new(void) {
    if (coverflow_playlists_close()) rearm(&pl_timer, pl_due, 0);
}

/* A page gone: its art's builds stop. */
static int pl_gone(void *win, event_t *event) {
    if (win == pl_cf_win) {
        stop_timer(&pl_cf_timer);
        pl_cf_win = 0;
    }
    if (win == pl_art_page) {
        playlist_art_stop();
        pl_art_page = 0;
    }
    return 0;
}
/* After stock rebuilds its rows: the guarded Now Playing picker's rebind and Playlist View's
 * covers. Stock's add mode is one global, left by any picker that closes, which it reads as this
 * page comes back: each page keeps the one it opened with. */
int ringnav_playlist(widget_t *win) {
    int mode = widget_get_prop_int(win, PL_MODE, -1), first = mode < 0;
    if (first)
        widget_set_prop_int(win, PL_MODE, I(PLAYLIST_ADD_MODE, 0));
    else
        I(PLAYLIST_ADD_MODE, 0) = mode;
    int result = stock_playlist_trampoline(win);
    if (win == st.qm_playlist) qm_playlist_bind(win, 0, qm_playlist_pick);
    void *lists = P(p_deque_playlist, 0);
    /* Playlist View: Cover Flow, once, as the page opens (from Library, Home's list or its
     * shortcut): coming back to it shows the list; with no playlists the list, New Playlist its way
     * on. The covers are the playlists' art, so they build it. */
    if (!first || widget_get_prop_int(win, PL_MODE, 0) || !lists || !deque_size(lists) ||
        !pod_value(POD_PL_CF))
        return result;                         /* stock's rows, no art built */
    widget_on(win, EVT_DESTROY, pl_gone, win); /* the covers' builds stop with the page */
    pl_art_page = win, playlist_art_ready = 0;
    playlist_art_refresh(); /* the covers' counts and art: the songs read, once */
    cf_veil(win, 1);
    pl_cf_win = win;
    rearm(&pl_cf_timer, pl_cf_open, 0);
    return result;
}
