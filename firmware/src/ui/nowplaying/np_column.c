/* Tether's Now Playing (playing.column.flat; tools/ipod.py playing_flat lays the page out): beside
 * the cover a column painted on its page (view_album) over the labels stock writes, which stay
 * unseen: "3 of 12" and the format in a chip (np_sync's), the title on up to two lines, the artist
 * and the album in spaced capitals under it as it wraps. Under the bar and its times, Up next is a
 * pill on the window's ground (np_sync writes its unseen label), and "Paused" sits between the
 * times while paused. The heart, shuffle and repeat are drawn for np_marks, and the volume's dial
 * in the column's place for vol_paint. Colours are final: white (Light Mode's ink) at the design's
 * shares over the cover's ground (np_paper). */
#include "ui/core/navigation.h"

#define COUNT_PX 12 /* "3 of 12", then the chip CHIP_GAP after it */
#define CHIP_GAP 6
#define CHIP_PAD 5 /* the chip's text CHIP_PX bold, CHIP_PAD in from its ring, CHIP_R round */
#define CHIP_PX 10
#define CHIP_R 4
#define TITLE_PX 18 /* the title, bold, a line of TITLE_LH, two at most */
#define TITLE_LH 22
#define BY_GAP 6 /* the artist BY_GAP under the title, BY_PX in a line of BY_LH */
#define BY_PX 15
#define BY_LH 18
#define ALBUM_GAP 5 /* the album ALBUM_GAP under it, ALBUM_PX capitals CAPS_TRACK apart */
#define ALBUM_PX 12
#define ALBUM_LH 14
#define CAPS_TRACK 1
#define MARK 22 /* the marks (tools/art.py NP_LINE), MARK_GAP apart */
#define MARK_GAP 14
#define CARD_W 287 /* the Up next pill's widest, centred on the window, CARD_R round, its text */
#define CARD_X ((375 - CARD_W) / 2) /* CARD_PAD in; it takes its content's width */
#define CARD_Y 240
#define CARD_H 36
#define CARD_R 18
#define CARD_PAD 16
#define CARD_PX 13
#define CARD_GAP 8
#define CARD_CHEVRON 7 /* list_into's flat `>` (list_head.c flat_chevron), centred in its image */
/* The volume's dial in the column's place on the window (tools/ipod.py NP_FLAT_*): from DIAL_X to
 * the edge and DIAL_Y down DIAL_H, the ground; centred at DIAL_CX, DIAL_CY a 270 degree arc of
 * radius DIAL_R, DIAL_W wide with round ends, from DIAL_FROM (of 1024 a turn, 0 at 3 o'clock,
 * clockwise), the track white at 20% and the level in the accent; the number (DIAL_PX bold) centred
 * in it, the speaker (DIAL_SPK, tools/art.py np_vol) DIAL_SPK_Y above the middle */
#define DIAL_X 204
#define DIAL_Y 10
#define DIAL_H 194
#define DIAL_CX 283.5f /* the column's middle: (214 + 375 - 22) / 2 */
#define DIAL_CY 99
#define DIAL_R 57
#define DIAL_W 6
#define DIAL_FROM 384 /* 135 degrees */
#define DIAL_SPAN 768 /* 270 */
#define DIAL_PX 34
#define DIAL_NUM_H 40 /* the number's line, 10 above the middle */
#define DIAL_SPK 20
#define DIAL_SPK_Y 32

/* shares of 255 of the ink over the ground */
enum { A_COUNT = 158, A_RING = 89, A_BY = 209, A_ALBUM = 148, A_CARD = 20, A_TRACK = 51 };

int np_column(void) { return theme()->np_column && np_layout() == NP_IPOD; }

static unsigned ink(void) { return ipod_light() ? 0x1c1c1e : 0xffffff; }
static unsigned t1(void) { return 0xff000000u | (ipod_light() ? 0x1c1c1e : 0xf5f5f7); }
/* the ink at a share over the ground, opaque, 0xAARRGGBB */
static unsigned over(int a) { return 0xff000000u | mix(np_paper, ink(), a, 255); }

/* text (s, n of it) in face at px, its line box from x at y, h high, at most w wide, cut with an
 * ellipsis; returns its width. */
static int col_text(canvas_t *canvas, const char *face, unsigned *s, unsigned n, int x, int y,
                    int w, int h, unsigned px, unsigned argb) {
    if (!n || w <= 0) return 0;
    canvas_set_font(canvas, face, px);
    while (n > 1 && canvas_measure_text(canvas, s, n) > w) s[--n - 1] = 0x2026;
    s[n] = 0;
    int tw = (int)(canvas_measure_text(canvas, s, n) + 1.5f);
    int r[4] = { x, y, tw, h }; /* rect_t */
    final_text(canvas, face, s, r, px, argb);
    return tw;
}

/* A label's wide text into s (room of it), its length */
static unsigned text_of(widget_t *label, unsigned *s, unsigned room) {
    const unsigned *t = label ? widget_get_text(label) : (void *)0;
    unsigned n = 0;
    while (t && t[n] && n < room - 1) s[n] = t[n], ++n;
    s[n] = 0;
    return n;
}

/* The album: capitals CAPS_TRACK apart, cut with an ellipsis; right-to-left text (joined
 * letters) whole, as Minimal's (navigation.c draw_spaced). */
static void caps(canvas_t *canvas, unsigned *s, unsigned n, int x, int y, int w, unsigned argb) {
    if (!n) return;
    for (unsigned i = 0; i < n; ++i) s[i] = script_upper(s[i]);
    canvas_set_font(canvas, (const char *)0, ALBUM_PX);
    if (bidi_rtl(s, n)) {
        col_text(canvas, (const char *)0, s, n, x, y, w, ALBUM_LH, ALBUM_PX, argb);
        return;
    }
    unsigned one[2] = { 0x2026, 0 };
    int total = -CAPS_TRACK, ew = (int)(canvas_measure_text(canvas, one, 1) + .5f), at = 0;
    for (unsigned i = 0; i < n; ++i)
        total += (int)(canvas_measure_text(canvas, s + i, 1) + .5f) + CAPS_TRACK;
    int room = total <= w ? w : w - ew;
    for (unsigned i = 0; i < n; ++i) {
        one[0] = s[i];
        int cw = (int)(canvas_measure_text(canvas, one, 1) + .5f),
            r[4] = { x + at, y, cw, ALBUM_LH };
        if (at + cw > room) break;
        final_text(canvas, (const char *)0, one, r, ALBUM_PX, argb);
        at += cw + CAPS_TRACK;
    }
    if (total > w) {
        one[0] = 0x2026;
        int r[4] = { x + at, y, ew, ALBUM_LH };
        final_text(canvas, (const char *)0, one, r, ALBUM_PX, argb);
    }
}

/* The column's texts as last painted, and the timer that paints it whole once one changed: a
 * label's own repaint covers its box, not the lines under a title that wraps anew. */
static struct {
    unsigned key, timer, row_timer;
    int paused;
} nc __attribute__((section(".scratch")));
static int col_due(const void *info) {
    nc.timer = 0;
    if (st.np_title && np_column()) widget_invalidate_force(P(st.np_title, W_PARENT), (void *)0);
    return 0;
}

/* The count and its chip in the count's box p */
static void count_line(canvas_t *canvas, widget_t *p) {
    unsigned s[64], n = text_of(p, s, 64);
    int x = I(p, W_X), y = I(p, W_Y), w = I(p, W_W), h = I(p, W_H);
    int tw = col_text(canvas, (const char *)0, s, n, x, y, w, h, COUNT_PX, over(A_COUNT));
    const char *tag = np_chip();
    int cx = x + (tw ? tw + CHIP_GAP : 0), room = x + w - cx - 2 * CHIP_PAD;
    if (!*tag || room < CHIP_PX) return;
    n = wide_text(s, 64, tag);
    canvas_set_font(canvas, "bold", CHIP_PX);
    while (n > 1 && canvas_measure_text(canvas, s, n) > room) s[--n - 1] = 0x2026;
    s[n] = 0;
    int cw = (int)(canvas_measure_text(canvas, s, n) + 1.5f);
    rect_t chip = { cx, y, cw + 2 * CHIP_PAD, h };
    round_ring(canvas, &chip, CHIP_R, over(A_RING));
    int r[4] = { cx + CHIP_PAD, y, cw, h };
    final_text(canvas, "bold", s, r, CHIP_PX, t1());
}

/* The column, from its page's ground: the labels' boxes say where (tools/ipod.py playing_flat) */
static void column_paint(canvas_t *canvas) {
    widget_t *by = widget_lookup(P(st.np_title, W_PARENT), "scrlabel_artist", 0);
    unsigned s[160], n = text_of(st.np_title, s, 160), key = hash_bytes(FNV_SEED, (void *)s, 4 * n);
    if (st.np_pos) count_line(canvas, st.np_pos);
    int x = I(st.np_title, W_X), y = I(st.np_title, W_Y), w = I(st.np_title, W_W);
    /* the title's first line: as much as fits, broken after a space when one is there */
    canvas_set_font(canvas, "bold", TITLE_PX);
    unsigned cut = n;
    while (cut > 1 && canvas_measure_text(canvas, s, cut) > w) --cut;
    unsigned brk = cut;
    if (cut < n) {
        while (brk > 0 && s[brk] != ' ') --brk;
        if (!brk) brk = cut;
    }
    unsigned rest[160], k = 0;
    for (unsigned i = brk; i < n; ++i)
        if (k || s[i] != ' ') rest[k++] = s[i];
    rest[k] = 0;
    col_text(canvas, "bold", s, brk, x, y, w, TITLE_LH, TITLE_PX, t1());
    if (k) col_text(canvas, "bold", rest, k, x, y += TITLE_LH, w, TITLE_LH, TITLE_PX, t1());
    y += TITLE_LH + BY_GAP;
    n = text_of(by, s, 160);
    key = hash_bytes(key, (void *)s, 4 * n);
    if (n) {
        col_text(canvas, (const char *)0, s, n, x, y, w, BY_LH, BY_PX, over(A_BY));
        y += BY_LH + ALBUM_GAP;
    }
    n = text_of(st.np_album, s, 160);
    key = hash_bytes(key, (void *)s, 4 * n);
    caps(canvas, s, n, x, y, w, over(A_ALBUM));
    key = fnv(key, (const unsigned char *)np_chip());
    if (key != nc.key) {
        nc.key = key;
        if (!nc.timer) nc.timer = timer_add(col_due, (void *)0, 0);
    }
}

/* Up next's pill on the window, centred in its label's box and as wide as it needs: "Up next",
 * the next track's title (its label's, cut to the box), a `>` */
static void card_paint(canvas_t *canvas, widget_t *line) {
    unsigned s[160], n = text_of(line, s, 160), head[24];
    if (!n) return; /* nothing after this track */
    unsigned k = wide_text(head, 24, tr("Up next"));
    canvas_set_font(canvas, (const char *)0, CARD_PX);
    int bw = I(line, W_W), fixed = 2 * CARD_PAD + CARD_CHEVRON + 2 * CARD_GAP,
        hw = k ? (int)(canvas_measure_text(canvas, head, k) + 1.5f) : 0,
        tw = (int)(canvas_measure_text(canvas, s, n) + 1.5f), w = fixed + hw + tw;
    if (w > bw) w = bw;
    rect_t card = { I(line, W_X) + (bw - w) / 2, I(line, W_Y), w, I(line, W_H) };
    round_fill(canvas, &card, over(A_CARD) & 0xffffff, CARD_R);
    int x = card.x + CARD_PAD, end = card.x + card.w - CARD_PAD - CARD_CHEVRON - CARD_GAP;
    x += col_text(canvas, (const char *)0, head, k, x, card.y, end - x, card.h, CARD_PX,
                  over(A_ALBUM)) +
         CARD_GAP;
    col_text(canvas, (const char *)0, s, n, x, card.y, end - x, card.h, CARD_PX, t1());
    paint_art(line, canvas, "list_into", card.x + card.w - CARD_PAD - CARD_CHEVRON / 2 - 25,
              card.y + card.h / 2 - 25);
}

/* "Paused" between the times while the player is (status 3), from the window's ground. np_sync
 * asks before each paint (np_column_poll); a change paints the page again, off the paint. */
static int row_due(const void *info) {
    nc.row_timer = 0;
    if (st.np_win) widget_invalidate_force(st.np_win, (void *)0);
    return 0;
}
void np_column_poll(void) {
    int paused = np_column() && mclGetPlayStatus() == 3;
    if (paused == nc.paused) return;
    nc.paused = paused;
    if (!nc.row_timer) nc.row_timer = timer_add(row_due, (void *)0, 0);
}
static void paused_paint(canvas_t *canvas) {
    widget_t *bar = st.np_slider, *t = st.np_elapsed;
    if (!nc.paused || !bar || !t) return;
    unsigned s[24], n = wide_text(s, 24, tr("Paused"));
    canvas_set_font(canvas, "bold", COUNT_PX);
    int tw = (int)(canvas_measure_text(canvas, s, n) + 1.5f);
    int r[4] = { I(bar, W_X) + (I(bar, W_W) - tw) / 2, I(t, W_Y), tw, I(t, W_H) };
    if (n) final_text(canvas, "bold", s, r, COUNT_PX, t1());
}

/* From ringnav_paint_bg: the column from its page's ground, the card and "Paused" from the
 * window's */
void np_column_paint(widget_t *w, canvas_t *canvas) {
    if (!w || !st.np_win || !st.np_title || !P(canvas, CANVAS_LCD) || !np_column()) return;
    widget_t *line = np_next_label();
    if (w != P(st.np_title, W_PARENT) && w != st.np_win) return;
    unsigned fill = (unsigned)I(P(canvas, CANVAS_LCD), LCD_FILL_COLOR), raw = ui_ink_raw(1);
    if (w == st.np_win) {
        if (line) card_paint(canvas, line);
        paused_paint(canvas);
    } else
        column_paint(canvas);
    ui_ink_raw(raw);
    stock_canvas_set_fill_color(canvas, fill);
}

/* The card's unseen label on win, where it is drawn (np_next_attach); np_sync writes the title */
widget_t *np_card(widget_t *win) {
    widget_t *line = label_create(win, CARD_X, CARD_Y, CARD_W, CARD_H);
    if (line) widget_set_opacity(line, 0);
    return line;
}

/* One mark at x, y: FLAT_ART's quiet line in the half's ink, or the accent's (np_line_*_on, in
 * stock's red, which the image hook maps) */
static void mark(widget_t *m, canvas_t *canvas, const char *name, int on, int x, int y) {
    char art[40];
    if (on)
        tk_snprintf(art, sizeof art, "np_line_%s_on", name);
    else
        tk_snprintf(art, sizeof art, FLAT_ART "np_line_%s%s", name, ipod_light() ? "_l" : "");
    paint_art(m, canvas, art, x, y);
}

/* np_marks' heart (img_fav, image play_fav or play_unfav) and play mode (img_playmode, whose box
 * holds shuffle and repeat: shuffle on in random order, repeat in either cycle, repeat one's 1 in
 * a cycle of one) from their parent's ground: 1 when drawn. */
int np_column_mark(widget_t *m, canvas_t *canvas, const char *image) {
    static const char *const modes[] = { "play_order", "play_random", "play_cycle", "play_cycle1" };
    if (!np_column()) return 0;
    int x = I(m, W_X) + (I(m, W_H) - MARK) / 2, y = I(m, W_Y) + (I(m, W_H) - MARK) / 2;
    int fav = !tk_strcmp(image, "play_fav");
    if (fav || !tk_strcmp(image, "play_unfav")) {
        mark(m, canvas, "heart", fav, x, y);
        return 1;
    }
    unsigned k = 0;
    while (k < 4 && tk_strcmp(image, modes[k])) ++k;
    if (k == 4) return 0;
    mark(m, canvas, "shuffle", k == 1, x, y);
    mark(m, canvas, k == 3 ? "repeat1" : "repeat", k >= 2, x + MARK + MARK_GAP, y);
    return 1;
}

/* vol_paint's area on its dialog, dy above Now Playing's window: the column's, where the dial is */
rect_t np_column_dial(int dy) { return (rect_t){ DIAL_X, dy + DIAL_Y, 375 - DIAL_X, DIAL_H }; }

/* One stroke of the dial from a to b (1024ths of a turn), round-ended, in c (0xRRGGBB) */
static void dial_arc(vgcanvas_t *vg, float cy, int a, int b, unsigned c) {
    vg_arc(vg, DIAL_CX, cy, DIAL_R, a, b, DIAL_W, rgba(c, 255));
}

/* vol_paint's dial over area (np_column_dial), the column hidden under the ground: the track, the
 * level in the accent, Max Volume's limit a tick outside the track, the speaker and the number.
 * Final colours. */
void np_column_volume(widget_t *top, canvas_t *canvas, const rect_t *area, int level, int max) {
    unsigned raw = ui_ink_raw(1), s[8];
    bar_rect(canvas, RGBA(np_paper), area->x, area->y, area->w, area->h);
    int cy = area->y + DIAL_CY - DIAL_Y, on = max > 0 ? clamp_step(0, max, level) : 0;
    vgcanvas_t *vg = canvas_get_vgcanvas(canvas);
    if (vg) {
        vgcanvas_save(vg);
        vgcanvas_translate(vg, (float)I(canvas, CANVAS_X), (float)I(canvas, CANVAS_Y));
        vgcanvas_set_line_cap(vg, "round");
        dial_arc(vg, (float)cy, DIAL_FROM, DIAL_FROM + DIAL_SPAN, over(A_TRACK) & 0xffffff);
        if (on)
            dial_arc(vg, (float)cy, DIAL_FROM, DIAL_FROM + DIAL_SPAN * on / max,
                     flip_if(ipod_light(), accent_tone(TONE_RED)) & 0xffffff);
        if (max > 0 && g_maxvolume < max) { /* the limit: a short radial line past the track */
            int at = DIAL_FROM + DIAL_SPAN * g_maxvolume / max, out = DIAL_R + DIAL_W / 2 + 3;
            float t = (float)at * (6.2831853f / 1024), c = cosf(t), d = sinf(t), r0 = (float)out,
                  r1 = r0 + 5;
            vgcanvas_begin_path(vg);
            vgcanvas_move_to(vg, DIAL_CX + c * r0, (float)cy + d * r0);
            vgcanvas_line_to(vg, DIAL_CX + c * r1, (float)cy + d * r1);
            vgcanvas_set_line_width(vg, 2);
            vgcanvas_set_stroke_color(vg, rgba(ink(), 255));
            vgcanvas_stroke(vg);
        }
        vgcanvas_restore(vg);
    }
    char name[32];
    tk_snprintf(name, sizeof name, FLAT_ART "np_vol%s", ipod_light() ? "_l" : "");
    paint_art(top, canvas, name, (int)DIAL_CX - DIAL_SPK / 2, cy - DIAL_SPK_Y);
    unsigned n = put_num(s, (unsigned)clamp_step(0, 999, level));
    s[n] = 0;
    canvas_set_font(canvas, "bold", DIAL_PX);
    int tw = (int)(canvas_measure_text(canvas, s, n) + 1.5f),
        r[4] = { (int)DIAL_CX - tw / 2, cy - 10, tw, DIAL_NUM_H };
    final_text(canvas, "bold", s, r, DIAL_PX, t1());
    ui_ink_raw(raw);
}
