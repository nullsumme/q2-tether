/* The Tether link's side in demo (docs/internals.md#tether-link): the Sync tile starts q2link
 * (src/helpers/link.c) and stops it, Smart Wi-Fi keeps the radio up while it runs (smart_wifi.c
 * smart_needed), and power_poll's link_poll reads what it says in LINK_STATE: the tile's line, and
 * a desktop's pairing code, shown in a confirm until the pairing ends; its Cancel or Return cancels
 * it (SIGUSR1), its OK only hides it. demo writes the battery and the player into LINK_UI for the
 * link's status call. q2link ends by itself 5 minutes after its last request; the tile then says
 * Off again. */
#include "ui/core/navigation.h"

#define Q2LINK "/usr/bin/q2link"
#define LINK_STATE "/tmp/q2link.state"        /* link.c STATE_FILE */
#define LINK_UI "/tmp/q2link.ui"              /* link.c UI_FILE */
#define LINK_COMMIT "/mnt/data/tether/commit" /* link.c COMMIT_FILE: kept over a restart */
#define LINK_COMMIT_MAX (4u << 20)
#define LINK_POLL_MS 500
#define LINK_SIGTERM 15 /* MIPS */
#define LINK_SIGUSR1 16

/* pid: q2link's, 0 when it isn't running; usb: q2link --usb-commit's; asking: the pairing's
 * confirm is up, for code; shown: the code the confirm was opened for (a hidden one isn't asked
 * again); serial: bumped by each change the tile shows; committing: a commit applies (its scan's
 * dialog polls here again); taken: the last commit's seq applied */
static struct {
    int pid, usb, asking, committing;
    char taken[24];
    unsigned polled, serial, paired, item, of;
    char state[12], code[8], shown[8], client[72], ui[80];
} lk __attribute__((section(".scratch")));

int link_running(void) { return lk.pid > 0; }
unsigned link_serial(void) { return lk.serial; }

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
    else if (lk.paired)
        tk_snprintf(out, size,
                    lk.paired == 1 ? tr("Paired with %u Mac") : tr("Paired with %u Macs"),
                    lk.paired);
    else
        tk_snprintf(out, size, "%s", tr("Waiting for a Mac"));
}

/* The Sync tile: q2link started (Wi-Fi is the tile's caller's) or stopped */
void link_toggle(void) {
    if (link_running()) {
        chapter_kill(lk.pid, LINK_SIGTERM); /* link_poll reaps it */
        return;
    }
    unlink(LINK_STATE);
    lk.state[0] = lk.code[0] = lk.shown[0] = 0;
    lk.paired = lk.item = lk.of = 0;
    lk.ui[0] = 0;
    char firmware[48];
    tk_snprintf(firmware, sizeof firmware, "Tether %s", Q2POD_VERSION);
    int pid = fork();
    if (!pid) {
        child_oom_first();
        execl(Q2LINK, Q2LINK, "--name", "Shanling Q2", "--firmware", firmware, (char *)0);
        child_exit(127);
    }
    lk.pid = pid > 0 ? pid : 0;
    lk.polled = 0;
    ++lk.serial;
}

/* LINK_UI: the battery, charging and the player, written when they change */
static void link_ui_write(void) {
    char ui[sizeof lk.ui];
    int charging = (unsigned)I(g_power_chargestate, 0) - 1 < 2;
    int busy = library_scanning() || navigator_window_is_exist("updatemusic_dialog");
    tk_snprintf(ui, sizeof ui, "battery=%d\ncharging=%d\nplaying=%d\nbusy=%d\n",
                I(g_power_capacity, 0), charging, mclGetPlayStatus() == 2, busy);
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
 * stops the player): each "+<path>" line's folder once, playlists' left out */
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

/* A commit q2link wrote (a desktop's POST /v1/commit, or a USB sync's commit.json): applied once
 * the library may change (library_safe, and no paused song under a lit screen, as a card app's
 * update waits), then its seq into LINK_COMMIT.done for q2link's answer. */
static void commit_poll(void) {
    char head[32];
    if (lk.committing || !state_read(LINK_COMMIT, head, sizeof head)) return;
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
        lk.committing = 1;
        commit_remove(lines, end);
        commit_add(lines, end);
        lk.committing = 0;
    }
    free(text);
    blob_io(LINK_COMMIT ".done", LINK_COMMIT ".done.tmp", seq, strlen(seq), 1);
}

/* The card mounted (boot, USB storage's end), with a desktop's files on it: q2link --card takes a
 * USB sync's commit.json (as a commit for commit_poll) and journal-ack.json, and lists the managed
 * files again from the manifest */
void link_card_mounted(void) {
    if (lk.usb > 0 || access("/mnt/mmc/.tether", 0)) return;
    int pid = fork();
    if (!pid) {
        child_oom_first();
        execl(Q2LINK, Q2LINK, "--card", (char *)0);
        child_exit(127);
    }
    lk.usb = pid > 0 ? pid : 0;
}

/* power_poll's: q2link's end noticed, its state read, LINK_UI written, a pairing asked (and its
 * confirm closed once the pairing or the link is over) */
void link_poll(void) {
    unsigned ms = time_now_ms();
    if (lk.polled && ms - lk.polled < LINK_POLL_MS) return;
    lk.polled = ms | !ms;
    int status;
    if (lk.usb > 0 && waitpid(lk.usb, &status, 1) != 0) lk.usb = 0;
    commit_poll();
    journal_poll();
    if (link_running() && waitpid(lk.pid, &status, 1) != 0) { /* WNOHANG: ended */
        lk.pid = 0;
        lk.code[0] = 0;
        ++lk.serial;
    }
    if (link_running()) {
        link_read();
        link_ui_write();
    }
    link_ask();
}
