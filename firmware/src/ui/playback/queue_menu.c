/* The queue menu: Play/Pause held on a song, album, artist, composer or genre, folder or playlist
 * row, a Cover Flow cover or Now Playing opens stock's sortselect dialog rebuilt as that row's menu
 * (docs/internals.md#queue-menu): Play Next, Add to Queue, Shuffle, Favourites, Rate, Add to
 * Playlist, Go to, Now Playing's play modes and More…. */
#include "ui/core/navigation.h"

/* The menu's row (qm_record): its kind (QM_*), the class its list holds, its record's and the
 * browsing state's hashes, Now Playing's queue and its hash; the action picked, the play mode
 * being chosen (qm_choice, 0 none), a playlist cover's name (the covers' own: the live list may be
 * older), the deferred open or run, the picked row's blink (qm_lit: its row and the touch mode
 * before it), the page under the menu, and g_local_classinfo_save before a Go to. navigation.h's st
 * has the hold's press, the row's place, the dialog and Play Next's forced pick. */
static struct {
    unsigned qm_timer, qm_cls, qm_hash, qm_browse, qm_blink;
    int qm_kind, qm_action, qm_choice, qm_row, qm_touch;
    widget_t *qm_page; /* the page the menu is over: compared, never followed */
    char qm_name[96];
    void *qm_queue;
    unsigned qm_queue_hash;
    unsigned char qm_classinfo[912];
    void *qm_songs;    /* an album's songs for Add to Playlist's picker, taken as it opens */
    char qm_line[160]; /* a sheet's head (sheet_head): its second line and its cover's key */
    unsigned qm_cover;
    char qm_tether[1024]; /* the Tether options' item: a managed file, or a folder ending in / */
    widget_t *qm_chin; /* the sheet's first row out of sight its chin last named, compared only */
    unsigned qm_chin_timer;
    /* a settings row's choices (choice_sheet): its title, its choices' names and how many, the one
     * set, and what a pick runs; none while pick is 0 */
    const char *set_title;
    const char *const *set_names;
    int set_n, set_cur;
    void (*set_pick)(int);
} qm __attribute__((section(".scratch")));
/* A play mode's choices or a settings row's: a sheet headed by its name alone */
static int qm_choosing(void) { return qm.qm_choice || qm.set_pick; }

/* Play/Pause hold queue menu (docs/internals.md). Stock long press fires once per press, so a hold
 * on a local song, album, artist/composer/genre, folder or playlist row opens the stock sortselect
 * dialog rebuilt as that row's menu. */
enum {
    QM_SONG = 1,
    QM_ALBUM,
    QM_GROUP,
    QM_FOLDER,
    QM_COVERFLOW,
    QM_COVERALBUM,
    QM_PLAYING,
    QM_PLAYLIST
};
enum {
    QA_NEXT = 1,
    QA_ADD,
    QA_SHUFFLE,
    QA_FAV,
    QA_UNFAV,
    QA_PLAYLIST,
    QA_ALBUM,
    QA_ARTIST,
    QA_ADV_SHUFFLE,
    QA_REPEAT,
    QA_GROUP,
    QA_NEXT_GROUP,
    QA_PREV_GROUP,
    QA_RATE,
    QA_RESUME,
    QA_QUEUE,
    QA_FOLDER,
    QA_CHAPTERS,
    QA_MORE,
    QA_NEW_PLAYLIST,
    QA_TETHER_REMOVE, /* a managed item's (link_journal.c), under a sheet theme */
    QA_TETHER_KEEP
};

/* Everything a row's tracks are resolved from; a change while the menu is open cancels it. */
static unsigned browse_hash(void) { return local_hash(hash_bytes(FNV_SEED, g_folder_path, 1024)); }

/* Coverflow's, Most Played's or a podcast show's tracks, when page is theirs. */
static void *page_tracks(widget_t *page) {
    return !page                ? (void *)0
           : page == st.mp_page ? st.mp_list
           : page == st.rt_page ? st.rt_list
           : podcasts_tracks(page) ?: coverflow_tracks(page);
}

/* The page whose row the menu is for: the one it opened over while it or its Add to Playlist
 * picker is up (a blink keeps it on top as the row is read), else the top one, before it opens. */
static widget_t *qm_under(void) {
    return st.qm_dialog || st.qm_playlist ? qm.qm_page
                                          : window_manager_get_top_window(window_manager());
}

/* A row of more than a song, which the picker adds as Play Next queues it (qm_collect) on the UI
 * thread (playlists.c pl_add_songs), not as stock's add of the selected row would: that runs on a
 * thread of stock's (0x4b4750), where batch_add_file (0x4ff344) fills and reads the staging deque
 * staged_into points elsewhere from the UI thread, adds without a limit, and for an Albums row
 * takes every album of the name; a Coverflow cover has no showlist row at all. The class stock's
 * add takes the songs as: a folder's files 1, their tags read from each file as stock's folder
 * add reads them (0x4ff918), any other row's 0xf001. 0 for a song's own row, in a list or
 * playing, whose add stays stock's. */
int qm_own_songs(void) {
    return qm.qm_kind == QM_SONG || qm.qm_kind == QM_PLAYING ? 0
           : qm.qm_kind == QM_FOLDER                         ? 1
                                                             : 0xf001;
}

/* Add to Playlist's songs for such a row (qm_own_songs), kept from the menu until they are added
 * or the picker goes. */
void *qm_songs(void) { return qm.qm_songs; }
void qm_songs_free(void) {
    if (qm.qm_songs) deque_destroy(qm.qm_songs);
    qm.qm_songs = 0;
}

static void *qm_list(void) {
    if (qm.qm_kind == QM_PLAYING) return P(mcl_pdeqplaylist, 0);
    if (qm.qm_kind == QM_PLAYLIST) return P(p_deque_playlist, 0);
    return qm.qm_kind == QM_COVERFLOW ? page_tracks(qm_under()) : P(p_deque_showlist, 0);
}

void *qm_record(void) {
    if (qm.qm_kind == QM_PLAYING) {
        unsigned at, n;
        void *r = queue_now(&at, &n), *q = P(mcl_pdeqplaylist, 0);
        unsigned type = (unsigned)MCL(MCL_TYPE);
        return r && q == qm.qm_queue && at == st.qm_idx && n == st.qm_rows &&
                       (type == 1 || (type & 0xf000) == 0xf000) && airplayGetFlag() != 2 &&
                       rec_hash(r) == qm.qm_hash && queue_hash(q) == qm.qm_queue_hash
                   ? r
                   : 0;
    }
    if (qm.qm_kind == QM_COVERALBUM) {
        void *r = coverflow_album(qm_under());
        return r && rec_hash(r) == qm.qm_hash ? r : 0;
    }
    void *list = qm_list();
    if (!list || deque_size(list) != st.qm_rows || st.qm_idx >= st.qm_rows ||
        (qm.qm_kind < QM_COVERFLOW && browse_hash() != qm.qm_browse))
        return (void *)0;
    void *r = deque_at(list, st.qm_idx);
    return r && rec_hash(r) == qm.qm_hash ? r : (void *)0;
}

/* The queue menu's album's album_id, 0 when not an album it rates: a Coverflow cover's, a Library
 * Albums row's (split as Coverflow's), an artist's albums tab row's (ringnav_artist_list). */
unsigned qm_album_id(void *r) {
    if (qm.qm_kind == QM_COVERALBUM || (qm.qm_kind == QM_ALBUM && qm.qm_cls == CLASS_ALBUMS))
        return album_id(r);
    return qm.qm_kind == QM_ALBUM && qm.qm_cls == CLASS_ARTIST_ALBUMS && st.art_ids &&
                   st.art_n == st.qm_rows && st.qm_idx < st.art_n
               ? st.art_ids[st.qm_idx]
               : 0;
}

/* A blink cut short, whichever way the menu goes: its timer, and the selection shown as before the
 * press, as qm_blinked puts it back at a blink's end. The change is made already. */
static void qm_unblink(void) {
    if (!qm.qm_blink) return;
    stop_timer(&qm.qm_blink);
    st.touch_mode = qm.qm_touch;
}
/* 1 while a blink runs: ringnav drops the wheel and Centre meanwhile. */
int qm_blinking(void) { return qm.qm_blink != 0; }

static void qm_close(void) {
    widget_t *dialog = st.qm_dialog;
    st.qm_dialog = (void *)0;
    qm_unblink(); /* Return mid-blink: the menu goes now */
    if (dialog) window_close(dialog);
}

/* Return and the title bar arrow dismiss without the stock sort-change flag. */
static int qm_back(void *dialog, event_t *event) {
    if (I(event, EVENT_TYPE) == EVT_KEY_UP && I(event, EVENT_KEY) != KEY_RETURN) return 0;
    qm_close();
    return STOP;
}

static int qm_gone(void *dialog, event_t *event) {
    if (st.qm_dialog == dialog) st.qm_dialog = (void *)0, qm_unblink(), qm.set_pick = 0;
    return 0;
}

/* A playlist's songs, as its row opens them (cd_num, as ple_open). */
static int qm_query(void *r) {
    return qm.qm_kind == QM_PLAYLIST ? getMusicByPlayList(I(r, REC_DISC))
                                     : class_query(qm.qm_cls, r);
}

/* A folder's songs and, in stock's listing order, its subfolders' (dot folders left out), so a
 * folder of albums queues them all.
 * ponytail: one toolsLoadDirectory per folder on the UI thread; a big tree takes a while. */
static void folder_tracks(const char *path, void *add, int depth) {
    int n;
    void *rows = staged(directory, (void *)path, &n);
    /* Add to Playlist takes PL_ADD_MAX at most: one past it, the rest of the tree isn't listed */
    unsigned most = qm.qm_action == QA_PLAYLIST ? PL_ADD_MAX : ~0u;
    for (unsigned i = 0; i < deque_size(rows) && deque_size(add) <= most; ++i) {
        void *t = deque_at(rows, i);
        const char *name = P(t, REC_NAME);
        if (I(t, REC_TYPE) == 8)
            _deque_push_back(add, t);
        else if (I(t, REC_TYPE) == 4 && depth < 8 && name && *name != '.') {
            char sub[1024];
            if ((unsigned)tk_snprintf(sub, sizeof sub, "%s/%s", path, name) < sizeof sub)
                folder_tracks(sub, add, depth + 1);
        }
    }
    deque_destroy(rows);
}

/* The tracks stock would play for that row, in its order; a folder's take in its subfolders. */
static void qm_tracks(void *r, void *add) {
    int n;
    if (qm.qm_kind == QM_FOLDER) {
        char path[1024];
        if ((unsigned)tk_snprintf(path, sizeof path, "%s/%s", (const char *)g_folder_path,
                                  (const char *)P(r, REC_NAME)) >= sizeof path)
            return; /* cut: a prefix is another folder's path, so nothing, as folder_tracks does */
        ringnav_wdt_long();
        folder_tracks(path, add, 0);
        return;
    }
    void *rows = staged_music(qm_query, r, &n);
    if (qm.qm_kind == QM_PLAYLIST) music_records(rows, 0); /* as its opened list (0xff20) */
    for (unsigned i = 0; i < deque_size(rows); ++i) {
        void *t = deque_at(rows, i);
        if (I(t, REC_TYPE) == 8) _deque_push_back(add, t);
    }
    deque_destroy(rows);
}

/* The row's tracks: the song itself, or what stock would play for the row; an Albums row's own
 * album alone (getMusicByAlbum finds every album of the name), in album order, as Coverflow's; a
 * cover's as its tracks list them (Hide Duplicate Songs). */
void *qm_collect(void *r) {
    if (qm.qm_kind == QM_COVERALBUM) return coverflow_cover_tracks(r);
    if (qm.qm_kind == QM_ALBUM && qm.qm_cls == CLASS_ALBUMS) return coverflow_album_tracks(r);
    void *add = song_list();
    if (qm.qm_kind == QM_SONG || qm.qm_kind == QM_COVERFLOW || qm.qm_kind == QM_PLAYING)
        _deque_push_back(add, r);
    else
        qm_tracks(r, add);
    return add;
}

/* Insert at pos+1 or append; playback_queue_insert keeps every queue index right. Shuffle picks at
 * random, so the first inserted track is forced once (ringnav_shuffle). */
static void qm_insert(void *queue, void *add, int next) {
    unsigned at = playback_queue_insert(queue, add, next);
    if (next) {
        /* stock Shuffle's only: advanced Shuffle Songs (also MCL_MODE 2) plays its own order */
        st.qm_forced = MCL(MCL_MODE) == 2 && !playback_option(0) ? at + 1 : 0;
        st.qm_forced_hash = rec_hash(deque_at(queue, at));
    }
}

static int qm_apply(void *add, int next) {
    void *queue = P(mcl_pdeqplaylist, 0);
    if (!queue || airplayGetFlag() == 2) return 0;
    unsigned size = deque_size(queue), type = (unsigned)MCL(MCL_TYPE), n = deque_size(add);
    /* Only a local (folder or library) queue grows; streams keep theirs. */
    if (size && type != 1 && (type & 0xf000) != 0xf000) return 0;
    int album = qm.qm_kind == QM_COVERFLOW || qm.qm_kind == QM_COVERALBUM;
    if (n && !size) { /* loads without starting playback; only a real folder is class 1 */
        if (album) album_memory(deque_at(add, 0));
        mclLoadPlayList(add, 0, qm.qm_kind == QM_FOLDER ? 1 : album ? 0xff10 : (int)qm.qm_cls);
    } else if (n)
        qm_insert(queue, add, next);
    return n != 0;
}

/* Go to album/artist reuse g_local_classinfo_save, which the pages underneath reload from when
 * they come back, so it is put back as the page opened here closes. */
static int qm_restore(void *page, event_t *event) {
    memcpy((void *)g_local_classinfo_save, qm.qm_classinfo, sizeof qm.qm_classinfo);
    return 0;
}

/* Now Playing's More rows, for this record: Album info (0x5397cc) fills the album query and opens
 * playerjumpinfo_page; Artist info opens artistinfo_page with {class, record}. A song played in
 * Coverflow, or with Artist albums: Coverflow, goes to the album's tracks in Coverflow instead, as
 * Go to Artist reaches its covers. */
static void qm_goto(void *r, int album) {
    unsigned char *info = (unsigned char *)g_local_classinfo_save;
    widget_t *wm = window_manager(), *page = window_manager_get_top_window(wm);
    if (album && (navigator_window_is_exist("coverflow_page") || pod_value(POD_ARTIST_CF)) &&
        coverflow_goto_album(r))
        return;
    memcpy(qm.qm_classinfo, info, sizeof qm.qm_classinfo);
    if (album) {
        info[9] = 0;
        tk_snprintf((char *)info + 0xd, 0x100, "%s", (const char *)P(r, REC_ALBUM));
        tk_snprintf((char *)info + 0x10d, 0x100, "%s", (const char *)P(r, REC_ARTIST));
        *(int *)info = 0xff10;
        album_open(r);
        navigator_to("playerjumpinfo_page");
    } else {
        struct {
            int cls;
            void *r;
        } context = { (int)qm.qm_cls, r };
        navigator_to_with_context("localmusic/artistinfo_page", &context);
    }
    widget_t *top = window_manager_get_top_window(wm);
    if (top != page) widget_on(top, EVT_WINDOW_CLOSE, qm_restore, top);
}

/* Deferred so the dialog is never closed under its own click dispatch. */
static int qm_open(const void *unused);

/* New Playlist runs once the dialog is destroyed, so the Playlists page is on top however its
 * close animates (playlists.c's click acts on the top page only), and from the pass after, so the
 * covers never close inside the dialog's destroy. */
static int qm_edit_run(const void *info) {
    playlists_new();
    return 0;
}
static int qm_edit_due(void *unused, event_t *event) {
    timer_add(qm_edit_run, (void *)0, 0);
    return 0;
}

/* Play Next and Add to Queue that worked: the chosen row blinks, dark from the press for half of
 * QM_BLINK_MS, then lit for the other half, and the menu closes, as an iPod's does. The queue has
 * changed at the press. Dark is touch mode's hidden selection, lit ringnav_light's, so every
 * theme's menu blinks as it draws its selection, on the row chosen. Meanwhile the blink owns the
 * menu: taps are dropped (qm_pick), and the wheel and Centre (ringnav, qm_blinking); Return
 * closes the menu at once (qm_close). ponytail: a feel number, to tune on a Q2. */
#define QM_BLINK_MS 280
static int qm_blinked(const void *unused) {
    qm.qm_blink = 0; /* this timer's id: removed by its 0 */
    st.touch_mode = qm.qm_touch;
    qm_close();
    return 0; /* RET_REMOVE */
}
static int qm_lit(const void *unused) {
    qm.qm_blink = timer_add(qm_blinked, (void *)0, QM_BLINK_MS / 2);
    widget_t *view = st.qm_dialog ? widget_lookup(st.qm_dialog, "scroll_view", 1) : (void *)0;
    if (view) ringnav_light(view, qm.qm_row);
    if (st.qm_dialog) widget_invalidate_force(st.qm_dialog, (void *)0);
    return 0; /* RET_REMOVE */
}

static int qm_run(const void *unused) {
    qm.qm_timer = 0;
    if (!st.qm_dialog) return 0;
    void (*pick)(int) = qm.set_pick; /* a settings choice's: its close forgets it */
    if (pick && qm.qm_action >= 100) {
        qm_close();
        pick(qm.qm_action - 100);
        return 0;
    }
    if (qm.qm_action == QA_NEW_PLAYLIST)
        widget_on(st.qm_dialog, EVT_DESTROY, qm_edit_due, (void *)0);
    if (qm.qm_action != QA_NEXT && qm.qm_action != QA_ADD) qm_close(); /* they may blink first */
    void *r = qm_record();
    int a = qm.qm_action, cls = qm.qm_kind == QM_COVERFLOW ? 0xf001 : (int)qm.qm_cls;
    unsigned aid = r ? qm_album_id(r) : 0; /* an album's own Favourites and Rate */
    if (r && a >= 100) {
        if (!playback_set(qm.qm_choice - 1, a - 100)) toast(tr("Queue unchanged"));
        qm.qm_choice = 0;
    } else if (r && a == QA_CHAPTERS) {
        chapters_open(r);
    } else if (r && a == QA_QUEUE) {
        /* A shuffle's play order is not the list's: ours (Up Next). A Play Next stock's Shuffle was
         * holding (ringnav_shuffle) goes first in it, as advanced play has no forced pick. */
        if (playback_listable()) {
            void *queue = P(mcl_pdeqplaylist, 0);
            unsigned at = st.qm_forced - 1;
            st.qm_forced = 0;
            if (queue && at < deque_size(queue) &&
                rec_hash(deque_at(queue, at)) == st.qm_forced_hash)
                playback_move(at);
            up_next();
        } else
            navigator_to("playerqueue_page");
    } else if (a == QA_MORE && qm.qm_kind == QM_PLAYLIST) {
        if (r) navigator_to_with_context("localmusic/playlistsmore_page", (void *)(long)st.qm_idx);
    } else if (a == QA_NEW_PLAYLIST) {
        /* the page's own, not the playlist's: qm_edit_due */
    } else if (a == QA_MORE) {
        widget_t *more = np_more(); /* clicked as a tap would, so stock's own handler opens it */
        char click[0x30];
        if (more) stock_dispatch_trampoline(more, pointer_event_init(click, EVT_CLICK, more, 0, 0));
    } else if (r && (a == QA_NEXT_GROUP || a == QA_PREV_GROUP)) {
        if (!playback_group_skip(a == QA_NEXT_GROUP)) toast(tr("No other group"));
    } else if (aid && a == QA_RATE) {
        rate_show(window_manager_get_top_window(window_manager()), rate_kept(1, aid), aid);
    } else if (aid && (a == QA_FAV || a == QA_UNFAV)) {
        if (rate_saved(rate_keep(1, aid, a == QA_FAV ? 5 : 0))) rate_album_favs(r, a == QA_FAV);
    } else if (r && a == QA_RATE) {
        rate_open();
    } else if (r && a >= QA_ADV_SHUFFLE && a <= QA_GROUP) {
        qm.qm_choice = a - QA_ADV_SHUFFLE + 1;
        qm_open(0);
    } else if (r && a == QA_FAV) { /* tags a folder file as batch-select's Add to My Fav does */
        qm_select();
        batch_add_file(cls, 0xf00a, qm_list(), P(p_vector_select_record, 0), 0);
        ratings_copy_due();
        fav_told(r, 1);
        st.np_seen = 0; /* the menu's close drew Now Playing's heart before the change: again */
    } else if (r && a == QA_UNFAV) {
        deleteMusicFromFav(r);
        ratings_copy_due();
        fav_told(r, 0);
        st.np_seen = 0;
        if (cls == 0xf00a)
            g_delete_flag = 1;          /* My Fav reloads, as Now Playing's heart (0x53cafc) */
    } else if (r && a == QA_PLAYLIST) { /* the playlist page's add mode adds the selected row */
        unsigned n = 1;
        qm_songs_free();
        /* a row of songs' own now: the picker covers its page, so its row can't be read at the
         * pick. None, or more than one add writes (PL_ADD_MAX), is refused before the picker. */
        if (qm_own_songs())
            n = deque_size(qm.qm_songs = qm_collect(r));
        else
            qm_select();
        if (!n || n > PL_ADD_MAX) {
            qm_songs_free();
            toast(n ? tr("Too many songs to add") : tr("No songs yet"));
            return 0;
        }
        navigator_to_with_context(
            "localmusic/playlist_page",
            (void *)(long)((qm.qm_kind == QM_PLAYING ? 0x20000 : 0x10000) | cls));
        widget_t *top = window_manager_get_top_window(window_manager());
        if (qm.qm_kind != QM_SONG &&
            !tk_strcmp(widget_get_prop_str(top, "name", ""), "playlist_page")) {
            st.qm_playlist = top;
            qm_playlist_bind(top, 0, qm_playlist_pick);
            widget_on(top, EVT_DESTROY, qm_playlist_gone, top);
        } else /* no picker came up to pick their playlist */
            qm_songs_free();
    } else if (r && a == QA_RESUME) { /* the list's songs from the chapter; the poll seeks */
        int at = 0, off = 0;
        void *list = qm_list(), *t = book_place(list, r, &at, &off), *songs;
        if (t && (songs = _create_deque("stSongInfo"))) {
            deque_init(songs);
            for (unsigned i = 0; i < deque_size(list); i++)
                if (I(deque_at(list, i), REC_TYPE) == 8) _deque_push_back(songs, deque_at(list, i));
            st.rs_go_key = listen_key(t);
            st.rs_go = off;
            st.rs_go_at = (unsigned)time_now_ms();
            play_folder(songs, at, 0xf001);
            deque_destroy(songs);
        } else
            toast(tr("Queue unchanged"));
    } else if (r && (a == QA_TETHER_REMOVE || a == QA_TETHER_KEEP)) {
        journal_request(qm.qm_tether, a == QA_TETHER_REMOVE);
        toast(a == QA_TETHER_REMOVE ? tr("Leaves at the next sync") : tr("Stays after all"));
    } else if (r && a == QA_FOLDER) {
        st.go_layer = song_folder(r, st.go_folder);
        if (st.go_layer)
            navigator_to("folder_page"); /* its init, ringnav_folder, opens there */
        else
            toast(tr("Folder not found"));
        st.go_layer = 0; /* never left for a later Folder visit */
    } else if (r && a >= QA_ALBUM)
        qm_goto(r, a == QA_ALBUM);
    else {
        void *add = r ? qm_collect(r) : (void *)0;
        int done = add && (a == QA_SHUFFLE ? shuffle_play(add) : qm_apply(add, a == QA_NEXT));
        if (done && (a == QA_NEXT || a == QA_ADD) &&
            (qm.qm_blink = timer_add(qm_lit, (void *)0, QM_BLINK_MS / 2))) {
            /* Centre's row, or a tap's */
            widget_t *view = widget_lookup(st.qm_dialog, "scroll_view", 1);
            qm.qm_row = view ? widget_get_prop_int(view, SEL, -1) : -1;
            qm.qm_touch = st.touch_mode;
            st.touch_mode = 1; /* dark */
            widget_invalidate_force(st.qm_dialog, (void *)0);
        } else
            qm_close();
        if (!done) toast(tr("Queue unchanged"));
        if (add) deque_destroy(add);
    }
    return 0;
}

/* Touch and centre both arrive as the row's click; the first one wins. */
static int qm_pick(void *action, event_t *event) {
    if (st.qm_dialog && !qm.qm_timer && !qm.qm_blink) {
        qm.qm_action = (int)(long)action;
        qm.qm_timer = timer_add(qm_run, (void *)0, 0);
    }
    return 0;
}

/* Deferred out of the long-press dispatch. The sortselect init is synchronous and non-modal
 * (it clears to_modal), so the dialog is the top window once navigator_to returns. */
/* The hold menu: a round card as wide as Cover Flow's flip panel (docs/ipod.md#cover-flow),
 * centred under the bar, opaque: QM_HEAD rows of header holding the navbar's title, then the
 * theme's page rows, QM_ROWS at most (past them it scrolls), HOLD_FOOT of black under them, and as
 * many as keep its ring above QM_FOOT, all clear of the glass; or a sheet (hold_sheet). No dim;
 * hold_paint draws the card. */
#define QM_HEAD 44
#define QM_ROWS 6
/* A sheet theme's (Tether, dialog.hold.sheet) flat card: a sheet from the bottom, SHEET_INSET from
 * the panel's sides and SHEET_FOOT from its foot, concentric with the glass, its top corners
 * rounded SHEET_R and its bottom ones SHEET_R_FOOT, with a SHEET_PAD foot. Its head, SHEET_HEAD
 * high and ruled off, holds the item's cover (SHEET_COVER px, SHEET_COVER_X in), its title (15 px,
 * 600) and a line (12 px, t2: artist · album); SHEET_GAP under it the options, SHEET_ROW rows each
 * led by an 18 px t2 icon (tools/art.py SHEET_ICONS) at SHEET_ICON_X, their labels (15 px) at
 * SHEET_TEXT_X; at most SHEET_OPS of them show, the sheet's top at SHEET_TOP, then they scroll:
 * whole rows show, a group's label only with its first option, and the chin, a SHEET_CHIN_H pill
 * SHEET_CHIN_UP above the sheet's foot, names the first row out of sight (sheet_chin). The selected
 * row is an s3 card SHEET_SEL_IN from the sheet's sides, rounded SHEET_SEL_R (hold_sheet_sel); the
 * foot keeps the lowest one inside the foot's corners. Else the flip panel's width, centred under
 * the bar. */
#define SHEET_INSET 8
#define SHEET_FOOT 8
#define SHEET_TOP 32 /* its top corners clear of the glass's */
#define SHEET_R 36
#define SHEET_R_FOOT 72
#define SHEET_PAD 33 /* the options end by y 279 */
#define SHEET_HEAD 54
#define SHEET_COVER 36
#define SHEET_COVER_X 16
#define SHEET_GAP 4
#define SHEET_ROW 40
#define SHEET_OPS (320 - SHEET_FOOT - SHEET_PAD - SHEET_GAP - SHEET_HEAD - SHEET_TOP)
#define SHEET_SEL_IN 6
#define SHEET_SEL_R 12
#define SHEET_GROUP 26 /* a group's label row: "TETHER", 11 px 600, 0.1 em apart, t3, 18 px in */
#define SHEET_GROUP_X 18
#define SHEET_ICON_X (SHEET_SEL_IN + 12)
#define SHEET_TEXT_X (SHEET_ICON_X + 18 + 12)
/* the chin: centred, SHEET_CHIN_W at most, round, on ln: a `v` (tools/art.py SHEET_DOWN, 9 x 6)
 * SHEET_CHIN_PAD in, then SHEET_CHIN_GAP on 13 px t2 */
#define SHEET_CHIN_UP 29
#define SHEET_CHIN_H 26
#define SHEET_CHIN_W 220
#define SHEET_CHIN_PAD 13
#define SHEET_CHIN_GAP 7
#define SHEET_DOWN_W 9
#define SHEET_DOWN_H 6
#define SHEET_BG 0x1c1c1f /* final: the sheet, its ring and rule (ln), text, the selected row */
#define SHEET_LN 0x2c2c30
#define SHEET_T2 0xa1a1a6
#define SHEET_S3 0x36363b
#define SHEET_T3 0x6e6e73
#define SHEET_RED 0xff6b61 /* removing only */
static int hold_sheet(void) { return theme()->hold_sheet; }
static int hold_w(void) { return hold_sheet() ? 375 - 2 * SHEET_INSET : BACK_W; }
static int hold_row(void) { return hold_sheet() ? SHEET_ROW : theme()->page_row; }
/* The sheet laid out from the bottom: its head (the title beside the cover, over the line when
 * there is one; a play mode's choices have neither) and h px of options under it */
static void sheet_open(widget_t *dialog, widget_t *nav, widget_t *list, int h) {
    int w = hold_w(), ops = h < SHEET_OPS ? h : SHEET_OPS,
        y = 320 - SHEET_FOOT - SHEET_PAD - ops - SHEET_GAP - SHEET_HEAD,
        x = qm_choosing() ? SHEET_COVER_X : SHEET_COVER_X + SHEET_COVER + 10;
    widget_t *title = widget_lookup(nav, "scrlabel_title", 1);
    widget_set_prop_str(dialog, "highlight", "");
    widget_set_prop_int(dialog, "style:normal:bg_color", 0);
    widget_set_prop_int(nav, "style:normal:bg_color", 0);
    widget_move_resize(nav, SHEET_INSET, y, w, SHEET_HEAD);
    widget_set_visible(widget_lookup(nav, "img_return", 1), 0, 0);
    widget_move_resize(title, x, (SHEET_HEAD - (*qm.qm_line ? 36 : 19)) / 2, w - x - 14, 19);
    panel_font(title, 15, 1);
    widget_set_prop_int(title, "style:normal:text_color", (int)0xfff5f5f7u);
    widget_set_prop_int(list, "style:normal:bg_color", 0);
    widget_move_resize(list, SHEET_INSET, y + SHEET_HEAD + SHEET_GAP, w, ops);
    widget_set_prop_str(widget_lookup(list, "scroll_view", 1), "self_layout",
                        "default(x=0,y=0,w=100%,h=100%)");
}
/* The menu's frame for n rows; a sheet's options ops px high (its group label's row with them) */
static void hold_open(widget_t *dialog, int n, int ops) {
    widget_t *nav = widget_lookup(dialog, "view_navbar", 1),
             *list = widget_lookup(dialog, "list_view", 1);
    if (!nav || !list) return;
    if (hold_sheet()) {
        sheet_open(dialog, nav, list, ops);
        return;
    }
    int row = theme()->page_row, foot = HOLD_FOOT, w = hold_w(), x = PANEL_X,
        fit = (2 * QM_FOOT - 320 - BAR_ROWS - QM_HEAD - foot) / row,
        rows = n < QM_ROWS ? n : QM_ROWS;
    if (rows > fit) rows = fit;
    int h = QM_HEAD + rows * row + foot, y = BAR_ROWS + (320 - BAR_ROWS - h) / 2;
    widget_t *title = widget_lookup(nav, "scrlabel_title", 1);
    widget_set_prop_str(dialog, "highlight", "");
    widget_set_prop_int(dialog, "style:normal:bg_color", 0);
    widget_set_prop_int(nav, "style:normal:bg_color", 0);
    widget_move_resize(nav, x, y, w, QM_HEAD);
    widget_set_visible(widget_lookup(nav, "img_return", 1), 0, 0);
    widget_move_resize(title, 12, (QM_HEAD - 33) / 2, w - 24, 33);
    panel_font(title, 25, 1); /* the rows' size and ink: white */
    widget_set_prop_int(title, "style:normal:text_color", (int)0xffffffffu);
    widget_set_prop_int(list, "style:normal:bg_color", 0);
    widget_move_resize(list, x, y + QM_HEAD, w, rows * row);
    widget_set_prop_str(widget_lookup(list, "scroll_view", 1), "self_layout",
                        "default(x=0,y=0,w=100%,h=100%)");
}
/* A row's label as the flip panel's track: the theme's face, left. A sheet's after its icon's
 * column, 15 px, regular. */
static void hold_label(widget_t *item, widget_t *label) {
    widget_set_prop_int(item, "style:normal:bg_color", 0);
    if (hold_sheet()) {
        widget_move_resize(label, SHEET_TEXT_X, 0, hold_w() - SHEET_TEXT_X - 12, SHEET_ROW);
        panel_font(label, 15, 0);
        return;
    }
    widget_move_resize(label, 12, 0, hold_w() - 24, theme()->page_row);
    panel_font(label, 25, 1);
}
/* A non-empty tag of r, or 0 ("(null)" is stock's "%s" of none) */
static const char *sheet_tag(void *r, int at) {
    const char *t = r ? P(r, at) : 0;
    return t && *t && tk_strcmp(t, "(null)") ? t : 0;
}
/* A sheet's head for r: a song's artist and album, an album's artist, as its line; a song's or an
 * album's cover by its album (else the placeholder) */
static void sheet_head(void *r, int song) {
    const char *artist = sheet_tag(r, REC_ARTIST), *album = sheet_tag(r, REC_ALBUM);
    int albums = song || qm.qm_kind == QM_ALBUM || qm.qm_kind == QM_COVERALBUM;
    qm.qm_cover = albums && album ? album_key(r) : 0;
    if (!song) album = 0;
    if (!albums) artist = 0;
    tk_snprintf(qm.qm_line, sizeof qm.qm_line, "%s%s%s", artist ? artist : "",
                artist && album ? " \xc2\xb7 " : "", album ? album : "");
}
/* The first of the sheet's rows (its scroll's children) not whole in the h px it shows, a group's
 * label counted with the option under it; its top in the shown part into *top. 0: all show. */
static widget_t *sheet_cut(widget_t *view, int h, int *top) {
    int off = widget_get_prop_int(view, "yoffset", 0);
    for (unsigned i = 0, n = widget_count_children(view); i < n; ++i) {
        widget_t *c = widget_get_child(view, i);
        int end = I(c, W_Y) + I(c, W_H) - off;
        if (widget_get_prop_int(c, "_q2_group", 0) && i + 1 < n)
            end += I(widget_get_child(view, i + 1), W_H);
        if (end > h) {
            *top = I(c, W_Y) - off;
            return c;
        }
    }
    return (void *)0;
}
static widget_t *sheet_view(void) {
    return st.qm_dialog ? widget_lookup(st.qm_dialog, "scroll_view", 1) : (void *)0;
}
/* The chin painted again once the rows out of sight change (a scroll), off the paint */
static int chin_due(const void *info) {
    qm.qm_chin_timer = 0;
    if (st.qm_dialog) widget_invalidate_force(st.qm_dialog, (void *)0);
    return 0;
}
/* The sheet's chin under card's options (list): "⌄ Tether options" for a group's label, else the
 * option's own label, the first row out of sight; none when every row shows. What it names is
 * kept when the paint reaches its whole band: a row's paint asks again otherwise (chin_due). */
static void sheet_chin(canvas_t *canvas, const rect_t *card, widget_t *list) {
    widget_t *view = widget_lookup(list, "scroll_view", 1);
    int top;
    widget_t *c = view ? sheet_cut(view, I(list, W_H), &top) : (void *)0;
    rect_t clip, band = { card->x, card->y + card->h - SHEET_CHIN_UP, card->w, SHEET_CHIN_H };
    canvas_get_clip_rect(canvas, &clip);
    if (clip.x <= band.x && clip.y <= band.y && clip.x + clip.w >= band.x + band.w &&
        clip.y + clip.h >= band.y + band.h)
        qm.qm_chin = c;
    if (!c) return;
    unsigned s[96], n;
    if (widget_get_prop_int(c, "_q2_group", 0))
        n = wide_text(s, 96, tr("Tether options"));
    else {
        const unsigned *t = widget_count_children(c) ? widget_get_text(widget_get_child(c, 0)) : 0;
        for (n = 0; t && t[n] && n < 95; ++n) s[n] = t[n];
    }
    if (!n) return;
    int room = SHEET_CHIN_W - 2 * SHEET_CHIN_PAD - SHEET_DOWN_W - SHEET_CHIN_GAP;
    canvas_set_font(canvas, (const char *)0, 13);
    while (n > 1 && canvas_measure_text(canvas, s, n) > room) s[--n - 1] = 0x2026;
    s[n] = 0;
    int tw = (int)(canvas_measure_text(canvas, s, n) + 1.5f),
        w = 2 * SHEET_CHIN_PAD + SHEET_DOWN_W + SHEET_CHIN_GAP + tw;
    rect_t pill = { card->x + (card->w - w) / 2, card->y + card->h - SHEET_CHIN_UP, w,
                    SHEET_CHIN_H },
           r = { pill.x + SHEET_CHIN_PAD + SHEET_DOWN_W + SHEET_CHIN_GAP, pill.y, tw, pill.h };
    round_fill(canvas, &pill, SHEET_LN, SHEET_CHIN_H / 2);
    paint_art(list, canvas, FLAT_ART "sheet_down", pill.x + SHEET_CHIN_PAD,
              pill.y + (SHEET_CHIN_H - SHEET_DOWN_H) / 2);
    final_text(canvas, (const char *)0, s, &r, 13, 0xff000000u | SHEET_T2);
}
/* hold_paint's for a sheet (1, else 0): before the dialog's children (over 0) the scrim, the sheet,
 * its head's rule, the cover and the line; after them (over 1) its 1 px ring */
int hold_sheet_paint(widget_t *dialog, canvas_t *canvas, widget_t *nav, widget_t *list, int over) {
    if (!hold_sheet()) return 0;
    rect_t card = { I(nav, W_X), I(nav, W_Y), I(nav, W_W),
                    SHEET_HEAD + SHEET_GAP + I(list, W_H) + SHEET_PAD };
    if (over) {
        rect_t ring = { card.x - 1, card.y - 1, card.w + 2, card.h + 2 };
        static const unsigned char ring_r[4] = { SHEET_R + 1, SHEET_R + 1, SHEET_R_FOOT + 1,
                                                 SHEET_R_FOOT + 1 };
        corners_ring(canvas, &ring, 0xff000000u | SHEET_LN, ring_r);
        return 1;
    }
    rect_t page = { 0, 0, 375, 320 };
    fill_box(canvas, &page, 0x99000000u, 0); /* the page dimmed: black at 60% */
    static const unsigned char card_r[4] = { SHEET_R, SHEET_R, SHEET_R_FOOT, SHEET_R_FOOT };
    corners_fill(canvas, &card, SHEET_BG, card_r);
    bar_rect(canvas, RGBA(SHEET_LN), card.x, card.y + SHEET_HEAD - 1, card.w, 1);
    sheet_chin(canvas, &card, list);
    if (qm_choosing()) return 1;
    coverflow_cover_paint(canvas, qm.qm_cover, card.x + SHEET_COVER_X,
                          card.y + (SHEET_HEAD - SHEET_COVER) / 2, SHEET_COVER, 5, SHEET_BG);
    unsigned s[160], n = wide_text(s, 160, qm.qm_line);
    int x = card.x + SHEET_COVER_X + SHEET_COVER + 10, w = card.x + card.w - 14 - x;
    if (!n) return 1;
    canvas_set_font(canvas, (const char *)0, 12);
    while (n > 1 && canvas_measure_text(canvas, s, n) > w) s[--n - 1] = 0x2026;
    s[n] = 0;
    rect_t r = { x, card.y + (SHEET_HEAD - 36) / 2 + 19 + 2,
                 (int)(canvas_measure_text(canvas, s, n) + 1.5f), 15 };
    final_text(canvas, (const char *)0, s, &r, 12, 0xff000000u | SHEET_T2);
    return 1;
}
/* From ringnav_paint_bg: a sheet's row w, its option's icon from its ground; none for a choice or
 * an option the design draws none for. A row from the first one not whole (sheet_cut) on draws
 * nothing: the canvas's clip ends above it, for its own children and the rows after it, until the
 * scroll puts its clip back; and the chin follows what it names. */
void hold_sheet_row(widget_t *w, canvas_t *canvas) {
    widget_t *view = hold_sheet() ? sheet_view() : (void *)0;
    if (!w || !view || P(w, W_PARENT) != view || !P(canvas, CANVAS_LCD)) return;
    int top, off = widget_get_prop_int(view, "yoffset", 0);
    widget_t *cut = sheet_cut(view, I(P(view, W_PARENT), W_H), &top);
    if (cut != qm.qm_chin && !qm.qm_chin_timer)
        qm.qm_chin_timer = timer_add(chin_due, (void *)0, 0);
    if (cut && I(w, W_Y) - off >= top) {
        rect_t clip;
        canvas_get_clip_rect(canvas, &clip);
        int end = I(canvas, CANVAS_Y) + top - (I(w, W_Y) - off); /* the cut's row on the screen */
        if (clip.y + clip.h > end) clip.h = end > clip.y ? end - clip.y : 0;
        canvas_set_clip_rect(canvas, &clip);
        return;
    }
    static const char *const icons[] = {
        [QA_NEXT] = "next",
        [QA_ADD] = "queue",
        [QA_SHUFFLE] = "shuffle",
        [QA_FAV] = "heart",
        [QA_UNFAV] = "heart",
        [QA_PLAYLIST] = "playlist",
        [QA_ALBUM] = "album",
        [QA_ARTIST] = "artist",
        [QA_ADV_SHUFFLE] = "shuffle",
        [QA_REPEAT] = "repeat",
        [QA_RESUME] = "play",
        [QA_FOLDER] = "folder",
        [QA_NEW_PLAYLIST] = "playlist",
    };
    unsigned act = (unsigned)widget_get_prop_int(w, "_q2_act", 0);
    /* the Tether options' label, its letters spaced */
    if (widget_get_prop_int(w, "_q2_group", 0)) {
        unsigned s[16], n = wide_text(s, 16, "TETHER");
        float x = SHEET_GROUP_X;
        canvas_set_font(canvas, "bold", 11);
        for (unsigned i = 0; i < n; ++i) {
            float k = canvas_measure_text(canvas, s + i, 1);
            unsigned c[2] = { s[i], 0 };
            rect_t r = { (int)(x + 0.5f), 0, (int)(k + 1.5f), SHEET_GROUP + 6 }; /* 32 px line */
            final_text(canvas, "bold", c, &r, 11, 0xff000000u | SHEET_T3);
            x += k + 1.1f;
        }
        return;
    }
    char name[32];
    if (act == QA_TETHER_REMOVE) /* the design's red, final */
        tk_snprintf(name, sizeof name, FLAT_ART "sheet_trash");
    else if (act == QA_TETHER_KEEP) /* stock's red: the accent */
        tk_snprintf(name, sizeof name, "sheet_undo_on");
    else if (act < sizeof icons / sizeof *icons && icons[act])
        tk_snprintf(name, sizeof name, FLAT_ART "sheet_%s", icons[act]);
    else
        return;
    paint_art(w, canvas, name, SHEET_ICON_X, (I(w, W_H) - 18) / 2);
}
/* paint_selection's for w, a sheet's rows: the selected row's card r (the row) as the design's,
 * its colour; 0 for any other list */
unsigned hold_sheet_sel(widget_t *w, rect_t *r, int *radius) {
    if (!st.qm_dialog || !hold_sheet() || !w || window_of(w) != st.qm_dialog) return 0;
    r->x += SHEET_SEL_IN, r->w -= 2 * SHEET_SEL_IN;
    *radius = SHEET_SEL_R;
    return SHEET_S3;
}
/* The Tether options' item for r, into qm.qm_tether: a song's file; a folder row's folder; an
 * album's folder when all its songs are in one (each ending in /). journal_managed says whether the
 * desktop placed it. */
static const char *tether_item(void *r, int song) {
    char *out = qm.qm_tether;
    const char *p = song ? P(r, REC_PATH) : (const char *)0;
    out[0] = 0;
    if (access("/mnt/data/tether/managed", 0)) return out; /* nothing placed: no album's walk */
    if (p)
        tk_snprintf(out, sizeof qm.qm_tether, "%s", p);
    else if (qm.qm_kind == QM_FOLDER) {
        if ((unsigned)tk_snprintf(out, sizeof qm.qm_tether, "%s/%s/", (const char *)g_folder_path,
                                  (const char *)P(r, REC_NAME)) >= sizeof qm.qm_tether)
            out[0] = 0; /* cut: another folder's path */
    } else if (qm.qm_kind == QM_ALBUM || qm.qm_kind == QM_COVERALBUM) {
        void *songs = qm_collect(r);
        unsigned k = 0;
        for (unsigned i = 0; songs && i < deque_size(songs); ++i) {
            const char *s = P(deque_at(songs, i), REC_PATH), *slash = s ? strrchr(s, '/') : 0;
            unsigned n = slash ? (unsigned)(slash - s) + 1 : 0;
            if (!n || n >= sizeof qm.qm_tether || (k && (n != k || strncmp(out, s, n)))) {
                k = 0; /* none, or a second folder: no folder of its own */
                break;
            }
            if (!k) memcpy(out, s, n), out[n] = 0, k = n;
        }
        if (!k) out[0] = 0;
        if (songs) deque_destroy(songs);
    }
    return out;
}

/* The title loops, as Now Playing's; stock's sortselect title doesn't. Its holds at its start and
 * end are every label's (ringnav_hscroll_start, ringnav_hscroll_lull). */
static void qm_title(widget_t *dialog, const char *s) {
    widget_t *title = widget_lookup(dialog, "scrlabel_title", 1);
    widget_set_prop_int(title, "loop", 1);
    widget_set_text_utf8(title, s);
}
static int qm_open(const void *unused) {
    qm.qm_timer = 0;
    widget_t *wm = window_manager(), *page = window_manager_get_top_window(wm);
    int setting = qm.set_pick != 0 && usable() && !window_manager_is_animating(wm);
    void *r = !setting && usable() && !window_manager_is_animating(wm) ? qm_record() : (void *)0;
    if (!r && !setting) return 0;
    navigator_to("dialog/sortselect_dialog");
    widget_t *dialog = window_manager_get_top_window(wm);
    if (dialog == page) return 0;
    qm.qm_page = page;
    if (tk_strcmp(widget_get_prop_str(dialog, "name", ""), "sortselect_dialog")) {
        window_close(dialog);
        return 0;
    }
    /* The Play hold is a button, as Centre and Return: it ends a click's touch hiding
     * (hide_outline). A choice opens from a row's click, which may be a tap. */
    if (!qm_choosing()) st.touch_mode = 0;
    widget_t *back = widget_lookup(dialog, "img_return", 1),
             *view = widget_lookup(dialog, "scroll_view", 1);
    widget_off_by_func(dialog, EVT_KEY_UP, (void *)SORTSELECT_KEYUP, dialog);
    widget_off_by_func(back, EVT_CLICK, (void *)SORTSELECT_CLOSE, dialog);
    widget_on(dialog, EVT_KEY_UP, qm_back, dialog);
    widget_on(back, EVT_CLICK, qm_back, dialog);
    widget_on(dialog, EVT_DESTROY, qm_gone, dialog);
    if (setting) { /* a settings row's choices, the one set marked (choice_sheet) */
        qm_title(dialog, qm.set_title);
        *qm.qm_line = 0;
        widget_destroy_children(view);
        int row = hold_row(), w = hold_w();
        for (int i = 0; i < qm.set_n; ++i) {
            widget_t *item = list_item_create(view, 0, i * row, w, row);
            widget_use_style(item, "s_listitem_black");
            widget_t *label = hscroll_label_create(item, 30, 0, 310, row);
            widget_use_style(label, "s_scrlabel_white24l");
            widget_set_text_utf8(label, qm.set_names[i]);
            hold_label(item, label);
            if (i == qm.set_cur)
                image_base_set_image(image_create(item, w - 35, 0, 24, row), "select");
            widget_on(item, EVT_CLICK, qm_pick, (void *)(long)(100 + i));
        }
        widget_set_prop_int(view, "virtual_h", qm.set_n * row);
        hold_open(dialog, qm.set_n, qm.set_n * row);
        st.qm_dialog = dialog;
        ringnav_select(view, qm.set_cur, qm.set_n);
        return 0;
    }
    if (qm.qm_choice) {
        /* stock's play modes, its category named as Group by sets it (album or folder) */
        static const char *const shuffle[2][5] = {
            { N_("Off"), N_("All Songs"), N_("Songs in Album"), N_("Albums"),
              N_("Albums and Songs") },
            { N_("Off"), N_("All Songs"), N_("Songs in Folder"), N_("Folders"),
              N_("Folders and Songs") }
        };
        static const char *const repeat[2][6] = {
            { N_("Play One Song"), N_("Play One Album"), N_("Play All"), N_("Repeat Song"),
              N_("Repeat Album"), N_("Repeat All") },
            { N_("Play One Song"), N_("Play One Folder"), N_("Play All"), N_("Repeat Song"),
              N_("Repeat Folder"), N_("Repeat All") }
        };
        static const char *const groups[] = { N_("Album"), N_("Folder") };
        int kind = qm.qm_choice - 1,
            count = kind == 0   ? 5
                    : kind == 1 ? 6
                                : 2,
            folder = playback_option(2);
        const char *const *names = kind == 0   ? shuffle[folder]
                                   : kind == 1 ? repeat[folder]
                                               : groups;
        qm_title(dialog, kind == 0 ? tr("Shuffle") : kind == 1 ? tr("Repeat") : tr("Group by"));
        *qm.qm_line = 0; /* a sheet's head: the choice's name alone */
        widget_destroy_children(view);
        int row = hold_row(), w = hold_w();
        for (int i = 0; i < count; ++i) {
            widget_t *item = list_item_create(view, 0, i * row, w, row);
            widget_use_style(item, "s_listitem_black");
            widget_t *label = hscroll_label_create(item, 30, 0, 310, row);
            widget_use_style(label, "s_scrlabel_white24l");
            widget_set_text_utf8(label, tr(names[i]));
            hold_label(item, label);
            if (i == playback_option(kind))
                image_base_set_image(image_create(item, w - 35, 0, 24, row), "select");
            widget_on(item, EVT_CLICK, qm_pick, (void *)(long)(100 + i));
        }
        widget_set_prop_int(view, "virtual_h", count * row);
        hold_open(dialog, count, count * row);
        st.qm_dialog = dialog;
        ringnav_select(view, playback_option(kind), count);
        return 0;
    }
    unsigned cls = qm.qm_cls;
    int song = qm.qm_kind == QM_SONG || qm.qm_kind == QM_COVERFLOW || qm.qm_kind == QM_PLAYING;
    const char *album = P(r, REC_ALBUM), *artist = P(r, REC_ARTIST);
    /* a song by its title: the player's parse names a folder play's untagged record */
    char name[512];
    const char *tag = song ? now_tag(r, REC_TITLE) : (void *)0;
    const char *title = (qm.qm_kind == QM_ALBUM || qm.qm_kind == QM_COVERALBUM) ? album
                        : qm.qm_kind == QM_GROUP ? P(r, qm_by[(cls & 0xf) - 4])
                        : tag && *tag            ? tag
                        : song                   ? track_name(name, sizeof name, r)
                                                 : P(r, REC_NAME);
    if (qm.qm_kind == QM_PLAYLIST && *qm.qm_name) title = qm.qm_name;
    qm_title(dialog, title ? title : "");
    sheet_head(r, song);
    widget_destroy_children(view);
    /* Songs favourite, as stock's heart, and go to their album and artist; collections shuffle.
     * Go to is left out where its single-instance page is already open, or the album is the page.
     */
    unsigned char acts[20], n = 0;
    /* Shuffle Albums/Folders only: skipping the group comes first */
    int group_first = qm.qm_kind == QM_PLAYING && playback_option(0) >= 3;
    /* Rate (the heart's hold) follows Next/Previous album */
    if (group_first) acts[n++] = QA_NEXT_GROUP, acts[n++] = QA_PREV_GROUP;
    if (group_first && st.rate_win) acts[n++] = QA_RATE;
    int at, off; /* a spoken CUE book's saved place, from any of its tracks */
    if (qm.qm_kind == QM_SONG && book_place(qm_list(), r, &at, &off)) acts[n++] = QA_RESUME;
    acts[n++] = QA_NEXT;
    acts[n++] = QA_ADD;
    if (qm.qm_kind == QM_PLAYING) {
        if (chapter_file(r)) acts[n++] = QA_CHAPTERS;
        acts[n++] = QA_QUEUE;
    }
    if (!song) acts[n++] = QA_SHUFFLE;
    if (song) acts[n++] = checkFavExist(r) ? QA_UNFAV : QA_FAV;
    /* an album's own hearts, 5 its favourite */
    unsigned aid = song ? 0 : qm_album_id(r);
    int album_hearts = aid ? rate_kept(1, aid) : 0;
    if (aid) acts[n++] = album_hearts == 5 ? QA_UNFAV : QA_FAV, acts[n++] = QA_RATE;
    if (qm.qm_kind < QM_COVERFLOW || qm.qm_kind == QM_PLAYING || qm.qm_kind == QM_COVERALBUM)
        acts[n++] = QA_PLAYLIST;
    if ((qm.qm_kind == QM_SONG || qm.qm_kind == QM_PLAYING) && album && *album &&
        (cls & 0xfff0) != 0xff10 && !navigator_window_is_exist("playerjumpinfo_page") &&
        !coverflow_shows_album(r))
        acts[n++] = QA_ALBUM;
    if ((song || cls == CLASS_ALBUMS) && artist && *artist &&
        !navigator_window_is_exist("artistinfo_page"))
        acts[n++] = QA_ARTIST;
    /* ponytail: hidden while a folder_page is open (as Go to's single-instance pages), so a folder
     * play's Now Playing has none; Back reaches that folder_page instead. */
    if (song && !navigator_window_is_exist("folder_page") && song_folder(r, st.go_folder))
        acts[n++] = QA_FOLDER;
    if (qm.qm_kind == QM_PLAYING) {
        acts[n++] = QA_ADV_SHUFFLE;
        acts[n++] = QA_REPEAT;
        acts[n++] = QA_GROUP;
        if (!group_first && st.rate_win) acts[n++] = QA_RATE;
        if (np_more()) acts[n++] = QA_MORE; /* last: Now Playing's own menu */
    }
    if (qm.qm_kind == QM_PLAYLIST) acts[n++] = QA_MORE; /* its dots' page */
    /* the list's own New, which its covers hide */
    if (qm.qm_kind == QM_PLAYLIST && coverflow_playlist(page)) acts[n++] = QA_NEW_PLAYLIST;
    /* a song, album or folder the Tether desktop placed: asked to leave at the next sync, or to
     * stay after all; after the rest, under the sheet's TETHER label */
    int tether = hold_sheet() ? journal_managed(tether_item(r, song)) : 0, group = n;
    if (tether) acts[n++] = tether == 2 ? QA_TETHER_KEEP : QA_TETHER_REMOVE;
    static const char *const rows[] = { N_("Play Next"),
                                        N_("Add to Queue"),
                                        N_("Shuffle"),
                                        N_("Add to Favourites"),
                                        N_("Remove from Favourites"),
                                        N_("Add to Playlist"),
                                        N_("Go to Album"),
                                        N_("Go to Artist"),
                                        N_("Shuffle"),
                                        N_("Repeat"),
                                        N_("Group by"),
                                        N_("Next Album"),
                                        N_("Previous Album"),
                                        N_("Rate"),
                                        N_("Resume"),
                                        N_("View Queue"),
                                        N_("Go to Folder"),
                                        N_("Chapters"),
                                        N_("More…"),
                                        N_("New Playlist"),
                                        N_("Remove at Next Sync"),
                                        N_("Keep After All") };
    char rated[128];
    /* stock sortselect row styles */
    int pitch = hold_row(), y = 0;
    for (int i = 0; i < n; ++i) {
        if (tether && i == group) { /* a label, not a row: no click, so the wheel passes it */
            widget_t *label = list_item_create(view, 0, y, hold_w(), SHEET_GROUP);
            widget_use_style(label, "s_listitem_black");
            widget_set_prop_int(label, "style:normal:bg_color", 0);
            widget_set_prop_int(label, "_q2_group", 1); /* hold_sheet_row paints it */
            y += SHEET_GROUP;
        }
        widget_t *item = list_item_create(view, 0, y, hold_w(), pitch);
        y += pitch;
        widget_use_style(item, "s_listitem_black");
        widget_t *label = hscroll_label_create(item, 30, 0, 266, pitch);
        widget_use_style(label, "s_scrlabel_white24l");
        if (acts[i] == QA_RATE) {
            int h = aid ? album_hearts : checkFavExist(r) ? 5 : rate_kept(0, listen_key(r));
            const char *row = aid ? tr("Rate Album") : tr("Rate");
            char hs[16];
            tk_snprintf(rated, sizeof rated, h ? "%s  %s" : "%s", row, hearts_text(hs, h));
        }
        widget_set_text_utf8(
            label, acts[i] == QA_RATE ? rated
                   : acts[i] == QA_GROUP
                       ? (playback_option(2) ? tr("Group by: Folder") : tr("Group by: Album"))
                   : acts[i] == QA_NEXT_GROUP && playback_option(2) ? tr("Next Folder")
                   : acts[i] == QA_PREV_GROUP && playback_option(2) ? tr("Previous Folder")
                                                                    : tr(rows[acts[i] - 1]));
        hold_label(item, label);
        if (acts[i] == QA_TETHER_REMOVE) /* in red, as its icon */
            widget_set_prop_int(label, "style:normal:text_color", (int)(0xff000000u | SHEET_RED));
        widget_set_prop_int(item, "_q2_act", acts[i]); /* a sheet's icon (hold_sheet_row) */
        widget_on(item, EVT_CLICK, qm_pick, (void *)(long)acts[i]);
    }
    widget_set_prop_int(view, "virtual_h", y);
    hold_open(dialog, n, y);
    st.qm_dialog = dialog;
    return 0;
}

/* A playlist's hold, from its row or its cover: the list's own menu, at its index in the live list
 * (p_deque_playlist), which its More page takes. A cover's title is the name the covers show: the
 * live list keeps a renamed one's old name until its page is on top again. */
static int qm_list_hold(unsigned at, char *key, void *cover) {
    void *lists = P(p_deque_playlist, 0);
    void *r = lists && at < deque_size(lists) ? deque_at(lists, at) : 0;
    if (!key || !r || !(qm.qm_timer = timer_add(qm_open, (void *)0, 0))) return 0;
    qm.qm_kind = QM_PLAYLIST;
    const char *name = cover ? P(cover, REC_TITLE) : 0;
    tk_snprintf(qm.qm_name, sizeof qm.qm_name, "%s", name ? name : "");
    qm.qm_cls = 0xf001; /* its songs load as a song list, as Shuffle's (play_folder) */
    st.qm_idx = at;
    st.qm_rows = deque_size(lists);
    qm.qm_hash = rec_hash(r);
    return hold_taken(key);
}

/* The hold: the same gates and row as a centre press, over the stock showlist or Coverflow's
 * own tracks (row count checked), or the album at the centre of Coverflow's covers. Everything
 * else stays stock. */
int qm_hold(void) {
    qm.qm_choice = 0;
    widget_t *wm = window_manager(), *top = window_manager_get_top_window(wm);
    const char *name = top ? widget_get_prop_str(top, "name", "") : "";
    int playing = !tk_strcmp(name, "playing_page");
    if (st.rate_on && top == st.rate_on) { /* the picker's: the hold and its release do nothing */
        return hold_taken(play_key());
    }
    if (st.qm_dialog || qm.qm_timer || st.qm_playlist || !usable() ||
        (!playing && !allowed_top(top)) || window_manager_is_animating(wm) || pointer_down() ||
        airplayGetFlag() == 2 || g_navbar_status)
        return 0;
    if (playing) {
        unsigned at, n, type = (unsigned)MCL(MCL_TYPE);
        void *r = queue_now(&at, &n), *q = P(mcl_pdeqplaylist, 0);
        char *key = play_key();
        if (!r || !key || (type != 1 && (type & 0xf000) != 0xf000) ||
            !(qm.qm_timer = timer_add(qm_open, 0, 0)))
            return 0;
        qm.qm_kind = QM_PLAYING;
        qm.qm_cls = 0xf001;
        qm.qm_queue = q;
        st.qm_idx = at;
        st.qm_rows = n;
        qm.qm_hash = rec_hash(r);
        qm.qm_queue_hash = queue_hash(q);
        return hold_taken(key);
    }
    int kind = contexts[context_id(name)].kind;
    void *album = coverflow_album(top), *cover = coverflow_playlist(top);
    char *key = play_key();
    if (cover)
        return qm_list_hold(playlist_index(I(cover, REC_DISC)), key, cover); /* by its cd_num */
    if (album) {
        if (!key || !(qm.qm_timer = timer_add(qm_open, (void *)0, 0))) return 0;
        qm.qm_kind = QM_COVERALBUM;
        qm.qm_cls = CLASS_ALBUMS;
        qm.qm_hash = rec_hash(album);
        return hold_taken(key);
    }
    void *list = page_tracks(top);
    int coverflow = list != 0;
    widget_t *w = surface_under(top, (void *)0, (void *)0, 0);
    if ((!coverflow && kind < CTX_FOLDER) || !w || !load(&g_menu, w, 1) || g_menu.ctx < 0 ||
        g_menu.kind == 3)
        return 0;
    int cur = reconcile(&g_menu, !moving(&g_menu));
    if (cur < 0) return 0;
    /* A playlist row's hold queues its songs; More… opens the page its trailing dots do. The Add
     * to Playlist picker shares playlist_page's name and keeps stock's hold: its add mode tells
     * the two apart, as the showlist under it is another page's. */
    if (!tk_strcmp(name, "playlist_page") && widget_get_prop_int(top, PL_MODE, 0)) return 0;
    if (!tk_strcmp(name, "playlist_page")) {
        /* The row's index counts Import and Export; its dots' name carries the playlist's. */
        widget_t *more = more_image(g_menu.at[cur]);
        return qm_list_hold((unsigned)atoi(more ? widget_get_prop_str(more, "name", "") + 8 : "-1"),
                            key, 0);
    }
    if (!coverflow) list = P(p_deque_showlist, 0);
    if (!list || deque_size(list) != (unsigned)g_menu.rows) return 0;
    void *r = deque_at(list, g_menu.id[cur]);
    /* An artist's tabs reload the showlist with load_localartist_list, which sets classinfo +0
     * (0xff07 songs, 0xff01 albums) but not g_class_type. */
    unsigned cls = (unsigned)(tk_strcmp(name, "artistinfo_page") ? I(g_class_type, 0)
                                                                 : I(g_local_classinfo_save, 0));
    if (!r || !key) return 0;
    qm.qm_kind = I(r, REC_TYPE) == 8 ? QM_SONG : 0;
    if (coverflow) {
        if (qm.qm_kind) qm.qm_kind = QM_COVERFLOW;
    } else if (kind == CTX_FOLDER) {
        if (I(r, REC_TYPE) == 4) qm.qm_kind = QM_FOLDER;
    } else if (cls == CLASS_ALBUMS || (cls >= CLASS_ARTIST_ALBUMS && cls <= 0xff03))
        qm.qm_kind = QM_ALBUM; /* all albums, and an artist's, composer's or genre's */
    else if (cls >= 0xf004 && cls <= 0xf006)
        qm.qm_kind = QM_GROUP; /* artist, composer and genre lists */
    if (!qm.qm_kind || !(qm.qm_timer = timer_add(qm_open, (void *)0, 0))) return 0;
    qm.qm_cls = cls;
    st.qm_idx = (unsigned)g_menu.id[cur];
    st.qm_rows = (unsigned)g_menu.rows;
    qm.qm_hash = rec_hash(r);
    qm.qm_browse = browse_hash();
    return hold_taken(key);
}

/* A settings row's choices as the sheet (settings_pages.c): title its name, the n names (each
 * kept while the sheet shows), cur the one set; a pick closes it and runs pick with its index.
 * Opens from the click's loop pass after this one, as the hold's menu does. */
int choice_sheet(const char *title, const char *const *names, int n, int cur, void (*pick)(int)) {
    if (!hold_sheet() || st.qm_dialog || qm.qm_timer || n <= 0 || !pick) return 0;
    qm.qm_choice = 0;
    qm.set_title = title, qm.set_names = names, qm.set_n = n, qm.set_cur = cur, qm.set_pick = pick;
    if (!(qm.qm_timer = timer_add(qm_open, (void *)0, 0))) qm.set_pick = 0;
    return qm.set_pick != 0;
}
