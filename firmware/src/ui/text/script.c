/* Per-script display: which face draws which characters, what happens where a face lacks them,
 * and the per-character rules other files ask about (peq.h's script.c heading: script_cjk,
 * script_upper). The build's half is tools/build.py's font block: the faces' ranges, and the
 * letters stock's font gains. Not here: sorting, letter groups, lyric search folding and the UI's
 * own language (docs/internals.md#themes, Scripts). */
#include "ui/core/navigation.h"

static const unsigned short bold_ranges[] = BOLD_RANGES, glyph_ranges[] = GLYPH_FALLBACK_RANGES;

/* 1 iff c is in one of r's k / 2 first-last pairs. */
static int in_ranges(unsigned c, const unsigned short *r, unsigned k) {
    unsigned i = 0;
    while (i < k && (c < r[i] || c > r[i + 1])) i += 2;
    return i < k;
}

/* 1 iff bold.ttf's cmap has c. */
static int bold_has(unsigned c) {
    return in_ranges(c, bold_ranges, sizeof bold_ranges / sizeof *bold_ranges);
}

/* A language pack's font, for the characters GLYPH_FALLBACK_RANGES lists: right-to-left scripts and
 * their joining and direction controls, which no face here has (build.py checks stock's maps none).
 * language.c copies it to the Q2; it is read at the first such character drawn or measured, the
 * UI thread's. Without it they stay as before: stock's blank .notdef. */
#define GLYPH_FONT PEQ_ROOT "/mnt/data/q2-font.ttf"
#define GLYPH_FONT_BYTES (4u << 20)
static struct {
    int tried;
    font_t *font;
    void *bytes; /* stb reads them as long as the font lives: for good */
} gf;

/* 1 iff the n bytes are a font stb can open without reading outside them: sfnt version 0x10000 or
 * true, a directory that fits, every table inside the file, and what stb's init reads there: cmap,
 * head, hhea, hmtx, loca and glyf present (the first record of a tag counts; offset 0 is "none" to
 * stb), head 54 bytes, hhea 36, maxp 6 when present, cmap room for its record count. A font with no
 * glyf takes stb's CFF path, which is bound by 512 MB, not the table: so OTTO and CFF fonts are
 * refused outright, as is 'ttcf' (its first font's directory is not at 0, and is not walked here).
 * ponytail: stops a cut or short file and everything init reads; a file made to deceive can still
 * fault at draw time, where stb follows offsets and counts inside the cmap subtables, hmtx, kern,
 * GPOS, loca and glyf. A walk of each table stb reads would lift it. */
int sfnt_whole(const unsigned char *b, unsigned n) {
    static const struct {
        char tag[5];
        unsigned min;
    } need[] = { { "cmap", 4 }, { "head", 54 }, { "hhea", 36 }, { "hmtx", 0 },
                 { "loca", 0 }, { "glyf", 0 },  { "maxp", 6 } };
    unsigned v, t, i, k;
#define BE32(p) ((unsigned)(p)[0] << 24 | (p)[1] << 16 | (p)[2] << 8 | (p)[3])
    if (n < 12) return 0;
    v = BE32(b);
    if (v != 0x10000 && v != 0x74727565) return 0;
    t = b[4] << 8 | b[5];
    if (12 + 16 * t > n) return 0;
    for (i = 0; i < t; ++i) {
        const unsigned char *r = b + 12 + 16 * i;
        unsigned off = BE32(r + 8), len = BE32(r + 12);
        if (len > n || off > n - len) return 0;
    }
    for (k = 0; k < sizeof need / sizeof *need; ++k) {
        const unsigned char *r = b + 12;
        for (i = 0; i < t && memcmp(r, need[k].tag, 4); ++i) r += 16;
        if (i == t || !BE32(r + 8)) {
            if (k < 6) return 0; /* maxp may be absent */
            continue;
        }
        if (BE32(r + 12) < need[k].min) return 0;
        if (k == 0 && BE32(r + 12) < 4 + 8u * (b[BE32(r + 8) + 2] << 8 | b[BE32(r + 8) + 3]))
            return 0;
    }
    return 1;
#undef BE32
}

/* 1 iff font (font_t's name heads it) is bold.ttf, which the build cut to a few scripts, and lacks
 * chr: a painter or a label that names bold outright (the flat titles, the slider's caption) shows
 * a translation's letters in stock's face rather than blanks. */
static int subset_lacks(const font_t *font, unsigned chr) {
    return !strcmp((const char *)font, "bold") && !bold_has(chr);
}

/* font_get_glyph, which the build jumps here from (a leaf: FONT_GLYPH_LEAF), the whole of it: the
 * font's get_glyph, the pack's font's for a character it is for, stock's default.ttf's for one a
 * subset face lacks. Bad params (0x10) as stock's for no font, no get_glyph or no glyph. */
int ringnav_font_glyph(font_t *font, unsigned chr, unsigned size, void *glyph) {
    if (in_ranges(chr, glyph_ranges, sizeof glyph_ranges / sizeof *glyph_ranges)) {
        if (!gf.tried) {
            unsigned n = 0;
            gf.tried = 1;
            gf.bytes = read_all(GLYPH_FONT, GLYPH_FONT_BYTES, &n);
            if (gf.bytes && !sfnt_whole(gf.bytes, n)) {
                free(gf.bytes), gf.bytes = 0;
                unlink(GLYPH_FONT);
            }
            gf.font = gf.bytes ? font_stb_create("q2-font", gf.bytes) : (font_t *)0;
        }
        if (gf.font) font = gf.font;
    } else if (font && subset_lacks(font, chr)) {
        font_t *stock = font_manager_get_font(font_manager(), "default", size);
        if (stock) font = stock;
    }
    int (*get)(font_t *, unsigned, unsigned, void *) = font ? P(font, FONT_GET_GLYPH) : (void *)0;
    return get && glyph ? get(font, chr, size, glyph) : 0x10;
}
