#ifndef Q2_THEME_H
#define Q2_THEME_H
#include "stock/demo/stock_types.h"
/* The theme's shape (docs/internals.md#themes); the table is theme_engine.c's tether_theme. */

/* theme_t.font_px[] index: list title, list second line, bar title, Now Playing title, a two-line
 * row's title, Home rows, small text (the QR pages, the Time Zone caption, page notes) */
enum { ROLE_TITLE, ROLE_META, ROLE_BAR, ROLE_NP, ROLE_TALL, ROLE_HOME, ROLE_INFO, ROLE_N };
/* an N-stop gradient, n stops (0: none), pos rising from 0 to 100 (% of the band), rgb 0xRRGGBB;
 * as many stops as the band has rows: each row its own, exactly (paint_stops) */
typedef struct {
    unsigned char n, pos[13];
    unsigned rgb[13];
} stops_t;
typedef struct {
    const unsigned
        *tones; /* its ACCENTS row: accents[ACCENT] (top, bottom, light, red, highlight) */
    /* 0xRRGGBB; 0: role unused (ponytail: no black role): the selection card's fill under the
     * rows' own white ink, the chevron's grey, a muted second line */
    unsigned fill, chevron, muted;
} scheme_t;
typedef struct {
    /* coverflow.shelf (px, brightness of 256; tilt: degrees, horizon: % down the cover, third: the
     * third cover out stays, swing 1: a step's depth follows the turn and the near edge eases to
     * just past its rest place, 2: a step goes straight out to the first slot, lift: px nearer
     * mid-way, view_h: the frame's rows, art_persp: % of the
     * plane's own spacing of a cover's art, 0 even), coverflow.caption: offsets.inc's CF_* */
    short top, x1, xs, z1, zs, eye, bright1, bright2, reflect, reflect_top, stride, radius;
    short tilt, horizon, third, swing, lift, view_h, eye_turn, art_persp;
    /* coverflow.shelf, the thumb (docs/internals.md#coverflow-thumb; thumb 0: ticks and the step's
     * animator). Ticks are 200 / ticks_turn raw units at 50% Wheel Sensitivity, twice as many a
     * turn at 100%, and rates count those; far_left, stop_left, back, aim_snap, lead_*, row_from,
     * _full, _flat, _edge and fold_near are 1/100 album; enter_albums albums; others ms, ticks/s,
     * albums/s, px or %. jump_at, jump_ms and jump_pace are read only with Fast Navigation off
     * (1.7.6's letters; on, big_jump_at and big_jump_ms). The arch (Fast Navigation off; arch_span
     * 0: the row at speed instead): from arch_at to arch_full albums/s the covers within arch_span
     * (1/100 album) of the middle go back to the side covers' depth and turn by how far out they
     * are, forming over arch_in ms and relaxing over arch_out, and the covers
     * follow the wheel by one time constant, arch_tau ms, in place of track, snap and spin. */
    short thumb, ticks_turn, ticks_album, fast_at, fast_full, top_speed, track, snap, spin;
    short far_left, detent, hold_ms, stop_ms, stop_left, rate_up, rate_down, back, dead;
    short contact_ms, aim_snap, lead_from, lead_full, lead_ms, row_shift, row_from, row_full;
    short row_shrink, row_flat, row_out, row_edge, row_width, row_key;
    short jump_ms, jump_ticks, jump_at, jump_pace, big_jump_at, big_jump_ms, enter_albums, slide_ms;
    short fold_near;
    short arch_at, arch_full, arch_span, arch_in, arch_out, arch_tau;
    short name_px, artist_px, text_y, artist_y;
} cf_style_t;
typedef struct {
    unsigned addr;
    unsigned char group;
} boot_site_t; /* one ipod.json immediate */
typedef struct {
    const char *name;
    unsigned char sets;
} ui_redirect_t; /* sets with <set>_<name>.bin */
enum {
    MOTION_PAGE,
    MOTION_PLAYING,
    MOTION_COVERFLOW,
    MOTION_INPLACE,
    MOTION_SWAP,
    MOTION_STEP,
    MOTION_STEP_FAST,
    MOTION_COVERFLOW_STEP, /* as each step, its fast kind right after it */
    MOTION_COVERFLOW_STEP_FAST,
    MOTION_N
};
typedef struct {
    const char
        *hint; /* window kinds: the anim_hint a load or open writes; 0 leaves the window as is */
    unsigned short ms;    /* widget kinds: the glide's duration; 0 is an immediate move */
    unsigned char easing; /* widget kinds: AWTK easing_type_t */
} motion_t;
typedef struct {
    const char *name;   /* "Tether" */
    unsigned char geom; /* second: THEME_GEOM_OFF (4) never moves */
    motion_t motion[MOTION_N];
    unsigned short recall_ms;      /* a remembered row's glide; 0: shown at once */
    unsigned char bump_px;         /* the wheel's bump at a list's end */
    unsigned char caps_home;       /* Home's rows in capitals */
    unsigned char font_px[ROLE_N]; /* px 0: the style's size */
    /* A list's scrollbar, a thumb alone (paint_scrollbar): width (0: stock's fading bar) and its
     * place from the list's right; the screen rows its ends stay in; its shortest length */
    short sb_w, sb_right, sb_top, sb_bottom, sb_min;
    unsigned sb_thumb; /* its colour */
    /* a row with art, on screen: the cover's x and its text's first and last columns; 0: stock's */
    short art_x, art_text_x, art_text_end;
    short row_text_end; /* a two-line row without art: its text's last column on screen */
    short home_top, home_full_row, home_text_x, home_label_end[2] /* [0] split, [1] full */,
        set_top, np_bar, np_scrub;
    /* Split's panel where no cover shows (home_pane_paint); n 0: HOME_PLACEHOLDER. A row's icon's
     * top-left (0: the pane stays the current cover or the note whatever the row), the note's and
     * the count's line box in the panel, the count's px. */
    stops_t home_pane;
    short pane_icon_x, pane_icon_y, pane_note_x, pane_note_y, pane_count_y, pane_count_w,
        pane_count_px;
    const scheme_t *scheme; /* the accent's */
    cf_style_t cf;
    /* page_list: a row, a row with a detail, the in-page title (0: the bar's) and the text's x; a
     * detail row's caption and detail boxes */
    short page_row, page_detail, page_title_h, page_x, page_cap_y, page_cap_h, page_det_y,
        page_det_h;
    unsigned char np_format;  /* Now Playing's count carries the format: "3 of 12 · FLAC 96k" */
    short toast_y, toast_px;  /* the toast's box top and text px; 0: centred (138) and 22 */
    unsigned char hold_sheet; /* the flat hold menu a sheet from the bottom over a dimmed page */
    unsigned char batt_lead;  /* the battery's number before the icon */
    unsigned char np_ground; /* Now Playing's ground in the cover's colour, toned behind its text */
    unsigned char pane_card; /* Split's pane a card previewing the row (coverflow.c home_card) */
    unsigned char home_shortcut_up; /* the Shortcut's row right after the Library's */
    unsigned char home_no_folder;   /* Folder's row off Home */
    unsigned char sel_inset_y;      /* a list row's selection card: px in from its top and bottom */
    unsigned char sel_radius;       /* ... and its corners' radius; 0: as round as the row allows */
    unsigned char chevron_flat;     /* stock's `>` a 7 x 12 line in t3 (list_head.c) */
    unsigned char lib_tiles;        /* the Library's icons tiles, counts after names (home.c) */
    unsigned char art_every; /* list.art's columns on a row of the pitch too (compact_row_layout) */
    unsigned char album_head; /* an album's songs under a card, rows numbered (album_page.c) */
    unsigned char np_column;  /* Now Playing's details painted beside the cover (np_column.c) */
    unsigned char pod_pages;  /* Podcasts' own shows and episodes pages (podcasts.c) */
    short toast_w; /* the toast's widest box, its lines 14 px in; 0: 331, the lines as wide */
    unsigned char pane_glass;  /* the card a D after the glass from x 178 (coverflow.c home_card) */
    unsigned char home_glass;  /* Home's rows on the glass's curve (home_menu.c) */
    unsigned char sel_inset_x; /* a list row's selection card: px in from its sides; 0: SEL_INSET */
    short
        chin_top; /* whole rows only, ending by list_end, the next named in a pill this far down */
    unsigned char toast_pill; /* the toast a capsule this high over the bar, hiding it; 0: a box */
    unsigned char batt_px;    /* the battery's number's px; 0: BATT_PX */
    unsigned char head_pill;  /* list pages' header a pill this far from the screen's top, over the
                                 bar's strip (list_head.c list_pill); 0: the header under the bar */
} theme_t;
const theme_t *theme(void); /* accent(); return &tether_theme; */
#define FLAT_ART "flat_"    /* the flat look's images' prefix (tools/art.py FLAT_ART) */
/* The flat look's colours (flat.c), 0xRRGGBB: a control at rest, the ink, the ink on a bright fill,
 * a quiet line */
#define FLAT_REST 0x2c2c2eu
#define FLAT_INK 0xffffffu
#define FLAT_DARK 0x1c1c1eu
#define FLAT_QUIET 0x98989du
const scheme_t *scheme(void); /* theme()'s scheme */
int client_h(void); /* the window under the bar of the set theme_boot wrote (theme_engine.c) */
void paint_stops(canvas_t *canvas, int x, int y, int w, int h, const stops_t *s); /* navigation.c */
/* 0xRRGGBB to an opaque color_t, whose bytes are r, g, b, a. */
static inline unsigned RGBA(unsigned c) {
    return 0xff000000u | (c & 255) << 16 | (c & 0xff00) | c >> 16;
}
#endif
