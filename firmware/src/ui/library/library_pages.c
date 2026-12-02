/* The library's pages: albums, artists, lists, Chapters and folders, split out of navigation.c
 * (src/ui/core/navigation.h).
 *
 * Contents, in file order; each section starts under its banner, a box of asterisks:
 * - Boot resume and the Return hold
 * - Play hold, record hashes and class queries
 * - Album art keys and artist pages
 * - Library lists
 * - Toast and page closers
 * - Play counts and Chapters
 * - Folders, USB mode and About
 */
#include "ui/core/navigation.h"
#include "ui/library/playlist_art.h"

/***************************************************************************************************
 * Boot resume and the Return hold
 **************************************************************************************************/

/* Replaces home_page_init's boot resume, navigator_to_with_context("playing_page", ctx) with ctx
 * {queue, index, class, mode}. Car mode (mode 2, plays) keeps that call; otherwise this is the
 * paused start playing_page_init would make, without the page. Require Output no longer skips
 * the resume (ipod.py nops stock's test): a paused queue plays nothing, and car mode's start is
 * asked here, as the page would (it would refuse and restore nothing), and comes back paused. */
void ringnav_boot(const char *page, const int *ctx) {
    if (ctx[3] == 2 && !check_forbid_play_no_headset(0))
        navigator_to_with_context(page, ctx);
    else if (ctx[2] != 0xff)
        player_start((void *)ctx[0], ctx[1], ctx[2], 3);
}

/* Called by stock long Return and short Return on Home, after their gates.
 * Elsewhere it opens Now Playing over the page, remembered as np_origin; on Now Playing it goes
 * back to that page while it lies right under it, else Home. With Hold Return: Home it goes Home
 * from any page but Home itself, where it still opens Now Playing.
 * Over Quick Settings the hold closes it, as Return does (ringnav), and acts on the page under it
 * once it has gone (quick_poll): Now Playing opened over the dialog left it open underneath, and
 * stock's pull-down starts none while one is (g_dropdown_menu_state), so Now Playing had no Quick
 * Settings until Return had gone back to the one left open and closed it (#303). Over a prompt it
 * cancels it.
 * ponytail: every way leaves the latch to the stock release filter, as stock's own Home call here
 * did: the hold's key-up, where it reaches the filter, is swallowed there; clearing it let that
 * release act on Home, and since V1.34 go straight back from the Now Playing it had opened (#303).
 * A release that never arrives leaves it for chord_gate's next press to clear. */
int compact_now_playing(void) {
    pull_cancel();
    drop_input();
    widget_t *wm = window_manager();
    widget_t *top = window_manager_get_top_window(wm);
    fx_cancel();
    if (usable() && top && !window_manager_is_animating(wm)) {
        const char *name = widget_get_prop_str(top, "name", "");
        if (!tk_strcmp(name, "statusbar_dialog")) {
            if (!dialog_quit(top, 0)) st.qs_hold = (unsigned)time_now_ms(); /* not one refused */
            return 0;
        }
        /* A prompt (Shut Down? and ours) is usable, but Now Playing opened under its modal loop
         * and the prompt came back over it: a second Shut Down? (#303). The hold cancels it, as
         * the prompt's own Return does (dialog_quit 4, 0x499bdc). */
        if (!tk_strcmp(name, "confirminfo_dialog")) {
            dialog_quit(top, 4);
            return 0;
        }
        pod_settings();
        if (st.hold_home && tk_strcmp(name, "home_page")) {
            st.np_origin = (void *)0;
            navigator_back_to_home();
        } else if (!tk_strcmp(name, "playing_page")) {
            /* ponytail: np_origin is only compared, never followed; a reused address goes Back
             * instead of Home */
            unsigned n = st.np_origin ? widget_count_children(wm) : 0;
            int back = n >= 2 && widget_get_child(wm, n - 1) == top &&
                       widget_get_child(wm, n - 2) == st.np_origin;
            st.np_origin = (void *)0;
            if (back)
                navigator_back();
            else
                navigator_back_to_home();
        } else if (queue_loaded()) { /* nothing loaded: no Now Playing to look at */
            static const int context[4] = { 0, 0, 0xff, 2 };
            st.np_origin = top;
            navigator_switch_to_with_context("playing_page", context, 0);
        }
    }
    return 0;
}

/***************************************************************************************************
 * Play hold, record hashes and class queries
 **************************************************************************************************/

/* Play/Pause's entry in the window manager's key states (the queue menu's hold), else 0. */
char *play_key(void) {
    char *s = window_manager_get_input_device_status(window_manager());
    for (int i = 0; s && i < INPUT_KEY_COUNT; ++i)
        if (I(s, INPUT_KEYS + i * INPUT_KEY_SIZE) == KEY_PLAY)
            return s + INPUT_KEYS + i * INPUT_KEY_SIZE;
    return (char *)0;
}

/* A Play/Pause hold taken: its press is the latch, and the key is swallowed. */
int hold_taken(const void *key) {
    if (key) st.qm_press = *(const unsigned long long *)((const char *)key + INPUT_KEY_TIME);
    drop_input();
    return 1;
}

/* Any Play/Pause release ends the latch; only the held press itself is swallowed. */
int hold_released(void) {
    char *k = play_key();
    int held = k && st.qm_press && *(unsigned long long *)(k + INPUT_KEY_TIME) == st.qm_press;
    st.qm_press = 0;
    return held;
}

/* A record's fields from REC_NAME to last, and its CUE range: to REC_PATH its identity, to
 * REC_ARTIST its tags too. */
static unsigned rec_hash_to(void *r, int last) {
    unsigned h = FNV_SEED;
    for (int o = REC_NAME; o <= last; o += 4) h = fnv(h, P(r, o));
    return hash_bytes(h, (const unsigned char *)r + REC_CUE_START, 8);
}
/* The row a hold menu is on: an album row (a cover's) or a playlist's is told apart by its tags. */
unsigned rec_hash(void *r) { return rec_hash_to(r, REC_ARTIST); }

/* A queue's identity: its records' names, paths and CUE ranges, not their tags, which card_tags
 * fills as a song starts (the queue is not changed by that). */
unsigned queue_hash(void *q) {
    unsigned h = FNV_SEED;
    for (unsigned i = 0, n = deque_size(q); i < n; ++i) {
        unsigned r = rec_hash_to(deque_at(q, i), REC_PATH);
        h = hash_bytes(h, (const unsigned char *)&r, sizeof r);
    }
    return h;
}

/* Now Playing's More… (img_more, on both layouts), while that page is open; else 0. */
widget_t *np_more(void) {
    if (st.np_win) return widget_lookup(st.np_win, "img_more", 1);
    return (void *)0;
}

/* An album, artist/composer/genre or folder row: the query stock would run for it, as
 * batch_add_file (0x4ff344) expands each class. Artist 0xf004/0xff01 rows name the artist at +0x18,
 * composer 0xf005/0xff02 at +0x20, genre 0xf006/0xff03 at +0x1c; classinfo +0xa.. flags Unknown. */
const unsigned char qm_by[] = { REC_ARTIST, 0x20, 0x1c };
int class_query(unsigned cls, void *r) {
    unsigned g = (cls & 0xf) - (cls < 0xff00 ? 4 : 1);
    int artist = I(g_artist_type, 0) == 1, id = I(r, REC_ID);
    if (cls == CLASS_ALBUMS) return getMusicByAlbum(id == -1 ? (const char *)0 : P(r, REC_ALBUM));
    if (cls < 0xff00)
        return (g == 2   ? getMusicByGenre
                : g      ? getMusicByComposer
                : artist ? getMusicByAlbumArtist
                         : getMusicBySonger)(id == -1 ? (const char *)0 : P(r, qm_by[g]));
    /* load_album_detaillist 0xff01 -> load_localclass_list 0xff11, and its composer/genre kin */
    return (g == 2   ? getMusicByAlbumAndGenre
            : g      ? getMusicByAlbumAndComposer
            : artist ? getMusicByAlbumAndAlbumSonger
                     : getMusicByAlbumAndSonger)(
        P(r, REC_ALBUM), g_local_classinfo_save[0xa + g] ? (const char *)0 : P(r, qm_by[g]),
        id == -2);
}

/* An Albums row (load_album_detaillist) or Go to album opens its name's songs, 0xff10 with
 * classinfo +0xd the name and +0x10d the artist: r is kept, a copy, to keep its album alone. */
void album_open(void *r) {
    if (st.album) deque_destroy(st.album);
    st.album = 0;
    if (!r || I(r, REC_ID) < 0) return;
    st.album = song_list();
    _deque_push_back(st.album, r);
}
int ringnav_album_detail(int cls, void *r) {
    album_open(cls == CLASS_ALBUMS ? r : 0);
    return stock_detail_trampoline(cls, r);
}
/* The opened album, when the classinfo 0xff10 loads is still its name and artist. */
static void *album_opened(void) {
    const char *info = (const char *)g_local_classinfo_save;
    void *a = st.album ? deque_at(st.album, 0) : 0;
    const char *name = a ? P(a, REC_ALBUM) : 0, *artist = a ? P(a, REC_ARTIST) : 0;
    int same = name && artist && !info[9] && !strcasecmp(info + 0xd, name);
    return same && !strcmp(info + 0x10d, artist) ? a : 0;
}

/***************************************************************************************************
 * Album art keys and artist pages
 **************************************************************************************************/

/* Stock's album art cache, /mnt/mmc/.sldp/<md5 of the name>0.jpg (1.jpg big), keys by name, so
 * split Albums rows of a name shared a cover: theirs adds the album artist, else the album's
 * folder. A name of one album keeps its key and cached art. buf holds 256 bytes, as stock's. */
static int twin(void *o, void *r) {
    const char *x = P(o, REC_ALBUM), *y = P(r, REC_ALBUM);
    return x && !strcasecmp(x, y) && album_cmp(o, r);
}
static const char *art_key(char *buf, void *list, unsigned i) {
    void *r = deque_at(list, i);
    const char *name = P(r, REC_ALBUM), *aa = P(r, REC_ALBUM_ARTIST), *path = P(r, REC_PATH);
    if (!name || !((i && twin(deque_at(list, i - 1), r)) ||
                   (i + 1 < deque_size(list) && twin(deque_at(list, i + 1), r))))
        return name;
    if (aa && *aa)
        snprintf(buf, 256, "%s\x1f%s", name, aa);
    else
        snprintf(buf, 256, "%s\x1f%.*s", name, path ? (int)album_dir(path, 1) : 0,
                 path ? path : "");
    return buf;
}
/* The Albums row renderer's snprintf(buf, 0x100, "%s", album) (0x4a52bc), a2 the row. */
int ringnav_art_name(char *buf, unsigned size, unsigned row, const char *album) {
    char key[256];
    void *list = P(p_deque_showlist, 0);
    return snprintf(buf, size, "%s", row < deque_size(list) ? art_key(key, list, row) : album);
}
/* albumcoverinfo_init's and foldercoverinfo_init's _deque_push_back of each row's cover task
 * (0x4f79c4, 0x4f7b6c): the list's copy (0x5c639c) duplicates the task's name and path, which stock
 * malloc'd for it and never freed. */
void ringnav_cover_push(void *covers, void *task) {
    _deque_push_back(covers, task);
    free(P(task, 4)), free(P(task, 8));
}
/* A list's albumcoverinfo_init: the art thread hashes each cover task's copy of its row's name
 * (+4, read under aclist_mutex): key renames a row's, or returns 0 to keep it. */
static int rename_covers(void *list, const char *(*key)(char *, void *, unsigned)) {
    int result = albumcoverinfo_init(list);
    void *covers = P(pdeq_albumcoverlist, 0);
    char buf[256], *s;
    const char *k;
    pthread_mutex_lock((void *)aclist_mutex);
    for (unsigned i = 0; i < deque_size(list) && i < deque_size(covers); ++i) {
        void *r = deque_at(covers, i);
        char **name = (char **)((char *)r + 4);
        if ((k = key(buf, list, i)) && (s = strdup(k))) {
            if (strcmp(*name, s)) ((unsigned char *)r)[0] = ((unsigned char *)r)[1] = 0;
            free(*name), *name = s;
        }
    }
    pthread_mutex_unlock((void *)aclist_mutex);
    return result;
}
static const char *split_key(char *buf, void *list, unsigned i) {
    return art_key(buf, list, i) == buf ? buf : 0;
}
/* The Albums page's albumcoverinfo_init calls. */
int ringnav_albumcovers(void *list) { return rename_covers(list, split_key); }

/* A job can finish after navigation rebuilt the list: its row number now belongs to another
 * album. Compare the key copied by the worker before setting either cover-ready flag. */
void ringnav_cover_done(int row, int big, const char *key) {
    pthread_mutex_lock((void *)aclist_mutex);
    void *covers = P(pdeq_albumcoverlist, 0);
    if ((unsigned)row < deque_size(covers) && (big == 0 || big == 1)) {
        void *r = deque_at(covers, (unsigned)row);
        const char *name = P(r, 4);
        if (name && key && !strcmp(name, key)) ((unsigned char *)r)[big] = 1;
    }
    pthread_mutex_unlock((void *)aclist_mutex);
}

/* An artist's albums (load_localartist_list 1) group by name too, and a name there is usually one
 * row though another artist's album shares it, so each row takes its album's art_key in the split
 * Albums order: the same-named album in its folder, else by its album artist. ponytail: an album
 * across folders whose album artist isn't the row's keeps stock's key; look up its track's
 * albumsonger by fileurl if that shows. */
static int same_dir(void *a, void *b) {
    const char *x = P(a, REC_PATH), *y = P(b, REC_PATH);
    unsigned n = x ? album_dir(x, 1) : 0;
    return n && y && album_dir(y, 1) == n && !memcmp(x, y, n);
}
/* r's album among all's rows of its name: by folder, else album artist as r's artist; or -1. */
static int artist_album(void *all, void *r) {
    const char *name = P(r, REC_ALBUM), *artist = P(r, REC_ARTIST);
    for (int by_dir = 1; by_dir >= 0; --by_dir)
        for (unsigned j = 0; name && j < deque_size(all); ++j) {
            void *a = deque_at(all, j);
            const char *x = P(a, REC_ALBUM), *aa = P(a, REC_ALBUM_ARTIST);
            if (x && !strcasecmp(x, name) &&
                (by_dir ? same_dir(a, r) : aa && artist && !strcasecmp(aa, artist)))
                return (int)j;
        }
    return -1;
}
extern int coverflow_artist(void *albums);
extern void coverflow_by_year(void *albums);
static int artist_songs(void *unused) {
    return (I(artist_type, 0) == 1 ? getMusicByAlbumArtist : getMusicBySonger)(
        g_local_classinfo_save[0xa] ? (const char *)0
                                    : (const char *)g_local_classinfo_save + 0x10d);
}
/* Split artwork keys use every album of the tab's names, other artists' too; the layout uses only
 * this artist's albums. */
static void *artist_albums(void *all) {
    int n;
    void *songs = staged_music(artist_songs, 0, &n), *out = song_list();
    for (unsigned i = 0; i < deque_size(all); ++i) {
        void *a = deque_at(all, i);
        for (unsigned j = 0; j < deque_size(songs); ++j) {
            void *s = deque_at(songs, j);
            const char *name = P(s, REC_ALBUM);
            if (I(a, REC_ID) < 0 ? !name || !*name : !album_cmp(a, s)) {
                _deque_push_back(out, a);
                break;
            }
        }
    }
    deque_destroy(songs);
    return out;
}
/* The artist page's grid rows in mine's order (artist_albums, by year), as artist_album finds
 * them; rows it misses keep their order after. */
static void artist_order(void *list, void *mine) {
    unsigned n = deque_size(list), m = deque_size(mine);
    int *at = calloc(n + 1, sizeof *at);
    if (!at) return;
    for (unsigned i = 0; i < n; ++i) at[i] = artist_album(mine, deque_at(list, i));
    void *out = song_list();
    for (unsigned k = 0; k <= m; ++k) /* k == m: the unmatched */
        for (unsigned i = 0; i < n; ++i)
            if (k < m ? at[i] == (int)k : at[i] < 0) _deque_push_back(out, deque_at(list, i));
    free(at);
    deque_clear(list);
    deque_assign(list, out);
    deque_destroy(out);
}
static int artist_cf_gone(void *win, event_t *event) {
    if (win == st.art_cf_win) st.art_cf_win = (void *)0;
    if (win == st.art_cf_veil) st.art_cf_veil = (void *)0;
    return 0;
}
/* The page Coverflow is about to cover (an artist's, or Playlists from playlists.c) opens unseen
 * and without its slide, so the list cuts straight to the covers, as Home's Coverflow card does;
 * once they are up it is shown again under them, its slide back for its own Return. */
void cf_veil(widget_t *win, int on) {
    if (on) {
        tk_snprintf(st.art_cf_hint, sizeof st.art_cf_hint, "%s",
                    widget_get_prop_str(win, "anim_hint", ""));
        widget_set_prop_str(win, "anim_hint", "");
    } else
        widget_set_prop_str(win, "anim_hint", st.art_cf_hint);
    widget_set_opacity(win, on ? 0 : 0xff);
}
static int artist_cf_open(const void *unused) {
    widget_t *top = window_manager_get_top_window(window_manager());
    void *all = st.art_cf_list;
    widget_t *veiled = st.art_cf_veil;
    st.art_cf_timer = 0;
    st.art_cf_list = st.art_cf_veil = (void *)0;
    if (veiled && top == veiled && coverflow_artist(all))
        st.art_cf_win = top;
    else
        deque_destroy(all);
    if (veiled) cf_veil(veiled, 0);
    return 0;
}
/* Artist albums: Grid gives the artist page its stock toolbar back, for its multi-select
 * (s_img_mulsel), which iPod hides on the local pages; the tabs move down under it. A toolbar
 * already showing (a reload) is left alone. */
static void artist_bar(void) {
    widget_t *top = window_manager_get_top_window(window_manager()),
             *nav = top ? widget_lookup(top, "view_navbar", 0) : 0,
             *tab = top ? widget_lookup(top, "tab_control", 0) : 0,
             *pages = tab ? widget_lookup(tab, "pages_artistinfo", 0) : 0, *album;
    char h[12], y[12];
    pod_settings();
    if (st.artist_cf || !nav || !pages || widget_get_visible(nav) ||
        tk_strcmp(widget_get_prop_str(top, "name", ""), "artistinfo_page"))
        return;
    int height = I(tab, W_H) - I(nav, W_H), inner = height - I(pages, W_Y);
    widget_set_visible(nav, 1, 0);
    widget_set_enable(nav, 1);
    widget_move_resize(tab, I(tab, W_X), I(nav, W_H), I(tab, W_W), height);
    tk_snprintf(y, sizeof y, "%d", I(pages, W_Y));
    tk_snprintf(h, sizeof h, "%d", inner);
    widget_set_self_layout_params(pages, "0", y, "100%", h);
    if ((album = widget_lookup(pages, "list_view_album", 1))) /* its height is fixed, not 100% */
        widget_move_resize(album, I(album, W_X), I(album, W_Y), I(album, W_W), inner);
    widget_layout(tab);
}
static int artist_list(int tab) {
    int n = stock_artist_trampoline(tab);
    void *list = P(p_deque_showlist, 0), *all;
    /* An artist with no name: its title (the navbar's, the bar's) is the language's "Unknown
     * Artist", as Songs' rows say, not glibc's "(null)" */
    if (!strcmp((const char *)ARTIST_TITLE, "(null)"))
        getFormatString("player_unknown", (char *)ARTIST_TITLE, 0x200);
    artist_bar();
    for (unsigned i = 0; i < st.art_n; ++i) free(st.art_keys[i]);
    free(st.art_keys);
    free(st.art_ids);
    st.art_keys = 0, st.art_ids = 0, st.art_n = 0;
    if (tab != 1 || n <= 0 || !(st.art_keys = calloc((unsigned)n, sizeof(char *)))) return n;
    st.art_ids = calloc((unsigned)n, sizeof *st.art_ids);
    st.art_n = (unsigned)n;
    all = _create_deque("stSongInfo");
    deque_init_copy(all, list);
    coverflow_split_artist(all);
    /* The artist's albums by year (Playback settings' Year order) or A-Z, the grid's rows in
     * theirs. */
    void *mine = artist_albums(all);
    coverflow_by_year(mine);
    artist_order(list, mine);
    for (unsigned i = 0; i < st.art_n && i < deque_size(list); ++i) {
        void *r = deque_at(list, i);
        int j = artist_album(all, r);
        const char *k;
        char buf[256];
        if (j >= 0 && (k = split_key(buf, all, (unsigned)j))) st.art_keys[i] = strdup(k);
        if (j >= 0 && st.art_ids) st.art_ids[i] = album_id(deque_at(all, (unsigned)j));
    }
    /* Artist albums: Coverflow: the albums go to Coverflow once the page is up, once per page,
     * so coming back from it shows the stock grid. */
    pod_settings();
    widget_t *top = window_manager_get_top_window(window_manager());
    if (st.artist_cf && !st.art_cf_list && top && top != st.art_cf_win &&
        !tk_strcmp(widget_get_prop_str(top, "name", ""), "artistinfo_page")) {
        st.art_cf_list = mine, mine = 0;
        st.art_cf_veil = top;
        cf_veil(top, 1);
        widget_on(top, EVT_DESTROY, artist_cf_gone, top);
        rearm(&st.art_cf_timer, artist_cf_open, 0);
    }
    if (mine) deque_destroy(mine);
    deque_destroy(all);
    return n;
}
int ringnav_artist_list(int tab) {
    int saved = library_music;
    library_music = 1;
    int n = artist_list(tab);
    library_music = saved;
    return n;
}
static const char *artist_key(char *buf, void *list, unsigned i) {
    return st.art_keys && list == P(p_deque_showlist, 0) && st.art_n == deque_size(list) &&
                   i < st.art_n
               ? st.art_keys[i]
               : 0;
}
/* The artist page's albums renderer's snprintf of the name (0x4adb4c), a2 the row. */
int ringnav_artist_art_name(char *buf, unsigned size, unsigned row, const char *album) {
    const char *k = artist_key(0, P(p_deque_showlist, 0), row);
    return snprintf(buf, size, "%s", k ? k : album);
}
/* The artist page's albumcoverinfo_init calls. */
int ringnav_artist_covers(void *list) {
    return st.art_keys ? rename_covers(list, artist_key) : albumcoverinfo_init(list);
}
/* The album page's big cover, snprintf of classinfo +0xd (0x4a910c): its Albums row's cover task
 * name, as the thread hashed it, when that is this album's key. */
int ringnav_art_header(char *buf, unsigned size, const char *fmt, const char *album) {
    void *covers = P(pdeq_albumcoverlist, 0);
    unsigned i = (unsigned)I(ALBUMINFO_ROW, 0), n = strlen(album);
    const char *key = i < deque_size(covers) ? P(deque_at(covers, i), 4) : 0;
    return snprintf(buf, size, fmt,
                    key && !strncasecmp(key, album, n) && key[n] == 0x1f ? key : album);
}

/***************************************************************************************************
 * Library lists
 **************************************************************************************************/

/* An empty Library list (Albums, Artists, Composers, Genres): once stock marks its page opened
 * (the "stage" property the window manager sets after the open animation), the page is closed
 * again and the toast says so over the list it came from. Stock opened a black page, and an empty
 * Albums grid's Return then did nothing until a restart (Hold Return: Home, back_to_home, still
 * left it); the cause was not found in the window manager's close path, so the page goes before a
 * Return can reach it, with the forced close that path uses (its toast: "Update Library first" when
 * the library holds no song at all, else the class's "No …"). The page is its class's
 * (g_class_type), on top, whichever of the two list pages shows it, polled every EMPTY_POLL_MS
 * until it opens or stops being on top. */
static int empty_toast(const void *unused) {
    static const char *const none[] = { N_("No albums"), N_("No artists"), N_("No composers"),
                                        N_("No genres") };
    widget_t *wm = window_manager(), *top = window_manager_get_top_window(wm);
    const char *name = top ? widget_get_prop_str(top, "name", "") : "";
    int mine = (!tk_strcmp(name, "album_page") || !tk_strcmp(name, "localclass_page")) &&
               I(g_class_type, 0) == CLASS_ALBUMS + st.empty_kind;
    if (mine && widget_get_prop_int(top, "stage", 0) != WINDOW_STAGE_OPENED) {
        timer_add(empty_toast, (void *)0, EMPTY_POLL_MS);
        return 0;
    }
    if (mine) window_manager_close_window_force(wm, top);
    /* Albums and Artists leave out audiobooks and podcasts, so only a library with no song of any
     * kind (never scanned, or its table not there: -1) is told to update; one probe row, whatever
     * the library's size.
     * ponytail: a failed read (-1) counts as no songs, so a database busy under a scan says Update
     * Library first; era_sql returning sqlite's code would tell busy from no table. */
    toast(library_count("select 1 from songtable limit 1") > 0 ? tr(none[st.empty_kind])
                                                               : tr("Update Library first"));
    return 0;
}

/* Library Artists rows have no head picture, so the name gets its width (compact_row_layout skips
 * hidden siblings). Composers and Genres share the rows, which are rebound, so they show theirs
 * again, and a one-line row (a set without text-row artwork) shows none. */
int ringnav_class_icon(widget_t *row, int i) {
    int artists = I(g_class_type, 0) == 0xf004;
    int shown = !artists && geom(G_TEXT_ART); /* no class icon on a one-line row */
    widget_set_visible(widget_lookup(row, "img_icon", 1), shown, 0);
    return shown ? class_icon(row, i) : 0;
}

/* load_localclass_list: stock fills p_deque_showlist and returns its size (Playlists and Baidu:
 * their own deque's). getAllAlbum,
 * getAllArtist (and its album-artist twin), getAllComposer and getAllGenre end with an Unknown row
 * (id -1) whenever the library has songs; it goes when the query its press runs finds none. Stock
 * clears the staging deque before returning, and so does this. Stock never sets g_artist_type,
 * which picks the album-artist queries for Artists and an artist's albums, so those lists always
 * went by the Artist tag; it follows artist_type, the setting the artist page itself uses.
 * getAllAlbum groups by name alone: Albums is split as Coverflow is (album artist, else folder),
 * and the name's songs an album row opens (0xff10) keep only that album (album_open). An empty
 * list toasts what it lacks. */
/* list_get_img_pic: a song row's format badge (img_flac, img_mp3, ...) by its extension. "null" is
 * stock's no badge, which hides it, as an iPod's rows carry none. */
int ringnav_badge(const char *path, char *out, int size) {
    tk_snprintf(out, (unsigned)size, "null");
    return 0;
}
/* A deque's songs by path and CUE start (listen_key), open addressing at most half full: slot j + 1
 * for record j, so a key's first record in deque order is met first. calloc'd, 0 if that fails. */
unsigned *rec_index(void *songs, unsigned *mask) {
    unsigned n = deque_size(songs), size = 2, *slot;
    while (size < 2 * n) size <<= 1;
    *mask = size - 1;
    if (!(slot = calloc(size, sizeof *slot))) return 0;
    for (unsigned j = 0; j < n; ++j) {
        void *s = deque_at(songs, j);
        if (!P(s, REC_PATH)) continue;
        unsigned h = listen_key(s);
        while (slot[h & *mask]) ++h;
        slot[h & *mask] = j + 1;
    }
    return slot;
}
/* The first of rec_index's songs with r's path and CUE start, else 0. */
void *rec_find(void *songs, const unsigned *slot, unsigned mask, void *r) {
    const char *path = P(r, REC_PATH);
    for (unsigned h = path ? listen_key(r) : 0; path && slot[h & mask]; ++h) {
        void *s = deque_at(songs, slot[h & mask] - 1);
        if (!strcmp(P(s, REC_PATH), path) && I(s, REC_CUE_START) == I(r, REC_CUE_START)) return s;
    }
    return 0;
}
/* My Fav's, Frequent's and Recent's rows are stock's copies of the songs as added or played, some
 * with an empty title though the library has the tag (a song played from Folder): an empty one
 * takes the library's, by path, so it reads as every other list's instead of falling back to its
 * file name and track number. Only the untitled rows' songs are read (songs_by_path).
 * ponytail: still a table scan (O(library)) per list load when any row is untitled; keep the titles
 * across loads if that shows. */
static int untitled(void *r) {
    const char *title = P(r, REC_TITLE);
    return I(r, REC_TYPE) == 8 && !(title && *title) && P(r, REC_PATH);
}
static void fav_titles(void *list, int n) {
    const char **paths = calloc((unsigned)n, sizeof *paths);
    unsigned k = 0, mask = 0, *slot = 0;
    for (int i = 0; paths && i < n; ++i) {
        void *r = deque_at(list, (unsigned)i);
        if (untitled(r)) paths[k++] = P(r, REC_PATH);
    }
    void *songs = k ? songs_by_path(paths, k) : 0;
    free(paths);
    if (songs) slot = rec_index(songs, &mask);
    for (int i = 0; slot && i < n; ++i) {
        void *r = deque_at(list, (unsigned)i), *s;
        char **title = (char **)((char *)r + REC_TITLE), *t;
        if (!untitled(r) || !(s = rec_find(songs, slot, mask, r))) continue;
        const char *lib = P(s, REC_TITLE);
        if (lib && *lib && (t = strdup(lib))) free(*title), *title = t;
    }
    free(slot);
    if (songs) deque_destroy(songs);
}
/* Playlists bypass songtable; filter their displayed copies, never their stored rows (Cover
 * Flow's turned playlist too). */
int music_records(void *list, int discovery) {
    void *music = song_list();
    for (unsigned i = 0; i < deque_size(list); ++i) {
        void *r = deque_at(list, i);
        const char *path = P(r, REC_PATH);
        int hidden = discovery ? library_scope_hidden(path) : spoken(path);
        if (I(r, REC_TYPE) != 8 || !hidden) _deque_push_back(music, r);
    }
    deque_clear(list);
    deque_assign(list, music);
    deque_destroy(music);
    return (int)deque_size(list);
}
/* Library -> Songs (load_localclass_list's default): stock reads into the staging deque and copies
 * that to the showlist, the library held twice; this reads straight into the showlist. */
static int songs_sorted(void *unused) { return getAllMusic(I(g_sort_flag, 0)); }
static int songs_load(void) {
    void *list = P(p_deque_showlist, 0);
    deque_clear(list);
    staged_into(list, songs_sorted, 0);
    deque_clear(P(tools_pdeq_directory, 0)); /* as stock leaves it */
    music_nagvation_title(0xf001);
    return (int)deque_size(list);
}

int ringnav_localclass(int cls) {
    I(g_artist_type, 0) = I(artist_type, 0) == 1;
    int n = albums_again(cls); /* library_lists.c: Albums as its last whole load left it */
    if (n) return n;
    unsigned gen = library_gen, failed = library_failed;
    int saved = library_music;
    library_music = 1;
    n = cls == 0xf001 ? songs_load() : stock_localclass_trampoline(cls);
    void *list = P(p_deque_showlist, 0), *dir = P(tools_pdeq_directory, 0), *a = album_opened();
    if (n > 0 && cls == 0xff20) n = music_records(list, 0);
    /* These stored lists bypass songtable too. Keep Discovery out of their displayed copies,
     * without removing favourites/history or changing explicit playlist and folder queues. */
    if (n > 0 && (cls == 0xf00a || cls == 0xf008 || cls == 0xf007)) n = music_records(list, 1);
    if (n > 0 && cls == 0xff10 && a) album_only(list, a, 0), n = (int)deque_size(list);
    if (n > 0 && cls == CLASS_ALBUMS) n = coverflow_split(list);
    if (n > 0 && (cls == 0xf00a || cls == 0xf008 || cls == 0xf007)) /* My Fav, Frequent, Recent */
        fav_titles(list, n);
    /* an untagged song's row reads its file name without the extension (track_name). Bounded by
     * list's own size: Playlists (0xf00b) counts p_deque_playlist's rows, Baidu's (0xff26) its own.
     */
    for (int i = 0, k = (int)deque_size(list); i < n && i < k; ++i) {
        void *r = deque_at(list, (unsigned)i);
        char buf[512], **title = (char **)((char *)r + REC_TITLE), *t;
        if (I(r, REC_TYPE) != 8 || (*title && **title) ||
            !(t = strdup(track_name(buf, sizeof buf, r) ?: "")))
            continue;
        free(*title), *title = t;
    }
    if (cls < CLASS_ALBUMS || cls > 0xf006) {
        library_music = saved;
        return n;
    }
    if (n > 0 && I(deque_at(list, (unsigned)n - 1), REC_ID) == -1) {
        library_first = 1; /* a song is enough: its query stops at the first (library_query) */
        class_query((unsigned)cls, deque_at(list, (unsigned)n - 1));
        library_first = 0;
        int empty = !deque_size(dir);
        deque_clear(dir);
        if (empty) deque_pop_back(list), n--;
    }
    library_music = saved;
    if (cls == CLASS_ALBUMS) albums_made(n > 0 && failed == library_failed, gen);
    if (n <= 0) { /* say so, not a black page; once the page that loads it is up */
        st.empty_kind = cls - CLASS_ALBUMS;
        timer_add(empty_toast, (void *)0, 0);
    }
    return n;
}

/***************************************************************************************************
 * Toast and page closers
 **************************************************************************************************/

/* A 2 s modal dialog: its loop runs every ringnav_sleep poll again, so a poll clears or latches
 * what it toasts first (logo_poll). */
void toast(const char *text) {
    struct {
        int kind, ms;
        char text[0x400];
    } info = { 1, 2000, { 0 } };
    for (unsigned i = 0; text[i] && i < sizeof info.text - 1; ++i) info.text[i] = text[i];
    ++st.toasts; /* its loop runs the UI's polls, which may toast again */
    navigator_to_with_context("dialog/msginfo_dialog", &info);
    --st.toasts;
}

/* getAllMusic(mode); non-zero music leaves audiobooks and podcasts out, as the Library's Artists
 * and Albums (MUSIC_WHERE). */
static int all_music(void *music, int mode) {
    int saved = library_music;
    library_music = music != 0;
    int n = getAllMusic(mode);
    library_music = saved;
    return n;
}
int all_songs(void *music) { return all_music(music, 0); }
/* Shuffle does not need the expensive pinyin title sort; groups order their tracks themselves. */
int songs_unsorted(void *music) { return all_music(music, 3); }

/* Return for the payload's own pages; each passes page_open its own close. */
int page_keyup(void *ctx, event_t *event) {
    if (I(event, EVENT_KEY) != KEY_RETURN) return 0;
    navigator_back();
    return STOP;
}

/* The close of navigation.c's own page: Chapters. */
static int page_closed(void *ctx, event_t *event) {
    if (ctx == st.ch_page) {
        st.ch_page = 0;
        if (st.ch && !st.ch->done)
            chapters_cancel(st.ch);
        else {
            free(st.ch);
            st.ch = 0;
        }
    }
    return 0;
}

/***************************************************************************************************
 * Play counts and Chapters
 **************************************************************************************************/

/* The saved places read in (blob_load; an earlier release's 32 read short), 0 while unread; fails
 * counts a save's failed reads. */
int spots_load(unsigned *fails) {
    return st.spots_read ||
           (st.spots_read = blob_load(RESUME_FILE, st.spots, sizeof st.spots, fails));
}

/* key's saved place, 0 for none. */
int spot_at(unsigned key) {
    if (!spots_load(0)) return 0;
    for (int i = 0; i < RESUME_SLOTS; i++)
        if (st.spots[i].key == key) return st.spots[i].sec;
    return 0;
}
/* A whole file's saved place, as its next start resumes it (podcasts.c's episodes): 0 for none */
int resume_place(const char *path) {
    return path ? spot_at(fnv(FNV_SEED, (const unsigned char *)path)) : 0;
}

/* The play counts read in (blob_load), 0 while unread; fails counts a save's failed reads. */
int plays_load(unsigned *fails) {
    return st.plays_read ||
           (st.plays_read = blob_load(PLAYS_FILE, st.plays, sizeof st.plays, fails));
}

/* A play count's key: the path's hash, with a CUE track's start mixed in, since a CUE image's
 * tracks share one path. Never 0, which marks a free slot. */
unsigned listen_key(void *r) {
    unsigned key = fnv(FNV_SEED, P(r, REC_PATH));
    int cue = I(r, REC_CUE_START);
    if (cue) key = hash_bytes(key, (const unsigned char *)&cue, sizeof cue);
    return key | !key;
}

/* Chapters are read only while this snapshot is open: an M4B's, or a spoken file's in any format
 * ffmpeg reads them from, such as an MP3 book's ID3 chapters. A spoken CUE track other than an
 * M4B's has none, as before: its sheet lists its chapters. An M4B CUE track's rows are moved to
 * its own clock in chapter_poll. */
int chapter_file(void *r) {
    const char *path = P(r, REC_PATH), *ext = path ? strrchr(path, '.') : 0;
    if (ext && !strcasecmp(ext, ".m4b")) return 1;
    return spoken(path) && !I(r, REC_CUE_START) && !I(r, REC_CUE_END);
}
static int chapter_pick(void *ctx, event_t *event) {
    unsigned i = (unsigned)(long)ctx;
    if (st.ch && st.ch->done && !st.ch->failed && i < (unsigned)st.ch->count &&
        np_track() == st.ch_track && (mclGetPlayStatus() == 2 || mclGetPlayStatus() == 3)) {
        /* Suppress even a resume poll that has not yet settled this track. */
        unsigned at, n;
        void *r = queue_now(&at, &n);
        st.ch_key = listen_key(r);
        st.rs_pending = 0;
        st.rs_go_key = 0;
        st.scrub_track = st.ch_track;
        st.scrub_to = st.ch->rows[i].sec;
        st.scrub = st.scrub_moved = 1;
        if (st.np_win) playing_timer_clear(st.np_win);
        if (st.np_slider) widget_set_prop_int(st.np_slider, "value", st.scrub_to);
        if (st.np_elapsed) clock_text(st.np_elapsed, 0, st.scrub_to);
        scrub_end();
    }
    navigator_back();
    return 0;
}
static int chapter_poll(const void *unused) {
    if (!chapters_poll(st.ch, time_now_ms())) return 8;
    st.ch_timer = 0;
    if (!st.ch_page) {
        free(st.ch);
        st.ch = 0;
        return 0;
    }
    /* ffmpeg's times are the file's; the player's clock and seek start at a CUE track's start. Rows
     * move to the track's clock: the chapter playing at its start shows at 0:00, earlier ones go,
     * and so do those from its end on. Untitled rows keep the file's numbering. */
    int n = 0;
    for (int i = 0; !st.ch->failed && i < st.ch->count; ++i) {
        chapter *c = &st.ch->rows[i];
        int sec = c->sec - st.ch_cue;
        if (st.ch_end && c->sec >= st.ch_end) break;
        if (!*c->title) tk_snprintf(c->title, sizeof c->title, tr("Chapter %d"), i + 1);
        if (st.ch_cue && sec <= 0) {
            n = 0;
            sec = 0;
        }
        if (n != i) st.ch->rows[n] = *c;
        st.ch->rows[n++].sec = sec;
    }
    st.ch->count = n;
    widget_t *view = page_list_or(
        st.ch_page, st.ch_page, tr("Chapters"),
        st.ch->failed ? tr("Could not read chapters") : tr("No embedded chapters"), n, 64);
    int sec = 0, total, current = 0;
    player_playtime_and_length(&sec, &total);
    for (int i = 0; i < n; ++i) {
        char at[32];
        chapter *c = &st.ch->rows[i];
        tk_snprintf(at, sizeof at, "%d:%02d:%02d", c->sec / 3600, c->sec / 60 % 60, c->sec % 60);
        page_row_detail(view, i, c->title, at, chapter_pick);
        if (c->sec <= sec) current = i;
    }
    if (n) ringnav_select(view, current, n);
    return 0;
}
void chapters_open(void *r) {
    if (st.ch || !chapter_file(r)) return;
    if (!mp4_fits(P(r, REC_PATH))) {
        toast(tr("Too long to read chapters on the Q2"));
        return;
    }
    st.ch_track = np_track();
    st.ch_cue = I(r, REC_CUE_START);
    st.ch_end = I(r, REC_CUE_END);
    st.ch = chapters_start(P(r, REC_PATH), time_now_ms());
    if (!st.ch) {
        toast(tr("Could not read chapters"));
        return;
    }
    st.ch_page = page_open("chapters_page", page_closed, page_keyup);
    st.ch_timer = timer_add(chapter_poll, 0, 50);
    if (!st.ch_page || !st.ch_timer) {
        /* No polling timer: kill and reap the child before releasing its storage. */
        chapters_cancel(st.ch);
        if (st.ch->pid > 0) {
            int status;
            while (waitpid(st.ch->pid, &status, 0) < 0 && *__errno_location() == 4) {}
        }
        free(st.ch);
        st.ch = 0;
        if (st.ch_page) navigator_back();
        stop_timer(&st.ch_timer);
        return;
    }
    page_list(st.ch_page, st.ch_page, 0, tr("Loading chapters…"), 0, 64);
}

/***************************************************************************************************
 * Folders, USB mode and About
 **************************************************************************************************/

/* 1 + the MEDIA folder s names (up to its end or a '/'), 0 for none. MEDIA is letters only. */
static int media_kind(const char *s) {
    for (int k = 0; k < AUDIOBOOKS; k++) {
        unsigned n = strlen(MEDIA[k]);
        if (!strncasecmp(s, MEDIA[k], n) && (!s[n] || s[n] == '/')) return k + 1;
    }
    return 0;
}

/* A track in the card's Podcasts folder: Previous and Next skip within it (playback.c). Shared. */
int podcast(const char *path) {
    return path && !strncmp(path, "/mnt/mmc/", 9) && media_kind(path + 9) == PODCASTS;
}

/* A track in Podcasts or Audiobooks: always resumed, never counted. Shared (peq.h). */
int spoken(const char *path) {
    const char *ext = path ? strrchr(path, '.') : 0;
    return (ext && !strcasecmp(ext, ".m4b")) ||
           (path && tk_str_start_with(path, "/mnt/mmc/") && media_kind(path + 9) - 1u < AUDIOBOOKS);
}

/* A spoken CUE track's book: the chapter of list (r's file's, the last starting at or before the
 * saved place) to resume, its index among list's songs (*at) and the seconds into it (*off); 0
 * without a saved place. */
void *book_place(void *list, void *r, int *at, int *off) {
    if (!list || !r || !(I(r, REC_CUE_START) || I(r, REC_CUE_END)) || !spoken(P(r, REC_PATH)))
        return 0;
    unsigned key = fnv(FNV_SEED, P(r, REC_PATH));
    int place = spot_at(key), j = 0;
    void *best = 0;
    for (unsigned i = 0, n = deque_size(list); place && i < n; i++) {
        void *t = deque_at(list, i);
        if (I(t, REC_TYPE) != 8) continue;
        if (fnv(FNV_SEED, P(t, REC_PATH)) == key && I(t, REC_CUE_START) <= place &&
            (!best || I(t, REC_CUE_START) > I(best, REC_CUE_START)))
            best = t, *at = j;
        j++;
    }
    if (best) *off = place - I(best, REC_CUE_START);
    return best;
}

/* The card's folder for kind into path (sizeof st.media_root, which a MEDIA name always fits); 0
 * when there is none. */
int media_find(int kind, char *path) {
    void *dir = opendir("/mnt/mmc");
    int found = 0;
    for (struct dirent *e; dir && !found && (e = readdir(dir));)
        if ((e->d_type == 4 || !e->d_type) && media_kind(e->d_name) == kind)
            found = tk_snprintf(path, sizeof st.media_root, "/mnt/mmc/%s", e->d_name) > 0;
    if (dir) closedir(dir);
    return found;
}

/* A Local Music row's, or Home's Shortcut's (Podcasts, Audiobooks): the folder found again, as the
 * card may have changed since; without it, a toast. */
int media_click(void *ctx, event_t *event) {
    int kind = (int)(long)ctx;
    char root[sizeof st.media_root], t[128];
    if (!media_find(kind, root)) {
        /* NOLINTNEXTLINE(clang-analyzer-security.ArrayBound): every caller's kind is a MEDIA's */
        tk_snprintf(t, sizeof t, tr("No %s folder on the card"), MEDIA[kind - 1]);
        toast(t);
    } else if (kind == PODCASTS && theme()->pod_pages)
        podcasts_open(root); /* the theme's own pages (podcasts.c) */
    else {
        memcpy(st.media_root, root, sizeof root);
        st.media_open = 1;
        navigator_to("folder_page");
    }
    return 0;
}

/* Go to Folder: a card song's folder into path (sizeof st.go_folder) and its g_folder_layer, as
 * folder_enter counts (the card 2), so stock Back climbs to the card; 0 when off the card, too
 * long, holding a name stock's enter never builds ("", "." or "..") or no longer a directory. */
int song_folder(void *r, char *path) {
    const char *p = P(r, REC_PATH);
    unsigned info[36], layer = 2;
    if (!p || strlen(p) <= 9 || memcmp(p, "/mnt/mmc/", 9)) return 0;
    unsigned n = (unsigned)(strrchr(p, '/') - p);
    if (n >= sizeof st.go_folder) return 0;
    memcpy(path, p, n);
    path[n] = 0;
    for (unsigned i = 8, j; i < n; i = j) { /* path[i] is the '/' before a name */
        for (j = i + 1; j < n && path[j] != '/'; ++j) {}
        unsigned len = j - i - 1;
        if (!len || (path[i + 1] == '.' && (len == 1 || (len == 2 && path[i + 2] == '.'))) ||
            ++layer > 255) /* g_folder_layer is a byte */
            return 0;
    }
    return !__xstat(3, path, info) && (info[5] & 0170000) == 0040000 ? (int)layer : 0;
}

/* folder_page_init lists the storage roots at g_folder_layer 1, a root's folders at 2 and deeper
 * folders at 3 on (folder_enter). A media root becomes a layer-3 folder, so stock's reload, title
 * (its name, folder_reinit_navbarname) and entering all treat it as one. Each open starts a fresh
 * visit (folder_reset_variable): folder_back pops the enter history kept for each layer and leaves
 * an M3U before stepping up, and a visit left without Back (Home, playing) keeps both. */
int ringnav_folder(widget_t *win, void *ctx) {
    int result = stock_folder_trampoline(win, ctx), layer = 3;
    char root[265];
    const char *path = st.media_root;
    if (!st.media_open || !win) {
        int card = win && !access("/tmp/mmc_add", 0);
        st.media_root[0] = 0;
        /* No drive and a card (stock's check_tfstatus): the card is the only root, so open it. */
        if (card && !g_otg_status) memcpy(st.media_root, "/mnt/mmc", 9), layer = 2;
        /* Folder Root: an ordinary folder below the card, so Back walks up to it, then as above. */
        if (card && root_dir(root)) path = root, layer = 3;
        /* Go to Folder, checked as it was picked (song_folder) */
        if (card && st.go_layer) path = st.go_folder, layer = st.go_layer;
    }
    if (path[0]) {
        folder_reset_variable();
        memcpy((char *)g_folder_path, path, strlen(path) + 1);
        g_folder_layer = (unsigned char)layer;
        folder_reload_data();
        folder_reinit_navbarname();
        folder_refresh(win);
    }
    st.media_open = st.go_layer = 0;
    return result;
}

/* folder_load_top: stock lists SD and OTG whatever is plugged in, and OTG alone opens a full
 * page saying there is none; without a drive (g_otg_status) the card is the only root. */
void ringnav_folder_top(void) {
    stock_folder_top_trampoline();
    void *roots = P(p_deque_showlist, 0);
    if (!g_otg_status && deque_size(roots) == 2) deque_pop_back(roots);
}

/* A folder level's list, stock's table on the open page, pushes in as a page_list level does. */
static void folder_push(int dir) {
    if (!theme()->motion[MOTION_INPLACE].ms) return;
    widget_t *table =
        widget_lookup(window_manager_get_top_window(window_manager()), "tableview_folder", 1);
    if (table) page_push(widget_get_child(table, 0), dir);
}

/* Back at a shortcut or bypassed SD root (media_root, each its own layer) leaves the page (stock's
 * layer 0). */
int ringnav_folder_back(void *yoffset, void *index) {
    if (st.media_root[0] && !tk_strcmp((const char *)g_folder_path, st.media_root)) {
        g_folder_layer = 1;
        st.media_root[0] = 0;
    }
    int layer = g_folder_layer, result = stock_folder_back_trampoline(yoffset, index);
    if (g_folder_layer < layer && g_folder_layer) folder_push(-1);
    return result;
}

/* folder_page's row click (stock's, 0x532414): a row that enters a folder pushes its list in. */
int ringnav_folder_click(void *ctx, event_t *event) {
    int layer = g_folder_layer, result = stock_folder_click_trampoline(ctx, event);
    if (g_folder_layer > layer) folder_push(1);
    return result;
}

/* usbmode_page_init, as a cable to a computer opens USB mode, before stock unmounts the card for
 * USB storage: what writes to it ends first, so nothing keeps it busy: Download Album Lyrics' job,
 * Software Update's download, playlist art's worker and the song durations' (durations.c). */
int ringnav_usbmode(void *a, void *b, void *c, void *d) {
    album_lyrics_stop();
    update_stop();
    playlist_art_stop();
    durations_shutdown(0);
    return stock_usbmode_trampoline(a, b, c, d);
}

/* mclStartPlayer, every local track's start. A track too long for RAM fails as stock's own checks
 * do, with -1. */
int ringnav_start_player(void) {
    if (!playback_start_fits()) return -1;
    headset_manual();
    playback_track_speed();
    return stock_start_player_trampoline();
}

/* systemset_about_page_init: stock's seven rows (0x4c0de4) and its thanks (about_more, a 100 px
 * list_item of wrapped text, the eighth child, dropped here: stock builds it and never reads it
 * again), each row a s_listitem_black list_item holding a 335x70 s_btn_listitem button, a 166px
 * s_scrlabel_white24l title at x 10 and a 149px s_scrlabel_white20r value at x 176, both focus-only
 * scrolling with ellipses. FW. Version (row 1) reads demo's version literal, which carries the
 * updater tag (tools/build.py TAG), so it shows the stock firmware's again; a CFW. Version row in
 * the same widgets follows it. Its button has no name, so stock's row click (atoi of the name,
 * 0x4c12f8) ignores it. */
static void about_label(widget_t *button, int x, int w, const char *style, const char *text) {
    widget_t *label = hscroll_label_create(button, x, 0, w, 70);
    widget_use_style(label, style);
    hscroll_label_set_only_focus(label, 1);
    hscroll_label_set_ellipses(label, 1);
    widget_set_text_utf8(label, text);
    theme_font(label, x < 100 ? ROLE_TITLE : ROLE_META, FONT_ROW);
}

/* Wi-Fi MAC (row 4): its 17 characters overrun the value label, which scrolls only with AWTK's
 * focus, never the list's selection, so a tap or Centre toasts it whole, as Serial (row 6) opens
 * its own dialog (#459). */
static int about_mac(void *label, event_t *event) {
    char mac[64];
    widget_get_text_utf8(label, mac, sizeof mac);
    if (*mac) toast(mac);
    return 0;
}

int ringnav_about(widget_t *win, void *ctx) {
    int result = stock_about_trampoline(win, ctx);
    widget_t *view = win ? widget_lookup(win, "scroll_view_about", 1) : (void *)0;
    if (view && widget_count_children(view) == 8) {
        widget_t *mac = widget_get_child(widget_get_child(view, 4), 0);
        if (mac) widget_on(mac, EVT_CLICK, about_mac, widget_get_child(mac, 1));
        widget_destroy(widget_get_child(view, 7)); /* stock's thanks */
        widget_set_text_utf8(widget_get_child(widget_get_child(widget_get_child(view, 1), 0), 1),
                             STOCK_VERSION);
        widget_t *button = list_button(view);
        about_label(button, 10, 166, "s_scrlabel_white24l", tr("CFW. Version"));
        about_label(button, 176, 149, "s_scrlabel_white20r", Q2POD_VERSION);
        widget_restack(P(button, W_PARENT), 2);
    }
    return result;
}
