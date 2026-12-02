/* Software Update (protocol.md's Versioning, README's Updates): System Update's rows over stock's
 * TF card update. Version shows what is installed (Q2POD_VERSION); Channel picks Stable or
 * Development (Q2POD UPDATECHANNEL, stable unless dev); Check for Updates fetches that channel's
 * manifest, UPDATE_BASE firmware-<channel>.json (.github/workflows/channels.yml writes both), on a
 * thread of its own. Nothing is checked unless asked. A build newer than the installed one in the
 * same channel, or any build of the other channel (a switch), is offered as Install <version>: a
 * confirm, then its update.tar downloads to the card (UPDATE_PART), its size, SHA-256 and first
 * member (model, updater identity) checked, becomes the card's update.tar, and System Update's TF
 * card update installs it as for any card update (stock's battery check and confirm, then the
 * recovery system flashes). A local build (dev/build-firmware.sh, TETHER_CHANNEL local) is offered
 * either channel's build. The manifest's values are all JSON strings: demo's cJSON is read by its
 * valuestring alone. */
#include "ui/core/navigation.h"
#include "common/sha256.h"

#define UPDATE_BASE "https://github.com/nullsumme/q2-tether/releases/download/updates/"
#define UPDATE_CONFIG "/mnt/data/config.ini"
#define UPDATE_TAR "/mnt/mmc/update.tar"
#define UPDATE_PART "/mnt/mmc/.tether-update.part"
#define UPDATE_PAGE "fwupdate_page"
#define UPDATE_MANIFEST_MAX (16u << 10)
#define UPDATE_SIZE_MAX (256u << 20)
#define UPDATE_ROOM_MB 64u /* room past twice the file: stock unpacks it beside itself */
#define UPDATE_POLL_MS 500

/* What the rows show: nothing asked yet, a check running, the installed build is the newest, an
 * offer, a check or download that failed (why), a download running, the file on the card */
enum { UP_IDLE, UP_CHECKING, UP_LATEST, UP_FOUND, UP_FAILED, UP_LOADING, UP_LOADED };

/* phase: UP_*, the worker's while it runs (running); cancel stops its transfer; got: bytes
 * downloaded; thread: the worker, 0 once joined; install: the card's file is to be installed,
 * System Update opened for it (2); version/channel/check: the rows' labels while the page is open;
 * why: a failure's sentence (untranslated, tr at show); dev: the channel asked; the offer: its
 * version's name, updater identity, URL, SHA-256 (hex), build number and size. */
static struct {
    volatile int phase, running, cancel;
    volatile unsigned got;
    unsigned long thread;
    int install, dev;
    unsigned timer;
    widget_t *version, *channel, *check;
    const char *why;
    char name[40], code[8], url[256], sha[68];
    unsigned build, size;
} up __attribute__((section(".scratch")));

/* A press that needs the link: 1, it is up; 0, "Connect to Wi-Fi first" */
static int link_up(void) {
    if (get_wifisignal() > 0) return 1;
    toast(tr("Connect to Wi-Fi first"));
    return 0;
}

static int dev_channel(void) {
    char v[16] = "";
    toolsReadConfig(UPDATE_CONFIG, "Q2POD", "UPDATECHANNEL", v, "stable");
    return !tk_strcmp(v, "dev");
}

/***************************************************************************************************
 * The worker: the manifest, then the file
 **************************************************************************************************/

typedef struct {
    char *buf;
    unsigned len, max;
} up_body;

static unsigned up_text(const char *data, unsigned size, unsigned n, void *ctx) {
    up_body *b = ctx;
    unsigned add = size * n;
    if (up.cancel || b->len + add >= b->max) return 0; /* too big: the transfer fails */
    memcpy(b->buf + b->len, data, add);
    b->len += add;
    return add;
}

/* A handle for url that follows GitHub's redirect to its file host */
static void *up_easy(const char *url) {
    void *c = tls_easy(url, 15, 0);
    if (!c) return 0;
    curl_easy_setopt(c, 52, 1L);          /* FOLLOWLOCATION */
    curl_easy_setopt(c, 68, 5L);          /* MAXREDIRS */
    curl_easy_setopt(c, 10018, Q2POD_UA); /* USERAGENT */
    curl_easy_setopt(c, 19, 512L);        /* LOW_SPEED_LIMIT: slower than this, */
    curl_easy_setopt(c, 20, 30L);         /* LOW_SPEED_TIME: this long, fails */
    return c;
}

/* The transfer ended well: no curl error and a 200 */
static int up_done(void *c) {
    long code = 0;
    return !curl_easy_perform(c) && !curl_easy_getinfo(c, 0x200002, &code) && code == 200;
}

/* A string member of a cJSON object, or "" */
static const char *up_str(void *json, const char *name) {
    void *v = json ? cJSON_GetObjectItem(json, name) : 0;
    const char *s = v ? *(const char **)((char *)v + 16) : 0; /* cJSON valuestring */
    return s ? s : "";
}

static int hex64(const char *s) {
    unsigned n = 0;
    for (; (s[n] >= '0' && s[n] <= '9') || (s[n] >= 'a' && s[n] <= 'f'); ++n) {}
    return n == 64 && !s[n];
}

/* The channel's manifest read into up's offer: 1 when it is whole and sane */
static int up_manifest(void) {
    char url[128];
    up_body b = { calloc(1, UPDATE_MANIFEST_MAX), 0, UPDATE_MANIFEST_MAX };
    void *c = b.buf ? up_easy((snprintf(url, sizeof url, UPDATE_BASE "firmware-%s.json",
                                        up.dev ? "dev" : "stable"),
                               url))
                    : 0;
    int ok = 0;
    if (c) {
        curl_easy_setopt(c, 13, 30L);        /* TIMEOUT */
        curl_easy_setopt(c, 20011, up_text); /* WRITEFUNCTION */
        curl_easy_setopt(c, 10001, &b);      /* WRITEDATA */
        ok = up_done(c);
        curl_easy_cleanup(c);
    }
    void *json = ok ? cJSON_Parse(b.buf) : 0;
    free(b.buf);
    if (!json) return 0;
    const char *name = up_str(json, "version"), *code = up_str(json, "code"),
               *file = up_str(json, "url"), *sha = up_str(json, "sha256");
    up.build = (unsigned)atoi(up_str(json, "build"));
    up.size = (unsigned)atoi(up_str(json, "size"));
    ok = *name && strlen(name) < sizeof up.name && strlen(code) == 5 && code[0] == 'V' &&
         !strncmp(file, "https://", 8) && strlen(file) < sizeof up.url && hex64(sha) &&
         up.size > (1u << 20) && up.size < UPDATE_SIZE_MAX;
    if (ok) {
        snprintf(up.name, sizeof up.name, "%s", name);
        snprintf(up.code, sizeof up.code, "%s", code);
        snprintf(up.url, sizeof up.url, "%s", file);
        snprintf(up.sha, sizeof up.sha, "%s", sha);
    }
    cJSON_Delete(json);
    return ok;
}

static void *up_check(void *unused) {
    if (!up_manifest())
        up.why = N_("Can't reach the update server"), up.phase = UP_FAILED;
    else if (!tk_strcmp(up.code, Q2POD_ID) ||
             (!tk_strcmp(TETHER_CHANNEL, up.dev ? "dev" : "stable") && up.build <= TETHER_BUILD))
        up.phase = UP_LATEST;
    else
        up.phase = UP_FOUND;
    up.running = 0;
    return 0;
}

typedef struct {
    void *f;
    sha256_t sha;
} up_file;

static unsigned up_write(const char *data, unsigned size, unsigned n, void *ctx) {
    up_file *w = ctx;
    unsigned add = size * n;
    if (up.cancel || up.got + add > up.size || fwrite(data, 1, add, w->f) != add) return 0;
    sha256_update(&w->sha, data, add);
    up.got += add;
    return add;
}

/* The downloaded file's first tar member is firmware_v20.info naming the Q2 and the offer */
static int up_member(void) {
    char head[1024], want[24];
    void *f = fopen(UPDATE_PART, "rb");
    unsigned n = f ? fread(head, 1, sizeof head, f) : 0;
    if (f) fclose(f);
    snprintf(want, sizeof want, "Shanling Q2\n%s\n", up.code);
    return n == sizeof head && !memcmp(head, "firmware_v20.info", 18) &&
           !memcmp(head + 512, want, strlen(want));
}

static void *up_load(void *unused) {
    up_file w;
    w.f = fopen(UPDATE_PART, "wb");
    unsigned char digest[32];
    char hex[68];
    void *c = w.f ? up_easy(up.url) : 0;
    int ok = 0;
    sha256_init(&w.sha);
    if (c) {
        curl_easy_setopt(c, 20011, up_write); /* WRITEFUNCTION */
        curl_easy_setopt(c, 10001, &w);       /* WRITEDATA */
        ok = up_done(c) && up.got == up.size;
        curl_easy_cleanup(c);
    }
    if (w.f) {
        ok = !fflush(w.f) && !fsync(fileno(w.f)) && ok;
        ok = !fclose(w.f) && ok;
    }
    sha256_final(&w.sha, digest);
    hex_of(digest, 32, hex);
    if (ok && (tk_strcmp(hex, up.sha) || !up_member())) {
        ok = 0;
        up.why = N_("The download is damaged");
    }
    if (ok) ok = !rename(UPDATE_PART, UPDATE_TAR);
    if (!ok) {
        unlink(UPDATE_PART);
        if (!up.why) up.why = up.cancel ? N_("Download stopped") : N_("The download failed");
    }
    up.phase = ok ? UP_LOADED : UP_FAILED;
    up.install = ok;
    up.running = 0;
    return 0;
}

/***************************************************************************************************
 * The rows
 **************************************************************************************************/

static void up_show(void) {
    char s[96];
    if (up.version) {
        snprintf(s, sizeof s, tr("Version: %s"), Q2POD_VERSION);
        widget_set_text_utf8(up.version, s);
    }
    if (up.channel) {
        snprintf(s, sizeof s, tr("Channel: %s"), up.dev ? tr("Development") : tr("Stable"));
        widget_set_text_utf8(up.channel, s);
    }
    if (!up.check) return;
    switch (up.phase) {
    case UP_CHECKING:
        snprintf(s, sizeof s, "%s", tr("Checking…"));
        break;
    case UP_LATEST:
        snprintf(s, sizeof s, "%s", tr("Up to Date"));
        break;
    case UP_FOUND:
        snprintf(s, sizeof s, tr("Install %s"), up.name);
        break;
    case UP_FAILED:
        snprintf(s, sizeof s, "%s", up.why ? tr(up.why) : tr("Check for Updates"));
        break;
    case UP_LOADING:
        snprintf(s, sizeof s, up.cancel ? tr("Stopping…") : tr("Downloading %u%%"),
                 (unsigned)((unsigned long long)up.got * 100 / (up.size ? up.size : 1)));
        break;
    case UP_LOADED:
        snprintf(s, sizeof s, tr("Install %s"), up.name);
        break;
    default:
        snprintf(s, sizeof s, "%s", tr("Check for Updates"));
    }
    widget_set_text_utf8(up.check, s);
}

static const char *top_name(void) {
    widget_t *top = window_manager_get_top_window(window_manager());
    return top ? widget_get_prop_str(top, "name", "") : "";
}

/* The card's update.tar installed as System Update's TF card update does: on its page (opened
 * first if the user left it), stock's battery check and confirm. Cancel leaves the file and the
 * offer, so Install asks again without a download. */
static void up_install(void) {
    if (!usable() || window_manager_is_animating(window_manager()) || strstr(top_name(), "_dialog"))
        return;
    if (tk_strcmp(top_name(), UPDATE_PAGE)) {
        if (up.install == 2) {
            up.install = 0; /* left it before the confirm */
            return;
        }
        up.install = 2;
        navigator_to("systemset/" UPDATE_PAGE);
        return;
    }
    up.install = 0;
    fwupdate_tf();
}

/* Every UPDATE_POLL_MS while the worker runs or an install waits: the row, standby and auto
 * power-off held off; then the worker joined */
static int up_wait(const void *unused) {
    if (up.running) {
        reset_poweroptions_timer(1, 1, 0);
        up_show();
        return 8; /* RET_REPEAT */
    }
    if (up.thread) {
        pthread_join(up.thread, 0);
        up.thread = 0;
        up_show();
        if (up.phase == UP_LATEST) toast(tr("Tether is up to date"));
    }
    if (up.install) {
        up_install();
        if (up.install) return 8;
    }
    up.timer = 0;
    return 0;
}

static int up_start(void *(*worker)(void *), int phase) {
    up.phase = phase;
    up.cancel = 0;
    up.got = 0;
    up.why = 0;
    up.running = 1;
    if (pthread_create(&up.thread, 0, worker, 0)) {
        up.thread = 0, up.running = 0;
        up.phase = UP_FAILED;
        up.why = N_("Can't start the download");
    }
    if (!up.timer) up.timer = timer_add(up_wait, (void *)0, UPDATE_POLL_MS);
    up_show();
    return 0;
}

/* The card can take the offer's file: there, not lent to a computer, with room for it twice and
 * UPDATE_ROOM_MB more */
static int up_room(void) {
    unsigned fs[32];
    if (access("/tmp/mmc_add", 0) || navigator_window_is_exist("usbmode_page")) {
        toast(tr("Put a card in the Q2 first"));
        return 0;
    }
    unsigned long long room = statfs("/mnt/mmc", fs) ? 0 : (unsigned long long)fs[7] * fs[1];
    if (room < 2ull * up.size + (UPDATE_ROOM_MB << 20)) {
        char s[96];
        snprintf(s, sizeof s, tr("The card needs %u MB free"),
                 (unsigned)((2ull * up.size >> 20) + UPDATE_ROOM_MB));
        toast(s);
        return 0;
    }
    return 1;
}

static int up_click(void *ctx, event_t *event) {
    char s[160];
    if (up.thread) { /* running, or ended and not joined yet: the timer's */
        if (up.phase == UP_LOADING && !up.cancel &&
            confirm_over(tr("Stop the download?"), tr("Stop"), 0) == 10)
            up.cancel = 1;
        up_show();
        return 0;
    }
    if (up.phase == UP_LOADED && !access(UPDATE_TAR, 0)) {
        up.install = 1;
        if (!up.timer) up.timer = timer_add(up_wait, (void *)0, UPDATE_POLL_MS);
        return 0;
    }
    if (up.phase == UP_FOUND) {
        if (!up_room() || !link_up()) return 0;
        snprintf(s, sizeof s, tr("Install Tether %s?\nDownloads %u MB, then the Q2 installs it"),
                 up.name, (up.size + (1u << 19)) >> 20);
        if (confirm_over(s, tr("Download"), 0) != 10) return 0;
        return up_start(up_load, UP_LOADING);
    }
    if (!link_up()) return 0;
    up.dev = dev_channel();
    return up_start(up_check, UP_CHECKING);
}

static int channel_click(void *ctx, event_t *event) {
    if (up.thread) {
        toast(tr("Wait for the update to finish"));
        return 0;
    }
    up.dev = !dev_channel();
    toolsWriteConfig(UPDATE_CONFIG, "Q2POD", "UPDATECHANNEL", up.dev ? "dev" : "stable");
    up.phase = UP_IDLE; /* an offer was the other channel's */
    up_show();
    return 0;
}

static int version_click(void *ctx, event_t *event) {
    char s[96];
    if (!tk_strcmp(TETHER_CHANNEL, "stable"))
        snprintf(s, sizeof s, tr("Stable release · %s"), Q2POD_ID);
    else if (!tk_strcmp(TETHER_CHANNEL, "dev"))
        snprintf(s, sizeof s, tr("Development build %u · %s"), TETHER_BUILD, Q2POD_ID);
    else
        snprintf(s, sizeof s, tr("Local build · %s"), Q2POD_ID);
    toast(s);
    return 0;
}

static int up_gone(void *ctx, event_t *event) {
    if (up.version == ctx) up.version = 0;
    if (up.channel == ctx) up.channel = 0;
    if (up.check == ctx) up.check = 0;
    return 0;
}

static widget_t *up_row(widget_t *view, const char *icon, int (*click)(void *, event_t *)) {
    widget_t *label = list_row(view, icon, click, 0);
    if (label) widget_on(label, EVT_DESTROY, up_gone, label);
    return label;
}

/* ringnav_fwupdate (system.c): Version, Channel and Check for Updates above stock's TF card row */
void update_rows(widget_t *view) {
    up.version = up_row(view, "system_about", version_click);
    up.channel = up_row(view, "system_update", channel_click);
    up.check = up_row(view, "system_update", up_click);
    for (unsigned i = 0; i < 3; ++i)
        widget_restack(widget_get_child(view, widget_count_children(view) - 1), 0);
    if (!up.thread) up.dev = dev_channel();
    if (up.phase == UP_LOADED && access(UPDATE_TAR, 0)) up.phase = UP_IDLE; /* the file is gone */
    up_show();
}

/* USB storage takes the card: a download stops first, its part deleted (ringnav_usbmode) */
void update_stop(void) {
    if (!up.thread) return;
    up.cancel = 1;
    pthread_join(up.thread, 0);
    up.thread = 0;
}
