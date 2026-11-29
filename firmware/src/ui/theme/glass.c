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

/* final, [0] dark, [1] light: the pill's ground and its title */
static const unsigned chin_s1[2] = { 0x161618, 0xf2f2f7 }, chin_t2[2] = { 0xa1a1a6, 0x6e6e73 };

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
    int light = ipod_light(), room = CHIN_W - 2 * CHIN_PAD - CHIN_DOWN - CHIN_GAP;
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
    flat_box(canvas, &pill, RGBA(chin_s1[light]), CHIN_H / 2);
    paint_art(w, canvas, light ? FLAT_ART "chin_down_l" : FLAT_ART "chin_down", pill.x + CHIN_PAD,
              pill.y + (CHIN_H - 6) / 2);
    int r[4] = { pill.x + CHIN_PAD + CHIN_DOWN + CHIN_GAP, pill.y, tw, CHIN_H }; /* rect_t */
    final_text(canvas, (const char *)0, s, r, CHIN_PX,
               0xff000000u | (now ? flip_if(light, accent_tone(TONE_RED)) : chin_t2[light]));
    stock_canvas_set_fill_color(canvas, fill);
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
        if (n)
            final_text(canvas, (const char *)0, s, r, px,
                       0xff000000u | flip_if(ipod_light(), accent_tone(TONE_RED)));
    }
    stock_canvas_set_fill_color(canvas, fill);
}
