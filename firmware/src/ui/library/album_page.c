/* An album's songs page (stock's albuminfo_page) under a theme with list.album.head (Tether): no
 * Play All row; a 96 px card heads the songs and scrolls off with them: the album's Cover Flow
 * cover, its name on up to two lines, its artist, and a line of its songs, minutes and format; each
 * song a 46 px row of its number, its title and its length. The playing song's number is an accent
 * EQ mark, its title in the accent. The card takes no click: the rows, from the first, are the
 * list's, and the first row's reveal brings the card in (navigation.c reveal). Stock still builds
 * and binds every row. */
#include "ui/core/navigation.h"

#define CARD_H HEAD_CARD_H  /* the head card's row */
#define TRACK_H 46          /* a song's row */
#define ROW_IN 10           /* a row's box, px in from the screen's sides (list.selection) */
#define NUM_X (ROW_IN + 10) /* the number's column: the box's 10 px padding in, NUM_W wide */
#define NUM_W 22
#define NUM_PX 13
#define GAP 12                        /* between a row's number, title and length */
#define TITLE_X (NUM_X + NUM_W + GAP) /* 54 */
#define TAIL_END (375 - ROW_IN - 14)  /* the length's right edge, the box's 14 px padding in */
#define LEN_ROOM 36                   /* what the title leaves the length: "59:59" at 13 px */
#define COVER HEAD_COVER              /* the card's cover, COVER_X in, rounded COVER_R */
#define COVER_X HEAD_COVER_X
#define COVER_R HEAD_COVER_R
#define TEXT_X (COVER_X + COVER + 14) /* the card's lines, to TAIL_END */
#define NAME_PX 17                    /* the name, 600, a line of NAME_LH, two at most */
#define NAME_LH 20
#define BY_PX 14 /* the artist, a line of BY_LH */
#define BY_LH 17
#define META_PX 12 /* the counts, a line of META_LH */
#define META_LH 14
#define LINE_GAP 3

/* final, [0] dark, [1] light: titles, second lines, quiet numbers */
static const unsigned al_t1[2] = { 0xf5f5f7, 0x1c1c1e }, al_t2[2] = { 0xa1a1a6, 0x6e6e73 },
                      al_t3[2] = { 0x6e6e73, 0x8e8e93 };

unsigned album_key(void *r);

/* The album list on show (its scroll view), compared, and let go as it goes */
static struct {
    widget_t *view;
    unsigned timer;
} al __attribute__((section(".scratch")));

static int al_gone(void *view, event_t *event) {
    if (al.view == view) al.view = (void *)0;
    return 0;
}

/* view, a list on win, as an album's songs page: stock's albuminfo_page showing songs of one album
 * (by name, as stock's Albums row opens them, or an artist's, composer's or genre's album), each
 * row one of the show list's records; not a genre search's songs, the same page. */
static int album_list(widget_t *win, widget_t *view) {
    if (!theme()->album_head || !win ||
        tk_strcmp(widget_get_prop_str(win, "name", ""), "albuminfo_page"))
        return 0;
    void *list = P(p_deque_showlist, 0);
    unsigned n = list ? deque_size(list) : 0;
    if (!n || n != widget_count_children(view)) return 0;
    const char *name = P(deque_at(list, 0), REC_ALBUM);
    for (unsigned i = 1; i < n; ++i) {
        const char *other = P(deque_at(list, i), REC_ALBUM);
        if (!name || !other || strcasecmp(name, other)) return 0;
    }
    return 1;
}

/* ipod_list_layout's list_view list and its scroll view view, before (after 0) and after stock's
 * layout: Play All's row hidden and the list from its place, the rows TRACK_H high, then each a
 * card lower, under the card. */
void album_layout(widget_t *list, widget_t *view, int after) {
    widget_t *win = list ? window_of(list) : (void *)0;
    if (!view || !album_list(win, view)) {
        if (al.view == view) al_gone(view, 0);
        return;
    }
    if (after) {
        for (unsigned i = 0, n = widget_count_children(view); i < n; ++i) {
            I(widget_get_child(view, i), W_Y) += CARD_H;
            album_row_layout(widget_get_child(view, i));
        }
        I(view, VIEW_CONTENT_H) += CARD_H;
        return;
    }
    I(list, ROW_HEIGHT) = TRACK_H;
    widget_t *bar = widget_lookup(win, "view_navbar_allplay", 0);
    if (bar && widget_get_visible(bar)) widget_set_visible(bar, 0, 0);
    if (bar && I(list, W_Y) > I(bar, W_Y)) {
        int y = I(bar, W_Y);
        I(list, W_H) += I(list, W_Y) - y;
        I(list, W_Y) = y;
    }
    if (al.view != view) {
        if (al.view) widget_off_by_func(al.view, EVT_DESTROY, al_gone, al.view);
        al.view = view;
        widget_on(view, EVT_DESTROY, al_gone, view);
    }
}

/* The album list's row holding w (w itself, or one of its children's children), else 0 */
static widget_t *album_row_of(widget_t *w) {
    for (int k = 0; k < 3 && w && al.view; ++k, w = P(w, W_PARENT))
        if (P(w, W_PARENT) == al.view) return w;
    return (void *)0;
}

/* w's x on the screen, from its list's left */
static int list_x(widget_t *w) {
    int x = 0;
    for (; w && w != al.view; w = P(w, W_PARENT)) x += I(w, W_X);
    return x;
}

/* A row's title: its first label, however deep stock nests it (its container view_info, the
 * artist's line after it) */
static widget_t *row_title(widget_t *w) {
    for (unsigned i = 0, n = widget_count_children(w); i < n; ++i) {
        widget_t *c = widget_get_child(w, i), *t;
        if (!tk_strcmp(widget_get_type(c), "hscroll_label")) return c;
        if ((t = row_title(c))) return t;
    }
    return (void *)0;
}

/* A song's row on the album list, from compact_row_layout's row in it (laid out again whenever
 * stock lays it out) or the list's layout: the artist's line hidden, the title one line in the
 * middle of the row, from TITLE_X to its room before the length. */
void album_row_layout(widget_t *row) {
    widget_t *item = album_row_of(row);
    if (!item) return;
    widget_t *title = row_title(item);
    if (!title) return;
    widget_t *box = P(title, W_PARENT);
    for (unsigned i = widget_count_children(box); i-- > 0;) { /* the artist's line, after it */
        widget_t *c = widget_get_child(box, i);
        if (c == title) break;
        if (widget_get_visible(c)) widget_set_visible(c, 0, 0);
    }
    int h = I(item, W_H), w = TAIL_END - LEN_ROOM - GAP - TITLE_X, x = TITLE_X;
    if (box != item) { /* its container, the row's height, the title at its left */
        widget_move_resize(box, TITLE_X - list_x(P(box, W_PARENT)), 0, w, h);
        x = 0;
    } else
        x -= list_x(item);
    int th = I(title, W_H) < h ? I(title, W_H) : h;
    widget_move_resize(title, x, (h - th) / 2, w, th);
}

/* text (UTF-8, or s and n) in face at px, final rgb, its line box from x at y, h high, at most w
 * wide, cut with an ellipsis; right-aligned to x when right. Returns its width. */
static int al_text(canvas_t *canvas, const char *face, unsigned *s, unsigned n, int x, int y, int w,
                   int h, unsigned px, unsigned rgb, int right) {
    if (!n) return 0;
    canvas_set_font(canvas, face, px);
    while (n > 1 && canvas_measure_text(canvas, s, n) > w) s[--n - 1] = 0x2026;
    s[n] = 0;
    int tw = (int)(canvas_measure_text(canvas, s, n) + 1.5f);
    int r[4] = { right ? x - tw : x, y, tw, h }; /* rect_t */
    final_text(canvas, face, s, r, px, 0xff000000u | rgb);
    return tw;
}

/* The playing song's EQ mark, 14 x 12, its middle at cx, cy */
static void eq_mark(canvas_t *canvas, int cx, int cy) {
    static const signed char bars[3][3] = { { 0, 4, 8 }, { 5, 0, 12 }, { 11, 6, 6 } }; /* x, y, h */
    unsigned ink = RGBA(flip_if(ipod_light(), accent_tone(TONE_RED)));
    for (int i = 0; i < 3; ++i) {
        rect_t b = { cx - 7 + bars[i][0], cy - 6 + bars[i][1], 3, bars[i][2] };
        flat_box(canvas, &b, ink, 1);
    }
}

/* The album list's songs, when stock's show list holds them: one per row */
static void *album_songs(void) {
    void *list = P(p_deque_showlist, 0);
    return al.view && list && deque_size(list) == widget_count_children(al.view) ? list : 0;
}

/* r, a song, is the one playing: the queue's song by its file and CUE start */
static int playing(void *r) {
    unsigned at, n;
    void *now = r ? queue_now(&at, &n) : 0;
    const char *a = now ? P(now, REC_PATH) : 0, *b = now ? P(r, REC_PATH) : 0;
    return a && b && !tk_strcmp(a, b) && I(now, REC_CUE_START) == I(r, REC_CUE_START);
}

/* The whole list drawn again: a change of song repaints only the titles stock restyles. Mid-paint
 * an invalidate is lost, so from a timer. */
static int al_due(const void *info) {
    al.timer = 0;
    if (al.view) widget_invalidate_force(al.view, (void *)0);
    return 0;
}

/* A row's number (or the playing one's mark) and its length, from its ground; its title in the
 * accent while it plays, set as it changes, the list drawn again then */
static void row_paint(widget_t *row, canvas_t *canvas) {
    unsigned i = 0, n = widget_count_children(al.view), s[16];
    while (i < n && widget_get_child(al.view, i) != row) ++i;
    if (i == n) return;
    int light = ipod_light(), h = I(row, W_H), x0 = list_x(row);
    void *songs = album_songs(), *r = songs ? deque_at(songs, i) : 0;
    int now = playing(r);
    widget_t *title = row_title(row);
    int was = title ? widget_get_prop_int(title, "_q2_now", -1) : now;
    if (was != now) {
        if (was >= 0 && !al.timer) al.timer = timer_add(al_due, (void *)0, 0);
        widget_set_prop_int(title, "_q2_now", now);
        text_ink(title, 0xff000000u | (now ? accent_tone(TONE_RED) : al_t1[0]), INK_LABEL);
    }
    if (now)
        eq_mark(canvas, NUM_X + NUM_W / 2 - x0, h / 2);
    else {
        char t[12];
        tk_snprintf(t, sizeof t, "%u", i + 1);
        unsigned k = wide_text(s, 16, t);
        canvas_set_font(canvas, (const char *)0, NUM_PX);
        int box[4] = { NUM_X - x0, 0, NUM_W, h }; /* rect_t: centred in the column */
        if (k) final_text(canvas, (const char *)0, s, box, NUM_PX, 0xff000000u | al_t3[light]);
    }
    char len[24];
    if (r && *duration_text(len, sizeof len, r))
        al_text(canvas, (const char *)0, s, wide_text(s, 16, len), TAIL_END - x0, 0, LEN_ROOM + GAP,
                h, NUM_PX, al_t2[light], 1);
}

/* a non-empty tag of r, or 0 ("(null)" is stock's "%s" of none) */
static const char *tag(void *r, int at) {
    const char *t = r ? P(r, at) : 0;
    return t && *t && tk_strcmp(t, "(null)") ? t : 0;
}

/* The card's counts: "12 songs · 47 min · FLAC", the minutes when every song has a length, the
 * format by the first song's file, and the rate the Q2 sends while one of them plays (np_format's)
 */
static void card_meta(char *to, unsigned size, void *songs) {
    unsigned n = deque_size(songs);
    int total = 0, now = 0;
    char len[24];
    for (unsigned i = 0; i < n; ++i) {
        void *r = deque_at(songs, i);
        int sec = *duration_text(len, sizeof len, r) ? duration_seconds(r) : -1;
        total = total < 0 || sec < 0 ? -1 : total + sec;
        now |= playing(r);
    }
    const char *path = P(deque_at(songs, 0), REC_PATH), *dot = (void *)0;
    for (const char *p = path; p && *p; ++p) dot = *p == '.' ? p : *p == '/' ? (void *)0 : dot;
    char ext[8] = "", rate[16] = "", mins[24] = "";
    for (unsigned i = 0; dot && dot[i + 1] && i < sizeof ext - 1; ++i)
        ext[i] = dot[i + 1] >= 'a' && dot[i + 1] <= 'z' ? (char)(dot[i + 1] - 32) : dot[i + 1];
    if (now) sr_now(1, rate, sizeof rate);
    if (total > 0) tk_snprintf(mins, sizeof mins, tr("%d min"), total < 90 ? 1 : (total + 30) / 60);
    int k = tk_snprintf(to, size, n == 1 ? tr("%u song") : tr("%u songs"), n);
    if (*mins && k >= 0 && (unsigned)k < size)
        k += tk_snprintf(to + k, size - (unsigned)k, " \xc2\xb7 %s", mins);
    if ((*ext || *rate) && k >= 0 && (unsigned)k < size)
        tk_snprintf(to + k, size - (unsigned)k, " \xc2\xb7 %s%s%s", ext, *ext && *rate ? " " : "",
                    rate);
}

/* A head card's lines (shared with podcasts.c's show): name, 17 px 600, on up to two lines, by in
 * 14 px t2 and meta in 12 px t3, each left out when empty, centred in the card at top, from
 * TEXT_X to TAIL_END */
void head_card_text(canvas_t *canvas, int top, const char *name, const char *by, const char *meta) {
    int light = ipod_light();
    unsigned s[160], n = wide_text(s, 160, name), w = TAIL_END - TEXT_X, cut = n;
    /* the name's first line: as much as fits, broken after a space when one is there */
    canvas_set_font(canvas, "bold", NAME_PX);
    while (cut > 1 && canvas_measure_text(canvas, s, cut) > w) --cut;
    unsigned brk = cut;
    if (cut < n) {
        while (brk > 0 && s[brk] != ' ') --brk;
        if (!brk) brk = cut;
    }
    int lines = cut < n ? 2 : 1,
        h = lines * NAME_LH + (by ? LINE_GAP + BY_LH : 0) + (*meta ? LINE_GAP + META_LH : 0);
    int y = top + (CARD_H - h) / 2;
    unsigned rest[160], k = 0;
    for (unsigned i = brk; i < n; ++i)
        if (k || s[i] != ' ') rest[k++] = s[i];
    rest[k] = 0;
    al_text(canvas, "bold", s, brk, TEXT_X, y, (int)w, NAME_LH, NAME_PX, al_t1[light], 0);
    y += NAME_LH;
    if (lines == 2) {
        al_text(canvas, "bold", rest, k, TEXT_X, y, (int)w, NAME_LH, NAME_PX, al_t1[light], 0);
        y += NAME_LH;
    }
    if (by) {
        y += LINE_GAP;
        al_text(canvas, (const char *)0, s, wide_text(s, 160, by), TEXT_X, y, (int)w, BY_LH, BY_PX,
                al_t2[light], 0);
        y += BY_LH;
    }
    if (*meta)
        al_text(canvas, (const char *)0, s, wide_text(s, 160, meta), TEXT_X, y + LINE_GAP, (int)w,
                META_LH, META_PX, al_t3[light], 0);
}

/* The card, from the list's ground, scrolled with the rows */
static void card_paint(canvas_t *canvas) {
    void *songs = album_songs();
    int top = -I(al.view, SCROLL_Y);
    if (!songs || !deque_size(songs) || top + CARD_H <= 0) return;
    void *first = deque_at(songs, 0), *a = st.album ? deque_at(st.album, 0) : 0;
    /* the Albums row it was opened from, Cover Flow's key, when it is this album's */
    void *keyed = a && tag(a, REC_ALBUM) && tag(first, REC_ALBUM) &&
                          !strcasecmp(P(a, REC_ALBUM), P(first, REC_ALBUM))
                      ? a
                      : first;
    coverflow_cover_paint(canvas, album_key(keyed), COVER_X, top + (CARD_H - COVER) / 2, COVER,
                          COVER_R, flat_page());
    char meta[96];
    card_meta(meta, sizeof meta, songs);
    head_card_text(canvas, top, tag(first, REC_ALBUM) ?: tr("Unknown Album"),
                   tag(first, REC_ALBUM_ARTIST) ?: tag(first, REC_ARTIST), meta);
}

/* From ringnav_paint_bg: the card from the album list's ground, a row's number and length from
 * the row's. */
void album_paint(widget_t *w, canvas_t *canvas) {
    if (!al.view || !w || !P(canvas, CANVAS_LCD)) return;
    if (w != al.view && P(w, W_PARENT) != al.view) return;
    void *lcd = P(canvas, CANVAS_LCD);
    unsigned fill = (unsigned)I(lcd, LCD_FILL_COLOR);
    if (w == al.view)
        card_paint(canvas);
    else
        row_paint(w, canvas);
    stock_canvas_set_fill_color(canvas, fill);
}
