/* Now Playing's page, keys, scrub and art, split out of navigation.c (src/ui/core/navigation.h).
 *
 * Contents, in file order; each section starts under its banner, a box of asterisks:
 * - Now Playing: scrub and Smart Awake
 * - Now Playing: keys, page and art
 */
#include "ui/core/navigation.h"

/***************************************************************************************************
 * Now Playing: scrub and Smart Awake
 **************************************************************************************************/

/* Paused, the seek waits for Play (scrub_end) and the player's second stands still until then,
 * and the page's timer would put the bar back on it. The bar keeps the
 * target until the player reports it, the track changes or stops, or SETTLE_PLAY_MS of playing
 * pass without it; then the page's timer comes back. */
#define SETTLE_MS 250
#define SETTLE_PLAY_MS 2000
static int settle_poll(const void *info) {
    int sec = -1, total, status = mclGetPlayStatus();
    player_playtime_and_length(&sec, &total);
    if (status == 2) st.settle_played += SETTLE_MS;
    if (st.np_win && np_track() == st.scrub_track &&
        (sec < st.scrub_to - 1 || sec > st.scrub_to + 1) &&
        (status == 3 || (status == 2 && st.settle_played < SETTLE_PLAY_MS)))
        return 8; /* RET_REPEAT: paused, or not there yet */
    st.settle_timer = 0;
    if (st.np_win) playing_timer_start(st.np_win);
    return 0;
}

/* Commits a target the wheel moved, unless the playing track changed since the scrub began; the
 * fill comes back, and the page's timer once the player is there (settle_poll), unless the page is
 * gone. */
void scrub_end(void) {
    if (!st.scrub) return;
    st.scrub = 0;
    stop_timer(&st.scrub_timer);
    int seek = st.scrub_moved && np_track() == st.scrub_track;
    if (seek) st.held_sec = seek_position(st.scrub_to);
    st.scrub_moved = 0;
    if (!st.np_win) return;
    np_fill(0);
    st.settle_played = 0;
    if (seek)
        rearm(&st.settle_timer, settle_poll, SETTLE_MS);
    else
        playing_timer_start(st.np_win);
}

static int scrub_expire(const void *info) {
    st.scrub_timer = 0;
    scrub_end();
    return 0;
}

/* Smart Awake (#57): Now Playing lit in front, a song playing, on its lyrics, info or
 * visualizer page, or its full-screen art in front, holds the screen on as the lyrics wheel does;
 * paused, it times out as usual. */
void keep_lit_poll(void) {
    unsigned now = (unsigned)time_now_ms();
    if (!st.np_slide || now - st.keep_lit_at < 1000) return;
    st.keep_lit_at = now;
    accent(); /* reads the settings */
    widget_t *top = window_manager_get_top_window(window_manager());
    if (st.keep_lit && g_backlight_status && mclGetPlayStatus() == 2 &&
        ((top == st.np_win && widget_get_prop_int(st.np_slide, "value", 0)) ||
         (top && top == st.bc[2])))
        reset_poweroptions_timer(1, 1, 1);
}

void np_cancel(void) {
    unsigned settle = st.settle_timer; /* an earlier scrub's wait; the one scrub_end arms stays */
    stop_timer(&st.np_press);
    scrub_end();
    if (!settle) return;
    stop_timer(&st.settle_timer);
    if (st.np_win) playing_timer_start(st.np_win);
}

/***************************************************************************************************
 * Now Playing: keys, page and art
 **************************************************************************************************/

/* A centre release replayed to stock on_wm_keyup_fun, which turns the screen off (it reads only the
 * event's key). */
void screen_off(void) {
    static const unsigned release[EVENT_KEY / 4 + 1] = { [EVENT_KEY / 4] = KEY_CENTER };
    if (g_backlight_status) on_wm_keyup_fun((void *)0, (void *)release);
}

/* A single centre press, DOUBLE_CLICK_MS on, never while scrubbing (with Single Press Scrub, a
 * double press). */
static int np_single(const void *info) {
    st.np_press = 0;
    screen_off();
    return 0;
}

/* The top window if it is stock's volume dialog (vol_paint), else 0. */
widget_t *vol_top(void) {
    widget_t *top = window_manager_get_top_window(window_manager());
    if (!top || tk_strcmp(widget_get_prop_str(top, "name", ""), "volume_dialog")) return (void *)0;
    return top;
}

/* The volume dialog on top with Now Playing directly under it (where vol_paint draws its band,
 * given the slider and times), else 0. */
widget_t *vol_band(widget_t *wm) {
    widget_t *vol = st.np_win ? vol_top() : (void *)0;
    unsigned n = vol ? widget_count_children(wm) : 0;
    return n > 1 && widget_get_child(wm, n - 2) == st.np_win ? vol : (void *)0;
}

/* Scrub starts from the bar's second; the wheel moves the target until scrub_end. A volume
 * band over the page closes first, as a tap beside its bar does, so the wheel reaches the scrub
 * and the bar shows. The close runs the page's foreground handler, which sets the bar to the
 * player's second and restarts stock's timer: the target is read, and the timer cleared, after
 * it. */
static void scrub_start(void) {
    if (st.scrub || !st.np_slider) return;
    widget_t *vol = vol_band(window_manager());
    if (vol) window_close(vol);
    st.scrub = 1;
    st.scrub_moved = 0;
    st.scrub_to = widget_get_prop_int(st.np_slider, "value", 0);
    st.scrub_track = np_track();
    stop_timer(&st.settle_timer);
    playing_timer_clear(st.np_win);
    np_fill(1);
    rearm(&st.scrub_timer, scrub_expire, SCRUB_MS);
}

/* Single Press Scrub (IPOD SCRUBSINGLE)'s single press, DOUBLE_CLICK_MS on: scrub starts. */
static int np_scrub(const void *info) {
    st.np_press = 0;
    if (g_backlight_status) scrub_start();
    return 0;
}

/* Centre and, while scrubbing, the wheel on the top Now Playing page. A centre press waits
 * DOUBLE_CLICK_MS: a second one starts scrub, else it turns the screen off as anywhere else; with
 * Single Press Scrub the two swap, so a double press turns the screen off as on the lists. While
 * scrubbing one press ends it at once (center_press). The wheel moves the target SCRUB_STEP
 * seconds times the WHEEL_RAMP_MS ramp, within the track, and only previews it: the seek waits
 * for the scrub to end. Neither the volume nor its dialog sees the wheel. */
int np_key(widget_t *top, unsigned key) {
    unsigned now = (unsigned)time_now_ms();
    if (key == KEY_CENTER) {
        int one = (accent(), st.scrub_single);
        int press =
            center_press(&st.np_press, &st.np_press_at, one ? np_scrub : np_single, st.scrub);
        if (one && !press) /* an overdue single press just started a scrub: this one ends it */
            press = 2, st.np_press_at = now;
        if (press != 2) return press ? STOP : 0;
        if (st.scrub) /* one press ends a scrub */
            scrub_end();
        else if (one)
            np_single((void *)0);
        else
            scrub_start();
        return STOP;
    }
    if (np_track() != st.scrub_track) { /* a new track: scrub_end drops the last one's target */
        scrub_end();
        return STOP;
    }
    int dir = key == KEY_NEXT ? 1 : -1;
    /* the step grows while the wheel spins: every tick counts, on the ramp lists had before */
    int step = SCRUB_STEP * ramp(top, st.np_slider, 0, -1, dir, now, WHEEL_RAMP_MS, WHEEL_RAMP_MS);
    int to = clamp_step(st.scrub_to, widget_get_prop_int(st.np_slider, "max", 0), dir * step);
    if (to != st.scrub_to) st.scrub_moved = 1;
    st.scrub_to = to;
    widget_set_prop_int(st.np_slider, "value", to);
    clock_text(st.np_elapsed, 0, to);
    np_sync(top);
    rearm(&st.scrub_timer, scrub_expire, SCRUB_MS);
    return STOP;
}

static int np_gone(void *win, event_t *event) {
    if (win == st.np_win) {
        np_column_gone();
        st.np_win = (void *)0;
        st.np_hash = 0;
        st.np_pos = st.np_album = st.np_remain = st.np_slider = st.np_elapsed = st.np_cover =
            st.np_slide = st.np_lrc = st.np_title = (void *)0;
        st.scrub_moved = 0; /* the page is going: no seek */
        st.np_full = st.lyric_held = st.np_stale = 0;
        stop_timer(&st.genre_timer);
        st.genre_label = (void *)0;
        np_cancel();
        lyrics_gone(); /* the next page's rows may take its rows' place */
    }
    return 0;
}

/* Now Playing's art (either page) follows the player's cover. Stock reloads img_cover only on
 * one-shot flags its 250 ms timer finds set: a song change, a forced refresh, the cover thread's
 * finish. Enlarged Art's timer clears all three while it is open (0x52dac0), so a change it took
 * left the page on the last track's art. Each lit pass, the playing track and the player's file it
 * can use (once g_lastcover_url is this track's: 1 embedded, 2 folder image, 4 downloaded, 3 none:
 * stock's placeholder) are compared with the last, with that file's size and time
 * (now_cover_written); a change reloads the art as stock
 * does, the cached bitmap dropped first (the player writes every track's cover to the same file).
 * The page's opening loads it too (ringnav_playing), whatever stock's init showed: its image could
 * be none or another song's, and with the key already this song's nothing loaded it until the
 * next song. Anything else (parsing, Tidal) keeps stock's image.
 * ponytail: one more decode per track change while the page is up, beside stock's own reload. */
static unsigned np_art(const char **file) {
    unsigned at, n;
    void *r = queue_now(&at, &n);
    unsigned char type = now_cover(r, file);
    unsigned written = now_cover_written(*file);
    if (type == 3) *file = "play_defaultcover"; /* none: stock's placeholder */
    return *file ? fnv(hash_bytes(FNV_SEED, &type, 1), (const unsigned char *)P(r, REC_PATH)) ^
                       written
                 : 0;
}
/* np_art's key alone: the playing track and its cover file, 0 while the player has none. At a
 * Glance's ground is sampled again when it moves (lock_glance.c). */
unsigned np_art_key(void) {
    const char *file;
    return np_art(&file);
}
/* img_cover takes the player's file of np_art's key, if it has one. */
static void np_art_load(unsigned key, const char *file) {
    st.np_art = key;
    if (!file || !st.np_cover) return;
    image_manager_unload_bitmap_by_name(image_manager(), file);
    image_base_set_image(st.np_cover, file);
    widget_invalidate_force(st.np_cover, (void *)0);
    np_ground(file);
}
void np_art_poll(void) {
    const char *file;
    if (!st.np_cover || !g_backlight_status) return;
    unsigned key = np_art(&file);
    if (key != st.np_art) np_art_load(key, file);
}

/* Stock's update (0x53cf08, from the page's 250 ms timer) writes the title, artist, heart and
 * lyric rows only when forced or while a one-shot flag it clears (g_autochange_flag on a change,
 * g_forcerefresh_flag) is set; the art and "3 of 12" follow the queue each pass. After a skip, or
 * a change while dark, the page could keep the last song's title and heart until a tap; a forced
 * update heals it (the page's return to the front runs one, 0x53d9f0). Before each lit paint
 * (ringnav_wm_paint), with the page in front, the playing track and the title and artist the
 * update draws (g_song_name, g_song_artist, hashed whole: bounded, whatever stock wrote) are
 * compared with the last, and a change forces the update: the first lit frame after a dark
 * change, and the frame after a skip's tags land, show the new song. Not while a scrub or a
 * paused seek holds the bar, which the update sets to the player's second. The album and "3 of
 * 12" are synced first, so their writes land before the paint, not inside it, where an
 * invalidate can be dropped. ponytail: inferred; which stock path misses the change is not
 * traced. A skip can force it twice (the queue moves before the title is written). The rating
 * badge follows within its 500 ms tick (ratings.c rate_tick). */
static unsigned np_shown(void) {
    return np_track() ^ hash_bytes(hash_bytes(FNV_SEED, g_song_name, 512), g_song_artist, 256);
}
void np_update_poll(void) {
    if (!st.np_win || !g_backlight_status || st.scrub || st.settle_timer ||
        window_manager_get_top_window(window_manager()) != st.np_win)
        return;
    np_sync(st.np_win);
    unsigned key = np_shown();
    if (key == st.np_seen && !st.np_stale) return;
    int force = key != st.np_seen;
    st.np_seen = key;
    ((int (*)(widget_t *, int))0x53cf08)(st.np_win, force);
    st.np_stale = 0; /* after: the lyric follow inside it scrolls at once (ringnav_lyric_follow) */
}

/* The page's 250 ms timer (0x53d810) runs the update through here (NP_TICK in tools/build.py),
 * lit or dark, as long as the page is open. With the screen off it is skipped unless it is forced
 * or a flag it consumes is set (g_autochange_flag, g_forcerefresh_flag, g_playcover_finishflag),
 * so what they drive (the flags' clearing, the heart and its SyncLink notice, the art) happens on
 * the tick it did. What is skipped only draws: the times, the bar, the play state, the lyric line
 * and the info page. A stream (play types 0xf1, 0xf2) is never skipped: its change shows the
 * buffering spinner and starts its animation, which only a later tick stops. The timer's Enlarged
 * Album Art countdown, after this call, runs as before. A skip leaves the page owed an update,
 * which the first lit frame with it in front runs (np_update_poll). */
int ringnav_np_tick(widget_t *win, int force) {
    if (!g_backlight_status && !force && !g_autochange_flag && !g_forcerefresh_flag &&
        !g_playcover_finishflag && (unsigned)mclGetPlayType() - 0xf1u > 1)
        return st.np_stale = 1, 0; /* stock's update answers 0 */
    int ret = ((int (*)(widget_t *, int))0x53cf08)(win, force);
    st.np_stale = 0; /* after, as np_update_poll: the timer can run the owed update first */
    return ret;
}

/* playing_page_init: stock builds the page and starts its 250 ms timer, then the iPod labels bind.
 * Require Output with none to play to: stock toasts, closes the window it was given and
 * returns STOP before it builds anything (0x53e4b4), so nothing binds. With no song loaded
 * (queue_loaded) an open that only looks (no context, or class 0xff: Home's row and card, the
 * Return hold, Quick Settings, the lock screen) closes the window the same way,
 * as an iPod has no Now Playing then; a play (another class) opens as before. ponytail: the window
 * is made before its init, as for stock's refusal; an opener that checked first would skip making
 * it. */
int ringnav_playing(widget_t *win, void *ctx) {
    if (win && !queue_loaded() && (!ctx || I(ctx, 8) == 0xff)) {
        window_close(win);
        return STOP;
    }
    if (st.np_full)
        np_full(0); /* another Now Playing: the last one's lyrics back in their column */
    /* and their place: np_gone leaves a page this one replaces alone */
    st.lyric_held = 0;
    int result = stock_playing_trampoline(win, ctx);
    if (!win || result == STOP) return result;
    rate_bind(win);
    /* np_gone leaves a replaced page's state alone: its Genre line is that page's. */
    stop_timer(&st.genre_timer);
    st.genre_label = (void *)0;
    st.np_win = win;
    st.np_pos = widget_lookup(win, "label_ipod_pos", 1);
    st.np_album = widget_lookup(win, "label_ipod_album", 1);
    st.np_slider = widget_lookup(win, "slider_play", 1);
    st.np_remain = widget_lookup(win, "label_ipod_remain", 1);
    st.np_elapsed = widget_lookup(win, "label_playtime", 1);
    st.np_cover = widget_lookup(win, "img_cover", 1);
    st.np_title = widget_lookup(win, "scrlabel_title", 1);
    st.np_bold = -1;
    st.np_slide = widget_lookup(win, "slide_view", 1);
    st.np_lrc = widget_lookup(win, "scroll_lrc", 1);
    st.lyric_song = st.lyric_rows_song = np_track(); /* no song change at the start */
    lyric_init();                                    /* the rows stock's init built */
    widget_t *lyric = widget_lookup(win, "view_lyric", 1);
    static const unsigned touch[] = { EVT_POINTER_DOWN, EVT_POINTER_UP_BEFORE, EVT_POINTER_ABORT };
    for (unsigned i = 0; lyric && i < sizeof touch / sizeof *touch; ++i)
        widget_on(lyric, touch[i], np_lyric_touch, (void *)0);
    st.np_hash = 0;
    st.np_seen = np_shown(); /* stock's init drew it */
    const char *file;
    unsigned art = np_art(&file);
    np_art_load(art, file); /* not left to stock's init, which can show none or another song's */
    st.np_left = -1;
    np_fill(0);
    np_theme();
    np_column_open(win); /* Tether's title and controls under the cover, and their swipe */
    widget_on(win, EVT_DESTROY, np_gone, win);
    int sec = -1, total = 0;
    player_playtime_and_length(&sec, &total);
    /* Stock's first update sets the value before the max, so the asset's max clamps it and the
     * bar sits short until the next tick: set them again, max first. */
    if (st.np_slider && total > 0) {
        widget_set_prop_int(st.np_slider, "max", total);
        widget_set_prop_int(st.np_slider, "value", sec);
    }
    /* A paused seek still waiting for Play, the player's second unmoved: the bar shows its target
     * again, held as scrub_end holds it (settle_poll). Resumed or another track drops it. */
    if (st.held_sec && st.held_sec == sec + 1 && np_track() == st.scrub_track &&
        mclGetPlayStatus() == 3 && st.np_slider) {
        playing_timer_clear(win);
        widget_set_prop_int(st.np_slider, "value", st.scrub_to);
        clock_text(st.np_elapsed, 0, st.scrub_to);
        st.settle_played = 0;
        rearm(&st.settle_timer, settle_poll, SETTLE_MS);
    } else
        st.held_sec = 0;
    np_sync(win);
    visualizer_attach(win);
    return result;
}

/* The song name and its shade fade out together, BC_STEPS steps BC_STEP_MS apart. */
static int bc_fade(const void *info) {
    int n = ++st.bc_step;
    if (n == 1) st.bc_timer = timer_add(bc_fade, (void *)0, BC_STEP_MS); /* this one ends */
    for (int i = 0; i < 2; ++i)
        if (st.bc[i]) widget_set_opacity(st.bc[i], 255u * (unsigned)(BC_STEPS - n) / BC_STEPS);
    if (n < BC_STEPS) return n == 1 ? 0 : 8; /* RET_REPEAT */
    st.bc_timer = 0;
    return 0;
}

int bc_gone(void *win, event_t *event) {
    stop_timer(&st.bc_timer);
    stop_timer(&st.bc_repaint);
    st.bc[0] = st.bc[1] = st.bc[2] = (void *)0;
    return 0;
}

/* Shows the song name and its shade again for BC_MS, then fades them out. */
void bc_show(void) {
    stop_timer(&st.bc_timer);
    for (int i = 0; i < 2; ++i)
        if (st.bc[i]) widget_set_opacity(st.bc[i], 255);
    st.bc_step = 0;
    st.bc_track = np_track();
    st.bc_timer = timer_add(bc_fade, (void *)0, BC_MS);
}

static int bc_repaint(const void *info) {
    st.bc_repaint = 0;
    if (st.bc[2]) widget_invalidate_force(st.bc[2], (void *)0);
    return 0; /* RET_REMOVE */
}

/* The full-screen art takes its cover's shape: the largest w:h box centred on the window whose
 * corners clear the glass by GLASS_SLACK, as tools/ipod.py sizes the square BC_ART, with the shade
 * and song name on its foot. Checked as the window paints; the image is decoded for its shape only
 * when the track, stock's cover of it or the image changes, and the box is sized again when that
 * shape or the box (a layout back to the square) changes. Stock names the player's one file per
 * kind by g_playcover_type (0x52d828), so one counts only once it is the type's and g_lastcover_url
 * is this track's, as Home's art; until then the art keeps the shape of g_lastcover_url's cover, or
 * the square once that changes. The file is decoded past the image manager's cached copy, which may
 * be the last track's; the file's size and time count too (np_art). Stock's
 * default_bigcover placeholder is the square. */
void bc_fit(widget_t *win) {
    widget_t *img = widget_lookup(win, "img_bigcover", 1), *shade = st.bc[1], *title = st.bc[0];
    const char *name = img ? widget_get_prop_str(img, "image", "") : "";
    unsigned at, n;
    const char *cover;
    unsigned type = now_cover(queue_now(&at, &n), &cover);
    unsigned box = img ? (unsigned)(I(img, W_W) << 16 | I(img, W_H)) : 0;
    unsigned key = fnv(np_track() ^ type, (const unsigned char *)name) ^ now_cover_written(cover);
    if (!img || !shade || !title || (key == st.bc_key && box == st.bc_box)) return;
    int player = tk_str_end_with(name, "/tmp/coverpic.jpg") ||
                 tk_str_end_with(name, "/tmp/externpic.jpg") ||
                 tk_str_end_with(name, "/tmp/album_tidal.jpg");
    const char *own = type == 1                ? "/tmp/coverpic.jpg"
                      : type == 2 || type == 4 ? "/tmp/externpic.jpg"
                                               : "";
    unsigned bitmap[64], url = fnv(0, (const unsigned char *)g_lastcover_url);
    if (key != st.bc_key && player && !(*own && tk_str_end_with(name, own))) {
        if (url != st.bc_url) st.bc_shape = 1 << 16 | 1;
    } else if (key != st.bc_key) {
        st.bc_shape = 1 << 16 | 1,
        st.bc_url = url; /* the square when it won't load or is past 4:1 */
        if (tk_strcmp(name, "default_bigcover")) {
            image_manager_unload_bitmap_by_name(image_manager(), name);
            if (!widget_load_image(img, name, bitmap)) {
                if (bitmap[0] && bitmap[1] && bitmap[0] < 1 << 16 && bitmap[1] < 1 << 16 &&
                    bitmap[0] <= 4 * bitmap[1] && bitmap[1] <= 4 * bitmap[0])
                    st.bc_shape = bitmap[0] << 16 | bitmap[1];
                widget_unload_image(img, bitmap);
            }
        }
    }
    st.bc_key = key, st.bc_box = box;
    unsigned w = st.bc_shape >> 16, h = st.bc_shape & 0xffff;
    for (int s = 374; s > 2; s -= 2) {
        int bw = w >= h ? s : (int)(s * w / h), bh = w >= h ? (int)(s * h / w) : s;
        int x = (375 - bw) / 2, y = (320 - bh) / 2, dx = GLASS_R + GLASS_SLACK - x,
            dy = GLASS_R - y;
        if (bh > 320 || (dx > 0 && dy > 0 && dx * dx + dy * dy > GLASS_R * GLASS_R)) continue;
        if (I(img, W_X) == x && I(img, W_Y) == y && I(img, W_W) == bw && I(img, W_H) == bh) return;
        int sh = I(shade, W_H), foot = y + bh - sh;
        widget_move_resize(title, x + BC_TITLE_PAD, foot + I(title, W_Y) - I(shade, W_Y),
                           bw - 2 * BC_TITLE_PAD, I(title, W_H));
        widget_move_resize(shade, x, foot, bw, sh);
        widget_move_resize(img, x, y, bw, bh);
        st.bc_box = (unsigned)(bw << 16 | bh);
        rearm(&st.bc_repaint, bc_repaint, 0); /* AWTK drops what a paint invalidates */
        return;
    }
}
