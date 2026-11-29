/* Tether's Now Playing (playing.column.flat; tools/ipod.py playing_flat lays the page out): the
 * cover centred under the bar (whose battery glass.c paints), and under the cover the title and
 * artist, painted on the window from the labels stock writes, which stay unseen. A swipe left there
 * trades them for a row of four controls, Like, Shuffle, Repeat and Up next, and a swipe right, a
 * tap's work or PAGER_IDLE_MS without a touch brings them back; two dots under them say which
 * shows. The heart and the play mode stay stock's images, off-screen: their images are the
 * controls' state and their clicks the controls' work. The bar and its times sit on the glass's
 * straight foot, the volume in their place while the wheel turns it (vol_paint), and while paused
 * the cover dims under a pause mark. Colours are final: white (Light Mode's ink) at the design's
 * shares over the cover's ground (np_paper). */
#include "ui/core/navigation.h"

#define TITLE_PX                                                                                   \
    20 /* the title, bold, in a TITLE_LH line at TITLE_Y, centred PAGE_X to PAGE_X+PAGE_W */
#define TITLE_LH 24
#define TITLE_Y 206
#define BY_PX 15 /* the artist BY_GAP under it, BY_PX in a line of BY_LH */
#define BY_GAP 4
#define BY_LH 18
#define PAGE_X 44 /* the pager: the title page and the controls page PAGE_W wide, PAGE_STEP apart  \
                   */
#define PAGE_W 287
#define PAGE_STEP 300
#define PAGE_TOP 204 /* the touch's band and the pages' clip */
#define PAGE_H 52
#define CTL_Y 229 /* the controls' middle line; their centres CTL_X0 + i * CTL_PITCH, CTL_D round  \
                   */
#define CTL_X0 97
#define CTL_PITCH 60
#define CTL_D 40
#define MARK 22    /* their glyphs (tools/art.py NP_LINE) */
#define DOTS_Y 258 /* the two dots, DOT px, DOT_GAP apart, centred */
#define DOT 4
#define DOT_GAP 6
#define SWIPE_PX 30 /* a swipe's least travel; a tap's most */
#define TAP_PX 10
#define PAGER_STEPS 6 /* the slide's frames, PAGER_STEP_MS apart */
#define PAGER_STEP_MS 25
#define PAGER_IDLE_MS 5000
#define PAUSE_D 52 /* the pause mark: a PAUSE_D disc on the cover, two PAUSE_BAR_W bars in it */
#define PAUSE_BAR_W 5
#define PAUSE_BAR_H 18
#define PAUSE_BAR_GAP 4
#define CARD_X 44 /* Up next's unseen label (np_card), under a theme that shows it */
#define CARD_Y 240
#define CARD_W 287
#define CARD_H 36
/* The volume on the bar's line (vol_paint over np_column_dial): its track, the level in the
 * accent, the speaker (VOL_SPK, tools/art.py np_vol) where the elapsed time is and the number
 * where the remaining time is */
#define VOL_TOP 262 /* the line's band, the bar's NP_BAR_* inside it */
#define VOL_H 30
#define NP_BAR_X 92
#define NP_BAR_Y 275
#define NP_BAR_W 191
#define NP_BAR_H 4
#define VOL_SPK 20
#define VOL_PX 12
#define TIME_GAP 6

/* shares of 255 of the ink over the ground */
enum { A_BY = 168, A_RING = 41, A_TRACK = 51, A_DOT = 77, A_PAUSED = 102, A_DISC = 140 };

/* The texts as last painted, the timer that paints the window once one changed (a label's own
 * repaint covers only its off-screen box), and the paused state's; the pager: the controls' page
 * wanted (page), how far the slide is (at, of PAGER_STEPS, 0 the title's page), its timer and the
 * idle one; the touch: down in the pager's band, where it started */
static struct {
    unsigned key, timer, row_timer, slide_timer, idle_timer;
    int paused, page, at, down, x0, y0, times_hidden;
    widget_t *fav, *mode;
} nc __attribute__((section(".scratch")));

int np_column(void) { return theme()->np_column && np_layout() == NP_IPOD; }

static unsigned ink(void) { return ipod_light() ? 0x1c1c1e : 0xffffff; }
static unsigned t1(void) { return 0xff000000u | (ipod_light() ? 0x1c1c1e : 0xf5f5f7); }
/* the ink at a share over the ground, opaque, 0xAARRGGBB */
static unsigned over(int a) { return 0xff000000u | mix(np_paper, ink(), a, 255); }

/* text (s, n of it) in face at px, its line box centred on cx at y, h high, at most w wide, cut
 * with an ellipsis */
static void mid_text(canvas_t *canvas, const char *face, unsigned *s, unsigned n, int cx, int y,
                     int w, int h, unsigned px, unsigned argb) {
    if (!n || w <= 0) return;
    canvas_set_font(canvas, face, px);
    while (n > 1 && canvas_measure_text(canvas, s, n) > w) s[--n - 1] = 0x2026;
    s[n] = 0;
    int tw = (int)(canvas_measure_text(canvas, s, n) + 1.5f);
    int r[4] = { cx - tw / 2, y, tw, h }; /* rect_t */
    final_text(canvas, face, s, r, px, argb);
}

/* A label's wide text into s (room of it), its length */
static unsigned text_of(widget_t *label, unsigned *s, unsigned room) {
    const unsigned *t = label ? widget_get_text(label) : (void *)0;
    unsigned n = 0;
    while (t && t[n] && n < room - 1) s[n] = t[n], ++n;
    s[n] = 0;
    return n;
}

static int col_due(const void *info) {
    nc.timer = 0;
    if (st.np_win && np_column()) widget_invalidate_force(st.np_win, (void *)0);
    return 0;
}

/* What the controls show, from stock's images: NP_ON_* */
unsigned np_column_on(void) {
    static const char *const modes[] = { "play_order", "play_random", "play_cycle", "play_cycle1" };
    if (!st.np_win || !np_column()) return 0;
    const char *fav = nc.fav ? widget_get_prop_str(nc.fav, "image", "") : "",
               *mode = nc.mode ? widget_get_prop_str(nc.mode, "image", "") : "";
    unsigned k = 0, on = fav && !tk_strcmp(fav, "play_fav") ? NP_ON_LIKED : 0;
    while (k < 4 && (!mode || tk_strcmp(mode, modes[k]))) ++k;
    return on | (k == 1 ? NP_ON_SHUFFLE : k == 2 ? NP_ON_REPEAT : k == 3 ? NP_ON_REPEAT1 : 0);
}

/* The pager's slide, 0 the title's page to PAGE_STEP the controls' */
static int pager_off(void) { return PAGE_STEP * nc.at / PAGER_STEPS; }
static void pager_paint_due(void) {
    if (st.np_win) {
        int r[4] = { 0, PAGE_TOP, 375, DOTS_Y + DOT - PAGE_TOP }; /* rect_t */
        widget_invalidate_force(st.np_win, r);
    }
}
static int pager_step(const void *unused) {
    int to = nc.page ? PAGER_STEPS : 0;
    nc.at += nc.at < to ? 1 : nc.at > to ? -1 : 0;
    pager_paint_due();
    if (nc.at != to) return 8; /* RET_REPEAT */
    nc.slide_timer = 0;
    return 0;
}
static int pager_idle(const void *unused);
/* The pager to page (1 the controls'), sliding; on the controls' page, back after PAGER_IDLE_MS */
static void pager_to(int page) {
    nc.page = page;
    if (page)
        rearm(&nc.idle_timer, pager_idle, PAGER_IDLE_MS);
    else
        stop_timer(&nc.idle_timer);
    if (!nc.slide_timer) nc.slide_timer = timer_add(pager_step, (void *)0, PAGER_STEP_MS);
}
static int pager_idle(const void *unused) {
    nc.idle_timer = 0;
    pager_to(0);
    return 0;
}

/* stock's image w clicked, as its own touch would */
static void press(widget_t *w) {
    char click[0x30];
    if (w) stock_dispatch_trampoline(w, pointer_event_init(click, EVT_CLICK, w, 0, 0));
}
/* The play mode to the one with k (NP_ON_*, 0 in order): stock's button goes round its four
 * modes a click at a time, so as many clicks as reach it */
static void mode_to(unsigned k) {
    for (int i = 0; i < 4 && nc.mode && (np_column_on() & NP_ON_MODES) != k; ++i) press(nc.mode);
}
/* A tap at x on the controls' page: Like, Shuffle (on, or back in order), Repeat (all, one, off) or
 * Up next */
static void control_tap(int x) {
    int i = (x - (CTL_X0 - CTL_PITCH / 2)) / CTL_PITCH;
    if (x < CTL_X0 - CTL_PITCH / 2 || i > 3) return;
    unsigned on = np_column_on();
    if (i == 0)
        press(nc.fav);
    else if (i == 1)
        mode_to(on & NP_ON_SHUFFLE ? 0 : NP_ON_SHUFFLE);
    else if (i == 2)
        mode_to(on & NP_ON_REPEAT ? NP_ON_REPEAT1 : on & NP_ON_REPEAT1 ? 0 : NP_ON_REPEAT);
    else {
        pager_to(0);
        up_next();
        return;
    }
    rearm(&nc.idle_timer, pager_idle, PAGER_IDLE_MS);
    pager_paint_due();
    widget_invalidate_force(*(void *const *)system_bar, (void *)0); /* the bar's marks */
}

/* Now Playing's window's touch in the pager's band: a swipe left or right turns it, a tap on the
 * controls' page is a control's */
static int np_touch(void *ctx, event_t *event) {
    if (!np_column() || !st.np_win) return 0;
    int type = I(event, EVENT_TYPE), xy[2] = { I(event, EVENT_X), I(event, EVENT_Y) };
    widget_to_local(st.np_win, xy);
    if (type == EVT_POINTER_DOWN) {
        nc.down = xy[1] >= PAGE_TOP && xy[1] < PAGE_TOP + PAGE_H;
        nc.x0 = xy[0], nc.y0 = xy[1];
        return 0;
    }
    if (!nc.down) return 0;
    nc.down = 0;
    if (type != EVT_POINTER_UP_BEFORE) return 0;
    int dx = xy[0] - nc.x0, dy = xy[1] - nc.y0, ax = dx < 0 ? -dx : dx, ay = dy < 0 ? -dy : dy;
    if (ax >= SWIPE_PX && ax > ay)
        pager_to(dx < 0);
    else if (ax < TAP_PX && ay < TAP_PX && nc.page && nc.at == PAGER_STEPS)
        control_tap(xy[0]);
    return 0;
}

/* ringnav_playing, as the page opens: the pager on the title's page, the touch taken */
void np_column_open(widget_t *win) {
    stop_timer(&nc.slide_timer);
    stop_timer(&nc.idle_timer);
    nc.page = nc.at = nc.down = nc.times_hidden = 0;
    nc.fav = widget_lookup(win, "img_fav", 1);
    nc.mode = widget_lookup(win, "img_playmode", 1);
    static const unsigned touch[] = { EVT_POINTER_DOWN, EVT_POINTER_UP_BEFORE, EVT_POINTER_ABORT };
    for (unsigned i = 0; i < sizeof touch / sizeof *touch; ++i)
        widget_on(win, touch[i], np_touch, (void *)0);
}
/* ... and as it goes */
void np_column_gone(void) {
    stop_timer(&nc.slide_timer);
    stop_timer(&nc.idle_timer);
    nc.fav = nc.mode = (void *)0;
}

/* The title and artist centred on cx */
static void title_page(canvas_t *canvas, int cx) {
    widget_t *by = st.np_title ? widget_lookup(P(st.np_title, W_PARENT), "scrlabel_artist", 0) : 0;
    unsigned s[160], n = text_of(st.np_title, s, 160);
    mid_text(canvas, "bold", s, n, cx, TITLE_Y, PAGE_W, TITLE_LH, TITLE_PX, t1());
    n = text_of(by, s, 160);
    mid_text(canvas, (const char *)0, s, n, cx, TITLE_Y + TITLE_LH + BY_GAP, PAGE_W, BY_LH, BY_PX,
             over(A_BY));
}

/* One control centred on cx: a faint ring, its glyph quiet or in the accent */
static void control(canvas_t *canvas, const char *name, int on, int cx) {
    char art[40];
    rect_t ring = { cx - CTL_D / 2, CTL_Y - CTL_D / 2, CTL_D, CTL_D };
    round_ring(canvas, &ring, CTL_D / 2, over(A_RING));
    if (on)
        tk_snprintf(art, sizeof art, "np_line_%s_on", name);
    else
        tk_snprintf(art, sizeof art, FLAT_ART "np_line_%s%s", name, ipod_light() ? "_l" : "");
    paint_art(st.np_win, canvas, art, cx - MARK / 2, CTL_Y - MARK / 2);
}
static void controls_page(canvas_t *canvas, int x0) {
    unsigned on = np_column_on();
    control(canvas, "heart", !!(on & NP_ON_LIKED), x0);
    control(canvas, "shuffle", !!(on & NP_ON_SHUFFLE), x0 + CTL_PITCH);
    control(canvas, on & NP_ON_REPEAT1 ? "repeat1" : "repeat",
            !!(on & (NP_ON_REPEAT | NP_ON_REPEAT1)), x0 + 2 * CTL_PITCH);
    control(canvas, "queue", 0, x0 + 3 * CTL_PITCH);
}

/* The pager on the window: the pages where the slide has them, clipped to its band, and the dots */
static void pager_paint(canvas_t *canvas) {
    int off = pager_off(), old[4], clip[4];
    if (clip_within(canvas, old, clip, I(canvas, CANVAS_X) + PAGE_X, I(canvas, CANVAS_Y) + PAGE_TOP,
                    PAGE_W, PAGE_H)) {
        canvas_set_clip_rect(canvas, clip);
        if (off < PAGE_STEP) title_page(canvas, 375 / 2 - off);
        if (off > 0) controls_page(canvas, CTL_X0 + PAGE_STEP - off);
        canvas_set_clip_rect(canvas, old);
    }
    for (int i = 0; i < 2; ++i) {
        rect_t dot = { 375 / 2 - DOT - DOT_GAP / 2 + i * (DOT + DOT_GAP), DOTS_Y, DOT, DOT };
        round_fill(canvas, &dot, (i == (off * 2 >= PAGE_STEP) ? t1() : over(A_DOT)) & 0xffffff,
                   DOT / 2);
    }
}

/* From ringnav_paint_bg: the pager from the window's ground; the labels' page (stock's repaint
 * when a text changes) paints the window again when one did */
void np_column_paint(widget_t *w, canvas_t *canvas) {
    if (!w || !st.np_win || !st.np_title || !P(canvas, CANVAS_LCD) || !np_column()) return;
    unsigned fill = (unsigned)I(P(canvas, CANVAS_LCD), LCD_FILL_COLOR), raw = ui_ink_raw(1);
    if (w == st.np_win)
        pager_paint(canvas);
    else if (w == P(st.np_title, W_PARENT)) {
        widget_t *by = widget_lookup(w, "scrlabel_artist", 0);
        unsigned s[160], n = text_of(st.np_title, s, 160),
                         key = hash_bytes(FNV_SEED, (void *)s, 4 * n);
        n = text_of(by, s, 160);
        key = hash_bytes(key, (void *)s, 4 * n);
        if (key != nc.key) {
            nc.key = key;
            if (!nc.timer) nc.timer = timer_add(col_due, (void *)0, 0);
        }
    }
    ui_ink_raw(raw);
    stock_canvas_set_fill_color(canvas, fill);
}

/* Paused (status 3): np_sync asks before each paint (np_column_poll); a change paints the page
 * again, off the paint. */
static int row_due(const void *info) {
    nc.row_timer = 0;
    if (st.np_win) widget_invalidate_force(st.np_win, (void *)0);
    return 0;
}
/* The times, unseen while the volume shows in their place (np_column_volume): the dialog paints
 * only what changes, so they would show through it */
static void times_shown(int on) {
    widget_t *const t[] = { st.np_elapsed, st.np_remain };
    if (nc.times_hidden == !on) return;
    nc.times_hidden = !on;
    for (unsigned i = 0; i < 2; ++i)
        if (t[i]) widget_set_opacity(t[i], on ? 255 : 0);
}
void np_column_poll(void) {
    widget_t *top = window_manager_get_top_window(window_manager());
    if (np_column() && (!top || tk_strcmp(widget_get_prop_str(top, "name", ""), "volume_dialog")))
        times_shown(1);
    int paused = np_column() && mclGetPlayStatus() == 3;
    if (paused == nc.paused) return;
    nc.paused = paused;
    if (!nc.row_timer) nc.row_timer = timer_add(row_due, (void *)0, 0);
}

/* After the cover paints (navigation.c paint_cover), its box x, y, w, h: while paused, the cover
 * dimmed toward the ground and the pause mark, two bars on a dark disc, on its middle */
void np_column_cover(canvas_t *canvas, int x, int y, int w, int h) {
    if (!nc.paused || !np_column()) return;
    stock_canvas_set_fill_color(canvas, (RGBA(np_paper) & 0xffffffu) | (unsigned)A_PAUSED << 24);
    canvas_fill_rect(canvas, x, y, w, h);
    rect_t disc = { x + (w - PAUSE_D) / 2, y + (h - PAUSE_D) / 2, PAUSE_D, PAUSE_D };
    round_fill(canvas, &disc, mix(np_paper, 0, A_DISC, 255), PAUSE_D / 2);
    int bx = disc.x + (PAUSE_D - 2 * PAUSE_BAR_W - PAUSE_BAR_GAP) / 2,
        by = disc.y + (PAUSE_D - PAUSE_BAR_H) / 2;
    for (int i = 0; i < 2; ++i) {
        rect_t bar = { bx + i * (PAUSE_BAR_W + PAUSE_BAR_GAP), by, PAUSE_BAR_W, PAUSE_BAR_H };
        round_fill(canvas, &bar, 0xffffff, 1);
    }
}

/* Up next's unseen label on win, under a theme that shows it (np_next_attach) */
widget_t *np_card(widget_t *win) {
    widget_t *line = label_create(win, CARD_X, CARD_Y, CARD_W, CARD_H);
    if (line) widget_set_opacity(line, 0);
    return line;
}

/* np_marks' heart and play mode: off-screen, the controls' page draws them; 1 when drawn */
int np_column_mark(widget_t *m, canvas_t *canvas, const char *image) {
    static const char *const ours[] = { "play_fav",    "play_unfav", "play_order",
                                        "play_random", "play_cycle", "play_cycle1" };
    if (!np_column()) return 0;
    for (unsigned k = 0; k < sizeof ours / sizeof *ours; ++k)
        if (!tk_strcmp(image, ours[k])) return 1;
    return 0;
}

/* vol_paint's area on its dialog, dy above Now Playing's window: the bar's line */
rect_t np_column_dial(int dy) { return (rect_t){ 0, dy + VOL_TOP, 375, VOL_H }; }

/* vol_paint's line over area (np_column_dial), the bar and its times hidden under the ground: the
 * track, the level in the accent, Max Volume's limit a tick on it, the speaker and the number.
 * Final colours. */
void np_column_volume(widget_t *top, canvas_t *canvas, const rect_t *area, int level, int max) {
    unsigned raw = ui_ink_raw(1), s[8];
    times_shown(0);
    /* on the window's bar: the dialog sits off the screen's top, its canvas not, so from the
     * window's place and the canvas's origin rather than area's */
    int y = (st.np_win ? I(st.np_win, W_Y) : area->y - VOL_TOP) + NP_BAR_Y - I(canvas, CANVAS_Y),
        on = max > 0 ? clamp_step(0, max, level) : 0;
    bar_rect(canvas, RGBA(np_paper), area->x, y - (NP_BAR_Y - VOL_TOP), area->w, area->h);
    rect_t track = { NP_BAR_X, y, NP_BAR_W, NP_BAR_H };
    round_fill(canvas, &track, over(A_TRACK) & 0xffffff, NP_BAR_H / 2);
    if (on) {
        rect_t lit = { NP_BAR_X, y, NP_BAR_W * on / max < NP_BAR_H ? NP_BAR_H : NP_BAR_W * on / max,
                       NP_BAR_H };
        round_fill(canvas, &lit, flip_if(ipod_light(), accent_tone(TONE_RED)) & 0xffffff,
                   NP_BAR_H / 2);
    }
    if (max > 0 && g_maxvolume < max) { /* the limit: a tick across the track */
        stock_canvas_set_fill_color(canvas, 0xff000000u | ink());
        canvas_fill_rect(canvas, NP_BAR_X + NP_BAR_W * g_maxvolume / max - 1, y - 3, 2,
                         NP_BAR_H + 6);
    }
    char name[32];
    tk_snprintf(name, sizeof name, FLAT_ART "np_vol%s", ipod_light() ? "_l" : "");
    paint_art(top, canvas, name, NP_BAR_X - TIME_GAP - VOL_SPK, y + NP_BAR_H / 2 - VOL_SPK / 2);
    unsigned n = put_num(s, (unsigned)clamp_step(0, 999, level));
    s[n] = 0;
    canvas_set_font(canvas, "bold", VOL_PX);
    int tw = (int)(canvas_measure_text(canvas, s, n) + 1.5f),
        r[4] = { NP_BAR_X + NP_BAR_W + TIME_GAP, y + NP_BAR_H / 2 - 8, tw, 16 };
    final_text(canvas, "bold", s, r, VOL_PX, t1());
    ui_ink_raw(raw);
}
