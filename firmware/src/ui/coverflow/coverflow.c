/* Coverflow (docs/internals.md): the stock Local Music albums on a stock slide_menu, the way
 * PictureFlow reads Rockbox's database. No tag reads: albums and tracks come from the stock library
 * queries, and the only thing Coverflow owns is a thumbnail cache, built on a modal screen by one
 * pthread that touches only files, the two stock art locks and the volatile counters below. */
#include "coverflow.h"
#include "ui/library/playlist_art.h"

#define LAST_ALBUM ART_DIR "/album" /* the centre album's key, so a reboot opens on it */
#define ART_NEAR 3 /* real art only this many covers either side, like PictureFlow's cache */

cf_page_t cf __attribute__((section(".scratch")));

static int pick(void *ctx, event_t *event);

/* The album list is kept across opens until songtable changes. Only these three stock functions
 * write it; each moves the generation before and after it runs, so a list queried meanwhile is
 * never kept. The scans run on stock's scan thread, and first walk the card for folder markers. */
volatile unsigned library_gen __attribute__((section(".scratch"))); /* also Most Played's */
static int library_write(int (*stock)(void *, void *), void *a, void *b) {
    ++library_gen;
    int result = stock(a, b);
    ++library_gen;
    return result;
}
/* Stock's songtable has only its primary key, so an album's songs (getMusicByAlbum's like, on the
 * UI thread at each album open), a file's row (deleteMusicFromMusicDb, the folder scan's check and
 * refresh) and Recently Added each read the whole table. Update Library drops the table, and
 * its indexes with it, so a scan ends by adding them: on its own thread and stock's shared handle,
 * while the library still reads as scanning. A library no scan has run on since has none and reads
 * as before. A reader on another connection makes the create fail (after the 500 ms the shared
 * connection waits since playlist art, stock_db_open), until the next scan. time_create is desc:
 * an index keeps equal keys in rowid order, as stock's sort did,
 * so songs of one second (a CUE image's tracks) keep their order newest first (Recently Added,
 * getAllMusic(3)); oldest first (getAllMusic(4)) library_query adds id for it. ponytail: the album
 * groupings (getAllAlbum, ALBUM_SQL, an artist's albums) walk songtable_album too, a row lookup
 * each in album order: over twice a scan's page reads (docs/internals.md).
 *
 * A full scan (drops): toolsInitDatabase drops songtable and creates it again on the connection
 * the tools* functions share, which waits only 500 ms for a reader (stock_db_open). A count
 * still reading songtable on its own connection made the drop fail, then the create, and stock
 * skipped the update without a word.
 *
 * So the scan's thread waits for the counts first (library_counting), outside SQLite; Back ends
 * the wait and the scan. */
static int library_scan(int (*stock)(void *, void *), void *a, void *b, int drops) {
    if (drops) {
        while (library_counting() && !toolsGetUserStop()) usleep(100000);
        if (toolsGetUserStop()) return 1; /* as wait_scan skips a stopped scan: nothing changes */
    }
    library_scope_scan();
    int result = library_write(stock, a, b);
    toolsUpdateDbTable(
        "/mnt/data/database.db",
        "create index if not exists songtable_album on songtable(album collate nocase);"
        "create index if not exists songtable_filename on songtable(filename);"
        "create index if not exists songtable_time_create on songtable(time_create desc)");
    /* Scan Song Durations' pass after a whole scan: a stopped one leaves part of the library */
    if (!toolsGetUserStop()) durations_scanned();
    return result;
}
int coverflow_scan_all(void *a, void *b) {
    return library_scan(stock_scan_all_trampoline, a, b, 1);
}
/* toolsGetFileCreateTime (0x5d0954) dates a song (time_create, Recently Added's order) by stat's
 * st_ctime, on FAT32 the directory entry's creation time, but by st_atime on exFAT cards, where
 * stat has no creation time; every read moves that, so a full update dated the whole library to
 * its own day (#170, #188). statx reports the creation stamp exFAT keeps (stock's kernel has the
 * mainline driver); the o32 syscall itself, as demo imports no statx. docs/internals.md has the
 * rest. ponytail: a file whose filesystem reports no stamp takes stock's date and drifts as
 * before. */
#ifndef PEQ_HOST
__asm__(".globl ringnav_statx\nringnav_statx:\nli $v0, 4366\nsyscall\njr $ra\nnop\n");
int ringnav_file_created(const char *path) {
    unsigned sx[64]; /* struct statx: stx_mask first, stx_btime.tv_sec at byte 80 */
    if (ringnav_statx(-100, path, 0, 0x800, sx) == 0 && (sx[0] & 0x800) && sx[20])
        return (int)sx[20];
    return stock_file_created_trampoline(path);
}
#endif
int coverflow_scan_folder(void *a, void *b) {
    return library_scan(stock_scan_folder_trampoline, a, b, 0);
}
int coverflow_delete_song(void *a, void *b) {
    return library_write(stock_delete_song_trampoline, a, b);
}

/* The queue menu resolves the live track list again after its dialog closes. */
void *coverflow_tracks(widget_t *page) {
    return page == cf.page && cf.screen == TRACKS ? cf.tracks : 0;
}

/* The live cover at the centre, an album's or a playlist's: never a Sort or All albums card, nor
 * with a screen change due */
static void *centred(widget_t *page, int playlists) {
    if (page != cf.page || cf.screen != COVERS || !cf.slide || cf.timer ||
        (cf.scoped == PLAYLISTS) != playlists)
        return 0;
    unsigned i = (unsigned)I(cf.slide, SLIDE_INDEX);
    return cf.albums && i < deque_size(cf.albums) ? deque_at(cf.albums, i) : 0;
}
void *coverflow_album(widget_t *page) { return centred(page, 0); }
/* The playlist a hold is on (navigation.c), its container record, a copy of the list's */
void *coverflow_playlist(widget_t *page) { return centred(page, 1); }

widget_t *text(widget_t *parent, int x, int y, int w, int h) {
    widget_t *label = hscroll_label_create(parent, x, y, w, h);
    widget_use_style(label, "s_scrlabel_white20c");
    set_hscroll_label_attribute(label);
    widget_set_prop_int(label, "loop", 1);
    return label;
}

/* A text in style at px in color. */
widget_t *label(widget_t *parent, int x, int y, int w, int h, const char *style, int px,
                unsigned color) {
    widget_t *l = text(parent, x, y, w, h);
    widget_use_style(l, style);
    widget_set_prop_int(l, "style:normal:font_size", px);
    widget_set_prop_int(l, "style:normal:text_color", (int)color);
    return l;
}

/* A black page named name, with its destroy (given the page) and Return handlers; 0 when none. */
widget_t *page_open(const char *name, int (*closed)(void *, event_t *),
                    int (*keyup)(void *, event_t *)) {
    widget_t *page = window_create(0, 0, 0, 0, 0);
    if (!page) return 0;
    widget_set_name(page, name);
    widget_set_prop_int(page, "style:normal:bg_color", (int)0xff000000u);
    widget_on(page, EVT_DESTROY, closed, page);
    widget_on(page, EVT_KEY_UP, keyup, 0);
    motion_open(page, name);
    return page;
}

#define TITLE_ON_SHOW 0 /* page_title's n when the caller writes the title again */

/* A page's title row, the theme's height (list_head.c draws the header from it). n: its rows, or
 * TITLE_ON_SHOW. */
widget_t *page_title(widget_t *body, const char *caption, int n) {
    const theme_t *T = theme();
    int x = T->page_x;
    widget_t *title = text(body, x, 0, 375 - 2 * x, T->page_title_h);
    widget_set_text_utf8(title, caption);
    return title;
}

/* A list view in parent from y, w wide and at most h high, for n item_h rows; its scroll view. */
static widget_t *rows_view(widget_t *parent, int y, int w, int h, int n, int item_h) {
    int rows = n * item_h < h ? n * item_h : h;
    widget_t *lv = list_view_create(parent, 0, y, w, rows);
    widget_set_prop_int(lv, "item_height", item_h);
    /* The theme's default list_view is a light card; stock pages paint theirs black inline. */
    widget_set_prop_int(lv, "style:normal:bg_color", (int)0xff000000u);
    widget_set_prop_int(lv, "style:normal:border_color", 0);
    widget_t *view = scroll_view_create(lv, 0, 0, w, rows);
    widget_set_prop_int(view, "yslidable", 1);
    widget_set_prop_int(view, "xslidable", 0);
    widget_set_prop_int(view, "virtual_h", n * item_h);
    return view;
}

/* The peq_ui.c page: a title bar (*title, unless 0: its caller writes it again, so it stays on
 * show) over n item_h rows (page_h) in body, down to the page's bottom (the last row's selection
 * meets the screen's edge) or shrunk so the list's white background never shows below a short list.
 */
widget_t *page_list(widget_t *page, widget_t *body, widget_t **title, const char *caption, int n,
                    int item_h) {
    int h = widget_get_prop_int(page, "h", client_h());
    item_h = page_h(item_h);
    widget_destroy_children(body);
    widget_set_visible(body, 1, 0);
    widget_t *t = page_title(body, caption, title ? TITLE_ON_SHOW : n);
    if (title) *title = t;
    widget_t *view = rows_view(body, I(t, W_H), 375, h - I(t, W_H), n, item_h);
    widget_invalidate_force(page, 0);
    return view;
}

/* page_list for a page with a name of its own and a message for no rows, its title then. */
widget_t *page_list_or(widget_t *page, widget_t *body, const char *name, const char *none, int n,
                       int item_h) {
    return page_list(page, body, 0, n ? name : none, n, item_h);
}

/* The stock page_list heights, 48 a row and 64 a row with a detail, as the theme's. */
int page_h(int h) {
    const theme_t *T = theme();
    return h == 64 ? T->page_detail : h == 48 ? T->page_row : h;
}

/* The theme's page rows' text column. */
int page_x(void) { return theme()->page_x; }

/* A page_list caption written again. */
void page_retitle(widget_t *page, widget_t *title, const char *caption) {
    widget_set_text_utf8(title, caption);
}

static widget_t *list(const char *title, int n) {
    return page_list(cf.page, cf.body, &cf.title, title, n, 48);
}

/* One row of a page_list (48px, the theme's page_h) or, with a detail (library_lists.c's Most
 * Played), a taller one: the caption over the detail in 16px #AAAAAA, stock's s_scrlabel_gray24l
 * grey, in the theme's boxes and fonts. iPod left-aligns them, as every stock list. Returns the
 * row. */
widget_t *page_row_detail(widget_t *view, int index, const char *caption, const char *detail,
                          int (*click)(void *, event_t *)) {
    const theme_t *T = theme();
    int h = page_h(detail ? 64 : 48), x = T->page_x, w = 375 - 2 * x;
    widget_t *item = list_item_create(view, 0, index * h, 375, h);
    widget_use_style(item, "s_listitem_black");
    widget_t *label = text(item, x, detail ? T->page_cap_y : 0, w, detail ? T->page_cap_h : h);
    widget_use_style(label, "s_scrlabel_white20l");
    widget_set_text_utf8(label, caption);
    theme_font(label, detail ? ROLE_TALL : ROLE_TITLE, FONT_ROW);
    if (detail) {
        label = text(item, x, T->page_det_y, w, T->page_det_h);
        widget_use_style(label, "s_scrlabel_white20l");
        widget_set_prop_int(label, "style:normal:text_color", (int)0xffaaaaaau);
        widget_set_prop_int(label, "style:normal:font_size", 16);
        widget_set_text_utf8(label, detail);
        theme_font(label, ROLE_META, FONT_ROW);
    }
    widget_on(item, EVT_CLICK, click, (void *)(long)index);
    return item;
}

/* Stock's list_into chevron at the right of a full-width row h high, as the Library's (its glyph
 * at x 322 to 332), the row's labels narrowed to end before it. Shared with peq_ui.c. */
void row_into(widget_t *item, int h) {
    for (unsigned i = 0, n = widget_count_children(item); i < n; ++i) {
        widget_t *label = widget_get_child(item, i);
        widget_move_resize(label, I(label, W_X), I(label, W_Y), 316 - I(label, W_X), I(label, W_H));
    }
    widget_t *into = image_create(item, 302, 0, 50, h);
    image_base_set_image(into, "list_into");
}

/* A page_row_detail row that opens another page, with row_into's chevron. An empty detail centres
 * the caption in its 64px row, beside the chevron. */
widget_t *page_row_detail_into(widget_t *view, int index, const char *caption, const char *detail,
                               int (*click)(void *, event_t *)) {
    widget_t *item = page_row_detail(view, index, caption, detail, click);
    const theme_t *T = theme();
    int h = page_h(detail ? 64 : 48);
    if (detail && !*detail)
        widget_move_resize(widget_get_child(item, 0), T->page_x, 0, 375 - 2 * T->page_x, h);
    row_into(item, h);
    return item;
}

void page_row_into(widget_t *view, int index, const char *caption,
                   int (*click)(void *, event_t *)) {
    page_row_detail_into(view, index, caption, 0, click);
}

/* clip: the canvas clip, read into old, narrowed to x, y, w, h; false when nothing shows. Shared
 * with navigation.c. */
int clip_within(canvas_t *canvas, int *old, int *clip, int x, int y, int w, int h) {
    canvas_get_clip_rect(canvas, old);
    clip[0] = old[0] > x ? old[0] : x;
    clip[1] = old[1] > y ? old[1] : y;
    clip[2] = (old[0] + old[2] < x + w ? old[0] + old[2] : x + w) - clip[0];
    clip[3] = (old[1] + old[3] < y + h ? old[1] + old[3] : y + h) - clip[1];
    if (clip[2] < 0) clip[2] = 0;
    if (clip[3] < 0) clip[3] = 0;
    return clip[2] && clip[3];
}

/* Resume, play counts, the last album and Boot to: each file is written whole, to a .tmp, synced
 * and renamed. Shared with navigation.c. */
int blob_io(const char *path, const char *tmp, void *buf, unsigned size, int write) {
    void *f = fopen(write ? tmp : path, write ? "wb" : "rb");
    if (!f) return 0;
    int ok = write ? fwrite(buf, size, 1, f) == 1 : fread(buf, size, 1, f) == 1;
    if (write && (fflush(f) || fsync(fileno(f)))) ok = 0;
    if (fclose(f) || !ok) {
        if (!write) memset(buf, 0, size);
        return 0;
    }
    return !write || !rename(tmp, path);
}

/* A table kept whole in path (play counts, saved places, ratings) read into buf: 1 with what the
 * file holds and zeros after it, all zeros with no file; 0 when it could not be read (buf zeros),
 * so the caller keeps it unread, saves nothing over it and reads it again at the next use. A
 * save's read counts in fails when the fault is the file's own (a read error, or EIO at the
 * open; never EMFILE, ENOMEM or the like): the third sets the file aside as <path>.bad and
 * answers an empty table, so a file that stays unreadable does not stop the saves for good.
 * ponytail: a file set aside is never read back (the flash is not reachable to move it back),
 * and no copy is kept when the rename fails or a <path>.bad is already there (the first one is
 * kept): the next save then replaces the unreadable file. */
int blob_load(const char *path, void *buf, unsigned size, unsigned *fails) {
    memset(buf, 0, size);
    void *f = fopen(path, "rb");
    int e = f ? 0 : *__errno_location(), bad = f && (fread(buf, 1, size, f), ferror(f));
    int closed = !f || !fclose(f);
    if (f ? !bad && closed : e == 2) return 1; /* read, or ENOENT */
    memset(buf, 0, size);
    if (!fails || !(bad || e == 5) || ++*fails < 3) return 0; /* 5: EIO */
    char aside[64];
    tk_snprintf(aside, sizeof aside, "%s.bad", path);
    if (access(aside, 0)) rename(path, aside);
    return 1;
}

/* Stock pattern (album rows, Now Playing): load the file, set it, drop the load's reference, so the
 * next paint decodes the file again rather than a stale cached copy. Returns 0 when the load fails,
 * as for the empty "no art" marker. size, if given, gets the image's width and height (bitmap_t
 * w @0, h @4). */
int image_show(widget_t *img, const char *url, unsigned *size) {
    unsigned bitmap[64]; /* bitmap_t */
    if (widget_load_image(img, url, bitmap)) return 0;
    if (size) size[0] = bitmap[0], size[1] = bitmap[1];
    image_base_set_image(img, url);
    widget_unload_image(img, bitmap);
    widget_invalidate_force(img, 0); /* A reused file URL still contains new pixels. */
    return 1;
}

/* Touch (docs/internals.md#coverflow-touch). The slide_menu stays insensitive: the covers' view
 * takes the touch and moves the offset itself, so stock's drag and throw never run. A drag follows
 * the finger, CF_DRAG_PX an album; the release glides on at the finger's speed, decelerating,
 * through the wheel's own animator (carousel_glide), to the cover that speed reaches; a tap brings
 * a side cover to the centre or opens the centre one. A touch while the covers move stops them.
 * The press is the covers' view's; the moves and the release are the page's, so a release off the
 * covers still ends the touch, and one never seen ends at the next key (coverflow_lost_touch). */
#define CF_SAMPLES 8

/* EASE_FOLLOW (docs/internals.md#coverflow-step): a step follows its goal, critically damped, so a
 * tick moves the goal and never the speed. Over s time constants from the live offset, d px short
 * of the goal with speed v, what is left is (d + (d - v tau) s) e^-s, and the animator's share is
 * 1 - (1 + a s) e^-s with a = 1 - v tau / d. Run by stock's animator, as a float easing. */
static struct {
    int d, tau;
    float a, span; /* span: the run's length, in time constants */
} ff __attribute__((section(".scratch")));

/* e^-s, s under 256: (e^(-s/256))^256, smooth and falling, about .1% over at s = 7. */
float ff_decay(float s) {
    float x = 1 - s / 256 + s * s / 131072;
    for (int i = 0; i < 8; ++i) x *= x;
    return x;
}
float coverflow_follow(float k) {
    if (k >= 1) return 1;
    float s = k * ff.span;
    return 1 - (1 + ff.a * s) * ff_decay(s);
}
/* A run d px long at time constant tau ms, picking up the speed elapsed ms into the last one (< 0:
 * from rest). Returns its ms: until within half a px of the goal, as stock's update truncates, so
 * the share's jump to 1 is one whole px at most. A goal right ahead of a cover too fast to stop for
 * it (a < 0) gives up the speed it can't use. */
int coverflow_follow_aim(int d, int tau, int elapsed) {
    float a = 1, e = 1, s = 0, size = (float)ABS(d);
    if (elapsed >= 0 && d) {
        s = (float)elapsed / (float)ff.tau;
        float v = (float)ff.d * (1 - ff.a + ff.a * s) * ff_decay(s) / (float)ff.tau;
        a = 1 - v * (float)tau / (float)d;
        if (a < 0) a = 0;
    }
    s = 0;
    do {
        s += .25f;
        e *= .7788008f; /* e^-1/4 */
    } while (size * (1 + a * s) * e > .5f);
    ff.d = d, ff.tau = tau, ff.a = a, ff.span = s;
    return (int)(s * (float)tau);
}
static struct {
    int down, drag, caught, x, y, from, n; /* from: the offset at the press, or the drag's start */
    int sx[CF_SAMPLES];
    unsigned st[CF_SAMPLES];
} tc __attribute__((section(".scratch")));

/* A finger on the covers: they move with it, or are held where it caught them, or follow the
 * position bar's scrub */
int touched(void) { return tc.down || coverflow_position_held(); }

int stride_of(widget_t *s) { return slide_menu_item_width(s) + I(s, SLIDE_SPACER); }
static int round_stride(int off, int stride) {
    return floor_div(2 * off + stride, 2 * stride) * stride;
}

/* An artist's albums give past an end as iOS's rubber band, x * 0.55 / (1 + x * 0.55 / D) with
 * D 2/5 of a stride, so the centre never reaches past half a cover (visual() would wrap there);
 * not rubber: they stop at the end. mode 0 clamps, 1 gives the rubber band, -1 bound's inverse past
 * an end: a touch catching the rubber band (or a wheel bounce) drags on from where it shows, not
 * from a band stretched again. */
static int bound(int off, int stride, int mode) {
    widget_t *s = cf.slide;
    if (!coverflow_bounded(s)) return off;
    int i = I(s, SLIDE_INDEX), hi = i * stride,
        lo = (i + 1 - (int)widget_count_children(s)) * stride;
    int edge = off > hi ? hi : off < lo ? lo : off, x = off - edge, a = ABS(x), d = 2 * stride / 5;
    if (!x || mode == 0) return edge;
    if (mode > 0) {
        a = a * 11 * d / (a * 11 + 20 * d);
        return edge + (x < 0 ? -a : a);
    }
    if (a >= d) return off;
    a = 20 * d * a / (11 * (d - a));
    return edge + (x < 0 ? -a : a);
}

/* px/s over the last 100 ms of moves; 0 if the finger rested CF_STILL_MS before lifting. */
static int velocity(unsigned now) {
    int last = (tc.n - 1) % CF_SAMPLES, first = last;
    if (!tc.n || now - tc.st[last] > CF_STILL_MS) return 0;
    for (int k = 1; k < (tc.n < CF_SAMPLES ? tc.n : CF_SAMPLES); ++k) {
        int j = (tc.n - 1 - k) % CF_SAMPLES;
        if (tc.st[last] - tc.st[j] > 100) break;
        first = j;
    }
    int dt = (int)(tc.st[last] - tc.st[first]),
        v = dt ? (tc.sx[last] - tc.sx[first]) * 1000 / dt : 0;
    return v > CF_VMAX ? CF_VMAX : v < -CF_VMAX ? -CF_VMAX : v; /* a burst of queued moves */
}

static void sample(int x, unsigned t) {
    tc.sx[tc.n % CF_SAMPLES] = x, tc.st[tc.n % CF_SAMPLES] = t;
    ++tc.n;
}

/* When the event was posted: moves queued behind a frame are dispatched together, but keep their
 * own times. 0 (unstamped) takes the dispatch time. */
static unsigned stamp(event_t *event) {
    unsigned t = (unsigned)I(event, EVENT_TIME);
    return t ? t : time_now_ms();
}

/* The covers glide on from the release (v px/s, 0 to settle) to a whole cover: where the speed
 * carries them in CF_PROJECT_MS, never back against a flick, starting at the finger's speed. */
static void release(int v) {
    widget_t *s = cf.slide;
    int stride = stride_of(s), live = I(s, SLIDE_OFFSET);
    if (stride <= 0) return;
    int vo = v * stride / CF_DRAG_PX, goal = round_stride(live + vo * CF_PROJECT_MS / 1000, stride);
    int flick = ABS(v) >= CF_FLICK;
    if (flick && v > 0 && goal < -floor_div(-live, stride) * stride)
        goal = -floor_div(-live, stride) * stride;
    if (flick && v < 0 && goal > floor_div(live, stride) * stride)
        goal = floor_div(live, stride) * stride;
    goal = bound(goal, stride, 0);
    if (goal == live && !live && !P(s, SLIDE_ANIMATOR)) { /* at rest already: the still frame */
        widget_invalidate_force(s, 0);
        return;
    }
    int d = ABS(goal - live), a = ABS(vo), ahead = (goal > live && v > 0) || (goal < live && v < 0);
    unsigned ms = ahead ? (unsigned)(3000 * d / a) : CF_SETTLE_MS; /* cubic out: 3 d / v */
    carousel_glide(s, goal,
                   ms < CF_SETTLE_MS   ? CF_SETTLE_MS
                   : ms > CF_GLIDE_MAX ? CF_GLIDE_MAX
                                       : ms,
                   EASE_CUBIC_OUT);
}

/* A tap at rest: the cover drawn under it comes to the centre, or opens if it is there. */
static void tap(int x, int y) {
    widget_t *s = cf.slide;
    int n = (int)widget_count_children(s), c, frac, xy[2] = { x, y };
    int stride = visual(s, n, &c, &frac);
    if (!stride) return;
    widget_to_local(s, xy);
    int j = fx.frame ? coverflow_hit(frac, xy[0], xy[1])
            : ABS(xy[0] - CF_CX) < ART_SIZE / 2 && xy[1] >= 0 && xy[1] < ART_SIZE
                ? 0
                : CF_MISS; /* the flat fallback: the centre cover only */
    if (j == CF_MISS || (coverflow_bounded(s) && (unsigned)(c + j) >= (unsigned)n)) return;
    if (!j && !frac)
        pick((void *)(long)c, 0);
    else
        carousel_glide(s, round_stride(I(s, SLIDE_OFFSET), stride) - j * stride, CF_TAP_MS,
                       SLIDE_EASING);
}

int covers_live(void) { return cf.slide && cf.screen == COVERS && !cf.timer; }

/* The touch ends at now: a drag glides on (thrown unless aborted), a stopped glide settles, a
 * still touch is a tap. Off the covers (a screen change mid-touch) they still settle on a whole
 * cover. */
static void lift(int aborted, unsigned now) {
    if (!tc.down) return;
    tc.down = 0;
    if (!cf.slide) return;
    if (tc.drag || tc.caught || !covers_live())
        release(tc.drag && !aborted && covers_live() ? velocity(now) : 0);
    else if (!aborted)
        tap(tc.x, tc.y);
}

static int touch(void *ctx, event_t *event) {
    int type = I(event, EVENT_TYPE), x = I(event, EVENT_X), y = I(event, EVENT_Y);
    if (type == EVT_POINTER_DOWN) {
        lift(1, 0); /* a release the input queue dropped */
        coverflow_position_lift();
        if (!covers_live() || th.on) return 0;        /* the thumb's covers settle first */
        if (coverflow_position_press(x, y)) return 0; /* the position bar's scrub */
        widget_animator_t *a = P(cf.slide, SLIDE_ANIMATOR);
        if (a) widget_animator_pause(a); /* caught where it is */
        tc = (typeof(tc)){ .down = 1,
                           .caught = a != 0,
                           .x = x,
                           .y = y,
                           .from = bound(I(cf.slide, SLIDE_OFFSET), stride_of(cf.slide), -1) };
        return 0;
    }
    if (coverflow_position_touch(type, x, y)) return 0;
    if (!tc.down) return 0;
    if (type == EVT_POINTER_UP_BEFORE || type == EVT_POINTER_ABORT) {
        lift(type == EVT_POINTER_ABORT, stamp(event));
        return 0;
    }
    if (type != EVT_POINTER_MOVE_BEFORE || !covers_live()) return 0;
    int dx = x - tc.x, dy = y - tc.y;
    if (!tc.drag) {
        if (ABS(dx) < CF_SLOP && ABS(dy) < CF_SLOP) return 0;
        if (ABS(dy) > ABS(dx)) { /* up or down: stock's (the Quick Settings pull-down) */
            lift(1, 0);
            return 0;
        }
        tc.drag = 1, tc.x = x, dx = 0; /* from here, so the covers don't jump the slop */
    }
    sample(x, stamp(event));
    int stride = stride_of(cf.slide);
    I(cf.slide, SLIDE_OFFSET) = bound(tc.from + dx * stride / CF_DRAG_PX, stride, 1);
    widget_invalidate_force(cf.slide, 0);
    return 0;
}

/* ringnav, at a key with no finger down: a touch whose release went unseen ends, so the wheel
 * and Centre act on the cover the covers settle on. */
void coverflow_lost_touch(void) {
    lift(1, 0);
    coverflow_position_lift();
}

static void cover(widget_t *img, unsigned i, int near) {
    char url[600] = "file://";
    near = near && art_url(url, i);
    if (tk_strcmp(widget_get_prop_str(img, "image", ""), near ? url : PLACEHOLDER) &&
        (!near || !image_show(img, url, 0)))
        image_base_set_image(img, PLACEHOLDER);
}

/* A playlist's count, in buf of size: "1 song", "N songs". */
static const char *songs_text(char *buf, unsigned size, unsigned k) {
    tk_snprintf(buf, size, k == 1 ? tr("%u song") : tr("%u songs"), k);
    return buf;
}

/* The captions name album c (or a card's), once each time it changes; a playlist's are its name
 * and its count. */
void titles(unsigned c) {
    unsigned n = widget_count_children(cf.slide);
    if ((int)c + 1 == cf.titled) return;
    cf.titled = (int)c + 1;
    void *r = c + CARDS < n ? deque_at(cf.albums, c) : (void *)0;
    const char *name = r ? P(r, REC_ALBUM) : 0, *by = r ? cover_artist(r) : "";
    char songs[64];
    if (r && cf.scoped == PLAYLISTS)
        name = P(r, REC_TITLE),
        by = songs_text(songs, sizeof songs, playlist_songs(I(r, REC_DISC)));
    widget_set_text_utf8(cf.name, r                            ? name ?: ""
                                  : cf.scoped == ARTIST_ALBUMS ? tr("All albums")
                                                               : tr(sort_names[cf.sort]));
    widget_set_text_utf8(cf.artist, by); /* NULL leaves the old one */
    /* Stock draws even a centred caption at -xoffset: a long one's scroll would shift the next
     * left. */
    widget_set_prop_int(cf.name, "xoffset", 0);
    widget_set_prop_int(cf.artist, "xoffset", 0);
}

static int changed(void *ctx, event_t *event) {
    unsigned n = widget_count_children(cf.slide), c = (unsigned)I(cf.slide, SLIDE_INDEX);
    for (unsigned i = 0; !fx.frame && i < n; ++i) { /* the flat fallback's own images */
        unsigned d = i > c ? i - c : c - i;
        cover(widget_get_child(cf.slide, i), i, d <= ART_NEAR || n - d <= ART_NEAR);
    }
    void *r = c + CARDS < n ? deque_at(cf.albums, c) : (void *)0;
    if (r && !cf.scoped) cf.saved_album = album_key(r);
    cf.titled = 0; /* a commit always writes them */
    titles(c);
    return 0;
}

/* The centre cover the frame last drew, named outside the paint. */
int retitle(const void *unused) {
    cf.title_timer = 0;
    if (cf.slide && cf.screen == COVERS && !th.on) titles((unsigned)fx.c);
    return 0;
}

void home_show(widget_t *w, int on);
/* One child per album plus the cards (CARDS), moved by the wheel and by touch on the covers' view
 * (touch); the slide_menu itself takes no touch. With depth it spans the frame, so every step
 * repaints all of it, and its cfs.view_h square items with a negative spacer move one album per
 * the theme's stride in px; the children stay empty under the frame. The flat fallback is the
 * stock images, 160 px, as before. ponytail: one child per album; if large libraries lag,
 * virtualize to a recycled window of children. */
static void covers(int dir) {
    cf.screen = COVERS;
    if (cf.text_albums) {
        unsigned n = deque_size(cf.albums);
        widget_t *view = list(tr("Albums"), (int)n);
        for (unsigned i = 0; i < n; ++i)
            page_row_into(view, (int)i, P(deque_at(cf.albums, i), REC_ALBUM), pick);
        page_push(view, dir);
        return;
    }
    widget_set_visible(cf.body, 0, 0);
    if (!cf.covers) {
        coverflow_position_reset();
        widget_factory_t *f = widget_factory();
        int depth = fx_open();
        cf.covers = widget_factory_create_widget(f, "view", cf.page, 0, 0, 375, client_h());
        cf.slide = widget_factory_create_widget(f, "slide_menu", cf.covers, 0, depth ? 0 : 24, 375,
                                                depth ? cfs.view_h : ART_SIZE);
        if (depth) slide_menu_set_spacer(cf.slide, cfs.stride - cfs.view_h);
        widget_set_sensitive(cf.slide, 0);
        for (unsigned i = 0, n = deque_size(cf.albums); i < n + CARDS; ++i) {
            widget_t *img = image_create(cf.slide, 0, 0, 0, 0);
            image_set_draw_type(img, 4); /* scale_auto, as the stock cover rows */
            if (!depth) image_base_set_image(img, PLACEHOLDER);
            widget_set_prop_int(img, "clickable", 1);
            widget_on(img, EVT_CLICK, pick, (void *)(long)i);
        }
        /* Album over artist under the frame, white and larger, then grey, clear of the rounded
         * glass (docs/ipod.md#coverflow). */
        cf.name = text(cf.covers, CF_EDGE, cfs.text_y, 375 - 2 * CF_EDGE, CF_NAME_H);
        widget_set_prop_int(cf.name, "style:normal:font_size", cfs.name_px);
        cf.artist =
            text(cf.covers, CF_EDGE, cfs.text_y + cfs.artist_y, 375 - 2 * CF_EDGE, CF_ARTIST_H);
        widget_set_prop_int(cf.artist, "style:normal:font_size", cfs.artist_px);
        widget_set_prop_int(cf.artist, "style:normal:text_color", (int)CF_GREY);
        slide_menu_set_value(cf.slide, cf.album);
        widget_on(cf.slide, EVT_VALUE_CHANGED, changed, 0);
        tc.down = th.on = 0; /* a touch or thumb on the covers these replace */
        changed(0, 0);
        widget_on(cf.covers, EVT_POINTER_DOWN, touch, 0); /* the rest: open_page */
    }
    home_show(cf.covers, 1);
    widget_invalidate_force(cf.page, 0);
}

static int playlists_again(const void *unused);
static unsigned pl_again __attribute__((section(".scratch"))); /* playlists_again's own */
static int to_covers(const void *unused) {
    cf.timer = 0;
    stop();
    covers(-1); /* the text list's only way back here is from its tracks */
    if (cf.scoped == PLAYLISTS) rearm(&pl_again, playlists_again, 0);
    return 0;
}

static int cancel_row(void *ctx, event_t *event) {
    rearm(&cf.timer, to_covers, 0);
    return 0;
}

static int poll(const void *unused) {
    cf.timer = 0;
    if (cf.done == cf.total) return to_covers(0); /* stop() joins the thread's last steps */
    char progress[128];
    tk_snprintf(progress, sizeof(progress), tr("Preparing artwork\xe2\x80\xa6 %d/%d"), cf.done,
                cf.total);
    page_retitle(cf.page, cf.title, progress);
    cf.timer = timer_add(poll, 0, 250);
    return 0;
}

/* A cold open's progress (docs/internals.md#watchdog): a line per phase, synced to /mnt/data and
 * removed when load() ends, so one left at boot names the phase a stalled open reached. Only an
 * open that queries the albums or finds albums without art writes it (cf_cold); a warm one, the
 * usual, writes nothing. A few lines per open: flash, never per album. */
#define CF_TRACE PEQ_ROOT "/mnt/data/q2-cf-trace"
static int cf_traced; /* this open is a cold one */
static void cf_trace(unsigned t0, const char *what, unsigned a, unsigned b) {
    if (!cf_traced) return;
    char line[96];
    int n = b ? snprintf(line, sizeof line, "%s%u/%u %u ms\n", what, a, b, time_now_ms() - t0)
              : snprintf(line, sizeof line, "%s%u %u ms\n", what, a, time_now_ms() - t0);
    void *f = fopen(CF_TRACE, "a");
    if (!f) return;
    fwrite(line, 1, n, f);
    fflush(f);
    fsync(fileno(f));
    fclose(f);
}
/* From here this open traces, from a fresh file's "start". */
static void cf_cold(unsigned t0) {
    if (cf_traced) return;
    cf_traced = 1;
    unlink(CF_TRACE);
    cf_trace(t0, "start albums=", cf.stock ? deque_size(cf.stock) : 0, 0);
}

/* On open: the albums, then art for the ones with no cache file (PictureFlow's first-launch build;
 * later opens resume). The albums are queried again only after the library changed (or Refresh
 * Coverflow): stock's sort converts both names to pinyin on every comparison. */
static void load_albums(unsigned t0);
static void load(void) {
    unsigned t0 = time_now_ms();
    cf_traced = 0;
    load_albums(t0);
    if (cf_traced) unlink(CF_TRACE);
}
void *queue_now(unsigned *pos, unsigned *n);
/* The queue's song coverflow_tail last saw, and its album's index in albums, or -1. */
static struct {
    void *song;
    int at;
} tail __attribute__((section(".scratch")));
/* Hide Duplicate Albums as cf.stock was built: a change builds it again at the next open. */
int stock_dups;
static void load_albums(unsigned t0) {
    int on_sort = cf.on_sort; /* taken whatever this load shows */
    cf.on_sort = 0;
    if (cf.resort && !cf.scoped) { /* Sort changed: its order read again */
        cf.resort = cf.sort_read = 0;
        if (cf.albums && cf.albums != cf.stock) deque_destroy(cf.albums);
        cf.albums = 0;
    }
    drop();
    coverflow_position_reset();
    widget_destroy_children(cf.page);
    cf.covers = cf.slide = cf.name = cf.artist = 0; /* destroyed with the page's children */
    if (cf.scoped != PLAYLISTS) cf.album = 0;       /* the playlists' read again keep their place */
    cf.body =
        widget_factory_create_widget(widget_factory(), "view", cf.page, 0, 0, 375, client_h());
    int n = 0;
    unsigned gen = library_gen;
    if ((cf.albums_gen != gen || stock_dups != pod_value(POD_CF_DUP_ALBUMS)) && !cf.scoped)
        drop_albums();
    if (cf.scoped)
        n = (int)deque_size(cf.scoped == RATED_ALBUMS ? cf.stock : cf.albums);
    else if (cf.stock)
        n = (int)deque_size(cf.stock);
    else if (!library_scanning()) {
        cf_cold(t0);
        cf.stock = staged(albums, 0, &n);
        cf_trace(t0, "staged albums=", n, 0);
        if (n > 0) {
            void *v = split(cf.stock, 0);
            cf_trace(t0, "split albums=", deque_size(v), 0);
            cf.stock = album_copies(music_albums(v, 0));
            cf_trace(t0, "music_albums albums=", deque_size(cf.stock), 0);
        }
        cf.albums_gen = gen, stock_dups = pod_value(POD_CF_DUP_ALBUMS);
        n = (int)deque_size(cf.stock);
    }
    if (cf.albums && !cf.scoped && (cf.sort == SORT_YEAR || cf.sort == SORT_ARTIST) &&
        (cf.year_old !=
             pod_value(POD_YEAR_OLD) || /* Year order changed, or Artists for its names */
         (cf.sort == SORT_ARTIST && cf.artists != I(artist_type, 0)))) {
        if (cf.albums != cf.stock) deque_destroy(cf.albums);
        cf.albums = 0;
    }
    if (n > 0 && !cf.albums) {
        if (!cf.sort_read) BLOB_IO(SORT_FILE, cf.sort, 0), cf.sort_read = 1;
        cf.sort = sort_next(0);
        cf.albums = sorted();
        cf_trace(t0, "sorted albums=", deque_size(cf.albums), 0);
    }
    if (n <= 0) {
        drop_albums();      /* only a real list is kept */
        cf.screen = COVERS; /* Return goes Home */
        list(tr("Update Library first"), 0);
        return;
    }
    unsigned count = deque_size(cf.albums);
    if (cf.text_albums || cf.scoped == PLAYLISTS) {
        covers(0); /* a text list needs no art; playlist_art.c builds a playlist's */
        return;
    }
    if (!cf.saved_album) BLOB_IO(LAST_ALBUM, cf.saved_album, 0); /* outlives a reboot */
    /* The covers open on the queue's song's album, playing or not, when the list has it (#350),
     * else on the album they last centred. ponytail: a song with no album tag (a folder play's
     * records carry none) is never looked for, so those open on the last centre. */
    unsigned at, queued;
    void *now = P(mcl_pdeqplaylist, 0) && !on_sort && !cf.scoped ? queue_now(&at, &queued) : 0;
    tail.song = now, tail.at = -1;
    if (now && !(P(now, REC_ALBUM) && *(const char *)P(now, REC_ALBUM))) now = 0;
    int playing = 0;
    art_strike(BUILDING);
    mkdir(ART_DIR, 0755);
    unsigned have, *keys = art_keys(&have); /* 0: nothing is built this open, the next retries */
    cf_trace(t0, "keys=", have, 0);
    cf.jobs = calloc(count, sizeof(job_t));
    unsigned char *shared = folders_shared(cf.albums, count);
    for (unsigned i = 0; i < count; ++i) {
        if (i && !(i % 1000)) cf_trace(t0, "jobs ", i, count);
        void *r = deque_at(cf.albums, i);
        unsigned key = album_key(r);
        if (now && !album_cmp(r, now))
            cf.album = (int)i, playing = 1, now = 0;
        else if (key == cf.saved_album && !on_sort && !cf.scoped && !playing)
            cf.album = (int)i;
        job_t *j = cf.jobs ? &cf.jobs[cf.total] : 0;
        if (j && keys && P(r, REC_PATH) && !has_key(keys, have, key) &&
            (j->track = strdup(P(r, REC_PATH)))) {
            cf_cold(t0);
            j->key = key;
            j->shared = shared ? shared[i] : 1; /* no memory: no cover.jpg that may be another's */
            ++cf.total;
        }
    }
    free(shared);
    free(keys);
    cf_trace(t0, "done jobs=", cf.total, count);
    if (playing) tail.at = cf.album;
    if (on_sort) cf.album = (int)count; /* the Sort card, pressed again and again */
    cf.done = cf.cancel = 0;
    if (cf.total && card_space(ART_DIR) && !pthread_create(&cf.thread, 0, worker, 0)) {
        cf.running = 1;
        cf.screen = PREPARING;
        page_row_detail(list("", 1), 0, tr("Cancel"), 0, cancel_row);
        poll(0);
    } else
        to_covers(0);
}

/* Every UI pass: the queue's song moved to another album (Next, Previous, a track's end) while
 * the covers rest on its last one, so the covers follow it, a few albums at a tap's glide, farther
 * at once. Covers moved, held or showing another album are left alone, and so are the scoped
 * lists and the tracks; a song with no album tag is never looked for, as at open. */
void coverflow_tail(void) {
    if (!covers_live() || cf.scoped || th.on || touched() || !cf.albums) return;
    unsigned at, n;
    void *now = P(mcl_pdeqplaylist, 0) ? queue_now(&at, &n) : 0;
    if (now == tail.song) return;
    int was = tail.at, c = I(cf.slide, SLIDE_INDEX);
    tail.song = now, tail.at = -1;
    if (!now || !P(now, REC_ALBUM) || !*(const char *)P(now, REC_ALBUM)) return;
    for (unsigned i = 0, k = deque_size(cf.albums); i < k && tail.at < 0; ++i)
        if (!album_cmp(deque_at(cf.albums, i), now)) tail.at = (int)i;
    if (was < 0 || tail.at < 0 || tail.at == was || c != was || I(cf.slide, SLIDE_OFFSET) ||
        P(cf.slide, SLIDE_ANIMATOR))
        return;
    int d = tail.at - c, near = ABS(d) <= TAIL_GLIDE;
    carousel_glide(cf.slide, -d * stride_of(cf.slide), near ? CF_TAP_MS : 0, SLIDE_EASING);
    if (!near) widget_invalidate_force(cf.slide, 0);
}

/* Album queues use stock's album class (0xff10), never folder class 1: Folder Skip only acts on
 * class 1 and would load the next directory's untagged files. Stock resume rebuilds 0xff10 with
 * getMusicByAlbum from the resume record's album, which player_load_songlist fills for stock lists.
 */
void album_memory(void *r) {
    const char *album = P(r, REC_ALBUM);
    unsigned char *m = (unsigned char *)g_memory_info;
    m[0x60d] = !album || !*album; /* Unknown album */
    tk_snprintf((char *)m + 0x611, 0x100, "%s", album ? album : "");
}

/* Start a queue at idx with its playback class; playing_page copies dq synchronously. */
void play_folder(void *dq, int idx, int cls) {
    if (cls == 0xff10) album_memory(deque_at(dq, (unsigned)idx));
    struct {
        void *dq;
        int idx, cls, mode;
    } context = { dq, idx, cls, 2 };
    navigator_to_with_context("playing_page", &context);
}

/* A track row plays its queue (cf.tracks), an album's, from there. A playlist's cover opens its own
 * list instead (to_tracks). */
void coverflow_play(int row) { play_folder(cf.tracks, row, 0xff10); }

/* The album name over its songs (a page_title_h), between two short 1 px rules at the text's
 * mid-line: each at most TITLE_RULE_W long, TITLE_RULE_GAP from the text, inside the title's box.
 * None for a side shorter than TITLE_RULE_MIN, a name that scrolls (wider than its box less
 * hscroll_label's two 2 px margins), or no canvas. White, as the name. Placed again whenever
 * cf.title's text changes. Measured in the default face at cfs.name_px. ponytail: the logical
 * string is measured, so a right-to-left name, drawn joined and mostly narrower, gets its rules
 * further out than TITLE_RULE_GAP, or none. */
#define TITLE_RULE_W 75
#define TITLE_RULE_GAP 12
#define TITLE_RULE_MIN 16
static void title_rules(void) {
    if (!theme()->page_title_h) return;
    canvas_t *canvas = widget_get_canvas(cf.title);
    const unsigned *s = widget_get_text(cf.title);
    int box = I(cf.title, W_W), w = 0;
    unsigned n = 0;
    while (s && s[n]) ++n;
    if (canvas && n) {
        canvas_set_font(canvas, (const char *)0, cfs.name_px);
        w = (int)(canvas_measure_text(canvas, s, n) + 0.5f);
    }
    int side = (box - w) / 2 - TITLE_RULE_GAP, len = side < TITLE_RULE_W ? side : TITLE_RULE_W,
        show = w > 0 && w + 4 <= box && len >= TITLE_RULE_MIN, x = I(cf.title, W_X);
    for (int i = 0; i < 2; ++i) {
        const char *name = i ? "title_rule_r" : "title_rule_l";
        widget_t *rule = widget_lookup(cf.body, name, 0);
        if (!rule && !show) continue;
        if (!rule) {
            rule = widget_factory_create_widget(widget_factory(), "view", cf.body, 0, 0, 0, 0);
            widget_set_name(rule, name);
            widget_set_prop_int(rule, "style:normal:bg_color", (int)0xffffffffu);
        }
        widget_set_visible(rule, show, 0);
        if (show)
            widget_move_resize(rule, i ? x + box - side : x + side - len, I(cf.title, W_H) / 2, len,
                               1);
    }
}

static int play(void *ctx, event_t *event) {
    int i = (int)(long)ctx;
    void *t = deque_at(cf.tracks, (unsigned)i);
    if (!t || access(P(t, REC_PATH), 0)) {
        page_retitle(cf.page, cf.title, tr("Storage unavailable"));
        title_rules();
        return 0;
    }
    coverflow_play(i);
    return 0;
}
/* Album order: disc, then track, then path, so an untagged album keeps its file-name order and a
 * CUE image's tracks (one path) their start times. */
int album_before(const void *pa, const void *pb) {
    void *a = *(void *const *)pa, *b = *(void *const *)pb;
    int d = I(a, REC_DISC) - I(b, REC_DISC);
    if (!d) d = I(a, REC_TRACK) - I(b, REC_TRACK);
    if (!d) d = strcmp(P(a, REC_PATH), P(b, REC_PATH));
    return d ? d : I(a, REC_CUE_START) - I(b, REC_CUE_START);
}

/* album's tracks (getMusicByAlbum finds every album of its name) in album order, in a new deque;
 * all of them in stock's name order when out of memory. */
static void *in_order(void *tracks, void *album) {
    unsigned n = 0;
    void **v = calloc(deque_size(tracks) + 1, sizeof *v);
    if (!v) return tracks;
    for (unsigned i = 0; i < deque_size(tracks); ++i)
        if (I(album, REC_ID) == -1 || !album_cmp(deque_at(tracks, i), album))
            v[n++] = deque_at(tracks, i);
    qsort(v, n, sizeof *v, album_before);
    void *out = song_list();
    for (unsigned i = 0; i < n; ++i) _deque_push_back(out, v[i]);
    free(v);
    deque_destroy(tracks);
    return out;
}

/* A track's tagged title, else its file name without the extension; CUE names stay whole.
 * Shared with library_lists.c's Most Played. */
const char *track_name(char *buf, unsigned size, void *t) {
    const char *title = P(t, REC_TITLE);
    if (title && *title) return title;
    const char *name = P(t, REC_NAME), *path = P(t, REC_PATH), *ext = 0;
    if (!name || !path) return name;
    for (; *path; ++path)
        if (*path == '.')
            ext = path;
        else if (*path == '/')
            ext = 0;
    if (!ext) return name;
    unsigned n = strlen(name), e = strlen(ext);
    if (n <= e || strcmp(name + n - e, ext)) return name;
    snprintf(buf, size, "%.*s", (int)(n - e), name);
    return buf;
}

extern void *staged_music(int (*query)(void *), void *arg, int *count);
void *coverflow_album_tracks(void *r) {
    int n;
    return in_order(staged_music(albums, r, &n), r);
}
/* Hide Duplicate Songs: the disc, the number and the title tag (ASCII case aside), so an album
 * held twice (a FLAC and an MP3 copy tagged alike, one card) lists each song once. A song with no
 * title is never a copy (its path and CUE start tell it apart): disc folders' 01.flac are two. */
static int song_cmp(void *a, void *b) {
    const char *x = P(a, REC_TITLE), *y = P(b, REC_TITLE);
    int d = I(a, REC_DISC) - I(b, REC_DISC);
    if (!d) d = I(a, REC_TRACK) - I(b, REC_TRACK);
    if (!d) d = strcasecmp(x ? x : "", y ? y : "");
    if (d || (x && *x)) return d;
    d = strcmp(P(a, REC_PATH) ? P(a, REC_PATH) : "", P(b, REC_PATH) ? P(b, REC_PATH) : "");
    return d ? d : I(a, REC_CUE_START) - I(b, REC_CUE_START);
}
/* r's tracks as Cover Flow lists and plays them: its covers, All albums, Go to Album and a cover's
 * hold menu (queue_menu.c), the first copy of each song alone under Hide Duplicate Songs; the
 * Unknown card (REC_ID -1), every untagged song of the card's, as it is. */
void *coverflow_cover_tracks(void *r) {
    void *t = coverflow_album_tracks(r);
    return pod_value(POD_CF_DUP_SONGS) && I(r, REC_ID) != -1 ? without_copies(t, song_cmp, 1) : t;
}

/* A label in stock's face at px, in every state the labels style; bold or not, the one face. */
void panel_font(widget_t *label, int px, int bold) { /* shared with queue_menu.c */
    face_states(label, "default", px);
}

static widget_t *page_under(void);
static int to_tracks(const void *unused) {
    cf.timer = 0;
    char name[512];
    void *r = deque_at(cf.albums, (unsigned)cf.album);
    if (cf.tracks) deque_destroy(cf.tracks), cf.tracks = 0;
    if (cf.scoped == PLAYLISTS) {
        /* the playlist's own list over the covers, as its row on the Playlists page under them
         * opens it: Return comes back to them, as from an album's */
        widget_t *under = page_under();
        if (under) playlist_open(under, I(r, REC_DISC));
        return 0;
    }
    if (!cf.scoped) {
        cf.saved_album = album_key(r);
        BLOB_IO(LAST_ALBUM, cf.saved_album, 1); /* a power-off on the tracks keeps it too */
    }
    cf.tracks = coverflow_cover_tracks(r);
    int n = (int)deque_size(cf.tracks);
    cf.screen = TRACKS;
    /* none in the text list; stock's hit test skips insensitive, not hidden, widgets, and the
     * covers' view over the list would take its taps and swipes */
    if (cf.covers) home_show(cf.covers, 0);
    /* the album over its tracks, all centred, but under a theme's own rows; there, in a list with
     * lengths, each track's artist (the album artist when the album has one) leads its line */
    int centred = theme()->page_title_h;
    const char *aa = centred ? P(r, REC_ALBUM_ARTIST) : "";
    if (!aa) aa = "";
    /* one row height a list, as stock's layouter forces item_height on every row: 64 px with a
     * line under each title once any track has a length, an unknown's left empty but for its
     * artist; without lengths the rows stay one line, so a screen holds as many songs */
    int tall = 0;
    for (int i = 0; i < n && !tall; ++i)
        /* NOLINTNEXTLINE(bugprone-signed-char-misuse): only tested for 0, an empty text */
        tall = *duration_text(name, sizeof name, deque_at(cf.tracks, (unsigned)i));
    const char *title = P(r, cf.scoped == PLAYLISTS ? REC_TITLE : REC_ALBUM);
    widget_t *view = tall ? page_list(cf.page, cf.body, &cf.title, title, n, 64) : list(title, n);
    if (centred) widget_set_prop_int(cf.title, "style:normal:font_size", cfs.name_px);
    title_rules();
    /* ponytail: every row is built at once, each with a second label once any song has a length; a
     * recycled pool of rows if a long album or the Unknown Album card drags or runs short of
     * memory. */
    for (int i = 0; i < n; ++i) {
        char duration[24], detail[300];
        void *song = deque_at(cf.tracks, (unsigned)i);
        /* A centred track list's artist for song: aa, the album artist, when set, else the song's
         * own; "" for none, and under a theme's own rows (centred 0). */
        const char *by = *aa || !centred ? aa : P(song, REC_ARTIST), *line = duration;
        by = by ? by : "";
        duration_text(duration, sizeof duration, song);
        if (*by && tall) {
            tk_snprintf(detail, sizeof detail, "%s%s%s", by, *duration ? " · " : "", duration);
            line = detail;
        }
        widget_t *row =
            page_row_detail(view, i, track_name(name, sizeof name, song), tall ? line : 0, play);
        if (centred) widget_use_style(widget_get_child(row, 0), "s_scrlabel_white20c");
        if (centred && tall)
            widget_set_prop_str(widget_get_child(row, 1), "style:normal:text_align_h", "center");
    }
    page_push(view, cf.text_albums && cf.scoped == ARTIST_ALBUMS); /* from a list, not the covers */
    return 0;
}

/* The All albums card: every album's tracks, the covers' order and each album's in album order,
 * from the first, as a library queue (0xff10 would resume one album of the name). ponytail: a
 * query per album; one artist query split back into albums if a large artist drags. */
static int play_all(const void *unused) {
    cf.timer = 0;
    void *all = song_list();
    for (unsigned i = 0; i < deque_size(cf.albums); ++i) {
        void *t = coverflow_cover_tracks(deque_at(cf.albums, i));
        for (unsigned j = 0; j < deque_size(t); ++j) _deque_push_back(all, deque_at(t, j));
        deque_destroy(t);
    }
    if (deque_size(all) && !access(P(deque_at(all, 0), REC_PATH), 0))
        play_folder(all, 0, 0xf001);
    else
        widget_set_text_utf8(cf.name, tr("Storage unavailable"));
    deque_destroy(all);
    return 0;
}

/* Display settings' Refresh Coverflow (navigation.c): the art cache emptied and the albums queried
 * again, both at Coverflow's next open (a page open under Settings keeps what it shows). Stock's
 * Library covers (.sldp, made once per album name, which only a settings reset clears) go too,
 * and AWTK's cached bitmaps with them, as the cover thread writes them again at the same names as
 * rows show. The library generation's step is a songtable write's, which Most Played reads
 * again too. */
void coverflow_refresh_art(void) {
    static const char *const dirs[] = { ART_DIR, PEQ_ROOT "/mnt/mmc/.sldp" };
    /* Playlists open under Settings: its build stopped first, or a 2x2 whose cover goes here would
     * fail and mark the playlist as having none */
    playlist_art_stop();
    for (unsigned i = 0; i < 2; ++i) {
        void *dir = opendir(dirs[i]);
        for (struct dirent *e; dir && (e = readdir(dir));) {
            char path[600];
            snprintf(path, sizeof(path), "%s/%s", dirs[i], e->d_name);
            unlink(path); /* "." and ".." fail harmlessly */
        }
        if (dir) closedir(dir);
    }
    image_manager_unload_all(image_manager());
    ++library_gen;
}

/* The library's order as SORT_FILE holds it, Album when it holds none of all_sorts. */
static int sort_saved(void) {
    int sort = SORT_ALBUM;
    BLOB_IO(SORT_FILE, sort, 0);
    for (unsigned i = 0; i < sizeof all_sorts; ++i)
        if (all_sorts[i] == sort) return sort;
    return SORT_ALBUM;
}

/* Cover Flow settings' Sort: its label ("Sort: Album"), and a press's next order, saved,
 * which Coverflow takes at its next open (load). */
const char *coverflow_sort_name(void) { return tr(sort_names[sort_saved()]); }
/* ... as the kit's choice sheet: the orders' names (their words after "Sort: ") into names, at
 * most cap, their count; the saved one's place among them; and one picked, saved. */
int coverflow_sorts(const char **names, int cap) {
    int n = 0;
    for (; n < cap && (unsigned)n < sizeof all_sorts; ++n) {
        const char *t = tr(sort_names[all_sorts[n]]), *c = strstr(t, ": ");
        names[n] = c ? c + 2 : t;
    }
    return n;
}
int coverflow_sort_index(void) {
    int sort = sort_saved();
    unsigned i = 0;
    while (i < sizeof all_sorts - 1 && all_sorts[i] != sort) ++i;
    return (int)i;
}
void coverflow_sort_pick(int i) {
    if (i < 0 || (unsigned)i >= sizeof all_sorts) return;
    int sort = all_sorts[i];
    BLOB_IO(SORT_FILE, sort, 1);
    cf.resort = 1;
}
void coverflow_sort_step(void) {
    int sort = sort_saved();
    unsigned i = 0;
    while (all_sorts[i] != sort) ++i;
    sort = all_sorts[(i + 1) % sizeof all_sorts];
    BLOB_IO(SORT_FILE, sort, 1);
    cf.resort = 1;
}

/* The rated albums' Sort card: the next order, saved, and the covers again in it, still on the Sort
 * card. The stock list is kept, so nothing is queried but the order's own ranking. */
static int resort(const void *unused) {
    cf.timer = 0;
    cf.sort = sort_next(1);
    if (cf.scoped)
        BLOB_IO(RATED_SORT_FILE, cf.sort, 1);
    else
        BLOB_IO(SORT_FILE, cf.sort, 1);
    if (cf.albums != cf.stock) deque_destroy(cf.albums);
    cf.albums = 0;
    cf.on_sort = 1;
    load();
    return 0;
}

/* Clicks only schedule: a screen change never destroys the widget whose click is running. */
static int pick(void *ctx, event_t *event) {
    int i = (int)(long)ctx, n = (int)deque_size(cf.albums);
    if (i == n && cf.scoped == ARTIST_ALBUMS)
        rearm(&cf.timer, play_all, 0);
    else if (i == n)
        rearm(&cf.timer, resort, 0);
    else {
        cf.album = i;
        rearm(&cf.timer, to_tracks, 0);
    }
    return 0;
}

/* The page right under an artist's covers or the playlists', the artist's or Playlists, which they
 * close with them (keyup, coverflow_artist, coverflow_playlists), or 0. */
static widget_t *page_under(void) {
    widget_t *wm = window_manager(), *under = 0;
    int mine = cf.scoped == ARTIST_ALBUMS || cf.scoped == PLAYLISTS;
    for (unsigned i = 1, n = mine ? widget_count_children(wm) : 0; i < n; ++i)
        if (widget_get_child(wm, i) == cf.page) under = widget_get_child(wm, i - 1);
    if (under && tk_strcmp(widget_get_prop_str(under, "name", ""),
                           cf.scoped == PLAYLISTS ? "playlist_page" : "artistinfo_page"))
        under = 0;
    return under;
}

/* Return: tracks -> covers (the slide_menu kept its album), preparing -> cancel and covers,
 * covers or the message -> Home, or back out of a scoped page (one album's tracks too). A page
 * opened over this one (Now Playing from a pick) takes keys only from its open event, after the
 * pass's input: a Return before then is dropped, not this page's. Under a dialog or a toast, it
 * is this page's, as before. ponytail: so is one under a dialog over such a page (a volume pop-up
 * a wheel tick opens, then a Return, in one pass); the topmost page under the dialogs
 * would cover it. */
static int keyup(void *ctx, event_t *event) {
    if (I(event, EVENT_KEY) != KEY_RETURN) return 0;
    widget_t *top = window_manager_get_top_window(window_manager());
    if (top && top != cf.page && !tk_strcmp(widget_get_type(top), "window"))
        return 11; /* RET_STOP */
    if ((cf.screen == TRACKS && cf.scoped != ALBUM_TRACKS) || cf.screen == PREPARING)
        rearm(&cf.timer, to_covers, 0);
    else if (cf.scoped) {
        /* An artist's covers: the unseen artist page under them closes first, unanimated (its
         * own Return is navigator_back too; its cleanup runs on EVT_WINDOW_CLOSE), so Return
         * lands on the Artists list; the playlists' on Library, with Playlists. */
        widget_t *under = page_under();
        if (under) window_manager_close_window_force(window_manager(), under);
        navigator_back();
    } else
        navigator_back_to_home();
    return 11; /* RET_STOP */
}

/* A playlist's art made, or its songs read again: its covers decode again and the captions name
 * its count again. The rows under them, hidden, ask again as the page comes back to the front. */
static void playlist_ready(int cd_num) {
    if (!cf.slide || cf.scoped != PLAYLISTS) return;
    cf.titled = 0; /* the next frame, or changed below, names the centre's count again */
    for (int i = 0; i < fx_slots(); ++i) {
        void *r = fx.album[i] ? deque_at(cf.albums, (unsigned)fx.album[i] - 1) : 0;
        if (r && I(r, REC_DISC) == cd_num) fx.art[i] = 0, fx.drawn = 0;
    }
    if (!fx.frame) changed(0, 0); /* the flat covers' images, by name */
    widget_invalidate_force(cf.page, 0);
}

static int closed(void *ctx, event_t *event) {
    if (ctx != cf.page) return 0; /* a page scoped_open closed already */
    coverflow_position_reset();
    stop_timer(&cf.title_timer);
    stop_timer(&pl_again);
    tc.down = 0;
    th.on = 0; /* the poll kept the album named (the page may be part-destroyed here) */
    coverflow_letter(0, 0, 0); /* a held letter has no lift left to end it, and its surface goes */
    if (cf.saved_album) BLOB_IO(LAST_ALBUM, cf.saved_album, 1);
    drop();
    cf.page = cf.body = cf.covers = cf.slide = 0;
    if (cf.scoped == RATED_ALBUMS) {
        if (cf.albums != cf.stock) deque_destroy(cf.albums);
        deque_destroy(cf.stock);
        cf.stock = cf.all_stock;
        cf.sort = cf.all_sort;
    } else if (cf.scoped)
        deque_destroy(cf.albums);
    if (cf.scoped) cf.albums = cf.all_albums;
    if (cf.scoped == PLAYLISTS && playlist_art_ready == playlist_ready) playlist_art_ready = 0;
    cf.scoped = 0;
    cf.text_albums = 0;
    return 0;
}

/* A Coverflow page: the covers' moves and release are taken here (touch). */
static widget_t *open_page(void) {
    cf_restyle();
    widget_t *page = page_open("coverflow_page", closed, keyup);
    static const unsigned short kinds[] = { EVT_POINTER_MOVE_BEFORE, EVT_POINTER_UP_BEFORE,
                                            EVT_POINTER_ABORT };
    for (unsigned k = 0; page && k < sizeof kinds / sizeof *kinds; ++k)
        widget_on(page, kinds[k], touch, 0);
    return page;
}

int coverflow_open(void *ctx, event_t *event) {
    if (cf.page || !(cf.page = open_page())) return 0;
    load();
    return 0;
}

/* A scoped page: a Coverflow already open (played from, under Now Playing's Go to Artist, issue
 * #73) closes once the new one is up, with an artist page under it: there is one page's state.
 * ponytail: Return then skips it; stack the state if that is missed. */
static int scoped_open(void) {
    widget_t *old = cf.page, *under = page_under(), *page = open_page();
    if (!page) return 0; /* the old page and its state stay */
    if (old) {
        closed(old, 0);
        window_manager_close_window_force(window_manager(), old);
        if (under) window_manager_close_window_force(window_manager(), under);
    }
    cf.page = page;
    return 1;
}

/* An artist's and the playlists' covers open over their page, which opened unseen and shows again
 * under them at once (navigation.c's cf_veil): an open animation's snapshot of the page underneath
 * would be that page, never seen, not the list they were picked from. So they cut in, and take the
 * theme's hint back once open, for their close. */
static int cut_in_done(void *page, event_t *event) {
    motion_open(page, "coverflow_page");
    return 7; /* RET_REMOVE: once */
}
static void cut_in(void) {
    const char *hint = widget_get_prop_str(cf.page, "anim_hint", (void *)0); /* a window's: 0 */
    if (!hint || !*hint) return;
    widget_set_prop_str(cf.page, "open_anim_hint", "");
    widget_on(cf.page, EVT_WINDOW_OPEN, cut_in_done, cf.page);
}

/* Display settings' Artist albums: Coverflow (navigation.c): albums, coverflow_split's, as the
 * covers, which the page owns; 0 when there are none, and albums is the caller's. */
int coverflow_artist(void *albums) {
    if (!deque_size(albums)) return 0;
    void *music = _create_deque("stSongInfo");
    deque_init_copy(music, albums);
    music = album_copies(music_albums(music, 1));
    if (!deque_size(music) || !scoped_open()) {
        deque_destroy(music);
        return 0;
    }
    cut_in();
    deque_destroy(albums);
    albums = music;
    cf.all_albums = cf.albums;
    cf.albums = albums;
    cf.scoped = ARTIST_ALBUMS;
    cf.text_albums = pod_value(POD_ARTIST_CF) == 2;
    load();
    return 1;
}

/* Go to Album from a Coverflow song (queue_menu.c's qm_goto) and Era's albums: r's tracks alone, no
 * covers under them, so Return closes the page; 0 when it has none. */
int coverflow_goto_album(void *r) {
    void *t = coverflow_album_tracks(r), *one;
    unsigned n = deque_size(t);
    deque_destroy(t);
    if (!n || !(one = _create_deque("stSongInfo"))) return 0;
    deque_init(one);
    _deque_push_back(one, r);
    if (!scoped_open()) {
        deque_destroy(one);
        return 0;
    }
    cf.all_albums = cf.albums;
    cf.albums = one;
    cf.scoped = ALBUM_TRACKS;
    cf.covers = cf.slide = cf.name = cf.artist = 0;
    cf.album = 0;
    cf.body =
        widget_factory_create_widget(widget_factory(), "view", cf.page, 0, 0, 375, client_h());
    to_tracks(0);
    return 1;
}

/* The open page shows r's album alone (coverflow_goto_album): Go to Album has nowhere new to go. */
int coverflow_shows_album(void *r) {
    return cf.page && cf.scoped == ALBUM_TRACKS && !album_cmp(deque_at(cf.albums, 0), r);
}

/* Library Ratings' Albums (ratings.c): the albums rate_kept gives 1 to 5 hearts, as covers with the
 * rated Sort card alone; 0 when none is. */
int coverflow_rated(void) {
    int n;
    void *all = staged(albums, 0, &n), *rated = _create_deque("stSongInfo");
    if (n > 0) all = split(all, 0);
    all = music_albums(all, 0);
    deque_init(rated);
    for (unsigned i = 0; i < deque_size(all); ++i)
        if (rate_kept(1, album_id(deque_at(all, i)))) _deque_push_back(rated, deque_at(all, i));
    deque_destroy(all);
    rated = album_copies(rated);
    if (!deque_size(rated) || !scoped_open()) {
        deque_destroy(rated);
        return 0;
    }
    if (!cf.sort_read) BLOB_IO(SORT_FILE, cf.sort, 0), cf.sort_read = 1;
    cf.all_sort = cf.sort, cf.all_stock = cf.stock, cf.all_albums = cf.albums;
    cf.sort = SORT_RATING; /* unless saved */
    BLOB_IO(RATED_SORT_FILE, cf.sort, 0);
    cf.stock = rated, cf.albums = 0;
    cf.scoped = RATED_ALBUMS;
    load();
    return 1;
}

/* The playlists read again (stock's getAllPlayList, the page under them keeping its own list) as
 * the covers come back to the front or from a playlist's songs, as after More's Rename or Delete,
 * Edit Playlist or Add to Playlist made from them: changed, the covers again, the centre on its
 * playlist or, deleted, the one in its place; none left, the covers close for the list. Their
 * songs too, by the art's worker: a changed count or art names and decodes its cover again
 * (playlist_ready). ponytail: a header query and a songs' read per return to the covers; a hook on
 * every playlist write would save them. */
static int all_playlists(void *unused) { return getAllPlayList(); }
static int playlists_again(const void *unused) {
    pl_again = 0;
    if (cf.scoped != PLAYLISTS || cf.screen != COVERS || !cf.slide || cf.timer) return 0;
    int n;
    void *now = staged(all_playlists, 0, &n), *was = centred(cf.page, 1);
    unsigned k = deque_size(now), c = (unsigned)I(cf.slide, SLIDE_INDEX),
             same = k == deque_size(cf.albums);
    for (unsigned i = 0; same && i < k; ++i) {
        void *a = deque_at(now, i), *b = deque_at(cf.albums, i);
        same = I(a, REC_DISC) == I(b, REC_DISC) && !tk_strcmp(P(a, REC_TITLE), P(b, REC_TITLE));
    }
    if (same || n < 0) {
        deque_destroy(now);
    } else if (!k) {
        deque_destroy(now);
        window_manager_close_window_force(window_manager(), cf.page);
    } else {
        unsigned at = 0;
        while (was && at < k && I(deque_at(now, at), REC_DISC) != I(was, REC_DISC)) ++at;
        cf.album = (int)(at < k ? at : c < k ? c : k - 1);
        deque_destroy(cf.albums);
        cf.albums = now;
        load();
    }
    if (cf.scoped != PLAYLISTS) return 0; /* closed */
    /* covers left on the placeholder by a stop of the art's builds under them (USB Storage,
     * Refresh Cover Flow) ask again: a build, or the known none from playlist_art's table */
    for (int i = 0; fx.tex && i < fx_slots(); ++i)
        if (fx.art[i] == FX_PLACEHOLDER) fx.art[i] = 0, fx.drawn = 0;
    if (!fx.frame) changed(0, 0); /* the flat covers' images, by name */
    widget_invalidate_force(cf.page, 0);
    playlist_art_refresh();
    return 0;
}
static int playlists_front(void *ctx, event_t *event) {
    if (cf.scoped == PLAYLISTS) rearm(&pl_again, playlists_again, 0);
    return 0;
}

/* Playlists, when Display's Playlist View is Cover Flow (playlists.c opens them over the Playlists
 * page): lists (p_deque_playlist), the containers, as covers, which the page copies; their art
 * playlist_art.c's, each cover filled in as its file is made. 0 when there are none. */
int coverflow_playlists(void *lists) {
    void *mine = lists && deque_size(lists) ? _create_deque("stSongInfo") : 0;
    if (!mine) return 0;
    deque_init_copy(mine, lists);
    if (!scoped_open()) {
        deque_destroy(mine);
        return 0;
    }
    cut_in();
    cf.all_albums = cf.albums;
    cf.albums = mine;
    cf.scoped = PLAYLISTS;
    cf.album = 0;
    widget_on(cf.page, EVT_WINDOW_FOREGROUND, playlists_front, 0);
    playlist_art_ready = playlist_ready;
    load(); /* the songs' hashes and counts: playlists.c asked for them as the list was built */
    return 1;
}

/* The playlists' covers closed, unanimated, for their hold's New Playlist and Select Playlists…:
 * the Playlists page under them, or 0 when they aren't up. */
widget_t *coverflow_playlists_close(void) {
    widget_t *under = cf.scoped == PLAYLISTS ? page_under() : 0;
    if (under) window_manager_close_window_force(window_manager(), cf.page);
    return under;
}

/* The queue's playing record, or 0; *pos and *n get its index and the queue length. */
void *queue_now(unsigned *pos, unsigned *n) {
    void *queue = P(mcl_pdeqplaylist, 0);
    *pos = *(volatile unsigned *)MCL_POS;
    *n = queue ? deque_size(queue) : 0;
    return *pos < *n ? deque_at(queue, *pos) : (void *)0;
}
/* 1 while the queue has a song at its place, playing, paused or stopped: what Now Playing shows
 * (np_sync), so Home lists its row (coverflow_home_layout) and the page opens to look
 * (ringnav_playing). Stock's AirPlay receiver has its own page. */
int queue_loaded(void) {
    unsigned at, n;
    return queue_now(&at, &n) != 0;
}

/* r's REC_ALBUM, REC_ARTIST, REC_ALBUM_ARTIST or REC_TITLE as the player parsed it from the file,
 * once it has parsed r's; else the record's own. Folder plays' records, and those of the next
 * folder, which stock queues when a folder play ends (on_player_autochange), carry no tags (issue
 * #7). */
const char *now_tag(void *r, int field) {
    if (!r) return (void *)0;
    if (!tk_strcmp((const char *)g_play_id3_info, P(r, REC_PATH)))
        return (const char *)g_play_id3_info + (field == REC_ALBUM          ? ID3_ALBUM
                                                : field == REC_TITLE        ? ID3_TITLE
                                                : field == REC_ALBUM_ARTIST ? ID3_ALBUM_ARTIST
                                                                            : ID3_ARTIST);
    return P(r, field);
}
