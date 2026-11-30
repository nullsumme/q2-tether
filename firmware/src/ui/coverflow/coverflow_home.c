/* Cover Flow's Home: the panes, their cards and art, split out of coverflow.c. */
#include "coverflow.h"

#define HOME_PW (375 - HOME_SPLIT_W) /* Split's art panel, client_h() high */
/* iPod Home (docs/ipod.md): the playing track's art beside the list. */
static struct {
    widget_t *win, *art, *list, *sets; /* sets: the Settings list, in the list's place while open */
    unsigned key, repaint;             /* repaint: the timer of home_repaint */
    /* drift: home_drift's timer; drift_ms: the pan's phase, ms shown */
    unsigned drift, drift_ms, drift_last;
    /* home_tex's zoomed cover (tw 0: the still stock image, which never pans) and the panel's
     * frame, drawn from it at du dv (1/256 px, -1 for none yet); ring: home_render's rows */
    unsigned *tex;
    void *frame;
    int tw, rx, ry, u0, v0, du, dv;
    int pane;      /* no cover shows: coverflow_home_clip paints the theme's pane */
    widget_t *row; /* the highlighted row and what it shows in the pane (PANE_*) */
    int kind;
    /* the pane's captions, read off the wheel's path (home_counts), 0 unknown; counted: songs and
     * albums answer asked, the library_gen they were asked at; counting: 1 count_worker runs, 2 it
     * has answered in got_*; pane_read: when home_pane_read last ran, | 1, 0 never */
    int songs, albums, free_tenths, counted;
    volatile int counting;
    int got_songs, got_albums;
    unsigned long count_thread;
    unsigned asked, pane_read, count_timer, pane_timer;
    unsigned ring[4][HOME_PW];
    int clip[4]; /* the canvas clip while the art paints, restored after */
    int clipped;
    int playing; /* Now Playing's row shown, as last laid out (queue_loaded) */
    /* The pane's card (pane_card, home_card): the four newest albums' Cover Flow keys, newest
     * first, 0 none (count_worker reads them into got_newest, got_new 1 once it has), which have
     * their cover file (bit i); shows: the Podcasts folder's, -1 no folder; its two pictures,
     * CARD_W square (Now Playing's cover, the Library's covers), and what each holds; now_ground:
     * the cover's colour, 0 none; bar: Now Playing's progress as last painted, px; card_url: the
     * playing song's cover, "" none */
    unsigned newest[4], got_newest[4], have;
    int got_new, shows, bar;
    void *card_now, *card_lib;
    unsigned now_key, lib_key, now_ground;
    char card_url[600]; /* the url it is copied from, file:// and a path */
    /* the Library's count of artists (list.library.tiles: library_total), as songs and albums */
    int artists, got_artists, want_artists;
} home __attribute__((section(".scratch")));
extern int ipod_home_shown(void), home_shortcut_open(void *, event_t *);
extern void home_pane_read(int *free_tenths);
extern int library_count(const char *sql), msg_counting(void);
extern const char *ipod_home_shortcut(void);
extern int shortcut(void), home_podcast_shows(void),
    era_sql(const char *sql, int (*row)(void *, int, char **, char **), void *ctx);
extern void round_fill(canvas_t *canvas, const rect_t *r, unsigned rgb, int R);
extern void corners_fill(canvas_t *canvas, const rect_t *r, unsigned rgb, const unsigned char R[4]);
/* settings_pages.c: the settings categories' pages (SETTINGS_*), and the key lock's choice */
extern int settings_open(void *ctx, event_t *event), lock_choice(void);
extern const char *const lock_names[4];
/* home_menu.c: Home's main list on the glass (home.rows.glass) */
extern void home_menu_layout(widget_t *list, int split, int slot);
/* glass.c: the bare crown, and the head line Home's D carries under it */
extern int glass_bare(void);
extern void glass_head(canvas_t *canvas, widget_t *w, int cx, int y, unsigned ground, int with_time,
                       unsigned marks);
unsigned home_pane_rgb(void);
/* Split's menu width; the art fills the rest. */

/* player_parsecover_thd writes the playing track's cover and then sets g_playcover_type, as Now
 * Playing reads it: 1 embedded, 2 folder image, 4 downloaded; 0 while parsing or stopped, 3 none.
 * Tidal's (5) is keyed by its online URL, never a queue path, so Home leaves it out. */
static const char *const player_covers[] = { 0, "file://" PEQ_ROOT "/tmp/coverpic.jpg",
                                             "file://" PEQ_ROOT "/tmp/externpic.jpg", 0,
                                             "file://" PEQ_ROOT "/tmp/externpic.jpg" };

/* The player's file (now_cover's) as last written: its size and modification time, 0 for none. The
 * art's keys take it: a stream's queue has no path and a cover by URL leaves g_lastcover_url
 * empty, so type and path are the same for every song, and stock clears its request before the
 * download, so only the file tells one song's cover from the last, even one downloaded after the
 * next song's request. The cover thread waits 100 ms between covers, so two writes never share a
 * time. o32 stat: st_size word 12, st_mtime word 16, its nanoseconds 17.
 * ponytail: a stat of tmpfs each time a key is made. */
unsigned now_cover_written(const char *file) {
    unsigned st[36];
    if (!file || __xstat(3, file + 7, st)) return 0; /* past "file://" */
    return hash_bytes(hash_bytes(FNV_SEED, (const unsigned char *)&st[12], 4),
                      (const unsigned char *)&st[16], 8);
}

/* The player's cover of r: its type once the cover thread has parsed r (g_lastcover_url is its
 * path), else 0, and *file that type's file, or 0. */
unsigned char now_cover(void *r, const char **file) {
    const char *path = r ? P(r, REC_PATH) : (void *)0;
    unsigned char type =
        path && !tk_strcmp((const char *)g_lastcover_url, path) ? g_playcover_type : 0;
    *file = type < sizeof(player_covers) / sizeof(*player_covers) ? player_covers[type] : 0;
    return type;
}

/* Repaint every window once the paint that changed the art is over: AWTK drops what a paint
 * invalidates when the frame ends, so the new art would reach only regions repainted later. */
static int home_repaint(const void *unused) {
    home.repaint = 0;
    widget_invalidate_force(window_manager(), 0);
    return 0; /* RET_REMOVE */
}

/* One axis of the pan (an iPod classic's menu art): 0 to range px and back over 2 x period ms, in
 * 1/256 px. range is a tenth of a cover within DRIFT_TEXELS (under 100 px), so 32 bits hold it. */
static int drift_at(int range, unsigned period) {
    unsigned t = home.drift_ms % (2 * period);
    return (int)((unsigned)range * 256 * ((t < period ? t : 2 * period - t) >> 4) / (period >> 4));
}

/* Where the panel's top left is in the zoomed cover, in 1/256 px: the old crop, then the pan. */
static int pan_u(void) { return home.u0 * 256 + drift_at(home.rx, DRIFT_X_MS); }
static int pan_v(void) { return home.v0 * 256 + drift_at(home.ry, DRIFT_Y_MS); }

/* Where Split's panel starts: at the split, or home.pane.glass's D's GLASS_X, 9 px into the
 * menu's half, where its labels have ended */
#define GLASS_X 178
#define GLASS_W 189 /* the D, to 8 px from the panel's right */
static int pane_x(void) { return theme()->pane_glass ? GLASS_X : HOME_SPLIT_W; }

/* A step repaints only the panel, once the pan has moved; coverflow_home_clip draws it. */
static void pane_invalidate(void) {
    int x = pane_x(), pane[4] = { x, 0, 375 - x, client_h() }; /* rect_t, in the parent */
    widget_invalidate_force(P(home.art, W_PARENT), pane);
}

/* What a highlighted row shows in Split's pane (theme()->pane_icon_x): Now Playing's and the
 * Library's rows the cover, or with none the note and a count; the others their icon and
 * caption. */
enum {
    PANE_NOW,
    PANE_LIBRARY,
    PANE_SHUFFLE,
    PANE_COVERFLOW,
    PANE_FOLDER,
    PANE_SETTINGS,
    PANE_SHORTCUT, /* the card's Shortcut row (home_card): what the Shortcut opens */
    PANE_SOUND,    /* the Settings list's categories, in its order (tools/ipod.py HOME_SETS) */
    PANE_SET_LIBRARY,
    PANE_DISPLAY,
    PANE_CONTROLS,
    PANE_CONNECT,
    PANE_SYSTEM
};
/* each kind's but the Shortcut's flat_pane_* image */
static const char *const pane_icons[] = { "note",       "note",        "note",
                                          "icon_stack", "icon_folder", "icon_gear" };
static int pane_covers(void) {
    return home.kind <= PANE_LIBRARY && !home.pane && !theme()->pane_card;
}
/* A row's image (tools/art.py flat_pane_*); a pane that doesn't follow the rows shows the note. */
static const char *pane_art(unsigned kind, char *to, unsigned size) {
    if (kind >= sizeof pane_icons / sizeof *pane_icons) kind = PANE_SETTINGS; /* a category's */
    tk_snprintf(to, (int)size, FLAT_ART "pane_%s",
                theme()->pane_icon_x ? pane_icons[kind] : "note");
    return to;
}

/* The pan runs only while it shows: Home on top and not sliding (its snapshot would not move), the
 * screen lit, a cover that pans (the placeholder does not), on a row that shows it. */
static int drift_live(void) {
    widget_t *wm = window_manager();
    return home.tw && pane_covers() && g_backlight_status && !g_lockscreen_pageflag &&
           window_manager_get_top_window(wm) == home.win && !window_manager_is_animating(wm);
}

/* The pan's step; once it no longer shows the timer goes, and the next Home paint arms it again
 * at the same phase. Steps are capped, so a stalled loop never jumps. */
static int home_drift(const void *unused) {
    if (!drift_live()) return (int)(home.drift = 0); /* RET_REMOVE */
    unsigned now = time_now_ms(), step = now - home.drift_last;
    home.drift_last = now;
    /* modulo a whole number of both axes' cycles, so it never wraps mid-cycle */
    home.drift_ms = (home.drift_ms + (step < DRIFT_MAX_STEP_MS ? step : DRIFT_MAX_STEP_MS)) %
                    (2u * DRIFT_X_MS * DRIFT_Y_MS);
    if (pan_u() != home.du || pan_v() != home.dv) pane_invalidate();
    return 8; /* RET_REPEAT */
}

/* A w x h image's size just covering the panel at its proportions; unknown sizes fill it. */
static void home_fit(unsigned w, unsigned h, int *fw, int *fh) {
    int pw = HOME_PW, ph = client_h();
    *fw = pw, *fh = ph;
    if (w && h && w <= 8192 && h <= 8192) {
        if ((unsigned)pw * h > (unsigned)ph * w)
            *fh = (int)(((unsigned)pw * h + w - 1) / w);
        else
            *fw = (int)(((unsigned)ph * w + h - 1) / h);
    }
}

/* home_sharpen's kernel on one channel, the low byte of each texel given: inlined a channel, as a
 * loop over the three would shift by a variable and branch for every one. */
HOT unsigned sharpened(unsigned prev, unsigned c, unsigned next) {
    int v = (6 * (int)(c & 255) - (int)(prev & 255) - (int)(next & 255) + 2) >> 2;
    return (unsigned)(v < 0 ? 0 : v > 255 ? 255 : v);
}

/* [-1,6,-1]/4 along n opaque texels step apart, in place, rounded and clamped a channel; the ends
 * are their own neighbours. Bilinear kept a whole-pixel frame's texels and mixed a half-pixel
 * one's 50/50, so the pan's sharpness pulsed as its phase turned. home_render's cubic B-spline
 * blurs every phase about alike but is soft on its own; this brings the detail back, about twice
 * the old [1,2,1]/4 and bilinear's, and the pulse stays small (a tenth of the sharpness on a
 * photo, a fifth on lettering).
 * ponytail: the frame costs about 2.3x the bilinear's, five a second while Home is lit; an exact
 * cubic-spline prefilter (an IIR each way) sharpens no more than this does here. */
void home_sharpen(unsigned *t, int n, int step) { /* test/coverflow.py */
    unsigned prev = t[0];
    for (int i = 0; i < n; ++i) {
        unsigned c = t[i * step], next = i + 1 < n ? t[(i + 1) * step] : c;
        t[i * step] = 0xff000000u | sharpened(prev, c, next) |
                      sharpened(prev >> 8, c >> 8, next >> 8) << 8 |
                      sharpened(prev >> 16, c >> 16, next >> 16) << 16;
        prev = c;
    }
}

/* The decoded image (data, stride, channel order o, w x h) box filtered to aw x ah texels at out,
 * ostride texels a row, over black. Alpha-weighted sums, so only the average divides; at most
 * 4 x 4 samples a texel, so a huge embedded cover filters as quickly as a small one. */
static void box_filter(const unsigned char *data, unsigned stride, const unsigned char *o,
                       unsigned w, unsigned h, unsigned *out, int ostride, int aw, int ah) {
    for (int y = 0; y < ah; ++y) {
        unsigned *px_out = out + y * ostride;
        unsigned y0 = (unsigned)y * h / (unsigned)ah, y1 = (unsigned)(y + 1) * h / (unsigned)ah;
        y1 += y1 == y0;
        for (int x = 0; x < aw; ++x) {
            unsigned x0 = (unsigned)x * w / (unsigned)aw, x1 = (unsigned)(x + 1) * w / (unsigned)aw;
            x1 += x1 == x0;
            unsigned r = 0, g = 0, b = 0, n = 0, xs = (x1 - x0 + 3) / 4 * 4, ys = (y1 - y0 + 3) / 4;
            for (unsigned sy = y0; sy < y1; sy += ys)
                for (const unsigned char *px = data + sy * stride + x0 * 4,
                                         *end = data + sy * stride + x1 * 4;
                     px < end; px += xs, n += 255) {
                    unsigned k = px[o[3]];
                    r += px[o[0]] * k, g += px[o[1]] * k, b += px[o[2]] * k;
                }
            /* NOLINTNEXTLINE(clang-analyzer-core.DivideZero): n >= 255: x1 > x0, y1 > y0 */
            *px_out++ = 0xff000000u | r / n | g / n << 8 | b / n << 16;
        }
    }
}

/* The cover at url, box filtered once to its fit zoomed DRIFT_ZOOM_PCT (home.tex, tw x th) and
 * composited over the page as Coverflow's decode does, for the pan to draw from. It pans across
 * the zoom's margin only (rx ry), from the old crop (u0 v0), so its edges never show. 1 when it
 * pans, -1 when nothing loads, 0 for a 16-bit decode or a cover too long for DRIFT_TEXELS, which
 * the stock fill shows still. home.tex holds it inside a border of its edges, a texel left and
 * above and two right and below (aw + 3 texels a row): home_render reads that far past the panel.
 * ponytail: only the playing track's cover, no iPod slideshow of library covers or crossfades;
 * library thumbnails are too small for the panel, so each change would decode a full cover. */
static int home_tex(const char *url) {
    static const unsigned char at[4][4] = BITMAP_RGBA_AT;
    unsigned bitmap[64]; /* bitmap_t */
    if (widget_load_image(home.art, url, bitmap)) return -1;
    unsigned w = bitmap[0], h = bitmap[1], format = ((unsigned short *)bitmap)[7] - 1u;
    int fw, fh;
    home_fit(w, h, &fw, &fh);
    int aw = fw * DRIFT_ZOOM_PCT / 100, ah = fh * DRIFT_ZOOM_PCT / 100;
    const unsigned char *data = 0;
    if (!home.frame) home.frame = opaque_frame(HOME_PW, client_h(), 1);
    if (home.frame && format < 4 && w && h && w <= 8192 && h <= 8192 && aw <= DRIFT_TEXELS / ah) {
        free(home.tex);
        home.tex = calloc((unsigned)(ah + 3) * (unsigned)(aw + 3), 4);
        data = home.tex ? bitmap_lock_buffer_for_read(bitmap) : 0;
    }
    if (data) {
        unsigned stride = bitmap_get_line_length(bitmap);
        int ts = aw + 3;                   /* home.tex's row, its border included */
        unsigned *tex = home.tex + ts + 1; /* texel 0, 0 */
        box_filter(data, stride, at[format], w, h, tex, ts, aw, ah);
        bitmap_unlock_buffer(bitmap);
        for (int y = 0; y < ah; ++y) home_sharpen(tex + y * ts, aw, 1);
        for (int x = 0; x < aw; ++x) home_sharpen(tex + x, ah, ts);
        for (int y = 0; y < ah; ++y) {
            unsigned *row = tex + y * ts;
            row[-1] = row[0], row[aw] = row[aw + 1] = row[aw - 1];
        }
        /* then rows -1, ah and ah + 1, from the edge rows and their border */
        memcpy(home.tex, home.tex + ts, (unsigned)ts * 4);
        for (int y = ah + 1; y < ah + 3; ++y)
            memcpy(home.tex + y * ts, home.tex + ah * ts, (unsigned)ts * 4);
        home.tw = aw, home.rx = aw - fw, home.ry = ah - fh;
        home.u0 = (fw - HOME_PW) / 2, home.v0 = (fh - client_h()) / 2, home.du = -1;
    }
    widget_unload_image(home.art, bitmap);
    return data != 0;
}

/* Cubic B-spline weights at phase t/256, in 1/256: all >= 0, summing to 256. */
static void bspline_w(unsigned t, unsigned *w) {
    unsigned s = 256 - t;
    w[0] = (s * s * s + 196608) / 393216;
    w[3] = (t * t * t + 196608) / 393216;
    w[1] = (3 * t * t * t + 4 * 16777216u - 6 * 256 * t * t + 196608) / 393216;
    w[2] = 256 - w[0] - w[1] - w[3];
}

/* Four opaque texels weighted w, rounded. Weights >= 0 summing to 256 keep each channel within
 * its 16 bits, so red and blue blend in one word. */
HOT unsigned tap4(unsigned a, unsigned b, unsigned c, unsigned e, const unsigned *w) {
    unsigned rb = (a & 0xff00ffu) * w[0] + (b & 0xff00ffu) * w[1] + (c & 0xff00ffu) * w[2] +
                  (e & 0xff00ffu) * w[3] + 0x800080u,
             g = (a & 0xff00u) * w[0] + (b & 0xff00u) * w[1] + (c & 0xff00u) * w[2] +
                 (e & 0xff00u) * w[3] + 0x8000u;
    return 0xff000000u | (rb >> 8 & 0xff00ffu) | (g >> 8 & 0xff00u);
}

/* The panel from the zoomed cover at u, v (1/256 px), so the pan moves by fractions of a pixel:
 * in whole pixels its 1.5 a second jerked. A separable cubic B-spline over 4 x 4 texels: each
 * cover row the panel needs is filtered across once into home.ring, and each frame row down from
 * the ring's last four. */
static void home_render(unsigned *d, int pitch, int u, int v) {
    unsigned wx[4], wy[4];
    bspline_w((unsigned)u & 255, wx), bspline_w((unsigned)v & 255, wy);
    int ts = home.tw + 3;
    const unsigned *s = home.tex + (v >> 8) * ts + (u >> 8); /* texel -1, -1 from u, v */
    for (int y = -3, h = client_h(); y < h; ++y, s += ts) {
        unsigned *o = home.ring[(y + 3) & 3];
        for (int x = 0; x < HOME_PW; ++x) o[x] = tap4(s[x], s[x + 1], s[x + 2], s[x + 3], wx);
        if (y < 0) continue;
        const unsigned *r0 = home.ring[y & 3], *r1 = home.ring[(y + 1) & 3],
                       *r2 = home.ring[(y + 2) & 3], *r3 = home.ring[(y + 3) & 3];
        for (int x = 0; x < HOME_PW; ++x) d[x] = tap4(r0[x], r1[x], r2[x], r3[x], wy);
        d += pitch;
    }
}

/* The pan's frame over the art (its image is empty), rendered again only once the pan moved. */
static void home_paint(canvas_t *canvas) {
    int u = pan_u(), v = pan_v(), r[4] = { 0, 0, HOME_PW, client_h() };
    if (u != home.du || v != home.dv) {
        unsigned *d = (unsigned *)bitmap_lock_buffer_for_write(home.frame);
        if (!d) return;
        home_render(d, (int)(bitmap_get_line_length(home.frame) / 4), u, v);
        bitmap_unlock_buffer(home.frame);
        home.du = u, home.dv = v;
    }
    canvas_draw_image(canvas, home.frame, r, r);
}

/* a to b by k of 256, per channel */
HOT unsigned lerp(unsigned a, unsigned b, unsigned k) {
    const unsigned w[4] = { 256 - k, k, 0, 0 };
    return tap4(a, b, 0, 0, w);
}

/* n of what the caption counts, in t: "1 Song", "12 Songs"; 0: unknown, none. */
static int pane_count(char *t, unsigned size, unsigned n, const char *one, const char *many) {
    return !n ? 0 : tk_snprintf(t, size, n == 1 ? one : many, n);
}

/* The caption of the row's pane in t, its length. */
static int pane_caption(char *t, unsigned size) {
    unsigned at, n;
    switch (home.kind) {
    case PANE_NOW:
        queue_now(&at, &n);
        return pane_count(t, size, n, tr("%u Song"), tr("%u Songs"));
    case PANE_LIBRARY:
    case PANE_SHUFFLE:
        return pane_count(t, size, (unsigned)home.songs, tr("%u Song"), tr("%u Songs"));
    case PANE_COVERFLOW:
        return pane_count(t, size, (unsigned)home.albums, tr("%u Album"), tr("%u Albums"));
    case PANE_SETTINGS:
        return home.free_tenths ? tk_snprintf(t, size, tr("%u.%u GB Free"), home.free_tenths / 10,
                                              home.free_tenths % 10)
                                : 0;
    default:
        break;
    }
    return 0;
}

/* The pane a card (theme pane_card, Tether's Home): a card inset in the panel, card_radii
 * corners, in the pane's colour, showing what the selected row holds. Now Playing: the cover
 * across its top on the cover's colour, the title, artist and progress under it; the Library: the
 * four newest albums' Cover Flow covers two by two and the counts; the other rows an icon on a
 * tile, the row's name and a line under it. Final colours. */
#define CARD_TOP 6 /* the card's top in the panel */
#define CARD_END 8 /* its right and bottom margins */
#define CARD_R 14  /* its left corners; the right ones follow the glass's (card_radii) */
#define CARD_R_TOP 32
#define CARD_R_FOOT 72 /* the glass's 80 less the card's 8 from the panel's corner */
#define CARD_W (HOME_PW - CARD_END)
#define CARD_TILE ((CARD_W - 1) / 2) /* a Library cover: two across, a pixel apart */
#define CARD_PAD 12                  /* the text's left and bottom margins */
#define CARD_PAD_END 34              /* its right one, clear of the round foot */
#define CARD_BOX 60                  /* another row's tile, from CARD_BOX_Y, CARD_BOX_R corners */
#define CARD_BOX_R 17
#define CARD_BOX_Y 70
#define CARD_ICON 30 /* its icon (tools/art.py CARD_ICONS) */
/* the card's corners, top left clockwise: the right ones concentric with the glass */
static const unsigned char card_radii[4] = { CARD_R, CARD_R_TOP, CARD_R_FOOT, CARD_R };
/* home.pane.glass: the card a D from GLASS_X (the panel starts there), both right corners the
 * glass's own 8 px in, its contents centred. The Library's covers GLASS_TILE square two by two,
 * GLASS_GAP apart, a GLASS_ART square at GLASS_ART_X, GLASS_LIB_Y in the card, its corners
 * GLASS_LIB_R; Now Playing's cover as large at GLASS_NOW_Y, GLASS_NOW_R; the lines centred
 * GLASS_PAD in from the card's sides from GLASS_LIB_TEXT and GLASS_NOW_TEXT, then Now Playing's
 * bar GLASS_BAR_W wide at GLASS_BAR_X, GLASS_BAR_Y. Another row's tile and lines centred in it. */
#define GLASS_TILE 70
#define GLASS_GAP 2
#define GLASS_ART (2 * GLASS_TILE + GLASS_GAP)
#define GLASS_ART_X 23
#define GLASS_LIB_Y 46
#define GLASS_LIB_R 10
#define GLASS_NOW_Y 46
#define GLASS_NOW_R 8
#define GLASS_PAD 12
#define GLASS_LIB_TEXT 202
#define GLASS_NOW_TEXT 202
#define GLASS_BAR_X 34
#define GLASS_BAR_Y 252
#define GLASS_BAR_W 121
/* Under a bare crown (glass.c glass_bare) the D runs the screen's height, from GLASS_TOP to as far
 * from its foot, the bar painting its top (glass_bar) and the time and battery heading it
 * GLASS_HEAD_Y down (glass_head) */
#define GLASS_TOP 8
#define GLASS_HEAD_Y 14
static const unsigned char glass_radii[4] = { 16, 72, 72, 16 };
_Static_assert(GLASS_ART <= CARD_W, "the D's pictures fit the card's frames");
static int glass(void) { return theme()->pane_glass; }
/* the text, the second lines, the tile, a missing cover */
static const unsigned card_t1 = 0xf5f5f7, card_t2 = 0xa1a1a6, card_s3 = 0x36363b,
                      card_none = 0x1d1d20;

/* The cover at url, its middle square, box filtered into d (pitch texels a row), side texels
 * square; its colour (cover_ground) into *ground when asked. 0 when it doesn't load. Decoded once,
 * and let go after: the frame keeps it. */
static int card_cover(unsigned *d, int pitch, const char *url, int side, unsigned *ground) {
    static const unsigned char at[4][4] = BITMAP_RGBA_AT;
    unsigned bitmap[64]; /* bitmap_t: w @0, h @4, format @14 */
    if (!url || !*url || widget_load_image(home.art, url, bitmap)) return 0;
    unsigned w = bitmap[0], h = bitmap[1], format = ((unsigned short *)bitmap)[7] - 1u;
    const unsigned char *data =
        format < 4 && w && h && w <= 8192 && h <= 8192 ? bitmap_lock_buffer_for_read(bitmap) : 0;
    if (data) {
        unsigned s = w < h ? w : h, stride = bitmap_get_line_length(bitmap);
        box_filter(data + (h - s) / 2 * stride + (w - s) / 2 * 4, stride, at[format], s, s, d,
                   pitch, side, side);
        if (ground) *ground = cover_ground(data, at[format], w, h, stride);
        bitmap_unlock_buffer(bitmap);
    }
    widget_unload_image(home.art, bitmap);
    return data != 0;
}

/* side x n texels of d (pitch a row) in rgb */
static void card_fill(unsigned *d, int pitch, int side, int n, unsigned rgb) {
    for (int y = 0; y < n; ++y)
        for (int x = 0; x < side; ++x) d[y * pitch + x] = RGBA(rgb);
}

/* A corner texel i, j in from a square's corner rounded R: its share inside the arc, of 16 (sampled
 * 4 x 4) */
static unsigned corner_in(int R, int i, int j) {
    unsigned in = 0;
    for (int b = 0; b < 4; ++b)
        for (int a = 0; a < 4; ++a) {
            float dx = R - i - (a + .5f) / 4, dy = R - j - (b + .5f) / 4;
            in += dx * dx + dy * dy <= R * R;
        }
    return in;
}
/* The picture's top corners rounded as the card's, onto the panel's ground: each corner texel
 * toward ground by the share of it outside the arc. */
static void card_corners(unsigned *d, int pitch, unsigned ground) {
    for (int k = 0; k < 2; ++k)
        for (int y = 0; y < card_radii[k]; ++y)
            for (int x = 0; x < card_radii[k]; ++x) {
                unsigned *t = d + y * pitch + (k ? CARD_W - 1 - x : x);
                *t = lerp(RGBA(ground), *t, corner_in(card_radii[k], x, y) * 16);
            }
}

/* d's side texels square, pitch a row, each corner rounded R toward ground by the share of its
 * texel outside the arc */
static void round_square(unsigned *d, int pitch, int side, int R, unsigned ground) {
    for (int j = 0; j < R; ++j)
        for (int i = 0; i < R; ++i) {
            unsigned in = corner_in(R, i, j), *c[4];
            c[0] = d + j * pitch + i, c[1] = d + j * pitch + side - 1 - i;
            c[2] = d + (side - 1 - j) * pitch + i, c[3] = d + (side - 1 - j) * pitch + side - 1 - i;
            for (int k = 0; k < 4; ++k) *c[k] = lerp(RGBA(ground), *c[k], in * 16);
        }
}

/* frame (made CARD_W square once) drawn again when key changes: 1 while it holds a picture */
static int card_frame(void **frame, unsigned *at, unsigned key, unsigned **d, int *pitch) {
    if (!*frame) *frame = opaque_frame(CARD_W, CARD_W, 1);
    if (!*frame || key == *at) return *frame != 0;
    *d = (unsigned *)bitmap_lock_buffer_for_write(*frame);
    *pitch = *d ? (int)(bitmap_get_line_length(*frame) / 4) : 0;
    if (*d) *at = key;
    return *d != 0;
}

/* Now Playing's picture: the cover, or a missing cover's tile; now_ground the cover's colour. The
 * D's (glass) GLASS_ART square, rounded onto that colour, or the card's with none; else its top
 * corners rounded onto the panel's black. */
static void card_now_frame(void) {
    unsigned *d = 0, g = 0, D = (unsigned)glass(), side = D ? GLASS_ART : CARD_W;
    int pitch = 0;
    if (!card_frame(&home.card_now, &home.now_key, home.key ^ D << 30, &d, &pitch) || !d) return;
    home.now_ground = card_cover(d, pitch, home.card_url, (int)side, &g) ? g | 0xff000000u : 0;
    if (!home.now_ground) card_fill(d, pitch, (int)side, (int)side, card_none);
    if (D)
        round_square(d, pitch, GLASS_ART, GLASS_NOW_R,
                     home.now_ground ? home.now_ground & 0xffffff : theme()->home_pane.rgb[0]);
    else
        card_corners(d, pitch, 0);
    bitmap_unlock_buffer(home.card_now);
}

/* The Library's picture: the newest albums' covers, two by two, the ground between them; the D's
 * (glass) GLASS_ART square on the card's colour, its corners rounded onto it, else on the panel's
 * black */
static void card_lib_frame(void) {
    int D = glass(), side = D ? GLASS_ART : CARD_W, tile = D ? GLASS_TILE : CARD_TILE;
    unsigned *d = 0,
             key = hash_bytes(FNV_SEED, (const unsigned char *)home.newest, sizeof home.newest) ^
                   home.have << 1 ^ (unsigned)D << 30,
             ground = D ? theme()->home_pane.rgb[0] : 0;
    int pitch = 0;
    if (!card_frame(&home.card_lib, &home.lib_key, key, &d, &pitch) || !d) return;
    card_fill(d, pitch, side, side, ground);
    for (int i = 0; i < 4; ++i) {
        unsigned *at = d + i / 2 * (D ? side - tile : tile + 1) * pitch + i % 2 * (side - tile);
        char url[600] = "file://";
        art_path(url + 7, home.newest[i], "");
        if (!(home.have >> i & 1) || !card_cover(at, pitch, url, tile, 0))
            card_fill(at, pitch, tile, tile, card_none);
    }
    if (D)
        round_square(d, pitch, GLASS_ART, GLASS_LIB_R, ground);
    else
        card_corners(d, pitch, ground);
    bitmap_unlock_buffer(home.card_lib);
}

/* text (UTF-8) in face at px in rgb, its line box x, y, w, h: from its left, or centred; cut with
 * an ellipsis to fit w */
static void card_text(canvas_t *canvas, const char *face, const char *text, const int *box,
                      unsigned px, unsigned rgb, int centred) {
    unsigned s[96], n = wide_text(s, sizeof s / sizeof *s, text ? text : "");
    if (!n) return;
    canvas_set_font(canvas, face, px);
    while (n > 1 && canvas_measure_text(canvas, s, n) > box[2]) s[--n - 1] = 0x2026;
    s[n] = 0;
    int w = (int)(canvas_measure_text(canvas, s, n) + 1.5f);
    int r[4] = { centred ? box[0] + (box[2] - w) / 2 : box[0], box[1], w, box[3] }; /* rect_t */
    final_text(canvas, face, s, r, px, 0xff000000u | rgb);
}

/* Lines up from the card's foot at CARD_PAD: a title 15 px bold, then 13 px lines in t2 (an
 * empty one left out), a 3 px gap before each; bar more px under them (Now Playing's progress). */
static void card_lines(canvas_t *canvas, const rect_t *card, const char *const *lines, int n,
                       int bar) {
    int h = 18, y;
    for (int i = 1; i < n; ++i) h += lines[i] && *lines[i] ? 19 : 0;
    y = card->y + card->h - CARD_PAD - bar - h;
    int box[4] = { card->x + CARD_PAD, y, card->w - CARD_PAD - CARD_PAD_END, 18 };
    card_text(canvas, "bold", lines[0], box, 15, card_t1, 0);
    for (int i = 1; i < n; ++i)
        if (lines[i] && *lines[i]) {
            box[1] += box[3] + 3, box[3] = 16;
            card_text(canvas, (const char *)0, lines[i], box, 13, card_t2, 0);
        }
}

/* "1 album" or "12 albums" into t, "" for 0 (unknown) */
static const char *card_count(char *t, unsigned size, int n, const char *one, const char *many) {
    *t = 0;
    if (n > 0) tk_snprintf(t, size, n == 1 ? one : many, (unsigned)n);
    return t;
}

/* A card icon (tools/art.py CARD_ICONS), centred on cx, cy */
static void card_icon(canvas_t *canvas, const char *icon, int cx, int cy) {
    unsigned bitmap[64]; /* bitmap_t */
    char art[40];
    tk_snprintf(art, sizeof art, FLAT_ART "card_%s", icon);
    if (widget_load_image(home.art, art, bitmap)) return;
    int src[4] = { 0, 0, (int)bitmap[0], (int)bitmap[1] },
        dst[4] = { cx - src[2] / 2, cy - src[3] / 2, src[2], src[3] };
    canvas_draw_image(canvas, bitmap, src, dst);
}

/* That texel in each corner of d, side texels square, pitch a row */
static void corner_texels(unsigned *c[4], unsigned *d, int pitch, int side, int i, int j) {
    c[0] = d + j * pitch + i, c[1] = d + j * pitch + side - 1 - i;
    c[2] = d + (side - 1 - j) * pitch + i, c[3] = d + (side - 1 - j) * pitch + side - 1 - i;
}

/* album_page.c's head card and the hold sheet's head (queue_menu.c): the album of key's Cover Flow
 * cover, side px square at x, y, its corners rounded R onto ground; a missing cover's tile with the
 * note. The picture is made once a key and kept, one for each of two sizes. */
static struct {
    void *frame;
    unsigned at;
    int side, have;
} sq[2] __attribute__((section(".scratch")));
void coverflow_cover_paint(canvas_t *canvas, unsigned key, int x, int y, int side, int R,
                           unsigned ground) {
    unsigned *d = 0;
    __typeof__(&sq[0]) q = &sq[sq[0].frame && sq[0].side != side]; /* the first, or its own */
    if (q->frame && q->side != side) bitmap_destroy(q->frame), q->frame = 0;
    if (!q->frame) q->frame = opaque_frame(side, side, 1), q->side = side, q->at = 0;
    unsigned at = key ^ ground ^ (unsigned)R << 24;
    if (q->frame && (at != q->at || !at) &&
        (d = (unsigned *)bitmap_lock_buffer_for_write(q->frame))) {
        int pitch = (int)(bitmap_get_line_length(q->frame) / 4);
        char url[600] = "file://";
        art_path(url + 7, key, "");
        q->have = key && !access(url + 7, 0) && card_cover(d, pitch, url, side, 0);
        if (!q->have) card_fill(d, pitch, side, side, card_none);
        for (int j = 0; j < R; ++j) /* each corner texel toward the ground by its share outside */
            for (int i = 0; i < R; ++i) {
                unsigned in = corner_in(R, i, j), *c[4];
                corner_texels(c, d, pitch, side, i, j);
                for (int k = 0; k < 4; ++k) *c[k] = lerp(RGBA(ground), *c[k], in * 16);
            }
        bitmap_unlock_buffer(q->frame);
        q->at = at;
    }
    int src[4] = { 0, 0, side, side }, dst[4] = { x, y, side, side };
    if (q->frame && q->at == at) canvas_draw_image(canvas, q->frame, src, dst);
    if (!q->have) card_icon(canvas, "songs", x + side / 2, y + side / 2);
}

/* podcasts.c's covers: the picture at url (file://), side px square, its corners rounded R into
 * transparency, so it lies on any ground: a bitmap of its own (bitmap_destroy), 0 when it doesn't
 * load. */
void *cover_tile(const char *url, int side, int R) {
    void *b = bitmap_create_ex((unsigned)side, (unsigned)side, (unsigned)side * 4, 1);
    unsigned *d = b ? (unsigned *)bitmap_lock_buffer_for_write(b) : 0;
    int pitch = d ? (int)(bitmap_get_line_length(b) / 4) : 0,
        ok = d && card_cover(d, pitch, url, side, 0);
    for (int j = 0; ok && j < R; ++j)
        for (int i = 0; i < R; ++i) {
            unsigned in = corner_in(R, i, j), *c[4];
            corner_texels(c, d, pitch, side, i, j);
            for (int k = 0; k < 4; ++k)
                *c[k] = (*c[k] & 0xffffffu) | (in < 16 ? in * 16 : 255u) << 24;
        }
    if (d) bitmap_unlock_buffer(b);
    if (b && !ok) bitmap_destroy(b), b = 0;
    return b;
}
/* A card icon (tools/art.py CARD_ICONS) px square, its middle at cx, cy */
void cover_icon(canvas_t *canvas, const char *icon, int cx, int cy, int px) {
    unsigned bitmap[64]; /* bitmap_t */
    char art[40];
    tk_snprintf(art, sizeof art, FLAT_ART "card_%s", icon);
    if (widget_load_image(home.art, art, bitmap)) return;
    int src[4] = { 0, 0, (int)bitmap[0], (int)bitmap[1] },
        dst[4] = { cx - px / 2, cy - px / 2, px, px };
    canvas_draw_image(canvas, bitmap, src, dst);
}

/* Now Playing's progress, px of CARD_W - CARD_PAD - CARD_PAD_END, or of the D's GLASS_BAR_W */
static int card_bar(void) {
    int sec = 0, total = 0, w = glass() ? GLASS_BAR_W : CARD_W - CARD_PAD - CARD_PAD_END;
    mclGetPlayTime(&sec, &total);
    return total > 0 && sec > 0 ? (sec < total ? sec : total) * w / total : 0;
}

/* The D's lines (glass): n of them centred in the card from y in it, the first 15 px bold, then 13
 * px in t2 (an empty one left out), 3 px apart */
static void glass_lines(canvas_t *canvas, const rect_t *card, int y, const char *const *lines,
                        int n) {
    int box[4] = { card->x + GLASS_PAD, card->y + y, card->w - 2 * GLASS_PAD, 18 };
    card_text(canvas, "bold", lines[0], box, 15, card_t1, 1);
    for (int i = 1; i < n; ++i)
        if (lines[i] && *lines[i]) {
            box[1] += box[3] + 3, box[3] = 16;
            card_text(canvas, (const char *)0, lines[i], box, 13, card_t2, 1);
        }
}

static void card_now(canvas_t *canvas, const rect_t *card) {
    unsigned at, n;
    void *r = queue_now(&at, &n);
    const char *title = now_tag(r, REC_TITLE), *artist = now_tag(r, REC_ARTIST);
    int D = glass(), side = D ? GLASS_ART : CARD_W;
    card_now_frame();
    if (home.now_ground)
        corners_fill(canvas, card, home.now_ground & 0xffffff, D ? glass_radii : card_radii);
    int src[4] = { 0, 0, side, side },
        dst[4] = { card->x + (D ? GLASS_ART_X : 0), card->y + (D ? GLASS_NOW_Y : 0), side, side };
    if (home.card_now && home.now_key == (home.key ^ (unsigned)D << 30))
        canvas_draw_image(canvas, home.card_now, src, dst);
    if (!home.now_ground) /* no cover: the note on a missing cover's tile */
        card_icon(canvas, "songs", dst[0] + side / 2, dst[1] + side / 2);
    const char *lines[2] = { title && tk_strcmp(title, "(null)") ? title : "",
                             artist && tk_strcmp(artist, "(null)") ? artist : "" };
    if (D)
        glass_lines(canvas, card, GLASS_NOW_TEXT, lines, 2);
    else
        card_lines(canvas, card, lines, 2, 13);
    int y = D ? card->y + GLASS_BAR_Y : card->y + card->h - CARD_PAD - 3,
        w = D ? GLASS_BAR_W : card->w - CARD_PAD - CARD_PAD_END,
        x = card->x + (D ? GLASS_BAR_X : CARD_PAD);
    home.bar = card_bar();
    canvas_set_fill_color(canvas, (RGBA(card_t1) & 0xffffffu) | 0x33000000u);
    canvas_fill_rect(canvas, x, y, w, 3);
    canvas_set_fill_color(canvas, RGBA(card_t1));
    if (home.bar) canvas_fill_rect(canvas, x, y, home.bar, 3);
}

static void card_lib(canvas_t *canvas, const rect_t *card) {
    char albums[48], songs[48];
    int D = glass(), side = D ? GLASS_ART : CARD_W;
    card_lib_frame();
    int src[4] = { 0, 0, side, side },
        dst[4] = { card->x + (D ? GLASS_ART_X : 0), card->y + (D ? GLASS_LIB_Y : 0), side, side };
    if (home.card_lib) canvas_draw_image(canvas, home.card_lib, src, dst);
    const char *lines[2] = {
        *card_count(albums, sizeof albums, home.albums, tr("%u album"), tr("%u albums"))
            ? albums
            : tr("Library"),
        card_count(songs, sizeof songs, home.songs, tr("%u song"), tr("%u songs"))
    };
    if (D)
        glass_lines(canvas, card, GLASS_LIB_TEXT, lines, 2);
    else
        card_lines(canvas, card, lines, 2, 0);
}

/* Another row's icon (tools/art.py CARD_ICONS), name and line, into *icon, name and line */
static const char *card_info(int kind, const char **icon, char *line, unsigned size) {
    /* the Shortcut's values' icons, by its stored value (theme_engine.c shortcut_names) */
    static const char *const shortcuts[] = { "apps",     "artist",  "albums", "heart",
                                             "heart",    "shuffle", "apps",   "playlist",
                                             "podcasts", "book",    "apps",   "apps" };
    *line = 0;
    switch (kind) {
    case PANE_COVERFLOW:
        *icon = "coverflow";
        card_count(line, size, home.albums, tr("%u album, cover by cover"),
                   tr("%u albums, cover by cover"));
        return tr("Cover Flow");
    case PANE_SETTINGS:
        *icon = "gear";
        tk_snprintf(line, size, "%s", tr("Sound, display, Wi-Fi"));
        return tr("Settings");
    case PANE_SOUND:
        *icon = "speaker";
        tk_snprintf(line, size, "%s", tr("EQ, gain, gapless, crossfade"));
        return tr("Sound");
    case PANE_SET_LIBRARY:
        *icon = "albums";
        card_count(line, size, home.albums, tr("%u album, Cover Flow, folders"),
                   tr("%u albums, Cover Flow, folders"));
        if (!*line) tk_snprintf(line, size, "%s", tr("Artists, folders, Cover Flow"));
        return tr("Library");
    case PANE_DISPLAY:
        *icon = "sun";
        tk_snprintf(line, size, "%s", tr("Brightness, Night Shift, Home"));
        return tr("Display");
    case PANE_CONTROLS:
        *icon = "wheel";
        tk_snprintf(line, size, tr("Lock: %s"), tr(lock_names[lock_choice()]));
        return tr("Controls");
    case PANE_CONNECT:
        *icon = "wifi";
        tk_snprintf(line, size, "%s", tr("Wi-Fi, Bluetooth"));
        return tr("Connections");
    case PANE_SYSTEM:
        *icon = "gear";
        if (home.free_tenths)
            tk_snprintf(line, size, tr("%u.%u GB free"), home.free_tenths / 10,
                        home.free_tenths % 10);
        else
            tk_snprintf(line, size, "%s", tr("Power, date, update"));
        return tr("System");
    case PANE_FOLDER:
        *icon = "folder";
        tk_snprintf(line, size, "%s", tr("Every file on the card"));
        return tr("Folder");
    case PANE_SHUFFLE:
        *icon = "shuffle";
        card_count(line, size, home.songs, tr("%u song"), tr("%u songs"));
        return tr("Shuffle");
    default:
        break;
    }
    int s = shortcut();
    *icon = shortcuts[(unsigned)s < sizeof shortcuts / sizeof *shortcuts ? s : 0];
    if (s == 8 && home.shows < 0) /* Podcasts */
        tk_snprintf(line, size, "%s", tr("No Podcasts folder"));
    else if (s == 8)
        card_count(line, size, home.shows, tr("%u show"), tr("%u shows"));
    else if (s == 5) /* Shuffle */
        card_count(line, size, home.songs, tr("%u song"), tr("%u songs"));
    else if (s == 2) /* Albums */
        card_count(line, size, home.albums, tr("%u album"), tr("%u albums"));
    return tr(ipod_home_shortcut());
}

static void card_other(canvas_t *canvas, const rect_t *card) {
    char line[80];
    const char *icon = "apps", *name = card_info(home.kind, &icon, line, sizeof line);
    /* the D's (glass): the tile, name and line as one block, centred down the card */
    int top = glass() ? (card->h - (CARD_BOX + 14 + 18 + 3 + 16)) / 2 : CARD_BOX_Y;
    rect_t tile = { card->x + (card->w - CARD_BOX) / 2, card->y + top, CARD_BOX, CARD_BOX };
    round_fill(canvas, &tile, card_s3, CARD_BOX_R);
    card_icon(canvas, icon, tile.x + CARD_BOX / 2, tile.y + CARD_BOX / 2);
    int box[4] = { card->x + CARD_PAD, tile.y + CARD_BOX + 14, card->w - 2 * CARD_PAD, 18 };
    card_text(canvas, "bold", name, box, 15, card_t1, 1);
    box[1] += 18 + 3, box[3] = 16;
    card_text(canvas, (const char *)0, line, box, 13, card_t2, 1);
}

/* The card on the panel's black */
static void home_card(canvas_t *canvas, int x, int y, int w, int h) {
    int tall = glass() && glass_bare();
    rect_t card = { x, y + CARD_TOP, w - CARD_END, h - CARD_TOP - CARD_END };
    if (tall) /* from the screen's GLASS_TOP, over the bar's foot */
        card.y = y - (320 - client_h()) + GLASS_TOP, card.h = 320 - 2 * GLASS_TOP;
    canvas_set_fill_color(canvas, RGBA(0));
    canvas_fill_rect(canvas, x, y, w, h);
    corners_fill(canvas, &card, theme()->home_pane.rgb[0], glass() ? glass_radii : card_radii);
    if (home.kind == PANE_NOW)
        card_now(canvas, &card);
    else if (home.kind == PANE_LIBRARY)
        card_lib(canvas, &card);
    else
        card_other(canvas, &card);
    if (tall)
        glass_head(canvas, home.art, card.x + card.w / 2, card.y + GLASS_HEAD_Y, home_pane_rgb(), 1,
                   0);
}

/* The D's colour as it paints now: Now Playing's cover's, else the pane's */
unsigned home_pane_rgb(void) {
    return home.kind == PANE_NOW && home.now_ground ? home.now_ground & 0xffffff
                                                    : theme()->home_pane.rgb[0];
}

/* Split's panel in the theme's home_pane: the card (pane_card), else the stops, the row's image
 * (pane_art) and its caption, quiet in the system's face, final. */
void home_pane_paint(canvas_t *canvas, int x, int y, int w, int h) {
    const theme_t *T = theme();
    unsigned fill = (unsigned)I(P(canvas, CANVAS_LCD), LCD_FILL_COLOR), bitmap[64]; /* bitmap_t */
    if (T->pane_card) {
        home_card(canvas, x, y, w, h);
        canvas_set_fill_color(canvas, fill);
        return;
    }
    paint_stops(canvas, x, y, w, h, &T->home_pane);
    char name[40];
    if (!widget_load_image(home.art, pane_art(home.kind, name, sizeof name), bitmap)) {
        int note = home.kind <= PANE_SHUFFLE;
        int src[4] = { 0, 0, (int)bitmap[0], (int)bitmap[1] },
            dst[4] = { x + (note ? T->pane_note_x : T->pane_icon_x),
                       y + (note ? T->pane_note_y : T->pane_icon_y), src[2], src[3] };
        canvas_draw_image(canvas, bitmap, src, dst);
    }
    char t[80]; /* "%u Albums" in any language */
    if (pane_caption(t, sizeof t) > 0) {
        unsigned s[40];
        wide_text(s, 40, t);
        int box[4] = { x, y + T->pane_count_y, T->pane_count_w, 24 }; /* rect_t */
        final_text(canvas, (const char *)0, s, box, T->pane_count_px, 0xff000000u | FLAT_QUIET);
    }
    canvas_set_fill_color(canvas, fill);
}

/* A paint can't invalidate (AWTK drops it with the frame), so the frame after. */
static int pane_after(const void *unused) {
    home.pane_timer = 0;
    pane_invalidate();
    return 0; /* RET_REMOVE */
}

/* The row now highlighted on Home's surface: the pane follows it. No I/O: its image is in the image
 * cache (home_counts) and its caption in home. On a wheel move (painting 0) the pane joins the
 * row's frame; a paint catches every other way a row changes (Return's first row, a tap, a list
 * sliding in). Names are compared only when the row changes. */
void coverflow_home_row(widget_t *surface, widget_t *row, int id, int painting) {
    if (row == home.row || !home.art || !theme()->pane_icon_x) return;
    home.row = row;
    void *list = P(surface, W_PARENT);
    const char *name = widget_get_prop_str(row, "name", "");
    int kind = PANE_LIBRARY;
    if (list == home.sets) { /* a category, by its row's place among the shown */
        static const char *const sets[] = { "img_playset",     "img_setlibrary", "img_setdisplay",
                                            "img_setcontrols", "img_setconnect", "img_sysset" };
        kind = PANE_SETTINGS;
        for (unsigned i = 0; i < sizeof sets / sizeof *sets; ++i)
            if (!tk_strcmp(name, sets[i])) kind = PANE_SOUND + (int)i;
    } else if (!tk_strcmp(name, "img_shortcut")) {
        /* the Shortcut row: the Podcasts and Audiobooks folders, Folder's icon; the card's, what
         * the Shortcut opens */
        const char *s = ipod_home_shortcut();
        kind = theme()->pane_card                                         ? PANE_SHORTCUT
               : !tk_strcmp(s, "Shuffle")                                 ? PANE_SHUFFLE
               : !tk_strcmp(s, "Podcasts") || !tk_strcmp(s, "Audiobooks") ? PANE_FOLDER
                                                                          : PANE_LIBRARY;
    } else {
        static const char *const names[] = { "img_playing",    "img_library", 0,
                                             "img_cover_flow", "img_folder",  "img_settings" };
        _Static_assert(sizeof names / sizeof *names == PANE_SETTINGS + 1, "a name per kind");
        for (unsigned i = 0; i < sizeof names / sizeof *names; ++i)
            if (names[i] && !tk_strcmp(name, names[i])) kind = (int)i;
    }
    if (kind == home.kind) return;
    home.kind = kind;
    if (painting)
        rearm(&home.pane_timer, pane_after, 0);
    else
        pane_invalidate();
}

#define PANE_COUNT_MS 400  /* once Home has slid back */
#define PANE_BOOT_MS 1500  /* once boot's first paints are over */
#define PANE_READ_MS 60000 /* the card's I/O, at most this often */
/* The card's four newest albums (home_card): each album's art track (ALBUM_TRACK, as Cover Flow
 * lists it) by its newest song, then that track's row for the artist Cover Flow keys its cover by
 * (album_key). A file two rows share (a CUE image's) answers twice: the key once. */
#define NEWEST_SQL                                                                                 \
    "select s.songer,s.album from (select " ALBUM_TRACK " u,max(time_create) t from songtable "    \
    "where " MUSIC_WHERE " and ifnull(album,'')<>''" ALBUM_GROUP " order by t desc limit 8) n "    \
    "join songtable s on s.fileurl=n.u order by n.t desc"
static int newest_row(void *ctx, int n, char **v, char **c) {
    unsigned key = n == 2 && v[1] ? tags_key(v[0], v[1]) : 0;
    for (unsigned i = 0; key && i < 4; ++i)
        if (home.got_newest[i] == key || !home.got_newest[i]) {
            home.got_newest[i] = key;
            break;
        }
    return 0;
}

/* Which newest albums have their Cover Flow cover by now (Cover Flow's open makes them): their
 * picture is drawn again when that changes. */
static void card_have(void) {
    unsigned have = 0;
    char path[512];
    for (unsigned i = 0; i < 4; ++i)
        have |= (unsigned)(home.newest[i] && !access(art_path(path, home.newest[i], ""), 0)) << i;
    if (have != home.have) home.have = have, pane_invalidate();
}

/* The two counts, a whole library's grouping among them, take seconds on a large one: off the UI
 * thread, and home_counts publishes them. -1: no answer. The card's newest albums too (got_new
 * 1 once read; home_counts asks only then). */
static void *count_worker(void *unused) {
    if (home.got_new) {
        memset(home.got_newest, 0, sizeof home.got_newest);
        home.got_new = era_sql(NEWEST_SQL, newest_row, 0) ? 1 : -1;
    }
    home.got_songs = library_count("select count(*) from songtable where " MUSIC_WHERE);
    /* the Artists list's rows: a song's album artist, else its artist (navigation.c) */
    home.got_artists = home.want_artists ? library_count("select count(distinct ifnull(nullif("
                                                         "albumsonger,''),ifnull(songer,''))) from "
                                                         "songtable where " MUSIC_WHERE)
                                         : -1;
    /* Coverflow's rows: a row per album, and one for all the songs with no album */
    if (home.got_albums < 0)
        home.got_albums = library_count("select sum(e=0)+max(e) from (select ifnull(album,'')='' e "
                                        "from songtable where " MUSIC_WHERE ALBUM_GROUP ")");
    home.counting = 2;
    return 0;
}

/* The pane's captions and images, once Home's window is back on top and after boot: not on a wheel
 * move, and at most one query per library change, or per Home after one that failed. A scan
 * running: the counts it will change are unknown, and this looks again until it ends. ponytail:
 * home_pane_read's card I/O stays on the UI thread at most once a PANE_READ_MS, so the free space
 * can lag that long. */
static int home_counts(const void *unused) {
    int answered = home.counting == 2;
    if (answered) {
        pthread_join(home.count_thread, 0);
        home.counting = 0;
        home.counted = home.got_songs >= 0 && home.got_albums >= 0;
        if (home.counted) home.songs = home.got_songs, home.albums = home.got_albums;
        home.artists = home.counted && home.got_artists > 0 ? home.got_artists : 0;
        if (home.got_new > 0) memcpy(home.newest, home.got_newest, sizeof home.newest);
        pane_invalidate();
    }
    if (home.counting) return 8; /* RET_REPEAT */
    card_have();
    unsigned gen = library_gen;
    if (library_scanning()) {
        if (home.songs || home.albums) pane_invalidate();
        home.songs = home.albums = home.artists = home.counted = 0;
        return 8;
    }
    if (gen != home.asked || (!home.counted && !answered)) {
        home.asked = gen;
        /* Coverflow's own list when it has one */
        home.got_albums = cf.stock && !cf.scoped && cf.albums_gen == gen && !stock_dups
                              ? (int)deque_size(cf.stock)
                              : -1;
        home.counting = 1;
        home.got_new = theme()->pane_card; /* the worker reads no theme */
        home.want_artists = theme()->lib_tiles;
        if (!pthread_create(&home.count_thread, 0, count_worker, 0)) return 8;
        home.counting = 0;
    }
    home.count_timer = 0;
    unsigned now = time_now_ms();
    if (!home.pane_read || now - home.pane_read >= PANE_READ_MS) {
        home.pane_read = now | 1;
        home_pane_read(&home.free_tenths);
        if (theme()->pane_card) home.shows = home_podcast_shows();
        unsigned bitmap[64]; /* bitmap_t: decoded once, so no row's first show reads it */
        char name[40];
        for (unsigned i = 0; i < sizeof pane_icons / sizeof *pane_icons; ++i)
            widget_load_image(home.art, pane_art(i, name, sizeof name), bitmap);
        pane_invalidate();
    }
    return 0;
}

static int home_foreground(void *ctx, event_t *event) {
    rearm(&home.count_timer, home_counts, PANE_COUNT_MS);
    home.row = 0; /* the pane's kind again: Settings may have changed the Shortcut */
    return 0;
}

/* The player's cover, else the Coverflow cache of the track's album (now_tag), else the theme's
 * pane or the placeholder. The player's files belong to the track whose path it copies to
 * g_lastcover_url after writing them, so right after a track change they count only once that is
 * this track. Runs whenever a window or the status bar paints (at least once a second), for Home
 * in Split, and reloads only when the track, the cover it can use or its parsed tags change;
 * home_repaint then shows the new art whole. */
void coverflow_home_art(widget_t *top) {
    if (!home.art || top != home.win || !widget_get_visible(home.art)) return;
    if (!home.drift && drift_live()) {
        home.drift_last = time_now_ms();
        home.drift = timer_add(home_drift, (void *)0, DRIFT_TICK_MS);
    }
    unsigned pos, n;
    void *r = queue_now(&pos, &n);
    const char *path = r ? P(r, REC_PATH) : (void *)0;
    const char *cover;
    unsigned char type = now_cover(r, &cover);
    unsigned album = tags_key(now_tag(r, REC_ARTIST), now_tag(r, REC_ALBUM));
    unsigned key = hash_bytes(hash_bytes(fnv(FNV_SEED, (const unsigned char *)path), &type, 1),
                              (const unsigned char *)&album, sizeof(album)) ^
                   now_cover_written(cover);
    /* a card's progress: the pane again, the frame after, once the bar has moved a pixel */
    if (theme()->pane_card && home.kind == PANE_NOW && card_bar() != home.bar)
        rearm(&home.pane_timer, pane_after, 0);
    if (key == home.key) return;
    home.key = key;
    home.pane = 0;
    char url[600] = "file://";
    if (r) art_path(url + 7, album, "");
    unsigned size[2] = { 0, 0 };
    int ch = client_h(), fw = HOME_PW, fh = ch;
    home.tw = 0;
    const char *src = cover;
    /* the player writes every track's cover to the same file: drop AWTK's cached bitmap of the
     * last track's, or the new track shows it (Enlarged Art does the same) */
    if (cover) image_manager_unload_bitmap_by_name(image_manager(), cover);
    if (theme()->pane_card) { /* home_card draws the cover on its card, the whole panel */
        tk_snprintf(home.card_url, sizeof home.card_url, "%s",
                    cover                      ? cover
                    : r && !access(url + 7, 0) ? url
                                               : "");
        image_base_set_image(home.art, "");
        home.pane = 1;
        widget_move_resize(home.art, pane_x(), 0, 375 - pane_x(), ch);
        rearm(&home.repaint, home_repaint, 0);
        return;
    }
    int pans = cover ? home_tex(cover) : -1;
    if (pans < 0 && r) pans = home_tex(url), src = url;
    if (pans > 0) {
        image_base_set_image(home.art, ""); /* home_paint draws it */
    } else {
        int shown = pans == 0 && image_show(home.art, src, size);
        if (!shown && theme()->home_pane.n) {
            image_base_set_image(home.art, ""); /* home_pane_paint draws it, the whole panel */
            home.pane = 1;
        } else {
            /* still, sized to the image's fit and centred, so the native fill draws it whole and
             * the clip crops it evenly */
            if (!shown && !image_show(home.art, HOME_PLACEHOLDER, size))
                image_base_set_image(home.art, HOME_PLACEHOLDER);
            home_fit(size[0], size[1], &fw, &fh);
        }
    }
    widget_move_resize(home.art, HOME_SPLIT_W + (HOME_PW - fw) / 2, (ch - fh) / 2, fw, fh);
    rearm(&home.repaint, home_repaint, 0);
}

/* The art paints only inside its panel and the lists only left of it, so a sliding list
 * never covers the art: ringnav_paint_bg narrows the canvas clip (screen coordinates; the canvas
 * origin is the widget's) before stock draws it, and ringnav_paint puts the old clip back after its
 * children, the pan's frame painted inside it first. */
void coverflow_home_clip(widget_t *w, canvas_t *canvas, int begin) {
    if (!w || (w != home.art && w != home.list && w != home.sets)) return;
    if (!begin) {
        int covers = pane_covers();
        if (w == home.art && covers && home.tw) home_paint(canvas);
        /* The art's box is the image's fit, so the panel's edge and rows are measured from it. */
        else if (w == home.art && !covers)
            home_pane_paint(canvas, pane_x() - I(w, W_X), -I(w, W_Y), 375 - pane_x(), client_h());
        if (home.clipped) canvas_set_clip_rect(canvas, home.clip);
        home.clipped = 0;
        return;
    }
    int clip[4], art = w == home.art, x = pane_x(), pane = widget_get_visible(home.art) ? x : 375;
    clip_within(canvas, home.clip, clip, I(canvas, CANVAS_X) - I(w, W_X) + (art ? x : 0),
                I(canvas, CANVAS_Y) - I(w, W_Y) + (art ? 0 : I(w, W_Y)), art ? 375 - x : pane,
                art ? client_h() : I(w, W_H));
    canvas_set_clip_rect(canvas, clip);
    home.clipped = 1;
}

/* Whether w is in one of Home's menus (navigation.c paint_caps draws their labels). */
int coverflow_home_owns(widget_t *w) {
    for (; w && home.list; w = P(w, W_PARENT))
        if (w == home.list || w == home.sets) return 1;
    return 0;
}

/* A menu's list and its rows HOME_SPLIT_W wide; labels start at x and end end before the row's
 * edge, in the theme's Home size (paint_caps draws them). */
static void home_width(widget_t *w, int x, int end, int depth) {
    widget_move_resize(w, I(w, W_X), depth ? I(w, W_Y) : theme()->home_top, HOME_SPLIT_W,
                       I(w, W_H));
    for (unsigned i = 0, n = widget_count_children(w); i < n; ++i) {
        widget_t *child = widget_get_child(w, i);
        if (!tk_strcmp(widget_get_type(child), "hscroll_label")) {
            widget_move_resize(child, x, I(child, W_Y), HOME_SPLIT_W - x - end, I(child, W_H));
            theme_font(child, ROLE_HOME, -1);
        } else
            home_width(child, x, end, depth + 1);
    }
}

/* Shown, or hidden and taking no taps: hidden widgets keep theirs. */
void home_show(widget_t *w, int on) {
    widget_set_visible(w, on, 0);
    widget_set_sensitive(w, on);
}

/* Home is Split: the list halves the screen, the art in the right panel. Now Playing with no song
 * loaded (queue_loaded, as an iPod's), the Shortcut set to None and Folder hidden in Appearance are
 * restacked last, as the native layout includes hidden rows, and made insensitive, as hidden rows
 * keep their taps. Now Playing's row moves the list's count and selection with it (list_row_show):
 * it comes and goes while Home shows (bar_sync). */
void coverflow_home_layout(void) {
    const theme_t *T = theme();
    /* The art goes back to the panel; Split's next paint resumes the pan. */
    stop_timer(&home.drift);
    if (!home.list) return;
    /* Now Playing, Folder and the Shortcut in their places (HOME_ROWS), then the hidden ones last,
     * as the native layout includes hidden rows; hidden, they take no taps (the Shortcut would take
     * Settings'). */
    static const char *const rows[] = { "btn_playing", "btn_folder", "btn_shortcut" };
    /* a theme's Shortcut after the Library, before Cover Flow */
    const unsigned char at[] = { 0, 3, T->home_shortcut_up ? 2 : 4 };
    int shown[] = { home.playing = queue_loaded(),
                    !pod_value(POD_HIDE_FOLDER) && !T->home_no_folder, ipod_home_shown() };
    for (int pass = 0; pass < 2; ++pass)
        for (int i = 0; i < 3; ++i) {
            widget_t *row = widget_lookup(home.list, rows[i], 1); /* not the carousel's cards */
            if (!row || (pass && shown[i])) continue;
            widget_restack(row, pass ? 5 : at[i]);
            if (!i && !pass) list_row_show(row, shown[i]); /* in its place: the selection's row */
            home_show(row, shown[i]);
        }
    if (widget_lookup(home.win, "btn_shortcut", 1))
        widget_set_text_utf8(widget_lookup(home.win, "label_shortcut", 1),
                             tr(ipod_home_shortcut()));
    int x = T->home_text_x, end = T->home_label_end[0];
    home_width(home.list, x, end, 0);
    if (home.sets) home_width(home.sets, x, end, 0);
    home_menu_layout(home.list, 1, 0); /* home.rows.glass: on the glass's curve */
    home_menu_layout(home.sets, 1, 1); /* ... and the Settings list */
    widget_move_resize(home.art, pane_x(), 0, 375 - pane_x(), client_h());
    widget_set_visible(home.art, 1, 0);
    home.key = ~0u; /* Split shows the current cover again, next frame if laid out mid-paint */
    rearm(&home.repaint, home_repaint, 0);
}

/* Whether the Shortcut row's label still reads the Shortcut: a language change re-translates its
 * tr_text ("Shortcut") over what coverflow_home_layout wrote (a fresh Q2's language page). */
static int shortcut_label_stale(void) {
    widget_t *label = home.win ? widget_lookup(home.win, "label_shortcut", 1) : (widget_t *)0;
    char now[64] = "";
    if (!label || widget_get_text_utf8(label, now, sizeof now)) return 0;
    return tk_strcmp(now, tr(ipod_home_shortcut())) != 0;
}

/* bar_sync, at each bar paint: Home laid out again when a song loads or the last goes, or when a
 * language change put stock's Shortcut label back, on screen or under a page. */
void coverflow_home_sync(void) {
    if (home.list && (home.playing != queue_loaded() || shortcut_label_stale()))
        coverflow_home_layout();
}

/* w from x+dx to its x over m's ms and easing. Returns 0 without touching w when m->ms is 0;
 * returns 0 with w back at its x when no animator can be made; else 1. */
static int push_x(widget_t *w, int dx, const motion_t *m) {
    if (!m->ms) return 0;
    int x = I(w, W_X);
    widget_move_resize(w, x + dx, I(w, W_Y), I(w, W_W), I(w, W_H));
    widget_animator_t *a = widget_animator_prop_create(w, m->ms, 0, m->easing, "x");
    if (!a) {
        widget_move_resize(w, x, I(w, W_Y), I(w, W_W), I(w, W_H));
        return 0;
    }
    widget_animator_prop_set_params(a, x + dx, x);
    widget_animator_start(a);
    return 1;
}

/* After page_list rebuilt a level: its list (view's list_view parent) slides in from the right (dir
 * 1, deeper) or the left (-1, back) over the theme's inplace motion. No window animates, so keys
 * and the wheel act on the new list at once. 0 for a null view or dir 0, when the theme keeps
 * levels still (push_x touches nothing), or when no animator could be made: the list is at x 0. */
int page_push(widget_t *view, int dir) {
    if (!theme()->motion[MOTION_INPLACE].ms) return 0;
    widget_t *w = view ? P(view, W_PARENT) : (void *)0;
    if (!w || !dir) return 0;
    /* A kept level (a folder's table) still sliding goes to its rest first. */
    if (I(w, W_X)) widget_move_resize(w, 0, I(w, W_Y), I(w, W_W), I(w, W_H));
    return push_x(w, dir * I(w, W_W), &theme()->motion[MOTION_INPLACE]);
}

/* Home's Settings row, as an iPod's submenu: the Settings list (stock's Playback and System
 * setting rows, which stock binds) slides in from the right over the list's place, the art staying;
 * Return (coverflow_home_back) slides the list back in from the left. Each list keeps its row. */
static void home_swap(widget_t *from, widget_t *to, int dx) {
    home_show(from, 0); /* only the shown list takes taps */
    /* A list still sliding goes to its rest first: push_x's goal, and where no push leaves it. */
    if (I(to, W_X)) widget_move_resize(to, 0, I(to, W_Y), I(to, W_W), I(to, W_H));
    push_x(to, dx, &theme()->motion[MOTION_SWAP]);
    home_show(to, 1);
}

static int home_settings(void *ctx, event_t *event) {
    if (home.sets && !widget_get_visible(home.sets))
        home_swap(home.list, home.sets, I(home.list, W_W));
    return 0;
}

/* The list open on Home, 0: its main list. */
static widget_t *home_open(void) {
    return home.sets && widget_get_visible(home.sets) ? home.sets : (void *)0;
}

/* Return on Home with a list open: 1 when it went back to the main list. */
int coverflow_home_back(widget_t *top) {
    widget_t *open = top == home.win ? home_open() : (void *)0;
    if (!open) return 0;
    home_swap(open, home.list, -I(home.list, W_W));
    return 1;
}

/* home_page_init: stock binds the name-matched img_* cards, then the Coverflow card binds here,
 * on its image as stock does, whatever stock returned. */
int coverflow_home(widget_t *win, void *ctx) {
    int result = stock_home_trampoline(win, ctx);
    widget_on(widget_lookup(win, "img_cover_flow", 1), EVT_CLICK, coverflow_open, 0);
    widget_on(widget_lookup(win, "img_shortcut", 1), EVT_CLICK, home_shortcut_open, 0);
    widget_on(widget_lookup(win, "img_settings", 1), EVT_CLICK, home_settings, 0);
    /* the categories stock doesn't know (settings_pages.c); Sound and System are stock's own */
    widget_on(widget_lookup(win, "img_setlibrary", 1), EVT_CLICK, settings_open,
              (void *)SETTINGS_LIBRARY);
    widget_on(widget_lookup(win, "img_setdisplay", 1), EVT_CLICK, settings_open,
              (void *)SETTINGS_DISPLAY);
    widget_on(widget_lookup(win, "img_setcontrols", 1), EVT_CLICK, settings_open,
              (void *)SETTINGS_CONTROLS);
    widget_on(widget_lookup(win, "img_setconnect", 1), EVT_CLICK, settings_open,
              (void *)SETTINGS_CONNECT);
    home.win = win;
    widget_t *art = widget_lookup(win, "img_homeart", 1);
    home.art = art;
    home.clipped = 0;
    /* The fitted cover reaches under the list; taps there must still find the rows. */
    if (art) widget_set_sensitive(art, 0);
    widget_t *list = widget_lookup(win, "list_view_home", 1);
    home.list = list; /* a new Home window's own, so still the asset's width */
    home.sets = widget_lookup(win, "list_view_homeset", 1);
    if (home.sets) widget_set_sensitive(home.sets, 0);
    coverflow_home_layout();
    if (theme()->pane_icon_x) {
        widget_on(win, EVT_WINDOW_FOREGROUND, home_foreground, 0);
        rearm(&home.count_timer, home_counts, PANE_BOOT_MS);
    }
    return result;
}

/* The Library's counts as Home's pane last read them (home_counts): 0 artists, 1 albums, 2 songs;
 * 0 unknown. */
int library_total(int what) {
    return what == 0 ? home.artists : what == 1 ? home.albums : home.songs;
}

/* A library scan is running: its thread has started and not finished. The Tether link's imports
 * (playlist_import.c library_safe) wait for it as Coverflow does, since the scan rewrites the
 * records and directory lists they would read. */
int library_scanning(void) { return *(volatile int *)SCAN_THREAD && !*(volatile int *)SCAN_DONE; }
/* A song count reads songtable on its own connection: Home's count_worker or the scan dialog's
 * msg_count (flat_pages.c). Each flag is set on the UI thread before its thread starts:
 * msg_count's as the dialog loads, before stock's init starts the scan's thread, and Home starts no
 * count while a scan runs. So a scan that finds neither can drop the table. */
int library_counting(void) { return home.counting == 1 || msg_counting(); }
