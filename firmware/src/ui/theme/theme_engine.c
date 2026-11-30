/* The theme engine: the theme, the settings it reads, accent(), theme(), scheme() and the accent's
 * tones. */
#include "ui/core/navigation.h"

/* A setting under section in the stock config.ini, a decimal 0 to n - 1 (write_int_config writes
 * them so), else def (a missing key too): toolsReadConfig(path, section, key, out, default) copies
 * the value, or the default. */
int config_value(const char *section, const char *key, int n, int def) {
    char s[256] = "", d[12];
    tk_snprintf(d, sizeof d, "%d", def);
    toolsReadConfig("/mnt/data/config.ini", section, key, s, d);
    int v = 0, i = 0;
    for (; i < 3 && s[i] >= '0' && s[i] <= '9'; ++i) v = v * 10 + s[i] - '0';
    return i && !s[i] && v < n ? v : def;
}

/* The 0xRRGGBB j/n of the way from one color to another, per channel. Shared with visualizer.c. */
unsigned mix(unsigned from, unsigned to, int j, int n) {
    unsigned c = 0;
    for (int s = 0; s < 24; s += 8)
        c |= (unsigned)(((int)(from >> s & 255) * (n - j) + (int)(to >> s & 255) * j) / n) << s;
    return c;
}

/* The theme (assets/themes/tether/theme.xml); its accent's tones are the ACCENTS row ACCENT. */
static const unsigned accents[][5] = { ACCENTS };
#include "themes.inc" /* tools/theme.py, from assets/themes/tether/theme.xml */
_Static_assert(DRIFT_TEXELS >= 4 * (375 - HOME_SPLIT_W) * CLIENT_H_MAX,
               "Home drift frame fits every set");
#if __SIZEOF_POINTER__ == 4 /* the Q2's layout; test/fw's 64-bit build has its own */
_Static_assert(__builtin_offsetof(theme_t, geom) == THEME_GEOM_OFF, "test/patch.py's set_geom");
_Static_assert(__builtin_offsetof(theme_t, motion) == THEME_MOTION_OFF && sizeof(motion_t) == 8 &&
                   __builtin_offsetof(theme_t, recall_ms) == THEME_MOTION_OFF + MOTION_N * 8 &&
                   __builtin_offsetof(theme_t, bump_px) == THEME_MOTION_OFF + MOTION_N * 8 + 2,
               "test/patch.py's set_motion, set_recall and set_bump");
#endif
/* A value of the set theme_boot wrote (st.geom): V_BAR, ... */
int geom_val(int v) { return geom_vals[st.geom][v]; }
int client_h(void) { return 320 - geom_val(V_BAR); }
/* The settings rows' config keys and values, by SETTING_*: Shortcut, Smart Awake, Click With
 * Headphones (Controls, under Key Tone) and Single Press Scrub. */
static const char *const setting_keys[] = { "SHORTCUT", "KEEPLIT", "KEYTONEHP", "SCRUBSINGLE" };
int *const setting_values[] = { &st.shortcut, &st.keep_lit, &st.keytone_hp, &st.scrub_single };
_Static_assert(sizeof setting_keys / sizeof *setting_keys == SETTING_N, "a key per setting");
_Static_assert(sizeof setting_values / sizeof *setting_values == SETTING_N, "a value per setting");
const char *setting_key(int i) { return setting_keys[i]; }
/* The local time now into buf (struct tm: tm_sec @0, tm_min @4, tm_hour @8), or 0 when the clock
 * cannot be read. */
const int *clock_now(int *buf) {
    long long wall = wall_time();
    long now = clock_back(wall);
    return wall == -1 ? (void *)0 : localtime_r(&now, buf);
}
/* Night Shift's Auto (nightshift.c) is on from 19:00 to 7:00 by the clock (tm, clock_now's), and
 * off while the clock cannot be read. */
#define DAY_FROM 7
#define DAY_UNTIL 19
int night_hour(const int *tm) { return tm && (tm[2] < DAY_FROM || tm[2] >= DAY_UNTIL); }
int clock_night(void) {
    int buf[11];
    return night_hour(clock_now(buf));
}
/* accent()'s first call: the [IPOD] keys. Its own function, so accent()'s every later call skips
 * this frame. Shortcut has no key on a fresh Q2: Podcasts (shortcut()); the switches are off
 * unless chosen. */
__attribute__((noinline)) static void settings_read(void) {
    for (int i = 0; i < SETTING_N; ++i)
        *setting_values[i] = config_value("IPOD", setting_keys[i], i ? 2 : SHORTCUT_NONE + 1,
                                          i ? 0 : SHORTCUT_DEFAULT);
    st.settings_read = 1;
}
int accent(void) {
    if (!st.settings_read) settings_read();
    return ACCENT;
}
const theme_t *theme(void) {
    accent();
    return &tether_theme;
}
const scheme_t *scheme(void) { return theme()->scheme; }
/* Shortcut with no key (or a value this build does not know: an old build's card app, 0 or 10) is
 * Podcasts. SHORTCUT_NONE is read as it is: the picker and Home's row ask for it
 * (ipod_home_shown). */
int shortcut(void) {
    accent();
    return st.shortcut > 0 && st.shortcut <= SHORTCUT_NONE && st.shortcut != 10 ? st.shortcut
                                                                                : SHORTCUT_DEFAULT;
}
/* The picker's choice, saved. */
void shortcut_set(int v) {
    accent();
    write_int_config(st.shortcut = v, "IPOD", "SHORTCUT");
}
/* 1 when Home shows its Shortcut row (coverflow_home_layout): any target but None. */
int ipod_home_shown(void) { return shortcut() != SHORTCUT_NONE; }
/* The Shortcut's values' names, in English; 0 and 10 were an older build's card app. */
const char *const shortcut_names[SHORTCUT_NONE + 1] = {
    [1] = N_("Artists"), N_("Albums"),
    N_("Favourites"),    N_("Rated Albums"),
    N_("Shuffle"),       N_("Games"),
    N_("Playlists"),     N_("Podcasts"),
    N_("Audiobooks"),    [SHORTCUT_NONE] = N_("None")
};
/* The Shortcut's name: coverflow.c's pane compares it, and tr() shows it. */
const char *ipod_home_shortcut(void) { return shortcut_names[shortcut()]; }
/* Podcasts and Audiobooks (docs/internals.md#podcasts-and-audiobooks): the card's top-level
 * folders of these names, case aside, browsed in folder_page from there; Photos opens photos.c.
 * The Library's rows (home.c) show them translated. */
const char *const MEDIA[] = { N_("Podcasts"), N_("Audiobooks"), N_("Photos") };
int rated_albums(void *, event_t *);
int home_shortcut_open(void *ctx, event_t *event) {
    int s = shortcut();
    if (s == 4) return rated_albums(ctx, event);
    if (s == 5) return shuffle_menu(ctx, event);
    if (s == 6) return games_open(ctx, event);
    if (s == 8 || s == 9) return media_click((void *)(long)(s == 8 ? PODCASTS : AUDIOBOOKS), event);
    if (s == 7)
        return navigator_to_with_context("localmusic/playlist_page",
                                         (void *)0); /* as stock's Home */
    if (s == 2) {
        struct {
            int cls;
            void *record;
        } album = { 0xf003, 0 };
        return navigator_to_with_context("localmusic/album_page", &album);
    }
    return navigator_to_with_context(s == 1 ? "localmusic/localclass_page"
                                            : "localmusic/allmusic_page",
                                     (void *)(long)(s == 1 ? 0xf004 : 0xf00a));
}
/* The accent's tone: a column of its ACCENTS row (TONE_LIGHT, TONE_RED, ...). */
unsigned accent_tone(int tone) { return scheme()->tones[tone]; }

/* A color_t (bytes r, g, b, a) that is stock red blended with a neutral, t * red + k * white per
 * channel within RED_TOLERANCE, becomes the same blend of one of the accent's tones (TONE_RED for
 * text and images, TONE_LIGHT for every other color): flat reds, pressed tints and anti-aliased
 * edges follow the accent, alpha is kept, and greys and other hues are unchanged. t comes from
 * least squares against red with the mean removed, in 1/4096. The white part (k) becomes that share
 * of glyph: white keeps a blend's light part as it is. With another glyph, neutral pixels (the
 * glyph itself) map too, so pass it only for an image that holds red. */
unsigned red_map(unsigned c, unsigned tone, unsigned glyph) {
    static const int red[3] = { STOCK_RED >> 16, STOCK_RED >> 8 & 255, STOCK_RED & 255 };
    const int sum = red[0] + red[1] + red[2];
    int ch[3] = { c & 255, c >> 8 & 255, c >> 16 & 255 }, s = ch[0] + ch[1] + ch[2], d = 0, dd = 0;
    for (int i = 0; i < 3; ++i) {
        d += (3 * ch[i] - s) * (3 * red[i] - sum);
        dd += (3 * red[i] - sum) * (3 * red[i] - sum);
    }
    int t = d * 4096 / dd;
    if (t < 256 && glyph != 0xffffff) t = 0; /* a neutral glyph pixel takes the glyph colour too */
    int k = (s * 4096 - t * sum) / (3 * 4096);
    if ((t && t < 256) || t > 4096 + 256 || k < -RED_TOLERANCE) return c;
    unsigned out = c & 0xff000000u;
    for (int i = 0; i < 3; ++i) {
        int miss = ch[i] - (t * red[i] / 4096 + k);
        if (miss > RED_TOLERANCE || miss < -RED_TOLERANCE) return c;
        int v = t * (int)(tone >> (16 - 8 * i) & 255) / 4096 +
                k * (int)(glyph >> (16 - 8 * i) & 255) / 255;
        out |= (unsigned)(v < 0 ? 0 : v > 255 ? 255 : v) << 8 * i;
    }
    return out;
}
/* c, stock red's blend, in the accent's tone. */
unsigned accent_map(unsigned c, int tone) { return red_map(c, accent_tone(tone), 0xffffff); }
