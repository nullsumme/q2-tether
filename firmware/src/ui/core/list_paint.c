/* A list's paint: primitives, chevrons, letters, marquees, dialogs, toast and its rows
 * (ringnav_paint), split out of navigation.c (src/ui/core/navigation.h).
 *
 * Contents, in file order; each section starts under its banner, a box of asterisks:
 * - Paint primitives
 * - Chevrons, letters and marquees
 * - Dialogs and toast
 * - Row paint and ringnav_paint
 */
#include "ui/core/navigation.h"

/***************************************************************************************************
 * Paint primitives
 **************************************************************************************************/

/* A pill's end radius on a list row (h tall, its card inset px from the row's left): h / 2, less
 * where the round end would cut across a leading cover's square corner (search results' art, which
 * sits closer to the edge than the Library's), so the cover stays inside the card.
 * ponytail: only the row's direct, non-centred image children on the left; nested or right-hand
 * art is not checked. */
int pill_radius(widget_t *row, int h, int inset) {
    int r = h / 2;
    for (unsigned i = 0; row && i < widget_count_children(row); ++i) {
        widget_t *c = widget_get_child(row, i);
        /* icons: discs; hidden: Folder's multi-select check, full height at its left */
        if (tk_strcmp(widget_get_type(c), "image") || !widget_get_visible(c) ||
            widget_get_prop_int(c, "draw_type", 0) == IMAGE_DRAW_CENTER)
            continue;
        int x = I(c, W_X) - inset, y = I(c, W_Y), ch = I(c, W_H);
        if (I(c, W_W) <= 0 || ch <= 0 || x < 0 || x >= r) continue;
        if (h - y - ch < y) y = h - y - ch; /* the nearer of its top and bottom corners */
        while (r > 2 && y >= 0 && y < r && (r - x) * (r - x) + (r - y) * (r - y) > r * r) --r;
    }
    return r;
}

/* Row j of h of the stops s, 0xRRGGBB: one stop a row when there are h of them. */
unsigned stops_row(const stops_t *s, int j, int h) {
    if (s->n == h) return s->rgb[j];
    int p = h > 1 ? j * 25600 / (h - 1) : 0, k = 0; /* 1/256 % */
    while (k + 2 < s->n && p > s->pos[k + 1] * 256) ++k;
    int lo = s->pos[k] * 256;
    return mix(s->rgb[k], s->rgb[k + 1], p - lo, s->pos[k + 1] * 256 - lo);
}
/* An N-stop gradient s over x, y, w, h in one-pixel bands; pixel row j sits j / (h - 1) of the way
 * down, mixed between the stops around it. A screen-colour painter's: its colours are final, never
 * flipped. As many stops as rows: each row its own. Fewer than two stops draw nothing. Stops all
 * one colour (a flat ground) are one opaque rect of the box: every row is that colour (mix of a
 * colour with itself is it), so the pixels are the rows'. */
void paint_stops(canvas_t *canvas, int x, int y, int w, int h, const stops_t *s) {
    if (s->n < 2) return;
    int k = 1;
    while (k < s->n && s->rgb[k] == s->rgb[0]) ++k;
    for (int j = 0, step = k == s->n ? h : 1; j < h; j += step) {
        canvas_set_fill_color(canvas, RGBA(stops_row(s, j, h)));
        canvas_fill_rect(canvas, x, y + j, w, step);
    }
}
/* How far a rounded box's row i starts in from its side: a hard corner. */
int round_inset(int R, int i, int h) {
    return i < R ? arc_out(R, i) >> 4 : i >= h - R ? arc_out(R, h - 1 - i) >> 4 : 0;
}
/* R's corner pixels' coverage out of 255, by radius (tools/art.py CORNERS); a radius outside the
 * table takes a hard corner. */
static const unsigned char *const round_cover[] = ROUND_COVER;
static const unsigned char *cover_of(int R) {
    return (unsigned)R < sizeof round_cover / sizeof *round_cover ? round_cover[R]
                                                                  : (const unsigned char *)0;
}
/* The corner's row r's row i falls in, -1 between the corners. */
static int corner_row(const rect_t *r, int R, int i) {
    return i < R ? i : i >= r->h - R ? r->h - 1 - i : -1;
}
/* Row i of r, its corners rounded by R and antialiased, in a final 0xAARRGGBB: each corner pixel
 * the colour at its coverage of the colour's alpha. Only the ends named are rounded (ROUND_LEFT,
 * ROUND_RIGHT); the other side is square. */
static void round_row_ends(canvas_t *canvas, const rect_t *r, int R, int i, unsigned c, int ends) {
    const unsigned char *cover = cover_of(R);
    int row = corner_row(r, R, i), n = cover ? 0 : round_inset(R, i, r->h);
    for (; cover && row >= 0 && n < R && cover[row * R + n] < 255; ++n) {
        unsigned a = cover[row * R + n] * (c >> 24) / 255;
        if (!a) continue;
        if (ends & ROUND_LEFT) scrub_row(canvas, a << 24 | (c & 0xffffff), r->x + n, r->y + i, 1);
        if (ends & ROUND_RIGHT)
            scrub_row(canvas, a << 24 | (c & 0xffffff), r->x + r->w - 1 - n, r->y + i, 1);
    }
    int l = ends & ROUND_LEFT ? n : 0, rr = ends & ROUND_RIGHT ? n : 0;
    if (r->w > l + rr) scrub_row(canvas, c, r->x + l, r->y + i, r->w - l - rr);
}
void round_row(canvas_t *canvas, const rect_t *r, int R, int i, unsigned c) {
    round_row_ends(canvas, r, R, i, c, ROUND_LEFT | ROUND_RIGHT);
}
/* The gradient s over r, one row at a time, its corners rounded by R and antialiased. */
void paint_round_rows(canvas_t *canvas, const rect_t *r, const stops_t *s, int R) {
    for (int i = 0; s->n >= 2 && i < r->h; ++i)
        round_row(canvas, r, R, i, 0xff000000u | stops_row(s, i, r->h));
}
/* paint_round_rows of one colour: the same rows, without a two-stop gradient of it. */
void round_fill(canvas_t *canvas, const rect_t *r, unsigned rgb, int R) {
    for (int i = 0; i < r->h; ++i) round_row(canvas, r, R, i, 0xff000000u | rgb);
}
/* A ring a pixel wide just inside r: what R's corners cover and R - 1's, a pixel in, don't. With
 * either out of the table, hard corners. */
void round_ring(canvas_t *canvas, const rect_t *r, int R, unsigned c) {
    const unsigned char *out = cover_of(R), *in = cover_of(R - 1);
    for (int i = 0; i < r->h; ++i) {
        int row = corner_row(r, R, i);
        if (!i || i == r->h - 1) {
            round_row(canvas, r, R, i, c);
        } else if (row < 0 || !out || !in) {
            int n = round_inset(R, i, r->h);
            scrub_row(canvas, c, r->x + n, r->y + i, 1);
            scrub_row(canvas, c, r->x + r->w - 1 - n, r->y + i, 1);
        } else {
            for (int n = 0; n < R; ++n) {
                int a = out[row * R + n] - (n ? in[(row - 1) * (R - 1) + n - 1] : 0);
                if (a <= 0) continue;
                unsigned ink = (unsigned)a * (c >> 24) / 255 << 24 | (c & 0xffffff);
                scrub_row(canvas, ink, r->x + n, r->y + i, 1);
                scrub_row(canvas, ink, r->x + r->w - 1 - n, r->y + i, 1);
            }
        }
    }
}
void paint_art(widget_t *w, canvas_t *canvas, const char *name, int x, int y);
/* A theme image at x, y at its size. */
void paint_art(widget_t *w, canvas_t *canvas, const char *name, int x, int y) {
    unsigned bitmap[64]; /* bitmap_t: width @0, height @4 */
    if (widget_load_image(w, name, bitmap)) return;
    rect_t src = { 0, 0, (int)bitmap[0], (int)bitmap[1] }, dst = { x, y, src.w, src.h };
    canvas_draw_image(canvas, bitmap, &src, &dst);
}

/* Narrow the canvas clip to the surface's viewport, keeping the old clip; false when none shows. */
static int clip_surface(canvas_t *canvas, menu_t *m, rect_t *old) {
    int clip[4];
    if (!clip_within(canvas, &old->x, clip, I(canvas, CANVAS_X), I(canvas, CANVAS_Y), I(m->w, W_W),
                     m->height))
        return 0;
    canvas_set_clip_rect(canvas, clip);
    return 1;
}

/* Library sorting ignores a leading "The ", "A " or "An " (Apple's rule) when a name follows it:
 * the length to skip, else 0. */
unsigned article(const char *s) {
    for (const char *a = "the a an "; *a;) {
        unsigned n = 0;
        while (a[n] != ' ' && (s[n] | 32) == a[n]) ++n;
        if (a[n] == ' ' && s[n] == ' ' && (unsigned char)s[n + 1] > ' ') return n + 1;
        while (*a++ != ' ') {}
    }
    return 0;
}

/* Text centred in r in the default font at px, in color; text color and alignment are restored,
 * the font is not (stock sets it before its own text). Shared with peq_ui.c and visualizer.c.
 * Right-to-left text goes through AWTK's bidi, as the label it may shadow draws it (bidi_text.c).
 */
void draw_in_face(canvas_t *canvas, const char *face, const unsigned *s, unsigned n, const void *r,
                  unsigned px, unsigned color) {
    unsigned text = (unsigned)I(P(canvas, CANVAS_LCD), LCD_TEXT_COLOR);
    int align_v = I(canvas, CANVAS_ALIGN_V), align_h = I(canvas, CANVAS_ALIGN_H);
    canvas_set_font(canvas, face, px);
    canvas_set_text_color(canvas, color);
    I(canvas, CANVAS_ALIGN_V) = I(canvas, CANVAS_ALIGN_H) = 1;
    if (bidi_rtl(s, n))
        canvas_draw_text_bidi_in_rect(canvas, s, n, r, (const char *)0, 0);
    else
        canvas_draw_text_in_rect(canvas, s, n, r);
    I(canvas, CANVAS_ALIGN_V) = align_v;
    I(canvas, CANVAS_ALIGN_H) = align_h;
    canvas_set_text_color(canvas, text);
}
void draw_centred(canvas_t *canvas, const unsigned *s, unsigned n, const void *r, unsigned px,
                  unsigned color) {
    draw_in_face(canvas, (const char *)0, s, n, r, px, color);
}

/* A rounded box in color, or a square one when the canvas declines to round it (no vgcanvas, or a
 * radius under 3, which stock zeroes and then fails). */
void fill_box(canvas_t *canvas, rect_t *r, unsigned color, unsigned radius) {
    if (canvas_fill_rounded_rect(canvas, r, (void *)0, &color, radius)) {
        canvas_set_fill_color(canvas, color);
        canvas_fill_rect(canvas, r->x, r->y, r->w, r->h);
    }
}

/* A two-pixel frame in color, two concentric one-pixel rounded strokes, or a square one when the
 * box is too small to round or the canvas declines to (no vgcanvas). Leaves the stroke color set.
 */
void frame_box(canvas_t *canvas, const rect_t *r, unsigned color, unsigned radius) {
    rect_t in = { r->x + 1, r->y + 1, r->w - 2, r->h - 2 };
    if (r->w > 2 * (int)radius && r->h > 2 * (int)radius &&
        !canvas_stroke_rounded_rect(canvas, r, (void *)0, &color, radius, 1) &&
        !canvas_stroke_rounded_rect(canvas, &in, (void *)0, &color, radius - 1, 1))
        return;
    canvas_set_stroke_color(canvas, color);
    canvas_stroke_rect(canvas, r->x, r->y, r->w, r->h);
    canvas_stroke_rect(canvas, in.x, in.y, in.w, in.h);
}

/***************************************************************************************************
 * Chevrons, letters and marquees
 **************************************************************************************************/

/* Stock names a playlist row's trailing More dots "img_more%d". */
widget_t *more_image(widget_t *w) {
    for (unsigned i = 0, n = w ? widget_count_children(w) : 0; i < n; ++i) {
        widget_t *c = widget_get_child(w, i);
        if (widget_get_visible(c) &&
            tk_str_start_with(widget_get_prop_str(c, "name", ""), "img_more"))
            return c;
    }
    return (void *)0;
}

/* A widget in a DRILL window (contexts.inc). Its own window decides, not the top one, so a window
 * painted during a transition keeps its own rows. */
int drill(widget_t *w) {
    if (more_image(w)) return 0; /* stock's More hit test owns the trailing area */
    w = window_of(w);
    int ctx = w ? context_id(widget_get_prop_str(w, "name", (void *)0)) : -1;
    return ctx >= 0 && (contexts[ctx].flags & DRILL);
}

/* The iPod `>` of each drill row, where stock rows place img_into, as stock hides its own
 * list_into: not in multi-select, not on grid tiles and not on Home. The image manager caches the
 * bitmap. */
static void paint_chevrons(widget_t *w, canvas_t *canvas) {
    unsigned bitmap[64]; /* bitmap_t */
    rect_t old;
    const theme_t *T = theme();
    if (g_navbar_status || !kind(w) || !P(canvas, CANVAS_LCD) || !drill(w) ||
        home_menu(window_of(w)) || !load_rows(&g_menu, w) ||
        widget_load_image(w, "list_into", bitmap) || !clip_surface(canvas, &g_menu, &old))
        return;
    for (int i = 0; i < g_menu.n; ++i) {
        rect_t r = bounds(&g_menu, i);
        /* NOLINTNEXTLINE(clang-analyzer-core.NullPointerArithm): kind(w) passed: w not NULL */
        if (2 * r.w >= I(w, W_W) && drill(g_menu.at[i]))
            canvas_draw_icon(canvas, bitmap,
                             T->chevron_flat ? r.x + r.w - FLAT_CHEVRON_END
                                             : r.x + r.w - CHEVRON_W + (int)bitmap[0] / 2,
                             r.y + r.h / 2); /* bitmap_t width @0 */
    }
    canvas_set_clip_rect(canvas, &old);
}

/* Writes v (under 1000) in decimal to s; returns the digits written. */
unsigned put_num(unsigned *s, unsigned v) {
    unsigned n = 0;
    if (v >= 100) s[n++] = '0' + v / 100 % 10;
    if (v >= 10) s[n++] = '0' + v / 10 % 10;
    s[n++] = '0' + v % 10;
    return n;
}

int letter_expire(const void *info) {
    st.letter_timer = 0;
    widget_t *w = surface((void *)0, (void *)0);
    if (w && w == st.wheel_surface) widget_invalidate_force(w, (void *)0);
    return 0;
}

/* The fast-scroll letter's box and its n characters. */
static void draw_letter(canvas_t *canvas, const unsigned *c, unsigned n, rect_t *box) {
    /* unsigned: 0xd9 << 24 is past INT_MAX, undefined for an int; the Q2's clang wrapped it */
    fill_box(canvas, box, ((unsigned)LETTER_ALPHA << 24) | FILL_RGB, LETTER_RADIUS);
    draw_centred(canvas, c, n, box, LETTER_PX, 0xffffffff);
}

/* A page whose list is in an order of its own, where a row's first letter says nothing of how far
 * a spin has got: an album's songs (disc and track, comparator 0x5063f0), Up Next (play order),
 * Chapters (the file's), Edit Playlist's songs as added (ple_listing; its Add Songs picker is A to
 * Z). In Library's song list the class decides (internals.md, fast-scroll letter): Recent, Frequent
 * and Recently Added (0xf007-0xf009), Songs under Time added (getAllMusic 3 and 4) and a playlist's
 * songs (0xff13) under its Sort's Time added (g_playlistsort_flag not 0, getMusicByPlayList
 * 0x50b6c8) are in their own order. */
int own_order(const char *page) {
    if (!tk_strcmp(page, "allmusic_page")) {
        int cls = I(g_class_type, 0), sort = I(g_sort_flag, 0);
        return (cls >= 0xf007 && cls <= 0xf009) || (cls == 0xff13 && I(g_playlistsort_flag, 0)) ||
               (cls == 0xf001 && (sort == 3 || sort == 4));
    }
    return !tk_strcmp(page, "albuminfo_page") || !tk_strcmp(page, "playerjumpinfo_page") ||
           !tk_strcmp(page, "upnext_page") || !tk_strcmp(page, "chapters_page") ||
           (!tk_strcmp(page, "playlistedit_page") && ple_listing());
}

/* iPod fast scroll: while the wheel ramp moves more than one row per step, the selected row's
 * first character sits in a dark translucent square over the list until LETTER_MS after the last
 * such step. A virtual table resolves the logical row in its recycled pool; an offscreen or
 * textless row shows nothing. The fill color and clip are restored. */
static void paint_letter(widget_t *w, canvas_t *canvas) {
    rect_t old;
    if (!st.letter_timer || w != st.wheel_surface || st.wheel_run <= LIST_FIRST_MS ||
        st.touch_mode || !P(canvas, CANVAS_LCD) || !load_rows(&g_menu, w) ||
        (g_menu.ctx >= 0 && contexts[g_menu.ctx].kind == CTX_FIXED) || /* menus: not alphabetical */
        /* nor an album's tracks in Cover Flow, which are in album order (disc and track).
         * A page whose list is in an order of its own never arms it (the wheel handler, own_order).
         * ponytail: the lists own_order doesn't know keep it (internals.md) */
        coverflow_tracks(window_of(w)))
        return;
    int i = index_of(&g_menu, widget_get_prop_int(w, SEL, -1));
    const unsigned *s = i < 0 ? (void *)0 : row_id(g_menu.at[i]).title;
    while (s && *s == ' ') ++s;
    if (!s || !*s || !clip_surface(canvas, &g_menu, &old)) return;
    if (g_menu.ctx >= 0 && contexts[g_menu.ctx].kind == CTX_LOCAL) { /* the letter it sorts under */
        char head[8];
        unsigned k = 0;
        for (; k < 7 && s[k]; ++k) head[k] = (char)(s[k] < 128 ? s[k] : 127);
        head[k] = 0;
        s += article(head);
    }
    unsigned c = *s >= 'a' && *s <= 'z' ? *s - 32 : *s;
    unsigned fill = (unsigned)I(P(canvas, CANVAS_LCD), LCD_FILL_COLOR);
    rect_t box = { (I(w, W_W) - LETTER_BOX) / 2, (g_menu.height - LETTER_BOX) / 2, LETTER_BOX,
                   LETTER_BOX };
    draw_letter(canvas, &c, 1, &box);
    canvas_set_fill_color(canvas, fill);
    canvas_set_clip_rect(canvas, &old);
}

/* Cover Flow's big letter centred over w, or the Year sort's year (CF_YEAR): its four digits in a
 * box as tall as the letter's and as wide as they need with the letter's padding, an en dash in
 * the letter's square when undated. */
static void cf_label(widget_t *w, canvas_t *canvas) {
    unsigned c = st.cf_letter, y = c & ~CF_YEAR, s[4] = { c & CF_YEAR ? 0x2013 : c }, n = 1;
    int bw = LETTER_BOX;
    if (c & CF_YEAR && y) {
        for (int k = 3; k >= 0; --k, y /= 10) s[k] = '0' + y % 10;
        n = 4;
        canvas_set_font(canvas, 0, LETTER_PX);
        int need = (int)canvas_measure_text(canvas, s, n) + LETTER_BOX - LETTER_PX;
        bw = need > bw ? need : bw;
    }
    rect_t box = { (I(w, W_W) - bw) / 2, (I(w, W_H) - LETTER_BOX) / 2, bw, LETTER_BOX };
    draw_letter(canvas, s, n, &box);
}

/* Playing art is rounded after scaling, so opposite corners share the same pixel grid.
 * NP_ART_RADIUS at 166px, painted over it in the page's
 * black (a ground theme's Now Playing, its ground, np_paper): each corner row outside the arc,
 * then its edge pixel at the alpha of its uncovered part (1/16 px). */
static void paint_cover(widget_t *w, canvas_t *canvas) {
    if (!w || !P(canvas, CANVAS_LCD)) return;
    int x = 0, y0 = 0;
    if (w == st.bc[2]) {
        w = widget_lookup(w, "img_bigcover", 1);
        if (!w) return;
        x = I(w, W_X), y0 = I(w, W_Y); /* after the title's shade, in the page's canvas */
    } else if (w != st.np_cover)
        return;
    unsigned fill = (unsigned)I(P(canvas, CANVAS_LCD), LCD_FILL_COLOR),
             page = w == st.np_cover && theme()->np_ground ? RGBA(np_paper) & 0xffffffu : 0;
    int ww = I(w, W_W), h = I(w, W_H);
    /* Tether's cover NP_COLUMN_R round (np_column.c), stock's placeholder as its own */
    int r = w == st.np_cover && np_column() &&
                    tk_strcmp(widget_get_prop_str(w, "image", ""), "play_defaultcover")
                ? NP_COLUMN_R
                : (ww < h ? ww : h) * NP_ART_RADIUS / 166;
    for (int i = 0; i < r; ++i) {
        int out = arc_out(r, i), n = out >> 4;
        for (int c = 0; c < 4; ++c) {
            int y = c & 1 ? h - 1 - i : i, left = !(c & 2);
            canvas_set_fill_color(canvas, RGBA(0) | page);
            canvas_fill_rect(canvas, x + (left ? 0 : ww - n), y0 + y, n, 1);
            canvas_set_fill_color(canvas, (unsigned)(out & 15) * 17 << 24 | page);
            canvas_fill_rect(canvas, x + (left ? n : ww - n - 1), y0 + y, 1, 1);
        }
    }
    if (w == st.np_cover) np_column_cover(canvas, x, y0, ww, h); /* Tether's pause mark */
    canvas_set_fill_color(canvas, fill);
}

/* Small capitals (Sudo's): s from x, y (the text's top) in the default font at px,
 * upper-cased (script_upper), SUDO_TRACK px apart, cut off at x + max; returns the whole
 * text's width, a trailing SUDO_TRACK included. The text color is restored, the font is not.
 * Right-to-left text (an Arabic album) is drawn whole in visual order instead (bidi_text.c): joined
 * letters can't be spaced apart, and have no capitals; the clip cuts it off at x + max. */
#define SPACED_RTL_MAX 256
static int draw_spaced(canvas_t *canvas, const unsigned *s, int x, int y, unsigned px,
                       unsigned color, int max) {
    unsigned text = (unsigned)I(P(canvas, CANVAS_LCD), LCD_TEXT_COLOR);
    canvas_set_font(canvas, (void *)0, px);
    canvas_set_text_color(canvas, color);
    unsigned n = s ? wide_len(s) : 0, vis[SPACED_RTL_MAX];
    if (n <= SPACED_RTL_MAX && bidi_visual(s, n, vis)) {
        int w = (int)(canvas_measure_text(canvas, vis, n) + 0.5f), old[4], clip[4];
        if (max > 0 && clip_within(canvas, old, clip, I(canvas, CANVAS_X) + x,
                                   I(canvas, CANVAS_Y) + y, max, 2 * (int)px)) {
            canvas_set_clip_rect(canvas, clip);
            canvas_draw_text(canvas, vis, n, x, y);
            canvas_set_clip_rect(canvas, old);
        }
        canvas_set_text_color(canvas, text);
        return w + SUDO_TRACK;
    }
    int at = 0;
    for (; s && *s; ++s) {
        unsigned c = script_upper(*s);
        int cw = (int)(canvas_measure_text(canvas, &c, 1) + 0.5f);
        if (at + cw > max)
            max = -1; /* cut off: the rest is only measured */
        else
            canvas_draw_text(canvas, &c, 1, x + at, y);
        at += cw + SUDO_TRACK;
    }
    canvas_set_text_color(canvas, text);
    return at;
}

/* Home's labels are HOME_CAPS_PX small capitals over their transparent stock ink
 * (ringnav_style_color), white on the selected row, else SUDO_MUTED; the status bar's idle "Q2" is
 * the 1.0.1 wordmark's MARK_PX grey capitals. ponytail: other long labels are cut off, not
 * scrolled. */
static void paint_caps(widget_t *w, canvas_t *canvas) {
    if (!w || !P(canvas, CANVAS_LCD)) return;
    if (w == st.bar_idle) {
        draw_spaced(canvas, widget_get_text(w), 0, (I(w, W_H) - MARK_PX) / 2, MARK_PX,
                    RGBA(0xaaaaaa), 375);
        return;
    }
    if (!theme()->caps_home || tk_strcmp(widget_get_type(w), "hscroll_label") ||
        !coverflow_home_owns(w))
        return;
    unsigned color = RGBA(SUDO_MUTED);
    for (widget_t *p = w; p; p = P(p, W_PARENT))
        if (p == st.sel_widget) color = 0xffffffff;
    draw_spaced(canvas, widget_get_text(w), 0, (I(w, W_H) - HOME_CAPS_PX) / 2, HOME_CAPS_PX, color,
                I(w, W_W));
}

/* The kit's value tail (design/tether-settings.html): a settings row's label that reads "Name:
 * Value" draws its name at the left in the title's 16 px and its value at the label's right end,
 * VALUE_PX, t2 (t1 on the selected row), over its transparent stock ink (ringnav_style_color). A
 * row whose label carries its choices (SEGS_PROP, pod_text's two or three) draws them as a
 * segmented capsule instead, the chosen one lit: s3 at rest, white with black ink when its row is
 * selected. Its index, the ':' at which the value starts, or 0 when w isn't one. */
#define VALUE_PX 13
#define VALUE_GAP 12
#define SEG_H 26
#define SEG_PAD 2
#define SEG_MIN 44 /* a segment's least width */
#define SEG_SIDE 8 /* ... its word's padding */
static const unsigned value_t1 = 0xf5f5f7, value_t2 = 0xa1a1a6, value_t3 = 0x6e6e73,
                      seg_ground = 0x0e0e10, seg_ring = 0x2c2c30, seg_s3 = 0x36363b;
int value_label(widget_t *w) {
    if (!w || tk_strcmp(widget_get_type(w), "hscroll_label")) return 0;
    widget_t *p = P(w, W_PARENT);
    for (int k = 0; k < 5 && p && !settings_list(p); ++k) p = P(p, W_PARENT);
    if (!p || !settings_list(p)) return 0;
    const unsigned *s = widget_get_text(w);
    for (unsigned i = 1; s && s[i] && i < 96; ++i)
        if (s[i] == ':' && s[i + 1] == ' ' && s[i + 2]) return (int)i;
    return 0;
}
/* s's width at px in the default face */
static int text_w(canvas_t *canvas, const unsigned *s, unsigned n, unsigned px) {
    canvas_set_font(canvas, (const char *)0, px);
    return n ? (int)(canvas_measure_text(canvas, s, n) + 1.5f) : 0;
}
/* The choices' capsule ending at x, h tall centred on the label's middle; its width */
static int paint_segs(canvas_t *canvas, const char *segs, const unsigned *value, int x, int h,
                      int sel) {
    unsigned words[3][40] = { { 0 } }, n = 0, len[3] = { 0 };
    int w[3], total = 2 * SEG_PAD;
    for (const char *p = segs; *p && n < 3; ++n) {
        char one[120];
        unsigned k = 0;
        while (*p && *p != '\x1f' && k < sizeof one - 1) one[k++] = *p++;
        one[k] = 0;
        if (*p) ++p;
        len[n] = wide_text(words[n], 40, one);
        int tw = text_w(canvas, words[n], len[n], 12) + 2 * SEG_SIDE;
        w[n] = tw < SEG_MIN ? SEG_MIN : tw;
        total += w[n];
    }
    rect_t box = { x - total, (h - SEG_H) / 2, total, SEG_H },
           in = { box.x + 1, box.y + 1, box.w - 2, box.h - 2 };
    round_fill(canvas, &box, seg_ring, SEG_H / 2);
    round_fill(canvas, &in, seg_ground, SEG_H / 2 - 1);
    int at = box.x + SEG_PAD;
    for (unsigned i = 0; i < n; at += w[i++]) {
        unsigned k = 0;
        while (k < len[i] && value[k] == words[i][k]) ++k;
        int on = k == len[i] && !value[k];
        rect_t seg = { at, box.y + SEG_PAD, w[i], SEG_H - 2 * SEG_PAD };
        if (on) round_fill(canvas, &seg, sel ? value_t1 : seg_s3, seg.h / 2);
        int tw = text_w(canvas, words[i], len[i], 12) - 1;
        int r[4] = { at + (w[i] - tw) / 2, seg.y, tw, seg.h }; /* rect_t */
        final_text(canvas, "bold", words[i], r, 12,
                   0xff000000u | (on ? sel ? 0 : value_t1 : value_t3));
    }
    return total;
}
/* A section label row's name, 12 px capitals in t3 from x 22, 6 px over its foot */
static void paint_section(widget_t *w, canvas_t *canvas) {
    /* no prop lookups for any other widget */
    const char *name = w && !tk_strcmp(widget_get_type(w), "list_item")
                           ? widget_get_prop_str(w, SECTION_PROP, "")
                           : "";
    if (!*name || !P(canvas, CANVAS_LCD)) return;
    unsigned s[48];
    wide_text(s, 48, name);
    draw_spaced(canvas, s, 22, I(w, W_H) - 6 - 12, 12, RGBA(value_t3), 330);
}
static void paint_value(widget_t *w, canvas_t *canvas) {
    int k = value_label(w);
    if (!k || !P(canvas, CANVAS_LCD)) return;
    unsigned fill = (unsigned)I(P(canvas, CANVAS_LCD), LCD_FILL_COLOR), name[96], value[96] = { 0 },
             m = 0;
    const unsigned *s = widget_get_text(w);
    unsigned n = (unsigned)k;
    for (unsigned i = 0; i < n; ++i) name[i] = s[i];
    for (const unsigned *v = s + n + 2; *v && m < 95; ++v) value[m++] = *v;
    value[m] = name[n] = 0;
    int width = I(w, W_W), h = I(w, W_H), sel = painting_in(st.sel_widget),
        title = theme()->font_px[ROLE_TITLE] ? theme()->font_px[ROLE_TITLE] : 16;
    const char *segs = widget_get_prop_str(w, SEGS_PROP, "");
    int vw = *segs ? paint_segs(canvas, segs, value, width, h, sel) : 0;
    if (!*segs) { /* the value, at most half the label */
        canvas_set_font(canvas, (const char *)0, VALUE_PX);
        while (m > 1 && canvas_measure_text(canvas, value, m) > (float)width / 2)
            value[--m - 1] = 0x2026;
        value[m] = 0;
        vw = text_w(canvas, value, m, VALUE_PX);
        int r[4] = { width - vw, 0, vw, h }; /* rect_t */
        final_text(canvas, (const char *)0, value, r, VALUE_PX,
                   0xff000000u | (sel ? value_t1 : value_t2));
    }
    int room = width - vw - VALUE_GAP;
    canvas_set_font(canvas, (const char *)0, (unsigned)title);
    while (n > 1 && canvas_measure_text(canvas, name, n) > room) name[--n - 1] = 0x2026;
    name[n] = 0;
    /* from stock's left margin (2 px, 0x5fb23c), where a plain row's title starts */
    int r[4] = { 2, 0, text_w(canvas, name, n, (unsigned)title), h }; /* rect_t */
    final_text(canvas, (const char *)0, name, r, (unsigned)title, 0xff000000u | value_t1);
    canvas_set_fill_color(canvas, fill);
}

/* The selected row's long title scrolls, as an iPod's does, MARQUEE_PASSES times as soon as the
 * selection settles, through stock's scroller with every label's holds and pace
 * (ringnav_hscroll_start); every other row keeps its ellipsis. Only a title stock would scroll on
 * focus alone (only_focus; no row is focused): stock's timer stops such a label on its first tick
 * unless it is focused (0x5fb7ac), so only_focus is off while this one runs. It loops, so each pass
 * ends on its lull (ringnav_hscroll_lull), which counts it and stops it after the last, or once the
 * row isn't the selected one on a lit, usable screen: a dark screen or a covered page costs at most
 * the rest of one pass. A row is its widget and its id, as a table's pool can hold the selection in
 * one widget (paint_selection; a paint would drop hscroll_label_stop's invalidate, so marq_moved
 * stops it from a timer). */
static int marq_gone(void *ctx, event_t *event) {
    st.marq_label = (void *)0;
    return 0;
}
static void marq_stop(void) {
    widget_t *label = st.marq_label;
    if (!label) return;
    st.marq_label = (void *)0;
    widget_off_by_func(label, EVT_DESTROY, marq_gone, (void *)0);
    hscroll_label_stop(label);
    hscroll_label_set_only_focus(label, 1);
}
static widget_t *row_scroller(widget_t *w, int depth) {
    unsigned n = widget_count_children(w);
    for (unsigned i = 0; i < n; ++i) {
        widget_t *c = widget_get_child(w, i);
        if (!widget_get_visible(c)) continue;
        if (!tk_strcmp(widget_get_type(c), "hscroll_label")) return c;
        widget_t *in = depth ? row_scroller(c, depth - 1) : (void *)0;
        if (in) return in;
    }
    return (void *)0;
}
/* The marquee's row while it is the selected one on a usable screen; else 0. */
static widget_t *marq_row(void) {
    widget_t *w = usable() ? surface((void *)0, (void *)0) : (void *)0;
    int i = st.sel_row;
    widget_t *row = w && w == st.sel_w && load_rows(&g_menu, w) && i >= 0 && i < g_menu.n &&
                            g_menu.id[i] == st.marq_id
                        ? g_menu.at[i]
                        : (void *)0;
    return row == st.marq_row ? row : (void *)0;
}
static int marq_moved(const void *info) {
    st.marq_timer = 0;
    marq_stop();
    st.marq_passes = 0;
    widget_t *row = marq_row();
    if (!row) {
        st.marq_row = (void *)0; /* the next paint with a selection starts over */
        return 0;
    }
    widget_t *label = row_scroller(row, 2);
    /* stock's two margins (2 px each by default, 0x5fb23c) count towards its ellipsis */
    int over = label ? I(label, HSCROLL_TEXT_W) + 4 - I(label, W_W) : 0;
    if (over <= 0 || !B(label, HSCROLL_ONLY_FOCUS)) return 0; /* until it moves */
    B(label, HSCROLL_LOOP) = 1;
    st.marq_label = label;
    widget_on(label, EVT_DESTROY, marq_gone, (void *)0);
    hscroll_label_set_only_focus(label, 0);
    hscroll_label_start(label);
    /* Running, stock paints it without its ellipsis, but its start paints nothing: a repaint of
     * only part of it before it moves would show its text over the ellipsis. */
    widget_invalidate_force(label, (void *)0);
    return 0;
}

/* Every hscroll_label's holds and pace. Stock's start (hscroll_label_start, which its focus, its
 * paint on a new text, its lull and the payload all call) waits the label's delay, 0 unless set,
 * before the first step, and a looping label ends a pass on its lull (2000 or 3000 ms) with its end
 * in view, then starts again: most labels raced off their start at once and parked on their end.
 * Every start now waits MARQUEE_HOLD_MS, showing where the text is (its start, or a yoyo label's
 * end), and runs at HSCROLL_PACE at most (or at it, for a label with no speed, which would cover
 * any length in its duration). Stock's start does nothing for a running label. */
int ringnav_hscroll_start(widget_t *w) {
    unsigned speed = (unsigned)I(w, HSCROLL_SPEED);
    I(w, HSCROLL_DELAY) = MARQUEE_HOLD_MS;
    if (!speed || speed > HSCROLL_PACE) I(w, HSCROLL_SPEED) = HSCROLL_PACE;
    return stock_hscroll_start_trampoline(w);
}
/* Stock's Albums rows since V1.36 (ALBUM_LABELS in tools/build.py): the list row's artist line and
 * a grid cell's title take stock's attributes here, then the focus flag V1.34 gave them, which
 * stock now sets in Menu Mode alone. No row's parent has the focus under ringnav, so they stay
 * still. */
void ringnav_album_label(widget_t *label) {
    set_hscroll_label_attribute(label);
    hscroll_label_set_only_parent_focus(label, 1);
}
/* The end-of-pass widget_add_timer comes here (HSCROLL_LULL in tools/build.py): the lull holds the
 * end MARQUEE_HOLD_MS, then puts the start back before stock's callback restarts the label, so its
 * delay holds there. A looping yoyo label scrolls back from its end, which that delay holds: its
 * lull is 0. A label that doesn't loop comes here too (HSCROLL_ONCE): its lull's end stops it, back
 * on its start, as stock's lull callback ends (the timer id cleared, so hscroll_label_stop leaves
 * this firing timer to RET_REMOVE). An only_focus label stock won't restart (unfocused) rests on
 * its start, not its end. */
static int (*hscroll_lulled)(const void *);
static int hscroll_lull_end(const void *info) {
    widget_t *w = P(info, TIMER_CTX);
    if (!B(w, HSCROLL_LOOP)) {
        I(w, HSCROLL_TIMER) = 0;
        hscroll_label_stop(w);
        return 7; /* RET_REMOVE */
    }
    if (!B(w, HSCROLL_YOYO)) hscroll_label_set_xoffset(w, 0);
    int ret = hscroll_lulled(info);
    if (w == st.marq_label && !marq_row())
        st.marq_row = (void *)0, marq_stop(); /* the next paint with a selection starts over */
    else if (w == st.marq_label && ++st.marq_passes >= MARQUEE_PASSES)
        marq_stop(); /* passes spent: nothing until the selection moves */
    return ret;
}
unsigned ringnav_hscroll_lull(widget_t *w, int (*lulled)(const void *), unsigned ms) {
    hscroll_lulled = lulled;
    return widget_add_timer(w, hscroll_lull_end,
                            B(w, HSCROLL_YOYO) && B(w, HSCROLL_LOOP) ? 0 : MARQUEE_HOLD_MS);
}

/***************************************************************************************************
 * Dialogs and toast
 **************************************************************************************************/

/* The flat look's dialogs, in screen pixels and final colours (flat.c paints their parts). A dialog
 * is full-screen (0, 0, 375, 320) and its background clear, so the bar and the page show through.
 */
/* The confirm's form: the tray for the prompt confirm_over asked it for, the page for any other.
 * The first confirm painted after the call takes its verb and form, so a prompt stock opens over it
 * (a held power key) keeps its own. */
int confirm_form(widget_t *win) {
    if (P(win, W_PARENT) != window_manager() ||
        tk_strcmp(widget_get_prop_str(win, "name", ""), "confirminfo_dialog"))
        return FORM_NONE;
    if (st.confirm_verb && !st.confirm_win) st.confirm_win = win;
    return st.confirm_tray && win == st.confirm_win ? FORM_TRAY : FORM_PAGE;
}
/* The confirm's second cell names what it does: the verb confirm_over gave,
 * Shut Down?'s (the top window while g_poweroff_state is 1: a held power key opens it over any
 * prompt, which keeps its own word) or a delete's (stock's context kind 3, the only one with
 * msg_delcheckbutton: Local Music's album, all-songs and album-info deletes, Now Playing's). Any
 * other keeps the asset's tr_text, OK as the pack has it, and a prompt that was top when the power
 * key set the state gets it back.
 * ponytail: stock's kind-1 prompts (its playlist Add and Delete, Remove from Playlist) and the
 * Line Out warning open with nothing to tell them by but their translated text; a hook on their
 * callers would name theirs. Runs in paints, so only if it differs. */
void confirm_verb(widget_t *w) {
    widget_t *ok = widget_lookup(w, "img_enter", 0);
    const char *down = tr("Shut Down"),
               *verb =
                   w == st.confirm_win ? st.confirm_verb
                   : g_poweroff_state == 1 && w == window_manager_get_top_window(window_manager())
                       ? down
                   : widget_lookup(w, "msg_delcheckbutton", 0) ? tr("Delete")
                                                               : (const char *)0;
    char now[64] = "";
    if (!ok) return;
    widget_get_text_utf8(ok, now, sizeof now);
    if (verb && strncmp(now, verb, sizeof now - 1))
        widget_set_text_utf8(ok, verb);
    else if (!verb && !tk_strcmp(now, down))
        widget_set_tr_text(ok, widget_get_prop_str(ok, "tr_text", "OK"));
}
unsigned wide_len(const unsigned *s) {
    unsigned n = 0;
    while (s && s[n]) ++n;
    return n;
}
/* w's text in the system font, centred, at px. */
static void face_label(widget_t *w, int px) {
    widget_set_prop_str(w, "style:normal:font_name", "default");
    widget_set_prop_int(w, "style:normal:font_size", px);
    widget_set_prop_str(w, "style:normal:text_align_h", "center");
    widget_set_prop_str(w, "style:normal:text_align_v", "middle");
}
/* A prompt line wider than its 327 px box stops at the last space or comma that fits; the rest, a
 * label of its own under it. A line with nowhere to break keeps its marquee. */
static widget_t *confirm_wrap(widget_t *w, widget_t *line, canvas_t *canvas) {
    enum { CHARS = 96 };
    unsigned head[CHARS];
    const unsigned *s = widget_get_text(line);
    int n = (int)wide_len(s), px = 28, cut = 0;
    if (!n || n >= CHARS || !P(canvas, CANVAS_LCD)) return (void *)0;
    canvas_set_font(canvas, 0, px);
    if (canvas_measure_text(canvas, s, n) <= 327) return (void *)0;
    for (int k = 1; k < n && canvas_measure_text(canvas, s, k) <= 327; ++k)
        if (s[k] == ' ' || s[k - 1] == ',') cut = k;
    if (!cut) return (void *)0;
    widget_t *rest = hscroll_label_create(w, 0, 0, 327, 30);
    widget_use_style(rest, widget_get_prop_str(line, "style", ""));
    widget_set_text(rest, s + cut + (s[cut] == ' '));
    memcpy(head, s, (unsigned)cut * sizeof *head);
    head[cut] = 0;
    widget_set_text(line, head);
    return rest;
}
/* The confirm's first paint, before its background: its background clear, the prompt placed or (the
 * tray: the selected row says what it's for) hidden, msg_delcheckbutton left where it is, the
 * buttons moved onto their cells, each max(76, text + 36) wide, 8 apart. Stock binds them by name.
 * Their ink goes: confirm_labels draws it. Once: the cells' height says it is done. Stock's
 * asset holds the two buttons, and dialog_confirminfo_dialog_init adds only hscroll_labels, the
 * prompt's lines, and msg_delcheckbutton, so whatever else is here is a line. */
void confirm_dress(widget_t *w, canvas_t *canvas, int form) {
    static const char *const clear[] = { "style:normal:text_color", "style:pressed:text_color",
                                         "style:over:text_color", "style:focused:text_color",
                                         "style:pressed:bg_color" };
    widget_t *cell[2] = { widget_lookup(w, "img_cancel", 0), widget_lookup(w, "img_enter", 0) },
             *check = widget_lookup(w, "msg_delcheckbutton", 0);
    if (!cell[0] || !cell[1] || I(cell[0], W_H) == CONFIRM_FLAT_H) return;
    widget_set_prop_int(w, "style:normal:bg_color", 0);
    int line = 0, width[2];
    for (unsigned i = 0, n = widget_count_children(w); i < n; ++i) {
        widget_t *c = widget_get_child(w, i);
        if (c == check || !tk_strcmp(widget_get_type(c), "button")) continue;
        if (form == FORM_TRAY) {
            widget_set_visible(c, 0, 0);
            continue;
        }
        widget_move_resize(c, 24, 61 + 30 * line++, 327, 30);
        face_label(c, 28);
        widget_t *rest = confirm_wrap(w, c, canvas);
        if (rest) {
            widget_move_resize(rest, 24, 61 + 30 * line++, 327, 30);
            face_label(rest, 28);
        }
    }
    for (int k = 0; k < 2; ++k) {
        const unsigned *s = widget_get_text(cell[k]);
        int n = (int)wide_len(s);
        canvas_set_font(canvas, 0, CONFIRM_FLAT_PX);
        width[k] = (int)(canvas_measure_text(canvas, s, n) + 36.5f);
        if (width[k] < 76) width[k] = 76;
        for (unsigned j = 0; j < sizeof clear / sizeof *clear; ++j)
            widget_set_prop_int(cell[k], clear[j], 0);
    }
    int x = (375 - width[0] - width[1] - 8) / 2, y = form == FORM_TRAY ? 258 : 250;
    widget_move_resize(cell[0], x, y, width[0], CONFIRM_FLAT_H);
    widget_move_resize(cell[1], x + width[0] + 8, y, width[1], CONFIRM_FLAT_H);
}
/* Over the selection: each cell's text (flat.c). */
void confirm_labels(widget_t *w, canvas_t *canvas) {
    widget_t *cell[2] = { widget_lookup(w, "img_cancel", 0), widget_lookup(w, "img_enter", 0) };
    if (!cell[0] || !cell[1] || !P(canvas, CANVAS_LCD)) return;
    confirm_labels_flat(w, canvas, confirm_form(w));
}
/* The hold menu's card (hold_card_flat) or sheet (hold_sheet_paint): the navbar its header, the
 * list its rows. over: 0 before the dialog's children, 1 after them. */
void hold_paint(widget_t *w, canvas_t *canvas, int over) {
    widget_t *nav = w && w == st.qm_dialog ? widget_lookup(w, "view_navbar", 1) : (void *)0,
             *list = nav ? widget_lookup(w, "list_view", 1) : (void *)0;
    if (!list || !P(canvas, CANVAS_LCD)) return;
    unsigned fill = (unsigned)I(P(canvas, CANVAS_LCD), LCD_FILL_COLOR);
    rect_t card = { I(nav, W_X), I(nav, W_Y), I(nav, W_W), I(nav, W_H) + I(list, W_H) + HOLD_FOOT };
    if (!hold_sheet_paint(w, canvas, nav, list, over))
        hold_card_flat(canvas, &card, I(nav, W_H), over);
    canvas_set_fill_color(canvas, fill);
}
/* The toast (msginfo_dialog) and the update's dialog: stock's full-screen dialog, clear, under a
 * box sized to its lines. The serial's QR takes the box's colour on its own rect.
 * Since V1.34 the plain toast (kind 1) is one word-wrapping label, sized here to its wrapped lines;
 * V1.32's and its kinds 2 and 4 are hscroll_labels, a line each.
 */
#define TOAST_LABEL_W 331
#define TOAST_SIDE 14 /* under dialog.toast.w, the lines this far in from the box's sides */
#define TOAST_LINE 24
#define TOAST_PX 22
#define TOAST_PILL_PAD 4   /* dialog.toast.pill: its lines this far under its top and foot */
#define TOAST_WRAP_SIDE 16 /* ... wrapped, this far in from its sides, its corners TOAST_WRAP_R */
#define TOAST_WRAP_R 20
#define TOAST_PILL 0x2c2c30 /* its ground, in a 1 px ring */
#define TOAST_RING 0x3a3a3f
void toast_paint(widget_t *w, canvas_t *canvas) {
    /* a theme that places its toast (dialog.toast.y: Tether's pill) */
    if (!w || P(w, W_PARENT) != window_manager() || !theme()->toast_y) return;
    const char *name = widget_get_prop_str(w, "name", "");
    int qr = !tk_strcmp(name, "showsn_dialog");
    if (!qr && tk_strcmp(name, "msginfo_dialog") && tk_strcmp(name, "checkfw_dialog")) return;
    if (!widget_get_prop_int(w, "_toast", 0)) {
        widget_set_prop_int(w, "_toast", 1);
        widget_set_prop_int(w, "style:normal:bg_color", qr ? (int)TOAST_RGBA : 0);
        widget_set_prop_int(w, "style:normal:border_color", 0);
        if (qr) widget_set_prop_int(w, "style:normal:round_radius", 12);
    }
    if (qr || !P(canvas, CANVAS_LCD)) return;
    const theme_t *T = theme();
    /* dialog.toast.pill: its lines 8 less apart than the one line's capsule, 4 px under its top */
    int pill = T->toast_pill, top = T->toast_y ? T->toast_y : 138,
        size = T->toast_px ? T->toast_px : TOAST_PX,
        line = pill ? pill - 2 * TOAST_PILL_PAD : size + TOAST_LINE - TOAST_PX,
        pad = pill ? TOAST_PILL_PAD : 7;
    /* dialog.toast.w: the box at most that wide, its lines TOAST_SIDE in (a pill's wrapped
     * lines TOAST_WRAP_SIDE) */
    int most = T->toast_w ? T->toast_w : TOAST_LABEL_W,
        lw = T->toast_w ? T->toast_w - 2 * (pill ? TOAST_WRAP_SIDE : TOAST_SIDE) : TOAST_LABEL_W;
    int high = 0, widest = 0;
    for (unsigned i = 0, n = widget_count_children(w); i < n; ++i) {
        widget_t *c = widget_get_child(w, i);
        int wrap = !tk_strcmp(widget_get_type(c), "label");
        if (!wrap && tk_strcmp(widget_get_type(c), "hscroll_label")) continue;
        if (I(c, W_W) != lw) {
            widget_move_resize(c, (375 - lw) / 2, top + pad + high, lw, line);
            face_label(c, size);
            text_ink(c, 0xffffffffu, INK_LABEL);
            if (wrap) /* stock's 120 px: five lines */
                label_resize_to_content(c, lw, lw, line, 120);
        }
        const unsigned *s = widget_get_text(c);
        int px = size, chars = (int)wide_len(s);
        canvas_set_font(canvas, 0, px);
        int text = (int)(canvas_measure_text(canvas, s, chars) + 0.5f);
        if (text > widest) widest = text;
        high += I(c, W_H);
    }
    if (!high) return;
    unsigned fill = (unsigned)I(P(canvas, CANVAS_LCD), LCD_FILL_COLOR);
    if (pill) { /* over the bar, which it hides; one line a capsule, more rounded TOAST_WRAP_R */
        int one = high <= line, side = one ? TOAST_SIDE : TOAST_WRAP_SIDE;
        int bw = widest + 2 * side < most ? widest + 2 * side : most;
        /* over a list page's head pill (list_head.c), down to its foot */
        widget_t *top_page = page_under_dialogs();
        int foot = top_page && list_head_window(top_page) ? list_pill_foot() : 0;
        rect_t bar = { 0, 0, 375, foot > BAR_ROWS ? foot : BAR_ROWS },
               box = { (375 - bw) / 2, top, bw, high + 2 * pad },
               in = { box.x + 1, box.y + 1, box.w - 2, box.h - 2 };
        unsigned r = one ? (unsigned)pill / 2 : TOAST_WRAP_R;
        fill_box(canvas, &bar, RGBA(0), 0);
        fill_box(canvas, &box, RGBA(TOAST_RING), r);
        fill_box(canvas, &in, RGBA(TOAST_PILL), r - 1);
        canvas_set_fill_color(canvas, fill);
        return;
    }
    /* a line too long scrolls or wraps inside its label: never a box wider than that */
    int bw = widest + 44 < most ? widest + 44 : most;
    rect_t box = { (375 - bw) / 2, top, bw, high + 15 };
    fill_box(canvas, &box, TOAST_RGBA, 12);
    canvas_set_fill_color(canvas, fill);
}

/***************************************************************************************************
 * Row paint and ringnav_paint
 **************************************************************************************************/

/* Load and settle the painted surface's selection, then draw it behind the rows: the card (a dot
 * on Home). */
void paint_selection(widget_t *w, canvas_t *canvas) {
    if (kind(w)) st.sel_w = st.sel_widget = (void *)0;
    if (!w || !canvas || !kind(w)) return;
    widget_t *top = window_manager_get_top_window(window_manager());
    int i, shown = !st.touch_mode;
    widget_t *own = window_of(w);
    if (own && own != top && slides(top)) {
        /* The page under a sliding one, painted into the animator's snapshot: draw the row it
         * holds. Loading, recall and settling read the top page's state, so none of it runs.
         * A pending untouch is a Return by button, which shows the row of the page behind. A
         * carousel shows its selected card, as below. */
        if (!usable() || !load_rows(&g_menu, w) || g_menu.kind == 3) return;
        i = index_of(&g_menu, widget_get_prop_int(w, SEL, -1));
        top = own;
        if (st.untouch_timer) shown = 1;
    } else {
        if (surface((void *)0, (void *)0) != w) return;
        if (!load(&g_menu, w, !pointer_down())) {
            cancel_center();
            return;
        }
        if (st.center_timer && !pending_matches(top, &g_menu)) cancel_center();
        if (g_menu.kind == 3) return; /* a carousel shows its selected card */
        i = reconcile(&g_menu, !moving(&g_menu) && !pointer_down());
        glass_settle(&g_menu);
    }
    /* Touch hides the selection until the wheel or a button, except on Home (iPod's list) and a
     * pop-up's buttons, which open on their first (Cancel). */
    int home = home_menu(top);
    if (home && i >= 0) coverflow_home_row(w, g_menu.at[i], g_menu.id[i], 1);
    if (i < 0 || (!shown && !home && g_menu.kind != 4)) return;
    rect_t r = bounds(&g_menu, i), old;
    /* A boundary detent nudges the selection against the end until it springs back. */
    if (fx_live(w) && st.bump_dir) r.y -= st.bump_dir * theme()->bump_px;
    if (r.w < 5 || r.h < 5 || !P(canvas, CANVAS_LCD)) return;
    void *lcd = P(canvas, CANVAS_LCD);
    unsigned fill_color = (unsigned)I(lcd, LCD_FILL_COLOR);
    unsigned stroke_color = (unsigned)I(lcd, LCD_STROKE_COLOR);
    if (!clip_surface(canvas, &g_menu, &old)) return;
    int form = g_menu.kind == 4 ? confirm_form(g_menu.w) : FORM_NONE;
    if (form) { /* the cell itself, not nudged */
        widget_t *e = g_menu.at[i];
        rect_t cell = { I(e, W_X), I(e, W_Y), I(e, W_W), I(e, W_H) };
        confirm_lit(canvas, &cell);
        st.sel_w = w;
        st.sel_row = i;
        st.sel_y = cell.y + cell.h / 2;
        canvas_set_fill_color(canvas, fill_color);
        canvas_set_stroke_color(canvas, stroke_color);
        canvas_set_clip_rect(canvas, &old);
        return;
    }
    /* A list row gets the full surface width; a grid tile keeps its own rect. */
    int tile = 2 * r.w < I(g_menu.w, W_W);
    if (!tile) {
        r.x = 0;
        r.w = I(g_menu.w, W_W);
        /* The Library's row is a button over the top BODY of its pitch: the card takes the whole
         * row, or the last row's leaves a strip at the screen's bottom. */
        widget_t *row = P(g_menu.at[i], W_PARENT);
        if (!I(g_menu.at[i], W_Y) && is_row(row) && I(row, W_H) > r.h) r.h = I(row, W_H);
    }
    /* the card (sel_widget), the scheme's fill under the rows' own ink */
    const scheme_t *S = scheme();
    st.sel_widget = home ? P(g_menu.at[i], W_PARENT) : g_menu.at[i];
    st.sel_home = home;
    if (home) {
        /* on the glass's curve under home.rows.glass (home_menu.c), the accent: the one lit mark */
        rect_t dot = { home_menu_dot_x(w, r.y + r.h / 2, HOME_DOT_X), r.y + (r.h - HOME_DOT) / 2,
                       HOME_DOT, HOME_DOT };
        fill_box(canvas, &dot, RGBA(S->tones[0]), HOME_DOT / 2);
    } else { /* Sudo's card: inset from the glass's edges, its corners rounded */
        const theme_t *T = theme();
        int grid = tile && g_menu.kind != 4; /* pop-up buttons keep their row inset */
        int in = grid             ? TILE_INSET
                 : T->sel_inset_x ? T->sel_inset_x
                                  : SEL_INSET,
            vertical = grid   ? TILE_INSET
                       : tile ? 0
                              : T->sel_inset_y; /* a theme's row inset */
        rect_t card = { r.x + in, r.y + vertical, r.w - 2 * in, r.h - 2 * vertical };
        int radius = tile ? SEL_RADIUS
                     : T->sel_radius && 2 * T->sel_radius <= card.h
                         ? T->sel_radius
                         : pill_radius(g_menu.at[i], card.h, in);
        unsigned sheet = hold_sheet_sel(w, &r, &radius); /* a hold sheet's row: the design's */
        fill_box(canvas, sheet ? &r : &card, RGBA(sheet ? sheet : S->fill), radius);
    }
    st.sel_w = w;
    st.sel_row = i;
    st.sel_y = r.y + r.h / 2;
    if (g_menu.at[i] != st.marq_row || g_menu.id[i] != st.marq_id) {
        st.marq_row = g_menu.at[i];
        st.marq_id = g_menu.id[i];
        rearm(&st.marq_timer, marq_moved, 0);
    }
    /* a pop-up button's tile: framed white */
    if (g_menu.kind == 4 && r.w < I(g_menu.w, W_W)) frame_box(canvas, &r, 0xffffffff, SEL_RADIUS);
    /* Save/restore explicitly: this firmware's canvas_save/restore cover neither clip nor
     * either color, and the global alpha is deliberately never touched. */
    canvas_set_fill_color(canvas, fill_color);
    canvas_set_stroke_color(canvas, stroke_color);
    canvas_set_clip_rect(canvas, &old);
}

/* The theme's scrollbar (theme_t.sb_*), a thumb alone: stock's mobile bar fades, so it is drawn
 * from the list's border paint, after its children, in a final colour. list_bar is the scroll_bar_m
 * of a list that scrolls: stock's max is at least the bar's own h, which can pass a short list's,
 * so the content is read off its sibling. A table's virtual height also stands in for that max
 * (*table): stock sets its bar only from its client's scroll, so before the first scroll the max is
 * none, or an asset's 1000. ponytail: a type compare per list paint under the theme only; cache the
 * bar per list if paints get heavy. */
static widget_t *list_bar(widget_t *w, int *table) {
    const char *type = widget_get_type(w);
    if (tk_strcmp(type, "list_view") && tk_strcmp(type, "table_view")) return (void *)0;
    widget_t *bar = (void *)0;
    int scrolls = 0;
    for (unsigned i = 0, n = widget_count_children(w); i < n; ++i) {
        widget_t *c = widget_get_child(w, i);
        const char *t = widget_get_type(c);
        if (!tk_strcmp(t, "scroll_bar_m"))
            bar = c;
        else if (!tk_strcmp(t, "scroll_view"))
            scrolls |= I(c, VIEW_CONTENT_H) > I(c, W_H);
        else if (!tk_strcmp(t, "table_client"))
            scrolls |= (*table = table_client_get_virtual_h(c)) > I(c, W_H);
    }
    return scrolls ? bar : (void *)0;
}
static void paint_scrollbar(canvas_t *canvas, widget_t *bar, int table) {
    const theme_t *T = theme();
    void *list = P(bar, W_PARENT), *lcd = P(canvas, CANVAS_LCD);
    int max = table ? table : I(bar, BAR_MAX), value = I(bar, BAR_VALUE);
    int y0 = I(canvas, CANVAS_Y), h = I(list, W_H);
    int top = (y0 > T->sb_top ? y0 : T->sb_top) - y0,
        bottom = (y0 + h < T->sb_bottom ? y0 + h : T->sb_bottom) - y0, track = bottom - top;
    if (!lcd || max <= 0 || track <= 0) return;
    /* list.chin: the thumb the band's share of the track, where the band's top is */
    int band = T->chin_top ? BAR_ROWS + geom_val(V_LIST_END) - y0 : 0;
    if (band > 0 && band < h) h = band;
    int len = track * h / max;
    if (len < T->sb_min) len = T->sb_min;
    if (len > track) len = track;
    value = value < 0 ? 0 : value > max ? max : value;
    while (max >> 22) max >>= 1, value >>= 1; /* (track - len) * value stays in an int */
    int at = band > 0 ? track * value / max : (track - len) * value / max;
    if (at > track - len) at = track - len;
    rect_t r = { I(list, W_W) - T->sb_right - T->sb_w, top + at, T->sb_w, len };
    unsigned fill = (unsigned)I(lcd, LCD_FILL_COLOR), c = 0xff000000u | T->sb_thumb;
    for (int i = 0; i < len; ++i) { /* radius 2: two round rows at each end, one fill between */
        if (i != 2 || len <= 4) {
            round_row(canvas, &r, 2, i, c);
            continue;
        }
        canvas_set_fill_color(canvas, (RGBA(c & 0xffffffu) & 0xffffffu) | 0xff000000u);
        canvas_fill_rect(canvas, r.x, r.y + 2, r.w, len - 4);
        i = len - 3;
    }
    canvas_set_fill_color(canvas, fill);
}

/* Stock paints children first and calls this with the surface's canvas origin restored. */
void edit_paint(widget_t *w, canvas_t *canvas);
int ringnav_paint(widget_t *w, canvas_t *canvas) {
    if (st.pull_page && !pull_live()) pull_cancel();
    int result = stock_paint_trampoline(w, canvas);
    glass_chin(w, canvas);
    night_paint(canvas);
    coverflow_paint(w, canvas);
    lockscreen_paint(w, canvas);
    if (w == st.cf_letter_surface && st.cf_letter &&
        (st.cf_letter_held || (unsigned)time_now_ms() - st.cf_letter_at < LETTER_MS) &&
        P(canvas, CANVAS_LCD)) {
        unsigned fill = (unsigned)I(P(canvas, CANVAS_LCD), LCD_FILL_COLOR);
        cf_label(w, canvas);
        canvas_set_fill_color(canvas, fill);
    }
    edit_paint(w, canvas);
    rate_fill_paint(w, canvas);
    if (theme()->sb_w) {
        int table = 0;
        widget_t *bar = w ? list_bar(w, &table) : (void *)0;
        if (bar) paint_scrollbar(canvas, bar, table);
    }
    qr_paint(w, canvas);
    page_tabs_paint(w, canvas);
    peq_paint(w, canvas);
    battery_paint(w, canvas);
    visualizer_paint(w, canvas);
    /* Even a page with no navigable pane must end pending input when it is painted. */
    if (st.center_timer || st.home_surface) {
        widget_t *wm = window_manager(), *top = window_manager_get_top_window(wm);
        if (!usable() || window_manager_is_animating(wm) || top != st.center_top) cancel_center();
        if (!carousel_page(top)) st.home_surface = (void *)0;
    }
    paint_chevrons(w, canvas);
    paint_letter(w, canvas);
    paint_cover(w, canvas);
    slider_scrub(w, canvas);
    quick_scrub(w, canvas);
    if (w && st.np_lrc && P(w, W_PARENT) == st.np_lrc) lyrics_paint(w, canvas);
    paint_caps(w, canvas);
    paint_value(w, canvas);
    paint_section(w, canvas);
    hold_paint(w, canvas, 1);
    coverflow_home_clip(w, canvas, 0);
    st.paint_w = w ? P(w, W_PARENT) : (void *)0;
    return result;
}
