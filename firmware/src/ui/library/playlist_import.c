/* The Tether link's playlists (link_ui.c link_lists): stock's Import Playlists (importPlayList,
 * which replaces a playlist of the same name) of the files a commit names alone, and the check that
 * the library may change now. */
#include "stock/demo/offsets.inc"
#include "common/peq.h"
#include "stock.h"

/* The import's files while importPlayList runs (library_import's list), else 0. test/patch.py reads
 * it as the symbol's first word. */
static const char *import_only __attribute__((section(".scratch")));

/* Whether the library may change now: nothing plays (media_playing: the player; or stock's AirPlay
 * receiver, or the Bluetooth receiver, as ringnav_sleep's quiet check has it; stock's scan dialog
 * stops the player), no scan runs, and every open window, the window manager's children less the
 * status bar, is one known to hold no library records: Home, Now Playing, and System and Playback
 * settings' own pages. Any other waits, a dialog's (a toast's own loop polls too), a Library page's
 * (the import reloads p_deque_playlist and p_deque_showlist under it; Tether's own keep records
 * read from the database the scan rebuilds), the user's own Update Library, and a page this list
 * doesn't know. The Tether link's commits wait for it (link_ui.c). */
int library_safe(void) {
    static const char *const safe[] = {
        "home_page",         "qrcode_page",    "playing_page",      "sysset_page",
        "display_page",      "backlight_page", "lighttime_page",    "keylock_page",
        "language_page",     "datetime_page",  "autotime_page",     "manualtime_page",
        "screensaver_page",  "standby_page",   "powermanager_page", "sleepshutdown_page",
        "about_page",        "bluetooth_page", "btquality_page",    "btadjustvol_page",
        "wifi_page",         "wifiset_page",   "netservice_page",   "playset_page",
        "audiosetting_page", "playmode_page",  "replaygain_page",   "filter_page",
        "dsdoutput_page",    "memplay_page",   "usbvol_page",       "maxvol_page",
        "bootvol_page",      "balance_page",   "equalizer_page"
    };
    if (media_playing() || airplayGetFlag() == 2 || (signed char)bt__recv_pageflag == 2 ||
        library_scanning())
        return 0;
    widget_t *wm = window_manager(), *bar = *(void *const *)system_bar;
    for (unsigned i = 0, n = widget_count_children(wm); i < n; ++i) {
        widget_t *w = widget_get_child(wm, i);
        const char *name = widget_get_prop_str(w, "name", "");
        unsigned k = 0;
        while (k < sizeof safe / sizeof *safe && tk_strcmp(name, safe[k])) ++k;
        if (w != bar && k == sizeof safe / sizeof *safe) return 0;
    }
    return 1;
}

/* Stock's import of list's files alone ('i' and a name in LIB_DIR, NUL-ended, an empty one last),
 * Playlists' list loaded first: stock's replace finds a same-named playlist in p_deque_playlist
 * alone (checkPlayListByName), empty until Library → Playlists first loads it; otherwise the create
 * fails on the name (ringnav_playlist_create) and the songs are added to no playlist. Stock's
 * result. Its caller checks library_safe().
 * ponytail: the import reads every song's tags on the UI thread, as stock's Import row does. */
int library_import(const char *list) {
    ringnav_localclass(0xf00b);
    import_only = list;
    int r = importPlayList();
    import_only = 0;
    return r;
}

/* Whether path is one of the files the import imports: in LIB_DIR, its name an 'i' one's. */
static int listed(const char *path) {
    if (!tk_str_start_with(path, LIB_DIR)) return 0;
    for (const char *l = import_only; *l; l += strlen(l) + 1)
        if (*l == 'i' && !strcmp(l + 1, path + sizeof LIB_DIR - 1)) return 1;
    return 0;
}

/* M3U_DIR_CALL: importPlayList's listing of LIB_DIR's playlists; while library_import runs, only
 * the files it named, so the user's own exports there aren't imported again over playlists edited
 * since. Stock's own Import Playlists row gets the whole folder. */
int playlist_m3u_dir(const char *dir, void *dq) {
    ringnav_wdt_long(); /* the import reads every listed song's tags next, on this thread */
    int n = toolsGetDirectoryM3u8(dir, dq);
    if (!import_only) return n;
    void *kept = song_list();
    for (unsigned i = 0; i < deque_size(dq); ++i) {
        void *r = deque_at(dq, i);
        const char *p = P(r, REC_PATH);
        if (p && listed(p)) _deque_push_back(kept, r);
    }
    deque_clear(dq);
    deque_assign(dq, kept);
    deque_destroy(kept);
    return (int)deque_size(dq);
}
