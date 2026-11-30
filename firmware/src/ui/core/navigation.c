/* Logical menu selection is independent of native touch focus. Stock code owns gestures.
 *
 * Contents, in file order; each section starts under its banner, a box of asterisks:
 * - Shims, library SQL and globals
 * - Contexts, panes and timers
 * - Surfaces, row identity and load
 * - Scrolling, Centre confirm and pull to search
 * - Tap select, the playing track and seeking
 * - Touch and click dispatch
 * - Wheel input: ringnav
 */
#include "navigation.h"
extern int stock_sorted_query_trampoline(const char *, const char *, void *, int);
extern int stock_dbquery_trampoline(const char *, const char *, void *, int),
    stock_content_query_trampoline(const char *, const char *, void *, void *, int);

/***************************************************************************************************
 * Shims, library SQL and globals
 **************************************************************************************************/

int library_music __attribute__((section(".scratch")));
/* failed library reads: an Albums load one touched isn't kept, library_lists.c albums_made */
unsigned library_failed __attribute__((section(".scratch")));
int library_first __attribute__((section(".scratch")));

/* Failed exec in a forked child must not flush demo's copied stdio or run its exit handlers. */
__asm__(".globl child_exit\nchild_exit:\nli $v0, 4001\nsyscall\n");
__asm__(".set push\n.set noreorder\n"
        ".globl theme_mprotect\ntheme_mprotect:\nli $v0,4125\nsyscall\njr $ra\nnop\n"
        ".globl theme_cacheflush\ntheme_cacheflush:\nli $v0,4147\nsyscall\njr $ra\nnop\n"
        ".set pop\n");
/* Out of memory, the kernel kills the fattest process, which was demo (#169): every child demo
 * forks, whose one job can need tens of MB, makes itself the first to go, between fork and exec. */
void child_oom_first(void) {
    int fd = open("/proc/self/oom_score_adj", 1); /* O_WRONLY */
    if (fd >= 0) write(fd, "1000", 4), close(fd);
}

/* Stock's album-artist queries (Artists, an artist's albums and songs, search) take a song without
 * an album artist by its artist, so an untagged album stays under its artist, not Unknown.
 * Coverflow's grouping (ifnull(albumsonger,'')) keeps the tag. Then restrict the Library's category
 * queries, including Unknown and split albums, before grouping. Coverflow and folder queries keep
 * their own scope. */
#define ALBUM_ARTIST_OR_ARTIST "ifnull(nullif(albumsonger,''),songer)"
/* toolsQueryDbTable, or (content) toolsQueryContentDbTable, which an artist's albums tab
 * (getAlbumByAlbumArtist) runs with its row's arg and the name sort on the stack. */
static int library_query(int content, const char *db, const char *sql, void *row, void *arg,
                         int sort) {
    char aa[2048], filtered[2048];
    const char *s = sql ? strstr(sql, "albumsonger") : 0, *p = sql;
    if (s && !strstr(sql, "ifnull(albumsonger")) {
        unsigned n = 0;
        for (; s && n < sizeof aa; p = s + 11, s = strstr(p, "albumsonger"))
            n += (unsigned)tk_snprintf(aa + n, sizeof aa - n, "%.*s" ALBUM_ARTIST_OR_ARTIST,
                                       (int)(s - p), p);
        if (n >= sizeof aa ||
            n + (unsigned)tk_snprintf(aa + n, sizeof aa - n, "%s", p) >= sizeof aa)
            return -1;
        sql = aa;
    }
    const char *from = library_music && sql ? strstr(sql, " from songtable") : 0;
    if (from) { /* library_first: the Unknown row's check, which one song answers */
        const char *rest = from + 15, *limit = library_first ? " limit 1" : "";
        /* An Unknown row's check and its songs are stock's bare where <tag>="": a flattened
         * subquery's where comes ahead of stock's, and SQLite tests the terms in order, so the
         * music filter's three LIKEs, dearer a row than the tag test, go after it, not before it.
         * The tag's ="" is compared NOCASE: '' equals only '' as it does compared BINARY, so the
         * same songs in the same order, and Albums' check and songs search songtable_album
         * (coverflow.c) where they read the table. The other tags have no index: theirs read the
         * table, the check to the first such song. ponytail: this needs stock's where (Album
         * Artist's after its rewrite) to be one term with no space that ends ="" (the five NULL
         * queries are, internals.md Unknown rows); any other shape is wrapped as before. Albums'
         * search fetches each untagged song's row for the filter: dearer than the scan where most
         * songs have no album tag, or most untagged ones are spoken. */
        int n = strstr(rest, " where ") == rest && !strstr(rest + 7, " ") &&
                        !strcmp(rest + strlen(rest) - 3, "=\"\"")
                    ? tk_snprintf(filtered, sizeof filtered, "%s collate nocase and (%s)%s", sql,
                                  MUSIC_WHERE, limit)
                    : tk_snprintf(filtered, sizeof filtered,
                                  "%.*s from (select * from songtable where %s)%s%s",
                                  (int)(from - sql), sql, MUSIC_WHERE, rest, limit);
        if (n < 0 || (unsigned)n >= sizeof filtered) return -1;
        sql = filtered;
    }
    if (sql && strstr(sql, "select * from playlist where id > 100 and cd_num=") == sql &&
        !strstr(sql, "order by")) {
        int n = tk_snprintf(filtered, sizeof filtered, "%s order by id asc", sql);
        if (n < 0 || (unsigned)n >= sizeof filtered) return -1;
        sql = filtered;
    }
    /* getAllPlayList's playlist headers: by name, not creation (stock Rename sets name too) */
    if (sql && !strcmp(sql, "select * from playlist where id <= 100")) {
        int n = tk_snprintf(filtered, sizeof filtered, "%s order by name collate nocase, id", sql);
        if (n < 0 || (unsigned)n >= sizeof filtered) return -1;
        sql = filtered;
    }
    /* Time added (ascending) would walk songtable_time_create backwards and reverse one second's
     * songs (a CUE image's tracks): id keeps stock's order. aa is free: this SQL has no
     * albumsonger. */
    const char *asc = sql ? strstr(sql, " ORDER BY time_create asc;") : 0;
    if (asc) {
        int n =
            tk_snprintf(aa, sizeof aa, "%.*s ORDER BY time_create asc, id", (int)(asc - sql), sql);
        if (n < 0 || (unsigned)n >= sizeof aa) return -1;
        sql = aa;
    }
    /* no memory to expand it: the token alone is SQL's 1, the whole library (library_scope.c) */
    char *expanded = sql && strstr(sql, LIBRARY_SCOPE_TOKEN) ? library_scope_query(sql) : 0;
    const char *query = expanded ? expanded : sql;
    int result = content == 2 ? stock_sorted_query_trampoline(db, query, row, (int)arg)
                 : content    ? stock_content_query_trampoline(db, query, row, arg, sort)
                              : stock_dbquery_trampoline(db, query, row, (int)arg);
    free(expanded);
    if (result < 0) ++library_failed;
    return result;
}
int ringnav_library_query(const char *db, const char *sql, void *row, int sort) {
    return library_query(0, db, sql, row, (void *)sort, 0);
}
int ringnav_sorted_query(const char *db, const char *sql, void *row, int sort) {
    return library_query(2, db, sql, row, (void *)sort, 0);
}
int ringnav_content_query(const char *db, const char *sql, void *row, void *arg, int sort) {
    return library_query(1, db, sql, row, arg, sort);
}
extern void coverflow_lost_touch(void), coverflow_wheel_land(void);
extern unsigned coverflow_scope(widget_t *page);
extern int ringnav_reboot(void);
extern int eq_key(widget_t *top, unsigned key); /* peq_ui.c */
/* Scope music detail loads too: spoken tracks can share all their tags with music. */
void *staged_music(int (*query)(void *), void *arg, int *count) {
    int saved = library_music;
    library_music = 1;
    void *out = staged(query, arg, count);
    library_music = saved;
    return out;
}

#define SCROLL_MARGIN 12
#define WHEEL_RUN_MS 140
#define WHEEL_MAX_STEP 8 /* one more per this much spin, up to this many */
#define LIST_RAMP_MS 200 /* then one row more per this much spin */
#define CF_FIRST_MS 700  /* Coverflow: one cover per step this long before it jumps by letter */
#define SHORT_LIST_MAX 16
scratch_t st __attribute__((section(".scratch")));

/* Single shared view: no entry point keeps a menu live across a nested load(). */
menu_t g_menu __attribute__((section(".scratch")));

/***************************************************************************************************
 * Contexts, panes and timers
 **************************************************************************************************/

const context_t contexts[] = {
#include "contexts.inc"
};

int context_id(const char *name) {
    if (!name) return -1;
    for (unsigned i = 0; i < sizeof(contexts) / sizeof(*contexts); ++i)
        if (!tk_strcmp(name, contexts[i].name)) return (int)i;
    return -1;
}

/* One rule for list ends: every list of two rows or more carries over after the pause, but a
 * confirm's buttons (BUTTONS). By the top window's name, not m->ctx: a dynamic page (the hold menu)
 * has no memory context. */
static int ring_list(const menu_t *m) {
    widget_t *top = window_manager_get_top_window(window_manager());
    int ctx = context_id(top ? widget_get_prop_str(top, "name", (void *)0) : (void *)0);
    return m->w && ctx >= 0 && !(contexts[ctx].flags & BUTTONS) && m->rows >= 2;
}

/* The view kinds load() actually navigates: a vertical scroll view, a table client, a slide
 * menu or (iPod) a BUTTONS dialog, which does not scroll. A horizontal or page-snapping scroll
 * view is not a candidate, so it cannot make a page look like it has two panes. */
int kind(widget_t *w) {
    const char *t = widget_get_type(w);
    if (!tk_strcmp(t, "slide_menu")) return 3;
    if (!tk_strcmp(t, "table_client")) return 2;
    if (!tk_strcmp(t, "dialog") || !tk_strcmp(t, "window")) {
        int ctx = context_id(widget_get_prop_str(w, "name", (void *)0));
        return ctx >= 0 && (contexts[ctx].flags & BUTTONS) ? 4 : 0;
    }
    return !tk_strcmp(t, "scroll_view") && B(w, VIEW_VERTICAL) && !B(w, VIEW_HORIZONTAL) &&
                   !B(w, VIEW_SNAP)
               ? 1
               : 0;
}

/* Collect up to two candidate panes. ponytail: bounded tree walk per event; a persistent cache
 * would go stale because the tree changes without notification, so it waits for a measured
 * stutter. */
static void find_surface(widget_t *w, widget_t **found, int *count, int *aborted, int depth,
                         int *budget) {
    if (!w || !widget_get_visible(w) || !widget_get_prop_bool(w, "enable", 1)) return;
    if (depth == 16 || --*budget < 0) {
        *aborted = 1;
        return;
    }
    if (kind(w)) {
        if (*count < 2) found[*count] = w;
        ++*count;
        return;
    }
    if (!tk_strcmp(widget_get_type(w), "pages")) {
        int active = widget_get_prop_int(w, "active", -1);
        if (active >= 0)
            find_surface(widget_get_child(w, active), found, count, aborted, depth + 1, budget);
        return;
    }
    unsigned n = widget_count_children(w);
    for (unsigned i = 0; i < n && *count < 2; ++i)
        find_surface(widget_get_child(w, i), found, count, aborted, depth + 1, budget);
}

int clamp_step(int offset, int maximum, int delta) {
    if (maximum < 0) maximum = 0;
    offset = offset < 0 ? 0 : offset > maximum ? maximum : offset;
    if (delta > maximum - offset) return maximum;
    if (delta < -offset) return 0;
    return offset + delta;
}

/* One-row steps until a sustained run of accepted same-direction ticks has spun for `first` ms;
 * the step is then two and gains one per `more` ms, capped at WHEEL_MAX_STEP. A pause longer than
 * WHEEL_RUN_MS, a reversal or a change of menu resets the run, so stopping and reversing stay
 * precise. */
int ramp(widget_t *top, widget_t *surface, unsigned scope, int ctx, int dir, unsigned now,
         int first, int more) {
    int same = st.wheel_dir == dir && st.wheel_top == top && st.wheel_surface == surface &&
               st.wheel_scope == scope && st.wheel_ctx == ctx;
    unsigned gap = now - st.last_wheel;
    if (same && st.wheel_run && gap <= WHEEL_RUN_MS)
        st.wheel_run =
            (unsigned)clamp_step(st.wheel_run, first + (WHEEL_MAX_STEP - 2) * more + 1, gap);
    else
        st.wheel_run = 1;
    st.last_wheel = now;
    st.wheel_dir = dir;
    st.wheel_top = top;
    st.wheel_surface = surface;
    st.wheel_scope = scope;
    st.wheel_ctx = ctx;
    int spin = (int)st.wheel_run - 1;
    return spin < first ? 1 : 2 + (spin - first) / more;
}

/* Visible, enabled tap targets in pre-order; a target's descendants belong to it.
 * ponytail: capped walk; raise MAX_ENTRIES if a real list outgrows 512. */
void collect(widget_t *w, entries_t *s, int depth) {
    if (!w || !widget_get_visible(w) || !widget_get_prop_bool(w, "enable", 1)) return;
    if (depth == 16 || s->n == s->cap || --s->budget < 0) return;
    if (click_bound(w, 0)) {
        s->at[s->n++] = w;
        return;
    }
    /* A pages widget exposes only its active child; inactive tabs must not look tappable. */
    if (!tk_strcmp(widget_get_type(w), "pages")) {
        int active = widget_get_prop_int(w, "active", -1);
        if (active >= 0) collect(widget_get_child(w, active), s, depth + 1);
        return;
    }
    unsigned n = widget_count_children(w);
    for (unsigned i = 0; i < n; ++i) collect(widget_get_child(w, i), s, depth + 1);
}

/* Widget-owned properties die with the surface; never retain recycled row pointers. */
#define TOUCH "_ringnav_touch"
#define SCOPE "_ringnav_scope"
#define FX "_ringnav_fx"

/* UI timers, shared with coverflow.c; a failed add leaves the timer 0. */
void stop_timer(unsigned *timer) {
    if (*timer) timer_remove(*timer);
    *timer = 0;
}

void rearm(unsigned *timer, int (*fn)(const void *), unsigned ms) {
    stop_timer(timer);
    *timer = timer_add(fn, (void *)0, ms);
}

/* A page's keyup (Chapters, the QR page): Return runs its leave from the next loop pass. */
int return_key(event_t *event, unsigned *timer, int (*leave)(const void *)) {
    if (I(event, EVENT_KEY) != KEY_RETURN) return 0;
    rearm(timer, leave, 0);
    return 11; /* RET_STOP */
}

/* A centre press on a page telling single from double presses (Now Playing): 1 the
 * first, whose single runs DOUBLE_CLICK_MS on unless a second comes; 2 that second; 0 a press
 * after an overdue first, whose single runs now, and stock takes this one. Scrubbing, a press is
 * 2 at once, and one within DOUBLE_CLICK_MS after it 1 with no single, so ending a scrub with one
 * press or two never turns the screen off. */
int center_press(unsigned *timer, unsigned *at, int (*single)(const void *), int scrubbing) {
    unsigned now = (unsigned)time_now_ms();
    if (scrubbing) {
        *at = now;
        return 2;
    }
    if (!*timer) {
        if (now - *at < DOUBLE_CLICK_MS) return 1;
        *at = now;
        *timer = timer_add(single, (void *)0, DOUBLE_CLICK_MS);
        return 1;
    }
    stop_timer(timer);
    if (now - *at < DOUBLE_CLICK_MS) return 2;
    single((void *)0);
    return 0;
}

void cancel_center(void) {
    stop_timer(&st.center_timer);
    st.center_top = st.center_surface = (void *)0;
}

/* The list's spin ramp starts over, and the next tick is the first of its run. */
static void drop_wheel(void) { st.wheel_run = 0; }

/* A wheel or centre step supersedes any run: drop the spin ramp and home slide. */
static void drop_spin(void) {
    drop_wheel();
    st.home_surface = (void *)0;
}

/* Input that is not navigation here: no pending confirmation and no run survive it. */
void drop_input(void) {
    cancel_center();
    drop_spin();
}

/***************************************************************************************************
 * Surfaces, row identity and load
 **************************************************************************************************/

int usable(void) {
    if (!g_backlight_status || g_testmode_flag || g_guideflag || g_poweroff_state > 1) return 0;
    widget_t *top = window_manager_get_top_window(window_manager());
    int confirm = top && !tk_strcmp(widget_get_prop_str(top, "name", ""), "confirminfo_dialog");
    /* A held power key sets g_poweroff_state to 1 while its Shut Down? prompt is up
     * (on_wm_keylong_fun); 2 is the power-off page itself. Over the lock screen too: the prompt
     * takes the wheel and Centre there as anywhere. */
    if (g_poweroff_state) return confirm;
    if (g_lockscreen_pageflag) return 0;
    if (g_usblink_status != 2) return 1;
    /* USB mode's exit asks whether to scan in a confirm dialog before it leaves the mode: once the
     * cable is out, that prompt takes the wheel and Centre. */
    return !g_usbdet_value && confirm;
}

int usb_prompt(void) { return g_usblink_status == 2 && !g_usbdet_value && usable(); }

int allowed_top(widget_t *top) {
    return top && context_id(widget_get_prop_str(top, "name", (void *)0)) >= 0;
}
int pointer_down(void) { return window_manager_get_pointer_pressed(window_manager()); }

/* A click identifies its pane by ancestry. On the first wheel turn, an unowned pair starts
 * with the first pane in UI order; painting and touch never choose one implicitly. */
widget_t *surface_under(widget_t *top, widget_t *target, widget_t **other, int wheel) {
    widget_t *found[2] = { (void *)0, (void *)0 };
    int count = 0, aborted = 0, budget = 512;
    find_surface(top, found, &count, &aborted, 0, &budget);
    if (aborted || count == 0) return (void *)0;
    if (count == 1) return found[0];
    if (target) {
        for (int depth = 0; target && depth < 32; ++depth) {
            for (int i = 0; i < count; ++i)
                if (target == found[i]) {
                    if (other) *other = found[1 - i];
                    return found[i];
                }
            if (target == top) break;
            target = P(target, W_PARENT);
        }
        return (void *)0;
    }
    int first = widget_get_prop_int(found[0], SEL, -1) >= 0;
    int second = widget_get_prop_int(found[1], SEL, -1) >= 0;
    if (wheel && !first && !second) return found[0];
    return first == second ? (void *)0 : (first ? found[0] : found[1]);
}

widget_t *surface(widget_t *target, widget_t **other) {
    widget_t *wm = window_manager(), *top = window_manager_get_top_window(wm);
    widget_t *w = usable() && !window_manager_is_animating(wm) && allowed_top(top)
                      ? surface_under(top, target, other, 0)
                      : (void *)0;
    if (st.center_timer && (top != st.center_top || w != st.center_surface)) cancel_center();
    if (!is_home(top, w) || w != st.home_surface) st.home_surface = (void *)0;
    return w;
}

void prop(widget_t *w, const char *name, int value) {
    if (widget_get_prop_int(w, name, -1) != value) widget_set_prop_int(w, name, value);
}

/* The bump timer repaints at 120 ms; the second-detent arm survives independently. */
void fx_cancel(void) {
    stop_timer(&st.fx_timer);
    st.fx_surface = (void *)0;
    st.bump_dir = 0;
}

int fx_live(widget_t *w) {
    return w == st.fx_surface && widget_get_prop_int(w, FX, 0) == st.fx_token;
}

static int fx_expire(const void *info) {
    st.fx_timer = 0;
    widget_t *w = surface((void *)0, (void *)0);
    st.bump_dir = 0;
    if (w && fx_live(w)) widget_invalidate_force(w, (void *)0);
    return 0;
}

static void fx_arm(widget_t *w, int dir) {
    rearm(&st.fx_timer, fx_expire, BUMP_MS);
    st.fx_token = st.fx_token == 0x7fffffff ? 1 : st.fx_token + 1;
    st.fx_surface = w;
    st.bump_dir = st.fx_timer ? dir : 0;
    prop(w, FX, st.fx_token);
}

/* A boundary detent arms only while the selection stays on that row; leaving it or reversing
 * makes the next boundary detent bump again. Every stopped detent re-arms, so a continuing spin
 * hard-stops at the end; only a detent after a pause of EDGE_PAUSE_MS carries over. */
static int edge_wraps(const menu_t *m, int id, int dir, unsigned now) {
    return id >= 0 && fx_live(m->w) && st.edge_id == id && st.edge_dir == dir &&
           now - st.edge_time >= EDGE_PAUSE_MS;
}

/* The library browsing state both position memory and the queue menu key on. */
unsigned local_hash(unsigned h) {
    h = hash_bytes(h, g_class_type, 4);
    h = hash_bytes(h, g_local_classinfo_save, 912);
    return hash_bytes(h, g_artist_type, 4);
}

static void row_hash_text(const unsigned *s, unsigned *h) {
    unsigned n = wide_len(s);
    /* Stock wchar_t is UTF-32; hash all four bytes, zero bytes inside a character included. */
    *h = hash_bytes(FNV_SEED, (const unsigned char *)s, 4 * n);
    if (!*h) *h = 1; /* zero denotes missing text */
}

static void row_id_walk(widget_t *w, int depth, int *budget, row_id_t *id) {
    if (!w || depth == 4 || id->two || --*budget < 0) return;
    const unsigned *s = widget_get_text(w);
    if (s && *s) {
        if (!id->one) {
            row_hash_text(s, &id->one);
            id->title = s;
        } else {
            row_hash_text(s, &id->two);
            return;
        }
    }
    unsigned n = widget_count_children(w);
    for (unsigned i = 0; i < n; ++i) row_id_walk(widget_get_child(w, i), depth + 1, budget, id);
}

row_id_t row_id(widget_t *w) {
    row_id_t id = { 0, 0, (void *)0 };
    int budget = 32;
    row_id_walk(w, 0, &budget, &id);
    return id;
}

/* The local list loaders use these browsing globals: folder_enter/back maintain g_folder_path;
 * load_localclass_list/load_album_detaillist use the class, saved query and artist/album modes.
 * Hash the bounded query object, including its flags, rather than a title or a freed pointer. */
static int context_now(unsigned *scope) {
    widget_t *top = window_manager_get_top_window(window_manager());
    const char *name = top ? widget_get_prop_str(top, "name", (void *)0) : (void *)0;
    *scope = 0;
    if (!name) return -1;
    int ctx = context_id(name);
    if (ctx < 0) return -1;
    widget_t *found[2];
    int count = 0, aborted = 0, budget = 512;
    find_surface(top, found, &count, &aborted, 0, &budget);
    if (contexts[ctx].kind == CTX_FOLDER) {
        unsigned n = 0;
        while (n < 1024 && g_folder_path[n]) ++n;
        if (!n || n == 1024) return -1;
        *scope = hash_bytes(FNV_SEED, g_folder_path, n);
    } else if (!tk_strcmp(name, "playlist_page")) {
        /* The list is the same whatever opening a row saves in the browsing state, so back keeps
         * the row; the Add to Playlist picker keeps its own. */
        *scope = (unsigned)widget_get_prop_int(top, PL_MODE, 0) + 1;
    } else if (contexts[ctx].kind == CTX_LOCAL) {
        unsigned h = local_hash(FNV_SEED);
        int cls = I(g_class_type, 0);
        /* Root collections ignore the saved detail query, which opening an artist overwrites. */
        if (!tk_strcmp(name, "localclass_page") && cls >= CLASS_ALBUMS && cls <= 0xf006) {
            h = hash_bytes(FNV_SEED, g_class_type, 4);
            h = hash_bytes(h, g_artist_type, 4);
        }
        *scope = hash_bytes(h, album_modetype, 4);
    } else if (contexts[ctx].kind == CTX_FIXED) {
        *scope = 1;
    } else if (!tk_strcmp(name, "coverflow_page")) {
        *scope = coverflow_scope(top);
        if (!*scope) return -1;
    } else {
        if (!tk_strcmp(name, "search_dialog")) {
            widget_t *edit = widget_lookup(top, "search_edit", 1);
            row_id_t query = row_id(edit);
            *scope = query.one;
        }
        /* Network/detail pages without an audited content key keep widget-owned selection, but
         * never import another page's row. */
        return -1;
    }
    if (!*scope) *scope = 1;
    return !aborted && count == 1 ? ctx : -1; /* no cross-pane position memory */
}

int index_of(menu_t *m, int id);

/* Bounded recency order avoids a timestamp that could wrap during a long session. */
static int position(menu_t *m) {
    if (m->ctx >= 0)
        for (int i = 0; i < POS_MEM; ++i)
            if (st.pos[i].id && st.pos[i].ctx == m->ctx && st.pos[i].scope == m->scope) return i;
    return -1;
}

/* Remember where the user was. Widget props die with a recreated page; this survives it.
 * Non-virtual lists also remember the row's first two text values, so a reordered list restores
 * the same item and duplicate names can be told apart by their second line. A fixed menu is
 * never remembered: opened forward it starts at its top, as the iPod's do, and a Return shows the
 * live window, whose view keeps its row. */
static void select(menu_t *m, int id) {
    if (st.center_timer && (m->w != st.center_surface || id != st.center_id)) cancel_center();
    if (st.reveal_surface == m->w) st.reveal_surface = (void *)0;
    unsigned hash = 0, hash2 = 0;
    if (id >= 0) {
        int ctx = m->ctx;
        if (m->kind == 1) {
            int i = index_of(m, id);
            if (i >= 0) {
                row_id_t r = row_id(m->at[i]);
                hash = r.one;
                hash2 = r.two;
            }
        }
        if (ctx >= 0 && contexts[ctx].kind != CTX_FIXED) {
            int p = position(m);
            if (p < 0) p = POS_MEM - 1;
            for (; p > 0; --p) st.pos[p] = st.pos[p - 1];
            st.pos[0] = (position_t){ ctx, id + 1, m->scope, hash, hash2 };
        }
    }
    prop(m->w, SEL, id);
}

int load_rows(menu_t *m, widget_t *w) {
    m->w = w;
    m->n = 0;
    m->cols = 1;
    m->kind = kind(w);
    m->height = I(w, W_H);
    if (!m->kind || m->height <= 0) return 0;
    m->row = m->kind == 2 ? I(w, ROW_HEIGHT) : 0;
    m->rows = m->kind == 2 ? I(w, TABLE_ROWS) : 0;
    if (m->kind == 2 && (m->row <= 0 || m->rows < 0 || m->rows > 0x7fffffff / m->row)) return 0;
    unsigned n = widget_count_children(w);
    if (m->kind == 1 && I(w, VIEW_CONTENT_H) < 0) return 0;
    if (m->kind == 1 || m->kind == 4) {
        entries_t s = { m->at, 0, MAX_ENTRIES, 4096 };
        for (unsigned i = 0; i < n && s.n < s.cap && s.budget >= 0; ++i)
            collect(widget_get_child(w, i), &s, 1);
        m->n = s.n;
        m->rows = s.n;
        for (int i = 0; i < m->n; ++i) m->id[i] = i;
    } else {
        if (m->kind == 3) m->rows = (int)n;
        /* The album grid's ids are its albums, as stock's own (row * ALBUM_GRID + cell), so the
         * wheel steps tile by tile and Centre opens the tile it shows; the count is the showlist's,
         * which a reload changes before the table catches up. ponytail: by the page and mode, as
         * stock builds it; another table of tiles would still take one entry a row. */
        widget_t *win = m->kind == 2 && I(album_modetype, 0) ? window_of(w) : (void *)0;
        if (win && !tk_strcmp(widget_get_prop_str(win, "name", ""), "album_page")) {
            void *list = P(p_deque_showlist, 0);
            int albums = list ? (int)deque_size(list) : 0;
            /* Under another page the showlist is that page's (an album's songs, as it slides in
             * and until its Return reloads the albums): the count this one last had. */
            if (win != window_manager_get_top_window(window_manager()))
                albums = widget_get_prop_int(w, COUNT, albums);
            m->cols = ALBUM_GRID;
            m->rows = albums / ALBUM_GRID < m->rows ? albums : m->rows * ALBUM_GRID;
        }
        for (unsigned i = 0; i < n && m->n < MAX_ENTRIES; ++i) {
            widget_t *r = widget_get_child(w, i), *e[ALBUM_GRID];
            entries_t s = { e, 0, m->cols, 256 };
            collect(r, &s, 0);
            int id = m->kind == 2 ? I(r, ROW_INDEX) : (int)i;
            if (id < 0 || id > (m->rows - 1) / m->cols) continue;
            /* A last row's missing albums are hidden, so a row's cells are its first entries. */
            for (int j = 0; j < s.n && id * m->cols + j < m->rows && m->n < MAX_ENTRIES; ++j) {
                m->at[m->n] = e[j];
                m->id[m->n++] = id * m->cols + j;
            }
        }
    }
    return 1;
}

/* The Shortcut picker's rows, while it shows. ponytail: compared, never dereferenced; a picker is
 * its only caller in use. */
widget_t *picker_view __attribute__((section(".scratch")));

/* A row holding stock's "select" check image: a CHOICE picker's current option. */
int checked(widget_t *w, int depth, int *budget) {
    if (!w || depth == 16 || --*budget < 0 || !widget_get_visible(w)) return 0;
    if (!tk_strcmp(widget_get_prop_str(w, "image", ""), "select")) return 1;
    unsigned n = widget_count_children(w);
    for (unsigned i = 0; i < n; ++i)
        if (checked(widget_get_child(w, i), depth + 1, budget)) return 1;
    return 0;
}

static int checked_row(menu_t *m) {
    for (int i = 0; i < m->n; ++i) {
        int budget = 256;
        if (checked(m->at[i], 0, &budget)) return m->id[i];
    }
    return -1;
}

int load(menu_t *m, widget_t *w, int recall) {
    if (!load_rows(m, w)) return 0;
    m->ctx = context_now(&m->scope);
    int count = widget_get_prop_int(w, COUNT, -1);
    unsigned scope = (unsigned)widget_get_prop_int(w, SCOPE, 0);
    if (scope != m->scope) {
        count = -1;
        prop(w, SCOPE, (int)m->scope);
        if (st.reveal_surface == w) st.reveal_surface = (void *)0;
    }
    if (st.fx_surface && (st.fx_surface != w || scope != m->scope || count != m->rows)) fx_cancel();
    if (count != m->rows) {
        if (st.wheel_surface == w) drop_wheel();
        prop(w, SEL, -1);
        prop(w, COUNT, m->rows);
    }
    /* A recreated page has never seen this surface (COUNT unset) and lost its selection: put the
     * user back where they left off. A live page whose count changed resets the selection but
     * keeps its viewport, so it does not re-read the table. A non-virtual list prefers the
     * remembered first text, breaks ties by the second text and then by the remembered index,
     * and falls back to the index when no text matches. */
    if (m->kind != 3 && count < 0 && (recall || w == picker_view)) {
        /* A picker opens on its current option rather than the row last chosen; the Shortcut
         * picker also while a tap that opened it is still down, or a Centre takes its first row. */
        widget_t *top = window_manager_get_top_window(window_manager());
        int ctx = top ? context_id(widget_get_prop_str(top, "name", (void *)0)) : -1;
        int choice =
            (ctx >= 0 && (contexts[ctx].flags & CHOICE)) || w == picker_view ? checked_row(m) : -1;
        int p = choice >= 0 || !recall ? -1 : position(m);
        int id = choice >= 0 ? choice : p < 0 ? -1 : st.pos[p].id - 1;
        unsigned hash = p < 0 ? 0 : st.pos[p].hash;
        unsigned hash2 = p < 0 ? 0 : st.pos[p].hash2;
        if (id >= 0 && m->kind == 1 && hash) {
            /* A secondary-text match outranks proximity; equal ranks keep the earlier row. */
            int best = -1, best_dist = 0, best_second = 0;
            for (int i = 0; i < m->n; ++i) {
                row_id_t r = row_id(m->at[i]);
                if (r.one != hash) continue;
                int dist = m->id[i] - id;
                if (dist < 0) dist = -dist;
                int second = hash2 && r.two == hash2;
                if (best < 0 || second > best_second ||
                    (second == best_second && dist < best_dist)) {
                    best = i;
                    best_dist = dist;
                    best_second = second;
                }
            }
            if (best >= 0) id = m->id[best];
        }
        if (id >= 0 && id < m->rows) {
            prop(w, SEL, id);
            /* A sliding page's first paint is its snapshot: arrive in place, not mid-glide. */
            reveal(m, id, slides(window_manager_get_top_window(window_manager())));
            st.reveal_surface = m->w;
            st.reveal_id = id;
            /* A synchronous table rebind changes the row pool; discard the pre-scroll snapshot. */
            if (m->kind == 2) return load_rows(m, w);
        }
    }
    return 1;
}

/***************************************************************************************************
 * Scrolling, Centre confirm and pull to search
 **************************************************************************************************/

/* Live viewport offset. reveal glides are relative, so every delta is computed against the
 * position the widget is actually at, never an intended one. */
static int view_top(menu_t *m) {
    return m->kind == 2 ? I(m->w, TABLE_TOP) : m->kind == 1 ? I(m->w, SCROLL_Y) : 0;
}

/* The height a selected row scrolls in: the surface's, cut at the set's list_end, a row of the
 * client under the bar (W_Y summed up to the window), where the rows below draw on to the glass but
 * a selected one's text would not show. */
static int sel_height(menu_t *m) {
    int y = 0, end = geom_val(V_LIST_END);
    if (!end || m->kind == 3 || m->kind == 4) return m->height;
    widget_t *wm = window_manager();
    for (widget_t *p = m->w; p && P(p, W_PARENT) != wm; p = P(p, W_PARENT)) y += I(p, W_Y);
    return end - y < m->height ? end - y : m->height;
}

/* Largest viewport top that still shows content; the clamp bound for every glide. */
static int scroll_end(menu_t *m, int height) {
    if (m->kind == 2) return (m->rows + m->cols - 1) / m->cols * m->row - height;
    return m->kind == 1 ? I(m->w, VIEW_CONTENT_H) - height : 0;
}

static int speed_stop(widget_t *e) {
    return !tk_strcmp(widget_get_type(e), "image") &&
           !tk_strcmp(widget_get_prop_str(P(e, W_PARENT), "style", ""), "s_btn_forwardspeed");
}
rect_t bounds(menu_t *m, int i) {
    widget_t *e = m->at[i];
    rect_t r = { 0, 0, I(e, W_W), I(e, W_H) };
    /* Speed images have 61px hit targets, but their visible buttons are only 24px high. */
    if (speed_stop(e) && r.h > 24) r.h = 24;
    for (widget_t *p = e; p && p != m->w; p = P(p, W_PARENT)) {
        r.x += I(p, W_X);
        r.y += I(p, W_Y);
    }
    if (m->kind != 3) r.y -= view_top(m);
    if (m->kind == 1) r.x -= I(m->w, SCROLL_X);
    return r;
}

int index_of(menu_t *m, int id) {
    for (int i = 0; i < m->n; ++i)
        if (m->id[i] == id) return i;
    return -1;
}

int moving(menu_t *m) {
    return m->kind == 1   ? P(m->w, VIEW_ANIMATOR) != 0
           : m->kind == 2 ? P(m->w, TABLE_ANIMATOR) != 0
                          : 0;
}

/* Stock's scroll animator on view w stops, a drag's fling among them (stock
 * table_client_stop_animator_scroll's pause/destroy/null sequence); the lyrics' too. */
void view_still(widget_t *w) {
    widget_animator_t *a = P(w, VIEW_ANIMATOR);
    if (!a) return;
    widget_animator_pause(a);
    widget_animator_destroy(a);
    P(w, VIEW_ANIMATOR) = (void *)0;
}

static void stop_scroll(menu_t *m) {
    if (m->kind == 2)
        table_client_stop_animator_scroll(m->w);
    else if (m->kind == 1)
        view_still(m->w);
}

/* Wheel offsets are synchronous; table setters can replace the recycled row pool. Scroll end
 * loads the covers in view, as after a touch scroll. */
static void wheel_offset(menu_t *m, int top) {
    stop_scroll(m);
    if (m->kind == 2) {
        table_client_set_yoffset(m->w, top);
        load_rows(m, m->w);
    } else if (m->kind == 1) {
        scroll_view_set_offset(m->w, I(m->w, SCROLL_X), top);
        /* The immediate setter skips the on_scroll callback that touch scrolling runs. */
        int (*on_scroll)(widget_t *, int, int) = P(m->w, VIEW_ON_SCROLL);
        if (on_scroll) on_scroll(m->w, I(m->w, SCROLL_X), I(m->w, SCROLL_Y));
        widget_dispatch_simple_event(m->w, EVT_SCROLL);
    } else
        return;
    widget_dispatch_simple_event(m->w, EVT_SCROLL_END);
}

/* Least viewport move that reveals logical row id with a small reading margin.
 * Remembered-position restoration keeps its glide; wheel steps are immediate. */
void reveal(menu_t *m, int id, int immediate) {
    int top = view_top(m);
    int y, h;
    if (m->kind == 2) {
        y = id / m->cols * m->row;
        h = m->row;
    } else {
        int i = index_of(m, id);
        if (i < 0) return;
        rect_t r = bounds(m, i);
        y = r.y + top;
        h = r.h;
    }
    /* list.chin's whole rows: the selection to the band's edges, the top on a row's. A tall row
     * cannot fit: show its title consistently instead of alternating edges. */
    int height = sel_height(m), glass = m->kind != 3 && glass_band(m->w),
        margin = glass ? 0 : clamp_step((height - h) / 2, SCROLL_MARGIN, 0);
    int want = h > height || y - top < margin  ? y - margin
               : y - top > height - h - margin ? y - (height - h - margin)
                                               : top;
    /* The first row brings in whatever heads the list above it (the EQ page's graph) when both
     * fit, rather than stopping a margin into it. Kind 1's ids are its row order. */
    if (m->kind == 1 && id == 0 && y + h + margin <= height) want = 0;
    int end = scroll_end(m, sel_height(m));
    if (glass) {
        if (want != top) want = glass_row_at(m->w, want);
        end = glass_row_at(m->w, end);
    }
    want = clamp_step(want, end, 0);
    const theme_t *T = theme();
    if (immediate || !T->recall_ms) {
        wheel_offset(m, want);
        return;
    }
    if (want == top) return;
    /* Stock scroll views cannot retarget an animator whose old goal is a boundary. */
    stop_scroll(m);
    if (m->kind == 2) {
        table_client_scroll_to(m->w, want);
    } else
        scroll_view_scroll_delta_to(m->w, 0, want - top, T->recall_ms);
}

/* list.chin (glass.c): a list a drag or fling left between rows goes to the nearer row's edge,
 * from a timer, as the paint that sees it at rest can't scroll. Here, as reveal's glide is. */
static unsigned glass_timer __attribute__((section(".scratch")));
static int glass_snap(const void *info) {
    glass_timer = 0;
    widget_t *w = surface((void *)0, (void *)0);
    if (!w || !load_rows(&g_menu, w) || g_menu.kind == 3 || !glass_band(w) || moving(&g_menu) ||
        pointer_down())
        return 0;
    int top = view_top(&g_menu),
        to = clamp_step(glass_row_near(w, top),
                        glass_row_at(w, scroll_end(&g_menu, sel_height(&g_menu))), 0);
    if (to == top) return 0;
    if (!theme()->recall_ms)
        wheel_offset(&g_menu, to);
    else if (g_menu.kind == 2)
        table_client_scroll_to(w, to);
    else
        scroll_view_scroll_delta_to(w, 0, to - top, theme()->recall_ms);
    widget_invalidate_force(w, (void *)0);
    return 0;
}
void glass_settle(menu_t *m) {
    if (!glass_timer && m->kind != 3 && !moving(m) && !pointer_down() && glass_band(m->w) &&
        glass_row_near(m->w, view_top(m)) != view_top(m))
        glass_timer = timer_add(glass_snap, (void *)0, 0);
}

/* A payload page's own row: establish its scope and viewport before paint can recall another. */
static void select_row(widget_t *w, int id, int rows, int show) {
    /* A list under another window keeps the props alone: its load would take g_menu and the top
     * list's glide and big letter from under the wheel. */
    widget_t *win = window_of(w);
    int loaded =
        (!win || win == window_manager_get_top_window(window_manager())) && load(&g_menu, w, 0);
    prop(w, COUNT, rows);
    prop(w, SEL, id);
    if (loaded && show)
        reveal(&g_menu, id, 1);
    else if (loaded)
        stop_scroll(&g_menu); /* where it is: a glide still running would move it on */
}

void ringnav_select(widget_t *w, int id, int rows) { select_row(w, id, rows, 1); }

/* A row, by its widget, kept lit after its page's rows were laid out again with another count
 * (lockscreen.c: Layout's row adds or takes Clock's), which load would otherwise send back to the
 * top. Only on the top window's own surface; here, as load and select are. */
void ringnav_keep_row(widget_t *row) {
    widget_t *w = row ? surface((void *)0, (void *)0) : (void *)0;
    if (!w || window_of(row) != window_manager_get_top_window(window_manager()) ||
        !load(&g_menu, w, 0))
        return;
    for (int i = 0; i < g_menu.n; ++i)
        for (widget_t *p = g_menu.at[i]; p && p != w; p = P(p, W_PARENT))
            if (p == row) {
                select(&g_menu, g_menu.id[i]);
                stop_scroll(&g_menu);
                widget_invalidate_force(w, 0);
                return;
            }
}

/* A row lit (the hold menu's blink), though a tap's touch mode hid the selection, and left where
 * it is. Here, as touch mode is ringnav's. */
void ringnav_light(widget_t *list, int index) {
    st.touch_mode = 0;
    stop_timer(&st.untouch_timer);
    select_row(list, index, (int)widget_count_children(list), 0);
}

/* Keep selection during native momentum and recall glides. Once settled, repair an offscreen
 * selection with the visible row nearest the viewport centre (ties go to the earlier row), so a
 * swipe never leaves the highlight pinned to the top edge. An interrupted recall glide is
 * retried once instead: the remembered row must not be silently replaced by a visible one. */
int reconcile(menu_t *m, int settle) {
    int id = m->kind == 3 ? slide_index(m->w) : widget_get_prop_int(m->w, SEL, -1);
    int cur = index_of(m, id);
    if (m->kind == 3) return cur;
    if (cur >= 0) {
        rect_t r = bounds(m, cur);
        if (r.y < m->height && r.y + r.h > 0) {
            st.reveal_surface = (void *)0; /* the glide arrived, or the user brought it back */
            return cur;
        }
        if (!settle) return cur;
    } else if (id >= 0 && id < m->rows && !settle)
        return -1;
    if (st.reveal_surface == m->w && st.reveal_id == id) {
        st.reveal_surface = (void *)0;
        reveal(m, id, 0);
        if (m->kind == 2) return load_rows(m, m->w) ? index_of(m, id) : -1;
        return cur;
    }
    int best = -1, best_dist = 0, partial = -1, partial_dist = 0, had = id >= 0;
    for (int i = 0; i < m->n; ++i) {
        rect_t r = bounds(m, i);
        if (r.y >= m->height || r.y + r.h <= 0) continue;
        int dist = r.y + r.h / 2 - m->height / 2;
        if (dist < 0) dist = -dist;
        if (r.y >= 0 && r.y + r.h <= m->height) {
            if (best < 0 || (had && dist < best_dist)) {
                best = i;
                best_dist = dist;
            }
            if (!had) break; /* a fresh page starts on the first visible row */
        } else if (partial < 0 || (had && dist < partial_dist)) {
            partial = i;
            partial_dist = dist;
        }
    }
    cur = best >= 0 ? best : partial;
    st.reveal_surface = (void *)0;
    select(m, cur >= 0 ? m->id[cur] : -1);
    return cur;
}

/* Resolve only live rows. Widget-owned tokens reject a recreated window/surface even when
 * the allocator reuses its address; text hashes reject a rebound item at the same index. */
#define CONFIRM "_ringnav_confirm"
int pending_matches(widget_t *top, menu_t *m) {
    int id = m->kind == 3 ? slide_index(m->w) : widget_get_prop_int(m->w, SEL, -1);
    int i = index_of(m, id);
    if (top != st.center_top || m->w != st.center_surface || m->scope != st.center_scope ||
        m->ctx != st.center_ctx || m->rows != st.center_rows || id != st.center_id || i < 0 ||
        (unsigned)widget_get_prop_int(top, CONFIRM, 0) != st.center_token ||
        (unsigned)widget_get_prop_int(m->w, CONFIRM, 0) != st.center_token)
        return 0;
    /* Ordinary rows must still be the armed widget, even with duplicate/missing text.
     * Virtual tables instead resolve the logical row across recycled pool widgets. */
    if (m->kind != 2 && (unsigned)widget_get_prop_int(m->at[i], CONFIRM, 0) != st.center_token)
        return 0;
    row_id_t r = row_id(m->at[i]);
    return r.one == st.center_hash && r.two == st.center_hash2;
}

static int confirm_center(const void *info) {
    widget_t *w = surface((void *)0, (void *)0);
    if (!st.center_timer) return 0;
    /* Stock removes this one-shot after return; never repeat (RET_REPEAT=8). */
    st.center_timer = 0;
    widget_t *top = window_manager_get_top_window(window_manager());
    int valid = w && !pointer_down() && !g_power_longkey && !g_ingore_bootkey_flag &&
                !*(volatile unsigned char *)BOOT_KEY_GUARD && load_rows(&g_menu, w);
    if (valid) {
        /* Validation must not recall/rebind a changed scope or consume its pending recall. */
        g_menu.ctx = context_now(&g_menu.scope);
        valid = pending_matches(top, &g_menu);
    }
    cancel_center(); /* Clear before any app callback can destroy or navigate the page. */
    if (valid) {
        /* Stock's wheel lockout after the centre key (up to 800 ms) has guarded the press; the
         * page it opens scrolls at once. */
        *(volatile unsigned char *)KEY_LOCKOUT = 0;
        widget_t *target = g_menu.at[index_of(&g_menu, st.center_id)];
        char click[0x30];
        stock_dispatch_trampoline(target, pointer_event_init(click, EVT_CLICK, target, 0, 0));
    }
    return 0;
}

/* Native scroll_to with the bar's current value only wakes its opacity lifecycle.
 * Stock setters retain ownership of thumb position. A transparent bar is still a bar.
 * The native same-value path shows immediately, waits 300 ms and fades over 500 ms. */
static void native_scrollbar(menu_t *m) {
    if (m->kind == 3 || scroll_end(m, sel_height(m)) <= 0) return;
    widget_t *parent = P(m->w, W_PARENT);
    if (!parent) return;
    const char *type = widget_get_type(parent);
    if (tk_strcmp(type, "list_view") && tk_strcmp(type, "table_view")) return;
    unsigned n = widget_count_children(parent);
    for (unsigned i = 0; i < n; ++i) {
        widget_t *bar = widget_get_child(parent, i);
        if (!tk_strcmp(widget_get_type(bar), "scroll_bar_m")) {
            scroll_bar_scroll_to(bar, I(bar, BAR_VALUE), 500);
            return;
        }
    }
}

#define PULL_BOUND "_pull_bound"
#define PULL_SUPPRESS "_pull_suppress"
#define PULL_PROMPT "_pull_prompt"

void pull_cancel(void) {
    widget_t *page = st.pull_page;
    st.pull_page = st.pull_surface = (void *)0;
    st.pull_claimed = 0;
    /* Stock widget_set_visible rejects a NULL widget; an absent prompt needs no local guard. */
    if (page) widget_set_visible(widget_lookup(page, PULL_PROMPT, 1), 0, 0);
}

int pull_live(void) {
    unsigned scope;
    if (!st.pull_page) return 0;
    widget_t *wm = window_manager();
    if (!usable() || window_manager_is_animating(wm) ||
        window_manager_get_top_window(wm) != st.pull_page)
        return 0;
    context_now(&scope);
    return scope == st.pull_scope;
}

/* A white-on-black line across page, floating, that touches and keys pass through; 0 if it can't be
 * made. */
static widget_t *band_create(widget_t *page, const char *name, int y, int h) {
    widget_t *band = label_create(page, 0, y, I(page, W_W), h);
    if (band) {
        widget_set_name(band, name);
        widget_use_style(band, "s_label_white18c");
        widget_set_enable(band, 0);
        widget_set_sensitive(band, 0);
        prop(band, "floating", 1);
        prop(band, "style:disable:bg_color", (int)0xff000000u);
        prop(band, "style:disable:text_color", (int)0xffffffffu);
    }
    return band;
}

static int pull_event(void *page, event_t *event) {
    if (page != st.pull_page) return 0;
    unsigned type = I(event, EVENT_TYPE);
    if (type == EVT_DESTROY || type == EVT_WINDOW_BACKGROUND || type == EVT_WINDOW_CLOSE ||
        type == EVT_POINTER_ABORT || !pull_live()) {
        pull_cancel();
        return 0;
    }
    int dx = I(event, EVENT_X) - st.pull_x;
    int dy = I(event, EVENT_Y) - st.pull_y;
    if (dx < 0) dx = -dx;
    int release = type == EVT_POINTER_UP_BEFORE;
    if (!st.pull_claimed) {
        if (release || (dx >= PULL_CLAIM_PX && dx >= dy) || dy <= -PULL_CLAIM_PX) {
            pull_cancel();
            return 0;
        }
        if (dy < PULL_CLAIM_PX) return 0;
        st.pull_claimed = 1;
        prop(st.pull_surface, PULL_SUPPRESS, 1);
        /* Abort the native pressed targets before swallowing move/up; native widgets clear
         * their pressed state and grabs. A canceled search must not turn into a row click. */
        unsigned abort_event[12];
        pointer_event_init(abort_event, EVT_POINTER_ABORT, page, st.pull_x, st.pull_y);
        widget_dispatch_event_to_target_recursive(page, (event_t *)abort_event);
        if (load_rows(&g_menu, st.pull_surface)) stop_scroll(&g_menu);
    }
    int ready = dy >= PULL_SEARCH_PX && dy > dx;
    if (release) {
        pull_cancel(); /* clear before stock search can navigate or destroy anything */
        if (ready) stock_search(page, event);
        return STOP;
    }
    widget_t *prompt = widget_lookup(page, PULL_PROMPT, 1);
    if (!prompt) prompt = band_create(page, PULL_PROMPT, 0, 44);
    if (prompt) {
        widget_set_text_utf8(prompt, ready ? tr("Release to search") : tr("Pull to search"));
        widget_set_visible(prompt, dy > 0, 0);
    }
    return STOP;
}

static void pull_begin(event_t *event) {
    pull_cancel();
    if (!event || I(event, EVENT_Y) < QUICK_EDGE_PX) return;
    widget_t *page = window_manager_get_top_window(window_manager());
    if (!page) return;
    /* Local Songs' is stock's search. */
    if (tk_strcmp(widget_get_prop_str(page, "name", ""), "localmusic_page")) return;
    widget_t *w = surface((void *)0, (void *)0);
    if (!w) return;
    prop(w, PULL_SUPPRESS, 0);
    int xy[2] = { I(event, EVENT_X), I(event, EVENT_Y) };
    widget_to_local(w, xy);
    if (xy[0] < 0 || xy[1] < 0 || xy[0] >= I(w, W_W) || xy[1] >= I(w, W_H) ||
        I(w, kind(w) == 2 ? TABLE_TOP : SCROLL_Y) > 0)
        return;
    if (!widget_get_prop_int(page, PULL_BOUND, 0)) {
        const unsigned types[] = {
            EVT_DESTROY,       EVT_WINDOW_BACKGROUND,   EVT_WINDOW_CLOSE,
            EVT_POINTER_ABORT, EVT_POINTER_MOVE_BEFORE, EVT_POINTER_UP_BEFORE
        };
        for (unsigned i = 0; i < sizeof types / sizeof *types; ++i)
            if (!widget_on(page, types[i], pull_event, page)) {
                /* Retry must not duplicate the callbacks already installed. */
                while (i) widget_off_by_func(page, types[--i], pull_event, page);
                return;
            }
        prop(page, PULL_BOUND, 1);
    }
    if (!widget_get_prop_int(w, PULL_BOUND, 0)) {
        if (!widget_on(w, EVT_DESTROY, pull_event, page)) return;
        prop(w, PULL_BOUND, 1);
    }
    st.pull_page = page;
    st.pull_surface = w;
    st.pull_x = I(event, EVENT_X);
    st.pull_y = I(event, EVENT_Y);
    context_now(&st.pull_scope);
}

/***************************************************************************************************
 * Tap select, the playing track and seeking
 **************************************************************************************************/

/* Nearest collected ancestor of a tap: a clickable child selects the row that owns it. */
static int selects(menu_t *m, widget_t *target) {
    for (int depth = 0; target && depth < 32; ++depth) {
        for (int i = 0; i < m->n; ++i)
            if (m->at[i] == target) return i;
        if (target == m->w) break;
        target = P(target, W_PARENT);
    }
    return -1;
}

/* target's row takes the selection, painted: a tap's. */
static void keep_selected(widget_t *target) {
    widget_t *other = (void *)0, *w = surface(target, &other);
    int i = w && load(&g_menu, w, 0) ? selects(&g_menu, target) : -1;
    if (i < 0) return;
    stop_scroll(&g_menu); /* an explicit tap replaces any pending recall glide */
    if (other) {
        prop(other, SEL, -1);
        widget_invalidate_force(other, (void *)0);
    }
    select(&g_menu, g_menu.id[i]);
    widget_invalidate_force(w, (void *)0);
}

/* The playing track: its queue position and path. */
unsigned np_track(void) {
    unsigned at, n;
    void *r = queue_now(&at, &n);
    return r ? fnv(hash_bytes(FNV_SEED, (const unsigned char *)&at, sizeof at), P(r, REC_PATH)) : 0;
}

/* Stock's seek resumes playback; a paused seek must wait for Play instead. */
int seek_position(int to) {
    unsigned at, n;
    void *r = mclGetPlayStatus() == 3 ? queue_now(&at, &n) : 0;
    if (r) {
        int sec = -1, total;
        player_playtime_and_length(&sec, &total);
        mclSetSeek(to + I(r, REC_CUE_START));
        return sec + 1;
    }
    player_seek_time(to);
    return 0;
}

/***************************************************************************************************
 * Touch and click dispatch
 **************************************************************************************************/

static int untouch(const void *info) {
    st.untouch_timer = 0;
    st.touch_mode = 0;
    widget_t *top = window_manager_get_top_window(window_manager());
    if (top) widget_invalidate_force(top, (void *)0);
    return 0;
}

static void hide_outline(void) {
    if (st.touch_mode && !st.untouch_timer) return; /* already hidden: each touch move comes here */
    stop_timer(&st.untouch_timer);
    st.touch_mode = 1;
    widget_t *top = window_manager_get_top_window(window_manager());
    if (top) widget_invalidate_force(top, (void *)0);
}

int ringnav_touch(void *ctx, event_t *event) {
    /* settle_timer while paused on the scrubbed track: a paused seek still waiting for Play. */
    int hold =
        st.settle_timer && st.np_slider && np_track() == st.scrub_track && mclGetPlayStatus() == 3;
    if (hold && event) {
        int xy[2] = { I(event, EVENT_X), I(event, EVENT_Y) };
        widget_to_local(st.np_slider, xy);
        if (xy[0] >= 0 && xy[0] < I(st.np_slider, W_W) && xy[1] >= 0 &&
            xy[1] < I(st.np_slider, W_H))
            hold = 0;
    }
    if (hold)
        stop_timer(&st.np_press); /* Swiping pages keeps the paused seek's preview. */
    else
        np_cancel(); /* before the slider sees the touch, so a drag seeks the stock way */
    hide_outline();
    int result = stock_touch_trampoline(ctx, event);
    /* A tap is a fresh interaction: it cancels a pending screen-toggle pair and any spin. */
    drop_input();
    fx_cancel();
    /* Stock move-before forwards to this down-before entry too. Only a real down starts
     * a new pull; the page's native before-children callbacks observe subsequent motion. */
    if (!event || I(event, EVENT_TYPE) == EVT_POINTER_DOWN) pull_begin(event);
    widget_t *w = surface((void *)0, (void *)0);
    /* Pointer-down must not recall/rebind the row that native touch is about to hit. */
    if (!result && w && load_rows(&g_menu, w)) {
        stop_scroll(&g_menu);
        prop(w, TOUCH, 1);
        widget_invalidate_force(w, (void *)0);
    }
    return result; /* The very same touch continues through the stock tap/drag handlers. */
}

/* Observe actual clicks BEFORE app callbacks can navigate or destroy/rebind their widgets.
 * Do not turn pointer-down into selection: a swipe is not a tap. */
int ringnav_dispatch(widget_t *target, event_t *event) {
    if (event && target != window_manager() &&
        ((I(event, EVENT_TYPE) >= EVT_KEY_DOWN && I(event, EVENT_TYPE) <= EVT_KEY_UP_BEFORE) ||
         I(event, EVENT_TYPE) == EVT_KEY_LONG) &&
        ple_key((unsigned)I(event, EVENT_KEY), 3))
        return STOP;
    if (event) {
        int qs = quick_dispatch(target, event);
        if (qs >= 0) return qs;
    }
    /* Native key delivery can retain the covered window's focused widget: the Artists list under
     * an artist's page (wheel turns queued while it loads) or under its Coverflow. */
    if (target && event && I(event, EVENT_TYPE) >= EVT_KEY_DOWN &&
        I(event, EVENT_TYPE) <= EVT_KEY_UP_BEFORE &&
        (I(event, EVENT_KEY) == KEY_PREV || I(event, EVENT_KEY) == KEY_NEXT)) {
        widget_t *wm = window_manager(), *top = window_manager_get_top_window(wm);
        const char *name = top ? widget_get_prop_str(top, "name", "") : "";
        if (target != wm && top &&
            (!tk_strcmp(name, "coverflow_page") || !tk_strcmp(name, "artistinfo_page"))) {
            widget_t *w = target;
            while (w && w != top) w = P(w, W_PARENT);
            if (!w) return STOP;
        }
    }
    if (st.pull_page && (!event || !pull_live() || I(event, EVENT_TYPE) == EVT_KEY_DOWN_BEFORE))
        pull_cancel();
    if (target && event && I(event, EVENT_TYPE) == EVT_CLICK) {
        for (widget_t *w = target; w; w = P(w, W_PARENT))
            if (widget_get_prop_int(w, PULL_SUPPRESS, 0)) return STOP;
        pull_cancel();
    }
    if (target && event && I(event, EVENT_TYPE) == EVT_CLICK) {
        hide_outline();
        cancel_center(); /* A native activation supersedes confirmation, even without touch. */
        drop_spin();
        fx_cancel();
        keep_selected(
            target); /* a tap owns its live row: recall could scroll/rebind it before delivery */
        return time_click(target, event);
    }
    return stock_dispatch_trampoline(target, event);
}

/***************************************************************************************************
 * Wheel input: ringnav
 **************************************************************************************************/

static int replay_wheel(const void *info);
int ringnav(void *ctx, event_t *event);
/* A wheel tick the page cannot take yet: counted, its event kept for replay. Replay's own tick,
 * held again, always counts back in (replay_wheel takes it off); live events never equal
 * st.held_event, so the cap still holds at intake. */
static int hold_wheel(void *ctx, event_t *event, int dir) {
    unsigned now = (unsigned)time_now_ms();
    if (!st.held) st.held_at = now;
    if (st.held * dir < HOLD_MAX || event == (event_t *)st.held_event) st.held += dir;
    st.held_ctx = ctx;
    if (event != (event_t *)st.held_event) memcpy(st.held_event, event, sizeof st.held_event);
    if (!st.held_timer) st.held_timer = timer_add(replay_wheel, 0, HOLD_POLL_MS);
    return STOP;
}

static int replay_wheel(const void *info) {
    widget_t *wm = window_manager();
    if (!st.held || (unsigned)time_now_ms() - st.held_at > HOLD_MS || !usable()) {
        st.held = 0;
        st.held_timer = 0;
        return 0; /* anything but RET_REPEAT removes the timer */
    }
    if (window_manager_is_animating(wm) || pointer_down()) return 8;
    int dir = st.held > 0 ? 1 : -1;
    unsigned key = dir > 0 ? KEY_NEXT : KEY_PREV;
    st.held_event[EVENT_KEY / 4] = key;
    st.tone_key = key; /* clicks on its row change, as a live tick whose press was silenced */
    ringnav(st.held_ctx, (event_t *)st.held_event); /* held again: hold_wheel counts it back in */
    st.held -= dir;
    if (st.held) return 8; /* RET_REPEAT */
    st.held_timer = 0;
    return 0;
}

/* The keyboard is its own top window: take the edit from the input method's owner. Close it
 * before stock's Return or the page's own can destroy the edit under it, which crashes demo; the
 * next Return goes back. Stock's search dialogs and the playlist editor's search (search_edit)
 * keep their text. Every other T9 edit of ours (EDIT_NAME, edit_create) is a cancel: emptied
 * first, so the blur's EVT_VALUE_CHANGED reads as no entry and its page backs out of the edit. */
int search_key(unsigned key) {
    if (key != KEY_RETURN) return 0;
    input_method_t *im = input_method();
    widget_t *edit = im ? P(im, IM_WIDGET) : (void *)0;
    const char *name = edit ? widget_get_prop_str(edit, "name", "") : "";
    int ours = !tk_strcmp(name, EDIT_NAME);
    if (!edit || (!ours && tk_strcmp(name, "search_edit"))) return 0;
    if (ours) widget_set_text_utf8(edit, "");
    widget_set_focused(edit, 0);
    input_method_request(im, (void *)0); /* searchbox dialogs do not close on blur */
    return 1;
}

int ringnav(void *ctx, event_t *event) {
    pull_cancel();
    /* The stock filter dereferences the event before returning. */
    if (!event) {
        drop_input();
        return 0;
    }
    unsigned key = (unsigned)I(event, EVENT_KEY);
    if (ple_key(key, 2)) return STOP;
    if (side_seek(key, 2)) { /* stock's filter still ends the press: its click latch, the timer */
        if (!usb_prompt()) stock_keyup_trampoline(ctx, event);
        return STOP;
    }
    /* The hold menu's blink owns the menu's keys, the wheel and Centre; every other key, its
     * release included, goes on to stock's filter. */
    if (menu_key(key) && qm_blinking()) return STOP;
    /* This release's press was silenced by ringnav_keydown: a row change below clicks instead. */
    int owned = st.tone_key == key;
    st.tone_key = 0;
    if ((key == KEY_PREV || key == KEY_NEXT) &&
        *(volatile signed char *)KEY_LOCKOUT <= 8 - LOCKOUT_KEEP)
        *(volatile unsigned char *)KEY_LOCKOUT = 0;
    if (key == KEY_CENTER || key == KEY_RETURN) st.held = 0; /* a button ends a held turn */
    if (rim_centre(key)) return STOP;
    /* A tick the other way ends it too and is dropped with it, before or during its replay;
     * replay's own ticks go the held way. */
    if (st.held * (key == KEY_NEXT ? 1 : key == KEY_PREV ? -1 : 0) < 0) {
        st.held = 0;
        drop_input();
        return STOP;
    }
    widget_t *front = window_manager_get_top_window(window_manager());
    if (usable() && field_key(front, key)) return STOP;     /* before stock's track skip */
    if (usable() && page_tabs_key(front, key)) return STOP; /* Era's tabs */
    /* The restart toast's msginfo_dialog stops Previous and Next itself (0x49b7c8), for its 2 s of
     * the 3 s: the same key goes on. ponytail: the toast stays up its time; another key is still
     * stopped. */
    if ((key == KEY_BACK_BTN || key == KEY_FWD_BTN) && restart_armed(key == KEY_FWD_BTN) && front &&
        !tk_strcmp(widget_get_type(front), "dialog")) {
        key == KEY_FWD_BTN ? next_quick_click() : prev_quick_click();
        return STOP;
    }
    /* The rating picker's keys, before the page's own (its Return would leave it) */
    if (usable() && rate_key(window_manager_get_top_window(window_manager()), key)) return STOP;
    /* Return or Centre closes quick settings, as its swipe up does (dialog_quit); stock leaves
     * Return to its Home button and Centre to turning the screen off. A held Return's release
     * goes to the stock filter, which consumes its latch (the hold closed it itself,
     * compact_now_playing). */
    if ((key == KEY_CENTER ||
         (key == KEY_RETURN && !*(volatile unsigned char *)RETURN_RELEASE_LATCH)) &&
        usable()) {
        widget_t *top = window_manager_get_top_window(window_manager());
        if (top && !tk_strcmp(widget_get_prop_str(top, "name", ""), "statusbar_dialog")) {
            if (!tiles_key(top, key)) dialog_quit(top, 0); /* the tiles' Centre and Return */
            return STOP;
        }
        /* The library scan's dialog, once its scan has ended: stock's Return and Cancel only stop
         * a scan (0x4a2574) and do nothing until its timer (0x4a2bac) has counted SCAN_DONE to 3
         * and slept 2 s (1 s until V1.34), ~2.4 s, then close it itself; so a press there seemed
         * lost. The dialog's init clears SCAN_DONE (0x4a2de4). dialog_quit is safe twice, so the
         * timer's own close after ours does nothing. */
        if (top && *(volatile int *)SCAN_DONE &&
            !tk_strcmp(widget_get_prop_str(top, "name", ""), "updatemusic_dialog")) {
            dialog_quit(top, 0);
            return STOP;
        }
    }
    if (search_key(key)) return STOP;
    int result = usb_prompt() ? 0 : stock_keyup_trampoline(ctx, event);
    if (key == KEY_PLAY && hold_released()) return STOP;
    if (result) {
        cancel_center();
        if (key == KEY_PREV || key == KEY_NEXT) drop_wheel();
        /* Keep the home interval independent of rejected list navigation. */
        if (key == KEY_CENTER || !usable()) drop_spin();
        return result;
    }
    /* A volume dialog just opened is the window in front but not yet the window manager's key
     * target: that comes with its open event, on the pass's idle or after its animation. A tick
     * dispatched before then went past it to on_wm_keyup_fun, which opened one more dialog over
     * it; a dark pass takes several ticks, so a dark turn left a stack, each dialog closing 3 s
     * after the last and showing the volume it opened at (#303). The tick steps the volume here,
     * and the dialog's slider with it. */
    widget_t *vol = key == KEY_PREV || key == KEY_NEXT ? vol_top() : (void *)0;
    if (vol && P(window_manager(), W_KEY_TARGET) != vol) {
        vol_step(key);
        widget_t *slider = widget_lookup(vol, "slider_vol", 1);
        if (slider) widget_set_prop_int(slider, "value", g_volume);
        return STOP;
    }
    if (key == KEY_RETURN && st.scrub) { /* ends the scrub without leaving the page */
        np_cancel();
        if (window_manager_get_top_window(window_manager()) == st.np_win) return STOP;
    }
    /* Full-screen lyrics: Return goes back to the column first, as a tap does */
    if (key == KEY_RETURN && st.np_full &&
        window_manager_get_top_window(window_manager()) == st.np_win) {
        np_full(0);
        return STOP;
    }
    /* Home's Settings list goes back to Home's list (coverflow_home_back). */
    if (key == KEY_RETURN && coverflow_home_back(window_manager_get_top_window(window_manager())))
        return STOP;
    /* Return on Home's main list selects Now Playing (its first row); on that row it opens Now
     * Playing with the current queue untouched, and with nothing loaded (no such row) does nothing
     * more. */
    if (key == KEY_RETURN && usable()) {
        widget_t *wm = window_manager(), *top = window_manager_get_top_window(wm);
        widget_t *w = home_menu(top) && !window_manager_is_animating(wm)
                          ? surface_under(top, (void *)0, (void *)0, 1)
                          : (void *)0;
        if (w && load(&g_menu, w, 1) && g_menu.n && g_menu.kind != 3) {
            st.touch_mode = 0;
            if (widget_get_prop_int(w, SEL, -1) != 0) {
                select(&g_menu, 0);
                reveal(&g_menu, 0, 1);
                widget_invalidate_force(w, (void *)0);
            } else if (queue_loaded())
                compact_now_playing();
            return STOP;
        }
    }
    /* Back by button: the page behind shows its row. A sliding page is painted once more, into its
     * closing snapshot, inside stock's handling of this release; it keeps hiding its own row until
     * that is done. */
    if (key == KEY_RETURN && st.touch_mode) {
        rearm(&st.untouch_timer, untouch, 0);
        if (!st.untouch_timer) st.touch_mode = 0;
    }
    if (key != KEY_CENTER && key != KEY_PREV && key != KEY_NEXT) return result;
    if (key == KEY_CENTER) {
        drop_spin();
        fx_cancel();
    } else
        cancel_center();
    if (st.center_timer && (unsigned)time_now_ms() - st.last_center >= DOUBLE_CLICK_MS) {
        unsigned timer = st.center_timer;
        confirm_center((void *)0);
        timer_remove(timer);
    }
    /* An overdue click may change power/lock state; inspect it after its callback. */
    if (!usable()) {
        drop_input();
        return result;
    }
    /* Match the stock power-key release exclusions, including release after long press. */
    if (key == KEY_CENTER &&
        (g_power_longkey || g_ingore_bootkey_flag || *(volatile unsigned char *)BOOT_KEY_GUARD)) {
        /* V1.36's confirm takes every Centre release itself (0x499b9c), so the one that ends the
         * hold that opened Shut Down? never reaches on_wm_keyup_fun, which cleared these: cleared
         * here, or each later Centre in the prompt is dropped as that release (#303). */
        widget_t *held = window_manager_get_top_window(window_manager());
        if (held && !tk_strcmp(widget_get_prop_str(held, "name", ""), "confirminfo_dialog")) {
            g_power_longkey = g_ingore_bootkey_flag = 0;
            *(volatile unsigned char *)BOOT_KEY_GUARD = 0;
        }
        cancel_center();
        return result;
    }
    widget_t *wm = window_manager(), *top = window_manager_get_top_window(wm);
    if (xfade_key(top, key))
        return STOP; /* Crossfade's page: Centre toggles, the wheel sets the length */
    if (eq_key(top, key))
        return STOP; /* EQ's Simple tab, or its tabs: the wheel moves or adjusts, Centre acts */
    if (edit_key(top, key)) {
        drop_input();
        return STOP;
    }

    /* Outside a scrub the volume's band over Now Playing leaves the keys the page's: Centre's
     * presses as on it, the wheel the volume's, and a pending press survives the ticks */
    int np = top == st.np_win || (!st.scrub && vol_band(wm));
    if (!np || window_manager_is_animating(wm) || pointer_down())
        np_cancel();
    else if (key != KEY_CENTER && np_lyrics(key))
        return STOP;
    else if (key == KEY_CENTER || st.scrub)
        return np_key(st.np_win, key);
    /* A keyboard (T9's, every text box's) on top takes Centre as a listed page does: a single press
     * does nothing, a double turns the screen off; stock turned it off on each one (#365). Its
     * wheel stays stock's volume. */
    int kb = key == KEY_CENTER && top && !tk_strcmp(widget_get_type(top), "keyboard");
    if (!allowed_top(top) && !usb_prompt()) {
        drop_input();
        if (!kb) return result;
    }
    /* A double Centre turns the screen off on every listed page, also where the page takes Centre
     * itself, has no row selected or is still sliding in. A list's selected row times its own
     * double press (center_timer). */
    if (key == KEY_CENTER && !st.center_timer) {
        unsigned now = (unsigned)time_now_ms();
        if (top == st.dc_top && now - st.dc_at < DOUBLE_CLICK_MS) {
            st.dc_top = (void *)0;
            drop_input();
            screen_off();
            return STOP;
        }
        st.dc_top = top;
        st.dc_at = now;
    }
    if (kb) return STOP;
    int dir = key == KEY_NEXT ? 1 : key == KEY_PREV ? -1 : 0;
    if (window_manager_is_animating(wm) || pointer_down()) {
        drop_input();
        return dir && window_manager_is_animating(wm) ? hold_wheel(ctx, event, dir) : STOP;
    }
    coverflow_lost_touch();
    if (!dir) coverflow_wheel_land(); /* Centre opens the album the caption names */
    widget_t *w = surface_under(top, (void *)0, (void *)0, dir != 0);
    if (!is_home(top, w) || w != st.home_surface) st.home_surface = (void *)0;
    if (!w || !load(&g_menu, w, 1)) {
        drop_input();
        return dir ? hold_wheel(ctx, event, dir) : result;
    }
    if (st.center_timer && !pending_matches(top, &g_menu)) cancel_center();
    int touch = widget_get_prop_int(w, TOUCH, 0);
    if (touch) {
        stop_scroll(&g_menu);
        prop(w, TOUCH, 0); /* Centre consumes the interrupted gesture too. */
    }
    int cur = reconcile(&g_menu, touch || !moving(&g_menu));
    unsigned now = (unsigned)time_now_ms();
    if (!dir) {
        if (st.center_timer && now - st.last_center < DOUBLE_CLICK_MS) {
            cancel_center();
            return result; /* Let the stock downstream short-press handler turn the screen off. */
        }
        cancel_center();
        if (cur < 0) return STOP;
        st.touch_mode = 0;
        select(&g_menu, g_menu.id[cur]);
        widget_invalidate_force(w, (void *)0);
        st.last_center = now;
        st.center_top = top;
        st.center_surface = w;
        st.center_scope = g_menu.scope;
        st.center_ctx = g_menu.ctx;
        st.center_rows = g_menu.rows;
        st.center_id = g_menu.id[cur];
        row_id_t r = row_id(g_menu.at[cur]);
        st.center_hash = r.one;
        st.center_hash2 = r.two;
        st.center_timer = timer_add(confirm_center, (void *)0, DOUBLE_CLICK_MS);
        st.center_token = st.center_timer;
        if (st.center_timer) {
            prop(top, CONFIRM, (int)st.center_token);
            prop(w, CONFIRM, (int)st.center_token);
            if (g_menu.kind != 2) prop(g_menu.at[cur], CONFIRM, (int)st.center_token);
        } else
            cancel_center(); /* Allocation failure consumes the press without a click. */
        return STOP;
    }
    st.touch_mode = 0;
    if (is_home(top, w)) {
        if (coverflow_wheel_on(w)) return STOP; /* a tick queued as the wheel went raw */
        int speed = ramp(top, w, g_menu.scope, g_menu.ctx, dir, now, CF_FIRST_MS, LIST_RAMP_MS);
        home_step(w, dir, now, speed > 1);
        widget_invalidate_force(w, (void *)0);
        return STOP;
    }
    /* Every accepted tick times the run and takes its place in it, short lists included. */
    int list = g_menu.n; /* row lists: the gentler ramp */
    int step = ramp(top, g_menu.w, g_menu.scope, g_menu.ctx, dir, now,
                    list ? LIST_FIRST_MS : WHEEL_RAMP_MS, list ? LIST_RAMP_MS : WHEEL_RAMP_MS);
    if (g_menu.rows <= SHORT_LIST_MAX) {
        st.wheel_run = 0;
        step = 1;
    }
    native_scrollbar(&g_menu);
    if (g_menu.kind == 3) {
        if (dir > 0)
            slide_menu_scroll_to_next(w);
        else
            slide_menu_scroll_to_prev(w);
    } else if (g_menu.n) {
        int id = widget_get_prop_int(w, SEL, -1);
        /* No letter over a list in an order of its own. Tested here, as at paint the top may
         * already be the page a Return brings back. */
        if (step > 1 && !own_order(widget_get_prop_str(top, "name", "")))
            rearm(&st.letter_timer, letter_expire, LETTER_MS);
        int next = clamp_step(id < 0 ? (cur >= 0 ? g_menu.id[cur] : 0) : id, g_menu.rows - 1,
                              id < 0 ? 0 : dir * step);
        if (next == 0 || next == g_menu.rows - 1) drop_wheel();
        if (next == id) {
            if (!ring_list(&g_menu) || id < 0) {
                stop_scroll(&g_menu);
                widget_invalidate_force(w, (void *)0); /* a wheel wake still clears touch hiding */
                return STOP;
            }
            if (!edge_wraps(&g_menu, id, dir, now)) {
                st.edge_id = id;
                st.edge_dir = dir;
                st.edge_time = now;
                fx_arm(w, dir);
                stop_scroll(&g_menu);
                widget_invalidate_force(w, (void *)0);
                return STOP;
            }
            /* A detent after a pause at the bumped end: carry over to the other end of this list.
             */
            st.bump_dir = 0;
            next = dir > 0 ? 0 : g_menu.rows - 1;
        }
        st.edge_id = -1; /* left the end: the next boundary detent bumps again */
        select(&g_menu, next);
        /* Stop momentum even when the selected row already fits the viewport. */
        reveal(&g_menu, next, 1);
        /* Home's pane repaints in this frame, with the row. */
        if (home_menu(top) && index_of(&g_menu, next) >= 0)
            coverflow_home_row(w, g_menu.at[index_of(&g_menu, next)], next, 0);
        if (owned && id >= 0) buzzeer_switch(1); /* one click per row change, however far */
    } else {
        /* no row to select: the view's own end, not the selection's list_end */
        int at = view_top(&g_menu), end = scroll_end(&g_menu, g_menu.height);
        int next = clamp_step(at, end, dir * RING_STEP * step);
        if (next == 0 || next >= end) st.wheel_run = 0;
        wheel_offset(&g_menu, next);
    }
    widget_invalidate_force(w, (void *)0);
    return STOP;
}
