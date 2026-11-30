/* Geometry sets, sliders, UI load and the setting editors, split out of navigation.c
 * (src/ui/core/navigation.h).
 *
 * Contents, in file order; each section starts under its banner, a box of asterisks:
 * - Geometry sets
 * - Sliders and UI load
 * - Setting editors
 */
#include "ui/core/navigation.h"

/***************************************************************************************************
 * Geometry sets
 **************************************************************************************************/

/* Geometry sets: tools/ipod.py bakes SET0 into the stock row immediates (ipod.json). Another set
 * rewrites, once, only the low halfwords that differ. Stock text is R-X, so every page holding one
 * goes RWX first, lowest first; only if all did are they written, flushed and put back to R-X. A
 * failed mprotect puts back the pages already opened and writes nothing, so the code stays SET0's
 * and st.geom, the set the code holds, stays 0. SET0 makes no syscall and writes nothing. */
static int boot_differs(int i, const volatile unsigned short *v) {
    return (*(unsigned *)boot_sites[i].addr & 0xffff) != (unsigned)v[boot_sites[i].group];
}
static unsigned boot_page(const volatile unsigned short *v, unsigned from) { /* ~0u: none */
    unsigned page = ~0u;
    for (int i = 0; i < BOOT_SITES; ++i) {
        unsigned p = boot_sites[i].addr & ~(THEME_PAGE - 1u);
        if (p >= from && p < page && boot_differs(i, v)) page = p;
    }
    return page;
}
static void theme_boot(void) {
    unsigned g = theme()->geom, p, q;
    const volatile unsigned short *v = boot_values[g];
    for (p = boot_page(v, 0); p != ~0u; p = boot_page(v, p + THEME_PAGE))
        if (theme_mprotect((void *)p, THEME_PAGE, 7)) { /* RWX */
            for (q = boot_page(v, 0); q != p; q = boot_page(v, q + THEME_PAGE))
                theme_mprotect((void *)q, THEME_PAGE, 5);
            return; /* the code stays SET0's until the next boot */
        }
    for (p = boot_page(v, 0); p != ~0u; p = boot_page(v, p + THEME_PAGE)) {
        for (int i = 0; i < BOOT_SITES; ++i)
            if ((boot_sites[i].addr & ~(THEME_PAGE - 1u)) == p && boot_differs(i, v)) {
                unsigned *w = (unsigned *)boot_sites[i].addr;
                *w = (*w & 0xffff0000) | v[boot_sites[i].group];
            }
        theme_cacheflush((void *)p, THEME_PAGE, 3); /* BCACHE */
        theme_mprotect((void *)p, THEME_PAGE, 5);   /* PROT_READ|PROT_EXEC */
    }
    st.geom = g;
}

/* The set theme_boot wrote's own copy of a window, <set>_<name>.bin in name's folder
 * (tools/build.py), written into buf (the caller's 64 bytes), else name. */
static const char *ui_redirect(const char *name, char *buf) {
    unsigned g = st.geom;
    for (const volatile ui_redirect_t *r = ui_redirects; r->name; ++r)
        if (r->sets >> g & 1 && !tk_strcmp(r->name, name)) {
            const char *slash = strrchr(name, '/'), *base = slash ? slash + 1 : name;
            /* NOLINTNEXTLINE(clang-analyzer-core.NullPointerArithm): matched r->name: not NULL */
            tk_snprintf(buf, 64, "%.*s%s_%s", (int)(base - name), name, geom_names[g], base);
            return buf;
        }
    return name;
}

/* The value of group (G_PITCH, G_BODY, ...) in the set theme_boot wrote (st.geom). */
int geom(int group) { return boot_values[st.geom][group]; }

/* An A-B marker's x for point t (stock 0x53b9d8, from its three calls in the markers' placement:
 * AB_X_CALLS in tools/build.py), on the boot set's bar (the np_bar_x and np_bar_w immediates): a
 * bar placed otherwise takes it along, at the same share of it. 0, no point to mark, stays. */
int ringnav_ab_x(int t) {
    int x = ab_x(t), x0 = geom(G_NP_BAR_X), w0 = geom(G_NP_BAR_W);
    if (!st.np_slider || x < x0 || w0 <= 0) return x;
    return I(st.np_slider, W_X) + (x - x0) * I(st.np_slider, W_W) / w0;
}

/* ui_loader_load_widget_with_parent, every window's asset (window_open's): ringnav_ui_load. */
extern widget_t *stock_ui_load_trampoline(const char *name, widget_t *parent);
/* key: STYLE_KEY bytes. */
const char *style_key(char *key, const char *state, const char *name) {
    tk_snprintf(key, STYLE_KEY, "style:%s:%s", state, name);
    return key;
}

/***************************************************************************************************
 * Sliders and UI load
 **************************************************************************************************/

/* The slider's value as a part of w px. */
int slider_part(widget_t *s, int w) {
    int min = widget_get_prop_int(s, "min", 0), max = widget_get_prop_int(s, "max", 100);
    return max > min ? w * (widget_get_prop_int(s, "value", 0) - min) / (max - min) : 0;
}
int slider_gone(void *win, event_t *event) {
    if (win == st.slider_win) st.slider_win = st.slider_w = st.slider_sw = (void *)0;
    return 0;
}
/* Crossfade's switch is hidden, so its image change repaints nothing: the tray, for crossfade.c. */
void slider_tray_dirty(widget_t *page) {
    rect_t tray = { 125, 28, 125, 44 };
    if (page && page == st.slider_win) widget_invalidate_force(page, &tray);
}
/* The switch's parent is hidden, so it can't be hit: this does it, for stock's or crossfade.c's
 * handler. */
static int slider_switch_hit(void *win, event_t *event) {
    widget_t *sw = widget_lookup(win, "img_bootswitch", 1);
    char click[0x30];
    if (!sw || !widget_get_visible(sw)) return 0;
    stock_dispatch_trampoline(sw, pointer_event_init(click, EVT_CLICK, sw, 0, 0));
    widget_invalidate_force(win, (void *)0); /* stock may have hidden the band's view */
    return 0;
}
/* A label's final ink, 0xAARRGGBB, in its first n states; "_final" keeps it (flat_pages.c
 * msg_text). */
const char *const ink_state[] = { "normal",
                                  "pressed",
                                  "over",
                                  "disable",
                                  "focused",
                                  "normal_of_active",
                                  "pressed_of_active",
                                  "over_of_active",
                                  "disable_of_active",
                                  "focused_of_active",
                                  "error",
                                  "empty",
                                  "empty_focus",
                                  "empty_over",
                                  "changed" };
void text_ink(widget_t *w, unsigned color, int n) {
    char key[STYLE_KEY];
    unsigned ink = RGBA((color & 0xffffffu)) & 0xffffffu;
    ink |= color & 0xff000000u;
    widget_set_prop_int(w, "_final", (int)color);
    for (int i = 0; i < n; ++i)
        widget_set_prop_int(w, style_key(key, ink_state[i], "text_color"), (int)ink);
}
/* A page's label: box, face and white. */
void slider_label(widget_t *w, int x, int y, int ww, int h, int px, const char *face) {
    widget_move_resize(w, x, y, ww, h);
    widget_set_prop_str(w, "style:normal:font_name", face);
    widget_set_prop_int(w, "style:normal:font_size", px);
    widget_set_prop_str(w, "style:normal:text_align_h", "center");
    text_ink(w, 0xffffffffu, INK_LABEL);
}
/* The value's label, on the pages that show one, in the face its text has. Shared with crossfade.c.
 */
const char *number_face(widget_t *label, int *px) {
    *px = 32;
    return "default";
}
void slider_number(widget_t *label) {
    int px;
    widget_set_visible(label, 1, 0);
    st.number_face = number_face(label, &px);
    page_label(label, 0, 85, 375, 34, px, st.number_face, 0xffffff);
}
/* Stock's window as it loads, before its init. Every look-up it makes by name still finds its
 * widget: edit_key clicks img_dec and img_add, hidden here. */
/* The caption's text: a copy of our own, so stock setting the widget's text can't move it. */
static void slider_caption(widget_t *c, const char *s) {
    static unsigned text[112] __attribute__((section(".scratch")));
    wide_text(text, sizeof text / sizeof *text, s);
    widget_set_text(c, text);
}
/* Crossfade's and Night Shift's Centre stays on the page (crossfade.c): what it does there. */
void slider_centre_hint(widget_t *page, int night) {
    widget_t *c = page && page == st.slider_win ? widget_lookup(page, "caption", 1) : (void *)0;
    if (!c) return;
    slider_caption(c, night ? tr("Press Centre to Change Mode")
                            : tr("Press Centre to Turn On or Off"));
}
static void slider_open(widget_t *win) {
    static const char *const sliders[] = { "slider_backlight", "slider_maxvol", "slider_balance",
                                           "slider_bootvol" }, /* [SLIDER_*] */
        *const hide[] = { "img_dec",     "img_add",      "img_left",        "img_right",
                          "img_volleft", "img_volright", "label_backlight", "label_vol" },
                             *const states[] = { "normal", "pressed", "over", "disable",
                                                 "focused" };
    char key[32];
    widget_t *s = (void *)0, *c;
    unsigned kind = 0;
    for (; !s && kind < sizeof sliders / sizeof *sliders; ++kind)
        s = widget_lookup(win, sliders[kind], 1);
    if (!s) return;
    slider_knobless(s); /* the page's slider is a plain one */
    --kind;
    /* its bar wide and tall, the number with L and R over the bar's ends */
    for (unsigned i = 0; i < sizeof hide / sizeof *hide; ++i)
        if ((c = widget_lookup(win, hide[i], 1))) widget_set_visible(c, 0, 0);
    /* the value over the bar on every page, as stock's */
    if ((c = widget_lookup(win, "label_backlight", 1)) || (c = widget_lookup(win, "label_vol", 1)))
        slider_number(c);
    widget_move_resize(P(s, W_PARENT), 0, 0, 375, 294);
    widget_move_resize(s, 33, 115, 309, 70); /* its bar's rows 17..52 of a taller touch */
    /* stock's slider fills its knob in this colour, then draws the theme's icon on it, and has no
     * knob with neither (slider_knobless) */
    for (unsigned i = 0; i < sizeof states / sizeof *states; ++i)
        widget_set_prop_int(s, style_key(key, states[i], "border_color"), 0);
    st.slider_win = win;
    st.slider_w = s;
    st.slider_kind = (unsigned char)kind;
    st.slider_sw = (void *)0; /* stock's init makes it, after this: slider_paint finds it */
    widget_on(win, EVT_DESTROY, slider_gone, win);
    c = text(win, 16, 196, 343, 22);
    widget_set_name(c, "caption");
    slider_caption(c, tr("Press Centre When Finished"));
    page_label(c, 16, 196, 343, 22, 17, "default", FLAT_QUIET);
    if ((c = widget_lookup(win, "label_balance", 1))) {
        static const short end[2] = { 37, 318 }; /* L's x, R's */
        slider_number(c);
        for (int k = 0; k < 2; ++k) {
            c = text(win, end[k], 89, 20, 26);
            widget_set_text_utf8(c, k ? "R" : "L");
            page_label(c, end[k], 89, 20, 26, 21, flat_face(), FLAT_QUIET);
        }
    }
    if (kind != SLIDER_BOOT) return;
    /* the toolbar stays for img_bootswitch (tools/ipod.py TOOLBAR_SWITCHES); the bar has the title
     */
    if ((c = widget_lookup(win, "view_navbar", 1))) {
        widget_set_visible(c, 0, 0);
        widget_set_enable(c, 0);
    }
    c = image_create(win, 125, 28, 125, 44);
    widget_set_name(c, "switch_hit");
    widget_set_prop_str(c, "clickable", "true");
    widget_on(c, EVT_CLICK, slider_switch_hit, win);
}
/* A nul-ended string centred in r in face (0: the system font) at px, in a 0xAARRGGBB. Text colour
 * and alignment are restored, the font is not. */
void final_text(canvas_t *canvas, const char *face, const unsigned *s, const void *r, unsigned px,
                unsigned color) {
    unsigned n = wide_len(s);
    if (n)
        draw_in_face(canvas, face, s, n, r, px,
                     (RGBA(color & 0xffffffu) & 0xffffffu) | (color & 0xff000000u));
}
/* USB Storage's page: the computer's eject (SCSI START STOP UNIT, LoEj) closes the card's LUN in
 * the kernel's f_mass_storage, and its configfs file then reads empty. Once it has read open, empty
 * is the eject: the heading (flat_pages.c msg_open) says OK to Disconnect. No file (the gadget not
 * built yet, or torn down) is no eject. The LUN stays closed until stock rebuilds the gadget, so
 * the poll ends there. ponytail: only a host that sends LoEj counts (macOS, Linux, Explorer's
 * Eject); Windows' Safely Remove Hardware may only stop the device, leaving the page on Connected.
 * The upgrade is telling that apart from a cable still in (the gadget's suspend state, which
 * configfs doesn't show). */
#define USB_LUN "/sys/kernel/config/usb_gadget/storage_demo/functions/mass_storage.msg/lun.0/file"
static int usb_poll(const void *info) {
    widget_t *win = P(info, TIMER_CTX), *c;
    char path[2];
    void *f = fopen(USB_LUN, "rb");
    int n = f ? (int)fread(path, 1, sizeof path, f) : -1;
    if (f) fclose(f);
    if (n > 0) st.usb_lun = 1;
    if (n || !st.usb_lun) return 8; /* RET_REPEAT */
    if ((c = widget_lookup(win, "msg_heading", 1))) {
        widget_set_text_utf8(c, tr("OK to Disconnect"));
        widget_set_text_utf8(widget_lookup(win, "msg_line", 1), "");
    }
    widget_invalidate_force(win, (void *)0);
    return 7; /* RET_REMOVE */
}

static int slider_page(widget_t *top);
widget_t *ringnav_ui_load(const char *name, widget_t *parent) {
    char path[64]; /* this call's own: a window stock loads inside this one keeps its name */
    /* application_init's first window; accent() makes theme() final */
    if (name && !st.theme_booted && !tk_strcmp(name, "system_bar")) {
        st.theme_booted = 1;
        accent();
        theme_boot();
    }
    int np = name && !tk_strcmp(name, "playing_page");
    widget_t *root = stock_ui_load_trampoline(ui_redirect(name, path), parent);
    if (root && slider_page(root)) slider_open(root);
    if (root) language_keyboard(root);
    if (root) {
        msg_open(root);
        if (time_form(root)) time_open(root);
    }
    if (root && g_usbmode != 1 && !tk_strcmp(widget_get_prop_str(root, "name", ""), "usbmode_page"))
        st.usb_lun = 0, widget_add_timer(root, usb_poll, 500);
    if (root) motion_load(root, np);
    return root;
}

/* bigcover_page_init: stock's full-screen art (a tap on Now Playing's opens it, any tap closes it)
 * shows the song name BC_MS, then bc_fade fades it out. Stock's own timer writes the next song's
 * name; ringnav_sleep shows it again when the track changes. Enlarged Album Art's countdown opens
 * it too; off the art page (lyrics, info, visualizer) there is no art to enlarge, so ringnav_sleep
 * holds the countdown full there (#57). Closing it after the open flashed it every 10 s (#153). */
int ringnav_bigcover(widget_t *win, void *ctx) {
    int result = stock_bigcover_trampoline(win, ctx);
    if (!win) return result;
    st.bc[0] = widget_lookup(win, "scrlabel_title", 1);
    st.bc[1] = widget_lookup(win, "view_shade", 1);
    st.bc[2] = win;
    st.bc_key = 0, st.bc_shape = 1 << 16 | 1;
    bc_show();
    widget_on(win, EVT_DESTROY, bc_gone, win);
    return result;
}

/***************************************************************************************************
 * Setting editors
 **************************************************************************************************/

/* Stock's setting editors, which have no list. Brightness, maximum and startup volume and balance
 * step with the wheel through their own +/- (limits and saving stay stock's), and Centre goes back.
 * Quick Settings' tiles take the wheel themselves (quick_tiles.c tiles_key).
 * Set date and time and the sleep timer edit one text_selector field at a time, outlined by
 * edit_paint: the wheel turns it, Centre moves to the next field and, after the last, to OK, which
 * Centre presses; a turn on OK goes back to the fields. A double Centre turns the screen off. */
static int slider_page(widget_t *top) {
    const char *name = top ? widget_get_prop_str(top, "name", "") : "";
    return !tk_strcmp(name, "backlight_page") || !tk_strcmp(name, "maxvol_page") ||
           !tk_strcmp(name, "bootvol_page") || !tk_strcmp(name, "balance_page");
}

int fields(widget_t *top) {
    const char *name = top ? widget_get_prop_str(top, "name", "") : "";
    return !tk_strcmp(name, "manualtime_page")      ? 5 + (time_form(top) && !g_time24h_flag)
           : !tk_strcmp(name, "sleepshutdown_page") ? 2
                                                    : 0;
}

widget_t *field_widget(widget_t *top, int f) {
    static const char *const names[] = { "tselector_year", "tselector_month", "tselector_day",
                                         "tselector_hour", "tselector_min",   "btn_enter" };
    int n = fields(top);
    if (n == 6 && f == 5) return (void *)0; /* AM/PM */
    /* NOLINTNEXTLINE(clang-analyzer-security.ArrayBound): f is 0..n (field_at, time_rows) */
    return n ? widget_lookup(top, names[f == n ? 5 : n == 2 ? f + 3 : f], 1) : (void *)0;
}

/* The field the wheel edits. */
static int field_at(widget_t *top) {
    int n = fields(top), f = clamp_step(widget_get_prop_int(top, "_edit_field", 0), n, 0);
    widget_t *slide = n >= 5 && f < n ? widget_lookup(top, "slide_view", 1) : (void *)0;
    return slide ? field_on_page(f, widget_get_prop_int(slide, "value", 0) == 1) : f;
}

void field_set(widget_t *top, int f) {
    prop(top, "_edit_field", f);
    int n = fields(top);
    widget_t *slide = n >= 5 && f < n ? widget_lookup(top, "slide_view", 1) : (void *)0;
    if (slide) widget_set_prop_int(slide, "value", f >= 3);
    widget_invalidate_force(top, (void *)0);
}

/* The side keys move between the fields and OK, where there's one: Next on, Previous back, stopping
 * at the ends. */
int field_key(widget_t *top, unsigned key) {
    int n = fields(top);
    if (!n || (key != KEY_FWD_BTN && key != KEY_BACK_BTN)) return 0;
    /* a pending Centre would step (or press OK) again. ponytail: it's dropped, not run */
    stop_timer(&st.edit_press);
    field_set(top, clamp_step(field_at(top), n - time_form(top), key == KEY_FWD_BTN ? 1 : -1));
    return 1;
}

static int edit_single(const void *info) {
    st.edit_press = 0;
    widget_t *wm = window_manager(), *top = window_manager_get_top_window(wm);
    if (!usable() || window_manager_is_animating(wm) || pointer_down()) return 0;
    *(volatile unsigned char *)KEY_LOCKOUT = 0; /* stock's wheel lockout after the centre key */
    int n = fields(top), f = field_at(top);
    if (!n) {
        if (slider_page(top)) navigator_back();
    } else if (f < n - time_form(top))
        field_set(top, f + 1);
    else {
        widget_t *ok = field_widget(top, n);
        char click[0x30];
        if (ok) time_click(ok, pointer_event_init(click, EVT_CLICK, ok, 0, 0));
    }
    return 0;
}

int edit_key(widget_t *top, unsigned key) {
    int qs = top && !tk_strcmp(widget_get_prop_str(top, "name", ""), "statusbar_dialog");
    int n = fields(top);
    if (!qs && !n && !slider_page(top)) return 0;
    if (key == KEY_CENTER) {
        if (qs) return 0;
        int press = center_press(&st.edit_press, &st.edit_at, edit_single, 0);
        if (!press)
            press = center_press(&st.edit_press, &st.edit_at, edit_single,
                                 0); /* after an overdue one */
        if (press == 2) screen_off();
        return 1;
    }
    if (key != KEY_PREV && key != KEY_NEXT) return 0;
    /* sliding open or shut (quick_stuck's states, or its slide timer): the wheel waits for it */
    if (qs && ((unsigned)(I(g_dropdown_menu_state, 0) - 1) < 2 ||
               widget_get_prop_int(top, "timer_idex", -1) != -1))
        return 1;
    widget_t *wm = window_manager();
    if (window_manager_is_animating(wm) || pointer_down()) return 1;
    int dir = key == KEY_NEXT ? 1 : -1;
    if (qs) return tiles_key(top, key); /* the tiles' controls: the wheel always taken */
    if (!n) {
        widget_t *button = widget_lookup(top, dir > 0 ? "img_add" : "img_dec", 1);
        char click[0x30];
        if (button && widget_get_prop_bool(button, "enable", 1))
            stock_dispatch_trampoline(button, pointer_event_init(click, EVT_CLICK, button, 0, 0));
    } else {
        int f = field_at(top);
        widget_t *sel = field_widget(top, f);
        unsigned options = f < n && sel ? text_selector_count_options(sel) : 0;
        if (time_form(top))
            time_wheel(top, f, dir);
        else if (f == n)
            field_set(top, dir > 0 ? 0 : n - 1);
        else if (options && options <= 0x7fffffff) {
            int index = I(sel, SELECTOR_INDEX), next = clamp_step(index, (int)options - 1, dir);
            if (next != index) text_selector_set_selected_index(sel, (unsigned)next);
            field_set(top, f);
        }
    }
    return 1;
}

/* ringnav_paint, after the children: the field the wheel edits, framed in white; OK, when it is
 * next, an off-white card with its label dark. */
void edit_paint(widget_t *w, canvas_t *canvas) {
    widget_t *top = window_manager_get_top_window(window_manager());
    if (time_form(top)) return;
    int n = fields(top), f = n ? field_at(top) : 0;
    if (!w || !n || w != field_widget(top, f) || !P(canvas, CANVAS_LCD)) return;
    int ww = I(w, W_W), wh = I(w, W_H);
    if (ww < 5 || wh < 5) return;
    if (f == n) {
        unsigned fill = (unsigned)I(P(canvas, CANVAS_LCD), LCD_FILL_COLOR), k = 0;
        rect_t r = { 0, 0, ww, wh };
        const unsigned *text = widget_get_text(w);
        while (text && k < 16 && text[k]) ++k;
        fill_box(canvas, &r, RGBA(MINIMAL_FILL), SEL_RADIUS);
        draw_centred(canvas, text, k, &r, EDIT_OK_PX, RGBA(0x171717));
        canvas_set_fill_color(canvas, fill);
        return;
    }
    unsigned old = (unsigned)I(P(canvas, CANVAS_LCD), LCD_STROKE_COLOR);
    rect_t r = { 0, 0, ww, wh };
    frame_box(canvas, &r, 0xffffffff, SEL_RADIUS);
    canvas_set_stroke_color(canvas, old);
}
