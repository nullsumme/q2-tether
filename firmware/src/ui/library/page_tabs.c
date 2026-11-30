/* Tabs over a page's list (Era's Decades and Years): two names over the list, drawn flat in every
 * theme (no gloss). Classic and Modern have a two-part switch, the open half in the selected row's
 * colour, Classic's on a strip under its bar and Modern's in the page's title row; Minimal names
 * the tabs in its title row, the open one by a dot. The page builds its rows; this file draws the
 * strip, in ringnav_paint after stock (page_tabs_paint), and takes the tabs' taps and Previous and
 * Next. */
#include "ui/core/navigation.h" /* st: the selected row; theme(), scheme() */

#define STRIP_H 44 /* Classic's strip, its bar holding the title */
#define SEG_X 14   /* the switch's box, SEG_H high, centred in the strip */
#define SEG_H 30
#define RIM 0x717171 /* Classic's rims: #8E8E8E on its paper, Light Mode's flip */
#define SECOND_X 120 /* Minimal's second name, the first's from 36, or past a longer first */
#define NAME_GAP 34  /* Minimal: from a first name past SECOND_X to the second, its dot and room */

/* The open page with tabs, its two names and its pick. ponytail: one such page
 * at a time; a strip per page if one ever opens over another. */
static widget_t *tabs_page __attribute__((section(".scratch")));
static const char *const *tab_names __attribute__((section(".scratch")));
static void (*tab_pick)(int) __attribute__((section(".scratch")));
static unsigned tab_timer __attribute__((section(".scratch")));
static int tab_want __attribute__((section(".scratch")));
static int second_x __attribute__((section(".scratch"))); /* Minimal's second name, as painted */

static int strip_h(void) { return theme()->page_title_h ? theme()->page_title_h : STRIP_H; }

/* A size given for stock's face, in the theme's: Classic's draws 0.70 of its px where stock's
 * draws 0.86 (AWTK scales a face by its ascent to descent, not its em), so its rows are 27 px to
 * the others' 20 and a size takes the same step. At the plain px its words were unreadably small.
 */
static unsigned face_px(unsigned px) {
    return theme()->font[ROLE_TITLE] == FONT_CLASSIC_LIGHT ? (px * 27 + 10) / 20 : px;
}

static int tab_go(const void *unused) {
    tab_timer = 0;
    if (tab_pick) tab_pick(tab_want);
    return 0;
}

/* A tap on the strip picks the tab under it (Minimal's names, else the switch's halves) from a
 * timer: the new rows replace the strip, never inside its own event. */
static int tab_touch(void *ctx, event_t *event) {
    int xy[2] = { I(event, EVENT_X), I(event, EVENT_Y) };
    widget_to_local(ctx, xy);
    tab_want = xy[0] >= (theme()->painter[PAINT_SELECTION] == SEL_CARD
                             ? (second_x ? second_x : SECOND_X) - 20
                             : 188);
    rearm(&tab_timer, tab_go, 0);
    return 0;
}

/* The tabs over view, page_list's on page (or none: the page closed), names[0] and names[1], pick
 * taking a tap's or Previous and Next's tab; the strip, its tab set by page_tabs_set.
 * With a title row (Minimal, Modern) the tabs take its place and its
 * label hides; under Classic, whose bar holds the title, the list moves down under the strip. */
widget_t *page_tabs(widget_t *page, widget_t *view, const char *const *names, void (*pick)(int)) {
    tabs_page = page, tab_names = names, tab_pick = pick;
    if (!page) return 0;
    int h = strip_h();
    if (theme()->page_title_h) {
        widget_set_visible(widget_get_child(page, 0), 0, 0); /* page_title's label, the first */
    } else {
        widget_t *list = P(view, W_PARENT);
        int y = I(list, W_Y) + h, room = widget_get_prop_int(page, "h", client_h()) - y,
            rows = I(list, W_H) < room ? I(list, W_H) : room;
        widget_move_resize(list, 0, y, 375, rows);
        widget_move_resize(view, 0, 0, 375, rows);
    }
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

/* The selected row's look, as paint_selection and ringnav_style_color (st.sel_accent) give it: its
 * colour, flat (Classic's band its middle stop, Modern's bar its tone), and in *ink its labels':
 * the scheme's sel_text (else white) on a band or a coloured bar or card, near-black on Minimal's
 * light card, else white. *raw: both final, else in the dark half's terms, which Light Mode flips.
 */
static unsigned row_look(unsigned *ink, int *raw) {
    const scheme_t *S = scheme();
    int stops = theme()->painter[PAINT_SELECTION] == SEL_STOPS, card = S->flags & SCHEME_CARD;
    *raw = stops || (!neutral(S->tones[0]) && !card);
    *ink = *raw ? S->sel_text ? S->sel_text : 0xffffff : card ? 0x171717 : 0xffffff;
    return stops ? S->sel.rgb[S->sel.n / 2] : card ? S->fill : S->tones[0];
}

static void paint_strip(widget_t *w, canvas_t *canvas) {
    const theme_t *T = theme();
    int h = I(w, W_H), tab = widget_get_prop_int(w, "_tab", 0);
    canvas_set_fill_color(canvas, rgba(0, 255)); /* the paper */
    canvas_fill_rect(canvas, 0, 0, 375, h);
    if (T->painter[PAINT_SELECTION] == SEL_CARD) { /* Minimal: the names, the open one dotted */
        int x = 36;
        for (int i = 0; i < 2; ++i) {
            if (i == tab) {
                rect_t dot = { x - 14, h / 2 - 2, 5, 5 };
                fill_box(canvas, &dot, rgba(0xffffff, 255), 3);
            }
            int tw = text_at(canvas, tr(tab_names[i]), x, 0, h, 17,
                             rgba(i == tab ? 0xffffff : 0x5c5c5c, 255), LEFT);
            if (!i) x = second_x = x + tw + NAME_GAP > SECOND_X ? x + tw + NAME_GAP : SECOND_X;
        }
        return;
    }
    /* Classic and Modern: the switch, its open half the selected row's colour; Classic's rim grey
     * under a hairline, Modern's the row's colour */
    int classic = T->painter[PAINT_SELECTION] == SEL_STOPS, y = (h - SEG_H) / 2,
        half = (375 - 2 * SEG_X) / 2, raw;
    unsigned ink, band = row_look(&ink, &raw);
    rect_t box = { SEG_X, y, 375 - 2 * SEG_X, SEG_H },
           in = { SEG_X + 1, y + 1, box.w - 2, SEG_H - 2 },
           open = { tab ? SEG_X + half : SEG_X + 1, y + 1, half - 1 + tab * (box.w - 2 * half),
                    SEG_H - 2 };
    if (classic) {
        canvas_set_fill_color(canvas, rgba(0x2f2f2f, 255));
        canvas_fill_rect(canvas, 0, h - 1, 375, 1);
    }
    ui_ink_raw(!classic && raw);
    fill_box(canvas, &box, rgba(classic ? RIM : band, 255), 7);
    ui_ink_raw(0);
    fill_box(canvas, &in, rgba(0, 255), 6);
    ui_ink_raw(raw);
    fill_box(canvas, &open, rgba(band, 255), 6);
    canvas_set_fill_color(canvas, rgba(band, 255)); /* fill_box's vgcanvas leaves it as it was */
    canvas_fill_rect(canvas, tab ? open.x : open.x + open.w - 8, open.y, 8,
                     open.h); /* square inside */
    ui_ink_raw(0);
    for (int i = 0; i < 2; ++i) {
        int cx = SEG_X + half * i + half / 2;
        unsigned c = i == tab ? ink : classic ? 0xffffff : band;
        ui_ink_raw((i == tab || !classic) && raw);
        rect_t r = { cx - half / 2, y, half, SEG_H };
        caption(canvas, tr(tab_names[i]), r.x, r.y, r.w, r.h, face_px(classic ? 17 : 16),
                rgba(c, 255));
        ui_ink_raw(0);
    }
}

/* ringnav_paint, every widget after stock painted it: the tabs' strip. */
void page_tabs_paint(widget_t *w, canvas_t *canvas) {
    if (!tabs_page || !P(canvas, CANVAS_LCD) || I(w, W_H) != strip_h()) return;
    if (widget_get_prop_int(w, "_tab", -1) < 0) return; /* no prop lookups for other widgets */
    unsigned fill = (unsigned)I(P(canvas, CANVAS_LCD), LCD_FILL_COLOR);
    paint_strip(w, canvas);
    stock_canvas_set_fill_color(canvas, fill);
}
