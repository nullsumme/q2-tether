#ifndef Q2_NAVIGATION_H
#define Q2_NAVIGATION_H
/* navigation.c's shared state, types and macros, and the functions each file of tools/build.py's
 * NAVIGATION calls in another. */
#include "ui/library/chapters.h"
#include "stock/demo/offsets.inc"
#include "common/peq.h" /* libc/libcstl imports (deque_*, send) and the shared helpers */
#include "ui/playback/playback.h"
#include "stock.h"
#include "themes.h" /* tools/theme.py: the themes' enums and macros; theme_engine.c has the tables */
#include "ui/library/xiph.h"
#undef select /* navigation.c's UI selection helper; headset.c uses libc select */

#define STOP 11
#define MAX_ENTRIES 512
#define POS_MEM 64
#define B(p, o) (*(unsigned char *)((char *)(p) + (o)))

/* The settings rows (theme_engine.c setting_values[]) */
enum { SETTING_SHORTCUT, SETTING_KEEPLIT, SETTING_KEYTONEHP, SETTING_SCRUBSINGLE, SETTING_N };
typedef struct {
    int ctx, id; /* logical row + 1; 0 = unused */
    unsigned scope, hash, hash2;
} position_t;

/* Writable state lives in the zero-filled page the builder maps past the payload text.
 * center_timer defers confirmation; wheel_* scale repeated fast detents; pos_* remember
 * the selected row per audited context across page recreation; reveal_* pin the recall glide so
 * an interruption cannot silently rewrite that memory. */
typedef struct {
    unsigned last_center; /* release time of the pending selection press */
    unsigned center_timer, center_token, center_scope, center_hash, center_hash2;
    unsigned edit_press, edit_at; /* a slider or time editor's pending Centre (edit_key) */
    int center_id, center_ctx, center_rows;
    unsigned cf_letter, cf_letter_at, cf_letter_timer;
    int cf_letter_held; /* the thumb's letters: shown until it lifts */
    widget_t *cf_letter_surface;
    unsigned last_home;
    int home_dir;
    widget_t *home_surface;   /* non-null also marks a step accepted at time zero */
    widget_t *center_top;     /* top window of that press */
    widget_t *center_surface; /* navigation surface of that press */
    unsigned last_wheel;      /* time of the previous wheel detent */
    int wheel_dir;            /* direction of that detent */
    unsigned wheel_run;       /* continuous same-direction spin ms + 1; capped at full speed */
    int touch_mode;           /* session-wide drawing preference, independent of selection */
    widget_t *wheel_top, *wheel_surface;
    unsigned wheel_scope;
    int wheel_ctx;
    /* iPod: a Return by button ends touch mode once stock has handled it */
    unsigned untouch_timer;
    /* iPod: the row pressed_pill last drew grey, and the repaint once it is released */
    widget_t *press_row;
    unsigned press_timer;
    /* wheel ticks held while a page slides or loads (hold_wheel), replayed into it */
    int held;
    unsigned held_at, held_timer;
    void *held_ctx;
    unsigned held_event[12];
    position_t pos[POS_MEM];  /* most recently selected first; keyed by context and scope */
    widget_t *reveal_surface; /* surface of the interrupted recall glide, 0 when none */
    int reveal_id;            /* logical row that glide was bringing into view */
    /* Bump repaint and wrap arm; the widget token rejects recycled surfaces. */
    widget_t *fx_surface;
    int fx_token, bump_dir, edge_dir, edge_id;
    unsigned fx_timer, edge_time;
    /* Resume: the saved places, file seconds by path hash, most recent first; the track polled
     * (rs_key, listen_key's, 0 none) and whether it is long, its last seconds, the seconds last
     * saved and how many polls they stood still; rs_pending is the place to restore once it plays,
     * rs_settle a track change one poll old. rs_file is its path's hash, rs_cue and rs_end its CUE
     * start and end, rs_total its seconds; rs_go is the seconds into rs_go_key's chapter a Resume
     * row asked for at rs_go_at. */
    struct {
        unsigned key;
        int sec;
    } spots[RESUME_SLOTS];
    unsigned spots_read, spots_fails, rs_at, rs_key, rs_file, rs_go_key, rs_go_at;
    int rs_long, rs_settle, rs_sec, rs_saved, rs_still, rs_pending, rs_cue, rs_end, rs_total, rs_go,
        rs_stopped;
    int rs_spoken; /* under Podcasts or Audiobooks: resumed at any length, never counted */
    /* Play counts by path hash (plays_read once loaded); the playing track's last second, the
     * seconds of it heard and whether this play has counted. */
    struct {
        unsigned key, n;
    } plays[PLAYS_SLOTS];
    unsigned plays_read, plays_fails, ls_key;
    int ls_sec, ls_heard, ls_done;
    /* Most Played's page and its tracks: the last ranking plus the songs counted since, kept across
     * opens while the library is at library_lists.c's mp_gen; the hold menu reads them too
     * (page_tracks). */
    widget_t *mp_page;
    void *mp_list;
    widget_t *ch_page;
    chapters *ch;
    unsigned ch_timer, ch_track, ch_key;
    int ch_cue, ch_end; /* the Chapters track's CUE start and end, file seconds */
    /* Ratings (ratings.c keeps the rest): Now Playing's window and the window the picker is up on
     * (0 when down); the page a Ratings list or Long Songs opened, with its tracks (page_tracks).
     */
    widget_t *rate_win, *rate_on;
    int empty_kind; /* the empty Library list empty_toast names and closes */
    widget_t *rt_page;
    void *rt_list;
    int dark; /* 1: the backlight was off at the last UI loop pass; 2: a centre press woke it */
    /* Power's Charge limit (read once from config.ini's Q2POD), the value labels of that row
     * and Artists, and the poll: charging is held off at the limit;
     * last_input times the screen-on idle. year_old: Year order, oldest first. resume:
     * Bluetooth's Resume on connect on. hold_home: Hold Return goes Home. standby_limit: Standby
     * limit's choice.
     * smart_wifi: Power's Smart Wi-Fi on (smart_poll). big_library: Display's Fast Navigation
     * on. playlist_cf: Playlists open as Cover Flow. */
    int pod_read, charge_limit, wake_double, wake_pass, wake_eat,
        wake_down, /* 1: the held Centre press passes; 2: it is dropped */
        charge_held, artist_cf, year_old, resume, lock_clock, artist_az, hold_home, standby_limit,
        eq_output, smart_wifi, big_library, playlist_cf, scan_durations, cf_position, hide_folder;
    widget_t *pod_label[POD_COUNT];
    widget_t *art_cf_win;
    void *art_cf_list;     /* the artist page given its Coverflow, the albums pending */
    widget_t *art_cf_veil; /* the artist page unseen until they show, and its anim_hint */
    char art_cf_hint[64];
    unsigned art_cf_timer;
    unsigned wake_at; /* Wake: Double press, the screen-off centre press a second one must follow */
    unsigned woke_at; /* the centre press that woke the screen, then its first lit loop pass */
    unsigned return_at;          /* chord_gate: Return's press while held, else 0 */
    int chord_eat;               /* 1: the held Centre press is dropped; -1: it passes */
    unsigned chord_at;           /* the last Centre event chord_gate saw */
    unsigned return_up;          /* chord_gate: a hold's release, else 0 */
    unsigned edge_held, edge_at; /* chord_gate: edge buttons held (bits), the last one's press */
    unsigned edge_seen;          /* chord_gate: an edge button's last press or repeat */
    unsigned centre_at, centre_hold; /* a passing Centre press, and its hold timer */
    int centre_rim;                  /* 1: an edge press came within CHORD_MS of it: no click */
    int return_eat;                  /* 1: a ghost Return press is dropped */
    unsigned return_eat_at;
    widget_t *np_origin; /* the page Hold Return opened Now Playing over */
    widget_t *dc_top;    /* the page of the last centre press no list click took, and its time */
    unsigned dc_at;
    unsigned charge_at, last_input;
    unsigned touch_at; /* the last pointer event's time, type and place (stale_heal, stale_note) */
    int touch_type, touch_x, touch_y, stale_notes;
    int toasts; /* toast()'s dialogs open, nested ones too, for the stall record (stall_write) */
    widget_t *pull_page, *pull_surface;
    int pull_x, pull_y, pull_claimed;
    unsigned pull_scope;
    widget_t *sel_w; /* the surface whose selection was last drawn */
    int sel_row, sel_y;
    widget_t *paint_w,
        *sel_widget; /* paint-local color mapping, never stored on recycled widgets */
    int sel_home;
    unsigned clock_key;   /* minute + 1 and format bits; 0 before the first, ~0 for --:-- */
    unsigned clock_timer; /* clock_due, at the next minute; 0 until the bar first paints */
    int clock_full;       /* g_time24h_flag as clock_show last read it */
    /* The status bar's Bluetooth, Wi-Fi and battery widgets, looked up once (the bar is never
     * destroyed); the codec badge shown (index + 1 in BT_CODECS, 0 none), its fade step (0 showing,
     * CODEC_STEPS the glyph fading in, 2 * CODEC_STEPS done) and timer; the battery slot's last
     * level, charge and low state. */
    widget_t *bar_bt, *bar_wifi, *bar_pct, *bar_slot, *bar_icon, *bar_idle, *bar_state, *bar_eq;
    widget_t *bar_crown; /* the crown's sync mark (tools/ipod.py crown), 0 on another row */
    /* The confirm on show that confirm_over opened: its second cell's verb, whether it is the
     * tray, and its window */
    const char *confirm_verb;
    int confirm_tray;
    widget_t *confirm_win;
    int codec, codec_step, batt_mode;
    unsigned codec_timer, batt_key, bar_timer;
    int pct_digit, pct_sign; /* BATT_PX advances of '0' and '%', measured on the first paint */
    unsigned letter_timer;   /* the fast-scroll letter shows while this runs */
    /* Now Playing's window and payload-filled widgets, and the sources they last showed. */
    widget_t *np_win, *np_pos, *np_album, *np_slider, *np_remain, *np_elapsed, *np_cover, *np_title;
    int np_bold;                 /* the title's font: theme_font's face | px << 2, -1 not set yet */
    widget_t *np_slide, *np_lrc; /* the art/lyrics/info pages and the lyric lines' scroll_view */
    int np_full; /* Now Playing's full-screen lyrics (np_lyrics.c np_full): 2 the iPod page's */
    /* The full-screen art's song name, its shade and its window, the fade's step and timer
     * (ringnav_bigcover) */
    widget_t *bc[3];
    int bc_step;
    unsigned bc_timer, bc_track, bc_repaint;
    unsigned bc_key, bc_box, bc_shape,
        bc_url; /* the track, cover and image bc_fit sized for, the box
                 * it left, the image's w << 16 | h and its track */
    /* The slider page (flat_pages.c), its slider and switch. */
    widget_t *slider_win, *slider_w, *slider_sw;
    /* The message screens (msg_open; flat_pages.c keeps the rest): USB's page and the scan's
     * dialog. usb_lun: USB Storage's card has read open (usb_poll). */
    widget_t *usb_win, *msg_win;
    int usb_lun;
    const char *number_face; /* the slider page's value's, as slider_number last set it */
    unsigned char slider_kind;
    unsigned np_hash; /* of the album text, position and queue length shown, 0 to refresh */
    unsigned np_art;  /* the track and player cover img_cover last took (np_art_poll) */
    unsigned np_seen; /* the track and tags the page's update last drew (np_update_poll), 0 forces
                         the next one */
    unsigned char np_stale; /* a dark tick skipped the update (ringnav_np_tick) */
    int np_left;
    /* The info page's Genre line: its label, np_info's copy (genre_fill), and px scrolled. */
    widget_t *genre_label;
    int genre_off;
    unsigned genre_timer;
    /* The selected row's marquee (marq_moved); the bar's clock made way for a title (bar_title). */
    widget_t *marq_row, *marq_label;
    unsigned marq_timer;
    int marq_id, marq_passes;
    int bar_titled;
    /* Scrub: a centre press at np_press_at waits DOUBLE_CLICK_MS in np_press for a second one;
     * scrub_to is the target second, scrub_moved set once the wheel changed it. */
    unsigned np_press, np_press_at, scrub_timer, scrub_track, settle_timer;
    int scrub, scrub_to, scrub_moved, settle_played;
    int held_sec; /* a paused seek to scrub_to on scrub_track: the player's second then, +1; 0 none
                   */
    /* The lyrics (np_lyrics.c keeps the rest), of the song lyric_song, their rows built for
     * lyric_rows_song: lyric_held once the wheel or a drag moved them; lyric_glide while the glide
     * moves them. */
    int lyric_held, lyric_glide;
    unsigned lyric_song, lyric_rows_song;
    /* The Display settings, read from config.ini on first use, and the display page's value labels.
     */
    int settings_read, shortcut, keep_lit, /* Smart Awake (#57, keep_lit_poll) */
        keytone_hp,                        /* Click With Headphones (ringnav_buzzer) */
        scrub_single,                      /* Single Press Scrub (np_key) */
        theme_booted,                      /* theme_boot ran (ringnav_ui_load) */
        geom; /* the geometry set theme_boot wrote; 0, SET0, until then */
    unsigned keep_lit_at;
    int style_depth; /* nested style hooks (a mutable style's fallback) map nothing */
    widget_t *setting_label[SETTING_N]; /* the settings rows' labels, by SETTING_* */
    unsigned tone_key;  /* the wheel key whose press ringnav_keydown silenced, 0 when none */
    unsigned tick_drop; /* tick_gate: the wheel keys whose press it dropped, bits */
    unsigned tick_at;   /* tick_gate: the last tick it passed (ringnav_sleep's dark turn) */
    int greeted;        /* the first reachable list got its boot repaint */
    /* Queue menu (queue_menu.c keeps the rest): the hold's AWTK press time marks its release; the
     * target row's place in its list, checked by count; qm_forced is a shuffle Play next; the
     * dialog, and the playlist page Add to Playlist opened. */
    unsigned long long qm_press;
    unsigned qs_hold; /* Return's hold closed Quick Settings then, 0 once acted on (quick_poll) */
    unsigned qm_idx, qm_rows, qm_forced, qm_forced_hash;
    widget_t *qm_dialog, *qm_playlist;
    /* Podcasts/Audiobooks: folder_page opens at media_root once media_open is set (else at the
     * card, /mnt/mmc, with a card and no drive; otherwise the storage selector stays); while the
     * page is there, Back at that root leaves it. */
    int media_open;
    char media_root[32];
    /* Go to Folder: once set, folder_page opens at go_folder at g_folder_layer go_layer. */
    int go_layer;
    char go_folder[1024]; /* g_folder_path's size */
    widget_t *root_label; /* Playback settings' Folder Root row */
    void *album;     /* what an Albums row or Go to album opened (album_open), a one-record deque */
    char **art_keys; /* an artist's albums tab's art keys by row, 0 for a name's own
                        (ringnav_artist_list) */
    unsigned *art_ids; /* and its rows' album_id, 0 for an album not found */
    unsigned art_n;
} scratch_t;

typedef struct {
    widget_t *w, *at[MAX_ENTRIES];
    int id[MAX_ENTRIES], n, kind, rows, row, height, ctx;
    int cols; /* a table row's entries: ALBUM_GRID in the album grid, else 1 */
    unsigned scope;
} menu_t;

extern scratch_t st;
extern menu_t g_menu; /* the one row list load() fills */

/* Outside NAVIGATION: stock's trampolines (tools/build.py) and the other payload files'. */
extern const char *track_name(char *buf, unsigned size, void *t);
extern void *staged(int (*query)(void *), void *arg, int *count);
extern int stock_keyup_trampoline(void *, event_t *), stock_touch_trampoline(void *, event_t *),
    stock_output_trampoline(int), stock_write_config_trampoline(int, const char *, const char *),
    stock_paint_trampoline(widget_t *, canvas_t *),
    stock_dispatch_trampoline(widget_t *, event_t *), stock_keylong_trampoline(void *, event_t *),
    stock_paint_bg_trampoline(widget_t *, canvas_t *), stock_showface_trampoline(widget_t *),
    stock_playing_trampoline(widget_t *, void *), stock_display_trampoline(widget_t *, void *),
    stock_bigcover_trampoline(widget_t *, void *), stock_localmusic_trampoline(widget_t *, void *),
    stock_keydown_trampoline(void *, event_t *), stock_btvol_trampoline(int, int),
    stock_sleep_trampoline(void *), stock_color_trampoline(void *, void *, const char *, unsigned),
    stock_image_trampoline(void *, const char *, void *),
    stock_about_trampoline(widget_t *, void *), stock_folder_trampoline(widget_t *, void *),
    stock_folder_back_trampoline(void *, void *), stock_folder_top_trampoline(void),
    stock_folder_click_trampoline(void *, event_t *), stock_input_trampoline(widget_t *, event_t *),
    stock_buzzer_trampoline(int), stock_localclass_trampoline(int),
    stock_detail_trampoline(int, void *), stock_artist_trampoline(int),
    stock_power_trampoline(widget_t *, void *), stock_systemset_trampoline(widget_t *, void *),
    stock_audioset_trampoline(widget_t *, void *), stock_btrows_trampoline(widget_t *, void *),
    stock_playlist_trampoline(widget_t *), stock_start_player_trampoline(void),
    stock_standby_trampoline(void), stock_cardmount_trampoline(void),
    stock_config_write_trampoline(const char *, const char *, const char *, const char *),
    stock_usbmode_trampoline(void *, void *, void *, void *),
    stock_hscroll_start_trampoline(widget_t *), stock_wifi_page_trampoline(widget_t *, void *),
    stock_wifirows_trampoline(widget_t *, void *),
    stock_standby_row_trampoline(widget_t *, event_t *),
    stock_netservice_row_trampoline(widget_t *, event_t *), stock_online_match_trampoline(void *);
extern const char *now_tag(void *r, int field);
extern void *queue_now(unsigned *pos, unsigned *n); /* coverflow.c: the playing record, or 0 */
extern int queue_loaded(void);
extern void *coverflow_tracks(widget_t *page);
extern void *coverflow_album(widget_t *page);
extern int coverflow_goto_album(void *r), coverflow_shows_album(void *r);
extern void up_next(void);

/* navigation.c */
void pod_settings(void);
extern const char *const ink_state[];
extern const unsigned standby_hours[4];
#define COUNT "_ringnav_count"
#define SEL "_ringnav_index"
enum { SLIDER_LIGHT, SLIDER_MAX, SLIDER_BALANCE, SLIDER_BOOT }; /* st.slider_kind */
#define ROUND_RIGHT 2
#define ROUND_LEFT 1
#define STYLE_KEY 48
#define CONFIRM_FLAT_PX 21 /* the flat look's: a cell's words and its height */
#define CONFIRM_FLAT_H 36
/* a confirm's form: none, the page, confirm_over's tray */
enum { FORM_NONE, FORM_PAGE, FORM_TRAY };
/* the toast's box, and the confirm's tray */
#define TOAST_RGBA 0xee2b2b2bu
#define MCL(a) (*(volatile int *)(a))
int clamp_step(int offset, int maximum, int delta);
unsigned put_num(unsigned *s, unsigned v);
unsigned stops_row(const stops_t *s, int j, int h) __attribute__((pure));
int bar_repaint(const void *info);
void clock_text(widget_t *label, int negative, int t);
widget_t *list_row(widget_t *view, const char *icon, int (*click)(void *, event_t *), void *ctx);
int language_offered(void); /* language.c */
int language_zh(void);      /* language.c: the language pack in use is Chinese */
widget_t *list_row_core(widget_t *view, const char *icon, int (*click)(void *, event_t *),
                        void *ctx, int w, int into);
int media_find(int kind, char *path);
void prop(widget_t *w, const char *name, int value);
int media_click(void *ctx, event_t *event);
void bar_place(widget_t *w, int y, int h);
void bar_rect(canvas_t *canvas, unsigned color, int x, int y, int w, int h);
const char *number_face(widget_t *label, int *px);
int painting_in(widget_t *row);
/* list_paint.c: a settings row's "Name: Value" label, its value at the right (the ':''s index, 0:
 * not one); SEGS_PROP on it, its choices' values apart by 0x1f, draws them as a segmented capsule
 */
int value_label(widget_t *w);
#define SEGS_PROP "_segs"
/* a settings page's section label row: its name (settings_pages.c section, list_paint.c
 * paint_section), SECTION_H high */
#define SECTION_PROP "_section"
#define SECTION_H 30
void paint_round_rows(canvas_t *canvas, const rect_t *r, const stops_t *s, int R);
void round_fill(canvas_t *canvas, const rect_t *r, unsigned rgb, int R);
int round_inset(int R, int i, int h);
void round_ring(canvas_t *canvas, const rect_t *r, int R, unsigned c);
void round_row(canvas_t *canvas, const rect_t *r, int R, int i, unsigned c);
int slider_part(widget_t *s, int w);
const char *style_key(char *key, const char *state, const char *name);
unsigned wide_len(const unsigned *s);
widget_t *window_of(widget_t *w);
void cf_veil(widget_t *win, int on);          /* win unseen (1) or seen again under Coverflow */
int music_records(void *list, int discovery); /* list's songs less spoken (0) or hidden (1) ones */
int search_key(unsigned key);
int geom(int group);
int load_rows(menu_t *m, widget_t *w);
void *rec_find(void *songs, const unsigned *slot, unsigned mask, void *r);
unsigned *rec_index(void *songs, unsigned *mask);
void reveal(menu_t *m, int id, int immediate);
void row_meta(widget_t *w);
void *staged_music(int (*query)(void *), void *arg, int *count);
int usable(void);
int all_songs(void *music);
unsigned listen_key(void *r) __attribute__((pure));
int plays_load(unsigned *fails);
int songs_unsorted(void *music);
void drop_input(void);
int pointer_down(void);
char *tab_field(char *o, char *end, const char *s);
unsigned np_track(void);
void scrub_end(void);
void view_still(widget_t *w);
extern const char *const lock_names[4];
int lock_choice(void);
void lock_set(int choice);
int named_in(const char *names, const char *name);
int bright_tone(unsigned tone);
int ringnav_dispatch(widget_t *target, event_t *event);
int compact_now_playing(void);
int fields(widget_t *top);
widget_t *field_widget(widget_t *top, int f);
void field_set(widget_t *top, int f);
/* A swipe between the date and time pages moves the field to that page's first. */
static inline int field_on_page(int f, int time) { return time != (f >= 3) ? (time ? 3 : 0) : f; }
int slider_gone(void *win, event_t *event);
const char *bar_title_of(widget_t *win, widget_t **label);
/* Audited top windows (contexts.inc): each its content-identity class and its flags. */
enum { CTX_DYNAMIC, CTX_FIXED, CTX_FOLDER, CTX_LOCAL };
typedef struct {
    const char *name;
    unsigned char kind, flags;
} context_t;
extern const context_t contexts[];
int context_id(const char *name);
int allowed_top(widget_t *top);
widget_t *surface_under(widget_t *top, widget_t *target, widget_t **other, int wheel);
unsigned local_hash(unsigned h);
int load(menu_t *m, widget_t *w, int recall);
int moving(menu_t *m);
int reconcile(menu_t *m, int settle);
widget_t *more_image(widget_t *w);
#define BAR_ROWS geom_val(V_BAR)
char *play_key(void);
unsigned rec_hash(void *r);
unsigned queue_hash(void *q);
extern const unsigned char qm_by[3];
int class_query(unsigned cls, void *r);
widget_t *np_more(void);
void album_open(void *r);
int chapter_file(void *r);
void chapters_open(void *r);
void *book_place(void *list, void *r, int *at, int *off);
int song_folder(void *r, char *path);

/* np_lyrics.c */
void lyric_init(void);
void lyric_poll(void);
void np_full(int on);
int np_lyrics(unsigned key);
int np_lyric_touch(void *ctx, event_t *event);

/* quick_settings.c */
int quick_dispatch(widget_t *target, event_t *event);
void quick_fill(widget_t *w);
void quick_page(widget_t *win, canvas_t *canvas);
void quick_scrub(widget_t *w, canvas_t *canvas);
void quick_poll(void);
/* quick_tiles.c: Quick Settings' tiles, from quick_settings.c, edit_key and the key-up filter */
void tiles_open(widget_t *win, int (*down)(void *, event_t *));
void tiles_touched(widget_t *w);
void tiles_page(widget_t *win, canvas_t *canvas, widget_t *pressed);
void tiles_scrub(widget_t *w, canvas_t *canvas, int ox, int oy);
int tiles_key(widget_t *top, unsigned key);
void tiles_touch(widget_t *top, event_t *event);
int tiles_sliding(void), tiles_swipe_y(void);
void tiles_poll(widget_t *top);
void volume_to(int value); /* navigation.c */

/* flat.c */
unsigned flat_on(void);
const char *flat_face(void);
enum { BAR_PLAIN, BAR_SUNS, BAR_SPEAKERS }; /* flat_bar's marks */
void flat_bar(widget_t *w, canvas_t *canvas, const rect_t *r, int part, unsigned rest, int marks);
void corners_fill(canvas_t *canvas, const rect_t *r, unsigned rgb, const unsigned char R[4]);
void corners_ring(canvas_t *canvas, const rect_t *r, unsigned c, const unsigned char R[4]);
void page_label(widget_t *w, int x, int y, int ww, int h, int px, const char *face, unsigned rgb);
void confirm_track_flat(widget_t *w, canvas_t *canvas, int form);
void confirm_lit(canvas_t *canvas, const rect_t *c);
void confirm_labels_flat(widget_t *w, canvas_t *canvas, int form);

/* np_marks.c */
void np_marks_page(widget_t *win);
void np_marks(widget_t *w, canvas_t *canvas);

int to_page(void *ctx, event_t *event); /* navigation.c: a row that opens the page ctx names */
int hold_taken(const void *key); /* navigation.c: a Play/Pause hold taken: latch and swallow */
/* queue_menu.c */
int qm_hold(void);
void *qm_record(void);
void *qm_collect(void *r);
void *qm_songs(void), qm_songs_free(void); /* queue_menu.c: Add to Playlist's own songs */
unsigned qm_album_id(void *r);

/* clock.c */
long clock_back(long long wall);
int clock_due(const void *info);
void clock_show(void);
extern const char time_months[12][4]; /* clock.c: the English month names */
int time_click(widget_t *target, event_t *event);
int time_form(widget_t *top);
void time_open(widget_t *win);
void time_paint(widget_t *w, canvas_t *canvas);
void time_wheel(widget_t *top, int f, int dir);

/* coverflow_position.c */
void coverflow_position_reset(void);
void coverflow_tail(void); /* coverflow.c: the covers follow the queue's album */

/* np_bar.c */
int np_sync(widget_t *top);
void np_ground(const char *file); /* np_bar.c: a ground theme's page in the cover's colour */
extern unsigned np_paper;      /* np_bar.c: Now Playing's ground, 0xRRGGBB, under a ground theme */
const char *np_chip(void);     /* np_bar.c: np_column's format chip ("FLAC 96k"), else "" */
widget_t *np_next_label(void); /* np_bar.c: the Up next line np_next_attach made, else 0 */
/* np_column.c: Tether's Now Playing (playing.column.flat on the iPod page): the title and artist
 * or the controls under the cover (ringnav_paint_bg, its touch from np_column_open), the pause mark
 * on the cover (paint_cover), what the controls show (glass.c's bar marks), the heart and play mode
 * (np_marks: 1 when drawn) and the volume on the bar's line (vol_paint) */
int np_column(void);
#define NP_COLUMN_R 10 /* its cover's corners (navigation.c paint_cover) */
#define NP_ON_LIKED 1u /* np_column_on: the heart, then the play mode's three */
#define NP_ON_SHUFFLE 2u
#define NP_ON_REPEAT 4u
#define NP_ON_REPEAT1 8u
#define NP_ON_MODES (NP_ON_SHUFFLE | NP_ON_REPEAT | NP_ON_REPEAT1)
unsigned np_column_on(void);
void np_column_open(widget_t *win);
void np_column_gone(void);
void np_column_paint(widget_t *w, canvas_t *canvas);
void np_column_cover(canvas_t *canvas, int x, int y, int w, int h);
void np_column_poll(void); /* np_sync, before a paint: has the player paused or resumed */
int np_column_mark(widget_t *m, canvas_t *canvas, const char *image);
rect_t np_column_dial(int dy);
void np_column_volume(widget_t *top, canvas_t *canvas, const rect_t *area, int level, int max);
void bar_title(widget_t *bar, widget_t *top);
int home_menu(widget_t *top); /* Home's page in front (navigation.c) */
void slider_fill(widget_t *slider, unsigned color);
void slider_knobless(widget_t *slider);
void np_theme(void);
/* One row of final colour, its alpha the row's. Inline: the round boxes' edges call it a pixel at a
 * time, and an exported call passes w on the stack. */
static inline void scrub_row(canvas_t *canvas, unsigned c, int x, int y, int w) {
    canvas_set_fill_color(canvas, (RGBA(c & 0xffffffu) & 0xffffffu) | (c & 0xff000000u));
    canvas_fill_rect(canvas, x, y, w, 1);
}
void np_fill(int scrub);

/* theme_engine.c */
#define INK_LABEL 1
#define INK_BUTTON 5
enum { PODCASTS = 1, AUDIOBOOKS };
enum { TONE_LIGHT = 2, TONE_RED = 3 }; /* columns of ACCENTS */
int geom_val(int v) __attribute__((pure));
extern const char *const MEDIA[];
int accent(void);
unsigned accent_map(unsigned c, int tone);
const int *clock_now(int *buf);
int night_hour(const int *tm);
const char *ipod_home_shortcut(void);
unsigned red_map(unsigned c, unsigned tone, unsigned glyph);
const char *setting_key(int i);
int shortcut(void);
extern const char *const shortcut_names[];
void shortcut_set(int v);
extern int *const setting_values[];
static inline const unsigned *tones(void) { return scheme()->tones; }

/* volume.c */
void vol_paint(widget_t *top, canvas_t *canvas);
void vol_mark(canvas_t *canvas, unsigned color, int x, int y);
void limit_mark(canvas_t *canvas, unsigned color, int x, int w, int y, int max);

/* samplerate.c: Show Sample Rate's setting (pod_values), its text now, a fresh read, and the bar's
 * label, its right edge at right (the bar's x) and shown only within room px */
extern int sr_setting;
int sr_now(int mode, char *buf, unsigned size);
void sr_forget(void);
void bar_rate_sync(int left, int x, int room);
int bar_rate_stale(void); /* the rate now differs from what the bar last took: repaint it */
/* tools/ipod.py's widest clock (CLOCK_TEXT, 70) centred on the 375 px bar, less CLOCK_GAP (4):
 * where the left group's text must end */
#define RATE_CLOCK_LEFT (375 / 2 - 70 / 2 - 4)

/* link_ui.c: the Tether link (q2link) running, started or stopped, its state's change count and
 * the Sync tile's line; power_poll's */
int link_running(void);
int link_sync_pct(void); /* link_ui.c: -1 the link off, -2 on with no sync moving, else its % */
void link_toggle(void);
unsigned link_serial(void);
void link_line(char *out, unsigned size);
void link_poll(void);
void link_card_mounted(void); /* system.c logo_poll: a USB sync's commit.json applied */
/* link_journal.c: the Tether journal's events (a managed file's), from the playback polls, My Fav
 * and the hold sheet; link_poll's */
void journal_add(const char *type, const char *path, const char *extra);
void journal_track(const char *path, int sec, int total, int spoken);
void journal_stopped(void);
void journal_poll(void);
/* a file the desktop manages, or a folder (ending in /) holding one: 1, 2 when asked to leave at
 * the next sync, else 0; that asked for (remove) or taken back */
int journal_managed(const char *path);
void journal_request(const char *path, int remove);

/* hotspot_ui.c: Wi-Fi setup from a phone, q2hotspot running; power_poll's */
int hotspot_running(void);
void hotspot_poll(void);
/* update.c: Software Update's rows on System Update, its download running, and stopped */
void update_rows(widget_t *view);
int update_busy(void);
void update_stop(void);

/* smart_wifi.c */
void smart_wake(void); /* Smart Wi-Fi's radio back now, if it had it off */
int smart_config(const char *section, const char *key);
void smart_poll(void);
/* the link's automatic start's smart_wifi_wait, and its try over (link_ui.c) */
int smart_wifi_auto(void);
void smart_wifi_release(void);

/* navigation.c: the length of a leading "The ", "A " or "An " that library sorting skips, else 0 */
unsigned article(const char *s);

/* battery.c */
void battery_tick(int level, int cable);
unsigned battery_log(char *out, unsigned size);
int battery_history(void *ctx, event_t *event);
void battery_paint(widget_t *w, canvas_t *canvas);

/* shortcut_pick.c: Display's Shortcut picker (navigation.c ringnav_display), and its row's label
 * written again (navigation.c setting_text) */
void shortcut_rows(widget_t *view);
void setting_text(int i);

/* home_menu.c: Home's main list on the glass (home.rows.glass): the dot's x on the curve 18 px
 * inside the glass at a screen y, and paint_selection's */
int home_menu_curve(int y);
int home_menu_dot_x(widget_t *surface, int y, int x);

/* system.c */
void power_poll(void);
int told_once(const char *src, const char *seen, const char *tmp);

/* side_seek.c: a dark hold of Previous or Next (ple_key's phases) */
int side_seek(unsigned key, int phase);

/* list_head.c: a list page's header (geometry head), from the window's or its toolbar's ground
 * (ringnav_paint_bg): a pill over the bar's strip (list.head.pill); the windows it heads, the pill
 * in any canvas (the bar's paints its top, the page's its foot), the pill's foot on the screen (0:
 * none); the flat `>` (list.chevron.flat), stock's list_into redrawn as it loads */
void list_head(widget_t *w, canvas_t *canvas);
int list_head_window(widget_t *win);
void list_pill(widget_t *w, canvas_t *canvas, widget_t *win);
int list_pill_foot(void);
/* glass.c: the page the bar is over, the front window less dialogs (a toast, the volume) */
widget_t *page_under_dialogs(void);
void flat_chevron(void *bitmap, const unsigned char *at);
void flat_switch(void *bitmap, const unsigned char *at, int on);
void flat_gain(void *bitmap, const unsigned char *at, int high);
#define FLAT_CHEVRON_END 27 /* the flat `>`'s middle, px in from a list row's right end */

/* album_page.c: an album's songs under list.album.head: its list laid out (before and after
 * stock's layout, ipod_list_layout), a row's (compact_row_layout) and the card and a row's number
 * and length from their ground (ringnav_paint_bg) */
void album_layout(widget_t *list, widget_t *view, int after);
void album_row_layout(widget_t *row);
void album_paint(widget_t *w, canvas_t *canvas);
/* coverflow.c: an album's cover, rounded R onto ground (album_page.c's card, the hold sheet's head)
 */
void coverflow_cover_paint(canvas_t *canvas, unsigned key, int x, int y, int side, int R,
                           unsigned ground);
unsigned album_key(void *r);
/* queue_menu.c: the hold sheet (dialog.hold.sheet): hold_paint's, a row's icon from its ground
 * (ringnav_paint_bg) and the selected row's card (paint_selection) */
int hold_sheet_paint(widget_t *dialog, canvas_t *canvas, widget_t *nav, widget_t *list, int over);
void hold_sheet_row(widget_t *w, canvas_t *canvas);
unsigned hold_sheet_sel(widget_t *w, rect_t *r, int *radius);
/* album_page.c's head card, shared with podcasts.c: HEAD_CARD_H high, its cover HEAD_COVER square
 * HEAD_COVER_X in, rounded HEAD_COVER_R, then its lines (head_card_text) */
/* glass.c: list.chin's whole rows and pill, the crown's sync mark */
int glass_band(widget_t *w);
int glass_row_at(widget_t *w, int y);
int glass_row_near(widget_t *w, int y);
void glass_clip(widget_t *w, canvas_t *canvas);
void glass_chin(widget_t *w, canvas_t *canvas);
void bar_crown_sync(void);
void bar_crown_poll(void);
void bar_crown_paint(widget_t *w, canvas_t *canvas);
/* glass.c: the bare crown (Geometry.crown_bare): the bar painted for its page, Home's and Now
 * Playing's head line */
int glass_bare(void);
void glass_bar(widget_t *bar, canvas_t *canvas);
void glass_bar_check(void);
void glass_head(canvas_t *canvas, widget_t *w, int cx, int y, unsigned ground, int with_time,
                unsigned marks);
unsigned home_pane_rgb(void); /* coverflow.c: Home's pane's D, 0xRRGGBB, as it paints now */
#define HEAD_CARD_H 96
#define HEAD_COVER 72
#define HEAD_COVER_X 18
#define HEAD_COVER_R 7
void head_card_text(canvas_t *canvas, int top, const char *name, const char *by, const char *meta);

/* podcasts.c: list.podcasts.pages' shows (media_click), its rows' and card's marks
 * (ringnav_paint_bg) and a show's episodes for the hold menu (queue_menu.c page_tracks) */
void podcasts_open(const char *root);
void podcasts_paint(widget_t *w, canvas_t *canvas);
void *podcasts_tracks(widget_t *page);
int resume_place(const char *path); /* navigation.c: a file's saved place, 0 none */
/* coverflow.c: a picture rounded into transparency (bitmap_destroy), 0 none; a card icon at px */
void *cover_tile(const char *url, int side, int R);
void cover_icon(canvas_t *canvas, const char *icon, int cx, int cy, int px);
/* A payload window list_head heads as a stock list page whose toolbar hides (podcasts.c) */
#define LIST_HEAD_PAGE "_list_head"

/* usb_charge.c: wrappers for charging, configuration loading and USB gadget dispatch. */
int ringnav_usb_charge(int on), usb_charge_held(void), usb_charge_wanted(void);
void usb_charge_row(widget_t *win, widget_t *view); /* Power's USB DAC Charging */
void sleep_row(widget_t *win); /* sleep_row.c: Power's Sleep Timer row, its time left */
int ringnav_usb_config(void), ringnav_usb_detect(void), ringnav_usb_status(void);
int stock_usb_config_trampoline(void), stock_usb_detect_trampoline(void);
int stock_usb_status_trampoline(void);

/* library_lists.c */
void album_view_toggle(void);
/* ringnav_localclass's: Albums' kept list for a load of cls (its size, else 0), and after an Albums
 * load from library_gen gen, whole when no read failed */
int albums_again(int cls);
void albums_made(int whole, unsigned gen);
int era_menu(void *ctx, event_t *event);
int era_sql(const char *sql, int (*row)(void *, int, char **, char **), void *ctx);
int long_songs(void *ctx, event_t *event);
void *songs_by_path(const char *const *paths, unsigned n);
/* durations.c: UI-thread API (duration_seconds and duration_text in peq.h); the worker alone
 * probes files, the UI publishes after join. */
int durations_start(void *songs), durations_busy(int *done, int *total);
void durations_cancel(void), durations_poll(void), durations_shutdown(int bounded);
void mp_counted(void *r, unsigned key, unsigned evicted);
int most_played(void *ctx, event_t *event);
int shuffle_menu(void *ctx, event_t *event);
int shuffle_play(void *all);

/* tags.c */
int scan_quote(char *sql, unsigned cap, unsigned *n, const char *s);

/* ratings.c */
const char *hearts_text(char *s, int n);
int rate_keep(int album, unsigned key, int n);
int rate_kept(int album, unsigned key);
int rate_key(widget_t *top, unsigned key);
int rate_open(void);
int rate_saved(int k);
void rate_album_favs(void *album, int on);
void fav_told(void *r, int on); /* ratings.c: a My Fav change told to the journal */
int rate_show(widget_t *win, int pick, unsigned album);
void rate_bind(widget_t *win); /* ratings: Now Playing's heart */
int rated_albums(void *ctx, event_t *event);
int rt_closed(void *ctx, event_t *event);
int ratings_menu(void *ctx, event_t *event), rated_hold(widget_t *top);
void ratings_copy_due(void);
void ratings_copy_poll(void);
int rt_play(void *ctx, event_t *event);
void rate_fill_paint(widget_t *w, canvas_t *canvas);

/* flat_pages.c */
void msg_open(widget_t *win);
void msg_paint(widget_t *w, canvas_t *canvas);
void slider_paint(widget_t *w, canvas_t *canvas);
void slider_scrub(widget_t *w, canvas_t *canvas);
int restart_asked(void); /* navigation.c: the Restart to apply? confirm, yes or no */
/* playlists.c: a confirm whose second cell says verb; tray 1 the row action's tray, 0 the page; a
 * newline in text starts its second line */
int confirm_over(const char *text, const char *verb, int tray);

/* playlists.c */
/* A Playlists page's own add mode (ringnav_playlist), kept on its window */
#define PL_MODE "_pl_mode"
void *click_bound(widget_t *w, const void *fn); /* w's EVT_CLICK item bound to fn, or any if 0 */
void qm_playlist_bind(widget_t *w, int depth, int (*pick)(void *, event_t *));
void qm_select(void);
int qm_own_songs(void); /* queue_menu.c: the class a row of songs' own add takes them as, else 0 */
/* The most songs one Add to Playlist adds (playlists.c pl_add_songs): the editor's PLE_ROWS, and
 * the bound on how long an add runs behind the picker, a slice a pass of the UI's loop. Stock's add
 * has no limit: batch_add_file (0x4ff344) runs a copy check, a highest-id read and an insert
 * committed on its own for each song, and reads a folder file's tags first. ponytail: the
 * editor's number, to tune on a Q2. */
#define PL_ADD_MAX 500
int qm_playlist_gone(void *ctx, event_t *event);
int qm_playlist_pick(void *ctx, event_t *event);
int ple_key(unsigned key, int phase);
int ple_listing(void);

/* Split out of navigation.c: what its files use of one another */
extern int stock_seek_time_trampoline(int);
/* Geometry sets (theme_boot): demo imports neither, so the o32 syscalls, as spot_shut. 0, errno */
int theme_mprotect(void *addr, unsigned len, int prot);
int theme_cacheflush(void *addr, int len, int cache);
#define THEME_PAGE 4096u /* the Q2's kernel page: mprotect's rounding unit */
int open(const char *, int, ...);
extern int coverflow_jump(widget_t *w, int from, int dir, unsigned *letter),
    coverflow_bounded(widget_t *w), coverflow_slide(widget_t *w);
extern int coverflow_wheel_live(void), coverflow_wheel_poll(int usable, int gated),
    coverflow_wheel_on(widget_t *w);
extern void coverflow_home_art(widget_t *top);
extern void coverflow_home_layout(void), coverflow_home_sync(void);
extern void coverflow_home_clip(widget_t *w, canvas_t *canvas, int begin);
extern int coverflow_home_back(widget_t *top), coverflow_home_owns(widget_t *w);
extern void coverflow_home_row(widget_t *surface, widget_t *row, int id, int painting);
extern void lockscreen_paint(widget_t *w, canvas_t *canvas);
extern void coverflow_paint(widget_t *w, canvas_t *canvas);
extern int un_hold(widget_t *top);
extern void xfade_row(widget_t *label), wheel_row(widget_t *label), resume_row(widget_t *label),
    mono_row(widget_t *label), swap_row(widget_t *label), night_row(widget_t *label),
    xfade_gapless_row(widget_t *view);
extern int mono_click(void *ctx, event_t *event), swap_click(void *ctx, event_t *event);
extern int xfade_open(void *ctx, event_t *event), xfade_key(widget_t *top, unsigned key),
    resume_min(void);
extern void visualizer_paint(widget_t *w, canvas_t *canvas), visualizer_attach(widget_t *win);
extern int visualizer_live(void);
extern unsigned char now_cover(void *r, const char **file);
extern unsigned now_cover_written(const char *file);
extern int staged_into(void *into, int (*query)(void *), void *arg);
extern int album_only(void *, void *, int), coverflow_split(void *), coverflow_split_artist(void *);
#define HOME_FAST_WINDOW_MS 200
#define WHEEL_RAMP_MS 100 /* scrub and the pixel fallback: one step for this long, then */
#define LIST_FIRST_MS 300 /* iPod row lists: one row per step for this long, */
/* Audited top windows, each tagged with its content-identity class and its flags
 * (contexts.inc). The index is remembered instead of the name pointer: AWTK owns and frees the
 * window's name string. */
enum { DRILL = 2, BUTTONS = 4, CHOICE = 8 };
typedef struct {
    widget_t **at;
    int n, cap, budget;
} entries_t;
/* FNV-1a of the first two non-empty text properties in a small row subtree: the item's own name
 * and an optional subtitle, in pre-order. Each stays 0 while its text has not been seen. No stock
 * list row carries a stable id: emitter tags and pointer props are unused by the app rows (only
 * ROW_INDEX, which a re-sort rewrites), so these hashes are the identity available to restore. */
typedef struct {
    unsigned one, two;
    const unsigned *title; /* the first text itself, for the iPod fast-scroll letter */
} row_id_t;
/* The Display sub-page the next display_page is to be (DISPLAY_*), 0 for Display itself; 1 and 4
 * were Appearance's and Hide's, now Display's and the Library's own rows. */
enum { DISPLAY_COVERFLOW = 2, DISPLAY_CONTROLS, DISPLAY_SHORTCUT = 5 };
int settings_open(void *ctx, event_t *event); /* Home's settings categories (SETTINGS_*) */
/* queue_menu.c: a settings row's choices as the hold's sheet; 0 when it can't open */
int choice_sheet(const char *title, const char *const *names, int n, int cur, void (*pick)(int));
#define RESUME_FILE "/mnt/data/ringnav-resume" /* coverflow.c's blob_io */
#define PLAYS_FILE "/mnt/data/ringnav-plays"
/* Hold time (HOLD_KEYS in tools/build.py; docs/internals.md#queue-menu): Play/Pause and Return fire
 * their long press after KEY_HOLD_MS, every other key stock's 1000 ms (500 for key 232, unused on
 * the Q2). ringnav_hold_timer replaces the key-down's timer_add, ringnav_hold_info the timer's
 * threshold lookup. */
#define KEY_HOLD_MS 700

/* navigation.c */
extern int library_music __attribute__((section(".scratch")));
extern unsigned library_failed __attribute__((section(".scratch")));
extern int library_first __attribute__((section(".scratch")));
int kind(widget_t *w);
int ramp(widget_t *top, widget_t *surface, unsigned scope, int ctx, int dir, unsigned now,
         int first, int more);
void collect(widget_t *w, entries_t *s, int depth);
void stop_timer(unsigned *timer);
void rearm(unsigned *timer, int (*fn)(const void *), unsigned ms);
int center_press(unsigned *timer, unsigned *at, int (*single)(const void *), int scrubbing);
void cancel_center(void);
int usb_prompt(void);
widget_t *surface(widget_t *target, widget_t **other);
void fx_cancel(void);
int fx_live(widget_t *w);
row_id_t row_id(widget_t *w);
extern widget_t *picker_view __attribute__((section(".scratch")));
int checked(widget_t *w, int depth, int *budget);
rect_t bounds(menu_t *m, int i);
int index_of(menu_t *m, int id);
void glass_settle(menu_t *m);
void ringnav_select(widget_t *w, int id, int rows);
int pending_matches(widget_t *top, menu_t *m);
void pull_cancel(void);
int pull_live(void);
int seek_position(int to);
int ringnav(void *ctx, event_t *event);

/* carousel.c */
int carousel_page(widget_t *top);
int is_home(widget_t *top, widget_t *w);
int is_row(widget_t *w);
int slides(widget_t *win);
void motion_load(widget_t *root, int np);
int slide_index(widget_t *w);
void home_step(widget_t *w, int dir, unsigned now, int jump);

/* list_paint.c */
int pill_radius(widget_t *row, int h, int inset);
void draw_in_face(canvas_t *canvas, const char *face, const unsigned *s, unsigned n, const void *r,
                  unsigned px, unsigned color);
void draw_centred(canvas_t *canvas, const unsigned *s, unsigned n, const void *r, unsigned px,
                  unsigned color);
void fill_box(canvas_t *canvas, rect_t *r, unsigned color, unsigned radius);
void frame_box(canvas_t *canvas, const rect_t *r, unsigned color, unsigned radius);
int drill(widget_t *w);
int letter_expire(const void *info);
int own_order(const char *page);
int confirm_form(widget_t *win);
void confirm_verb(widget_t *w);
void confirm_dress(widget_t *w, canvas_t *canvas, int form);
void confirm_labels(widget_t *w, canvas_t *canvas);
void hold_paint(widget_t *w, canvas_t *canvas, int over);
void toast_paint(widget_t *w, canvas_t *canvas);
void paint_selection(widget_t *w, canvas_t *canvas);

/* settings_pages.c */
widget_t *list_button(widget_t *view);
int pod_value(int i);
int root_dir(char *path);
int settings_list(widget_t *w);
void settings_layout(widget_t *list);
int display_open(void *ctx, event_t *event);

/* status_bar.c */
void bar_sync(widget_t *bar);
void paint_battery(widget_t *w, canvas_t *canvas);
int theme_font(widget_t *w, int role, int was);

/* now_playing.c */
void keep_lit_poll(void);
void np_cancel(void);
void screen_off(void);
widget_t *vol_top(void);
widget_t *vol_band(widget_t *wm);
int np_key(widget_t *top, unsigned key);
void np_art_poll(void);
void np_update_poll(void);
int bc_gone(void *win, event_t *event);
void bc_show(void);
void bc_fit(widget_t *win);

/* editors.c */
void text_ink(widget_t *w, unsigned color, int n);
int field_key(widget_t *top, unsigned key);
int edit_key(widget_t *top, unsigned key);
void edit_paint(widget_t *w, canvas_t *canvas);

/* page_paint.c */
int tile_in(widget_t *b, widget_t *row);

/* library_pages.c */
int hold_released(void);
void toast(const char *text);
int spots_load(unsigned *fails);
int spot_at(unsigned key);
int spoken(const char *path);

/* playback_hooks.c */
void headset_volume_reset(void);
extern int tone_dark;

/* input.c */
int rim_centre(unsigned key);
void vol_step(unsigned key);
int menu_key(unsigned key);

#endif
