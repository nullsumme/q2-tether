/* The settings pages' rows, split out of navigation.c (src/ui/core/navigation.h).
 *
 * Contents, in file order; each section starts under its banner, a box of asterisks:
 * - Settings rows and key lock
 * - Q2 Pod settings and settings pages
 * - Display, themes and System
 */
#include "ui/core/navigation.h"

/***************************************************************************************************
 * Settings rows and key lock
 **************************************************************************************************/

/* A s_listitem_black list_item in view with a 335x70 s_btn_listitem button; returns the button. */
widget_t *list_button(widget_t *view) {
    widget_t *item = list_item_create(view, 0, 0, 0, 0);
    widget_use_style(item, "s_listitem_black");
    widget_t *button = button_create(item, 20, 0, 335, 70);
    widget_use_style(button, "s_btn_listitem");
    return button;
}

/* A stock settings-style row (0x4c6b94): a list_button with a 52px icon and a 24px label at x 72
 * (no icon: at x 10, as the Bluetooth page's rows), into adding stock's list_into trailing image
 * with the label narrowed clear of it, as the stock Local Music categories place it. Returns the
 * label. */
widget_t *list_row_core(widget_t *view, const char *icon, int (*click)(void *, event_t *),
                        void *ctx, int w, int into) {
    /* The Library constructor's live words (tools/ipod.py, theme_boot): lib_body and lib_inset. */
    int compact = !tk_strcmp(widget_get_prop_str(view, "name", ""), "scroll_view_localmusic");
    int h = compact ? *(const volatile unsigned short *)LIBRARY_ROW_BODY : 70;
    widget_t *button = list_button(view);
    if (compact) widget_resize(button, 335, h);
    if (click) widget_on(button, EVT_CLICK, click, ctx);
    if (icon) { /* centred, as stock's rows (0x5356ac) */
        widget_t *image = image_create(
            button, compact ? *(const volatile unsigned short *)LIBRARY_ROW_ICON_X : 10, 0,
            SET_STOCK_ICON, h);
        image_base_set_image(image, icon);
        image_set_draw_type(image, IMAGE_DRAW_CENTER);
    }
    widget_t *label = hscroll_label_create(button, icon ? 72 : 10, 0, w, h);
    widget_use_style(label, "s_scrlabel_white24l");
    set_hscroll_label_attribute(label);
    if (into) image_base_set_image(image_create(button, 282, 0, 50, h), "list_into");
    return label;
}

widget_t *list_row(widget_t *view, const char *icon, int (*click)(void *, event_t *), void *ctx) {
    return list_row_core(view, icon, click, ctx, 260, 0);
}

/* A settings row that opens a page, its label clear of the chevron. */
static widget_t *list_row_into(widget_t *view, const char *icon, int (*click)(void *, event_t *),
                               void *ctx) {
    return list_row_core(view, icon, click, ctx, 220, 1); /* laid out, to 10 px before its ink */
}

/* w's text isn't s. AWTK keeps a widget's text as UTF-32, which widget_get_prop_str(w, "text")
 * never returns, so a compare through it always differs and every set repaints. */
int text_differs(widget_t *w, const char *s) {
    char cur[512] = ""; /* stock writes nothing when it doesn't fit */
    return widget_get_text_utf8(w, cur, sizeof cur) || strcmp(cur, s);
}

/* Use the same trailing switch images and hit target as Shanling's settings rows: at screen x 302
 * whether the label sits in a settings button (x 20) or a full-width page row (page_row_detail,
 * peq_ui.c's). */
void list_toggle(widget_t *label, const char *title, int on) {
    widget_t *button = P(label, W_PARENT);
    widget_t *image = widget_lookup(button, "_setting_switch", 0);
    if (!image) {
        int x = 302 - I(button, W_X);
        image = image_create(button, x, 0, 50, I(button, W_H));
        widget_set_name(image, "_setting_switch");
        image_set_draw_type(image, IMAGE_DRAW_CENTER);
        widget_move_resize(label, I(label, W_X), 0, x - I(label, W_X) - 8, I(button, W_H));
    }
    widget_set_text_utf8(label, title);
    image_base_set_image(image, on ? "switch_on" : "switch_off");
}

/* Stock modes, only with the screen off: 1 locks wheel volume, 2 the buttons, 3 both.
 * KEY_LOCKOUT is the separate, temporary debounce after a button press. */
const char *const lock_names[] = { N_("Off"), N_("Everything"), N_("Buttons only"),
                                   N_("Volume only") };
int lock_choice(void) {
    if (g_keylock_flag && (g_keylock_mode < 1 || g_keylock_mode > 3)) {
        g_keylock_mode = 3; /* an unknown mode locks Everything */
        write_int_config(3, "SYSSET", "LOCKMODE");
    }
    return g_keylock_flag ? 4 - g_keylock_mode : 0;
}
void lock_set(int choice) {
    g_keylock_mode = (unsigned char)(choice ? 4 - choice : 3);
    g_keylock_flag = choice != 0;
    write_int_config(g_keylock_mode, "SYSSET", "LOCKMODE");
    write_int_config(g_keylock_flag, "SYSSET", "LOCKFLAG");
}
static int lock_pick(void *ctx, event_t *event) {
    lock_set((int)(long)ctx);
    widget_t *win = window_manager_get_top_window(window_manager());
    widget_t *view = widget_lookup(win, "scroll_view_keylock", 1);
    int choice = lock_choice();
    for (unsigned i = 0; view && i < widget_count_children(view); ++i) {
        widget_t *button = widget_get_child(widget_get_child(view, i), 0);
        image_base_set_image(widget_get_child(button, 0), (int)i == choice ? "select" : "unselect");
    }
    return 0;
}
int ringnav_keylock_rows(widget_t *win) {
    widget_t *view = win ? widget_lookup(win, "scroll_view_keylock", 1) : 0;
    if (!view) return 0;
    widget_destroy_children(view);
    int choice = lock_choice();
    for (int i = 0; i < 4; ++i) {
        widget_t *label =
            list_row(view, i == choice ? "select" : "unselect", lock_pick, (void *)(long)i);
        widget_set_text_utf8(label, tr(lock_names[i]));
    }
    return 0;
}
/***************************************************************************************************
 * Q2 Pod settings and settings pages
 **************************************************************************************************/

/* Power's Charge limit and Wake (docs/internals.md#charge-limit, #wake), Q2POD CHARGELIMIT and
 * WAKEDOUBLE in config.ini, Display's Artist albums
 * (ARTISTCF), Playback's Year order (YEAROLD, coverflow.c's year ranks) and Artists, which
 * is stock's own PLAYSET ARTISTTYPE (artist_type, the artist page's switch;
 * docs/internals.md#album-artists), and Bluetooth's Resume on connect (RESUME, so a missing key
 * holds playback; docs/internals.md#resume-on-connect), and the Lock screen's Clock (LOCKCLOCK,
 * lockscreen.c; docs/internals.md#lock-screen), and Playback's Artist album order (ARTISTAZ), and
 * Power's Volume guard (VOLGUARD, playback.c's wheel_guard; docs/internals.md#volume-guard), and
 * Display's Hold Return (HOLDRETURN, compact_now_playing; docs/ipod.md#hold-return), and Power's
 * Standby limit (STANDBYLIMIT, ringnav_standby; docs/internals.md#standby-limit), and Bluetooth's
 * Control Device Volume (BTVOLLINK, bt_audio_ready; docs/internals.md#headset-controls-and-volume),
 * and Power's Smart Wi-Fi (SMARTWIFI, smart_poll; docs/internals.md#smart-wi-fi), and Display's
 * Fast Navigation (BIGLIBRARY, Cover Flow's letters; docs/internals.md#coverflow-thumb) and
 * Playlist View (PLAYLISTCF).
 */
/* Bluetooth's Control Device Volume on: the Q2's volume is the device's own (bt_audio_ready). */
static int bt_vol_link __attribute__((section(".scratch")));
/* Bluetooth's Receive Audio (BTRECEIVE), on unless the key is 0: headset.c headset_bt_service. */
static int bt_receive __attribute__((section(".scratch")));
/* Appearance's Hide Hi-Res (HIDEHIRES): Library's row, gone at its next open (home.c
 * ringnav_localmusic). */
static int hide_hires __attribute__((section(".scratch")));
/* Display's Log Failed Artwork (CFARTLOG): coverflow.c build_art. */
static int cf_art_log __attribute__((section(".scratch")));
/* Display's Hide Duplicate Albums and Hide Duplicate Songs (CFDUPALBUMS, CFDUPSONGS): coverflow.c
 * music_albums and coverflow_cover_tracks. */
static int cf_dups[2] __attribute__((section(".scratch")));
/* The Lock Screen's Layout, Background, Classic Slider, Return Unlocks and Wheel Unlocks
 * (LOCKLAYOUT, LOCKGROUND, LOCKSLIDER, LOCKRETURN, LOCKWHEEL): lockscreen.c and lock_glance.c read
 * them as each lock window opens, Return Unlocks at each Return and Wheel Unlocks at each tick. */
static int lock_rows[5] __attribute__((section(".scratch")));
static const struct {
    int *value;
    const char *key;
} pods[] = { { &st.charge_limit, "CHARGELIMIT" },
             { &st.wake_double, "WAKEDOUBLE" },
             { &st.artist_cf, "ARTISTCF" },
             { &st.year_old, "YEAROLD" },
             { 0, 0 },
             { &st.resume, "RESUME" },
             { &st.lock_clock, "LOCKCLOCK" },
             { &st.artist_az, "ARTISTAZ" },
             { &wheel_guard, "VOLGUARD" },
             { &st.hold_home, "HOLDRETURN" },
             { &st.standby_limit, "STANDBYLIMIT" },
             { &bt_vol_link, "BTVOLLINK" },
             { 0, 0 },
             { 0, 0 },
             { &st.eq_output, "EQOUTPUT" },
             { 0, 0 },
             { 0, 0 },
             { &st.smart_wifi, "SMARTWIFI" },
             { 0, 0 },
             { 0, 0 },
             { &st.big_library, "BIGLIBRARY" },
             { &st.playlist_cf, "PLAYLISTCF" },
             { &st.scan_durations, "SCANDURATIONS" },
             { &st.cf_position, "CFPOSITION" },
             { &st.hide_folder, "HIDEFOLDER" },
             { 0, 0 },
             { &hide_hires, "HIDEHIRES" },
             { &bt_receive, "BTRECEIVE" },
             { &cf_art_log, "CFARTLOG" },
             { &cf_dups[0], "CFDUPALBUMS" },
             { &cf_dups[1], "CFDUPSONGS" },
             { &sr_setting, "SAMPLERATE" },
             { &lock_rows[0], "LOCKLAYOUT" },
             { &lock_rows[1], "LOCKGROUND" },
             { &lock_rows[2], "LOCKSLIDER" },
             { &lock_rows[3], "LOCKRETURN" },
             { &lock_rows[4], "LOCKWHEEL" } };
_Static_assert(sizeof pods / sizeof *pods == POD_COUNT, "a pods row per row");
/* a row's choices: Artist albums and the lock screen's Background three, Standby limit four,
 * every other row two */
static int pod_choices(unsigned i) {
    return i == POD_ARTIST_CF || i == POD_LOCKGROUND ? 3 : i == POD_STANDBY ? 4 : 2;
}
void pod_settings(void) {
    if (st.pod_read) return;
    for (unsigned i = 0; i < sizeof pods / sizeof *pods; ++i)
        if (pods[i].key) /* Artist albums defaults to Coverflow, Receive Audio and Return
                            Unlocks to On */
            *pods[i].value =
                config_value("Q2POD", pods[i].key, pod_choices(i),
                             i == POD_ARTIST_CF || i == POD_BT_RECEIVE || i == POD_LOCKRETURN);
    st.pod_read = 1;
}
/* A pod_rows row's value (POD_*, one with a pods entry), read once from config.ini. */
int pod_value(int i) {
    pod_settings();
    return *pods[i].value;
}
/* Advanced EQ's row. Turned off, what plays stays. */
void ringnav_eq_output_toggle(void) {
    pod_settings();
    st.eq_output = !st.eq_output;
    write_int_config(st.eq_output, "Q2POD", "EQOUTPUT");
    if (!st.eq_output) eq_output_forget();
}
/* read_artistype_value (a Library list's or artist page's init) and boot (playback.c
 * ringnav_bootmode): Artists as stock reads it, PLAYSET ARTISTTYPE, but Album Artist when no choice
 * is saved; stock writes the key only when Artists or the artist page's switch toggles. */
void ringnav_read_artistype(void) {
    I(artist_type, 0) = config_value("PLAYSET", "ARTISTTYPE", 2, 1);
}
/* checkBluetoothStatus' player_save_start(0) once a headset's A2DP comes up (tools/build.py
 * BT_CONNECT_START): player_save_stop stopped the queue, and stock restarts it unpaused, so a
 * paused queue plays, and a stopped one starts over. Resume on connect off (the default): a queue
 * that was playing goes on, a paused one comes back paused, and nothing else starts. */
int ringnav_bt_connect_start(int pause) {
    if (pod_value(POD_RESUME)) return player_save_start(pause);
    int saved = mclGetSavePlayStatus(); /* 2 playing, 3 paused */
    return saved == 2 || saved == 3 ? player_save_start(saved == 3) : 0;
}
/* Standby limit's hours per choice: pod_text's row and ringnav_standby (system.c) sleep by it. */
const unsigned standby_hours[] = { 0, STANDBY_LIMIT_1, STANDBY_LIMIT_2, STANDBY_LIMIT_3 };
static void pod_text(int i) {
    static const char *const names[][4] = {
        { N_("Charge Limit (%u%%)") },
        { N_("Wake: Single Press"), N_("Wake: Double Press") },
        { N_("Artist View: Grid"), N_("Artist View: Cover Flow"), N_("Artist View: List") },
        { N_("Year Order: Newest First"), N_("Year Order: Oldest First") },
        { N_("Artists: Artist"), N_("Artists: Album Artist") },
        { N_("Resume on Connect") },
        { N_("Clock: Standard"), N_("Clock: Large") },
        { N_("Artist Album Order: Year"), N_("Artist Album Order: A–Z") },
        { N_("Volume Guard") },
        { N_("Hold Return: Recent"), N_("Hold Return: Home") },
        { N_("Standby Limit: Off"), N_("Standby Limit: %u h"), N_("Standby Limit: %u h"),
          N_("Standby Limit: %u h") },
        { N_("Control Device Volume") },
        { 0 }, /* Sort's from coverflow.c */
        { N_("Refresh Cover Flow") },
        { 0 }, /* EQ per Output: a switch */
        { N_("Key Tone") },
        { N_("In-Vehicle Mode") },
        { N_("Smart Wi-Fi") },
        { N_("Enlarged Album Art") },
        { N_("Folder Album Cover") },
        { N_("Fast Navigation") },
        { N_("Playlist View: List"), N_("Playlist View: Cover Flow") },
        { N_("Scan Song Durations") },
        { N_("Position Bar") },
        { N_("Hide Folder") },
        { N_("Album View: List"), N_("Album View: Grid") },
        { N_("Hide Hi-Res") },
        { N_("Receive Audio") },
        { N_("Log Failed Artwork") },
        { N_("Hide Duplicate Albums") },
        { N_("Hide Duplicate Songs") },
        { N_("Show Sample Rate") },
        { N_("Layout: Default"), N_("Layout: At a Glance") },
        { N_("Background: Cover Colour"), N_("Background: Plain"),
          N_("Background: Blurred Cover") },
        { N_("Classic Slider") },
        { N_("Return Unlocks") },
        { N_("Wheel Unlocks") },
    };
    _Static_assert(sizeof names / sizeof *names == POD_COUNT, "a names entry per row");
    if (i == POD_CF_SORT) { /* the Sort card's words, as Cover Flow's page holds the row */
        widget_set_text_utf8(st.pod_label[i], coverflow_sort_name());
        return;
    }
    int v = i == POD_ARTISTS       ? I(artist_type, 0) == 1
            : i == POD_ALBUM_GRID  ? I(album_modetype, 0) == 1
            : i == POD_KEYTONE     ? g_keytone_flag != 0
            : i == POD_CARMODE     ? g_carmode != 0
            : i == POD_COVERMODE   ? g_bigcovermode == 1
            : i == POD_FOLDERCOVER ? g_foldercover_flag != 0
            : pods[i].value        ? *pods[i].value
                                   : 0;
    const char *toggle = names[i][0] && !names[i][1] && i != POD_CF_REFRESH ? tr(names[i][0]) : 0;
    char room[128];
    const char *text = toggle ? toggle : tr(names[i][v]);
    if (i == POD_CHARGE || (i == POD_STANDBY && v))
        tk_snprintf(room, sizeof room, text, i == POD_CHARGE ? CHARGE_STOP : standby_hours[v]),
            text = room;
    if (toggle)
        list_toggle(st.pod_label[i], text, v);
    else
        widget_set_text_utf8(st.pod_label[i], text);
    /* two or three plain choices: the segmented capsule's (paint_value), each one's value */
    unsigned n = 0, at = 0;
    while (n < 4 && names[i][n] && !strstr(names[i][n], "%")) ++n;
    char segs[160];
    for (unsigned j = 0; !toggle && n >= 2 && n <= 3 && !names[i][n] && j < n; ++j) {
        const char *t = strstr(tr(names[i][j]), ": ");
        for (t = t ? t + 2 : ""; *t && at < sizeof segs - 2; ++t) segs[at++] = *t;
        segs[at++] = j + 1 < n ? 0x1f : 0;
    }
    if (at) widget_set_prop_str(st.pod_label[i], SEGS_PROP, segs);
    /* Stock's rows, so stock's translations */
    if (i == POD_KEYTONE) widget_set_tr_text(st.pod_label[i], "system_keytone");
    if (i == POD_CARMODE) widget_set_tr_text(st.pod_label[i], "system_carmode");
    if (i == POD_COVERMODE) widget_set_tr_text(st.pod_label[i], "playset_covermode");
    if (i == POD_FOLDERCOVER) widget_set_tr_text(st.pod_label[i], "playset_foldercover");
}
/* Centre or tap toggles and saves. Charge limit takes effect on the next UI loop pass
 * (power_poll), Smart Wi-Fi within SMART_POLL_MS; Artists on the next load of an artist list, as
 * the artist page's switch does; Album View at Albums' next open, or at once on one that is open;
 * Fast Navigation's letters at the next spin, its half copies at Cover Flow's next idle pass;
 * Standby limit at the next Standby; Sort and Refresh Coverflow at Coverflow's next open
 * (coverflow.c), Refresh with a toast, as it changes nothing in view. */
/* A row of four or more choices opens them as the kit's choice sheet (queue_menu.c choice_sheet):
 * Cover Flow's Sort and Standby Limit; the pick sets it as a press would have stepped to it. */
static const char *choice_names[8] __attribute__((section(".scratch")));
static char choice_room[4][48] __attribute__((section(".scratch")));
static void sort_pick(int k) {
    coverflow_sort_pick(k);
    pod_text(POD_CF_SORT);
}
static void standby_pick(int k) {
    *pods[POD_STANDBY].value = k;
    write_int_config(k, "Q2POD", pods[POD_STANDBY].key);
    pod_text(POD_STANDBY);
}
static int pod_sheet(int i) {
    if (i == POD_CF_SORT) {
        int n = coverflow_sorts(choice_names, 8);
        return choice_sheet(tr("Sort"), choice_names, n, coverflow_sort_index(), sort_pick);
    }
    if (i != POD_STANDBY) return 0;
    for (int k = 0; k < 4; ++k) {
        if (k)
            tk_snprintf(choice_room[k], sizeof choice_room[k], tr("%u h"), standby_hours[k]);
        else
            tk_snprintf(choice_room[k], sizeof choice_room[k], "%s", tr("Off"));
        choice_names[k] = choice_room[k];
    }
    return choice_sheet(tr("Standby Limit"), choice_names, 4, *pods[i].value, standby_pick);
}
static int pod_click(void *ctx, event_t *event) {
    int i = (int)(long)ctx;
    pod_settings();
    if (pod_sheet(i)) return 0; /* the pick sets it */
    if (i == POD_CF_SORT)
        coverflow_sort_step();
    else if (i == POD_CF_REFRESH) {
        coverflow_refresh_art();
        toast(tr("Cover Flow rebuilds artwork next time"));
    } else if (i == POD_ARTISTS) {
        int v = I(artist_type, 0) != 1;
        I(artist_type, 0) = v;
        write_int_config(v, "PLAYSET", "ARTISTTYPE");
    } else if (i == POD_ALBUM_GRID) {
        album_view_toggle();
    } else if (i == POD_KEYTONE) {
        g_keytone_flag = !g_keytone_flag;
        write_int_config(g_keytone_flag, "SYSSET", "KEYTONE");
        /* Click With Headphones, built just after this row on Controls, shows while it is on. */
        widget_t *item = P(P(st.setting_label[SETTING_KEYTONEHP], W_PARENT), W_PARENT);
        widget_set_visible(item, g_keytone_flag != 0, 0);
        widget_layout(P(item, W_PARENT));
    } else if (i == POD_CARMODE) {
        g_carmode = !g_carmode;
        write_int_config(g_carmode, "SYSSET", "CARMODE");
        g_carmode_state = 0;         /* as stock's row (0x4d3530) */
    } else if (i == POD_COVERMODE) { /* these two as stock's rows (0x4c0714) */
        g_bigcovermode = g_bigcovermode != 1;
        write_int_config(g_bigcovermode, "PLAYSET", "COVERMODE");
    } else if (i == POD_FOLDERCOVER) {
        g_foldercover_flag = !g_foldercover_flag;
        write_int_config(g_foldercover_flag, "PLAYSET", "FOLDERCOVER");
    } else {
        int *value = pods[i].value;
        *value = (*value + 1) % pod_choices(i);
        write_int_config(*value, "Q2POD", pods[i].key);
        if (i == POD_SCAN_DURATIONS && !*value) durations_cancel();
        if (i == POD_CF_POSITION) coverflow_position_reset();
        if (i == POD_HIDE_FOLDER) coverflow_home_layout();
        if (i == POD_SAMPLERATE) sr_forget(); /* the bar's next paint reads again */
        /* Layout: the Lock Screen page's rows again (Clock is Default's); the next lock window
         * takes it */
        if (i == POD_LOCKLAYOUT) lockscreen_layout_turned(window_of(st.pod_label[i]));
        st.charge_at = 0;
        /* Control Device Volume: off, stock's gain back at once; on, bt_volume_poll's next pass
         * sends the Q2's level to the device. */
        if (i == POD_BT_LINK && mclGetOutputWay() == 1)
            headset_volume_reset(), device_set_volume(g_volume, 0);
        /* Receive Audio: the direction at the next link, bluealsa's sink at Bluetooth's next on */
        if (i == POD_BT_RECEIVE) toast(tr("Turn Bluetooth off and on to apply"));
    }
    pod_text(i);
    return 0;
}
void pod_rows(widget_t *win, const char *view_name, int first, int n, const char *const *icons) {
    widget_t *view = win ? widget_lookup(win, view_name, 1) : (void *)0;
    pod_settings();
    for (int i = 0; view && i < n; ++i) {
        st.pod_label[first + i] = list_row(view, icons[i], pod_click, (void *)(long)(first + i));
        pod_text(first + i);
    }
}

/* systemset_powermanager_page_init and playset_playset_page_init: stock builds its rows, then
 * these follow in the same widgets and styles (list_row), with the value in the label. */
int ringnav_powermanager(widget_t *win, void *ctx) {
    static const char *const icons[] = { "usb_chargeswitch", "system_powermanager",
                                         "system_carmode", "wifiset_wifi" };
    int result = stock_power_trampoline(win, ctx);
    pod_rows(win, "scroll_view_powermanager", POD_STANDBY, 1,
             icons + 1); /* beside stock's Standby */
    pod_rows(win, "scroll_view_powermanager", POD_CHARGE, 1, icons);
    widget_t *view = win ? widget_lookup(win, "scroll_view_powermanager", 1) : (void *)0;
    usb_charge_row(win, view);
    sleep_row(win); /* stock's Sleep Timer row, its time left */
    pod_rows(win, "scroll_view_powermanager", POD_SMART_WIFI, 1, icons + 3);
    pod_rows(win, "scroll_view_powermanager", POD_CARMODE, 1, icons + 2);
    if (view) /* battery.c's page */
        widget_set_text_utf8(list_row_into(view, "system_powermanager", battery_history, 0),
                             tr("Battery History"));
    return result;
}
/* The Bluetooth page's list (stock's local builder, btmenu_rows), rebuilt whole on every search and
 * link change: its rows, five with Bluetooth on (one, the switch, off), then the device lists.
 * With Bluetooth on, Resume on connect, Control Device Volume and Receive Audio follow the fourth,
 * Bluetooth Headset Volume Control (bt_adjvol), each time, iconless and 78 high as stock's rows. */
int ringnav_btrows(widget_t *win, void *ctx) {
    static const char *const icons[] = { 0 };
    int result = stock_btrows_trampoline(win, ctx);
    if (!g_bluetoothflag) return result;
    pod_rows(win, "scroll_view_bluetooth", POD_RESUME, 1, icons);
    pod_rows(win, "scroll_view_bluetooth", POD_BT_LINK, 1, icons);
    pod_rows(win, "scroll_view_bluetooth", POD_BT_RECEIVE, 1, icons);
    widget_t *view = win ? widget_lookup(win, "scroll_view_bluetooth", 1) : (void *)0;
    unsigned n = view ? widget_count_children(view) : 0;
    if (n < 3) return result;
    for (unsigned k = 0; k < 3; ++k) {
        widget_t *row = widget_get_child(view, n - 3 + k);
        widget_resize(row, I(row, W_W), 78);
        widget_restack(row, 4 + k);
    }
    return result;
}
/* A settings list's rows, stock's (in its table's order, each button named by its place there,
 * which its click looks up, so order is free) and then ours, restacked into order; any other count
 * is left as built. */
static void reorder(widget_t *view, const unsigned char *order, unsigned n) {
    widget_t *rows[32];
    if (!view || n > sizeof rows / sizeof *rows || widget_count_children(view) != n) return;
    for (unsigned i = 0; i < n; i++) rows[i] = widget_get_child(view, i);
    for (unsigned i = 0; i < n; i++) widget_restack(rows[order[i]], i);
}

/* A section's label row at row at of view (the kit's, design/tether-settings.html): SECTION_H
 * high, its name in t3 capitals (list_paint.c paint_section); no click, so the wheel passes it
 * (collect). After reorder, which counts the rows it was given. */
static void section(widget_t *view, unsigned at, const char *name) {
    widget_t *item = list_item_create(view, 0, 0, 375, SECTION_H);
    if (!item) return;
    widget_use_style(item, "s_listitem_black");
    widget_set_prop_str(item, SECTION_PROP, name);
    widget_restack(item, at);
}

/* Sound: everyday listening, what plays next, level, channels, then specialist output controls.
 * Stock's rows 0-10 (ringnav_audioset drops its Volume and Album Display and Folder skip), then
 * ours as built. */
static const unsigned char playset_order[] = {
    3 /* Play Mode */,      2 /* EQ */,           7 /* Gapless */,
    11 /* Crossfade */,     6 /* Memory play */,  12 /* Resume Songs */,
    8 /* Require Output */, 0 /* Gain */,         9 /* ReplayGain */,
    15 /* Max Volume */,    16 /* Default Vol */, 10 /* Balance */,
    13 /* Mono Audio */,    14 /* Swap L/R */,    1 /* Filters */,
    4 /* DSD Output */,     5 /* USB Audio */,
};
/* Library: stock's Folder skip (0), then ours as built: the artists' rows, the folders', what the
 * Library hides, and Cover Flow's page. */
static const unsigned char library_order[] = {
    2 /* Artists */,     6 /* Album View */,  3 /* Artist album order */, 1 /* Year order */,
    4 /* Folder Root */, 0 /* Folder skip */, 5 /* Folder art */,         7 /* Hide Folder */,
    8 /* Hide Hi-Res */, 9 /* Cover Flow */,
};
/* Stock's System page is two of Home's settings categories (ringnav_systemset): Connections, its
 * Wireless and Network rows alone, and System, device maintenance with About last. Stock's
 * Wheel Function, In-Vehicle, General and System stay hidden, its page left whole: the wheel is
 * Q2 Pod's (tools/build.py WHEEL_MODE), Power and Controls have In-Vehicle's, Key tone's and
 * Buttons lock's rows (pod_click, and the keylock page row), and the rows stock moved to System
 * are here, as they were. Display is Home's own category. */
static const unsigned char sysset_order[] = {
    1 /* Wireless: Connections' */,
    2 /* Network: Connections' */,
    3 /* Display, hidden: Home's Display */,
    4 /* Power */,
    9 /* Date and time */,
    0 /* Language, with a language pack */,
    10 /* Update */,
    11 /* Reset */,
    5 /* Wheel Function, hidden */,
    6 /* In-Vehicle, hidden */,
    7 /* General, hidden */,
    8 /* System, hidden */,
    12 /* About */,
};

/* Folder Root (Q2POD FOLDERROOT): the card's top-level folder Home's Folder opens in, "" the card
 * itself; name holds 256. toolsReadConfig leaves name alone for a missing key and empty default.
 * ponytail: names over ROOT_MAX bytes or with an edge space are not offered: stock's config.ini
 * line (toolsWriteConfig's 257-byte sprintf, toolsReadConfig's 255-byte fgets, then trimmed) can't
 * keep them. */
#define ROOT_MAX 200
static void root_read(char *name) {
    name[0] = 0;
    toolsReadConfig("/mnt/data/config.ini", "Q2POD", "FOLDERROOT", name, "");
}
/* The card's next top-level folder after name, in name order (case aside, as FAT and exFAT hold
 * no two names differing only so; no dot-folders): the first after "", "" (the card) after the
 * last. d_type 0: as media_find. */
static void root_next(char *name) {
    char next[256] = "";
    void *dir = opendir("/mnt/mmc");
    for (struct dirent *e; dir && (e = readdir(dir));) {
        const char *d = e->d_name;
        unsigned n = strlen(d);
        if ((e->d_type != 4 && e->d_type) || d[0] == '.' || d[0] == ' ' || d[n - 1] == ' ' ||
            n > ROOT_MAX)
            continue;
        if (strcasecmp(d, name) > 0 && (!next[0] || strcasecmp(d, next) < 0))
            memcpy(next, d, n + 1);
    }
    if (dir) closedir(dir);
    memcpy(name, next, 256);
}
/* The saved root's folder into path (265 bytes), 0 when there is none to open. */
int root_dir(char *path) {
    char name[256];
    unsigned info[36];
    root_read(name);
    tk_snprintf(path, 265, "/mnt/mmc/%s", name);
    return name[0] && name[0] != '.' && !strrchr(name, '/') && !__xstat(3, path, info) &&
           (info[5] & 0170000) == 0040000;
}
static void root_text(const char *name) {
    char t[320];
    if (name[0]) tk_snprintf(t, sizeof t, tr("Folder Root: %s"), name);
    widget_set_text_utf8(st.root_label, name[0] ? t : tr("Folder Root: Card"));
}
/* Centre or tap: the next root, saved; Folder opens there from its next visit. */
static int root_click(void *ctx, event_t *event) {
    char name[256];
    root_read(name);
    root_next(name);
    toolsWriteConfig("/mnt/data/config.ini", "Q2POD", "FOLDERROOT", name);
    root_text(name);
    return 0;
}

/* A row that opens the stock page ctx names, as stock's own rows do. */
int to_page(void *ctx, event_t *event) {
    navigator_to((const char *)ctx);
    return 0;
}
/* Playback's Library & Folders opens stock's page again (as Display's sub-pages do) with only the
 * library rows: stock's Folder skip (12) kept, its others dropped. The main page drops it instead,
 * and stock's Volume and Album Display (11): that page's four rows are here as they were, Max
 * Volume, Default Volume and Enlarged Album Art on Playback and Folder Album Cover on Library &
 * Folders, opening stock's pages and flipping stock's switches (pod_click). Each page builds only
 * its own rows, so a row's kept label is its page's. */
static int playset_sub __attribute__((section(".scratch")));
static int sysset_sub __attribute__((section(".scratch")));
/* win's title, its toolbar's first child (the header draws it) */
static void set_title(widget_t *win, const char *text) {
    widget_t *nav = widget_lookup(win, "view_navbar", 1),
             *title = nav ? widget_get_child(nav, 0) : (void *)0;
    if (title) widget_set_text_utf8(title, text);
}
/* Home's settings categories that stock doesn't open (coverflow_home.c, tools/ipod.py HOME_SETS):
 * Library, Playback's page again with the library's rows; Display, stock's display page;
 * Controls, its Controls page; Connections, System's page with Wireless and Network alone. Sound
 * and System are stock's own rows. */
int settings_open(void *ctx, event_t *event) {
    switch ((int)(long)ctx) {
    case SETTINGS_LIBRARY:
        playset_sub = 1;
        navigator_to("playset/playset_page");
        playset_sub = 0;
        return 0;
    case SETTINGS_DISPLAY:
        return display_open((void *)0, event);
    case SETTINGS_CONTROLS:
        return display_open((void *)DISPLAY_CONTROLS, event);
    default:
        sysset_sub = 1;
        navigator_to("systemset/sysset_page");
        sysset_sub = 0;
        return 0;
    }
}
int ringnav_audioset(widget_t *win, void *ctx) {
    static const char *const icons[] = { "playset_covermode", "playset_folderjump" },
                             *const cover_icons[] = { "playset_covermode", "playset_foldercover" };
    int sub = playset_sub, result = stock_audioset_trampoline(win, ctx);
    widget_t *view = win ? widget_lookup(win, "scroll_view_playset", 1) : (void *)0;
    if (!view) return result;
    for (int i = (int)widget_count_children(view); i-- > 0;)
        if (sub ? i != 12 : i >= 11) widget_destroy(widget_get_child(view, (unsigned)i));
    if (sub) {
        static const char *const hide_icons[] = { "playset_folderjump" };
        set_title(win, tr("Library"));
        pod_rows(win, "scroll_view_playset", POD_YEAR_OLD, 2, icons);
        pod_rows(win, "scroll_view_playset", POD_ARTIST_AZ, 1, icons);
        char name[256];
        root_read(name);
        st.root_label = list_row(view, "playset_folderjump", root_click, 0);
        root_text(name);
        pod_rows(win, "scroll_view_playset", POD_FOLDERCOVER, 1, cover_icons + 1);
        pod_rows(win, "scroll_view_playset", POD_ALBUM_GRID, 1, icons); /* under Artists */
        pod_rows(win, "scroll_view_playset", POD_HIDE_FOLDER, 1, hide_icons);
        pod_rows(win, "scroll_view_playset", POD_HIDE_HIRES, 1, hide_icons);
        widget_set_text_utf8(
            list_row_into(view, "playset_covermode", display_open, (void *)DISPLAY_COVERFLOW),
            tr("Cover Flow"));
        reorder(view, library_order, sizeof library_order);
        section(view, 4, tr("Folders"));
        section(view, 0, tr("Artists"));
        return result;
    }
    set_title(win, tr("Sound"));
    xfade_row(list_row_into(view, "playset_gapless", xfade_open, (void *)0));  /* crossfade.c */
    xfade_gapless_row(view);                                                   /* crossfade.c */
    resume_row(list_row_into(view, "playset_memplay", xfade_open, (void *)2)); /* crossfade.c */
    mono_row(list_row(view, "playset_balance", mono_click, 0));
    swap_row(list_row(view, "playset_balance", swap_click, 0));
    widget_set_tr_text(
        list_row_into(view, "playset_maxvol", to_page, (void *)"playset/maxvol_page"),
        "playset_maxvol");
    widget_set_tr_text(
        list_row_into(view, "playset_bootvol", to_page, (void *)"playset/bootvol_page"),
        "playset_bootvol");
    reorder(view, playset_order, sizeof playset_order);
    if (widget_count_children(view) == sizeof playset_order) { /* as reordered */
        section(view, 14, tr("Output"));
        section(view, 12, tr("Channels"));
        section(view, 7, tr("Level"));
        section(view, 4, tr("Resume"));
        section(view, 0, tr("Listening"));
    }
    return result;
}

/***************************************************************************************************
 * Display, themes and System
 **************************************************************************************************/

void setting_text(int i) {
    static const char *const toggles[] = { 0, N_("Smart Awake"), N_("Click With Headphones"),
                                           N_("Single Press Scrub") }; /* [SETTING_*] */
    char text[192];
    if (i != SETTING_SHORTCUT) {
        list_toggle(st.setting_label[i], tr(toggles[i]), *setting_values[i]);
        return;
    }
    if (shortcut() == SHORTCUT_NONE)
        tk_snprintf(text, sizeof text, "%s", tr("Shortcut: None"));
    else
        tk_snprintf(text, sizeof text, tr("Shortcut: %s"), tr(ipod_home_shortcut()));
    widget_set_text_utf8(st.setting_label[i], text);
}

int settings_list(widget_t *w) {
    return w && !tk_strcmp(widget_get_type(w), "list_view") && !I(w, ROW_HEIGHT) &&
           I(w, LIST_DEFAULT_ITEM_HEIGHT) == geom_val(V_SET_ROW);
}
/* Whether w's window shows stock's toolbar. A set whose stock_row is its set_row (Tether's) gives
 * stock's own list pages (Update Library, More) settings rows under it, which keeps their title. */
static int under_toolbar(widget_t *w) {
    while (w && tk_strcmp(widget_get_type(w), "window")) w = P(w, W_PARENT);
    widget_t *nav = w ? widget_lookup(w, "view_navbar", 0) : (void *)0;
    return nav && widget_get_visible(nav);
}

/* A settings list at the theme's set_top; one under a toolbar stays where its page put it. */
void settings_layout(widget_t *list) {
    int y = theme()->set_top;
    if (!under_toolbar(list) && I(list, W_Y) != y)
        widget_move_resize(list, I(list, W_X), y, I(list, W_W), I(list, W_H));
}

static int display_sub __attribute__((section(".scratch")));
int display_open(void *ctx, event_t *event) {
    display_sub = (int)(long)ctx;
    navigator_to("systemset/display_page");
    display_sub = 0;
    return 0;
}

/* Centre or tap: Shortcut opens its picker; a switch turns and is saved, drawn at its next paint.
 */
static int setting_click(void *ctx, event_t *event) {
    int i = (int)(long)ctx;
    if (i == SETTING_SHORTCUT) return display_open((void *)DISPLAY_SHORTCUT, event);
    int *value = setting_values[i];
    *value = !*value;
    write_int_config(*value, "IPOD", setting_key(i));
    setting_text(i);
    return 0;
}

/* The info page's Genre line: stock's centred label would clip a long value at both ends, and
 * stock's np_info rewrites it every 250 ms, which would reset an animation on it. So it stays
 * hidden as the value source, and a private hscroll_label shows the value, its text set only when
 * that changes. It scrolls in front and lit only: covered,
 * dark or off the page the chain ends, and np_info's next fill restarts it. Stock measures text_w
 * on the first paint, so a new label starts moving on a fill after that.
 * ponytail: not in np_animating, so once idle its 50 ms step waits for the loop's slower passes;
 * add it there if that looks bad, at the cost of the loop's fast pace while it moves. */
#define GENRE_SCROLL "ringnav_genre_scroll"
#define MARQUEE_MS 50 /* its step and its px */
#define MARQUEE_PX 2
static int genre_over(void) {
    widget_t *s = st.genre_label;
    if (!s || !g_backlight_status || window_manager_get_top_window(window_manager()) != st.np_win ||
        widget_get_prop_int(st.np_slide, "value", 0) != 2) /* view_info */
        return 0;
    return I(s, HSCROLL_TEXT_W) + 4 - I(s, W_W); /* stock's two 2 px margins, as marq_moved */
}
static int genre_step(const void *info) {
    st.genre_timer = 0;
    int over = genre_over();
    if (over <= 0) return 0;
    int end = st.genre_off >= over;
    st.genre_off = end ? 0 : st.genre_off + MARQUEE_PX > over ? over : st.genre_off + MARQUEE_PX;
    hscroll_label_set_xoffset(st.genre_label, st.genre_off);
    st.genre_timer = timer_add(genre_step, (void *)0,
                               end || st.genre_off >= over ? MARQUEE_HOLD_MS : MARQUEE_MS);
    return 0;
}
static void genre_fill(widget_t *win, widget_t *label, const char *text) {
    widget_t *s = widget_lookup(win, GENRE_SCROLL, 1);
    if (!s) {
        s = hscroll_label_create(P(label, W_PARENT), I(label, W_X), I(label, W_Y), I(label, W_W),
                                 I(label, W_H));
        if (!s) return;
        widget_set_name(s, GENRE_SCROLL);
        widget_use_style(s, "s_scrlabel_white16c");
        hscroll_label_set_only_focus(s, 1); /* no stock timer: genre_step moves it */
        widget_set_visible(label, 0, 0);
    }
    char old[1024 + 64 + 8]; /* ringnav_np_info's out */
    int same = !widget_get_text_utf8(s, old, sizeof old) && !strcmp(old, text);
    if (!same) {
        widget_set_text_utf8(s, text);
        st.genre_off = 0;
        hscroll_label_set_xoffset(s, 0);
    }
    if (win != st.np_win) return;
    st.genre_label = s;
    if (!same) stop_timer(&st.genre_timer); /* the new text holds at its start */
    if (!st.genre_timer && genre_over() > 0)
        st.genre_timer = timer_add(genre_step, (void *)0, MARQUEE_HOLD_MS);
}
/* The Restart to apply? confirm: 1 when the user says yes. */
int restart_asked(void) { return confirm_over(tr("Restart to apply?"), tr("Restart"), 0) == 10; }

/* Now Playing's info page: stock (0x53bc78, from its one call, NP_INFO_CALL in tools/build.py)
 * writes "Label:value" lines and the folder alone. Each line gets ": ", a number its unit's space
 * ("35.92 MB", "16-bit", "950 kbps", "44.1 kHz"), the folder its Location label, and an unknown
 * value, en_US's first player_unknown ("Unknown Artist"), reads "Unknown". */
int ringnav_np_info(widget_t *win) {
    static const char *const names[] = { "label_album", "label_genre",  "label_size",
                                         "label_year",  "label_encode", "label_bits",
                                         "label_kbps",  "label_sample", "label_location" },
                             *const units[] = {
                                 "", "", " MB", "", "", "-bit", " kbps", " kHz", ""
                             };
    int result = np_info(win);
    char where[64] = "";
    getFormatString("player_location", where, sizeof where);
    const char *loc =
        *where && *where != '(' ? where : tr("Location"); /* a missing string reads "(key)" */
    for (unsigned i = 0; i < sizeof names / sizeof *names; ++i) {
        widget_t *label = win ? widget_lookup(win, names[i], 1) : (void *)0;
        char s[1024], out[1024 + sizeof where + 8];
        if (!label || widget_get_text_utf8(label, s, sizeof s) || !*s) continue;
        const char *name = s, *v = s, *colon = s;
        while (*colon && *colon != ':') ++colon;
        int n = (int)(colon - s);
        if (i == 8 && !tk_str_start_with(s, loc)) /* the bare folder */
            name = loc, n = (int)strlen(loc);
        else if (*colon)
            v = colon + 1;
        else
            continue;
        while (*v == ' ') ++v;
        if (!strcmp(v, "Unknown Artist")) v = tr("Unknown");
        const char *unit = *units[i] ? units[i] + 1 : units[i];
        int len = (int)strlen(v), u = (int)strlen(unit);
        int split = u && len > u && !strcmp(v + len - u, unit) && v[len - u - 1] >= '0' &&
                    v[len - u - 1] <= '9';
        tk_snprintf(out, sizeof out, "%.*s: %.*s%s", n, name, split ? len - u : len, v,
                    split ? units[i] : "");
        if (i == 1) {
            genre_fill(win, label, out);
            continue;
        }
        if (strcmp(out, s)) widget_set_text_utf8(label, out);
    }
    return result;
}

static void setting_row(widget_t *view, int i) {
    /* [SETTING_*], each its page's category's (tools/ipod.py SET_ICON_KIND): Display's two,
     * Controls' two */
    static const char *const icons[] = { "system_display", "system_display", "system_keytone",
                                         "system_keylock" };
    st.setting_label[i] = list_row(view, icons[i], setting_click, (void *)(long)i);
    setting_text(i);
}

/* systemset_display_page_init: stock builds its four rows (0x4c6b94: a s_listitem_black list_item
 * holding a 335x70 s_btn_listitem button with a 52px icon, a 24px label at x 72 and list_into).
 * Its fourth, Show Navigation Bar, goes: the theme owns the bar and each list's box, so stock's
 * switch is held on (tools/build.py NAV_SHOWN). Display, Home's category: stock's rows, Smart
 * Awake and Night Shift (the brightness icon, opening its slider page, crossfade.c), then
 * Shortcut, Show Sample Rate and Enlarged Album Art. Its sub-pages open stock's page again
 * (display_open) with its stock rows dropped and its own instead: Cover Flow's (the Library's
 * Cover Flow row, and a hold on Home's), Controls (Home's category: the wheel, the buttons and what
 * the buttons do) and the Shortcut's picker. The value rows show it in the label and have no
 * chevron, since they change in place. ponytail: stock's page opened over itself; its own rows'
 * state is never touched on a sub-page. */
int ringnav_display(widget_t *win, void *ctx) {
    static const char *const titles[] = {
        0, 0, N_("Cover Flow"), N_("Controls"), 0, N_("Shortcut")
    };
    static const char *const cf_icons[] = { "playset_covermode", "playset_covermode",
                                            "playset_covermode", "playset_covermode" };
    static const char *const
        hold_icon[] = { "system_keylock" },
        *const tone_icon[] = { "system_keytone" }, *const lock_icon[] = { "system_keylock" },
        *const home_icons[] = { "system_display" }, *const cover_icon[] = { "display_screenlock" };
    static const unsigned char main_order[] = { 0, 1, 3, 4, 2, 5, 6, 7 };
    int sub = display_sub, result = stock_display_trampoline(win, ctx);
    widget_t *view = win ? widget_lookup(win, "scroll_view_display", 1) : (void *)0;
    if (!view) return result;
    if (!sub) {
        widget_destroy(widget_get_child(view, 3)); /* Show Navigation Bar */
        setting_row(view, SETTING_KEEPLIT);
        night_row(list_row_into(view, "display_backlight", xfade_open, (void *)3));
        setting_row(view, SETTING_SHORTCUT);
        pod_rows(win, "scroll_view_display", POD_SAMPLERATE, 1, home_icons);
        pod_rows(win, "scroll_view_display", POD_COVERMODE, 1, cover_icon);
        reorder(view, main_order, sizeof main_order);
        if (widget_count_children(view) == sizeof main_order) section(view, 5, tr("Appearance"));
        return result;
    }
    widget_destroy_children(view);
    widget_t *nav = widget_lookup(win, "view_navbar", 1),
             *title = nav ? widget_get_child(nav, 0) : 0;
    if (title && (unsigned)sub < sizeof titles / sizeof *titles && titles[sub])
        widget_set_text_utf8(title, tr(titles[sub]));
    if (sub == DISPLAY_SHORTCUT) { /* shortcut_pick.c's rows, opened on the chosen one */
        shortcut_rows(view);
        picker_view = view;
        return result;
    }
    if (sub == DISPLAY_COVERFLOW) {
        pod_rows(win, "scroll_view_display", POD_ARTIST_CF, 1, cf_icons);
        pod_rows(win, "scroll_view_display", POD_PL_CF, 1, cf_icons);
        pod_rows(win, "scroll_view_display", POD_CF_SORT, 2, cf_icons + 1);
        pod_rows(win, "scroll_view_display", POD_BIG_LIB, 1, cf_icons + 3);
        pod_rows(win, "scroll_view_display", POD_SCAN_DURATIONS, 1, cf_icons + 3);
        pod_rows(win, "scroll_view_display", POD_CF_POSITION, 1, cf_icons + 3);
        pod_rows(win, "scroll_view_display", POD_CF_DUP_ALBUMS, 1, cf_icons + 3);
        pod_rows(win, "scroll_view_display", POD_CF_DUP_SONGS, 1, cf_icons + 3);
        pod_rows(win, "scroll_view_display", POD_CF_ART_LOG, 1, cf_icons + 3);
        return result;
    }
    wheel_row(list_row_into(view, "system_keylock", xfade_open, (void *)1));
    pod_rows(win, "scroll_view_display", POD_HOLD_HOME, 1, hold_icon);
    setting_row(view, SETTING_SCRUBSINGLE);
    pod_rows(win, "scroll_view_display", POD_KEYTONE, 1, tone_icon);
    setting_row(view, SETTING_KEYTONEHP); /* Click With Headphones shows while Key Tone is on */
    widget_set_visible(P(P(st.setting_label[SETTING_KEYTONEHP], W_PARENT), W_PARENT),
                       g_keytone_flag != 0, 0);
    widget_set_tr_text(
        list_row_into(view, "system_keylock", to_page, (void *)"systemset/keylock_page"),
        "system_keylock");
    pod_rows(win, "scroll_view_display", POD_WAKE, 1, lock_icon);
    pod_rows(win, "scroll_view_display", POD_VOL_GUARD, 1, lock_icon);
    return result;
}

int ringnav_systemset(widget_t *win, void *ctx) {
    int sub = sysset_sub, result = stock_systemset_trampoline(win, ctx);
    widget_t *view = win ? widget_lookup(win, "scroll_view_sysset", 1) : (void *)0;
    if (view) {
        /* Stock's System page's rows and Date & Time, which V1.34 took off this list */
        static const char *const moved[][2] = { { "system_time", "systemset/datetime_page" },
                                                { "system_update", "systemset/fwupdate_page" },
                                                { "system_reset", "systemset/reset_page" },
                                                { "system_about", "systemset/about_page" } };
        for (unsigned i = 0; i < 4; ++i)
            widget_set_tr_text(list_row_into(view, moved[i][0], to_page, (void *)moved[i][1]),
                               moved[i][0]);
        /* Connections: Wireless (1) and Network (2) alone; System: neither, nor Display (3),
         * Home's own, nor stock's hidden four. Language: only while the card has a language
         * pack's tables, which its page lists (language.c); stock's own tables leave Q2 Pod's
         * pages English. */
        for (unsigned i = 0, n = widget_count_children(view); i < n; ++i) {
            int shown = sub ? i == 1 || i == 2 : i > 3 && (i < 5 || i > 8);
            if (!i && !sub) shown = language_offered();
            if (!shown) widget_set_visible(widget_get_child(view, i), 0, 0);
        }
        if (sub) set_title(win, tr("Connections"));
    }
    reorder(view, sysset_order, sizeof sysset_order);
    return result;
}
