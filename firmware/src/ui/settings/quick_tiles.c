/* Quick Settings under a tiles theme (Tether, pages.quick.tiles), stock's pull-down laid out and
 * drawn again, under the status bar it paints (a bare crown's: a card inset QS_CARD_IN on the
 * glass, the time and battery heading it, glass.c glass_head): four round buttons (Wi-Fi,
 * Bluetooth, High Gain, Touch Lock) across the glass's top, the Q2-Tether card under them, two pill
 * sliders (brightness and the volume) and a grab handle in the chin. Stock's USB mode, Output,
 * Playback and System buttons leave the page. The wheel moves a focus ring between the six
 * controls, left to right and down, from Wi-Fi as the page opens; Centre presses a button, or
 * takes a slider, which the wheel then adjusts (its fill in the accent) until Centre or Return
 * lets it go.
 *
 * Wi-Fi is the one switch for being online: the Tether link runs by itself while it is connected
 * (link_ui.c), and the card only says what it does (link_card: "Ready · MacBook Pro · 2 min
 * ago", "Syncing · 3 of 12" with its progress, "Offline · turn on Wi-Fi to sync"); it takes no
 * focus. Touch Lock is stock's key lock, Off or Everything. The volume slider sets the player's
 * volume as stock's volume dialog does a wheel tick (volume_to). */
#include "ui/core/navigation.h"

/* Down from the bar's foot: */
#define QB_Y 8 /* the buttons: QB_D circles in QB_COL columns, centred QB_PITCH apart from QB_X */
#define QB_D 52
#define QB_COL 75
#define QB_PITCH 75
#define QB_X ((375 - 3 * QB_PITCH) / 2) /* the row centred on the screen */
#define QB_LABEL 6                      /* the label under its circle, 12 px t2 */
#define QT_Y 88 /* the card: QT_W x QT_H at QT_X (the sliders' width), rounded QT_R */
#define QT_X 22
#define QT_W 331
#define QT_H 64
#define QT_R 16
#define QT_DOT 38 /* the card's icon circle, 12 in */
#define QT_LED 8  /* its state dot, 16 in from the right: green while the link runs */
#define QT_BAR 3  /* a sync's progress, 16 in, 6 up from its foot */
#define GREEN 0x3ccf7c
#define QSL_X 22  /* the sliders, QSL_W x QSL_H pills, at QSL_Y and QSL_Y + QSL_PITCH */
#define QSL_Y 164
#define QSL_PITCH 48
#define QSL_W 331
#define QSL_H 40
#define QSL_R (QSL_H / 2)
#define QS_HANDLE_Y 272 /* the grab handle, 36 x 4 */
#define QS_ICON 20      /* tools/art.py QS_ICON: the line icons */
#define QS_CARD_IN 8    /* a bare crown's card, on the glass, its head line QS_HEAD_Y down */
#define QS_CARD_R 72
#define QS_HEAD_Y 12
#define SLIDE_PX                                                                                   \
    10 /* quick_settings.c's: a touch's move before it is the slider's or the swipe's */

/* The design's palette, final: cards, rest and icon circles, text, the slider's fill and its value
 * over it, the accent's ink */
#define S1 0x161618
#define S2 0x26262a
#define S3 0x36363b
#define T1 0xf5f5f7
#define T2 0xa1a1a6
#define T3 0x6e6e73
#define FILL 0xe5e5ea
#define ON_FILL 0x3a3a3c
#define ACK 0x1f0e00

/* The controls in the wheel's order: the buttons, the sliders */
enum { Q_WIFI, Q_BT, Q_GAIN, Q_LOCK, Q_BRIGHT, Q_VOL, Q_N };
static const char *const q_widget[Q_N] = { "img_wifiswitch", "img_btswitch",     "img_gain",
                                           "img_lock",       "slider_backlight", 0 };
static const char *const q_icon[Q_N] = { "wifi", "bt", "gain", "lock", "sun", "vol" };
static const char *const q_name[Q_N] = { N_("Wi-Fi"),      N_("Bluetooth"),  N_("High Gain"),
                                         N_("Touch Lock"), N_("Brightness"), N_("Volume") };

/* focus: the control the wheel is on; grab: its slider taken; vol: the volume slider's touch (its
 * start, and 1 its own, -1 the swipe's, 0 undecided); drawn: the volume last painted; link: the
 * link's state last painted (link_serial), minute: the minute it was painted in */
static struct {
    int focus, grab, vol, vx, vy, vslide, drawn;
    unsigned link, minute;
} qt __attribute__((section(".scratch")));

/* Stock's button images that show it on, NUL-separated (named_in) */
#define QS_LIT                                                                                     \
    "drop_wifiopen\0drop_btopen\0drop_keylockopen\0drop_highgain\0drop_lo\0drop_usbaudio\0"        \
    "drop_usbdac\0"

static int top_y(void) { return BAR_ROWS; }
static rect_t card_rect(void) { return (rect_t){ QT_X, top_y() + QT_Y, QT_W, QT_H }; }
static int button_x(int i) { return QB_X + (i - Q_WIFI) * QB_PITCH; } /* its centre */
static rect_t slider_rect(int i) {
    return (rect_t){ QSL_X, top_y() + QSL_Y + (i - Q_BRIGHT) * QSL_PITCH, QSL_W, QSL_H };
}

/* stock's button i pressed, as a click on its widget */
static void q_press(widget_t *win, int i) {
    widget_t *w = widget_lookup(win, q_widget[i], 1);
    char click[0x30];
    if (w) stock_dispatch_trampoline(w, pointer_event_init(click, EVT_CLICK, w, 0, 0));
}

/* quick_open's, at the dialog's init: each control's widget over its place, at opacity 0 (the page
 * paints them), the press and hold quick_down gives stock's buttons; stock's
 * other four buttons and every label out of sight; the brightness slider over its bar. */
void tiles_open(widget_t *win, int (*down)(void *, event_t *)) {
    widget_t *c = widget_lookup(win, "view_menu", 1);
    if (c) widget_move_resize(c, 0, 0, I(c, W_W), top_y() + QSL_Y - 8);
    static const char *const gone[] = { "img_usbmode",   "img_po",        "img_playset",
                                        "img_sysset",    "label_usbmode", "label_outputway",
                                        "label_playset", "label_sysset",  "label_wifi",
                                        "label_bt",      "label_lock",    "label_gain",
                                        "image0",        "image1" };
    for (unsigned i = 0; i < sizeof gone / sizeof *gone; ++i)
        if ((c = widget_lookup(win, gone[i], 1))) {
            widget_move_resize(c, 0, 320, 1, 1);
            widget_set_visible(c, 0, 0);
        }
    for (int i = Q_WIFI; i < Q_BRIGHT; ++i) {
        if (!q_widget[i] || !(c = widget_lookup(win, q_widget[i], 1))) continue;
        rect_t r = { button_x(i) - QB_COL / 2, top_y() + QB_Y, QB_COL, QB_D + QB_LABEL + 16 };
        widget_t *p = P(c, W_PARENT); /* view_menu, from the window's top */
        widget_move_resize(c, r.x - (p ? I(p, W_X) : 0), r.y - (p ? I(p, W_Y) : 0), r.w, r.h);
        widget_set_opacity(c, 0);
        if (!widget_get_prop_int(c, "_quick_hold", 0)) widget_on(c, EVT_POINTER_DOWN, down, c);
    }
    if ((c = widget_lookup(win, "slider_backlight", 1))) {
        rect_t r = slider_rect(Q_BRIGHT);
        widget_t *view = P(c, W_PARENT);
        widget_move_resize(view, 0, r.y, I(view, W_W), r.h);
        widget_move_resize(c, r.x, 0, r.w, r.h);
    }
    qt.grab = qt.vol = 0;
    qt.focus = Q_WIFI;
}

/* A control's index from its widget, -1 for none */
static int control_of(widget_t *w) {
    const char *name = w ? widget_get_prop_str(w, "name", "") : "";
    for (int i = 0; i < Q_N; ++i)
        if (q_widget[i] && !tk_strcmp(name, q_widget[i])) return i;
    return -1;
}
static void focus_on(widget_t *win, int i) {
    if (i < 0 || (i == qt.focus && !qt.grab)) return;
    qt.focus = i, qt.grab = 0;
    widget_invalidate_force(win, (void *)0);
}
/* quick_down's: a touch on a control moves the focus to it */
void tiles_touched(widget_t *w) { focus_on(window_of(w), control_of(w)); }

/* text (UTF-8) in face at px, its line box from x at y, h high, at most w wide (cut with an
 * ellipsis), from x (align 0), centred in w (1) or ending at x + w (2) */
static void q_text(canvas_t *canvas, const char *face, const char *text, int x, int y, int w, int h,
                   unsigned px, unsigned rgb, int align) {
    unsigned s[48], n = wide_text(s, 48, text);
    if (!n) return;
    canvas_set_font(canvas, face, px);
    while (n > 1 && canvas_measure_text(canvas, s, n) > w) s[--n - 1] = 0x2026;
    s[n] = 0;
    int tw = (int)(canvas_measure_text(canvas, s, n) + 1.5f);
    rect_t r = { align == 0 ? x : align == 1 ? x + (w - tw) / 2 : x + w - tw, y, tw, h };
    final_text(canvas, face, s, &r, px, 0xff000000u | rgb);
}
static void q_icon_at(widget_t *win, canvas_t *canvas, int i, const char *ink, int x, int y) {
    char name[32];
    tk_snprintf(name, sizeof name, FLAT_ART "qs_%s%s", q_icon[i], ink);
    paint_art(win, canvas, name, x, y);
}
static unsigned accent_c(void) { return accent_tone(TONE_RED); }
/* r rounded R at each corner, any radius (round_fill's table stops short of the pills') */
static void q_round(canvas_t *canvas, const rect_t *r, unsigned rgb, int R) {
    const unsigned char k[4] = { (unsigned char)R, (unsigned char)R, (unsigned char)R,
                                 (unsigned char)R };
    corners_fill(canvas, r, rgb, k);
}

/* stock's button i as it shows: 1 on, 0 off, -1 disabled (stock's dimmed gain) */
static int q_state(widget_t *win, int i) {
    widget_t *w = q_widget[i] ? widget_lookup(win, q_widget[i], 1) : (void *)0;
    const char *image = w ? widget_get_prop_str(w, "image", "") : "";
    if (named_in(QS_LIT, image)) return 1;
    unsigned n = strlen(image);
    return n > 7 && !tk_strcmp(image + n - 7, "disable") ? -1 : 0;
}

/* The Q2-Tether card (link_card): its ground (s2 on the bare crown's card), the logo's circle (the
 * accent while the link runs), the title and its line, and at its right a sync's percentage in the
 * accent over its progress, else the state dot */
static void q_card(widget_t *win, canvas_t *canvas) {
    char title[48], line[96];
    int on = link_card(title, sizeof title, line, sizeof line), pct = link_sync_pct();
    rect_t t = card_rect(), dot = { t.x + 12, t.y + (QT_H - QT_DOT) / 2, QT_DOT, QT_DOT };
    round_fill(canvas, &t, glass_bare() ? S2 : S1, QT_R);
    round_fill(canvas, &dot, on ? accent_c() : S3, QT_DOT / 2);
    paint_art(win, canvas, on ? FLAT_ART "qs_link_a" : FLAT_ART "qs_link",
              dot.x + (QT_DOT - QS_ICON) / 2, dot.y + (QT_DOT - QS_ICON) / 2);
    int x = dot.x + QT_DOT + 10, right = t.x + t.w - 16;
    if (pct >= 0) {
        char v[8];
        tk_snprintf(v, sizeof v, "%d%%", pct);
        q_text(canvas, "bold", v, right - 40, t.y, 40, t.h, 13, accent_c(), 2);
        rect_t bar = { t.x + 16, t.y + t.h - 6 - QT_BAR, t.w - 32, QT_BAR },
               done = { bar.x, bar.y, bar.w * pct / 100, QT_BAR };
        round_fill(canvas, &bar, S3, 1);
        if (done.w > 0) round_fill(canvas, &done, accent_c(), 1);
        right -= 48;
    } else {
        rect_t led = { right - QT_LED, t.y + (QT_H - QT_LED) / 2, QT_LED, QT_LED };
        round_fill(canvas, &led, on ? GREEN : T3, QT_LED / 2);
        right -= QT_LED + 10;
    }
    q_text(canvas, "bold", title, x, t.y + 14, right - x, 19, 15, T1, 0);
    q_text(canvas, (const char *)0, line, x, t.y + 35, right - x, 15, 12, T2, 0);
    qt.link = link_serial();
    qt.minute = time_now_ms() / 60000;
}

/* A round button: its focus ring (2 px of the ground, 2 of the accent), the circle (t1 when on),
 * its icon (black on, t3 disabled) and the label under it */
static void q_button(widget_t *win, canvas_t *canvas, int i, int state, int pressed) {
    int cx = button_x(i), y = top_y() + QB_Y;
    if (qt.focus == i) {
        rect_t ring = { cx - QB_D / 2 - 4, y - 4, QB_D + 8, QB_D + 8 },
               gap = { cx - QB_D / 2 - 2, y - 2, QB_D + 4, QB_D + 4 };
        q_round(canvas, &ring, accent_c(), ring.w / 2);
        q_round(canvas, &gap, 0, gap.w / 2);
    }
    rect_t c = { cx - QB_D / 2, y, QB_D, QB_D };
    unsigned fill = state > 0 ? T1 : S2;
    round_fill(canvas, &c, pressed ? mix(fill, 0, 1, 6) : fill, QB_D / 2);
    q_icon_at(win, canvas, i,
              state > 0   ? "_k"
              : state < 0 ? "_q"
                          : "",
              cx - QS_ICON / 2, y + (QB_D - QS_ICON) / 2);
    q_text(canvas, (const char *)0, tr(q_name[i]), cx - QB_COL / 2, y + QB_D + QB_LABEL, QB_COL, 15,
           12, state < 0 ? T3 : T2, 1);
}

/* A pill slider at r, pct of it filled from the left (the accent while the wheel adjusts it), its
 * icon at 12 px in and its value at 12 px from the right end, each dark once the fill reaches it */
static void q_slider(widget_t *w, canvas_t *canvas, rect_t r, int i, int pct) {
    int grab = qt.grab && qt.focus == i, part = r.w * clamp_step(0, 100, pct) / 100;
    unsigned fill = grab ? accent_c() : FILL;
    q_round(canvas, &r, S2, QSL_R);
    if (part > 0) { /* the track's round left end, its right end square till it reaches the
                     * track's round one */
        int R = part < 2 * QSL_R ? part / 2 : QSL_R, end = part < r.w - QSL_R ? 0 : R;
        const unsigned char k[4] = { (unsigned char)R, (unsigned char)end, (unsigned char)end,
                                     (unsigned char)R };
        rect_t f = { r.x, r.y, part, r.h };
        corners_fill(canvas, &f, fill, k);
    }
    q_icon_at(w, canvas, i, part > 12 + QS_ICON + 2 ? grab ? "_a" : "_k" : "", r.x + 12,
              r.y + (r.h - QS_ICON) / 2);
    char v[8];
    tk_snprintf(v, sizeof v, "%d", pct);
    q_text(canvas, "bold", v, r.x + 12, r.y, r.w - 24, r.h, 13,
           part > r.w - 35 ? grab ? ACK : ON_FILL : T2, 2);
}

/* The brightness slider's value as 0 to 100 of its range */
static int bright_pct(widget_t *s) {
    int min = widget_get_prop_int(s, "min", 0), max = widget_get_prop_int(s, "max", 100);
    return max > min ? 100 * clamp_step(0, max - min, widget_get_prop_int(s, "value", 0) - min) /
                           (max - min)
                     : 0;
}

/* quick_page's, in the window's coordinates: the ground and the status bar (or the card), the
 * buttons, the Q2-Tether card, the brightness slider's focus ring (its bar is tiles_scrub's), the volume
 * slider and the grab handle. pressed: the button under a finger. */
void tiles_page(widget_t *win, canvas_t *canvas, widget_t *pressed) {
    bar_rect(canvas, RGBA(0), 0, 0, I(win, W_W), I(win, W_H));
    if (glass_bare()) {
        static const unsigned char R[4] = { QS_CARD_R, QS_CARD_R, QS_CARD_R, QS_CARD_R };
        rect_t card = { QS_CARD_IN, QS_CARD_IN, I(win, W_W) - 2 * QS_CARD_IN,
                        320 - 2 * QS_CARD_IN };
        corners_fill(canvas, &card, S1, R);
        glass_head(canvas, win, I(win, W_W) / 2, QS_HEAD_Y, S1, 1, 0);
    } else
        paint_bar(win, canvas);
    for (int i = Q_WIFI; i < Q_BRIGHT; ++i) {
        widget_t *w = q_widget[i] ? widget_lookup(win, q_widget[i], 1) : (void *)0;
        q_button(win, canvas, i, q_state(win, i), w && w == pressed);
    }
    q_card(win, canvas);
    for (int i = Q_BRIGHT; i <= Q_VOL; ++i)
        if (qt.focus == i) {
            rect_t r = slider_rect(i), f = { r.x - 2, r.y - 2, r.w + 4, r.h + 4 };
            q_round(canvas, &f, accent_c(), QSL_R + 2);
        }
    qt.drawn = g_volume;
    q_slider(win, canvas, slider_rect(Q_VOL), Q_VOL, g_volume);
    rect_t handle = { (375 - 36) / 2, top_y() + QS_HANDLE_Y, 36, 4 };
    round_fill(canvas, &handle, T3, 2);
}

/* quick_scrub's: the brightness slider w, its bar over stock's cleared one, ox, oy from the
 * window's coordinates to the canvas's */
void tiles_scrub(widget_t *w, canvas_t *canvas, int ox, int oy) {
    rect_t r = slider_rect(Q_BRIGHT);
    r.x += ox, r.y += oy;
    q_slider(w, canvas, r, Q_BRIGHT, bright_pct(w));
}

/* The wheel (KEY_PREV, KEY_NEXT), Centre and Return on the page, from edit_key and the key-up
 * filter: 1 taken. The wheel moves the focus, or adjusts the slider taken; Centre presses the
 * focused button, or takes or lets go its slider; Return lets a slider go (else it closes
 * the page, as before). */
int tiles_key(widget_t *top, unsigned key) {
    if (!top) return 0;
    int i = qt.focus;
    if (key == KEY_RETURN) {
        if (!qt.grab) return 0;
        qt.grab = 0;
    } else if (key == KEY_CENTER) {
        if (i >= Q_BRIGHT)
            qt.grab = !qt.grab;
        else if (q_widget[i])
            q_press(top, i);
    } else if (key == KEY_PREV || key == KEY_NEXT) {
        int dir = key == KEY_NEXT ? 1 : -1;
        if (qt.grab && i == Q_VOL)
            volume_to(g_volume + dir);
        else if (qt.grab) {
            widget_t *s = widget_lookup(top, "slider_backlight", 1);
            if (!s) return 1;
            int value = widget_get_prop_int(s, "value", 0), min = widget_get_prop_int(s, "min", 0),
                max = widget_get_prop_int(s, "max", 100);
            int next = min + clamp_step(value - min, max - min, dir);
            if (next != value) widget_set_prop_int(s, "value", next);
        } else
            qt.focus = clamp_step(i, Q_N - 1, dir);
    } else
        return 0;
    widget_invalidate_force(top, (void *)0);
    return 1;
}

/* The volume slider's touch, from quick_dispatch for each event of the page (top): as the
 * brightness slider's, it takes the touch once it has moved SLIDE_PX more sideways than up or down,
 * or on a tap's release, and then sets the volume where the finger is; a touch that goes up or
 * down first is the swipe's. */
void tiles_touch(widget_t *top, event_t *event) {
    int type = I(event, EVENT_TYPE), x = I(event, EVENT_X) - I(top, W_X),
        y = I(event, EVENT_Y) - I(top, W_Y);
    rect_t r = slider_rect(Q_VOL);
    if (type == EVT_POINTER_DOWN - 1) {
        qt.vol = I(g_dropdown_menu_state, 0) == 3 && (unsigned)(x - r.x) < (unsigned)r.w &&
                 (unsigned)(y - r.y) < (unsigned)r.h;
        qt.vx = x, qt.vy = y, qt.vslide = 0;
        if (qt.vol) focus_on(top, Q_VOL);
        return;
    }
    int move = type == EVT_POINTER_MOVE_BEFORE - 1, up = type == EVT_POINTER_UP_BEFORE - 1;
    if (!qt.vol || (!move && !up)) return;
    int dx = x - qt.vx, dy = y - qt.vy;
    dx = dx < 0 ? -dx : dx, dy = dy < 0 ? -dy : dy;
    /* the page sliding (state 1 or 2) or a vertical drag: no slide; a tap or a sideways drag: slide
     */
    int sliding = (unsigned)(I(g_dropdown_menu_state, 0) - 1) < 2;
    if (!sliding && !qt.vslide && ((up && dy < SLIDE_PX) || (dx >= SLIDE_PX && dx > dy)))
        qt.vslide = 1;
    else if (sliding || (!qt.vslide && dy >= SLIDE_PX))
        qt.vslide = -1;
    if (qt.vslide > 0) {
        volume_to((clamp_step(0, r.w, x - r.x) * 100 + r.w / 2) / r.w);
        widget_invalidate_force(top, (void *)0);
    }
    if (up) qt.vol = 0;
}
/* The volume slider has the touch (quick_swipe leaves it alone) */
int tiles_sliding(void) { return qt.vol && qt.vslide > 0; }
/* Where quick_swipe's swipe up may start: the sliders' top */
int tiles_swipe_y(void) { return top_y() + QSL_Y; }

/* quick_poll's, the page on top: a volume changed elsewhere (a headset's keys), the link's state,
 * or the card's "2 min ago" a minute on, drawn again */
void tiles_poll(widget_t *top) {
    if (qt.drawn != g_volume || qt.link != link_serial() || qt.minute != time_now_ms() / 60000) {
        qt.drawn = g_volume;
        widget_invalidate_force(top, (void *)0);
    }
}
