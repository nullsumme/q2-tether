/* The volume panel: stock's volume dialog, drawn in Now Playing's column or on its own. */
#include "ui/core/navigation.h"

/* The dialog vol_paint last drew, its value and the redraw timer. */
static struct {
    widget_t *vol_dialog;
    int vol_drawn;
    unsigned vol_timer;
} vd __attribute__((section(".scratch")));

/* Max Volume's triangle, tip up at x, its six rows from y: the Max Volume page's (slider_paint) and
 * the limit's on the volume bar (limit_mark). */
void vol_mark(canvas_t *canvas, unsigned color, int x, int y) {
    for (int i = 0; i < 6; ++i) {
        int half = i ? i : 1;
        bar_rect(canvas, color, x - half, y + i, 2 * half, 1);
    }
}

/* Under a bar from x, w wide, from row y: the triangle where a fill of g_maxvolume (Max Volume, to
 * which the wheel and a headset's volume are held) ends. None at max:
 * none with no limit. */
void limit_mark(canvas_t *canvas, unsigned color, int x, int w, int y, int max) {
    if (g_maxvolume < max) vol_mark(canvas, color, x + w * g_maxvolume / max, y);
}

/* Every VOL_POLL_MS while the dialog vol_paint drew is still on top: a changed volume repaints it
 * whole. Stock's own invalidation of the hidden slider does not reliably reach the screen, so the
 * bar would stop following the wheel after a tick or two. */
static int vol_poll(const void *info) {
    widget_t *top = window_manager_get_top_window(window_manager());
    widget_t *vol = top && top == vd.vol_dialog ? widget_lookup(top, "slider_vol", 1) : (void *)0;
    if (!vol) {
        vd.vol_timer = 0;
        vd.vol_dialog = (void *)0;
        return 0; /* RET_OK: removed */
    }
    if (widget_get_prop_int(vol, "value", 0) != vd.vol_drawn)
        widget_invalidate_force(top, (void *)0);
    return 8; /* RET_REPEAT */
}

#define VOL_FLAT_X 28 /* the panel: its ring and corners clear the glass */
/* The volume, drawn by stock's dialog/volume_dialog itself: transparent and full-screen (its
 * dimming highlight removed at build time, tools/ipod.py), it opens on the wheel's volume and
 * sets its slider_vol. Over Now Playing a dial in the column beside the cover
 * (np_column_volume); over any other window (Quick Settings included) the toast's box, VOL_PANEL_Y
 * down and VOL_FLAT_X in, with a thin white bar between two white speakers. slider_vol and
 * label_vol are hidden, and slider_vol is moved onto the area drawn, so stock's partial repaints
 * land on it; vol_poll catches the changes those miss. */
void vol_paint(widget_t *top, canvas_t *canvas) {
    widget_t *wm = window_manager();
    void *lcd = P(canvas, CANVAS_LCD);
    if (!lcd || tk_strcmp(widget_get_prop_str(top, "name", ""), "volume_dialog")) return;
    unsigned n = widget_count_children(wm);
    widget_t *vol = widget_lookup(top, "slider_vol", 1),
             *label = widget_lookup(top, "label_vol", 1);
    if (n < 2 || !vol) return;
    int np = widget_get_child(wm, n - 2) == st.np_win && st.np_slider && st.np_elapsed;
    rect_t area =
        np ? np_column_dial(I(st.np_win, W_Y) - I(top, W_Y))
           : (rect_t){ VOL_FLAT_X, VOL_PANEL_Y, I(top, W_W) - 2 * VOL_FLAT_X, VOL_PANEL_H };
    if (I(vol, W_Y) != area.y) widget_move_resize(vol, area.x, area.y, area.w, area.h);
    widget_set_visible(vol, 0, 0);
    if (label) widget_set_visible(label, 0, 0);
    int max = widget_get_prop_int(vol, "max", 100), level = widget_get_prop_int(vol, "value", 0);
    vd.vol_dialog = top;
    vd.vol_drawn = level;
    if (!vd.vol_timer) vd.vol_timer = timer_add(vol_poll, (void *)0, VOL_POLL_MS);
    unsigned fill = (unsigned)I(lcd, LCD_FILL_COLOR);
    if (np) {
        np_column_volume(top, canvas, &area, level, max);
        canvas_set_fill_color(canvas, fill);
        return;
    }
    rect_t track = { area.x + 40, area.y + area.h / 2 - 2, area.w - 92, 4 }, on = track;
    on.w = max > 0 ? track.w * clamp_step(0, max, level) / max : 0;
    if (on.w && on.w < 4) on.w = 4; /* the least it shows is its own round ends */
    fill_box(canvas, &area, TOAST_RGBA, 12);
    round_fill(canvas, &track, 0x6b6b6b, 2);
    if (on.w) round_fill(canvas, &on, 0xffffff, 2);
    limit_mark(canvas, RGBA(0xffffff), track.x, track.w, track.y + track.h, max);
    paint_art(top, canvas, FLAT_ART "spk_quiet", area.x + 16, area.y + 17);
    paint_art(top, canvas, FLAT_ART "spk_loud", area.x + area.w - 38, area.y + 17);
    canvas_set_fill_color(canvas, fill);
}
