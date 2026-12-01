/* A list page's header, for a set with one (geometry head, the room above its list): a pill
 * centred over the bar's strip (list.head.pill), the chin's mirror at the screen's top (glass.c),
 * holding the back mark and the page's title, its own as the bar's would be (bar_title_of). It
 * reaches over the bar, so the bar paints its top (glass_bar) and the page its foot, each in screen
 * terms less its canvas's place. A page whose toolbar is hidden draws it on the window's ground
 * over the room tools/ipod.py leaves above its list; a page that keeps stock's toolbar (Update
 * Library, More, Queue) has it the header's height, its title and back mark hidden (ipod.py
 * head_toolbar), and draws it on the toolbar. No position: the scroll bar says where the list is.
 * And the flat `>`: stock's list_into a 7 x 12 line. */
#include "ui/core/navigation.h"

#define PILL_H 28
#define PILL_W 236
#define PILL_PAD 15 /* its ends' padding */
#define PILL_GAP 8  /* the back mark to the title */
#define PILL_PX 15

/* final: the pill's ground, the title */
static const unsigned pill_s1 = 0x161618, head_t1 = 0xf5f5f7;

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

/* win's title in s (at most cap - 1 characters), its length: the Library by Home's name for it,
 * not stock's "Local Songs", else the page's own as the bar's would be (bar_title_of) */
static unsigned head_title(widget_t *win, unsigned *s, unsigned cap) {
    widget_t *label = 0;
    const char *t = !tk_strcmp(widget_get_prop_str(win, "name", ""), "localmusic_page")
                        ? tr("Library")
                        : bar_title_of(win, &label);
    unsigned n = 0;
    if (t) return wide_text(s, cap, t);
    const unsigned *l = label ? widget_get_text(label) : (void *)0;
    while (l && l[n] && n < cap - 1) s[n] = l[n], ++n;
    s[n] = 0;
    static const unsigned none[] = { '(', 'n', 'u', 'l', 'l', ')', 0 }; /* stock's "%s" of 0 */
    unsigned k = 0;
    while (k < n && s[k] == none[k]) ++k;
    if (k == n && !none[k]) n = s[0] = 0;
    return n;
}

/* win, a window, as a page the header heads: its toolbar hidden or kept the header's height (or a
 * list page that has none says so), and a list starting at the header's foot */
int list_head_window(widget_t *win) {
    int h = geom_val(V_HEAD);
    if (!h || !win || P(win, W_PARENT) != window_manager()) return 0;
    if (!widget_lookup(win, "view_navbar", 0) && !widget_get_prop_int(win, LIST_HEAD_PAGE, 0))
        return 0;
    return head_page(win, h);
}

/* The pill for win in w's canvas, from the theme's px off the screen's top: as wide as the back
 * mark and the title, the title cut with an ellipsis to keep it within PILL_W. */
void list_pill(widget_t *w, canvas_t *canvas, widget_t *win) {
    int top = theme()->head_pill;
    if (!top || !w || !win || !P(canvas, CANVAS_LCD)) return;
    unsigned fill = (unsigned)I(P(canvas, CANVAS_LCD), LCD_FILL_COLOR), bitmap[64], s[96];
    int bw = widget_load_image(w, FLAT_ART "head_back", bitmap) ? 0 : (int)bitmap[0]; /* bitmap_t */
    int lead = bw ? bw + PILL_GAP : 0;
    unsigned n = head_title(win, s, sizeof s / sizeof *s);
    canvas_set_font(canvas, "bold", PILL_PX);
    while (n > 1 && canvas_measure_text(canvas, s, n) > PILL_W - 2 * PILL_PAD - lead)
        s[--n - 1] = 0x2026;
    s[n] = 0;
    int tw = n ? (int)(canvas_measure_text(canvas, s, n) + 1.5f) : 0;
    if (!tw) lead = bw; /* the back mark alone */
    if (!lead) return;
    int pw = 2 * PILL_PAD + lead + tw;
    rect_t r = { (375 - pw) / 2 - I(canvas, CANVAS_X), top - I(canvas, CANVAS_Y), pw, PILL_H };
    round_fill(canvas, &r, pill_s1, PILL_H / 2);
    if (bw) canvas_draw_icon(canvas, bitmap, r.x + PILL_PAD + bw / 2, r.y + PILL_H / 2);
    if (tw) {
        int t[4] = { r.x + PILL_PAD + lead, r.y, tw, PILL_H }; /* rect_t */
        final_text(canvas, "bold", s, t, PILL_PX, 0xff000000u | head_t1);
    }
    canvas_set_fill_color(canvas, fill);
}

/* The pill's foot on the screen, 0 without one: how far a toast clears over a page it heads */
int list_pill_foot(void) { return theme()->head_pill ? theme()->head_pill + PILL_H + 1 : 0; }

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
    unsigned fill = (unsigned)I(P(canvas, CANVAS_LCD), LCD_FILL_COLOR);
    rect_t ground = { 0, 0, 375, h };
    fill_box(canvas, &ground, RGBA(0), 0);
    canvas_set_fill_color(canvas, fill);
    list_pill(w, canvas, win);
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

/* Stock's switch_on and switch_off (a settings row's switch, list_toggle's) as the kit's, redrawn
 * as they load: a SW_W x SW_H capsule in the middle of the image, the accent when on and s3 when
 * off, its white knob SW_KNOB across at the end that says which; at says where each channel is
 * (BITMAP_RGBA_AT). */
#define SW_W 40
#define SW_H 24
#define SW_KNOB 20
static const unsigned sw_s3 = 0x36363b;
/* a disc's cover of the pixel d (squared) from its middle, radius r: whole to half a px inside its
 * edge, none past half a px out */
static float disc(float d, float r) {
    float q = 1; /* sqrt(d) by Newton's steps from 1, for d under 64 * 64 */
    for (int k = 0; k < 9; ++k) q = (q + d / q) / 2;
    float a = r + .5f - q;
    return a < 0 ? 0 : a > 1 ? 1 : a;
}
/* Stock's gain_low and gain_high (the Gain row's) carry their letter on the capsule, beside the
 * knob: 6 x 10 bars, 2 px strokes, centred in the free end */
static int gain_letter(int x, int y, int x0, int y0, int on, char letter) {
    int lx = x - (on ? x0 + SW_H / 2 - 3 : x0 + SW_W - SW_H / 2 - 3), ly = y - (y0 + SW_H / 2 - 5);
    if (!letter || lx < 0 || lx > 5 || ly < 0 || ly > 9) return 0;
    if (letter == 'L') return lx < 2 || ly > 7;
    return lx < 2 || lx > 3 || ly == 4 || ly == 5; /* H */
}
static void capsule(void *bitmap, const unsigned char *at, int on, char letter) {
    int w = I(bitmap, 0), h = I(bitmap, 4), stride = bitmap_get_line_length(bitmap);
    unsigned char *px =
        w >= SW_W && h >= SW_H && w <= 96 && h <= 96 ? bitmap_lock_buffer_for_write(bitmap) : 0;
    if (!px) return;
    unsigned ground = on ? flat_on() : sw_s3;
    float x0 = (float)(w - SW_W) / 2, y0 = (float)(h - SW_H) / 2, r = SW_H / 2.f,
          knob = on ? x0 + SW_W - r : x0 + r;
    for (int y = 0; y < h; ++y)
        for (int x = 0; x < w; ++x) {
            float cx = (float)x + .5f, cy = (float)y + .5f - (y0 + r);
            /* the capsule: the distance to its middle line from x0 + r to x0 + SW_W - r */
            float lx = cx < x0 + r ? cx - (x0 + r) : cx > x0 + SW_W - r ? cx - (x0 + SW_W - r) : 0;
            float a = disc(lx * lx + cy * cy, r),
                  k = disc((cx - knob) * (cx - knob) + cy * cy, SW_KNOB / 2.f);
            if (gain_letter(x, y, (int)x0, (int)y0, on, letter)) k = 1;
            unsigned char *p = px + stride * y + 4 * x;
            for (int c = 0; c < 3; ++c) {
                float g = (float)(ground >> (16 - 8 * c) & 0xff);
                p[at[c]] = (unsigned char)(g + (255 - g) * k + .5f);
            }
            p[at[3]] = (unsigned char)(a * 255 + .5f);
        }
    *(unsigned short *)((char *)bitmap + 0xc) &= ~1u;
    bitmap_unlock_buffer(bitmap);
}
void flat_switch(void *bitmap, const unsigned char *at, int on) { capsule(bitmap, at, on, 0); }
void flat_gain(void *bitmap, const unsigned char *at, int high) {
    capsule(bitmap, at, high, high ? 'H' : 'L');
}
