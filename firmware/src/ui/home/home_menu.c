/* Home's main menu on the glass (theme home.rows.glass, Tether's), in Split: its rows centred on
 * the glass's middle line, each row's dot on the curve MENU_IN px inside the glass, its label
 * MENU_GAP after the dot and ending at MENU_END, before the pane's D. The rows stay and the dot
 * goes from row to row. coverflow.c lays the list out (home_menu_layout); navigation.c's
 * paint_selection draws the dot (home_menu_dot_x). */
#include "ui/core/navigation.h"

#define MENU_MID 160 /* the glass's middle line, screen y */
#define MENU_ROWS 7  /* Home's rows at most */
#define MENU_IN 18   /* a dot's left edge on the curve this far inside the glass */
#define MENU_GAP 10  /* from the dot's right edge to the label */
#define MENU_END 176 /* the labels' right end, 2 px before the pane's D */

/* The main list's rows' view and the Settings list's, as last laid out on the glass, else 0
 * (compared, read only as Home paints them) */
static widget_t *menu_view[2];

/* w's top on the screen: its y and its parents' up to the window's */
static int screen_y(widget_t *w) {
    int y = 0;
    for (widget_t *wm = window_manager(); w && w != wm; w = P(w, W_PARENT)) y += I(w, W_Y);
    return y;
}

/* The x of the curve MENU_IN inside the glass at screen y, rounded: the glass's corner circle's
 * (GLASS_R) less MENU_IN, where y is within GLASS_R of the top or bottom edge, else MENU_IN */
int home_menu_curve(int y) {
    int d = y < 320 - y ? y : 320 - y, R = GLASS_R - MENU_IN, dy = GLASS_R - d;
    if (dy <= 0) return MENU_IN;
    if (dy >= R) return GLASS_R;
    int v = R * R - dy * dy, s = 0;
    while ((s + 1) * (s + 1) <= v) ++s;
    return GLASS_R - (v <= s * s + s ? s : s + 1); /* sqrt(v) rounds down below s + 0.5 */
}

/* view's shown rows, in order, into rows (at most MENU_ROWS): their count */
static int shown(widget_t *view, widget_t **rows) {
    int n = 0;
    for (unsigned i = 0, k = widget_count_children(view); i < k && n < MENU_ROWS; ++i) {
        widget_t *r = widget_get_child(view, i);
        if (widget_get_visible(r)) rows[n++] = r;
    }
    return n;
}

/* Each shown row in its place, its label after its dot */
static void place(widget_t *view) {
    widget_t *rows[MENU_ROWS];
    int n = shown(view, rows), top = screen_y(view);
    for (int i = 0; i < n; ++i) {
        widget_t *r = rows[i], *label = widget_count_children(r) ? widget_get_child(r, 0) : 0;
        int h = I(r, W_H), y = i * h;
        if (I(r, W_Y) != y) widget_move_resize(r, I(r, W_X), y, I(r, W_W), h);
        int x = home_menu_curve(top + y + h / 2) + HOME_DOT + MENU_GAP;
        if (label && !tk_strcmp(widget_get_type(label), "hscroll_label"))
            widget_move_resize(label, x, I(label, W_Y), MENU_END - x, I(label, W_H));
    }
}

/* coverflow_home_layout, after its widths: list's rows on the glass in Split (split), centred on
 * MENU_MID; else the list as laid out. slot: 0 the main list, 1 the Settings list. */
void home_menu_layout(widget_t *list, int split, int slot) {
    widget_t *view = list && widget_count_children(list) ? widget_get_child(list, 0) : 0;
    menu_view[slot & 1] = theme()->home_glass && split ? view : 0;
    if (!menu_view[slot & 1]) return;
    widget_t *rows[MENU_ROWS];
    int n = shown(view, rows), h = n ? I(rows[0], W_H) : 0;
    widget_move_resize(list, I(list, W_X), MENU_MID - screen_y(P(list, W_PARENT)) - n * h / 2,
                       I(list, W_W), I(list, W_H));
    place(view);
}

/* paint_selection: the dot's x for a row whose middle is y in surface, x off the glass's list */
int home_menu_dot_x(widget_t *surface, int y, int x) {
    return surface && (surface == menu_view[0] || surface == menu_view[1])
               ? home_menu_curve(screen_y(surface) + y)
               : x;
}
