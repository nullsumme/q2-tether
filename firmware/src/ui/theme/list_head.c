/* A list page's header under the bar, for a set with one (geometry head, Tether's 36 px): the back
 * mark, the page's title in the middle and, when the list holds more than five rows, where the
 * selection is ("3/17") at the right. A page whose toolbar is hidden draws it on the window's
 * ground over the room tools/ipod.py leaves above its list; a page that keeps stock's toolbar
 * (Update Library, More, Queue, the Sleep Timer's switch) has it the header's height, its title and
 * back mark hidden (ipod.py head_toolbar), and draws it on the toolbar. Its title is the page's
 * own, as the bar's would be (bar_title_of). And the flat `>`: stock's list_into a 7 x 12 line. */
#include "ui/core/navigation.h"

#define HEAD_SIDE                                                                                  \
    22 /* the back mark's and the position's px from the screen's sides, clear of the glass */
#define HEAD_TITLE_PAD 56 /* the title's box: the width less this each side */
#define HEAD_TITLE_PX 16
#define HEAD_POS_PX 12
#define HEAD_SHOWN 5 /* rows a page shows: the position shows past them */

/* final, [0] dark, [1] light: the title, the position */
static const unsigned head_t1[2] = { 0xf5f5f7, 0x1c1c1e }, head_t3[2] = { 0x6e6e73, 0x8e8e93 };

/* The window the selection was last painted in, and its row and rows then (list_head_moved):
 * compared, never dereferenced, as the window may have gone. */
static struct {
    widget_t *win;
    int sel, count;
    unsigned timer;
} head __attribute__((section(".scratch")));

/* win, a window, as a list page under the header: one of its children other than the toolbar
 * starts at the header's foot. */
static int head_page(widget_t *win, int h) {
    for (unsigned i = 0, n = widget_count_children(win); i < n; ++i) {
        widget_t *c = widget_get_child(win, i);
        if (I(c, W_Y) == h && widget_get_visible(c) &&
            tk_strcmp(widget_get_prop_str(c, "name", ""), "view_navbar"))
            return 1;
    }
    return 0;
}

/* "n/m" in s, its length */
static unsigned head_pos(unsigned *s, int sel, int count) {
    char t[24];
    int n = tk_snprintf(t, sizeof t, "%d/%d", sel + 1, count);
    unsigned k = 0;
    for (; k < (unsigned)n && k < sizeof t; ++k) s[k] = (unsigned char)t[k];
    s[k] = 0;
    return k;
}

/* Paints the header from w's ground: w a list page's window whose toolbar is hidden, or the toolbar
 * it keeps. Before w's children, after its own ground. */
void list_head(widget_t *w, canvas_t *canvas) {
    int h = geom_val(V_HEAD);
    if (!h || !w || !P(canvas, CANVAS_LCD)) return;
    widget_t *wm = window_manager(), *parent = P(w, W_PARENT), *win, *nav;
    if (parent == wm) { /* a window, its toolbar hidden */
        win = w;
        nav = widget_lookup(w, "view_navbar", 0);
        if (nav ? widget_get_visible(nav) : !widget_get_prop_int(w, LIST_HEAD_PAGE, 0)) return;
    } else if (parent && P(parent, W_PARENT) == wm &&
               !tk_strcmp(widget_get_prop_str(w, "name", ""), "view_navbar")) {
        win = parent; /* the toolbar it keeps, the header's height */
    } else
        return;
    if (!head_page(win, h)) return;
    void *lcd = P(canvas, CANVAS_LCD);
    unsigned fill = (unsigned)I(lcd, LCD_FILL_COLOR), bitmap[64]; /* bitmap_t */
    int light = ipod_light();
    rect_t ground = { 0, 0, 375, h };
    flat_box(canvas, &ground, RGBA(flat_page()), 0);
    if (!widget_load_image(w, FLAT_ART "head_back", bitmap))
        canvas_draw_icon(canvas, bitmap, HEAD_SIDE + (int)bitmap[0] / 2, h / 2);
    widget_t *label = 0;
    /* the Library by Home's name for it, not stock's "Local Songs" */
    const char *t = !tk_strcmp(widget_get_prop_str(win, "name", ""), "localmusic_page")
                        ? tr("Library")
                        : bar_title_of(win, &label);
    unsigned s[96], n = 0;
    if (t)
        n = wide_text(s, sizeof s / sizeof *s, t);
    else if (label) {
        const unsigned *l = widget_get_text(label);
        while (l && l[n] && n < sizeof s / sizeof *s - 1) s[n] = l[n], ++n;
        s[n] = 0;
        static const unsigned none[] = { '(', 'n', 'u', 'l', 'l', ')', 0 }; /* stock's "%s" of 0 */
        unsigned k = 0;
        while (k < n && s[k] == none[k]) ++k;
        if (k == n && !none[k]) n = s[0] = 0;
    }
    if (n) {
        int room = 375 - 2 * HEAD_TITLE_PAD;
        canvas_set_font(canvas, "bold", HEAD_TITLE_PX);
        while (n > 1 && canvas_measure_text(canvas, s, n) > room) s[--n - 1] = 0x2026;
        s[n] = 0;
        int r[4] = { HEAD_TITLE_PAD, 0, room, h }; /* rect_t */
        final_text(canvas, "bold", s, r, HEAD_TITLE_PX, 0xff000000u | head_t1[light]);
    }
    if (head.win == win && head.sel >= 0 && head.count > HEAD_SHOWN) {
        n = head_pos(s, head.sel, head.count);
        canvas_set_font(canvas, (const char *)0, HEAD_POS_PX);
        int pw = (int)(canvas_measure_text(canvas, s, n) + 1.5f);
        int r[4] = { 375 - HEAD_SIDE - pw, 0, pw, h };
        final_text(canvas, (const char *)0, s, r, HEAD_POS_PX, 0xff000000u | head_t3[light]);
    }
    stock_canvas_set_fill_color(canvas, fill);
}

static int head_due(const void *info) {
    head.timer = 0;
    widget_t *top = window_manager_get_top_window(window_manager());
    rect_t r = { 0, 0, 375, geom_val(V_HEAD) };
    if (top && top == head.win) widget_invalidate_force(top, &r);
    return 0;
}

/* The selection painted in surface w: the header's position follows it. Mid-paint an invalidate is
 * lost, so the header is drawn again from a timer. */
void list_head_moved(widget_t *w) {
    if (!geom_val(V_HEAD) || !w) return;
    widget_t *win = window_of(w);
    int sel = widget_get_prop_int(w, SEL, -1), count = widget_get_prop_int(w, COUNT, -1);
    if (win == head.win && sel == head.sel && count == head.count) return;
    head.win = win, head.sel = sel, head.count = count;
    if (!head.timer) head.timer = timer_add(head_due, (void *)0, 0);
}

/* Stock's list_into (a 50 px image, its `>` in the middle) as the flat look's: a 7 x 12 line, 2 px,
 * round ended, in t3, in the middle of the image; at says where each channel is (BITMAP_RGBA_AT).
 */
void flat_chevron(void *bitmap, const unsigned char *at) {
    static const float pts[3][2] = { { 1, 1 }, { 6, 6 }, { 1, 11 } }; /* on its 7 x 12 box */
    int w = I(bitmap, 0), h = I(bitmap, 4), stride = bitmap_get_line_length(bitmap);
    unsigned char *px =
        w > 0 && h > 0 && w <= 64 && h <= 64 ? bitmap_lock_buffer_for_write(bitmap) : (void *)0;
    if (!px) return;
    float x0 = (float)(w - 7) / 2, y0 = (float)(h - 12) / 2;
    for (int y = 0; y < h; ++y)
        for (int x = 0; x < w; ++x) {
            float cx = (float)x + .5f - x0, cy = (float)y + .5f - y0, d = 99;
            for (int i = 0; i < 2; ++i) { /* the distance to the nearer of the two strokes */
                float ax = pts[i][0], ay = pts[i][1], bx = pts[i + 1][0] - ax,
                      by = pts[i + 1][1] - ay,
                      u = ((cx - ax) * bx + (cy - ay) * by) / (bx * bx + by * by);
                u = u < 0 ? 0 : u > 1 ? 1 : u;
                float dx = cx - ax - u * bx, dy = cy - ay - u * by, e = dx * dx + dy * dy;
                if (e < d) d = e;
            }
            float a =
                0; /* a 2 px stroke's cover: whole to half a px from its middle, none past 1.5 */
            if (d < 2.25f) {
                float r = 1; /* sqrt(d) by Newton's steps from 1 */
                for (int k = 0; k < 5; ++k) r = (r + d / r) / 2;
                a = d <= .25f ? 1 : 1.5f - r;
            }
            unsigned char *p = px + stride * y + 4 * x;
            p[at[0]] = 0x6e, p[at[1]] = 0x6e, p[at[2]] = 0x73;
            p[at[3]] = (unsigned char)(a * 255 + .5f);
        }
    *(unsigned short *)((char *)bitmap + 0xc) &= ~1u;
    bitmap_unlock_buffer(bitmap);
}
