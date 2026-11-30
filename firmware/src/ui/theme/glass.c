/* Tether's glass-native lists and bar (list.chin, the crown). A list page's list shows whole rows
 * only, inside its band from the header's foot to list_end (the screen's 60 to 284 under Tether):
 * a row the band would cut isn't drawn while the list is at rest, and the wheel's scroll keeps rows
 * whole (navigation.c reveal, glass_settle after a drag). Under the band, at list.chin.top, a pill
 * names the row that follows: a 9 x 6 `v` and its title, in the accent when it is the song
 * playing; none when no row follows. And the crown's sync mark (tools/ipod.py crown): while the
 * Tether link runs, its icon and, while it syncs, how far, in the accent, left of the play state.
 */
#include "ui/core/navigation.h"

#define CHIN_H 26 /* the pill: CHIN_H high, at most CHIN_W wide, its ends round */
#define CHIN_W 220
#define CHIN_PAD 13 /* its sides' padding, the `v` and the title CHIN_GAP apart */
#define CHIN_GAP 7
#define CHIN_DOWN 9 /* tools/art.py SHEET_DOWN's `v` */
#define CHIN_PX 13
#define CROWN_ICON 13 /* tools/art.py CROWN_ICON: the sync mark's icon */
#define CROWN_GAP 3   /* ... and its number after it */

/* final: the pill's ground and its title */
static const unsigned chin_s1 = 0x161618, chin_t2 = 0xa1a1a6;

/* The surface clipped to its whole rows this paint (glass_clip), the clip it had, and the row the
 * pill names; the crown's sync mark as last painted and the link's state it was set for. */
static struct {
    widget_t *w, *next;
    int old[4], pct;
    unsigned serial;
} gl __attribute__((section(".scratch")));

/* w's y in its window, as navigation.c's sel_height sums it */
static int window_y(widget_t *w) {
    int y = 0;
    widget_t *wm = window_manager();
    for (widget_t *p = w; p && P(p, W_PARENT) != wm; p = P(p, W_PARENT)) y += I(p, W_Y);
    return y;
}

/* w, a list page's list under list.chin: a scroll view's rows or a table's, in a list_view or
 * table_view that runs to the window's foot, not the hold sheet's. Its band's height, from its
 * top to list_end, else 0. */
int glass_band(widget_t *w) {
    int end = theme()->chin_top ? geom_val(V_LIST_END) : 0;
    if (!end || !w || !P(w, W_PARENT) || window_of(w) == st.qm_dialog) return 0;
    const char *t = widget_get_type(w), *p = widget_get_type(P(w, W_PARENT));
    int table = !tk_strcmp(t, "table_client");
    if (table ? tk_strcmp(p, "table_view")
              : tk_strcmp(t, "scroll_view") || tk_strcmp(p, "list_view"))
        return 0;
    int y = window_y(w), h = I(w, W_H);
    if (y + h < client_h() || end <= y) return 0;
    return end - y < h ? end - y : h;
}

/* The rows of w (glass_band's) in its content's terms: a table's every ROW_HEIGHT, a scroll
 * view's its children's tops and feet, and what heads them from its top (an album's card), to the
 * content's end. The row edge at or past y (way 1), at or before it (-1) or the nearer (0). */
static int row_edge(widget_t *w, int y, int way) {
    int above = 0, below;
    if (y <= 0) return 0; /* the content's top */
    if (!tk_strcmp(widget_get_type(w), "table_client")) {
        int row = I(w, ROW_HEIGHT);
        below = row > 0 ? row * I(w, TABLE_ROWS) : 0;
        if (row > 0 && y < below) {
            above = y / row * row;
            below = above == y ? y : above + row;
        }
    } else {
        below = I(w, VIEW_CONTENT_H);
        for (unsigned i = 0, n = widget_count_children(w); i < n; ++i) {
            widget_t *c = widget_get_child(w, i);
            if (!widget_get_visible(c)) continue;
            int edges[2] = { I(c, W_Y), I(c, W_Y) + I(c, W_H) };
            for (int k = 0; k < 2; ++k) {
                if (edges[k] >= y && edges[k] < below) below = edges[k];
                if (edges[k] <= y && edges[k] > above) above = edges[k];
            }
        }
    }
    if (y >= below) above = below; /* past the content's end: its end */
    return way > 0 ? below : way < 0 || y - above <= below - y ? above : below;
}
int glass_row_at(widget_t *w, int y) { return row_edge(w, y, 1); }
int glass_row_near(widget_t *w, int y) { return row_edge(w, y, 0); }

/* The first row of w whose top is at or past y, content terms: a table's by its index */
static widget_t *row_from(widget_t *w, int y) {
    int table = !tk_strcmp(widget_get_type(w), "table_client"), best = 0x7fffffff;
    int index = table && I(w, ROW_HEIGHT) > 0 ? y / I(w, ROW_HEIGHT) : -1;
    widget_t *found = (void *)0;
    for (unsigned i = 0, n = widget_count_children(w); i < n; ++i) {
        widget_t *c = widget_get_child(w, i);
        if (!widget_get_visible(c)) continue;
        if (table) {
            if (I(c, ROW_INDEX) == index && index < I(w, TABLE_ROWS)) return c;
        } else if (I(c, W_Y) >= y && I(c, W_Y) < best) {
            best = I(c, W_Y);
            found = c;
        }
    }
    return found;
}

/* From ringnav_paint_bg, before anything of w paints: a glass_band list clipped to its whole
 * rows, the edge rows left out, or while it moves under a finger or a glide to the band; the clip
 * it had kept for glass_chin. */
void glass_clip(widget_t *w, canvas_t *canvas) {
    if (gl.w == w) gl.w = (void *)0;
    int height = glass_band(w), clip[4];
    if (!height || !P(canvas, CANVAS_LCD)) return;
    int table = !tk_strcmp(widget_get_type(w), "table_client"),
        top = table ? I(w, TABLE_TOP) : I(w, SCROLL_Y), a = 0, b = height;
    int still = !pointer_down() && !P(w, table ? TABLE_ANIMATOR : VIEW_ANIMATOR);
    if (still) {
        a = row_edge(w, top, 1) - top;
        b = row_edge(w, top + height, -1) - top;
        if (b < a) b = a;
    }
    gl.next = row_from(w, top + b);
    if (!clip_within(canvas, gl.old, clip, I(canvas, CANVAS_X), I(canvas, CANVAS_Y) + a, I(w, W_W),
                     b > a ? b - a : 0))
        clip[2] = clip[3] = 0;
    canvas_set_clip_rect(canvas, clip);
    gl.w = w;
}

/* A row's title: its first label shown, however deep (a Library row's button holds it) */
static widget_t *chin_label(widget_t *w, int depth) {
    if (!w || depth > 4 || !widget_get_visible(w)) return (void *)0;
    const char *t = widget_get_type(w);
    if ((!tk_strcmp(t, "hscroll_label") || !tk_strcmp(t, "label")) && widget_get_text(w) &&
        *widget_get_text(w))
        return w;
    for (unsigned i = 0, n = widget_count_children(w); i < n; ++i) {
        widget_t *l = chin_label(widget_get_child(w, i), depth + 1);
        if (l) return l;
    }
    return (void *)0;
}

/* From ringnav_paint, after w's rows: its clip back, and the pill naming the row after the band,
 * its title in the accent when it is the playing song's (stock's red row style, album_page.c's
 * _q2_now) and without stock's play mark */
void glass_chin(widget_t *w, canvas_t *canvas) {
    if (!w || w != gl.w) return;
    gl.w = (void *)0;
    canvas_set_clip_rect(canvas, gl.old);
    widget_t *label = chin_label(gl.next, 0);
    if (!label || !P(canvas, CANVAS_LCD)) return;
    unsigned s[96], n = 0;
    const unsigned *t = widget_get_text(label);
    if (t[0] == 0x25b6 && t[1] == ' ') t += 2;
    while (t[n] && n < sizeof s / sizeof *s - 1) s[n] = t[n], ++n;
    s[n] = 0;
    int room = CHIN_W - 2 * CHIN_PAD - CHIN_DOWN - CHIN_GAP;
    int now = !tk_strcmp(widget_get_prop_str(label, "style", ""), "s_scrlabel_red24l") ||
              widget_get_prop_int(label, "_q2_now", 0) == 1;
    canvas_set_font(canvas, (const char *)0, CHIN_PX);
    while (n > 1 && canvas_measure_text(canvas, s, n) > room) s[--n - 1] = 0x2026;
    s[n] = 0;
    int tw = (int)(canvas_measure_text(canvas, s, n) + 1.5f),
        cw = 2 * CHIN_PAD + CHIN_DOWN + CHIN_GAP + tw;
    unsigned fill = (unsigned)I(P(canvas, CANVAS_LCD), LCD_FILL_COLOR);
    rect_t pill = { (375 - cw) / 2 - I(canvas, CANVAS_X), theme()->chin_top - I(canvas, CANVAS_Y),
                    cw, CHIN_H };
    fill_box(canvas, &pill, RGBA(chin_s1), CHIN_H / 2);
    paint_art(w, canvas, FLAT_ART "chin_down", pill.x + CHIN_PAD, pill.y + (CHIN_H - 6) / 2);
    int r[4] = { pill.x + CHIN_PAD + CHIN_DOWN + CHIN_GAP, pill.y, tw, CHIN_H }; /* rect_t */
    final_text(canvas, (const char *)0, s, r, CHIN_PX,
               0xff000000u | (now ? accent_tone(TONE_RED) : chin_t2));
    canvas_set_fill_color(canvas, fill);
}

/* The crown's sync mark's number, "42%", into s; its length */
static unsigned crown_text(unsigned *s, int pct) {
    unsigned n = put_num(s, (unsigned)pct);
    s[n++] = '%';
    s[n] = 0;
    return n;
}

/* From bar_sync: the sync mark shown while the link runs, as wide as its icon and number (the
 * battery's digits' widths, at the same px), the bar laid out again when that changes */
void bar_crown_sync(void) {
    widget_t *w = st.bar_crown;
    if (!w) return;
    int pct = link_sync_pct(), on = pct != -1;
    unsigned s[8], n = pct >= 0 ? crown_text(s, pct) : 0;
    int digit = st.pct_digit ? st.pct_digit : 8, sign = st.pct_digit ? st.pct_sign : 11;
    int width = !on ? 0 : CROWN_ICON + (n ? CROWN_GAP + (int)(n - 1) * digit + sign : 0);
    gl.pct = pct;
    if (!!widget_get_visible(w) != on) widget_set_visible(w, on, 0);
    if (on && I(w, W_W) != width) {
        widget_resize(w, width, I(P(w, W_PARENT), W_H));
        widget_layout_children(P(w, W_PARENT));
    }
}

/* From link_poll: the bar painted again when what the link says changed */
void bar_crown_poll(void) {
    if (!st.bar_crown || gl.serial == link_serial()) return;
    gl.serial = link_serial();
    widget_invalidate_force(*(void *const *)system_bar, (void *)0);
}

/* From ringnav_paint_bg: the sync mark, its icon and its number in the accent */
void bar_crown_paint(widget_t *w, canvas_t *canvas) {
    if (!P(canvas, CANVAS_LCD)) return;
    unsigned fill = (unsigned)I(P(canvas, CANVAS_LCD), LCD_FILL_COLOR), s[8];
    paint_art(w, canvas, "bar_sync_on", 0, (I(w, W_H) - CROWN_ICON) / 2);
    if (gl.pct >= 0) {
        unsigned n = crown_text(s, gl.pct);
        unsigned px = theme()->batt_px ? theme()->batt_px : BATT_PX;
        int r[4] = { CROWN_ICON + CROWN_GAP, 0, I(w, W_W) - CROWN_ICON - CROWN_GAP + 2,
                     I(w, W_H) }; /* rect_t */
        if (n) final_text(canvas, (const char *)0, s, r, px, 0xff000000u | accent_tone(TONE_RED));
    }
    canvas_set_fill_color(canvas, fill);
}

/* The bare crown (Geometry.crown_bare): the bar's widgets off-screen, still stock's, and the bar
 * painted for the page under it (glass_bar): on Now Playing the cover's ground and the battery
 * centred, what its controls have on beside it (the heart left, the play mode right); on Home the
 * top of its pane's D, whose head line (the time and the battery, glass_head) Home paints; else
 * the page's ground. A tick (HEAD_TICK_MS) repaints them when the minute or the battery changes,
 * since the bar's own labels, off-screen, repaint nothing. */
#define HEAD_PX 13 /* the time, bold, HEAD_TIME_GAP more after it than HEAD_GAP */
#define HEAD_PCT_PX 12
#define HEAD_GAP 6
#define HEAD_TIME_GAP 4
#define HEAD_H 16
#define HEAD_BATT_W 23 /* the battery: a HEAD_BODY_W x HEAD_BODY_H ring, nub, level */
#define HEAD_BATT_H 12
#define HEAD_BODY_W 20
#define HEAD_BODY_H 11
#define HEAD_FILL_W 16
#define BOLT_W 8 /* the charging bolt before it */
#define HINT 14  /* the bar's marks (tools/art.py NP_HINT), in HINT_SLOT slots either side */
#define HINT_SLOT 40
#define HINT_GAP 8
#define HINT_STEP 19
#define BAR_HEAD_Y 4 /* Now Playing's battery line's top on the bar */
#define HEAD_TICK_MS 2000
#define LOW_RGB 0xff6b61
#define CHARGE_RGB 0x3ccf7c
enum { BAR_PAGE, BAR_NP, BAR_HOME };
static const unsigned char pane_radii[4] = { 16, 72, 72, 16 }; /* coverflow.c's glass_radii */
static const rect_t pane_d = { 178, 8, 189, 304 };             /* the D, on the screen */

static struct {
    unsigned key, head, timer, tick;
    widget_t *clock, *view;
} gb __attribute__((section(".scratch")));

int glass_bare(void) { return st.bar_crown && geom_val(V_CROWN_BARE); }

/* The page the bar is over: the front window, dialogs (a toast, the volume, the hold sheet) left
 * out */
widget_t *page_under_dialogs(void) {
    widget_t *wm = window_manager(), *bar = *(void *const *)system_bar;
    for (unsigned n = widget_count_children(wm); n--;) {
        widget_t *c = widget_get_child(wm, n);
        if (c != bar && !tk_strcmp(widget_get_type(c), "window")) return c;
    }
    return (void *)0;
}
static int bar_kind(widget_t *page) {
    if (page && page == st.np_win && np_column()) return BAR_NP;
    if (page && home_menu(page) && theme()->pane_glass) return BAR_HOME;
    return BAR_PAGE;
}
/* What the bar shows, as a key: its kind and colours, the marks */
static unsigned bar_key(void) {
    int kind = bar_kind(page_under_dialogs());
    unsigned k = (unsigned)kind << 30;
    if (kind == BAR_NP) k ^= np_paper ^ np_column_on() << 24;
    if (kind == BAR_HOME) k ^= home_pane_rgb();
    if (kind == BAR_PAGE && theme()->head_pill) { /* the pill's top: whose page, and its title */
        widget_t *page = page_under_dialogs();
        if (page && list_head_window(page)) {
            widget_t *label = 0;
            const char *t = bar_title_of(page, &label);
            unsigned n = 0;
            while (t && t[n]) ++n;
            k ^= (unsigned)(unsigned long)page ^
                 (t ? hash_bytes(1, (const unsigned char *)t, n) : 0) ^
                 (label ? (unsigned)(unsigned long)widget_get_text(label) : 0);
        }
    }
    return k;
}
/* The minute and the battery, as a key */
static unsigned head_key(void) {
    widget_t *bar = *(void *const *)system_bar;
    if (!gb.clock && bar) gb.clock = widget_lookup(bar, "label_clock", 1);
    const unsigned *t = gb.clock ? widget_get_text(gb.clock) : (void *)0;
    unsigned k = bar_battery_key() * 2654435761u, n = 0;
    while (t && t[n]) ++n;
    return t ? hash_bytes(k, (const void *)t, 4 * n) : k;
}

static int bar_due(const void *unused) {
    gb.timer = 0;
    widget_invalidate_force(*(void *const *)system_bar, (void *)0);
    return 0;
}
/* Home's head line, its window's top over the D */
static void head_due(void) {
    widget_t *page = page_under_dialogs();
    if (bar_kind(page) != BAR_HOME) return;
    int r[4] = { pane_d.x, 0, pane_d.w, HEAD_H }; /* rect_t, the window's */
    widget_invalidate_force(page, r);
}
static int head_tick(const void *unused) {
    if (!glass_bare()) {
        gb.tick = 0;
        return 0;
    }
    unsigned h = head_key();
    if (h != gb.head) {
        gb.head = h;
        head_due();
        if (!gb.timer) gb.timer = timer_add(bar_due, (void *)0, 0);
    }
    return 8; /* RET_REPEAT */
}

/* From ringnav_paint_bg, a window's paint: the bar painted again, the frame after, when what it
 * shows changed (another page in front, Now Playing's ground or marks, Home's pane) */
void glass_bar_check(void) {
    if (!glass_bare()) return;
    if (!gb.tick) gb.tick = timer_add(head_tick, (void *)0, HEAD_TICK_MS);
    if (bar_key() != gb.key && !gb.timer) gb.timer = timer_add(bar_due, (void *)0, 0);
}

/* A share a of fg over bg, opaque */
static unsigned on_ground(unsigned bg, unsigned fg, int a) {
    return 0xff000000u | mix(bg, fg, a, 255);
}

/* The battery glyph from x, its middle row cy: the ring, its nub, the level (red when low, green
 * while charging) */
static void battery_glyph(canvas_t *canvas, int x, int cy, unsigned key, unsigned ground,
                          unsigned ink) {
    unsigned level = key >> 3, line = on_ground(ground, ink, 140),
             c = key & 1        ? LOW_RGB
                 : key >> 1 & 1 ? CHARGE_RGB
                                : ink;
    rect_t body = { x, cy - HEAD_BODY_H / 2, HEAD_BODY_W, HEAD_BODY_H };
    round_ring(canvas, &body, 3, line);
    rect_t nub = { x + HEAD_BODY_W + 1, cy - 2, 2, 4 };
    round_fill(canvas, &nub, line & 0xffffff, 1);
    int w = (int)(HEAD_FILL_W * level / 100);
    rect_t fill = { x + 2, cy - HEAD_BODY_H / 2 + 2, w < 2 ? 2 : w, HEAD_BODY_H - 4 };
    round_fill(canvas, &fill, c & 0xffffff, 1);
}
/* The charging bolt, BOLT_W wide, from x, its middle row cy */
static void bolt(canvas_t *canvas, int x, int cy) {
    vgcanvas_t *vg = canvas_get_vgcanvas(canvas);
    if (!vg) return;
    static const float p[][2] = { { 5, .5f },   { 1, 7 }, { 3.6f, 7 },
                                  { 3, 11.5f }, { 7, 5 }, { 4.4f, 5 } };
    float ox = (float)(I(canvas, CANVAS_X) + x), oy = (float)(I(canvas, CANVAS_Y) + cy - 6);
    vgcanvas_save(vg);
    vgcanvas_begin_path(vg);
    vgcanvas_move_to(vg, ox + p[0][0], oy + p[0][1]);
    for (unsigned i = 1; i < sizeof p / sizeof *p; ++i)
        vgcanvas_line_to(vg, ox + p[i][0], oy + p[i][1]);
    vgcanvas_close_path(vg);
    vgcanvas_set_fill_color(vg, rgba(CHARGE_RGB, 255));
    vgcanvas_fill(vg);
    vgcanvas_restore(vg);
}

/* s (UTF-8 or, with n, wide) at px in face, its width */
static int measure(canvas_t *canvas, const char *face, const unsigned *s, unsigned n, unsigned px) {
    canvas_set_font(canvas, face, px);
    return n ? (int)(canvas_measure_text(canvas, s, n) + 1.5f) : 0;
}

/* The head line, its HEAD_H line from y, centred on cx over ground: the time (with time), the
 * bolt while charging, the battery glyph and its level; with marks (NP_ON_*), the heart in a slot
 * left of it and the play mode right, w's images */
void glass_head(canvas_t *canvas, widget_t *w, int cx, int y, unsigned ground, int with_time,
                unsigned marks) {
    if (!P(canvas, CANVAS_LCD)) return;
    if (with_time && !gb.clock) head_key(); /* finds the clock */
    unsigned fill = (unsigned)I(P(canvas, CANVAS_LCD), LCD_FILL_COLOR);
    unsigned ink = 0xf5f5f7, key = bar_battery_key(), time[16], pct[8], tn = 0;
    const unsigned *t = with_time && gb.clock ? widget_get_text(gb.clock) : (void *)0;
    while (t && t[tn] && tn < 15) time[tn] = t[tn], ++tn;
    time[tn] = 0;
    unsigned pn = put_num(pct, key >> 3);
    pct[pn++] = '%';
    pct[pn] = 0;
    int charging = key >> 1 & 1, tw = measure(canvas, "bold", time, tn, HEAD_PX),
        pw = measure(canvas, (const char *)0, pct, pn, HEAD_PCT_PX);
    int width = (tn ? tw + HEAD_GAP + HEAD_TIME_GAP : 0) + (charging ? BOLT_W + HEAD_GAP : 0) +
                HEAD_BATT_W + HEAD_GAP + pw;
    int x = cx - width / 2, cy = y + HEAD_H / 2;
    if (tn) {
        int r[4] = { x, y, tw, HEAD_H };
        final_text(canvas, "bold", time, r, HEAD_PX, 0xff000000u | ink);
        x += tw + HEAD_GAP + HEAD_TIME_GAP;
    }
    if (charging) {
        bolt(canvas, x, cy);
        x += BOLT_W + HEAD_GAP;
    }
    battery_glyph(canvas, x, cy, key, ground, ink);
    x += HEAD_BATT_W + HEAD_GAP;
    int r[4] = { x, y, pw, HEAD_H };
    final_text(canvas, (const char *)0, pct, r, HEAD_PCT_PX,
               key & 1    ? 0xff000000u | LOW_RGB
               : charging ? 0xff000000u | CHARGE_RGB
                          : on_ground(ground, ink, 168));
    if (marks) {
        int l = cx - width / 2 - HINT_GAP - HINT, rx = cx - width / 2 + width + HINT_GAP,
            hy = cy - HINT / 2;
        if (marks & NP_ON_LIKED) paint_art(w, canvas, "np_hint_heart_on", l, hy);
        const char *mode = marks & NP_ON_SHUFFLE   ? "np_hint_shuffle_on"
                           : marks & NP_ON_REPEAT  ? "np_hint_repeat_on"
                           : marks & NP_ON_REPEAT1 ? "np_hint_repeat1_on"
                                                   : (const char *)0;
        if (mode) paint_art(w, canvas, mode, rx, hy);
    }
    canvas_set_fill_color(canvas, fill);
}

/* From ringnav_paint_bg: the bare crown's view_glass (tools/ipod.py crown), the bar's width and
 * height, its ground and what its page has there */
void glass_bar(widget_t *bar, canvas_t *canvas) {
    if (!bar || !st.bar_crown) return;
    if (!gb.view) {
        widget_t *b = *(void *const *)system_bar;
        gb.view = b ? widget_lookup(b, "view_glass", 1) : (void *)0;
    }
    if (bar != gb.view || !glass_bare() || !P(canvas, CANVAS_LCD)) return;
    unsigned fill = (unsigned)I(P(canvas, CANVAS_LCD), LCD_FILL_COLOR);
    int kind = bar_kind(page_under_dialogs()), h = I(bar, W_H), old[4], clip[4];
    if (!gb.tick) gb.tick = timer_add(head_tick, (void *)0, HEAD_TICK_MS);
    /* the bar paints over the windows, unclipped: its own rows only. A paint for a window's rows
     * paints none of them, so only one that reaches all of them is what the bar shows. */
    if (!clip_within(canvas, old, clip, I(canvas, CANVAS_X), I(canvas, CANVAS_Y), I(bar, W_W), h))
        return;
    if (clip[3] == h) gb.key = bar_key(), gb.head = head_key();
    canvas_set_clip_rect(canvas, clip);
    bar_rect(canvas, RGBA(kind == BAR_NP ? np_paper : 0), 0, 0, I(bar, W_W), h);
    if (kind == BAR_HOME)
        corners_fill(canvas, &pane_d, home_pane_rgb(), pane_radii);
    else if (kind == BAR_NP)
        glass_head(canvas, bar, I(bar, W_W) / 2, BAR_HEAD_Y, np_paper, 0, np_column_on());
    else if (theme()->head_pill) { /* a list page's pill: its top here, its foot the page's */
        widget_t *page = page_under_dialogs();
        if (page && list_head_window(page)) list_pill(bar, canvas, page);
    }
    canvas_set_clip_rect(canvas, old);
    canvas_set_fill_color(canvas, fill);
}
