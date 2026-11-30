/* The status bar, its battery, and the theme's fonts and faces, split out of navigation.c
 * (src/ui/core/navigation.h).
 *
 * Contents, in file order; each section starts under its banner, a box of asterisks:
 * - Status bar and battery
 * - Fonts and faces
 */
#include "ui/core/navigation.h"

/***************************************************************************************************
 * Status bar and battery
 **************************************************************************************************/

/* systembar_showface sets img_bt's image each second: a codec badge (BT_CODECS) while stock shows
 * the codec, else bar_bt or BT_GLYPH. A new badge shows CODEC_MS, then codec_fade fades it out and
 * BT_GLYPH in, and bar_sync keeps putting BT_GLYPH back over stock's badge before img_bt paints. */
static const char *const codecs[] = BT_CODECS;
static const int codec_reach[] = BT_CODEC_REACH;
_Static_assert(sizeof codecs / sizeof *codecs == sizeof codec_reach / sizeof *codec_reach,
               "one reach per codec");

static int codec_fade(const void *info) {
    int n = ++st.codec_step, d = CODEC_STEPS - n;
    if (n == 1)
        st.codec_timer = timer_add(codec_fade, (void *)0, CODEC_STEP_MS); /* this one ends */
    if (n == CODEC_STEPS) image_base_set_image(st.bar_bt, BT_GLYPH);
    widget_set_opacity(st.bar_bt, 255u * (unsigned)(d < 0 ? -d : d) / CODEC_STEPS);
    if (n < 2 * CODEC_STEPS) return n == 1 ? 0 : 8; /* RET_REPEAT */
    st.codec_timer = 0;
    return 0;
}

/* The percentage's width at BATT_PX: digits are tabular; BATT_PCT_W until the first paint measures.
 */
static int pct_width(unsigned level) {
    if (!st.pct_digit) return BATT_PCT_W;
    return (level >= 100 ? 3 : level >= 10 ? 2 : 1) * st.pct_digit + st.pct_sign;
}

/* What the player reports: 2 playing, 3 paused. */
int bar_status(void) { return mclGetPlayStatus(); }
/* img_state follows the player, and label_idle shows when neither it nor label_eq does. Returns
 * whether a state image changed. */
static int bar_state_sync(widget_t *bar) {
    int changed = 0;
    if (!st.bar_bt && bar) {
        st.bar_bt = widget_lookup(bar, "img_bt", 1);
        st.bar_wifi = widget_lookup(bar, "img_wifi", 1);
        st.bar_pct = widget_lookup(bar, "label_battery", 1);
        st.bar_slot = widget_lookup(bar, "view_battery", 1);
        st.bar_icon = widget_lookup(bar, "img_battery", 1);
        st.bar_idle = widget_lookup(bar, "label_idle", 1);
        st.bar_state = widget_lookup(bar, "img_state", 1);
        st.bar_eq = widget_lookup(bar, "label_eq", 1);
        st.bar_crown = widget_lookup(bar, "view_sync", 1);
    }
    int on = 0;
    if (st.bar_state) {
        int status = bar_status();
        on = status == 2 || status == 3;
        if (on != !!widget_get_visible(st.bar_state)) {
            widget_set_visible(st.bar_state, on, 0);
            changed = 1;
        }
        if (on) {
            const char *icon = status == 2 ? "bar_play" : "bar_pause";
            if (tk_strcmp(widget_get_prop_str(st.bar_state, "image", ""), icon)) {
                image_base_set_image(st.bar_state, icon);
                changed = 1;
            }
        }
    }
    if (st.bar_idle) widget_set_visible(st.bar_idle, 0, 0); /* the idle wordmark: none */
    return changed;
}

/* An invalidate made while another window paints is dropped with that frame's dirty rects, and
 * img_state keeps its dirty flag, so stock's own invalidates skip it until something else repaints
 * the bar: Now Playing, painting every 250 ms, sees a Play/Pause first and left a stale icon
 * (#116). Repaint the bar once, after the frame. */
int bar_repaint(const void *info) {
    st.bar_timer = 0;
    widget_invalidate_force(*(void *const *)system_bar, (void *)0);
    return 0;
}

/* The status bar's codec badge, then the battery (docs/ipod.md#status-bar-and-clock):
 * view_battery paints the charge-level icon and the percentage beside it, sized to its ink so every
 * gap is STATUS_GAP, and the icon wherever the group's ink would reach more than BATT_ROOM (a wide
 * badge while it shows). widget_set_visible does nothing for an unchanged state and relayouts the
 * view for a new one. */
/* w at x 16, 343 wide, y on the screen, unless it's there. */
void bar_place(widget_t *w, int y, int h) {
    int x = 16, ww = 343;
    void *p = P(w, W_PARENT);
    x -= I(p, W_X), y -= I(p, W_Y);
    if (I(w, W_X) != x || I(w, W_Y) != y || I(w, W_W) != ww || I(w, W_H) != h)
        widget_move_resize(w, x, y, ww, h);
}
/* The battery view_battery shows: the level from label_battery's "88%" (stock zeroes
 * progress_battery while charging), then charging (the bar's icon) and low (bar_lowcharge, or under
 * 15% on a cable that charges nothing), as stock picks the icon. Reads stock's widgets, no I/O. */
static unsigned battery_now(void) {
    const char *icon = widget_get_prop_str(st.bar_icon, "image", "");
    const unsigned *t = widget_get_text(st.bar_pct);
    /* Charging, as the bar says it: stock's icon is bar_charge whenever a cable is in, the charge
     * enable held off or not (usb_charge.c's guard, Charge Limit), so a held one is not charging.
     */
    const char *bicon = st.bar_icon ? widget_get_prop_str(st.bar_icon, "image", "") : "";
    int level = 0, charging = bicon && !tk_strcmp(bicon, "bar_charge") && !usb_charge_held();
    while (t && *t >= '0' && *t <= '9') level = level * 10 + (int)(*t++ - '0');
    int held = !charging && icon && !tk_strcmp(icon, "bar_charge");
    return (unsigned)(level > 100 ? 100 : level) << 3 | (unsigned)charging << 1 |
           (unsigned)((icon && !tk_strcmp(icon, "bar_lowcharge")) || (held && level < 15));
}
/* That key now, for a screen that repaints itself when it changes (the lock screen's tick). */
unsigned bar_battery_key(void) { return st.bar_icon && st.bar_pct ? battery_now() : 0; }
void bar_sync(widget_t *bar) {
    if (bar_state_sync(bar) && !st.bar_timer) st.bar_timer = timer_add(bar_repaint, (void *)0, 0);
    if (!st.bar_bt || !st.bar_wifi || !st.bar_pct || !st.bar_slot || !st.bar_icon) return;
    int shown = widget_get_visible(st.bar_bt), c = 0;
    const char *image = shown ? widget_get_prop_str(st.bar_bt, "image", "") : "";
    for (int i = 0; image && i < (int)(sizeof codecs / sizeof *codecs); ++i)
        if (!tk_strcmp(image, codecs[i])) c = i + 1;
    /* A new badge starts over; BT_GLYPH with a badge is the faded badge itself. */
    if (c != st.codec && (c || !image || tk_strcmp(image, BT_GLYPH))) {
        stop_timer(&st.codec_timer);
        st.codec = c;
        st.codec_step = 0;
        widget_set_opacity(st.bar_bt, 255);
        if (c) st.codec_timer = timer_add(codec_fade, (void *)0, CODEC_MS);
    } else if (c && st.codec_step >= CODEC_STEPS)
        image_base_set_image(st.bar_bt, BT_GLYPH);
    accent(); /* reads the settings */
    /* Now Playing's row on Home, as a song loads or the last goes */
    coverflow_home_sync();
    /* The icons on the row layout's y 0. A relayout puts them back there; this pass corrects them
     * before the frame draws them. */
    if (I(st.bar_bt, W_Y) != 0)
        widget_move_resize(st.bar_bt, I(st.bar_bt, W_X), 0, I(st.bar_bt, W_W), I(st.bar_bt, W_H));
    if (I(st.bar_wifi, W_Y) != 0)
        widget_move_resize(st.bar_wifi, I(st.bar_wifi, W_X), 0, I(st.bar_wifi, W_W),
                           I(st.bar_wifi, W_H));
    int body = geom_val(V_BATT_W);
    /* the widest the face draws it. The crown's gaps are its own, and Bluetooth is off its row
     * there. */
    int full = pct_width(100), mode = 2, others = 0,
        gap = st.bar_crown ? STATUS_CROWN_GAP : STATUS_GAP;
    if (widget_get_visible(st.bar_wifi)) others += I(st.bar_wifi, W_W) + gap;
    if (shown && P(st.bar_bt, W_PARENT) == P(st.bar_slot, W_PARENT))
        others +=
            gap + (st.codec && st.codec_step < CODEC_STEPS ? codec_reach[st.codec - 1] : BT_REACH);
    /* the group's reach with the number (Icon + Percent) and the icon alone: past the room the
     * number drops */
    if (others + body + BATT_NUB_W + BATT_GAP + full > BATT_ROOM) mode = 0;
    int used = others + body + BATT_NUB_W + (mode ? BATT_GAP + full : 0);
    /* Show Sample Rate's text: after the play state and EQ on the left, up to the widest clock
     * (RATE_CLOCK_LEFT) */
    bar_crown_sync(); /* the crown's sync mark, which has no rate beside it */
    if (st.bar_crown)
        bar_rate_sync(1, 0, 0);
    else if (st.bar_state) {
        /* the bar's x past whatever the left shows: the play state and EQ in the row, or, with
         * neither (stock's AirPlay receiver, USB DAC mode), the Q2 mark, which sits on the bar
         * itself */
        widget_t *l = P(st.bar_state, W_PARENT), *const lefts[] = { st.bar_state, st.bar_eq };
        int end = 0;
        for (unsigned k = 0; k < sizeof lefts / sizeof *lefts; ++k)
            if (lefts[k] && P(lefts[k], W_PARENT) == l && widget_get_visible(lefts[k]) &&
                I(l, W_X) + I(lefts[k], W_X) + I(lefts[k], W_W) > end)
                end = I(l, W_X) + I(lefts[k], W_X) + I(lefts[k], W_W);
        if (!end && st.bar_idle && widget_get_visible(st.bar_idle))
            end = I(st.bar_idle, W_X) + I(st.bar_idle, W_W);
        int x = end ? end + STATUS_GAP : I(l, W_X) + I(st.bar_state, W_X);
        bar_rate_sync(1, x, RATE_CLOCK_LEFT - x);
    } else
        bar_rate_sync(0,
                      I(P(st.bar_slot, W_PARENT), W_X) + I(st.bar_slot, W_X) + I(st.bar_slot, W_W) -
                          used - STATUS_GAP,
                      BATT_ROOM - used - STATUS_GAP);
    widget_set_visible(st.bar_icon, 0, 0);
    widget_set_visible(st.bar_pct, 0, 0);
    widget_set_visible(st.bar_slot, 1, 0);

    unsigned key = battery_now();
    int pct = pct_width(key >> 3);
    int width = body + BATT_NUB_W + (mode ? BATT_GAP + pct : 0);
    int resized = I(st.bar_slot, W_W) != width;
    /* the row's height, which the icons centre on */
    widget_resize(st.bar_slot, width, I(P(st.bar_slot, W_PARENT), W_H));
    /* Resize only relayouts the slot's own children; the right-aligned row must
     * position it again even when Icon + Percent -> Icon keeps it visible. */
    if (resized) widget_layout_children(P(st.bar_slot, W_PARENT));
    if (key == st.batt_key && mode == st.batt_mode && !resized) return;
    st.batt_mode = mode;
    st.batt_key = key;
    /* bar_sync runs mid-paint: an invalidate now is lost, and this frame painted the slot only
     * where stock dirtied the bar (label_battery's new digit), so charging's colour reached one
     * digit until a wake. The whole bar again after this frame. */
    if (!st.bar_timer) st.bar_timer = timer_add(bar_repaint, (void *)0, 0);
}

/* systembar_showface, each second: stock hides img_state whenever its own player is stopped, so
 * with another source playing it went off here and back on at the next paint, two relayouts a
 * second and a frame with EQ drawn in the play icon's place. Correct it before paint,
 * dark or not, so a wake never shows stock's hidden icon; the badge waits for paint. Stock writes
 * the battery into label_battery and img_battery, which bar_sync hides, so their writes repaint
 * nothing and a new level showed only when something else painted the bar: a new level or charge
 * repaints the bar here, outside a paint, while lit (a wake paints it all). */
int ringnav_showface(widget_t *bar) {
    int result = stock_showface_trampoline(bar);
    bar_state_sync(bar); /* no I/O, and a relayout waits for a paint */
    if (st.bar_pct && st.bar_icon && g_backlight_status) {
        unsigned key = battery_now();
        if (key != st.batt_key) {
            st.batt_key = key; /* what this repaint shows: bar_sync has nothing more to repaint */
            widget_invalidate_force(bar, (void *)0);
        }
    }
    /* a new rate repaints the bar now, not at the clock's next minute on a still page */
    if (g_backlight_status && bar_rate_stale()) widget_invalidate_force(bar, (void *)0);
    return result;
}

void bar_rect(canvas_t *canvas, unsigned color, int x, int y, int w, int h) {
    canvas_set_fill_color(canvas, color);
    canvas_fill_rect(canvas, x, y, w, h);
}
/* A battery body bh rows high: its top in the slot w, which is its row's height
 * (bar_sync), centred on it as the icons beside it are. Beside the percentage it rises
 * BATT_PCT_DY, to the digits' ink. */
static int batt_top(widget_t *w, int bh) {
    return (I(w, W_H) + 1 - bh) / 2 - BATT_PCT_DY * (st.batt_mode == 2);
}
/* Mode 0 is the charge-level icon alone, mode 2 puts the percentage beside it: before it under
 * bar.battery.lead. Restore canvas state. */
void paint_battery(widget_t *w, canvas_t *canvas) {
    void *lcd = P(canvas, CANVAS_LCD);
    if (!lcd) return;
    const theme_t *T = theme();
    int px = T->batt_px ? T->batt_px : BATT_PX;
    unsigned fill = (unsigned)I(lcd, LCD_FILL_COLOR);
    unsigned key = st.batt_key, level = key >> 3, s[4], n = put_num(s, level);
    s[n++] = '%';
    unsigned color = RGBA(key & 2 ? BATT_CHARGE_RGB : key & 1 ? BATT_LOW_RGB : 0xffffff);
    if (!st.pct_digit) {
        unsigned c = '0';
        canvas_set_font(canvas, 0, px); /* draw_centred's face */
        st.pct_digit = (int)(canvas_measure_text(canvas, &c, 1) + 0.5f);
        c = '%';
        st.pct_sign = (int)(canvas_measure_text(canvas, &c, 1) + 0.5f);
        /* bar_sync fitted the mode to BATT_PCT_W: again, with these */
        if (!st.bar_timer) st.bar_timer = timer_add(bar_repaint, (void *)0, 0);
    }
    const int bw = geom_val(V_BATT_W), bh = geom_val(V_BATT_H), nh = BATT_NUB_H,
              y = batt_top(w, bh);
    canvas_set_fill_color(canvas, color);
    /* bar.battery.lead: Icon + Percent's number first, the icon at the slot's right */
    int lead = st.batt_mode == 2 && T->batt_lead, x0 = lead ? I(w, W_W) - bw - BATT_NUB_W : 0;
    canvas_fill_rect(canvas, x0 + 1, y, bw - 2, 1);
    canvas_fill_rect(canvas, x0 + 1, y + bh - 1, bw - 2, 1);
    canvas_fill_rect(canvas, x0, y + 1, 1, bh - 2);
    canvas_fill_rect(canvas, x0 + bw - 1, y + 1, 1, bh - 2);
    canvas_fill_rect(canvas, x0 + bw, y + (bh - nh) / 2, BATT_NUB_W, nh);
    canvas_fill_rect(canvas, x0 + 2, y + 2, (bw - 4) * (key & 2 ? 100 : level) / 100, bh - 4);
    if (st.batt_mode == 2) {
        int x = lead ? 0 : bw + BATT_NUB_W + BATT_GAP;
        rect_t r = { x, 0, lead ? x0 - BATT_GAP : I(w, W_W) - x, I(w, W_H) };
        draw_centred(canvas, s, n, &r, (unsigned)px, color);
    }
    canvas_set_fill_color(canvas, fill);
}

/***************************************************************************************************
 * Fonts and faces
 **************************************************************************************************/

/* Seconds as stock writes label_playtime, after a minus when negative is 1. */
void clock_text(widget_t *label, int negative, int t) {
    char s[16] = "-";
    toolsTimeItoa(s + negative, t);
    widget_set_text_utf8(label, s);
}

/* A label's face in every state the labels style: the face, and px when it is not 0. */
void face_states(widget_t *w, const char *face, int px) {
    static const char *const names[] = { "style:normal:font_name", "style:focused:font_name",
                                         "style:disable:font_name" },
                             *const sizes[] = { "style:normal:font_size", "style:focused:font_size",
                                                "style:disable:font_size" };
    for (unsigned i = 0; i < sizeof names / sizeof *names; ++i) {
        widget_set_prop_str(w, names[i], face);
        if (px) widget_set_prop_int(w, sizes[i], px);
    }
}
/* The theme's px for role on w (theme_t.font_px), in the system font, written in every state the
 * labels style, only when the answer (px << 2) differs from was; returns it. A code-built row
 * passes FONT_ROW: the answer lives in its own "_font" prop with the role above it (row_faces reads
 * it), and a role the theme leaves to the style writes nothing. */
int theme_font(widget_t *w, int role, int was) {
    int px = theme()->font_px[role], row = was == FONT_ROW;
    if (row) {
        if (!px) return 0;
        was = widget_get_prop_int(w, "_font", -1);
    }
    int answer = px << 2, kept = row ? answer | role << 16 : answer;
    if (!w || kept == was) return answer;
    face_states(w, "default", px);
    if (row) widget_set_prop_int(w, "_font", kept);
    return answer;
}

/* Each label under w that theme_font gave a face finds it again for its text, in its own role. */
static void row_faces(widget_t *w) {
    int kept = widget_get_prop_int(w, "_font", -1);
    if (kept >= 0) theme_font(w, kept >> 16, FONT_ROW);
    for (unsigned i = 0, n = widget_count_children(w); i < n; ++i)
        row_faces(widget_get_child(w, i));
}

/* A virtual table's bind of a pooled row (table_client's load loop, TABLE_LOAD_CALL): stock's
 * on_load_data writes the row's text with no relayout, so the faces its layout picked would stay
 * with the last text: a CJK name in a face which has none of it drew blank (#217). */
int ringnav_table_load(void *ctx, unsigned index, widget_t *row) {
    int ret = ((int (*)(void *, unsigned, widget_t *))P(P(row, W_PARENT), TABLE_LOAD_DATA))(
        ctx, index, row);
    row_faces(row);
    return ret;
}
