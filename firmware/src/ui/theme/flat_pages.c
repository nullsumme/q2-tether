/* The flat look's own pages: the slider pages and the message screens, and the status bar painted
 * in a window that covers it. */
#include "ui/core/navigation.h"

/* The message screens (msg_open; st has their windows): stock's label_msg in the scan's dialog,
 * our line, btn_no, the songs before the scan, the bar's part in px, stock's text as last read and
 * the poll following it. msg_counting: 1 msg_count runs, 3 + n it has answered n (-1 failed): one
 * word, so the UI thread can't see the flag before the value. */
static struct {
    widget_t *msg_src, *msg_line, *msg_btn;
    int msg_total;
    volatile int msg_counting;
    short msg_part;
    unsigned msg_timer;
    char msg_seen[128];
} cp __attribute__((section(".scratch")));

/* The status bar itself, in the paint of a window w that covers it: a dialog at 0, 0, which the
 * window manager paints over the bar, or a full-screen window, which gets none. It is the real
 * bar, its battery and icons. */
void paint_bar(widget_t *w, canvas_t *canvas) {
    widget_t *bar = *(void *const *)system_bar;
    if (bar) widget_paint(bar, canvas);
    st.paint_w = w; /* the bar's last child otherwise */
}

/* Off and On: the two halves of one pill at rest, the one that holds in what is on, its word white
 * (the dark ink on a bright fill), the other's in the ink. */
static void slider_switch(canvas_t *canvas, widget_t *sw) {
    unsigned off[32], on[32];
    wide_text(off, 32, tr("Off"));
    wide_text(on, 32, tr("On"));
    unsigned lit = flat_on(), ink = 0xff000000u | FLAT_INK;
    unsigned over = bright_tone(lit) ? 0xff000000u | FLAT_DARK : 0xffffffffu;
    rect_t track = { 128, 32, 120, 36 }, left = { 128, 32, 60, 36 }, right = { 188, 32, 60, 36 };
    const char *image = widget_get_prop_str(sw, "image", "");
    /* stock's two names, switch_on and switch_off, first differ at [8] */
    int held = image[0] && image[8] == 'n';
    round_fill(canvas, &track, FLAT_REST, 18);
    round_fill(canvas, held ? &right : &left, lit, 18);
    final_text(canvas, flat_face(), off, &left, 19, held ? ink : over);
    final_text(canvas, flat_face(), on, &right, 19, held ? over : ink);
}
/* The page, in the window's coordinates, under its children: black and the switch, its bar
 * slider_scrub's and its words labels of their own. */
void slider_paint(widget_t *w, canvas_t *canvas) {
    void *lcd = P(canvas, CANVAS_LCD);
    widget_t *sw = st.slider_sw;
    if (!lcd) return;
    unsigned fill = (unsigned)I(lcd, LCD_FILL_COLOR);
    int px;
    widget_t *number =
        widget_lookup(w, "label_balance", 1); /* stock writes its text after the load */
    if (number && number_face(number, &px) != st.number_face) slider_number(number);
    if (!sw && st.slider_kind == SLIDER_BOOT)
        sw = st.slider_sw = widget_lookup(w, "img_bootswitch", 1);
    bar_rect(canvas, RGBA(0), 0, 0, 375, 294);
    if (sw && widget_get_visible(sw)) slider_switch(canvas, sw);
    canvas_set_fill_color(canvas, fill);
}
/* ringnav_paint, after stock's slider: flat_bar's on its rows 17 to 52, its fill never less than
 * its own round end: Brightness's suns, the volumes' speakers, none on Balance, Crossfade and the
 * rest. Stock hides the slider's view while Default Volume's switch is off, and the bar with it. */
void slider_scrub(widget_t *w, canvas_t *canvas) {
    if (!w || w != st.slider_w || !P(canvas, CANVAS_LCD)) return;
    unsigned fill = (unsigned)I(P(canvas, CANVAS_LCD), LCD_FILL_COLOR);
    int kind = st.slider_kind, ww = I(w, W_W);
    int marks = kind == SLIDER_LIGHT ? BAR_SUNS
                : kind == SLIDER_MAX || (kind == SLIDER_BOOT && !xfade_page(st.slider_win))
                    ? BAR_SPEAKERS
                    : BAR_PLAIN;
    rect_t r = { 0, 17, ww, 36 };
    flat_bar(w, canvas, &r, 36 + slider_part(w, ww - 36), FLAT_REST, marks);
    canvas_set_fill_color(canvas, fill);
}

/* The message screens, over stock's two windows: Update Library's dialog (full-screen, so it paints
 * the status bar itself, paint_bar) and USB mode's page: black, a mark in the ink over a heading
 * and a quiet line, and for the scan a thin bar and Cancel's pill. Screen rows; each window's own
 * origin is read when it paints. */
#define MSG_FLAT_X 88
#define MSG_FLAT_Y 222
#define MSG_FLAT_W 200
#define MSG_FLAT_H 4
static int msg_gone(void *win, event_t *event) {
    if (win == st.usb_win) st.usb_win = (void *)0;
    if (win == st.msg_win) {
        stop_timer(&cp.msg_timer);
        st.msg_win = (void *)0;
    }
    return 0;
}
/* Follows stock's label_msg, which it writes from the running count in the language's format, one
 * number, and which is hidden here: "312 of 704 songs" and the bar's part, held under its end until
 * the dialog closes. With no total to measure against (the first scan, a scan past it, a folder's
 * scan, or until msg_count answers) the line is stock's text and cp.msg_part -1 hides the bar.
 * Whether anything changed. */
static int msg_sync(void) {
    char now[sizeof cp.msg_seen], line[64];
    *now = 0;
    int answer = cp.msg_counting;
    if (answer > 1) { /* the total: read stock's text against it */
        cp.msg_total = answer - 3, cp.msg_counting = 0, cp.msg_seen[0] = 0;
    }
    if (!cp.msg_seen[0]) { /* over stock's translation; runs in paints, so only if it differs */
        widget_get_text_utf8(cp.msg_btn, now, sizeof now);
        const char *cancel = tr("Cancel");
        if (tk_strcmp(now, cancel)) widget_set_text_utf8(cp.msg_btn, cancel);
        *now = 0;
    }
    widget_get_text_utf8(cp.msg_src, now, sizeof now);
    if (!tk_strcmp(now, cp.msg_seen)) return 0;
    tk_snprintf(cp.msg_seen, sizeof cp.msg_seen, "%s", now);
    const char *p = now;
    while (*p && (*p < '0' || *p > '9')) ++p;
    int count = atoi(p), total = cp.msg_total, bar = MSG_FLAT_W;
    cp.msg_part = -1;
    if (*p && total && count <= total && *(volatile char *)SCAN_WHOLE == 1) {
        cp.msg_part = (short)(bar * count / total);
        if (cp.msg_part > bar * 99 / 100) cp.msg_part = (short)(bar * 99 / 100);
        tk_snprintf(line, sizeof line, tr("%d of %d songs"), count, total);
        widget_set_text_utf8(cp.msg_line, line);
    } else
        widget_set_text_utf8(cp.msg_line, now);
    return 1;
}
/* Stock's hidden label repaints nothing, so this does, at the rate stock writes it. */
static int msg_poll(const void *info) {
    /* the line and the bar */
    if (msg_sync()) widget_invalidate_force(st.msg_win, &(rect_t){ 16, 180, 343, 46 });
    return 8; /* RET_REPEAT */
}
int library_count(const char *sql);
/* The songs before the scan, off the UI thread as coverflow.c's count_worker: a count, as a
 * 47,000-song library's rows are too many to hold beside the scan. Detached, as nothing may wait
 * for it when the dialog closes; msg_sync takes the answer. */
static void *msg_count(void *unused) {
    cp.msg_counting = 3 + library_count("select count(*) from songtable");
    return 0;
}
int msg_counting(void) { return cp.msg_counting == 1; } /* coverflow.c's library_counting */
#define MSG_HEAD_H 32       /* the heading's box, which holds its font */
#define MSG_FLAT_HEAD_PX 27 /* the heading's px, the line's and its box, Cancel's */
#define MSG_FLAT_LINE_PX 17
#define MSG_FLAT_LINE_H 22
#define MSG_FLAT_BTN_PX 21
/* Stock's window as it loads, before its init. Every look-up stock makes by name still finds its
 * widget, and btn_no keeps its binding. A cable can open USB's page over the scan's dialog, so each
 * has its own st. */
void msg_open(widget_t *win) {
    static const char *const hide[] = { "img_animation", "label_msg", "label_scanfolder",
                                        "img_usbmode", "scrlabel_info" };
    const char *name = widget_get_prop_str(win, "name", "");
    char key[STYLE_KEY];
    int scan = !tk_strcmp(name, "updatemusic_dialog");
    widget_t *c, *src = widget_lookup(win, "label_msg", 1), *btn = widget_lookup(win, "btn_no", 1);
    if (scan ? !src || !btn : tk_strcmp(name, "usbmode_page") != 0) return;
    for (unsigned i = 0; i < sizeof hide / sizeof *hide; ++i)
        if ((c = widget_lookup(win, hide[i], 1))) widget_set_visible(c, 0, 0);
    widget_on(win, EVT_DESTROY, msg_gone, win);
    c = text(win, 16, 0, 343, 24);
    widget_set_name(c, "msg_heading");
    widget_set_text_utf8(c, scan ? tr("Updating Library") : tr("Connected"));
    slider_label(c, 16, 0, 343, MSG_HEAD_H, MSG_FLAT_HEAD_PX, flat_face());
    c = text(win, 16, 0, 343, MSG_FLAT_LINE_H);
    widget_set_name(c, "msg_line");
    slider_label(c, 16, 0, 343, MSG_FLAT_LINE_H, MSG_FLAT_LINE_PX, "default");
    if (!scan) {
        st.usb_win = win;
        if (g_usbmode != 1) widget_set_text_utf8(c, tr("Eject before disconnecting"));
        return;
    }
    st.msg_win = win, cp.msg_src = src, cp.msg_btn = btn, cp.msg_line = c;
    widget_move_resize(btn, 127, 248, 121, 36);
    for (unsigned i = 0; i < 5; ++i) {
        widget_set_prop_int(btn, style_key(key, ink_state[i], "bg_color"), 0);
        widget_set_prop_str(btn, style_key(key, ink_state[i], "font_name"), flat_face());
        widget_set_prop_int(btn, style_key(key, ink_state[i], "font_size"), MSG_FLAT_BTN_PX);
    }
    text_ink(btn, 0xffffffffu, INK_BUTTON);
    cp.msg_seen[0] = 0, cp.msg_part = -1, cp.msg_total = 0;
    if (cp.msg_counting != 1) { /* one running answers this dialog too */
        unsigned long thread;
        cp.msg_counting = 1; /* before it starts: it may answer before create returns */
        if (pthread_create(&thread, 0, msg_count, 0))
            cp.msg_counting = 0;
        else
            pthread_detach(thread);
    }
    cp.msg_timer = timer_add(msg_poll, (void *)0, 200);
}
/* w's text in a final colour, when it isn't. */
static void msg_text(widget_t *w, unsigned rgb, int n) {
    unsigned color = 0xff000000u | rgb;
    if ((unsigned)widget_get_prop_int(w, "_final", 0) != color) text_ink(w, color, n);
}
/* Under the window's children: the page, the mark 100 rows over the heading, the line; the scan's
 * bar, its least its own round ends, and Cancel's pill. */
void msg_paint(widget_t *w, canvas_t *canvas) {
    void *lcd = P(canvas, CANVAS_LCD);
    if (!lcd) return;
    unsigned fill = (unsigned)I(lcd, LCD_FILL_COLOR);
    int scan = w == st.msg_win, dy = I(w, W_Y), top = scan ? 46 : 82;
    widget_t *heading = widget_lookup(w, "msg_heading", 1),
             *below = widget_lookup(w, "msg_line", 1);
    char name[32];
    if (scan) msg_sync();
    bar_place(heading, top + 100, MSG_HEAD_H);
    bar_place(below, top + 134, MSG_FLAT_LINE_H);
    msg_text(heading, FLAT_INK, INK_LABEL);
    msg_text(below, FLAT_QUIET, INK_LABEL);
    bar_rect(canvas, RGBA(0), 0, 26 - dy, 375, 294);
    if (dy < 26) paint_bar(w, canvas); /* over the bar: bar_title_of has the scan's title */
    tk_snprintf(name, sizeof name, FLAT_ART "msg_%s_d", scan ? "note" : "usb");
    paint_art(w, canvas, name, 145, top - dy);
    if (scan) {
        unsigned on = flat_on();
        rect_t cancel = { 127, 248, 121, 36 },
               bar = { MSG_FLAT_X, MSG_FLAT_Y, MSG_FLAT_W, MSG_FLAT_H };
        msg_text(cp.msg_btn, FLAT_INK, INK_BUTTON);
        if (cp.msg_part >= 0) {
            round_fill(canvas, &bar, FLAT_REST, 2);
            bar.w = cp.msg_part && cp.msg_part < MSG_FLAT_H ? MSG_FLAT_H : cp.msg_part;
            if (bar.w) round_fill(canvas, &bar, on, 2);
        }
        round_fill(canvas, &cancel, FLAT_REST, 18);
    }
    canvas_set_fill_color(canvas, fill);
}
