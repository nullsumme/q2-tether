/* Now Playing's bar: its count and times, the bar's clock making way, the progress bar and its
 * fill. */
#include "ui/core/navigation.h"

/* A format theme's tag after the count: the file's type and the rate the Q2 sends ("FLAC 96k"), as
 * far as it knows them; nothing when it knows neither. */
static void np_format(void *r, char *to, int size) {
    const char *path = P(r, REC_PATH), *dot = (void *)0; /* now_tag maps only the tags */
    for (const char *p = path; p && *p; ++p) dot = *p == '.' ? p : *p == '/' ? (void *)0 : dot;
    char ext[8] = "", rate[16] = "";
    for (unsigned i = 0; dot && dot[i + 1] && i < sizeof ext - 1; ++i)
        ext[i] = dot[i + 1] >= 'a' && dot[i + 1] <= 'z' ? (char)(dot[i + 1] - 32) : dot[i + 1];
    sr_now(1, rate, sizeof rate);
    *to = 0;
    if (*ext || *rate) tk_snprintf(to, size, "%s%s%s", ext, *ext && *rate ? " " : "", rate);
}
/* The tag np_column paints in a chip after the count, which then has none */
static char chip[32] __attribute__((section(".scratch")));
const char *np_chip(void) { return chip; }

/* A ground theme's Now Playing (playing.art.ground): the page's ground in the cover's colour, taken
 * as the lock screen's (lock_glance.c cover_ground): under white text the average darkened. Taken
 * again with each cover np_art_load loads; no cover, black. The decoded cover is let go after.
 * np_paper keeps it for the cover's rounded corners (navigation.c paint_cover). */
unsigned np_paper __attribute__((section(".scratch")));
void np_ground(const char *file) {
    static const unsigned char at[4][4] = BITMAP_RGBA_AT;
    if (!theme()->np_ground || !st.np_win || !st.np_cover) return;
    unsigned ground = 0, bitmap[64]; /* bitmap_t: w @0, h @4, format @14 */
    memset(bitmap, 0, sizeof bitmap);
    if (file && *file && !widget_load_image(st.np_cover, file, bitmap)) {
        unsigned w = bitmap[0], h = bitmap[1], format = ((unsigned short *)bitmap)[7] - 1u;
        const unsigned char *data = format < 4 && w && h && w <= 4096 && h <= 4096
                                        ? bitmap_lock_buffer_for_read(bitmap)
                                        : 0;
        if (data) {
            ground = cover_ground(data, at[format], w, h, bitmap_get_line_length(bitmap));
            bitmap_unlock_buffer(bitmap);
        }
        widget_unload_image(st.np_cover, bitmap);
    }
    np_paper = ground;
    widget_set_prop_int(st.np_win, "style:normal:bg_color", (int)RGBA(ground));
    widget_invalidate_force(st.np_win, (void *)0);
}
/* Now Playing's "3 of 12", album and remaining time (slider max less value, stock's seconds, so a
 * drag or scrub previews it). Labels are written only when their source changes; 1 when the
 * remaining time was. */
int np_sync(widget_t *top) {
    if (!top || top != st.np_win) return 0;
    st.np_bold = theme_font(st.np_title, ROLE_NP, st.np_bold); /* the title, as it changes */
    np_column_poll();
    unsigned at, n;
    void *r = queue_now(&at, &n);
    const char *album = now_tag(r, REC_ALBUM);
    char s[64] = "", tag[32] = "";
    if (r && theme()->np_format) np_format(r, tag, sizeof tag);
    unsigned pos[2] = { at, n };
    unsigned h =
        hash_bytes(fnv(fnv(FNV_SEED, (const unsigned char *)album), (const unsigned char *)tag),
                   (const unsigned char *)pos, sizeof pos);
    if (h != st.np_hash) {
        st.np_hash = h;
        int column = np_column();
        if (r) {
            int k = tk_snprintf(s, sizeof s, tr("%d of %d"), at + 1, n);
            if (k > 0 && k < (int)sizeof s && *tag && !column)
                tk_snprintf(s + k, (int)sizeof s - k, "  \xc2\xb7  %s", tag);
        }
        tk_snprintf(chip, sizeof chip, "%s", column ? tag : "");
        widget_set_text_utf8(st.np_pos, s);
        widget_set_text_utf8(st.np_album, album ? album : "");
    }
    int max = widget_get_prop_int(st.np_slider, "max", 0),
        left = max - widget_get_prop_int(st.np_slider, "value", 0);
    if (left < 0) left = 0;
    if (left == st.np_left) return 0;
    st.np_left = left;
    if (np_column()) { /* the design's minus sign */
        char t[16] = "\xe2\x88\x92";
        toolsTimeItoa(t + 3, left);
        widget_set_text_utf8(st.np_remain, t);
    } else
        clock_text(st.np_remain, 1, left);
    return 1;
}

/* The page in front: top, or under a pop-up the window it is over, read from the window manager's
 * stack, so a page that went from under a pop-up (the lock screen, opened over Search and closed)
 * is not still the one in front. The scan's dialog counts: it names the bar it covers. */
static widget_t *page_of(widget_t *top) {
    widget_t *wm = window_manager();
    unsigned i = widget_count_children(wm);
    while (top && top != st.msg_win && tk_strcmp(widget_get_type(top), "window"))
        top = i ? widget_get_child(wm, --i) : (void *)0;
    return top;
}

/* The bar's clock (Time in Title), but none over USB mode's page, Set Time's and the scan's dialog:
 * their titles take its room. This runs in a paint, which drops the label's invalidate, so
 * bar_repaint follows; the clock waits for its timer. */
void bar_title(widget_t *bar, widget_t *top) {
    static const unsigned none = 0;
    widget_t *page = page_of(top);
    static int bare; /* a page with no clock in front (above); the last one's with none found */
    if (page)
        bare = !tk_strcmp(widget_get_prop_str(page, "name", ""), "usbmode_page") ||
               time_form(page) || page == st.msg_win;
    if (!st.bar_titled && !bare) return; /* the clock, every paint */
    if (!top || (top != st.msg_win && tk_strcmp(widget_get_type(top), "window"))) return;
    widget_t *label = widget_lookup(bar, "label_clock", 1);
    if (!label) return;
    if (!bare) {
        st.bar_titled = 0;
        st.clock_key = 0; /* clock_show writes it again */
        rearm(&st.clock_timer, clock_due, 0);
        return;
    }
    int changed = !st.bar_titled || *(widget_get_text(label) ?: &none);
    if (changed) widget_set_text(label, &none);
    st.bar_titled = 1;
    if (changed && !st.bar_timer) st.bar_timer = timer_add(bar_repaint, (void *)0, 0);
}

/* No knob in any state on a plain slider (tools/ipod.py plain_slider): Now Playing's, Quick
 * Settings' brightness and the settings slider pages'. The asset's style name has no theme entry,
 * and stock then reads what the inline style leaves out from its default slider style (0x6b48cc),
 * whose icon is the knob: rounded_n, rounded_o focused or over, rounded_p pressed. With one, stock
 * draws it, sizes the dragger to it and fills and seeks short of the ends by half of it. An icon
 * that's no string reads as none (value_str). An empty one in the asset would too, as on stock's
 * own brightness bar, but stock then looks the image up at every paint. */
void slider_knobless(widget_t *slider) {
    static const char *const knob[] = { "style:normal:icon", "style:pressed:icon",
                                        "style:over:icon", "style:focused:icon",
                                        "style:disable:icon" };
    for (unsigned i = 0; i < sizeof knob / sizeof *knob; ++i)
        widget_set_prop_int(slider, knob[i], 0);
}

/* Scrub (docs/internals.md#scrub-ipod) follows stock's own key seek (0x53e000): the page's 250 ms
 * timer stops, the slider and label_playtime preview the target, player_seek_time commits it once
 * on exit in track seconds (it adds a CUE track's start), and the timer restarts. */
/* color fills the progress bar in every state a touch passes through. */
void slider_fill(widget_t *slider, unsigned color) {
    static const char *const fill[] = { "style:normal:fg_color", "style:pressed:fg_color",
                                        "style:over:fg_color", "style:focused:fg_color" };
    for (unsigned i = 0; i < sizeof fill / sizeof *fill; ++i)
        widget_set_prop_int(slider, fill[i], (int)color);
    slider_knobless(slider);
}
void np_fill(int scrub) {
    if (!st.np_slider) return;
    /* Tether's is white: the accent marks what is on (np_column) */
    slider_fill(st.np_slider, scrub || np_column() ? 0xffffffff : RGBA(accent_tone(TONE_LIGHT)));
    /* the scrub thickens the line */
    const theme_t *T = theme();
    if (T->np_scrub != T->np_bar)
        widget_set_prop_int(st.np_slider, "bar_size", scrub ? T->np_scrub : T->np_bar);
    widget_invalidate_force(st.np_slider, (void *)0);
}

/* The theme's progress bar over the asset's (a square 4px line): its np_bar, a capsule; stock's
 * play-state glyph and the album hidden. */
void np_theme(void) {
    static const char *const radius[] = { "style:normal:round_radius", "style:pressed:round_radius",
                                          "style:over:round_radius", "style:disable:round_radius",
                                          "style:focused:round_radius" };
    widget_t *glyph = st.np_win ? widget_lookup(st.np_win, "img_playstate", 1) : (void *)0;
    const theme_t *T = theme();
    int h = T->np_bar;
    for (unsigned i = 0; st.np_slider && i < sizeof radius / sizeof *radius; ++i)
        widget_set_prop_int(st.np_slider, radius[i], h / 2);
    if (st.np_slider) widget_set_prop_int(st.np_slider, "bar_size", h);
    if (glyph) widget_set_opacity(glyph, 0);
    if (st.np_album) widget_set_opacity(st.np_album, 0);
    np_marks_page(st.np_win); /* the flat look's marks, as the page opens */
}
