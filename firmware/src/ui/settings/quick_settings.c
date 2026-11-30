/* Quick Settings, stock's pull-down: its holds (Wi-Fi's, Bluetooth's and the EQ's settings), the
 * key lock's button, a stuck pull-down's release, and its page as tiles (quick_tiles.c). */
#include "ui/core/navigation.h"
extern int stock_quicksettings_trampoline(widget_t *, void *);

static void quick_lock_text(widget_t *win) {
    widget_set_text_utf8(widget_lookup(win, "label_lock", 1), tr(lock_names[lock_choice()]));
    image_base_set_image(widget_lookup(win, "img_lock", 1),
                         g_keylock_flag ? "drop_keylockopen" : "drop_keylock");
}
int ringnav_quick_lock(widget_t *win, event_t *event) {
    lock_set(!lock_choice()); /* Touch Lock's */
    quick_lock_text(win);
    return 0;
}
#define QUICK_HOLD "_quick_hold"
#define SLIDE_PX 10 /* the brightness slider's sideways move before it takes the touch */
static struct {
    widget_t *win, *icon, *slider, *pressed; /* pressed: the tile under the finger */
    unsigned timer;
    int x, y, sx, sy, slide; /* slide: the slider's touch, 0 undecided, 1 its own, -1 the swipe's */
} quick __attribute__((section(".scratch")));

static int quick_cancel(void *ctx, event_t *event) {
    stop_timer(&quick.timer);
    quick.win = quick.icon = quick.slider = 0;
    if (ctx) quick.pressed = 0; /* the window's going */
    return 0;
}
static int quick_long(const void *unused) {
    quick.timer = 0;
    widget_t *win = quick.win, *icon = quick.icon;
    if (!win || window_manager_get_top_window(window_manager()) != win || !pointer_down()) return 0;
    int page = widget_get_prop_int(icon, QUICK_HOLD, 0);
    /* Abort the image's press before closing, so its release cannot click the icon. */
    prop(icon, QUICK_HOLD, -page);
    unsigned abort_event[12];
    pointer_event_init(abort_event, EVT_POINTER_ABORT, win, 0, 0);
    widget_dispatch_event_to_target_recursive(win, (event_t *)abort_event);
    quick_cancel(0, 0);
    dialog_quit(win, 0);
    /* The EQ page as the top window, under the dialog, is already the goal. One further down
     * (Return's hold opened Now Playing over it, #397) closes and the new one opens over the page
     * on top, as from any other page: a second would share peq_ui.c's one state. Dialogs and the
     * status bar are no windows. */
    if (page == 3) {
        widget_t *wm = window_manager(), *eq = 0;
        int top = 1;
        for (unsigned i = widget_count_children(wm); !eq && i-- > 0;) {
            widget_t *w = widget_get_child(wm, i);
            if (tk_strcmp(widget_get_type(w), "window")) continue;
            if (!tk_strcmp(widget_get_prop_str(w, "name", ""), "equalizer_page"))
                eq = w;
            else
                top = 0;
        }
        if (eq && top) return 0;
        if (eq) peq_page_replace(eq);
    }
    navigator_to(page == 1   ? "systemset/wifi_page"
                 : page == 2 ? "systemset/bluetooth_page"
                             : "playset/equalizer_page"); /* as Playback's EQ row (0x4bd114) */
    return 0;
}
static void quick_press(widget_t *icon) {
    if (quick.pressed) widget_invalidate_force(quick.pressed, (void *)0);
    if (icon) widget_invalidate_force(icon, (void *)0);
    quick.pressed = icon;
}
static int quick_down(void *icon, event_t *event) {
    int page = widget_get_prop_int(icon, QUICK_HOLD, 0);
    quick_press(icon);
    tiles_touched(icon);
    if (!page) return 0; /* a button with no hold */
    prop(icon, QUICK_HOLD, page < 0 ? -page : page);
    quick.win = window_manager_get_top_window(window_manager());
    quick.icon = icon;
    quick.x = I(event, EVENT_X), quick.y = I(event, EVENT_Y);
    rearm(&quick.timer, quick_long, RATE_HOLD_MS);
    return 0;
}
/* The slider's own repaint would leave the tiles' marks round it behind. */
static int quick_moved(void *view, event_t *event) {
    widget_invalidate_force(view, (void *)0);
    return 0;
}
static void quick_open(widget_t *win) {
    tiles_open(win, quick_down); /* quick_tiles.c lays it out */
    widget_t *c = widget_lookup(win, "slider_backlight", 1);
    if (c) {
        widget_on(c, EVT_VALUE_CHANGING, quick_moved, P(c, W_PARENT));
        widget_on(c, EVT_VALUE_CHANGED, quick_moved, P(c, W_PARENT));
    }
}
int ringnav_quick_settings(widget_t *win, void *ctx) {
    int result = stock_quicksettings_trampoline(win, ctx);
    if (win) {
        quick_lock_text(win);
        /* held: 1 Wi-Fi's settings, 2 Bluetooth's, 3 the EQ page (Playback's) */
        static const char *const names[] = { "img_wifiswitch", "img_btswitch", "img_playset" };
        for (int i = 0; i < 3; ++i) {
            widget_t *icon = widget_lookup(win, names[i], 1);
            if (!icon) continue;
            prop(icon, QUICK_HOLD, i + 1);
            widget_on(icon, EVT_POINTER_DOWN, quick_down, icon);
        }
        quick_open(win);
        widget_on(win, EVT_DESTROY, quick_cancel, win);
        widget_on(win, EVT_WINDOW_CLOSE, quick_cancel, win);
        widget_on(win, EVT_WINDOW_BACKGROUND, quick_cancel, win);
    }
    return result;
}

/* Quick Settings' brightness slider: its bar is quick_tiles.c's (tiles_scrub), so stock's goes
 * clear before its paint; QFILL says it went. */
#define QFILL "_ringnav_fill"
static int quick_slider(widget_t *w) {
    widget_t *win = w && !tk_strcmp(widget_get_prop_str(w, "name", ""), "slider_backlight")
                        ? window_of(w)
                        : (void *)0;
    return win && !tk_strcmp(widget_get_prop_str(win, "name", ""), "statusbar_dialog");
}
void quick_fill(widget_t *w) {
    if (!quick_slider(w)) return;
    static const char *const track[] = { "style:normal:bg_color", "style:pressed:bg_color",
                                         "style:over:bg_color", "style:focused:bg_color" };
    if (widget_get_prop_int(w, QFILL, 0)) return;
    widget_set_prop_int(w, QFILL, 1);
    slider_fill(w, 0);
    for (unsigned i = 0; i < sizeof track / sizeof *track; ++i) widget_set_prop_int(w, track[i], 0);
}
/* The page, in its window's coordinates (quick_tiles.c tiles_page). */
void quick_page(widget_t *win, canvas_t *canvas) {
    unsigned fill = (unsigned)I(P(canvas, CANVAS_LCD), LCD_FILL_COLOR);
    tiles_page(win, canvas, quick.pressed);
    canvas_set_fill_color(canvas, fill);
}
/* ringnav_paint, after stock's slider, whose bar quick_fill cleared: the tiles' bar, in the
 * window's coordinates less the slider's. */
void quick_scrub(widget_t *w, canvas_t *canvas) {
    if (!quick_slider(w) || !P(canvas, CANVAS_LCD)) return;
    unsigned fill = (unsigned)I(P(canvas, CANVAS_LCD), LCD_FILL_COLOR);
    void *view = P(w, W_PARENT);
    tiles_scrub(w, canvas, -I(view, W_X) - I(w, W_X), -I(view, W_Y) - I(w, W_Y));
    canvas_set_fill_color(canvas, fill);
}

/* Quick Settings' swipe up: a touch from the tiles' sliders (tiles_swipe_y) that has gone SLIDE_PX
 * up, and isn't the slider's by then, counts for stock's handler as one from its line. */
static void quick_swipe(widget_t *target, event_t *event) {
    int from = I(g_pressdown_y, 0);
    if (from < tiles_swipe_y() || from >= QS_SWIPE_STOCK || from - I(event, EVENT_Y) < SLIDE_PX ||
        I(g_dropdown_menu_state, 0) != 3 || (quick.slider && quick.slide > 0) || tiles_sliding() ||
        tk_strcmp(widget_get_prop_str(target, "name", ""), "statusbar_dialog"))
        return;
    I(g_pressdown_y, 0) = QS_SWIPE_STOCK;
}

/* ringnav_dispatch's Quick Settings part, for each event: a hold's timer and the pressed tile, and
 * the brightness slider's touch. What ringnav_dispatch returns, or -1 to go on. */
int quick_dispatch(widget_t *target, event_t *event) {
    int type = I(event, EVENT_TYPE);
    if (quick.timer &&
        (type == EVT_POINTER_UP_BEFORE || type == EVT_POINTER_UP_BEFORE - 1 ||
         type == EVT_POINTER_ABORT || type == EVT_CLICK || type == EVT_KEY_DOWN_BEFORE ||
         ((type == EVT_POINTER_MOVE_BEFORE || type == EVT_POINTER_MOVE_BEFORE - 1) &&
          ((unsigned)(I(event, EVENT_X) - quick.x + 10) > 20 ||
           (unsigned)(I(event, EVENT_Y) - quick.y + 10) > 20))))
        quick_cancel(0, 0);
    if (quick.pressed && (type == EVT_POINTER_UP_BEFORE || type == EVT_POINTER_UP_BEFORE - 1 ||
                          type == EVT_POINTER_ABORT))
        quick_press(0);
    if (target && type == EVT_CLICK && widget_get_prop_int(target, QUICK_HOLD, 0) < 0) return STOP;
    widget_t *top = window_manager_get_top_window(window_manager());
    if (top && !tk_strcmp(widget_get_prop_str(top, "name", ""), "statusbar_dialog"))
        tiles_touch(top, event); /* the volume slider's */
    /* Quick Settings' swipe up to close may start on its brightness slider. The slider gets
     * its press only once the touch has moved SLIDE_PX more sideways than up or down, or on a
     * tap's release; a touch that moves up or down first, or while stock slides the pull-down
     * (g_dropdown_menu_state 1, 2), never reaches it, and one it already has is aborted. A
     * withheld event returns 0, not STOP, which would end its parents' handling too: the
     * window manager's pointer-down keeps the touch's start (g_pressdown_y) for the swipe. */
    widget_t *qs = target;
    if (type == EVT_POINTER_DOWN - 1 && target &&
        !tk_strcmp(widget_get_prop_str(target, "name", ""), "slider_backlight"))
        while (qs && tk_strcmp(widget_get_prop_str(qs, "name", ""), "statusbar_dialog"))
            qs = P(qs, W_PARENT); /* Quick Settings', not Settings' Brightness page */
    else
        qs = 0;
    if (qs) {
        tiles_touched(target);
        quick.slider = target, quick.slide = 0;
        quick.sx = I(event, EVENT_X), quick.sy = I(event, EVENT_Y);
        return 0;
    }
    int move = type == EVT_POINTER_MOVE_BEFORE - 1, up = type == EVT_POINTER_UP_BEFORE - 1;
    if (move && target) quick_swipe(target, event);
    if (target && target == quick.slider && (move || up)) {
        int dx = I(event, EVENT_X) - quick.sx, dy = I(event, EVENT_Y) - quick.sy;
        dx = dx < 0 ? -dx : dx, dy = dy < 0 ? -dy : dy;
        unsigned ev[12];
        if ((unsigned)(I(g_dropdown_menu_state, 0) - 1) < 2) {
            if (quick.slide > 0)
                stock_dispatch_trampoline(target,
                                          pointer_event_init(ev, EVT_POINTER_ABORT, target, 0, 0));
            quick.slide = -1;
        } else if (!quick.slide && (up || (dx >= SLIDE_PX && dx > dy))) {
            quick.slide = 1;
            stock_dispatch_trampoline(
                target, pointer_event_init(ev, EVT_POINTER_DOWN - 1, target, quick.sx, quick.sy));
        } else if (!quick.slide && dy >= SLIDE_PX)
            quick.slide = -1;
        if (up) quick.slider = 0;
        if (quick.slide <= 0) return 0;
    } else if (up) /* a release the slider doesn't see, its press never given */
        quick.slider = 0;
    return -1;
}

/* Stock's swipe down opens Quick Settings at g_dropdown_menu_state 1 and starts its slide only on
 * the touch's release reaching the dialog (its pointer-up handler adds the timer_idex timer). The
 * dialog is modal, opened inside the swipe's pointer move, and above the screen it catches a touch
 * only once opened (window_manager_find_target, stage 3), in an idle its nested loop runs after
 * draining the queue. So a release already queued, by a flick quicker than the dialog loads or a
 * swipe queued behind a track start, goes to the page under it: the dialog stays on top off screen
 * with that page sent to the background, Now Playing's timer stopped (#189). With no touch down
 * and no slide running, the next UI pass hands it the release through ringnav_dispatch: stock's
 * handler (0x4a1e6c, bound at dialog_statusbar_dialog_init) ignores the event's place and at states
 * 1 and 2 with timer_idex -1 always adds its slide timer (0x4a1f4c), which always ends, so one pass
 * does it. */
static int quick_stuck(widget_t *top) {
    return usable() && top &&
           !tk_strcmp(widget_get_prop_str(top, "name", ""), "statusbar_dialog") &&
           (unsigned)(I(g_dropdown_menu_state, 0) - 1) < 2 && !pointer_down() &&
           widget_get_prop_int(top, "timer_idex", -1) == -1;
}
void quick_poll(void) {
    widget_t *wm = window_manager(), *top = window_manager_get_top_window(wm);
    unsigned up[12];
    if (quick_stuck(top))
        ringnav_dispatch(top, pointer_event_init(up, EVT_POINTER_UP_BEFORE - 1, top, 0, 0));
    if (top && !tk_strcmp(widget_get_prop_str(top, "name", ""), "statusbar_dialog"))
        tiles_poll(top);
    /* Return's hold over Quick Settings (compact_now_playing), once the dialog has gone: its own
     * idle closes it, a pass or two on. One still up QS_HOLD_MS later was no hold's to wait for. */
    if (st.qs_hold && (unsigned)time_now_ms() - st.qs_hold >= QS_HOLD_MS) st.qs_hold = 0;
    if (st.qs_hold && top && !window_manager_is_animating(wm) &&
        tk_strcmp(widget_get_prop_str(top, "name", ""), "statusbar_dialog")) {
        st.qs_hold = 0;
        compact_now_playing();
    }
}
