/* Home's main menu on the glass (theme home.rows.glass, Tether's), in Split: its rows centred on
 * the glass's middle line, each row's dot on the curve MENU_IN px inside the glass, its label
 * MENU_GAP after the dot and ending at MENU_END, before the pane's D. Display → Appearance → Home
 * Menu (HOMEMENU, home_drum) picks how the selection moves:
 * - Curve: the rows stay, the shown ones centred, and the dot goes from row to row;
 * - Drum: MENU_SLOTS slots, the selection always in the middle one and the menu turning round it,
 *   the first row after the last, labels fading by their distance from it (drum_ink), and a seam
 *   mark where the list starts again.
 * coverflow.c lays the list out (home_menu_layout) and turns the drum at each selection change
 * (home_menu_turn); navigation.c's paint_selection draws the dot and seam (home_menu_dot_x,
 * home_menu_seam), paint_caps the labels' ink (home_menu_ink), and the wheel wraps the drum at once
 * (home_menu_ring). */
#include "ui/core/navigation.h"

#define MENU_MID 160 /* the glass's middle line, screen y */
#define MENU_SLOTS 7 /* the drum's rows, its selection in the middle one */
#define MENU_IN 18   /* a dot's left edge on the curve this far inside the glass */
#define MENU_GAP 10  /* from the dot's right edge to the label */
#define MENU_END 176 /* the labels' right end, 2 px before the pane's D */
#define SEAM_RGB 0x6e6e73
/* the drum's labels by their distance from the selection: t1, t2, t3, then quieter */
static const unsigned drum_ink[] = { 0xf5f5f7, 0xa1a1a6, 0x6e6e73, 0x4a4a4f };

/* The main list's rows' view, as last laid out on the glass, else 0 (compared, read only as Home
 * paints it); the drum's seam: the slot whose top it marks, + 1, 0 none; a repaint after a paint
 * that turned the drum. */
static widget_t *menu_view;
static int menu_seam;
static unsigned menu_timer;

static int on_drum(void) { return home_drum(); }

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

/* view's shown rows, in order, into rows (at most MENU_SLOTS): their count */
static int shown(widget_t *view, widget_t **rows) {
    int n = 0;
    for (unsigned i = 0, k = widget_count_children(view); i < k && n < MENU_SLOTS; ++i) {
        widget_t *r = widget_get_child(view, i);
        if (widget_get_visible(r)) rows[n++] = r;
    }
    return n;
}

/* The drum's slot of shown row i, the selection's sel: MENU_SLOTS / 2 for it, the rows after it
 * below, the rows before it above, as many as fit each way (at most MENU_SLOTS / 2) */
int home_menu_slot(int i, int sel, int n) {
    int mid = MENU_SLOTS / 2, above = (n - 1) / 2 < mid ? (n - 1) / 2 : mid,
        below = n - 1 - above < mid ? n - 1 - above : mid, k = ((i - sel) % n + n) % n;
    if (k > below) k -= n;
    return k < -above ? -1 : mid + k;
}

/* Each shown row in its slot (Curve: its place; Drum: round the selection), its label after its
 * dot; the drum's seam over the first row's slot unless it is the top one. 1 when a row moved. */
static int place(widget_t *view, int sel) {
    widget_t *rows[MENU_SLOTS];
    int n = shown(view, rows), drum = on_drum(), moved = 0, top = screen_y(view), first = -1;
    if (!n) return 0;
    if (sel < 0 || sel >= n) sel = 0;
    for (int i = 0; i < n; ++i) {
        widget_t *r = rows[i], *label = widget_count_children(r) ? widget_get_child(r, 0) : 0;
        int h = I(r, W_H), slot = drum ? home_menu_slot(i, sel, n) : i;
        int y = slot < 0 ? MENU_SLOTS * h : slot * h; /* no slot: below the list, out of sight */
        if (!i) first = slot;
        if (I(r, W_Y) != y) {
            widget_move_resize(r, I(r, W_X), y, I(r, W_W), h);
            moved = 1;
        }
        int x = home_menu_curve(top + y + h / 2) + HOME_DOT + MENU_GAP;
        if (label && !tk_strcmp(widget_get_type(label), "hscroll_label"))
            widget_move_resize(label, x, I(label, W_Y), MENU_END - x, I(label, W_H));
    }
    menu_seam = drum && n > 1 && first > MENU_SLOTS / 2 - (n - 1) / 2 ? first + 1 : 0;
    return moved;
}

/* coverflow_home_layout, after its widths: list's rows on the glass in Split (split), centred on
 * MENU_MID (the drum's MENU_SLOTS of them whatever it shows); else the list as laid out */
void home_menu_layout(widget_t *list, int split) {
    widget_t *view = list && widget_count_children(list) ? widget_get_child(list, 0) : 0;
    menu_view = theme()->home_glass && split ? view : 0;
    if (!menu_view) return;
    widget_t *rows[MENU_SLOTS];
    int n = shown(view, rows), h = n ? I(rows[0], W_H) : 0, slots = on_drum() ? MENU_SLOTS : n;
    widget_move_resize(list, I(list, W_X), MENU_MID - screen_y(P(list, W_PARENT)) - slots * h / 2,
                       I(list, W_W), I(list, W_H));
    place(view, widget_get_prop_int(view, SEL, 0));
}

static int menu_repaint(const void *unused) {
    menu_timer = 0;
    if (menu_view) widget_invalidate_force(menu_view, (void *)0);
    return 0; /* RET_REMOVE */
}

/* A selection change on Home (coverflow_home_row): the drum turned to row's, the frame after when
 * a paint turned it (a paint can't invalidate) */
void home_menu_turn(widget_t *surface, widget_t *row, int painting) {
    if (!menu_view || surface != menu_view || !on_drum() || !row) return;
    widget_t *rows[MENU_SLOTS], *own = P(row, W_PARENT);
    int n = shown(surface, rows), sel = 0;
    while (sel < n && rows[sel] != own) ++sel;
    if (sel == n || !place(surface, sel)) return;
    if (painting)
        rearm(&menu_timer, menu_repaint, 0);
    else
        widget_invalidate_force(surface, (void *)0);
}

/* paint_selection: the dot's x for a row whose middle is y in surface, x off the glass's list */
int home_menu_dot_x(widget_t *surface, int y, int x) {
    return surface && surface == menu_view ? home_menu_curve(screen_y(surface) + y) : x;
}

/* paint_selection, after the dot: the drum's seam, 2 px over the top of the first row's slot */
void home_menu_seam(widget_t *surface, canvas_t *canvas) {
    widget_t *rows[MENU_SLOTS];
    if (!menu_seam || surface != menu_view || !on_drum() || !shown(surface, rows)) return;
    int h = I(rows[0], W_H), y = (menu_seam - 1) * h;
    rect_t r = { home_menu_curve(screen_y(surface) + y + h / 2) - 1, y - 1, HOME_DOT + 2, 2 };
    fill_box(canvas, &r, RGBA(SEAM_RGB), 1);
}

/* paint_caps: a label's ink, the drum's by its row's distance from the middle slot */
unsigned home_menu_ink(widget_t *label, unsigned ink) {
    widget_t *row = label ? P(label, W_PARENT) : 0;
    if (!menu_view || !row || P(row, W_PARENT) != menu_view || !on_drum() || I(row, W_H) <= 0)
        return ink;
    int d = I(row, W_Y) / I(row, W_H) - MENU_SLOTS / 2;
    d = d < 0 ? -d : d;
    return RGBA(drum_ink[d < 3 ? d : 3]);
}

/* The wheel at an end of surface: 1 when it goes round at once (the drum) */
int home_menu_ring(widget_t *surface) { return surface && surface == menu_view && on_drum(); }
