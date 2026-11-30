/* Cover Flow's renderer: the depth projection, the cover pool and the frame, split out of
 * coverflow.c. */
#include "coverflow.h"
#include "ui/library/playlist_art.h"

/* Depth (docs/internals.md#coverflow-depth), after PictureFlow's renderer: every cover within reach
 * of the visual position is projected column by column into one frame bitmap, farthest first, with
 * its reflection, then the frame is drawn over the slide_menu, whose own children stay empty. All
 * integer: 16.16 turns and rotations, geometry in 1/16 px, row spans in 1/256 px. */
/* the active theme's Cover Flow values, copied at page open (cf_restyle) */
cf_style_t cfs __attribute__((section(".scratch")));
/* with them, cf_restyle's: a side cover's sine, and its near edge's screen x (1/16 px), at t = 1;
 * the horizon's row (1/256 px) */
static int cf_s1 __attribute__((section(".scratch")));
static int cf_rest16 __attribute__((section(".scratch")));
static int cf_top256 __attribute__((section(".scratch")));
#define CF_SWING_T (CF_ONE * 45 / 100)
/* the horizon every cover shares, and a cover h high (1/256 px)'s top row on it */
#define CF_TOP256(h) (cf_top256 - (h) * cfs.horizon / 100)

int cf_floor(float x) {
    int i = (int)x;
    return i - (x < (float)i);
}
int cf_round(float x) { return cf_floor(x + .5f); }
float cf_smooth(float x) {
    x = x < 0 ? 0 : x > 1 ? 1 : x;
    return x * x * (3 - 2 * x);
}

/* cos and sin of 0 to CF_ANGLE (60) degrees in 16 steps, 16.16 */
static const int cf_cos[17] = { 65536, 65396, 64975, 64277, 63303, 62058, 60547, 58777, 56756,
                                54491, 51993, 49273, 46341, 43211, 39896, 36410, 32768 };
static const int cf_sin[17] = { 0,     4286,  8554,  12785, 16962, 21066, 25080, 28986, 32768,
                                36410, 39896, 43211, 46341, 49273, 51993, 54491, 56756 };
/* the same of 0 to 90 degrees, for a theme's other tilt */
const int cf_cos90[17] = { 65536, 65220, 64277, 62714, 60547, 57798, 54491, 50660, 46341,
                           41576, 36410, 30893, 25080, 19024, 12785, 6424,  0 };
static const int cf_sin90[17] = { 0,     6424,  12785, 19024, 25080, 30893, 36410, 41576, 46341,
                                  50660, 54491, 57798, 60547, 62714, 64277, 65220, 65536 };

/* p's c and s at a (16.16) of the way to CF_ANGLE, or of the way to 90 degrees if other. */
void turn(int a, int other, pose_t *p) {
    const int *cs = other ? cf_cos90 : cf_cos, *sn = other ? cf_sin90 : cf_sin;
    int i = a >> 12, f = a & 4095;
    p->c = cs[i] + (i < 16 ? (cs[i + 1] - cs[i]) * f >> 12 : 0);
    p->s = sn[i] + (i < 16 ? (sn[i + 1] - sn[i]) * f >> 12 : 0);
}

void pose(int t, pose_t *p) {
    int a = t < CF_ONE ? t : CF_ONE, other = cfs.tilt != CF_ANGLE;
    p->eye = CF_EYE16;
    turn(other ? a * cfs.tilt / 90 : a, other, p);
    if (t < CF_ONE) {
        /* xc = A t + B t^2: x1 at t = 1, arriving at the stack's xs slope, and quick at
         * first, so the covers turning in and out mid-step keep clear of each other. */
        int sq = (int)((unsigned)t * (unsigned)t >> 16);
        p->xc = (16 * (2 * cfs.x1 - cfs.xs) * t + 16 * (cfs.xs - cfs.x1) * sq) >> 16;
        p->zc = 16 * cfs.z1 * t >> 16;
        if (cfs.swing == 2) p->xc = 16 * cfs.x1 * t >> 16; /* straight out, as it turns */
        if (cfs.swing == 1) {
            /* Depth follows the turn, less a small swell of lift px mid-way. The near edge's screen
             * x is two parabolas meeting flat at 45% of the way, 3 px past its rest place, and xc
             * follows from it, so the far edge goes on swinging out with no corner in the path.
             * t = 1 lands on the rest pose below. */
            p->zc = 16 * cfs.z1 * (p->s >> 4) / (cf_s1 >> 4) - (16 * cfs.lift * (t - sq) >> 16);
            int den = CF_EYE16 + p->zc - (CF_HALF16 * p->s >> 16);
            int peak = cf_rest16 + 48, rising = t < CF_SWING_T;
            int q =
                ((rising ? CF_SWING_T - t : t - CF_SWING_T) << 12) /
                (rising ? CF_SWING_T : CF_ONE - CF_SWING_T); /* 0 at the peak, 4096 at each end */
            int near = peak - ((rising ? peak - CF_HALF16 : 48) * (q * q >> 12) >> 12);
            p->xc = near * den / CF_EYE16 - (CF_HALF16 * p->c >> 16);
            /* The eye draws back mid-turn, by eye_turn (1 - t^4), so the far edge is less steep.
             * Depth goes with it, which keeps the near edge's place and height; at t = 0 and 1 no
             * pixel moves. */
            p->eye += 16 * cfs.eye_turn * (CF_ONE - (int)((unsigned)sq * (unsigned)sq >> 16)) >> 16;
            p->zc = p->eye * den / CF_EYE16 - p->eye + (CF_HALF16 * p->s >> 16);
        }
        p->bright = 256 - ((256 - cfs.bright1) * t >> 16);
    } else {
        int e = t - CF_ONE;
        p->xc = 16 * cfs.x1 + (cfs.xs * e >> 12);
        p->zc = 16 * cfs.z1 + (cfs.zs * e >> 12);
        if (e < CF_ONE)
            p->bright = cfs.bright1 - ((cfs.bright1 - cfs.bright2) * e >> 16);
        else if (cfs.third) /* whole from the second on; with no thumb, seven covers, gone half a
                             * step past the third, where the ring's reach ends */
            p->bright = cfs.thumb || e < 2 * CF_ONE ? cfs.bright2
                        : e < 5 * CF_ONE / 2        ? cfs.bright2 * (5 * CF_ONE / 2 - e) >> 15
                                                    : 0;
        else
            p->bright = e < 2 * CF_ONE ? cfs.bright2 * (2 * CF_ONE - e) >> 16 : 0;
    }
}

/* Screen x (1/16 px right of the centre line) of the cover point u (1/16 px from its middle). */
int project(const pose_t *p, int u) {
    return (p->xc + (u * p->c >> 16)) * p->eye / (p->eye + p->zc - (u * p->s >> 16));
}
#ifdef PEQ_HOST
/* For test/coverflow.py: the follower's state, and a lead (< 0: none) to render at. */
void cf_thumb(float *out) {
    out[0] = th.pos, out[1] = th.vel, out[2] = th.goal, out[3] = th.lead, out[4] = th.rate;
    out[5] = (float)th.on, out[6] = (float)th.jump, out[7] = (float)th.lean;
    out[8] = (float)th.fold, out[9] = th.enter, out[10] = th.fold_off, out[11] = th.fold_vel;
    out[12] = th.arch;
}
void cf_thumb_lead(float lead) { th.on = lead >= 0, th.lead = lead >= 0 ? lead : 0; }
/* For test/coverflow.py: the arch formed so far (0: none), to render at. */
void cf_thumb_arch(float arch) { th.on = arch > 0, th.arch = arch; }
/* For test/coverflow.py: going by letters, the row leaning lean (0: not). */
void cf_thumb_lean(int lean) { th.on = th.jump = lean != 0, th.lean = lean; }
/* For test/coverflow.py: folding out of a row leaning lean since at (0: not). */
void cf_thumb_fold(int lean, unsigned at) {
    th.on = th.fold = lean != 0, th.jump = 0, th.lean = lean, th.fold_at = at;
    th.fold_off = th.fold_vel = 0;
}
/* For test/coverflow.py: a cover's brightness at rest, t (16.16) albums out. */
int cf_pose_bright(int t) {
    pose_t p;
    pose(t, &p);
    return p.bright;
}
/* For test/coverflow.py: an edge's path, finer than a frame's pixels. */
int cf_path_x(int t, int u) {
    pose_t p;
    pose(t, &p);
    return project(&p, u);
}
#endif

/* The cover point under screen x dx (1/16 px right of the centre line), the inverse of project;
 * 0 when the column misses the cover. *h gets the cover's projected height there (1/256 px). */
int unproject(const pose_t *p, int dx, int *u, int *h) {
    int den = (p->eye * p->c + dx * p->s) >> 16;
    if (den <= 0) return 0;
    *u = (dx * (p->eye + p->zc) - p->eye * p->xc) / den;
    if (*u < -CF_HALF16 || *u >= CF_HALF16) return 0;
    *h = ART_SIZE * 256 * p->eye / (p->eye + p->zc - (*u * p->s >> 16));
    return 1;
}

/* colour (alpha ignored) under what is already at px, covering cov (of 256) of the pixel */
HOT void put(unsigned *px, unsigned colour, unsigned cov) {
    unsigned a = *px >> 24, have = a + (a >> 7), w = cov * (256 - have) >> 8;
    if (!a && cov == 256) {
        *px = colour | 0xff000000u;
        return;
    }
    if (!w) return;
    have += w;
    *px = ((*px & 0xffffffu) + shade(colour, w)) | (have > 255 ? 255u : have) << 24;
}

/* One texture column (its texels adjacent: coverflow.h's CF_TEXELS) h high (1/256 px) on the
 * horizon at frame column col, its partial end rows by coverage, then its reflection fading out
 * below; dimmed towards black. */
static void column(shelf_t *f, int col, const unsigned *tex, int h, int bright, int inset) {
    if (h < 16) return;
    unsigned *d = f->d + col;
    int top = CF_TOP256(h), bottom = top + h, step = (ART_SIZE << 20) / (h >> 4);
    int ins = h * inset / (ART_SIZE * 256), clipped_top = top + ins, clipped_bottom = bottom - ins;
    int solid_top = f->solid_top[col], solid_bottom = f->solid_bottom[col];
    int y = clipped_top >> 8, end = (clipped_bottom + 255) >> 8,
        last = end < cfs.view_h ? end : cfs.view_h;
    int first = y, final = end - 1; /* the rows the edges cross */
    int v = (((y << 8) + 128 - top) >> 4) * step >> 4, pitch = f->pitch; /* v: 16.16 texel row */
    if (y < 0) v -= y * step, y = 0;
    unsigned *px = d + y * pitch;
    int whole = bright >= 256; /* the texel as it is: shade(t, 256) is its colour */
    while (y < last) {
        if (y >= solid_top && y < solid_bottom) {
            int skip = solid_bottom - y;
            v += skip * step, px += skip * pitch, y = solid_bottom;
            continue;
        }
        int run = y < solid_top && solid_top < last ? solid_top : last; /* up to the opaque span */
        for (; y < run; ++y, v += step, px += pitch) {
            unsigned cov = 256, t;
            if (y == first || y == final) { /* only the edge rows' centres can fall off the art */
                int from = y << 8 > clipped_top ? y << 8 : clipped_top,
                    to = (y + 1) << 8 < clipped_bottom ? (y + 1) << 8 : clipped_bottom;
                cov = (unsigned)(to - from);
                t = tex[v < 0 ? 0 : v >> 16 >= ART_SIZE ? ART_SIZE - 1 : v >> 16];
            } else
                t = tex[v >> 16];
            put(px, whole ? t : shade(t, (unsigned)bright), cov); /* put ignores t's alpha */
        }
    }
    /* The reflection starts where the body ends, sharing the row the body only partly covers. */
    int reflect = h * cfs.reflect / ART_SIZE, stop = (bottom + reflect + 255) >> 8;
    int fade = (256 << 16) / reflect; /* fading per 1/256 px, 16.16 */
    unsigned dim = (unsigned)bright * cfs.reflect_top >> 8;
    if (stop > cfs.view_h) stop = cfs.view_h;
    for (y = (bottom + ins) >> 8, px = d + y * pitch; y < stop; ++y, px += pitch) {
        int from = y << 8 > bottom + ins ? y << 8 : bottom + ins,
            dist = ((from + ((y + 1) << 8)) >> 1) - bottom;
        if (dist >= reflect) break;
        if (y < 0 || (y >= solid_top && y < solid_bottom)) continue;
        int mirrored = dist * step >> 8 >> 16; /* texel rows up from the bottom edge */
        int row = ART_SIZE - 1 - (mirrored >= ART_SIZE ? ART_SIZE - 1 : mirrored);
        unsigned cov =
            (unsigned)(((y + 1) << 8) - from) * (256u - (unsigned)(dist * fade >> 16)) >> 8;
        put(px, shade(tex[row], dim), cov);
    }
    /* The rows this body covers whole are opaque now: join them to the known span, or keep the
     * longer of the two. */
    int s0 = (clipped_top + 255) >> 8, s1 = clipped_bottom >> 8;
    s0 = s0 < 0 ? 0 : s0, s1 = s1 > cfs.view_h ? cfs.view_h : s1;
    if (s1 <= s0) return;
    if (solid_bottom > solid_top && s0 <= solid_bottom && s1 >= solid_top) {
        s0 = s0 < solid_top ? s0 : solid_top;
        s1 = s1 > solid_bottom ? s1 : solid_bottom;
    } else if (s1 - s0 <= solid_bottom - solid_top)
        return;
    f->solid_top[col] = (short)s0, f->solid_bottom[col] = (short)s1;
}

#ifdef PEQ_HOST
/* test/coverflow.py's column_fuzz: column() alone, on the caller's frame and solid span (solid[0]
 * its top, solid[1] its bottom, kept), the open page's values. */
void cf_column(unsigned *d, int pitch, short *solid, int col, const unsigned *tex, int h,
               int bright, int inset) {
    static shelf_t f;
    f.d = d, f.pitch = pitch, f.solid_top[col] = solid[0], f.solid_bottom[col] = solid[1];
    column(&f, col, tex, h, bright, inset);
    solid[0] = f.solid_top[col], solid[1] = f.solid_bottom[col];
}
#endif

/* The cover t (16.16, signed) turns from the visual position, under what is drawn. */
static unsigned short cf_inset[ART_SIZE]
    __attribute__((section(".scratch"))); /* 1/256 texel, symmetric */

/* Copy the theme's Cover Flow values to cfs. */
void cf_restyle(void) {
    pose_t rest;
    cfs = theme()->cf;
    pose(CF_ONE, &rest);
    cf_s1 = rest.s, cf_rest16 = project(&rest, CF_HALF16);
    cf_top256 = 256 * cfs.top + 40960 * cfs.horizon / 100;
}
/* cf_inset follows the theme's radius. */
static void cf_corners(void) {
    static short filled __attribute__((section(".scratch")));
    int radius = cfs.radius;
    if (radius == filled) return;
    filled = (short)radius;
    int r = ART_SIZE * radius / 166;
    memset(cf_inset, 0, sizeof cf_inset);
    for (int k = 0; k < r; ++k)
        cf_inset[k] = cf_inset[ART_SIZE - 1 - k] = (unsigned short)(arc_out(r, k) * 16);
}

/* One mapping of the art across a cover, at rest (draw_cover) and in the row (draw_quad): the texel
 * (0 at the far edge) at x of n from the far edge, the near half q (of 256) times as wide as the
 * far half; 256 spaces them evenly. Unsigned, x q stays under 2^32 / ART_SIZE. */
static int cf_texel(int x, int n, int q) {
    unsigned k = (unsigned)x * (unsigned)q * ART_SIZE / (unsigned)((n - x) * 256 + x * q);
    return k >= ART_SIZE ? ART_SIZE - 1 : (int)k;
}
/* A cover's q, near and far heights hn and hf: on the screen (per hf), r, from 1 at
 * coverflow.shelf.art_persp 0 to the plane's own hn / hf at 100; over the plane's own spacing
 * (per hn), r / (hn / hf), so 100 leaves it exactly as it is. */
static int cf_art_q(int hn, int hf, int per) {
    return ((hf + (hn - hf) * cfs.art_persp / 100) << 8) / per;
}

/* A right-hand cover's pose p, mirrored to the left when side < 0. */
void draw_posed(shelf_t *f, const pose_t *p, int side, const unsigned *tex) {
    if (p->bright <= 0 || !tex) return;
    int a = project(p, -CF_HALF16), b = project(p, CF_HALF16);
    int lo = (16 * CF_CX + (a < b ? a : b)) >> 4, hi = (16 * CF_CX + (a < b ? b : a)) >> 4;
    /* the edges' depths: far over near is the near edge's height over the far edge's */
    int dn = p->eye + p->zc - (CF_HALF16 * p->s >> 16), df = dn + 2 * (CF_HALF16 * p->s >> 16);
    int q = cf_art_q(df, dn, df);
    for (int v = lo; v <= hi; ++v) { /* v: the column as if the cover were on the right */
        int col = side > 0 ? v : 2 * CF_CX - 1 - v, u, h;
        if (col < 0 || col >= CF_VIEW_W || !unproject(p, (2 * v + 1 - 2 * CF_CX) * 8, &u, &h))
            continue;
        int k = cf_texel(u + CF_HALF16, 2 * CF_HALF16, q);
        column(f, col, tex + (side > 0 ? k : ART_SIZE - 1 - k) * ART_SIZE, h, p->bright,
               cf_inset[k]);
    }
}

static void draw_cover(shelf_t *f, int t, const unsigned *tex) {
    pose_t p;
    int side = t < 0 ? -1 : 1;
    arch_pose(t * side, &p);
    draw_posed(f, &p, side, tex);
}

/* A cover whose near and far edges have left its pose, between xl and xr (1/16 px right of the
 * centre line), its height hl to hr (1/256 px) straight across; the shorter edge is the far one. */
void draw_quad(shelf_t *f, int xl, int xr, int hl, int hr, const unsigned *tex, int bright) {
    int lo = (16 * CF_CX + xl) >> 4, hi = (16 * CF_CX + xr) >> 4;
    int left = hr < hl, hf = left ? hr : hl, q = hf > 0 ? cf_art_q(hl + hr - hf, hf, hf) : 256;
    lo = lo < 0 ? 0 : lo, hi = hi >= CF_VIEW_W ? CF_VIEW_W - 1 : hi;
    for (int col = lo; xr > xl && col <= hi; ++col) {
        int dx = (2 * col + 1 - 2 * CF_CX) * 8 - xl;
        if (dx < 0 || dx >= xr - xl) continue;
        float p = (float)dx / (float)(xr - xl);
        int k = cf_texel(left ? xr - xl - dx : dx, xr - xl, q);
        k = left ? ART_SIZE - 1 - k : k;
        column(f, col, tex + k * ART_SIZE, (int)((float)hl + (float)(hr - hl) * p), bright,
               cf_inset[k]);
    }
}

/* Covers decoded either side: more under a thumb theme, whose row shows about 11. */
static int fx_reach(void) { return cfs.thumb ? CF_WIDE_REACH : CF_REACH; }

/* Whether the shelf draws its cover t (16.16) out. Still (nothing moving: cf_still, set only for
 * coverflow_paint's own render), the seven it always has. Moving, all of the
 * ring, fx_reach each side: the cover coming in at either edge is whole from its first pixel, its
 * reflection too, and the ring's ends add nothing to the frame. */
static int cf_still, fx_still; /* fx_still: the frame's, drawn */
#ifdef PEQ_HOST
void cf_shelf_still(int still) { cf_still = still; }
#endif
static int shelf_draws(int t) { return !cf_still || ABS(t) <= CF_REACH * CF_ONE; }

/* The ring slot of the k-th nearest pair's nearer (i 0) or farther (i 1) cover at frac: the side
 * the position is moving away from is farther. */
static int slot(int frac, int k, int i) {
    return (i == 0) == (frac < 0) ? CF_REACH - k : CF_REACH + k;
}

/* The shelf at frac (16.16, -CF_ONE/2 to under CF_ONE/2) past its centre cover: ring[j] is the
 * texture of the cover j - CF_REACH from the centre, or 0 to leave it out, j from CF_REACH -
 * fx_reach to CF_REACH + fx_reach. Nearest first; nearer covers and their reflections overlap
 * farther ones. */
void coverflow_render(unsigned *d, int pitch, int frac, const unsigned *const *ring) {
    if (!cfs.eye) cf_restyle(); /* once, for callers which render without opening the page */
    cf_corners();
    shelf_t f;
    f.d = d, f.pitch = pitch;
    for (int x = 0; x < CF_VIEW_W; ++x) f.solid_top[x] = f.solid_bottom[x] = 0;
    for (int y = 0; y < cfs.view_h; ++y) memset(d + y * pitch, 0, CF_VIEW_W * 4);
    if (th.on && th.fold)
        draw_fold(&f, ring, fold_t16(), th.lean < 0 ? -1 : 1, (int)(th.fold_off * CF_ONE));
    else if (th.on && (th.jump || th.lead))
        draw_row(&f, frac, ring);
    else
        for (int k = 0; k <= fx_reach(); ++k)
            for (int i = 0; i < (k ? 2 : 1); ++i) {
                int j = slot(frac, k, i), t = (j - CF_REACH) * CF_ONE - frac;
                if (shelf_draws(t)) draw_cover(&f, t, ring[j]);
            }
    /* Over black, opaque, as stock copies it (opaque_frame): stock's blends and Night Shift read
     * the alpha it leaves on the screen. The texels are the screen's BGRA8888 already. */
    for (int y = 0; y < cfs.view_h; ++y) {
        unsigned *p = d + y * pitch;
        int x = CF_VIEW_W; /* a count-down loop, which -Oz keeps tight */
        do *p++ |= 0xff000000u;
        while (--x);
    }
}

/* The ring offset of the frontmost cover body (not its reflection) drawn at frame pixel x, y at
 * frac, or CF_MISS; nearest first, in the drawing order, rounded corners (iPod) left out, and only
 * the covers the frame on the screen draws (a still one, at rest, the seven). With no thumb, a
 * cover fading out at the edge, under a quarter bright, is no target. */
int coverflow_hit(int frac, int x, int y) {
    for (int k = 0; k <= (fx_still ? CF_REACH : fx_reach()); ++k)
        for (int i = 0; i < (k ? 2 : 1); ++i) {
            int j = slot(frac, k, i), t = (j - CF_REACH) * CF_ONE - frac, side = t < 0 ? -1 : 1;
            int v = side > 0 ? x : 2 * CF_CX - 1 - x, u, h;
            pose_t p;
            pose(t * side, &p);
            if (p.bright < 64 || !unproject(&p, (2 * v + 1 - 2 * CF_CX) * 8, &u, &h)) continue;
            int ins = h * cf_inset[(u + CF_HALF16) >> 4] / (ART_SIZE * 256), top = CF_TOP256(h);
            if ((y << 8) + 128 >= top + ins &&
                (y << 8) + 128 < top + h - ins) /* column()'s corners */
                return j - CF_REACH;
        }
    return CF_MISS;
}

/* The texture pool: fx_reach's either side (fx_base), then the placeholder; going by letters, up to
 * FX_POOL with fx.more's. */
int fx_base(void) { return 2 * fx_reach() + 1; }
int fx_slots(void) { return fx.more ? FX_POOL : fx_base(); }
cf_depth_t fx __attribute__((section(".scratch")));
unsigned *fx_buf(int i) { /* slot i's texture */
    return i < fx_base() ? fx.tex + i * CF_TEXELS : fx.more + (i - fx_base()) * CF_TEXELS;
}

/* A decoded image copied into a texture: fitted whole and centred, nearest sampled to ART_SIZE,
 * over bar (a grey level: 0 black, the shelf's), so a non-square cover shows uncropped between
 * bars, as Now Playing shows it. By columns (CF_TEXELS): column() walks down one. In the screen's
 * BGRA8888, opaque, so a frame needs no swap.
 * Only 32-bit formats (BITMAP_RGBA_AT); stock decodes covers to RGBA8888 with straight alpha,
 * composited over the page's black. The image manager's copy is only read,
 * and a cover's load is dropped again at once, as stock does. */
int cf_decode(const char *url, unsigned *out, int unload, unsigned bar) {
    static const unsigned char at[4][4] = BITMAP_RGBA_AT;
    unsigned bitmap[64]; /* bitmap_t */
    if (widget_load_image(cf.page, url, bitmap)) return 0;
    unsigned w = bitmap[0], h = bitmap[1], format = ((unsigned short *)bitmap)[7] - 1u;
    const unsigned char *data =
        format < 4 && w && h && w <= 4096 && h <= 4096 ? bitmap_lock_buffer_for_read(bitmap) : 0;
    if (data) {
        const unsigned char *o = at[format];
        unsigned stride = bitmap_get_line_length(bitmap), side = w > h ? w : h, xoff[ART_SIZE];
        for (unsigned x = 0; x < ART_SIZE; ++x) { /* ~0u: a bar; left of the image wraps to one */
            unsigned sx = x * side / ART_SIZE - (side - w) / 2;
            xoff[x] = sx < w ? sx * 4 : ~0u;
        }
        for (unsigned y = 0; y < ART_SIZE; ++y) {
            unsigned sy = y * side / ART_SIZE - (side - h) / 2; /* wraps above the image */
            for (unsigned x = 0; x < ART_SIZE; ++x) {
                if (sy >= h || xoff[x] == ~0u) {
                    out[x * ART_SIZE + y] = 0xff000000u | bar * 0x010101u;
                    continue;
                }
                const unsigned char *px = data + sy * stride + xoff[x];
                unsigned a = px[o[3]], r = px[o[0]], g = px[o[1]], b = px[o[2]];
                /* over the page's black (the placeholder's corners) */
                if (a < 255) r = r * a / 255, g = g * a / 255, b = b * a / 255;
                out[x * ART_SIZE + y] = 0xff000000u | r << 16 | g << 8 | b;
            }
        }
        bitmap_unlock_buffer(bitmap);
    }
    if (unload) widget_unload_image(cf.page, bitmap);
    return data != 0;
}

/* The n x n square t turned about its diagonal, in place: rows to columns and back. */
void cf_transpose(unsigned *t, int n) {
    for (int y = 0; y < n; ++y)
        for (int x = y + 1; x < n; ++x) {
            unsigned a = t[y * n + x];
            t[y * n + x] = t[x * n + y], t[x * n + y] = a;
        }
}

void fx_close(void) {
    ld_quit();
    if (fx.frame) bitmap_destroy(fx.frame);
    free(fx.tex);
    free(fx.more);
    memset(&fx, 0, sizeof(fx));
}

static void fx_placeholder(void) {
    unsigned *placeholder = FX_PLACEHOLDER;
    if (!cf_decode(PLACEHOLDER, placeholder, 0, 0)) /* a theme image: the manager keeps it */
        for (int i = 0; i < CF_TEXELS; ++i) placeholder[i] = 0xff3a3a3au;
}
/* A w x h bitmap of format (1 RGBA8888, or LCD_BGRA8888) the renderers fill whole, so flagged
 * opaque; 0 when out of memory. Stock's draw_image copies an opaque 1:1 image of the screen's own
 * format a row at a time (image_copy, 0x688f18) and blends any other, at 12 times the cost. */
void *opaque_frame(int w, int h, int format) {
    void *b = bitmap_create_ex(w, h, w * 4, format);
    if (b) *(unsigned short *)((char *)b + 0xc) |= 1; /* BITMAP_FLAG_OPAQUE */
    return b;
}

/* The frame and every texture at once, or neither: the flat covers then stand in. Under a thumb
 * theme 16 slots, 1.6 MB. */
int fx_open(void) {
    fx.frame = opaque_frame(CF_VIEW_W, cfs.view_h, LCD_BGRA8888);
    fx.tex = fx.frame ? calloc((unsigned)(fx_base() + 1), CF_TEXELS * 4) : 0;
    if (!fx.tex) {
        fx_close();
        return 0;
    }
    fx_placeholder();
    return 1;
}

/* Album a's art as a file:// url once its file exists (its cache file, a playlist's from
 * playlist_art.c, which queues a build until then), else 0: a card, or no art yet. */
int art_url(char *url, unsigned a) {
    void *r = a < deque_size(cf.albums) ? deque_at(cf.albums, a) : 0;
    if (!r) return 0;
    if (cf.scoped == PLAYLISTS) return playlist_art(I(r, REC_DISC), P(r, REC_TITLE), 0, url, 600);
    art_path(url + 7, album_key(r), "");
    /* Asks the image cache for a cover only once its file exists, the worker having written it.
     * V1.32's cache kept a failed load until a reboot; V1.36's keeps none, so this only spares the
     * failed loads. url is "file://" + the path. */
    return !access(url + 7, 0);
}

/* Album a's art into pool slot i: its half copy when half will do and it has one (never a
 * playlist's: they have none), else its art_url decoded, else the placeholder (no art, or a
 * card). */
void fx_fill(int i, int a, int half) {
    unsigned *buf = fx_buf(i);
    char url[600] = "file://";
    fx.art[i] = FX_PLACEHOLDER, fx.half[i] = 0;
    if ((unsigned)a >= deque_size(cf.albums)) return;
    if (half && cf.scoped != PLAYLISTS &&
        half_read(album_key(deque_at(cf.albums, (unsigned)a)), buf))
        fx.art[i] = buf, fx.half[i] = 1;
    else if (art_url(url, (unsigned)a) && cf_decode(url, buf, 1, 0))
        fx.art[i] = buf;
}

/* want's k albums + 1 and album a (of n, round the ring) if it isn't one, while the pool has room;
 * fx_around: the window r either side of album c, nearest first. */
static int fx_want(int *want, int k, int a, int n) {
    a = (a % n + n) % n + 1;
    for (int i = 0; i < k; ++i)
        if (want[i] == a) return k;
    if (k < fx_slots()) want[k++] = a;
    return k;
}
static int fx_around(int *want, int k, int c, int n, int r) {
    for (int m = 0; m <= 2 * r; ++m) k = fx_want(want, k, c + (m & 1 ? (m + 1) / 2 : -m / 2), n);
    return k;
}
/* album + 1's pool slot, or a free one taken for it; -1 with none free */
int fx_slot(int album) {
    int i = 0, free = -1;
    for (; i < fx_slots() && fx.album[i] != album; ++i)
        if (!fx.album[i] && free < 0) free = i;
    if (i < fx_slots()) return i;
    if (free >= 0) fx.album[free] = album, fx.art[free] = 0, fx.half[free] = 0;
    return free;
}

/* With Fast Navigation on a frame's loads stop at FX_BUDGET_MS, FX_ENTER_MS in the entry and
 * FX_LETTERS_MS going by letters, or FX_SLACK_MS in a frame FX_LATE_MS or more after the last
 * (docs/internals.md#coverflow-thumb); off, 1.7.6's FX_DECODES a frame. */
#define FX_DECODES 2
#define FX_BUDGET_MS 8
#define FX_ENTER_MS 2   /* the entry's budget */
#define FX_LETTERS_MS 1 /* going by letters' */
#define FX_SLACK_MS 10  /* a late frame's going by letters */
#define FX_LATE_MS 30   /* two refreshes of 16.7 ms, less some jitter */
/* album a within r albums of album c, round the ring of n */
static int fx_near(int a, int c, int n, int r) {
    int d = ((a - c) % n + n) % n;
    return d <= r || n - d <= r;
}
/* Letters over (any landing on album c, painted or not, or a touch): the loader asked for nothing
 * more, so it parks after the read in hand and the UI thread never waits on it; the covers kept
 * away from c are dropped, so c's window, in fx.more's slots or not, takes the base slots, those in
 * fx.more's move to the free ones before it, and fx.more goes. ponytail: the thread and its stage
 * (LD_SLOTS half copies, 0.8 MB) stay until the page closes (fx_close joins it); join here once no
 * request is LD_READ if that memory is wanted back. */
void fx_unletter(int c) {
    if (fx.ld_on > 0)
        ld_ask(0, 0);
    else if (fx.ld_on < 0)
        ld_quit(); /* a start that failed: tried again by the next letters */
    if (!fx.more && !fx.no_more) return;
    int n = cf.albums ? (int)deque_size(cf.albums) : 0;
    for (int i = 0; n && i < FX_POOL; ++i)
        if (fx.album[i] && !fx_near(fx.album[i] - 1, c, n, fx_reach())) fx.album[i] = 0;
    for (int i = fx_base(), j = 0; fx.more && i < FX_POOL; ++i) {
        if (!fx.album[i]) continue;
        while (j < fx_base() && fx.album[j]) ++j;
        if (j < fx_base()) {
            fx.album[j] = fx.album[i], fx.half[j] = fx.half[i], fx.art[j] = fx.art[i];
            if (fx.art[i] == fx_buf(i)) fx.art[j] = memcpy(fx_buf(j), fx_buf(i), CF_TEXELS * 4);
        }
        fx.album[i] = 0;
    }
    free(fx.more);
    fx.more = 0, fx.no_more = 0;
}
/* The covers wanted around album c of n stay loaded, others are dropped as movement crosses albums;
 * ring gets each ring slot's texture: ring[j] the cover j - CF_REACH from the centre, so a thumb
 * theme's goes either side of the seven (the callers' wide). A small library repeats albums round
 * the ring, as the slide_menu wraps. Wanted: the window on the screen and, going by letters, the
 * window of the letter gone to, the albums ahead towards it and the letters' either side; half
 * copies from the loader (ld_ask) going by letters, the rest decoded, within a frame's budget, the
 * order and the rules in docs/internals.md#coverflow-thumb. A cover not loaded shows the
 * placeholder until a later frame (fx.todo) loads it. */
static void fx_window(int c, int n, const unsigned **ring) {
    int want[FX_POOL], r = fx_reach(), k = 0, at = 0, sh = 0, to = 0;
    unsigned t0 = (unsigned)time_now_ms();
    int lean = th.on && th.jump && th.enter <= 0, late = (int)(t0 - fx.paint_at) >= FX_LATE_MS;
    int half = th.on && (th.jump || th.fold), full = !th.on || (lean && th.pos == th.goal), any = 0;
    fx.paint_at = t0;
    /* With no room for the letters' windows, the screen's alone, which always fits. The calloc is
     * an mmap the kernel's overcommit grants whatever is free, so short of MemAvailable for it and
     * MP4_SPARE_KB more it is not tried: else its pages, filled, would bring the OOM killer. */
    if (half && !fx.more && !fx.no_more) {
        unsigned size = (unsigned)(FX_POOL - fx_base()) * CF_TEXELS * 4;
        fx.no_more = mem_available_kb() < size / 1024 + MP4_SPARE_KB ||
                     !(fx.more = calloc((unsigned)(FX_POOL - fx_base()), CF_TEXELS * 4));
    }
    if (half && !fx.more) lean = 0;
    if (lean) { /* each letter's window sh on from its first album, as it is with the row there */
        at = I(cf.slide, SLIDE_INDEX), sh = coverflow_window(0), to = at + cf_round(th.goal);
        k = fx_around(want, 0, to + sh, n, r);
    }
    k = fx_around(want, k, c, n, r);
    if (lean) {
        int go = cf_round(th.goal) - cf_round(th.pos), dir = go < 0 ? -1 : 1;
        for (int d = r + 1; d < ABS(go) - r && d <= r + CF_WIDE; ++d)
            k = fx_want(want, k, c + dir * d, n);
        to = (to % n + n) % n;
        if (fx.letters_at != to + 1) {
            unsigned letter;
            fx.letters_at = to + 1;
            fx.next = coverflow_letter_next(cf.slide, to, 1, n, &letter);
            fx.prev = coverflow_letter_next(cf.slide, to, -1, n, &letter);
        }
        k = fx_around(want, fx_around(want, k, fx.next + sh, n, r), fx.prev + sh, n, r);
    }
    for (int i = 0; i < fx_slots(); ++i) {
        int keep = 0;
        for (int j = 0; j < k; ++j) keep |= fx.album[i] == want[j];
        if (!keep) fx.album[i] = 0;
    }
    int budget = !lean  ? th.on && th.jump ? FX_ENTER_MS : FX_BUDGET_MS
                 : late ? FX_SLACK_MS
                        : FX_LETTERS_MS;
    int big = pod_value(POD_BIG_LIB), decodes = FX_DECODES;
    fx.todo = 0;
    if (half || fx.ld_on > 0) ld_ask(want, half ? k : 0);
    if (!half) fx_unletter(c);
    for (int up = 0; up < 2; ++up)
        for (int m = 0; m < k; ++m) {
            int i = fx_slot(want[m]), h = half && !up,
                s = h && fx.ld_on > 0 ? ld_find(want[m]) : -1;
            int near = fx_near(want[m] - 1, c, n, r);
            if (up ? !(near && full && fx.half[i]) : fx.art[i] != 0) continue;
            if (h && fx.ld_on > 0 && (s < 0 || ld_state(s) != LD_READY)) { /* still on the card */
                fx.todo = 1;
                continue;
            }
            unsigned t = (unsigned)time_now_ms();
            int spent = (int)(t - t0) + (h && (s < 0 || fx.ld[s].ok) ? fx.half_ms : fx.full_ms);
            /* Off the thumb and the scrub, the shelf's covers load at once */
            if ((!th.on && !coverflow_position_held() && !up && m <= 2 * CF_REACH) ||
                (big ? !any || spent <= budget : decodes-- > 0)) {
                if (s >= 0)
                    ld_take(s, i, want[m] - 1);
                else
                    fx_fill(i, want[m] - 1, h);
                if (fx.art[i] != FX_PLACEHOLDER) /* a copy wanted and none there: a decode's */
                    *(fx.half[i] ? &fx.half_ms : &fx.full_ms) = (int)((unsigned)time_now_ms() - t);
                any = 1;
                if (near) fx.drawn = 0;
            } else {
                fx.todo = 1;
            }
        }
    for (int j = -r; j <= r; ++j) {
        int i = fx_slot(((c + j) % n + n) % n + 1);
        ring[j + CF_REACH] = i >= 0 && fx.art[i] ? fx.art[i] : FX_PLACEHOLDER;
    }
}

#ifdef PEQ_HOST
/* For test/coverflow.py: album a's art in the pool: 0 none, 1 its half copy, 2 its own, 3 the
 * placeholder. */
int cf_fx_has(int a) {
    for (int i = 0; i < fx_slots(); ++i)
        if (fx.album[i] == a + 1 && fx.art[i])
            return fx.art[i] == FX_PLACEHOLDER ? 3 : fx.half[i] ? 1 : 2;
    return 0;
}
unsigned cf_album_key(int a) { return album_key(deque_at(cf.albums, (unsigned)a)); }
/* What letters hold: 1 fx.more, 2 the loader's stage, 4 its thread; 8 a slot past the pool's end
 * kept, or art in none of its own texture, the placeholder or nothing. */
int cf_fx_letters(void) {
    int bad = 0;
    for (int i = 0; i < FX_POOL; ++i)
        bad |= fx.album[i] && (i >= fx_slots() || (fx.art[i] && fx.art[i] != FX_PLACEHOLDER &&
                                                   fx.art[i] != fx_buf(i)));
    return (fx.more != 0) | (fx.stage != 0) << 1 | (fx.ld_on > 0) << 2 | bad << 3;
}
#endif

int floor_div(int a, int b) { /* floor division, b > 0 */ return a / b - (a % b < 0); }

/* The visual position from the slide_menu's index and live offset (the wheel's animator): album c
 * (of n) at the centre and frac past it. Stock completion commits index - offset / stride. */
int visual(widget_t *s, int n, int *c, int *frac) {
    int stride = slide_menu_item_width(s) + I(s, SLIDE_SPACER), d = -I(s, SLIDE_OFFSET);
    if (n <= 0 || stride <= 0) return 0;
    int q = floor_div(2 * d + stride, 2 * stride);
    *frac = (d - q * stride) * CF_ONE / stride;
    *c = ((I(s, SLIDE_INDEX) + q) % n + n) % n;
    return stride;
}

/* An artist's albums and the playlists stop at both ends (home_step bounces there): a ring of one
 * or two would otherwise repeat round the shelf. */
int coverflow_bounded(widget_t *w) {
    return w && w == cf.slide && (cf.scoped == ARTIST_ALBUMS || cf.scoped == PLAYLISTS);
}
int coverflow_slide(widget_t *w) { return w && w == cf.slide; }

int retitle(const void *unused);

/* The covers round album c of n for this frame. */
static void fx_ring(int c, int n, const unsigned **ring) {
    fx_window(c, n, ring);
    if (coverflow_bounded(cf.slide)) /* no wrap: only the artist's real neighbours, never repeats */
        for (int j = -fx_reach(); j <= fx_reach(); ++j)
            if ((unsigned)(c + j) >= (unsigned)n) ring[j + CF_REACH] = 0;
}

#if Q2POD_DEV
/* --dev builds only (docs/internals.md#coverflow-step): each frame of a run in RAM, a store a
 * frame. They go to /tmp/q2-cf-gaps.log at the first paint after the run, if /tmp/q2-cf-gaps.on
 * exists. */
#define GAP_FRAMES 128
#define GAP_MAX_BYTES 262144
static struct {
    unsigned n, last;
    struct {
        unsigned short gap, decode, render;
        short offset;
    } row[GAP_FRAMES];
} gaps __attribute__((section(".scratch")));
static void gap_note(widget_t *w, unsigned t0, unsigned t1, unsigned t2) {
    unsigned i = gaps.n++ % GAP_FRAMES;
    gaps.row[i].gap = (unsigned short)(t0 - gaps.last);
    gaps.row[i].decode = (unsigned short)(t1 - t0);
    gaps.row[i].render = (unsigned short)(t2 - t1);
    gaps.row[i].offset = (short)I(w, SLIDE_OFFSET);
    gaps.last = t0;
    if (P(w, SLIDE_ANIMATOR) || th.on) return;
    void *on = gaps.n > 1 ? fopen("/tmp/q2-cf-gaps.on", "rb") : 0;
    void *f = on ? fopen("/tmp/q2-cf-gaps.log", "ab") : 0;
    if (on) fclose(on);
    if (f && !fseek(f, 0, 2) && ftell(f) < GAP_MAX_BYTES) {
        char s[64];
        tk_snprintf(s, sizeof s, "== run at %u ms: %u frames\n", t0, gaps.n);
        fputs(s, f);
        for (i = gaps.n > GAP_FRAMES ? gaps.n - GAP_FRAMES : 0; i < gaps.n; ++i) {
            unsigned k = i % GAP_FRAMES;
            tk_snprintf(s, sizeof s, "gap=%u decode=%u render=%u offset=%d\n", gaps.row[k].gap,
                        gaps.row[k].decode, gaps.row[k].render, gaps.row[k].offset);
            fputs(s, f);
        }
    }
    if (f) fclose(f);
    gaps.n = 0;
}
#endif
int touched(void);

/* ringnav_paint (the border hook, after stock painted the slide_menu's empty children) calls this
 * for every widget: over Coverflow's slide_menu it draws the frame, rendered again only when the
 * position or a texture has changed. */
void coverflow_paint(widget_t *w, canvas_t *canvas) {
    coverflow_position_paint(w, canvas);
    int c, frac, n;
    if (!w || w != cf.slide || !fx.frame || cf.screen != COVERS ||
        !visual(w, n = (int)widget_count_children(w), &c, &frac))
        return;
    int lead = (int)(th.lead * CF_ONE), arch = (int)(th.arch * CF_ONE), sh = 0,
        mode = !th.on || (!th.fold && !th.jump) ? FX_SHELF
               : th.fold                        ? FX_FOLD
               : th.enter > 0                   ? FX_ENTRY
               : th.lean < 0                    ? FX_HELD_LEFT
                                                : FX_HELD;
    if (th.on) { /* finer than the offset's whole px */
        int q = cf_round(th.pos);
        frac = (int)((th.pos - (float)q) * CF_ONE);
        c = ((I(w, SLIDE_INDEX) + q) % n + n) % n;
        /* draw_row's: the window round the covers that show; by letters it goes on with the row */
        if (mode != FX_FOLD && (mode || th.lead)) sh = coverflow_window(frac);
    }
    const unsigned *wide[CF_WIDE], **ring = wide + CF_WIDE_REACH - CF_REACH;
#if Q2POD_DEV
    unsigned gap_t0 = (unsigned)time_now_ms();
#endif
    fx_ring(c + sh, n, ring);
#if Q2POD_DEV
    unsigned gap_t1 = (unsigned)time_now_ms();
#endif
    int still = !th.on && !P(w, SLIDE_ANIMATOR) && !touched();
    if (!fx.drawn || c != fx.c || frac != fx.frac || lead != fx.lead || arch != fx.arch ||
        mode != fx.mode || still != fx_still || mode == FX_FOLD ||
        mode == FX_ENTRY) { /* the fold: the clock, the entry: passes */
        unsigned *d = (unsigned *)bitmap_lock_buffer_for_write(fx.frame);
        if (!d) return;
        cf_still = still;
        coverflow_render(d, (int)(bitmap_get_line_length(fx.frame) / 4), frac, ring);
        cf_still = 0;
        bitmap_unlock_buffer(fx.frame);
        fx.c = c, fx.frac = frac, fx.lead = lead, fx.arch = arch, fx.mode = mode, fx.drawn = 1,
        fx_still = still;
    }
#if Q2POD_DEV
    gap_note(w, gap_t0, gap_t1, (unsigned)time_now_ms());
#endif
    if (!th.on && c + 1 != cf.titled && !cf.title_timer) cf.title_timer = timer_add(retitle, 0, 0);
    int r[4] = { 0, 0, CF_VIEW_W, cfs.view_h };
    canvas_draw_image(canvas, fx.frame, r, r);
}
