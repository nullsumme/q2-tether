/* The Tether link's side in demo (docs/internals.md#tether-link): the Sync tile starts q2link
 * (src/helpers/link.c) and stops it, Smart Wi-Fi keeps the radio up while it runs (smart_wifi.c
 * smart_needed), and power_poll's link_poll reads what it says in LINK_STATE: the tile's line, and
 * a desktop's pairing code, shown in a confirm until the pairing ends; its Cancel or Return cancels
 * it (SIGUSR1), its OK only hides it. demo writes the battery and the player into LINK_UI for the
 * link's status call. q2link ends by itself 5 minutes after its last request; the tile then says
 * Off again. Auto sync (link_auto): on the charger, once an hour, the link runs for 10 minutes
 * (q2link --auto, which runs only on a network a paired desktop talked to it on), the radio woken
 * as Smart Wi-Fi's automatic uploads wake it; the tile says Auto sync. Not with the user's Wi-Fi
 * switch off, and not again on this charge once the user stopped an auto run with the tile. A
 * commit's playlists (in _explaylist_data) are imported, or their playlists deleted, after its
 * songs' scan. A desktop's firmware install (link_install) opens System Update and starts stock's
 * TF card update there; its Cancel, or its own checks' refusal, is told back in LINK_UI. */
#include "ui/core/navigation.h"

#define Q2LINK "/usr/bin/q2link"
#define LINK_STATE "/tmp/q2link.state"        /* link.c STATE_FILE */
#define LINK_UI "/tmp/q2link.ui"              /* link.c UI_FILE */
#define LINK_COMMIT "/mnt/data/tether/commit" /* link.c COMMIT_FILE: kept over a restart */
#define LINK_COMMIT_MAX (4u << 20)
#define LINK_POLL_MS 500
#define LINK_SIGTERM 15 /* MIPS */
#define LINK_SIGUSR1 16
#define LINK_CLIENTS "/mnt/data/tether/clients.json"
#define LINK_NETWORKS "/mnt/data/tether/networks" /* link.c NETWORKS */
#define LINK_AUTO_MS (60u * 60 * 1000)            /* an auto sync's tries apart */
#define LINK_AUTO_WAIT_MS 30000                   /* its wait for Smart Wi-Fi's radio */
#define LINK_AUTO_SOON_MS 60000 /* a try on no network yet (q2link's 4): again this soon */
#define LINK_LISTS "/mnt/mmc/_explaylist_data/" /* addon_library.c LIB_DIR */
#define LINK_LIST_NAME 64                       /* addon_library.c LIB_NAME */
#define LINK_FW_PAGE "fwupdate_page"            /* System Update's window */
#define LINK_FW_WAIT_MS 2000 /* stock's update back: its checkfw_dialog looked for this long */

/* pid: q2link's, 0 when it isn't running; usb: q2link --card's; asking: the pairing's confirm is
 * up, for code; shown: the code the confirm was opened for (a hidden one isn't asked again);
 * serial: bumped by each change the tile shows; committing: a commit applies (its scan's dialog
 * polls here again); taken: the last commit's seq applied; lists: its playlists' lines, applied
 * after its scan, then done, its seq; autorun: the link running is an auto sync's; auto_at: the
 * last auto sync's try; auto_wait: its wait for the Wi-Fi link began; auto_off: the user stopped
 * one on this charge; install: the firmware install q2link asks for (its seq), fw_taken: the last
 * one begun, fw_stage: 1 System Update opened for it, 2 stock's update returned (at fw_at), 3
 * its checkfw_dialog up, installing: inside it, declined: the seq of one that didn't flash */
static struct {
    int pid, usb, asking, committing, autorun, auto_off, fw_stage, installing;
    unsigned auto_at, auto_wait, fw_at;
    char *lists;
    char taken[24], done[24];
    unsigned polled, serial, paired, item, of;
    char state[12], code[8], shown[8], client[72], ui[112];
    char install[24], fw_taken[24], declined[24];
} lk __attribute__((section(".scratch")));

int link_running(void) { return lk.pid > 0; }
unsigned link_serial(void) { return lk.serial; }
/* The crown's sync mark (glass.c): -1 the link off, -2 on with no sync moving, else how far */
int link_sync_pct(void) {
    if (!link_running()) return -1;
    if (tk_strcmp(lk.state, "syncing") || !lk.of) return -2;
    return lk.item >= lk.of ? 100 : (int)(lk.item * 100 / lk.of);
}

/* key=value's value in text, into out (size bytes): 1 when there */
static int link_value(const char *text, const char *key, char *out, unsigned size) {
    unsigned k = strlen(key);
    for (const char *p = text; p && *p;) {
        const char *end = p;
        while (*end && *end != '\n') ++end;
        unsigned n = (unsigned)(end - p);
        if (n > k && !strncmp(p, key, k) && p[k] == '=') {
            n -= k + 1;
            if (n >= size) n = size - 1;
            memcpy(out, p + k + 1, n);
            out[n] = 0;
            return 1;
        }
        p = *end ? end + 1 : (const char *)0;
    }
    out[0] = 0;
    return 0;
}

static void link_read(void) {
    char text[512], v[16], was[sizeof lk.state];
    int fd = open(LINK_STATE, 0), n = fd < 0 ? 0 : read(fd, text, sizeof text - 1);
    if (fd >= 0) close(fd);
    text[n > 0 ? n : 0] = 0;
    unsigned paired = lk.paired, item = lk.item, of = lk.of;
    memcpy(was, lk.state, sizeof was);
    link_value(text, "state", lk.state, sizeof lk.state);
    link_value(text, "code", lk.code, sizeof lk.code);
    link_value(text, "client", lk.client, sizeof lk.client);
    link_value(text, "install", lk.install, sizeof lk.install);
    lk.paired = link_value(text, "paired", v, sizeof v) ? (unsigned)atoi(v) : 0;
    lk.item = link_value(text, "item", v, sizeof v) ? (unsigned)atoi(v) : 0;
    lk.of = link_value(text, "of", v, sizeof v) ? (unsigned)atoi(v) : 0;
    if (memcmp(was, lk.state, sizeof was) || paired != lk.paired || item != lk.item || of != lk.of)
        ++lk.serial;
}

/* The tile's line */
void link_line(char *out, unsigned size) {
    if (!link_running())
        tk_snprintf(out, size, "%s", tr("Off"));
    else if (!tk_strcmp(lk.state, "syncing") && lk.of)
        tk_snprintf(out, size, tr("Syncing · %u of %u"), lk.item, lk.of);
    else if (!tk_strcmp(lk.state, "syncing"))
        tk_snprintf(out, size, lk.item == 1 ? tr("Syncing · %u file") : tr("Syncing · %u files"),
                    lk.item);
    else if (lk.autorun && !lk.code[0])
        tk_snprintf(out, size, "%s", tr("Auto sync"));
    else if (lk.paired)
        tk_snprintf(out, size,
                    lk.paired == 1 ? tr("Paired with %u Mac") : tr("Paired with %u Macs"),
                    lk.paired);
    else
        tk_snprintf(out, size, "%s", tr("Waiting for a Mac"));
}

/* q2link started: an auto sync's (--auto) or the tile's */
static void link_start(int autorun) {
    unlink(LINK_STATE);
    lk.state[0] = lk.code[0] = lk.shown[0] = 0;
    lk.paired = lk.item = lk.of = 0;
    lk.ui[0] = lk.install[0] = lk.fw_taken[0] = lk.declined[0] = 0;
    lk.fw_stage = 0;
    char firmware[48];
    tk_snprintf(firmware, sizeof firmware, "Tether %s", Q2POD_VERSION);
    int pid = fork();
    if (!pid) {
        child_oom_first();
        execl(Q2LINK, Q2LINK, "--name", "Shanling Q2", "--firmware", firmware, "--version",
              Q2POD_ID, autorun ? "--auto" : (char *)0, (char *)0);
        child_exit(127);
    }
    lk.pid = pid > 0 ? pid : 0;
    lk.autorun = autorun && lk.pid;
    lk.polled = 0;
    ++lk.serial;
}

/* The Sync tile: q2link started (Wi-Fi is the tile's caller's) or stopped; an auto sync stopped
 * stays off for the rest of this charge */
void link_toggle(void) {
    lk.auto_wait = 0;
    if (link_running()) {
        if (lk.autorun) lk.auto_off = 1;
        chapter_kill(lk.pid, LINK_SIGTERM); /* link_poll reaps it */
        return;
    }
    link_start(0);
}

/* Whether path holds text (its first 4 KB) */
static int file_has(const char *path, const char *text) {
    char buf[4096];
    void *f = fopen(path, "rb");
    unsigned n = f ? fread(buf, 1, sizeof buf - 1, f) : 0;
    if (f) fclose(f);
    buf[n] = 0;
    return strstr(buf, text) != 0;
}

/* Auto sync (protocol.md's When the link runs), from link_poll: while the Q2 charges with its card
 * in and not lent to a computer, the user's Wi-Fi switch on and a desktop paired and heard on some
 * network, once LINK_AUTO_MS: q2link --auto, which ends 10 minutes after its start or last
 * request, at once (3) on a network no paired desktop talked to it on, and at once (4) on none
 * yet, which is tried again in LINK_AUTO_SOON_MS (a boot on the charger, the radio still joining).
 * Smart Wi-Fi's radio, asleep, is woken first as for an automatic upload, LINK_AUTO_WAIT_MS at
 * most. Not again on this charge once the user stopped one with the tile. */
static void link_auto(void) {
    unsigned now = time_now_ms();
    if ((unsigned)I(g_power_chargestate, 0) - 1 >= 2) { /* off the charger */
        if (lk.auto_wait) smart_wifi_release();
        lk.auto_wait = lk.auto_off = 0;
        return;
    }
    if (link_running() || lk.auto_off) return;
    if (!lk.auto_wait) {
        if ((lk.auto_at && now - lk.auto_at < LINK_AUTO_MS) || (!g_wififlag && !smart_wifi_off()) ||
            access("/tmp/mmc_add", 0) || navigator_window_is_exist("usbmode_page") ||
            !file_has(LINK_CLIENTS, "\"client_id\"") || !file_has(LINK_NETWORKS, "\n"))
            return;
        lk.auto_at = now | !now;
        if (smart_wifi_off()) { /* the radio woken for this alone: its link first */
            smart_wifi_auto();
            lk.auto_wait = now | !now;
        }
    }
    if (lk.auto_wait) { /* the link as smart_wifi_wait sees it; the user's own radio's is q2link's
                         */
        if (smart_wifi_off() || (get_wifisignal() <= 0 && networkGetConnectStatus() <= 0)) {
            if (now - lk.auto_wait >= LINK_AUTO_WAIT_MS) {
                lk.auto_wait = 0;
                smart_wifi_release();
            }
            return;
        }
        lk.auto_wait = 0;
    }
    link_start(1);
}

/* LINK_UI: the battery, charging, the player and an install's refusal, written when they change */
static void link_ui_write(void) {
    char ui[sizeof lk.ui];
    int charging = (unsigned)I(g_power_chargestate, 0) - 1 < 2;
    int busy = library_scanning() || navigator_window_is_exist("updatemusic_dialog");
    tk_snprintf(ui, sizeof ui, "battery=%d\ncharging=%d\nplaying=%d\nbusy=%d\ndeclined=%s\n",
                I(g_power_capacity, 0), charging, mclGetPlayStatus() == 2, busy, lk.declined);
    if (!tk_strcmp(ui, lk.ui)) return;
    if (blob_io(LINK_UI, LINK_UI ".tmp", ui, strlen(ui), 1))
        tk_snprintf(lk.ui, sizeof lk.ui, "%s", ui);
}

/* The pairing's confirm: opened for a new code, closed (dialog_quit 0) once the code is gone; a
 * Cancel or Return (anything but OK) cancels the pairing. Its modal loop polls here again. */
static void link_ask(void) {
    widget_t *top = window_manager_get_top_window(window_manager());
    if (lk.asking) {
        if (tk_strcmp(lk.code, lk.shown) && top &&
            !tk_strcmp(widget_get_prop_str(top, "name", ""), "confirminfo_dialog"))
            dialog_quit(top, 0);
        return;
    }
    /* Quick Settings, where the Sync tile was pressed, goes first: the prompt opens on the page */
    if (lk.code[0] && tk_strcmp(lk.code, lk.shown) && top &&
        !tk_strcmp(widget_get_prop_str(top, "name", ""), "statusbar_dialog")) {
        dialog_quit(top, 0);
        return;
    }
    if (!lk.code[0] || !tk_strcmp(lk.code, lk.shown) || !usable() ||
        window_manager_is_animating(window_manager()) ||
        (top && !tk_strcmp(widget_get_prop_str(top, "name", ""), "confirminfo_dialog")))
        return;
    char text[160];
    tk_snprintf(lk.shown, sizeof lk.shown, "%s", lk.code);
    tk_snprintf(text, sizeof text, tr("Pair with %s?\n%.3s %s"), lk.client, lk.code, lk.code + 3);
    lk.asking = 1;
    int answer = confirm_over(text, tr("OK"), 0);
    lk.asking = 0;
    if (answer != 10 && answer != 0 && link_running() && !tk_strcmp(lk.code, lk.shown))
        chapter_kill(lk.pid, LINK_SIGUSR1);
}

/* A desktop's firmware install (q2link's install=, POST /v1/firmware/install, the tar on the card
 * already), once the Q2 is usable and no dialog is up or animating: Quick Settings closed first, as
 * for a pairing, then System Update's page opened, and on it stock's TF card update (fwupdate_tf,
 * what its first row's press runs): its confirm is modal, so it returns at Cancel, or at OK after
 * its own checks (the battery, the card's update.tar, the version) refused with a message, or once
 * they passed and it opened checkfw_dialog, which flashes. Without that dialog up within
 * LINK_FW_WAIT_MS (or once it closed without the restart), or with the page gone before its
 * confirm, the install was declined: its seq into LINK_UI for q2link. Its modal loops poll here
 * again (installing). */
static void link_install(void) {
    widget_t *top = window_manager_get_top_window(window_manager());
    const char *name = top ? widget_get_prop_str(top, "name", "") : "";
    if (lk.installing) return;
    if (lk.fw_stage >= 2) { /* checkfw_dialog up soon after (3 while it stays), else declined */
        int flashing = navigator_window_is_exist("checkfw_dialog");
        if (flashing)
            lk.fw_stage = 3;
        else if (lk.fw_stage == 3 || time_now_ms() - lk.fw_at >= LINK_FW_WAIT_MS) {
            lk.fw_stage = 0;
            tk_snprintf(lk.declined, sizeof lk.declined, "%s", lk.fw_taken);
        }
        return;
    }
    if (!lk.install[0] || !tk_strcmp(lk.install, lk.fw_taken)) return;
    if (!tk_strcmp(name, "statusbar_dialog")) {
        dialog_quit(top, 0);
        return;
    }
    if (!usable() || window_manager_is_animating(window_manager()) || strstr(name, "_dialog"))
        return;
    if (tk_strcmp(name, LINK_FW_PAGE)) {
        if (lk.fw_stage) { /* left before its confirm came */
            lk.fw_stage = 0;
            tk_snprintf(lk.fw_taken, sizeof lk.fw_taken, "%s", lk.install);
            tk_snprintf(lk.declined, sizeof lk.declined, "%s", lk.install);
            return;
        }
        lk.fw_stage = 1;
        navigator_to("systemset/" LINK_FW_PAGE);
        return;
    }
    tk_snprintf(lk.fw_taken, sizeof lk.fw_taken, "%s", lk.install);
    lk.installing = 1;
    fwupdate_tf();
    lk.installing = 0;
    lk.fw_stage = 2;
    lk.fw_at = time_now_ms();
}

/* The removed files' songs out of songtable, as many to a statement as fit: lines is the commit's,
 * NUL-ended, each "-<path>" one removed */
static void commit_drop(char *sql, unsigned n) {
    tk_snprintf(sql + n, 8, ")");
    ++library_gen; /* lists queried meanwhile aren't kept (coverflow.c library_write) */
    toolsUpdateDbTable("/mnt/data/database.db", sql);
    ++library_gen;
}

static void commit_remove(const char *lines, const char *end) {
    char sql[8192];
    unsigned n = 0;
    static const char head[] = "delete from songtable where fileurl in (";
    for (const char *l = lines; l < end && *l; l += strlen(l) + 1) {
        if (*l != '-') continue;
        if (n && n + 2 * strlen(l) + 8 > sizeof sql) commit_drop(sql, n), n = 0; /* full */
        unsigned at = n;
        n = n ? n + (unsigned)tk_snprintf(sql + n, sizeof sql - n, ",")
              : (unsigned)tk_snprintf(sql, sizeof sql, "%s", head);
        if (!scan_quote(sql, sizeof sql - 8, &n, l + 1)) n = at; /* too long for one: left */
    }
    if (n > sizeof head - 1) commit_drop(sql, n);
}

/* The added files' folders scanned (stock's folder scan, as Scan Folders' button starts it, which
 * stops the player): each "+<path>" line's folder once, playlists' left out (link_lists) */
static void commit_add(char *lines, const char *end) {
    unsigned n = 0, k = 0;
    for (const char *l = lines; l < end && *l; l += strlen(l) + 1) n += *l == '+';
    void *list = n ? _create_deque("char*") : 0;
    char **folders = list ? calloc(n, sizeof *folders) : 0;
    if (!folders) {
        if (list) deque_destroy(list);
        return;
    }
    deque_init(list);
    for (char *l = lines, *next; l < end && *l; l = next) {
        next = l + strlen(l) + 1;
        char *slash = next - 1;
        while (slash > l && *slash != '/') --slash;
        if (*l != '+' || slash == l || tk_str_start_with(l + 1, "/mnt/mmc/_explaylist_data/"))
            continue;
        *slash = 0; /* the line its folder, which the deque holds */
        unsigned i = 0;
        while (i < k && strcmp(folders[i], l + 1)) ++i;
        if (i < k) continue;
        folders[k++] = l + 1;
        _deque_push_back(list, l + 1);
    }
    if (k) {
        player_stop();
        int scan[4] = { (int)list, 0, 1, 0 }; /* the folders, and 1: a folder scan */
        navigator_to_with_context("dialog/updatemusic_dialog", scan);
    }
    deque_destroy(list);
    free(folders);
}

/* A playlist line's name in LINK_LISTS (past the prefix, its .m3u included), or 0: directly in the
 * folder stock imports from, and short enough for stock's create (addon_library.c LIB_NAME) */
static const char *list_name(const char *line) {
    const char *name = line + 1 + sizeof LINK_LISTS - 1;
    unsigned k = strlen(line + 1);
    if (!tk_str_start_with(line + 1, LINK_LISTS) || strstr(name, "/") ||
        k < sizeof LINK_LISTS + 4 || strcasecmp(line + 1 + k - 4, ".m3u") ||
        strlen(name) - 4 >= LINK_LIST_NAME)
        return 0;
    return name;
}

/* The commit's playlists, once its scan is over: each "-" line's playlist (the file's name less
 * .m3u) deleted, then each "+" line's file imported by stock's Import Playlists, limited to them
 * (addon_library.c library_import), which replaces a playlist of the same name. lines are
 * lk.lists's: NUL-ended, an empty one last. */
static void link_lists(char *lines) {
    char *only = calloc(1, LINK_COMMIT_MAX), *w = only, name[LINK_LIST_NAME];
    int any = 0;
    for (char *l = lines; *l; l += strlen(l) + 1) {
        const char *n = list_name(l);
        if (!n || !only) continue;
        if (*l == '-') {
            tk_snprintf(name, sizeof name, "%.*s", (int)strlen(n) - 4, n);
            playlist_drop_named(name);
            any = 1;
        } else if (*l == '+') { /* addon_library.c's list: 'i' and the file's name */
            *w++ = 'i';
            w += tk_snprintf(w, LINK_COMMIT_MAX - (unsigned)(w - only) - 2, "%s", n) + 1;
        }
    }
    if (only && w > only)
        library_import(only);
    else if (any)
        ringnav_localclass(0xf00b); /* Playlists' list again, without the ones deleted */
    if (any) g_delete_flag = 1;
    free(only);
}

/* The commit's seq into LINK_COMMIT.done, for q2link's answer */
static void commit_done(char *seq) {
    blob_io(LINK_COMMIT ".done", LINK_COMMIT ".done.tmp", seq, strlen(seq), 1);
}

/* A commit q2link wrote (a desktop's POST /v1/commit, or a USB sync's commit.json): applied once
 * the library may change (library_safe, and no paused song under a lit screen, as a card app's
 * update waits), its playlists (link_lists) once its scan is over and the library may change
 * again, then its seq into LINK_COMMIT.done for q2link's answer. */
static void commit_poll(void) {
    char head[32];
    if (lk.committing) return;
    if (lk.lists) {
        if (!library_safe()) return;
        lk.committing = 1;
        link_lists(lk.lists);
        lk.committing = 0;
        free(lk.lists);
        lk.lists = 0;
        commit_done(lk.done);
        return;
    }
    if (!state_read(LINK_COMMIT, head, sizeof head)) return;
    /* after a restart: the commit .done answers is taken, not applied again (a scan at each boot)
     */
    if (!lk.taken[0] && state_read(LINK_COMMIT ".done", lk.taken, sizeof lk.taken))
        memmove(lk.taken, lk.taken + 1, sizeof lk.taken - 1);
    char *seq = head + 1, *nl = seq;
    while (*nl && *nl != '\n') ++nl;
    *nl = 0;
    if (!*seq || !tk_strcmp(seq, lk.taken) || !library_safe() ||
        (mclGetPlayStatus() == 3 && g_backlight_status))
        return;
    void *f = fopen(LINK_COMMIT, "rb");
    long size = f && !fseek(f, 0, 2) ? ftell(f) : -1;
    char *text = size > 0 && size < (long)LINK_COMMIT_MAX ? calloc(1, (unsigned)size + 2) : 0;
    int ok = text && !fseek(f, 0, 0) && fread(text, 1, (unsigned)size, f) == (unsigned)size;
    if (f) fclose(f);
    tk_snprintf(lk.taken, sizeof lk.taken, "%s", seq);
    if (ok) {
        text[size] = text[size + 1] = 0;
        for (long i = 0; i < size; ++i)
            if (text[i] == '\n') text[i] = 0;
        char *lines = text + strlen(text) + 1, *end = text + size; /* past the seq */
        /* its playlists' lines kept for after the scan, before commit_add cuts lines at folders */
        char *lists = calloc(1, (unsigned)size + 2), *w = lists;
        for (char *l = lines; lists && l < end && *l; l += strlen(l) + 1)
            if (list_name(l))
                w += tk_snprintf(w, (unsigned)size + 1 - (unsigned)(w - lists), "%s", l) + 1;
        lk.committing = 1;
        commit_remove(lines, end);
        commit_add(lines, end);
        lk.committing = 0;
        if (lists && w > lists) { /* done once they are in (commit_poll's next passes) */
            lk.lists = lists;
            tk_snprintf(lk.done, sizeof lk.done, "%s", seq);
            free(text);
            return;
        }
        free(lists);
    }
    free(text);
    commit_done(seq);
}

/* The card mounted (boot, USB storage's end): q2link --card writes the card's manifest for this Q2
 * (protocol.md's USB: a card without one, or with another device_id), takes a USB sync's
 * commit.json (as a commit for commit_poll) and journal-ack.json, and lists the managed files
 * again from the manifest */
void link_card_mounted(void) {
    if (lk.usb > 0) return;
    int pid = fork();
    if (!pid) {
        child_oom_first();
        execl(Q2LINK, Q2LINK, "--card", (char *)0);
        child_exit(127);
    }
    lk.usb = pid > 0 ? pid : 0;
}

/* power_poll's: q2link's end noticed, its state read, a firmware install begun, LINK_UI written, a
 * pairing asked (and its confirm closed once the pairing or the link is over) */
void link_poll(void) {
    unsigned ms = time_now_ms();
    if (lk.polled && ms - lk.polled < LINK_POLL_MS) return;
    lk.polled = ms | !ms;
    int status;
    if (lk.usb > 0 && waitpid(lk.usb, &status, 1) != 0) lk.usb = 0;
    commit_poll();
    journal_poll();
    link_auto();
    if (link_running() && waitpid(lk.pid, &status, 1) != 0) { /* WNOHANG: ended */
        /* an auto sync's on no network yet: again soon */
        if (lk.autorun && (status >> 8 & 255) == 4)
            lk.auto_at = time_now_ms() - LINK_AUTO_MS + LINK_AUTO_SOON_MS;
        lk.pid = lk.autorun = 0;
        lk.code[0] = 0;
        ++lk.serial;
    }
    if (link_running()) {
        link_read();
        link_install();
        link_ui_write();
    }
    link_ask();
    bar_crown_poll();
}
