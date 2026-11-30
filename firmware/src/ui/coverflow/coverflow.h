#ifndef Q2_COVERFLOW_H
#define Q2_COVERFLOW_H
/* What coverflow.c shares with coverflow_thumb.c, coverflow_letters.c, coverflow_loader.c and
 * coverflow_position.c: the page's state, the depth renderer's, which the thumb reads, the thumb's
 * follower, which the renderer reads, the poses and columns the letters draw with, and the texture
 * pool the loader fills. */
#include "stock/demo/offsets.inc"
#include "common/peq.h"
#ifndef PEQ_HOST
#include "stock.h"
#endif
#include "ui/library/chapters.h"
#include "ui/library/library_scope.h"
#include "ui/playback/playback.h"
#include "ui/library/xiph.h"

enum { ARTIST_ALBUMS = 1, RATED_ALBUMS, ALBUM_TRACKS, PLAYLISTS }; /* cf.scoped */
/* after the albums: an artist's All albums (two or more), the rated albums' Sort; none after the
 * library's, whose Sort and Refresh are Cover Flow settings' Sort and Refresh Cover Flow
 * (coverflow_sort_step, coverflow_refresh_art), nor after the playlists */
#define CARDS                                                                                      \
    (cf.scoped == ARTIST_ALBUMS ? deque_size(cf.albums) > 1 : cf.scoped && cf.scoped != PLAYLISTS)
#define ABS(x) ((x) < 0 ? -(x) : (x))

typedef struct {
    char *track; /* the album's first track, copied so the thread never reads stock deques */
    unsigned key;
    int shared; /* another album has a track in this folder, so its cover.jpg may be theirs */
} job_t;
typedef struct {
    widget_t *page, *body, *covers, *slide, *name, *artist, *title;
    void *albums, *tracks; /* our copies of the stock query results; albums in the Sort's order */
    void *stock;           /* the albums in stock order, which albums is, or is sorted from */
    int sort, sort_read;   /* the Sort card's order (SORT_*), from SORT_FILE once */
    int year_old, artists; /* the Year order and Artists settings albums was sorted in */
    int on_sort;           /* the next load centres the Sort card */
    int resort; /* Display settings changed the library's order: the next load reads it */
    job_t *jobs;
    unsigned long thread;
    unsigned timer, title_timer; /* title_timer: the captions follow the centre cover mid-move */
    int titled;                  /* the album the captions name, + 1 */
    unsigned saved_album, albums_gen; /* albums_gen: library_gen when albums was queried */
    int screen, album, running, text_albums;
    volatile int done, total, cancel;
    /* Scoped (ARTIST_ALBUMS, RATED_ALBUMS, ALBUM_TRACKS or PLAYLISTS, else 0): an artist's albums
     * (coverflow_artist), albums holding them, the rated ones (coverflow_rated), stock holding them
     * in the library's order and sort their own order, one album's tracks alone
     * (coverflow_goto_album), or the playlists, albums holding their containers
     * (coverflow_playlists); all_albums, all_stock and all_sort the library's, back on close.
     * No saved album. */
    int scoped, all_sort;
    void *all_albums, *all_stock;
} cf_page_t;
extern cf_page_t cf;

/* On the card, beside stock's own cover cache (/mnt/mmc/.sldp); playlist_art.c's files too. */
#define ART_DIR PEQ_ROOT "/mnt/mmc/.coverflow"
#define PL_BUILDING ART_DIR "/pl-building" /* playlist_art.c's art_note */
#define ART_SIZE 160                       /* a texture's side, texels */
/* A texture is held by columns, texel x, y at x * ART_SIZE + y: column() walks down one, and reads
 * adjacent words. */
#define CF_TEXELS (ART_SIZE * ART_SIZE)
#define CF_ONE 65536
#define CF_REACH 3 /* ring slots either side of the centre that can show (fading in) or preload */
#define CF_EYE16 (16 * cfs.eye) /* the eye's distance, 1/16 px */
#define CF_HALF16 (16 * ART_SIZE / 2)
#ifndef ART_FFMPEG
#define ART_FFMPEG "/usr/bin/ffmpeg"
#endif
#define CF_WIDE_REACH 7 /* CF_REACH under a thumb theme, for the row at speed */
#define CF_WIDE (2 * CF_WIDE_REACH + 1)
#define TAIL_GLIDE 4 /* albums coverflow_tail and the scrub glide; farther, at once */
/* textures going by letters: the covers on the screen and the ones ahead of the row, the letter's
 * and the letters' either side of it (fx_window); 100 KB each */
#define FX_POOL 64
#define LD_SLOTS 32       /* the half copies the loader holds at most; 25.6 KB each */
#define CF_ENTER_SPEED 12 /* the entry into letters' least speed, albums a second */
#define CF_FOLD_MS 450    /* the fold out of letters onto the letter's first album, ms */
extern cf_style_t cfs; /* the active theme's Cover Flow values, copied at page open (cf_restyle) */
/* A right-hand cover t (16.16, >= 0) from the visual position: centre xc and depth zc (1/16 px),
 * rotation c, s (16.16), brightness (of 256) and the eye it is seen from (1/16 px). Left covers
 * mirror it. */
typedef struct {
    int xc, zc, c, s, bright, eye;
} pose_t;

/* The frame being drawn, nearest cover first: each pixel's alpha byte holds the coverage so far
 * (255 opaque), and a layer only fills what is left, which composites as drawing back to front
 * would. Per column, rows solid_top to solid_bottom are known opaque and skipped outright, so the
 * hidden parts of side covers cost nothing. */
typedef struct {
    unsigned *d;
    int pitch;
    short solid_top[CF_VIEW_W], solid_bottom[CF_VIEW_W];
} shelf_t;

/* fx.mode: the shelf, letters' held row (leaning right or left), the fold, the entry */
enum { FX_SHELF, FX_HELD, FX_FOLD, FX_HELD_LEFT, FX_ENTRY };
/* The depth renderer's state: the frame, the textures of the covers around the visual position
 * and the placeholder's. No frame: the flat fallback (stock images on the slide_menu). */
typedef struct {
    void *frame;                  /* bitmap_t *, CF_VIEW_W x cfs.view_h BGRA8888 */
    unsigned *tex;                /* fx_base()'s slots, then the placeholder */
    int album[FX_POOL];           /* each slot's album + 1; 0 is empty */
    const unsigned *art[FX_POOL]; /* its texture: the slot's own, or the placeholder */
    unsigned char half[FX_POOL];  /* it holds the album's half copy (half_read) */
    int c, frac, drawn, lead;     /* the position the frame holds, once drawn */
    int arch;                     /* and how far its arch had formed (16.16) */
    int todo;                     /* a cover wanted still waits for its load (FX_BUDGET_MS) */
    int mode;                     /* what the frame holds (FX_SHELF ...) */
    int letters_at, next, prev;   /* the album + 1 the letters' windows are of, and those letters */
    int halves;                   /* coverflow_halves' next album */
    unsigned half_at;             /* and when it last made a copy, ms (HALF_GAP_MS) */
    int half_ms, full_ms;         /* the last load's ms, a half copy wanted or not */
    /* The loader: a thread that reads the half copies fx_window asks for into stage, ld[s]'s
     * at stage + s * HALF_TEXELS. state (LD_*) hands each request over, atomically; the rest of
     * a request is the UI thread's while it is LD_FREE, ok the loader's while LD_READ. */
    struct {
        unsigned key;
        int album, rank, state, ok;
    } ld[LD_SLOTS];
    unsigned *stage;
    unsigned gate[8];     /* a zeroed sem_t, posted when there are requests */
    unsigned long loader; /* the thread */
    int ld_on, ld_stop;   /* ld_on: 1 running, 0 not asked yet, -1 could not start (the UI thread
                           * then reads the half copies) */
    unsigned paint_at;    /* fx_window's last frame, ms */
    unsigned *more; /* going by letters, FX_POOL's slots past the shelf's; freed as they end */
    int no_more;    /* refused (MemAvailable short) or their calloc failed: not asked again until
                       letters end */
} cf_depth_t;
extern cf_depth_t fx;

#define HOT static inline __attribute__((always_inline)) /* -Oz would call these per pixel */
/* p scaled by b (of 256), per 8-bit channel; alpha is left 0. */
HOT unsigned shade(unsigned p, unsigned b) {
    return ((p & 0xff00ffu) * b >> 8 & 0xff00ffu) | ((p & 0xff00u) * b >> 8 & 0xff00u);
}
/* A colour red low (RGBA8888: a half copy on the card) as the screen's BGRA8888, as a texel is,
 * opaque; both ways, but for the alpha. */
HOT unsigned bgra(unsigned p) { /* R and B from p turned half way round (one rotr) */
    return 0xff000000u | (p & 0xff00u) | ((p >> 16 | p << 16) & 0xff00ffu);
}

/* The covers held by the thumb (docs/internals.md#coverflow-thumb): one follower per UI pass, in
 * albums from SLIDE_INDEX, its speeds a ms. on: it owns the offset, until it commits. */
typedef struct {
    float pos, vel, goal, lead, lead_v, rate, tau, ticks, seen, seen_lead, stretch;
    unsigned at, tick_at, edge_at, letter_at;
    int raw, on, finger, held, dir, dead, early, clicked, bounced, capped, jump;
    /* Fast Navigation off: 1.7.6's letters (th_beat), each named on the moving row from the last
     * one named (jump_to), jump_pace apart (letter_at) */
    int beat, jump_to;
    int lean, fold;   /* the way the row leans (1: as right-hand covers; against th.dir as letters
                         began), kept through the entry, the letters and the fold, 0 from the
                         landing; folding back out from it */
    unsigned fold_at; /* the fold's start */
    float enter;      /* the entry's travel left to letters, in albums; 0 once in */
    float fold_off, fold_vel; /* where the row was, albums from the letter's first, and its
                                 speed, albums a ms, as the fold began */
    float hold_lead, hold_run, hold_xrun, hold_xs; /* going by letters, the row held as the entry
                              left it (coverflow_hold): its facing point's lead and run (albums),
                              the shelf's shift and a cover's xc an album as a pose (1/16 px) */
    int hold_k; /* and the album at the screen's middle, from the row's frac centre (16.16) */
    float arch, seen_arch; /* how far the arch has formed, 0 to 1 (th_arch) */
} cf_thumb_t;
extern cf_thumb_t th;

/* coverflow.c */
void coverflow_play(int row);
void *queue_now(unsigned *pos, unsigned *n);
int queue_loaded(void);
unsigned album_key(void *r);
unsigned tags_key(const char *artist, const char *album);
unsigned album_ident(const char *album, const char *album_artist, const char *path);
int album_art(const char *track, const char *dst, int shared, unsigned *left);
void art_note(const char *note, unsigned key, const char *track);
void art_strike(const char *note);
int ff_wait(int pid, const char *tmp, const char *dst, int *exited, unsigned *left);
int ff_thumb(const char *src, const char *dst, int w, int h, unsigned *left);
char *art_path(char *out, unsigned key, const char *suffix);
int cf_decode(const char *url, unsigned *out, int unload, unsigned bar);
void cf_transpose(unsigned *t, int n);
/* the texture pool (fx_window): the shelf's slots, then the placeholder */
int fx_base(void);
#define FX_PLACEHOLDER (fx.tex + fx_base() * CF_TEXELS)
unsigned *fx_buf(int i);
int fx_slot(int album);
void fx_fill(int i, int a, int half);
void fx_unletter(int c);
/* the depth renderer, which the letters draw with (coverflow_letters.c) */
extern const int cf_cos90[17];
void cf_restyle(void);
void turn(int a, int other, pose_t *p);
void pose(int t, pose_t *p);
int project(const pose_t *p, int u);
int unproject(const pose_t *p, int dx, int *u, int *h);
void draw_posed(shelf_t *f, const pose_t *p, int side, const unsigned *tex);
void draw_quad(shelf_t *f, int xl, int xr, int hl, int hr, const unsigned *tex, int bright);
int cf_floor(float x);
int cf_round(float x);
float cf_smooth(float x);
int coverflow_bounded(widget_t *w);
int coverflow_jump(widget_t *w, int from, int dir, unsigned *letter);
int coverflow_letter_first(int i, unsigned *letter);
unsigned coverflow_group(int i);
int coverflow_letter_next(widget_t *w, int from, int dir, int n, unsigned *letter);
int covers_live(void);
float ff_decay(float s);
int lettered(widget_t *w);
int stride_of(widget_t *s);
void titles(unsigned c);

/* coverflow_letters.c */
float coverflow_enter_v(void);
float coverflow_hold(void);
int coverflow_window(int frac);
void draw_row(shelf_t *f, int frac, const unsigned *const *ring);
void arch_pose(int t, pose_t *p);
int fold_t16(void);
void draw_fold(shelf_t *f, const unsigned *const *ring, int t16, int lean, int off16);

/* coverflow_loader.c: half copies, and the loader that reads them (its requests' LD_* states) */
enum { LD_FREE, LD_WANT, LD_READ, LD_READY };
int half_read(unsigned key, unsigned *tex);
int ld_state(int s);
int ld_find(int album);
int ld_drop(int s);
void ld_ask(const int *want, int k);
void ld_take(int s, int i, int a);
void ld_quit(void);
void coverflow_halves(void);

/* Optional browsing position, and its scrub by touch. */
void coverflow_position_paint(widget_t *w, canvas_t *canvas);
void coverflow_position_reset(void);
int coverflow_position_press(int x, int y);
int coverflow_position_touch(int type, int x, int y);
void coverflow_position_lift(void);
int coverflow_position_held(void);

/* Split out of coverflow.c: what its files use of one another */
#define BUILDING ART_DIR "/building" /* the key and track of the album the worker is on */
#define CRASH_LOG PEQ_ROOT "/mnt/mmc/q2-crash.log"
#define MIN_FREE_MB 16 /* no new cache files below this much free space on the card */
/* Home's without a theme's pane (home_pane_paint), at 290px (stock's: 110) */
#define HOME_PLACEHOLDER "default_album_home"
extern int stock_home_trampoline(widget_t *win, void *ctx),
    stock_scan_all_trampoline(void *, void *), stock_scan_folder_trampoline(void *, void *),
    stock_delete_song_trampoline(void *, void *), stock_file_created_trampoline(const char *),
    stock_album_cover_trampoline(const char *, const char *, int, int);
enum { PREPARING, COVERS, TRACKS };
/* Sort, Cover Flow settings' Sort and the rated albums' card
 * (docs/internals.md#coverflow-sort): Album is the stock order;
 * Artist sorts by artist without a leading article, as every library list does (ringnav_sort_key),
 * then year, then album; Year in Playback settings' Year order (year_sql), undated last; Recently
 * Added by the newest song's time_create; Most Played by the album's listens (library_lists.c
 * album_plays); Random by playback.c's rand_below, reshuffled whenever the list is rebuilt. Ties
 * keep the stock order, and the Unknown row stays last. Ranks come from ALBUM_SQL with another
 * ORDER BY (toolsQueryDbTable without its name sort), matched back to the rows by album_cmp. */
enum { SORT_ALBUM, SORT_ARTIST, SORT_ADDED, SORT_PLAYED, SORT_RANDOM, SORT_RATING, SORT_YEAR };
#define SORT_FILE PEQ_ROOT "/mnt/data/ringnav-coversort"
/* The rated albums' Sort: most hearts first, Album, Artist, Year, then Most Played. */
#define RATED_SORT_FILE PEQ_ROOT "/mnt/data/ringnav-ratedsort"
extern int rate_kept(int album, unsigned key); /* ratings.c: an album's kept hearts */
#define CF_MISS 99

/* coverflow.c */
void *coverflow_tracks(widget_t *page);
int clip_within(canvas_t *canvas, int *old, int *clip, int x, int y, int w, int h);
int image_show(widget_t *img, const char *url, unsigned *size);
int touched(void);
int retitle(const void *unused);
extern int stock_dups;
int coverflow_open(void *ctx, event_t *event);
const char *now_tag(void *r, int field);

/* coverflow_art.c */
unsigned hash_bytes(unsigned h, const unsigned char *s, unsigned n);
unsigned fnv(unsigned h, const unsigned char *s);
const char *cover_artist(void *r);
unsigned *art_keys(unsigned *n);
int has_key(const unsigned *keys, unsigned n, unsigned key);
__attribute__((noinline)) unsigned char *folders_shared(void *albums, unsigned count);
void *worker(void *unused);
int card_space(const char *dir);
void stop(void);
void drop(void);

/* coverflow_albums.c */
void drop_albums(void);
void *song_list(void);
void *staged(int (*query)(void *), void *arg, int *count);
int albums(void *album);
int album_cmp(void *a, void *b);
unsigned album_id(void *r);
extern const unsigned char all_sorts[6];
extern const char *const sort_names[];
int sort_next(int dir);
void *without_copies(void *list, int (*cmp)(void *, void *), int all);
void *album_copies(void *list);
void *music_albums(void *list, int artist);
void *split(void *stock, int artist);
void *sorted(void);

/* coverflow_render.c */
int coverflow_hit(int frac, int x, int y);
int fx_slots(void);
void fx_close(void);
void *opaque_frame(int w, int h, int format);
int fx_open(void);
int art_url(char *url, unsigned a);
int floor_div(int a, int b);
int visual(widget_t *s, int n, int *c, int *frac);

/* coverflow_home.c */
void home_show(widget_t *w, int on);
int page_push(widget_t *view, int dir);
int library_scanning(void);
int library_counting(void);

#endif
