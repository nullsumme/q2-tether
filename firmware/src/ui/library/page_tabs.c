/* Tabs over a page's list (Era's Decades and Years): two names in the page's title row, the open
 * one by a dot. The page builds its rows; this file draws the strip, in ringnav_paint after stock
 * (page_tabs_paint), and takes the tabs' taps and Previous and Next. */
#include "ui/core/navigation.h"

/* s (UTF-8, its first 40 characters) in the theme's face at px, h rows from y: from x, centred on
 * it or ending at it. A theme with capitals on Home (Minimal) takes them here too, SUDO_TRACK
 * apart. Returns its width.
 * ponytail: capitals of a to z alone; a translation's other letters stay as written.
 */
int text_at(canvas_t *canvas, const char *s, int x, int y, int h, unsigned px, unsigned color,
            int align) {
    unsigned wide[41], n = wide_text(wide, 41, s);
    int cw[40], w = 0, caps = theme()->caps_home, fpx = (int)px;
    for (unsigned k = 0; caps && k < n; ++k)
        if (wide[k] >= 'a' && wide[k] <= 'z') wide[k] -= 32;
    if (!n) return 0;
    unsigned step = caps ? 1 : n; /* capitals a letter at a time, to space them */
    int track = caps ? SUDO_TRACK : 0;
    canvas_set_font(canvas, 0, (unsigned)fpx);
    for (unsigned k = 0; k < n; k += step)
        w += cw[k] = (int)(canvas_measure_text(canvas, &wide[k], step) + 0.5f) + track;
    w -= track;
    x -= w * align / 2;
    for (unsigned k = 0; k < n; x += cw[k], k += step) {
        int r[4] = { x - 1, y, cw[k] - track + 2, h };
        draw_centred(canvas, &wide[k], step, r, px, color);
    }
    return w;
}

#define SECOND_X 120 /* the second name, the first's from 36, or past a longer first */
#define NAME_GAP 34  /* from a first name past SECOND_X to the second, its dot and room */

/* The open page with tabs, its two names and its pick. ponytail: one such page
 * at a time; a strip per page if one ever opens over another. */
static widget_t *tabs_page __attribute__((section(".scratch")));
static const char *const *tab_names __attribute__((section(".scratch")));
static void (*tab_pick)(int) __attribute__((section(".scratch")));
static unsigned tab_timer __attribute__((section(".scratch")));
static int tab_want __attribute__((section(".scratch")));
static int second_x __attribute__((section(".scratch"))); /* the second name, as painted */

static int strip_h(void) { return theme()->page_title_h; }

static int tab_go(const void *unused) {
    tab_timer = 0;
    if (tab_pick) tab_pick(tab_want);
    return 0;
}

/* A tap on the strip picks the tab under it from a timer: the new rows replace the strip, never
 * inside its own event. */
static int tab_touch(void *ctx, event_t *event) {
    int xy[2] = { I(event, EVENT_X), I(event, EVENT_Y) };
    widget_to_local(ctx, xy);
    tab_want = xy[0] >= (second_x ? second_x : SECOND_X) - 20;
    rearm(&tab_timer, tab_go, 0);
    return 0;
}

/* The tabs over view, page_list's on page (or none: the page closed), names[0] and names[1], pick
 * taking a tap's or Previous and Next's tab; the strip, its tab set by page_tabs_set. The tabs take
 * the title row's place and its label hides. */
widget_t *page_tabs(widget_t *page, widget_t *view, const char *const *names, void (*pick)(int)) {
    tabs_page = page, tab_names = names, tab_pick = pick;
    if (!page) return 0;
    int h = strip_h();
    widget_set_visible(widget_get_child(page, 0), 0, 0); /* page_title's label, the first */
    widget_t *strip = widget_factory_create_widget(widget_factory(), "view", page, 0, 0, 375, h);
    widget_set_prop_int(strip, "_tab", 0);
    widget_on(strip, EVT_POINTER_DOWN, tab_touch, strip);
    return strip;
}

/* ringnav, before stock's song skip: on a page with tabs, Previous opens the first and Next the
 * second. ponytail: a toast on top (msginfo_dialog, 0x49b7c8) stops them for its time, as for
 * field_key; looking past it (smart_wifi.c page_in_use) would lift that. */
int page_tabs_key(widget_t *top, unsigned key) {
    if (!tabs_page || top != tabs_page || (key != KEY_BACK_BTN && key != KEY_FWD_BTN)) return 0;
    tab_pick(key == KEY_FWD_BTN); /* set with tabs_page */
    return 1;
}

/* The open tab (0 the first, 1 the second), for the strip's next paint. */
void page_tabs_set(widget_t *strip, int tab) {
    if (!strip) return;
    widget_set_prop_int(strip, "_tab", tab);
    widget_invalidate_force(strip, 0);
}

/* The names, the open one dotted */
static void paint_strip(widget_t *w, canvas_t *canvas) {
    int h = I(w, W_H), tab = widget_get_prop_int(w, "_tab", 0), x = 36;
    canvas_set_fill_color(canvas, rgba(0, 255)); /* the paper */
    canvas_fill_rect(canvas, 0, 0, 375, h);
    for (int i = 0; i < 2; ++i) {
        if (i == tab) {
            rect_t dot = { x - 14, h / 2 - 2, 5, 5 };
            fill_box(canvas, &dot, rgba(0xffffff, 255), 3);
        }
        int tw = text_at(canvas, tr(tab_names[i]), x, 0, h, 17,
                         rgba(i == tab ? 0xffffff : 0x5c5c5c, 255), LEFT);
        if (!i) x = second_x = x + tw + NAME_GAP > SECOND_X ? x + tw + NAME_GAP : SECOND_X;
    }
}

/* ringnav_paint, every widget after stock painted it: the tabs' strip. */
void page_tabs_paint(widget_t *w, canvas_t *canvas) {
    if (!tabs_page || !P(canvas, CANVAS_LCD) || I(w, W_H) != strip_h()) return;
    if (widget_get_prop_int(w, "_tab", -1) < 0) return; /* no prop lookups for other widgets */
    unsigned fill = (unsigned)I(P(canvas, CANVAS_LCD), LCD_FILL_COLOR);
    paint_strip(w, canvas);
    canvas_set_fill_color(canvas, fill);
}
