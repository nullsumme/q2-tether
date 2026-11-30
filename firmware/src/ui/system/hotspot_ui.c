/* Wi-Fi setup from a phone (docs/internals.md#wi-fi-setup-from-a-phone), demo's side: with Wi-Fi
 * on, the Wi-Fi page's list gains Set Up from Phone after the switch and Scanning rows. Its press
 * starts q2hotspot (src/helpers/hotspot.c), the Q2's own hotspot beside its Wi-Fi link, and opens
 * the QR code page (addon.c qr_open) over its state: the join code a phone's camera reads, the
 * hotspot's name and password, and a note. Return closes the page and stops the hotspot (SIGTERM).
 * hotspot_poll, from power_poll, notices q2hotspot's end: a network saved (0) or the hotspot's time
 * up (2) close the page with a toast; a hotspot that couldn't start (1) leaves the page saying so.
 * Smart Wi-Fi keeps the radio on while it runs (smart_wifi.c smart_needed). */
#include "ui/core/navigation.h"

#define Q2HOTSPOT "/usr/bin/q2hotspot"
#define HOTSPOT_STATE "/tmp/q2hotspot.state" /* hotspot.c STATE_FILE */
#define HOTSPOT_POLL_MS 500
#define HOTSPOT_SIGTERM 15 /* MIPS */
#define HOTSPOT_ROW_AT 2   /* the row's place: after the switch and Scanning */

/* pid: q2hotspot's, 0 when it isn't running; polled: hotspot_poll's last look */
static struct {
    int pid;
    unsigned polled;
} hs __attribute__((section(".scratch")));

int hotspot_running(void) { return hs.pid > 0; }

/* The QR page closed (Return, or hotspot_poll): the hotspot stopped, if it still runs */
static void hotspot_closed(void) {
    if (hs.pid > 0) chapter_kill(hs.pid, HOTSPOT_SIGTERM); /* hotspot_poll reaps it */
}

static int hotspot_start(void *ctx, event_t *event) {
    if (hs.pid > 0) return 0; /* stopping still */
    char starting[160];       /* the page's lines until q2hotspot writes its own */
    tk_snprintf(starting, sizeof starting, "phase=starting\nsay=%s\nsub=%s\n",
                tr("Starting the hotspot"), tr("Wait a moment"));
    blob_io(HOTSPOT_STATE, HOTSPOT_STATE ".tmp", starting, strlen(starting), 1);
    int pid = fork();
    if (!pid) {
        child_oom_first();
        execl(Q2HOTSPOT, Q2HOTSPOT, "-s", tr("Starting the hotspot"), "-w", tr("Wait a moment"),
              "-n", tr("Your phone then opens the setup page"), "-j",
              tr("Phone connected: finish on its screen"), "-f", tr("Can't start the hotspot"),
              "-r", tr("Turn Wi-Fi off and on, then try again"), (char *)0);
        child_exit(127);
    }
    hs.pid = pid > 0 ? pid : 0;
    hs.polled = 0;
    if (!hs.pid) {
        toast(tr("Can't start the hotspot"));
        return 0;
    }
    smart_wake();
    qr_open(HOTSPOT_STATE, tr("Set Up from Phone"), tr("or join"), tr("Password"), hotspot_closed);
    return 0;
}

/* stock's wifimenu_rows_build, which rebuilds the Wi-Fi page's list on every scan and switch:
 * with Wi-Fi on, the row after the switch and Scanning, a row that opens a page */
int ringnav_wifirows(widget_t *win, void *ctx) {
    int result = stock_wifirows_trampoline(win, ctx);
    widget_t *view = win && g_wififlag ? widget_lookup(win, "scroll_view_wifi", 1) : (void *)0;
    if (!view) return result;
    widget_set_text_utf8(list_row_core(view, 0, hotspot_start, 0, 220, 1), tr("Set Up from Phone"));
    unsigned n = widget_count_children(view);
    if (n > HOTSPOT_ROW_AT + 1) widget_restack(widget_get_child(view, n - 1), HOTSPOT_ROW_AT);
    return result;
}

/* power_poll's: q2hotspot's end noticed, the QR page closed for a network saved or the time up */
void hotspot_poll(void) {
    unsigned ms = time_now_ms();
    if (hs.pid <= 0 || (hs.polled && ms - hs.polled < HOTSPOT_POLL_MS)) return;
    hs.polled = ms | !ms;
    int status;
    if (waitpid(hs.pid, &status, 1) == 0) return; /* WNOHANG: still running */
    hs.pid = 0;
    int code = status >> 8 & 255;
    if (code != 0 && code != 2) return; /* stopped by the page, or failed: the page says so */
    char raw[512] = "", saved[40], text[96];
    state_read(HOTSPOT_STATE, raw, sizeof raw);
    field(raw, "saved", saved, sizeof saved);
    widget_t *top = window_manager_get_top_window(window_manager());
    if (top && !tk_strcmp(widget_get_prop_str(top, "name", ""), "qrcode_page")) navigator_back();
    if (code == 0 && saved[0])
        tk_snprintf(text, sizeof text, tr("Saved: the Q2 joins %s"), saved);
    else
        tk_snprintf(text, sizeof text, "%s", tr("Wi-Fi setup ended"));
    toast(text);
}
