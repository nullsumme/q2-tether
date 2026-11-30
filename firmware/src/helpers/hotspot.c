/* q2hotspot, Wi-Fi setup from a phone (docs/internals.md#wi-fi-setup-from-a-phone): the Q2's own
 * hotspot on AP_IF, the RTL8733BS driver's second interface, so STA_IF keeps its network. demo
 * starts it from the Wi-Fi page's Set Up from Phone row (hotspot_ui.c) and stops it with SIGTERM.
 * It names the hotspot Q2-setup- and the interface's last four hex digits, with eight random
 * digits for its password, runs hostapd (on STA_IF's channel: one radio) and udhcpd, and answers
 * every DNS question with ADDR, so a phone that joins opens the setup page by itself as a captive
 * portal. The page lists the networks STA_IF's wpa_supplicant sees and saves the one picked through
 * wpa_cli, as stock's Wi-Fi page adds one, in place of any saved under that name; without
 * wpa_supplicant it is added to WPA_CONF. STATE_FILE is the QR page's (addon.c qr_refresh): the
 * hotspot's name and password, its join code, a note, and phase= (starting, waiting, joined,
 * saved, ended, failed) with saved= the network's name. It ends 0 once a network is saved, 2 after
 * WAIT_S with none, 3 on SIGTERM, 1 when the hotspot can't start.
 * usage: q2hotspot [-s SAY -w SUB -n NOTE -j JOINED -f FAILED -r RETRY] (the screen's texts, in
 *        the Q2's language: starting, its line under, the note while waiting and once a phone
 *        joined, and a failure's two lines) */
#define _GNU_SOURCE /* strcasestr, accept4 */
#include "helpers/hotspot_core.h"

#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <poll.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#ifndef HOSTAPD
#define HOSTAPD "/usr/sbin/hostapd"
#endif
#ifndef UDHCPD
#define UDHCPD "/usr/sbin/udhcpd"
#endif
#ifndef IFCONFIG
#define IFCONFIG "/sbin/ifconfig"
#endif
#ifndef WPA_CLI
#define WPA_CLI "/usr/sbin/wpa_cli"
#endif
#ifndef WPA_CONF
#define WPA_CONF "/mnt/data/wpa_supplicant.conf" /* wifi_connect.sh's */
#endif
#ifndef SYS_NET
#define SYS_NET "/sys/class/net"
#endif
#ifndef RUN_DIR
#define RUN_DIR "/tmp/q2hotspot"
#endif
#ifndef STATE_FILE
#define STATE_FILE "/tmp/q2hotspot.state" /* hotspot_ui.c HOTSPOT_STATE */
#endif
#ifndef ADDR
#define ADDR "192.168.4.1"
#endif
#ifndef DNS_PORT
#define DNS_PORT 53
#endif
#ifndef HTTP_PORT
#define HTTP_PORT 80
#endif
#ifndef WAIT_S
#define WAIT_S 600 /* the hotspot's life with no network saved */
#endif
#ifndef SCAN_WAIT_S
#define SCAN_WAIT_S 4 /* Scan again's wait for the results */
#endif
#define AP_IF "wlan1"
#define STA_IF "wlan0"
#define START_S 10 /* hostapd's AP-ENABLED */
#define SAVED_S 2  /* the page's answer sent, the hotspot stays this long */
#define REQ_MAX 8192
#define SCAN_MAX 40

static const char *say_starting = "Starting the hotspot", *sub_starting = "Wait a moment",
                  *note_waiting = "Your phone then opens the setup page",
                  *note_joined = "Phone connected: finish on its screen",
                  *say_failed = "Can't start the hotspot",
                  *sub_failed = "Turn Wi-Fi off and on, then try again";
static volatile sig_atomic_t stopping;
static char ssid[24], pass[12], hex[QR_MAX * 11 + 1];
static int qr_size, stations;
static pid_t hostapd = -1, udhcpd = -1;

static void on_term(int sig) {
    (void)sig;
    stopping = 1;
}

/* STATE_FILE, whole then renamed: the phase and, past starting, the code and its note */
static void state(const char *phase, const char *saved) {
    char text[1024];
    const char *note = !strcmp(phase, "joined") ? note_joined : note_waiting;
    int n;
    if (!strcmp(phase, "starting") || !strcmp(phase, "failed"))
        n = snprintf(text, sizeof text, "phase=%s\nsay=%s\nsub=%s\n", phase,
                     *phase == 's' ? say_starting : say_failed,
                     *phase == 's' ? sub_starting : sub_failed);
    else
        n = snprintf(text, sizeof text,
                     "phase=%s\naddr=%s\npin=%s\nnote=%s\nqrsize=%d\nqr=%s\nsaved=%s\n", phase,
                     ssid, pass, note, qr_size, hex, saved ? saved : "");
    FILE *f = fopen(STATE_FILE ".tmp", "w");
    if (!f) return;
    fwrite(text, 1, n > 0 && (unsigned)n < sizeof text ? (unsigned)n : 0, f);
    if (fclose(f) == 0) rename(STATE_FILE ".tmp", STATE_FILE);
}

/* argv run with its output (stdout and stderr) to fd, or /dev/null with -1: its pid */
static pid_t spawn(char *const argv[], int fd) {
    pid_t pid = fork();
    if (pid) return pid;
    int out = fd >= 0 ? fd : open("/dev/null", O_WRONLY);
    dup2(out, 1);
    dup2(out, 2);
    execv(argv[0], argv);
    _exit(127);
}

/* argv run to its end, its output in out (cap bytes, NUL-ended): its exit status, -1 when it
 * didn't run or was killed */
static int run(char *const argv[], char *out, unsigned cap) {
    int pfd[2];
    if (pipe(pfd)) return -1;
    pid_t pid = spawn(argv, pfd[1]);
    close(pfd[1]);
    unsigned got = 0;
    ssize_t k;
    char rest[256];
    while (got + 1 < cap && (k = read(pfd[0], out + got, cap - 1 - got)) > 0) got += (unsigned)k;
    out[got] = 0;
    while (read(pfd[0], rest, sizeof rest) > 0) {}
    close(pfd[0]);
    int status;
    if (pid < 0 || waitpid(pid, &status, 0) != pid) return -1;
    return WIFEXITED(status) ? WEXITSTATUS(status) : -1;
}

static int cli(char *out, unsigned cap, const char *a, const char *b, const char *c,
               const char *d) {
    char *argv[] = { WPA_CLI, "-i", STA_IF, (char *)a, (char *)b, (char *)c, (char *)d, 0 };
    return run(argv, out, cap);
}

static int cli_ok(const char *a, const char *b, const char *c, const char *d) {
    char out[64];
    return cli(out, sizeof out, a, b, c, d) == 0 && !strncmp(out, "OK", 2);
}

static void stop_child(pid_t *pid) {
    if (*pid <= 0) return;
    kill(*pid, SIGTERM);
    for (int i = 0; i < 20 && waitpid(*pid, 0, WNOHANG) == 0; ++i) usleep(100000);
    if (waitpid(*pid, 0, WNOHANG) == 0) kill(*pid, SIGKILL), waitpid(*pid, 0, 0);
    *pid = -1;
}

static void cleanup(void) {
    stop_child(&udhcpd);
    stop_child(&hostapd);
    char *down[] = { IFCONFIG, AP_IF, "down", 0 };
    char out[64];
    run(down, out, sizeof out);
    unlink(RUN_DIR "/hostapd.conf");
    unlink(RUN_DIR "/udhcpd.conf");
    unlink(RUN_DIR "/udhcpd.leases");
}

static int fail(void) {
    cleanup();
    state("failed", 0);
    return 1;
}

/* The hotspot's name from AP_IF's address, a password of eight random digits */
static int names(void) {
    char mac[32] = "";
    FILE *f = fopen(SYS_NET "/" AP_IF "/address", "r");
    int got = f && fgets(mac, sizeof mac, f);
    if (f) fclose(f);
    unsigned n = got ? (unsigned)strlen(mac) : 0;
    while (n && (mac[n - 1] == '\n' || mac[n - 1] == '\r')) mac[--n] = 0;
    if (n != 17) return 0;        /* no second interface */
    for (int i = 12; i < 17; ++i) /* the digits in upper case */
        if (mac[i] >= 'a' && mac[i] <= 'f') mac[i] = (char)(mac[i] - 'a' + 'A');
    snprintf(ssid, sizeof ssid, "Q2-setup-%c%c%c%c", mac[12], mac[13], mac[15], mac[16]);
    unsigned char r[8];
    int fd = open("/dev/urandom", O_RDONLY);
    int ok = fd >= 0 && read(fd, r, sizeof r) == (ssize_t)sizeof r;
    if (fd >= 0) close(fd);
    if (!ok) return 0;
    for (int i = 0; i < 8; ++i) pass[i] = (char)('0' + r[i] % 10);
    pass[8] = 0;
    char uri[96];
    unsigned char m[QR_MAX * QR_MAX];
    qr_size = qr_encode(uri, wifi_uri(ssid, pass, uri, sizeof uri), m);
    if (qr_size) qr_hex(m, qr_size, hex);
    return qr_size != 0;
}

/* STA_IF's channel while it has one (the radio has one channel), else 2.4 GHz channel 6 */
static void channel(char *mode, int *ch) {
    char out[2048];
    *mode = 'g', *ch = 6;
    if (cli(out, sizeof out, "status", 0, 0, 0)) return;
    const char *f = strstr(out, "\nfreq=");
    int mhz = f ? atoi(f + 6) : 0;
    if (mhz >= 2412 && mhz <= 2472) *ch = (mhz - 2407) / 5;
    if (mhz >= 5180 && mhz <= 5885) *mode = 'a', *ch = (mhz - 5000) / 5;
}

static int write_file(const char *path, const char *text) {
    FILE *f = fopen(path, "w");
    if (!f) return 0;
    chmod(path, 0600);
    fputs(text, f);
    return fclose(f) == 0;
}

/* hostapd started, its output on *out: 1 once it says AP-ENABLED within START_S */
static int start_ap(int *out) {
    char mode, conf[640], line[512];
    int ch;
    channel(&mode, &ch);
    snprintf(conf, sizeof conf,
             "interface=" AP_IF "\ndriver=nl80211\nssid=%s\nhw_mode=%c\nchannel=%d\nieee80211n=1\n"
             "wmm_enabled=1\nauth_algs=1\nwpa=2\nwpa_key_mgmt=WPA-PSK\nrsn_pairwise=CCMP\n"
             "wpa_passphrase=%s\nmax_num_sta=4\n",
             ssid, mode, ch, pass);
    int pfd[2];
    if (!write_file(RUN_DIR "/hostapd.conf", conf) || pipe(pfd)) return 0;
    char *argv[] = { HOSTAPD, RUN_DIR "/hostapd.conf", 0 };
    hostapd = spawn(argv, pfd[1]);
    close(pfd[1]);
    *out = pfd[0];
    if (hostapd < 0) return 0;
    unsigned n = 0;
    time_t until = time(0) + START_S;
    for (;;) {
        struct pollfd p = { *out, POLLIN, 0 };
        int left = (int)(until - time(0));
        if (left <= 0 || stopping || poll(&p, 1, left * 1000) <= 0) return 0;
        if (n >= sizeof line - 1) n = 0; /* a line that long: dropped */
        ssize_t k = read(*out, line + n, sizeof line - 1 - n);
        if (k <= 0) return 0; /* hostapd ended */
        n += (unsigned)k;
        line[n] = 0;
        if (strstr(line, "AP-ENABLED")) break;
        char *nl = strrchr(line, '\n'); /* keep only the line in progress */
        if (nl) n = (unsigned)strlen(nl + 1), memmove(line, nl + 1, n + 1);
    }
    fcntl(*out, F_SETFL, O_NONBLOCK);
    char *up[] = { IFCONFIG, AP_IF, ADDR, "netmask", "255.255.255.0", "up", 0 };
    char log[256];
    if (run(up, log, sizeof log)) return 0;
    char dhcp[512];
    snprintf(dhcp, sizeof dhcp,
             "start 192.168.4.10\nend 192.168.4.40\ninterface " AP_IF "\nlease_file " RUN_DIR
             "/udhcpd.leases\nopt subnet 255.255.255.0\nopt router " ADDR "\nopt dns " ADDR
             "\nopt lease 600\n");
    if (!write_file(RUN_DIR "/udhcpd.conf", dhcp) || !write_file(RUN_DIR "/udhcpd.leases", ""))
        return 0;
    char *d[] = { UDHCPD, "-f", RUN_DIR "/udhcpd.conf", 0 };
    udhcpd = spawn(d, -1);
    return udhcpd > 0;
}

/* hostapd's lines since the last look: stations joining and leaving */
static void ap_events(int fd, char *buf, unsigned *n, unsigned cap) {
    for (;;) {
        if (*n >= cap - 1) *n = 0; /* a line that long: dropped */
        ssize_t k = read(fd, buf + *n, cap - 1 - *n);
        if (k <= 0) return;
        *n += (unsigned)k;
        buf[*n] = 0;
        char *line = buf, *nl;
        while ((nl = strchr(line, '\n'))) {
            *nl = 0;
            int was = stations;
            if (strstr(line, "AP-STA-CONNECTED")) ++stations;
            if (strstr(line, "AP-STA-DISCONNECTED") && stations) --stations;
            if (!was != !stations) state(stations ? "joined" : "waiting", 0);
            line = nl + 1;
        }
        *n = (unsigned)strlen(line);
        memmove(buf, line, *n + 1);
    }
}

/* ---- the page ---- */

typedef struct {
    char *s;
    unsigned len, cap;
} buf_t;

static void put(buf_t *b, const char *fmt, ...) {
    va_list ap;
    for (;;) {
        va_start(ap, fmt);
        int n = vsnprintf(b->s ? b->s + b->len : 0, b->s ? b->cap - b->len : 0, fmt, ap);
        va_end(ap);
        if (n < 0) return;
        if (b->s && b->len + (unsigned)n < b->cap) {
            b->len += (unsigned)n;
            return;
        }
        unsigned cap = (b->cap + (unsigned)n + 1) * 2;
        char *s = realloc(b->s, cap);
        if (!s) return;
        b->s = s, b->cap = cap;
    }
}

static void put_html(buf_t *b, const unsigned char *s, unsigned n) {
    char out[32 * 9 + 1];
    html_text(s, n, out, sizeof out);
    put(b, "%s", out);
}

static void send_all(int fd, const char *s, unsigned n) {
    while (n) {
        ssize_t k = write(fd, s, n);
        if (k <= 0) return;
        s += k, n -= (unsigned)k;
    }
}

static void reply(int fd, const char *status, const char *extra, const buf_t *body) {
    char head[512];
    int n = snprintf(
        head, sizeof head,
        "HTTP/1.1 %s\r\nContent-Type: text/html; charset=utf-8\r\nCache-Control: no-store\r\n"
        "Connection: close\r\n%sContent-Length: %u\r\n\r\n",
        status, extra ? extra : "", body ? body->len : 0);
    send_all(fd, head, (unsigned)n);
    if (body && body->s) send_all(fd, body->s, body->len);
}

static void redirect(int fd) { reply(fd, "302 Found", "Location: http://" ADDR "/\r\n", 0); }

static const char style[] =
    "<meta name=viewport content='width=device-width,initial-scale=1'><style>"
    "body{font:17px -apple-system,system-ui,sans-serif;margin:0;padding:24px "
    "20px;background:#f4f4f2;color:#1b1b1b}"
    "h1{font-size:24px;margin:0 0 4px}p{color:#555;margin:0 0 20px}"
    ".net{display:flex;align-items:center;gap:12px;background:#fff;border-radius:12px;padding:14px "
    "16px;margin:0 0 8px}"
    ".net input{width:20px;height:20px;margin:0}.net span{flex:1;overflow-wrap:anywhere}.net "
    "small{color:#888}"
    "label{display:block;margin:18px 0 6px;color:#555}.err{color:#c92a2a}"
    "input[type=text],input[type=password]{width:100%;box-sizing:border-box;font:inherit;padding:"
    "12px;"
    "border:1px solid #ccc;border-radius:10px;background:#fff}"
    "button{width:100%;font:inherit;font-weight:600;padding:14px;margin-top:22px;border:0;border-"
    "radius:12px;"
    "background:#e8590c;color:#fff}a{color:#e8590c}"
    "@media(prefers-color-scheme:dark){body{background:#111;color:#eee}.net,input[type=text],"
    "input[type=password]{background:#222;color:#eee;border-color:#444}p,label{color:#aaa}}</"
    "style>";

static void page(int fd, int rescan, const char *msg) {
    static char out[16384];
    if (rescan && cli(out, sizeof out, "scan", 0, 0, 0) == 0) sleep(SCAN_WAIT_S);
    int ok = cli(out, sizeof out, "scan_results", 0, 0, 0) == 0;
    buf_t b = { 0 };
    put(&b,
        "<!doctype html><html><head><meta charset=utf-8><title>Q2 Wi-Fi "
        "setup</title>%s</head><body>"
        "<h1>Wi-Fi for your Q2</h1><p>Choose the network the Q2 should join.</p>",
        style);
    if (msg) put(&b, "<p class=err>%s</p>", msg);
    put(&b, "<form method=post action=/join>");
    char seen[SCAN_MAX][65];
    int nseen = 0;
    for (char *save = 0, *line = ok ? strtok_r(out, "\n", &save) : 0; line && nseen < SCAN_MAX;
         line = strtok_r(0, "\n", &save)) {
        unsigned char name[32];
        int dbm, locked, sae, dup = 0;
        unsigned n = scan_line(line, name, &dbm, &locked, &sae);
        if (!n) continue;
        to_hex(name, n, seen[nseen]);
        for (int i = 0; i < nseen; ++i) dup |= !strcmp(seen[i], seen[nseen]);
        if (dup) continue;
        put(&b, "<label class=net><input type=radio name=net value=%s%s><span>", seen[nseen],
            nseen ? "" : " checked");
        put_html(&b, name, n);
        put(&b, "</span><small>%s%d dBm</small></label>", locked ? "&#128274; " : "", dbm);
        ++nseen;
    }
    if (!nseen)
        put(&b, "<p>%s</p>", ok ? "No networks found yet." : "The Q2 can't scan right now.");
    put(&b,
        "<label class=net><input type=radio name=net value=other%s><span>Other "
        "network&hellip;</span></label>"
        "<label for=ssid>Other network's name</label><input type=text id=ssid name=ssid "
        "maxlength=32 "
        "autocapitalize=off autocorrect=off><label for=psk>Password</label><input type=password "
        "id=psk name=psk "
        "maxlength=63 autocomplete=off><button>Join</button></form><p style='margin-top:18px'>"
        "<a href=/?scan>Scan again</a></p></body></html>",
        nseen ? "" : " checked");
    reply(fd, "200 OK", 0, &b);
    free(b.s);
}

/* Saved networks named ssid_hex, but keep: removed */
static void drop_named(const char *ssid_hex, const char *keep) {
    static char out[8192];
    if (cli(out, sizeof out, "list_networks", 0, 0, 0)) return;
    for (char *save = 0, *line = strtok_r(out, "\n", &save); line;
         line = strtok_r(0, "\n", &save)) {
        char *tab = strchr(line, '\t'), *end = tab ? strchr(tab + 1, '\t') : 0;
        if (!tab || !end || *line < '0' || *line > '9') continue;
        *tab = *end = 0;
        unsigned char name[32];
        char h[65];
        to_hex(name, cli_unescape(tab + 1, name, 32), h);
        if (!strcmp(h, ssid_hex) && strcmp(line, keep)) cli_ok("remove_network", line, 0, 0);
    }
}

/* The network added through wpa_cli, enabled and saved in place of any of its name: 1 when done */
static int join_cli(const char *ssid_hex, const char *psk, int sae) {
    char out[64], num[16], quoted[84]; /* psk: join's 80, at most 63 used */
    if (cli(out, sizeof out, "add_network", 0, 0, 0) || out[0] < '0' || out[0] > '9') return 0;
    snprintf(num, sizeof num, "%d", atoi(out));
    int ok = cli_ok("set_network", num, "ssid", ssid_hex);
    if (ok && *psk) {
        snprintf(quoted, sizeof quoted, "\"%s\"", psk);
        ok = cli_ok("set_network", num, "psk", quoted) &&
             (!sae || (cli_ok("set_network", num, "key_mgmt", "WPA-PSK SAE") &&
                       cli_ok("set_network", num, "ieee80211w", "1")));
    } else if (ok)
        ok = cli_ok("set_network", num, "key_mgmt", "NONE");
    if (!ok) {
        cli_ok("remove_network", num, 0, 0);
        return 0;
    }
    drop_named(ssid_hex, num);
    cli_ok("enable_network", num, 0, 0);
    cli_ok("save_config", 0, 0, 0);
    cli_ok("reconnect", 0, 0, 0);
    return 1;
}

static int join_file(const char *ssid_hex, const char *psk) {
    FILE *f = fopen(WPA_CONF, "a");
    if (!f) return 0;
    if (*psk)
        fprintf(f, "\nnetwork={\n\tssid=%s\n\tpsk=\"%s\"\n}\n", ssid_hex, psk);
    else
        fprintf(f, "\nnetwork={\n\tssid=%s\n\tkey_mgmt=NONE\n}\n", ssid_hex);
    int ok = fflush(f) == 0 && fsync(fileno(f)) == 0;
    return fclose(f) == 0 && ok;
}

/* The form's network saved: 1 when it was */
static int join(int fd, const char *body) {
    char net[80], text[64], psk[80];
    unsigned char name[32];
    unsigned n = 0;
    form_value(body, "net", net, sizeof net);
    form_value(body, "psk", psk, sizeof psk);
    if (!*net || !strcmp(net, "other")) {
        form_value(body, "ssid", text, sizeof text);
        n = (unsigned)strlen(text);
        if (n > 32) n = 0;
        memcpy(name, text, n);
    } else
        n = from_hex(net, name, 32);
    unsigned pl = (unsigned)strlen(psk);
    int bad = 0;
    for (unsigned i = 0; i < pl; ++i) bad |= (unsigned char)psk[i] < 0x20 || psk[i] == 0x7f;
    if (!n) return page(fd, 0, "Choose a network, or type its name."), 0;
    if (bad || (pl && (pl < 8 || pl > 63)))
        return page(fd, 0, "A Wi-Fi password has 8 to 63 characters."), 0;
    char h[65];
    to_hex(name, n, h);
    static char out[16384];
    int sae = 0; /* a WPA3-only network: its flags in the scan */
    if (cli(out, sizeof out, "scan_results", 0, 0, 0) == 0)
        for (char *save = 0, *line = strtok_r(out, "\n", &save); line;
             line = strtok_r(0, "\n", &save)) {
            unsigned char s[32];
            int dbm, locked, only;
            if (scan_line(line, s, &dbm, &locked, &only) == n && !memcmp(s, name, n)) sae |= only;
        }
    int via_cli = join_cli(h, psk, sae);
    if (!via_cli && !join_file(h, psk)) return page(fd, 0, "The network couldn't be saved."), 0;
    buf_t b = { 0 };
    put(&b,
        "<!doctype html><html><head><meta "
        "charset=utf-8><title>Saved</title>%s</head><body><h1>Saved</h1>"
        "<p>The Q2 now joins <b>",
        style);
    put_html(&b, name, n);
    put(&b, "</b>%s. Its setup hotspot turns off, and you can close this page.</p></body></html>",
        via_cli ? "" : " the next time its Wi-Fi turns on");
    reply(fd, "200 OK", 0, &b);
    free(b.s);
    char shown[33]; /* the name for demo's toast: one line */
    for (unsigned i = 0; i < n; ++i)
        shown[i] = name[i] < 0x20 || name[i] == 0x7f ? '?' : (char)name[i];
    shown[n] = 0;
    state("saved", shown);
    return 1;
}

/* One request on fd: 1 when it saved a network */
static int http(int fd) {
    struct timeval tv = { 5, 0 };
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof tv);
    static char req[REQ_MAX];
    unsigned got = 0;
    char *end = 0;
    while (got < sizeof req - 1) {
        ssize_t k = read(fd, req + got, sizeof req - 1 - got);
        if (k <= 0) return 0;
        got += (unsigned)k;
        req[got] = 0;
        if (!(end = strstr(req, "\r\n\r\n"))) continue;
        char *cl = strcasestr(req, "\r\ncontent-length:");
        unsigned long want = cl && cl < end ? strtoul(cl + 17, 0, 10) : 0;
        if (want > REQ_MAX / 2) return 0;
        if (got >= (unsigned)(end + 4 - req) + want) break;
    }
    if (!end) return 0;
    *end = 0;
    char method[8] = "", path[256] = "", host[128] = "";
    sscanf(req, "%7s %255s", method, path);
    char *h = strcasestr(req, "\r\nhost:");
    if (h) sscanf(h + 7, " %127[^:\r\n]", host);
    if (strcmp(host, ADDR)) return redirect(fd), 0; /* a captive-portal check, or any other site */
    if (!strcmp(method, "POST") && !strcmp(path, "/join")) return join(fd, end + 4);
    if (!strcmp(method, "GET") && (!strcmp(path, "/") || !strncmp(path, "/?", 2)))
        return page(fd, !strcmp(path, "/?scan"), 0), 0;
    return redirect(fd), 0;
}

static int listen_on(int type, int port) {
    int fd = socket(AF_INET, type | SOCK_CLOEXEC, 0), one = 1;
    struct sockaddr_in sa = { .sin_family = AF_INET, .sin_port = htons(port) };
    inet_pton(AF_INET, ADDR, &sa.sin_addr);
    setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
    if (fd < 0 || bind(fd, (struct sockaddr *)&sa, sizeof sa) ||
        (type == SOCK_STREAM && listen(fd, 8))) {
        fprintf(stderr, "q2hotspot: port %d: %s\n", port, strerror(errno));
        if (fd >= 0) close(fd);
        return -1;
    }
    return fd;
}

static void dns(int fd) {
    unsigned char q[512], r[600], addr[4];
    struct sockaddr_in from;
    socklen_t fl = sizeof from;
    ssize_t n = recvfrom(fd, q, sizeof q, 0, (struct sockaddr *)&from, &fl);
    inet_pton(AF_INET, ADDR, addr);
    unsigned len = n > 0 ? dns_reply(q, (unsigned)n, addr, r, sizeof r) : 0;
    if (len) sendto(fd, r, len, 0, (struct sockaddr *)&from, fl);
}

static int serve(int ap) {
    int udp = listen_on(SOCK_DGRAM, DNS_PORT), web = listen_on(SOCK_STREAM, HTTP_PORT);
    if (udp < 0 || web < 0) return 1;
    char out[64], events[512];
    unsigned ev = 0;
    cli(out, sizeof out, "scan", 0, 0, 0); /* results ready by the time a phone joins */
    state("waiting", 0);
    time_t until = time(0) + WAIT_S;
    while (!stopping) {
        int left = (int)(until - time(0)), status;
        if (left <= 0) return state("ended", 0), 2;
        if (waitpid(hostapd, &status, WNOHANG))
            return hostapd = -1, 1; /* reaped: not killed again */
        if (waitpid(udhcpd, &status, WNOHANG)) return udhcpd = -1, 1;
        struct pollfd p[3] = { { udp, POLLIN, 0 }, { web, POLLIN, 0 }, { ap, POLLIN, 0 } };
        if (poll(p, 3, 1000) <= 0) continue; /* a second: the children and SIGTERM looked at */
        if (p[0].revents & POLLIN) dns(udp);
        if (p[2].revents & (POLLIN | POLLHUP)) ap_events(ap, events, &ev, sizeof events);
        if (!(p[1].revents & POLLIN)) continue;
        int c = accept4(web, 0, 0, SOCK_CLOEXEC);
        if (c < 0) continue;
        int saved = http(c);
        shutdown(c, SHUT_WR);
        close(c);
        if (saved) return sleep(SAVED_S), 0;
    }
    state("ended", 0);
    return 3;
}

int main(int argc, char **argv) {
    int o;
    while ((o = getopt(argc, argv, "s:w:n:j:f:r:")) != -1) {
        const char **text = o == 's'   ? &say_starting
                            : o == 'w' ? &sub_starting
                            : o == 'n' ? &note_waiting
                            : o == 'j' ? &note_joined
                            : o == 'f' ? &say_failed
                            : o == 'r' ? &sub_failed
                                       : 0;
        if (!text) return 64;
        *text = optarg;
    }
    struct sigaction sa = { 0 };
    sa.sa_handler = on_term;
    sigaction(SIGTERM, &sa, 0);
    sigaction(SIGINT, &sa, 0);
    signal(SIGPIPE, SIG_IGN);
    mkdir(RUN_DIR, 0700);
    state("starting", 0);
    int ap = -1;
    if (!names() || !start_ap(&ap)) return fail();
    int result = serve(ap);
    if (result == 1) return fail();
    cleanup();
    return result;
}
