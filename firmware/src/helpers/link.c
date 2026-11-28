/* q2link, the Tether link (docs/internals.md#tether-link; companion/docs/protocol.md is the
 * contract): HTTP/1.1 on PORT and the discovery datagram on DISC_PORT, for Tether Companion on a
 * desktop to pair, read the card's manifest and status, and upload and delete the files it manages.
 * demo starts it (link_ui.c) with the Q2's name and firmware, and stops it with SIGTERM; SIGUSR1
 * cancels a pairing shown on the screen. It tells demo what to show in STATE_FILE and reads the
 * battery and the player in UI_FILE, which demo writes. It ends by itself IDLE_S after the last
 * request. One process, one request at a time: a request's body is read before the next is
 * looked at, from at most CONNS connections. --auto (demo's auto sync on the charger) runs only on
 * a network a desktop talked to the Q2 on (NETWORKS), with a paired desktop, and ends AUTO_S after
 * the last request; on any other it exits at once with 3, and with 4 on none (no default route).
 * A firmware install (protocol.md's Firmware) puts the uploaded update.tar at the card's root and
 * asks demo (an install= line in STATE_FILE) to start stock's TF card update; demo's declined= in
 * UI_FILE is the answer when it didn't flash. --version is the installed updater identity.
 * usage: q2link [--name NAME] [--firmware TEXT] [--version ID] [--port N] [--discovery N] [--auto]
 *        q2link --card (the card back, or at boot: the card's manifest written for this Q2, its USB
 *        sync's commit and journal ack taken, link_ui.c) */
#ifndef CARD
#define CARD "/mnt/mmc"
#endif
#ifndef DATA
#define DATA "/mnt/data/tether" /* clients.json and device_id */
#endif
#ifndef MOUNTS
#define MOUNTS "/proc/mounts"
#endif
#ifndef STATE_FILE
#define STATE_FILE "/tmp/q2link.state"
#endif
#ifndef UI_FILE
#define UI_FILE "/tmp/q2link.ui"
#endif
#ifndef COMMIT_FILE
#define COMMIT_FILE DATA "/commit" /* a commit for demo (link_ui.c), kept over a restart */
#endif
#ifndef COMMIT_WAIT_S
#define COMMIT_WAIT_S 20 /* a commit's answer waits this long for demo */
#endif
#define COMMIT_DONE COMMIT_FILE ".done"
#define BUSY_RETRY "Retry-After: 30\r\n"
#ifndef IDLE_S
#define IDLE_S 300
#endif
#ifndef AUTO_S
#define AUTO_S 600 /* an auto sync's link: up this long after its start or last request */
#endif
#ifndef ROUTE_FILE
#define ROUTE_FILE "/proc/net/route"
#endif
#ifndef ARP_FILE
#define ARP_FILE "/proc/net/arp"
#endif
#ifndef PAIR_S
#define PAIR_S 120
#endif
#define PORT 7474
#define DISC_PORT 7475
#define CONNS 4
#define HEAD_MAX 8192
#define TARGET_MAX 4096
#define BODY_MAX (1u << 20)   /* a JSON request's body */
#define CHUNK_MAX (64u << 20) /* an upload's request */
#define RESERVE (64ull << 20) /* free space an upload leaves */
#define SYNC_FSYNC (4u << 20)
#define IO_S 30         /* a request's reads and writes */
#define CONN_IDLE_S 120 /* a kept-alive connection with nothing asked */
#define SEQ_SAVE_S 30   /* accepted sequence numbers reach clients.json this often */
#define SYNC_HOLD_S 30  /* "Syncing" after the last upload or delete, short of a commit */
#define FW_BATTERY 16   /* an install's least battery off the charger, as stock's updater's */
#define PART_AGE_S (7 * 86400)
#define UPLOADS 8
#define CODE_TRIES 5

#include "helpers/link_core.h"
#include "common/sha256.h"

#ifdef LINK_HOST /* test/link.py: the host's headers, on 127.0.0.1 */
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <signal.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/statfs.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>
#define open64 open
#define lseek64 lseek
#define ftruncate64 ftruncate
#define ERRNO errno
#define BIND_ADDR htonl(INADDR_LOOPBACK)
static int stat_of(const char *path, unsigned *mode, long long *mtime) {
    struct stat s;
    if (stat(path, &s)) return -1;
    *mode = s.st_mode, *mtime = s.st_mtime;
    return 0;
}
static int space_of(const char *path, u64 *total, u64 *avail) {
    struct statfs s;
    if (statfs(path, &s)) return -1;
    u64 unit = s.f_frsize ? (u64)s.f_frsize : (u64)s.f_bsize; /* the blocks' size, as statvfs's */
    *total = (u64)s.f_blocks * unit, *avail = (u64)s.f_bavail * unit;
    return 0;
}
static long long mono(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec;
}
#else /* glibc 2.28's declarations, MIPS o32 constants */
#define O_RDONLY 0
#define O_WRONLY 1
#define O_CREAT 0x100
#define O_TRUNC 0x200
#define SEEK_END 2
#define AF_INET 2
#define SOCK_STREAM 2
#define SOCK_DGRAM 1
#define SOL_SOCKET 0xffff
#define SO_REUSEADDR 4
#define SO_SNDTIMEO 0x1005
#define SO_RCVTIMEO 0x1006
#define IPPROTO_TCP 6
#define TCP_NODELAY 1
#define POLLIN 1
#define SIGPIPE 13
#define SIGTERM 15
#define SIGUSR1 16
#define SIG_IGN ((void (*)(int))1)
#define EINTR 4
#define F_OK 0
#define BIND_ADDR 0 /* INADDR_ANY */
struct in_addr {
    unsigned s_addr;
};
struct sockaddr_in {
    unsigned short sin_family, sin_port;
    struct in_addr sin_addr;
    char zero[8];
};
struct pollfd {
    int fd;
    short events, revents;
};
struct timeval {
    long tv_sec, tv_usec;
};
struct dirent { /* tools/peq.py's */
    unsigned ino, off;
    unsigned short reclen;
    unsigned char d_type;
    char d_name[256];
};
int socket(int, int, int), setsockopt(int, int, int, const void *, unsigned),
    bind(int, const void *, unsigned), listen(int, int), accept(int, void *, void *);
int recvfrom(int, void *, unsigned, int, void *, unsigned *),
    sendto(int, const void *, unsigned, int, const void *, unsigned);
int poll(struct pollfd *, unsigned long, int);
int read(int, void *, unsigned), write(int, const void *, unsigned), close(int);
int open64(const char *, int, ...), fsync(int), ftruncate64(int, long long);
long long lseek64(int, long long, int);
int rename(const char *, const char *), unlink(const char *), mkdir(const char *, unsigned),
    rmdir(const char *), access(const char *, int);
int __xstat(int, const char *, void *), statfs64(const char *, void *);
void *opendir(const char *);
struct dirent *readdir(void *);
int closedir(void *);
long time(long *);
int clock_gettime(int, void *);
void (*signal(int, void (*)(int)))(int);
int *__errno_location(void);
#define ERRNO (*__errno_location())
static int stat_of(const char *path, unsigned *mode, long long *mtime) {
    unsigned st[36] = { 0 }; /* o32 struct stat: st_mode word 5, st_mtime 16 (app_user.c) */
    if (__xstat(3, path, st)) return -1;
    *mode = st[5], *mtime = (long)st[16];
    return 0;
}
static int space_of(const char *path, u64 *total, u64 *avail) {
    /* statfs64, MIPS o32: f_bsize word 1, f_frsize 2, then (past a pad word) the 64-bit f_blocks
     * at byte 16 and f_bavail at 48, so a card past 2^32 blocks reports right; the blocks are
     * f_frsize's (statvfs's unit; 9p and virtiofs give a larger f_bsize), f_bsize's without one */
    u64 fs[16] = { 0 };
    unsigned head[4];
    if (statfs64(path, fs)) return -1;
    memcpy(head, fs, sizeof head);
    u64 unit = head[2] ? head[2] : head[1];
    *total = fs[2] * unit, *avail = fs[6] * unit;
    return 0;
}
static long long mono(void) {
    long t[2];
    clock_gettime(1, t); /* CLOCK_MONOTONIC */
    return t[0];
}
#endif

#define TETHER CARD "/.tether"
#define INCOMING TETHER "/incoming"
#define MANIFEST TETHER "/manifest.json"
#define CLIENTS DATA "/clients.json"
#define DEVICE_ID DATA "/device_id"
#define USB_COMMIT TETHER "/commit.json"
#define FW_TAR CARD "/update.tar"          /* the one name stock's TF card update unpacks */
#define USB_ACK TETHER "/journal-ack.json" /* a USB sync's journal ack */
#define MANAGED DATA "/managed"            /* the manifest's link_hash()es, sorted, for demo */
#define REMOVING DATA "/removing"       /* demo's remove requests (link_journal.c): link_hash()es */
#define JOURNAL DATA "/journal"         /* demo's events, a JSON object a line (link_ui.c) */
#define JOURNAL_ACK DATA "/journal-ack" /* the last seq a desktop acknowledged */
#define NETWORKS DATA "/networks" /* the networks desktops talked to the Q2 on: link_network()s */
#define NETWORKS_MAX 8
#define JOURNAL_MAX (4u << 20)
#define JOURNAL_PAGE 1000 /* events an answer gives at most */

typedef struct {
    int fd;
    unsigned have; /* bytes in in */
    long long seen;
    unsigned long used; /* the order connections were last used in */
    char in[HEAD_MAX];
} conn_t;

typedef struct {
    char method[8], target[TARGET_MAX], path[TARGET_MAX], query[TARGET_MAX];
    char client[CLIENT_ID_MAX + 1], seq_text[24], sig[72], range[96];
    u64 length, seq, left; /* left: body bytes not read yet */
    int has_length, close, expect, has_auth;
} req_t;

enum { FW_NONE, FW_ASKED, FW_DECLINED };

typedef struct {
    char sha[65], path[PATH_MAX_BYTES + 1], kind; /* kind: mf_kind's, or 'f' a firmware */
    u64 size, hashed;                             /* hashed: bytes of the part in ctx */
    long long used;
    sha256_t ctx;
} upload_t;

static struct {
    manifest_t mf;
    long long mf_mtime;
    int mf_loaded;
    clients_t cl;
    int cl_dirty;
    long long cl_saved;
    char device_id[40], name[CLIENT_NAME_MAX + 1], firmware[CLIENT_NAME_MAX + 1], version[8];
    struct { /* the card's update.tar, as the last upload or install call found it */
        int known;
        u64 size;
        char sha[65], version[8]; /* version: "" when it isn't a Q2 update */
    } fw;
    int install; /* FW_NONE, FW_ASKED (demo has install_seq to show), FW_DECLINED */
    u64 install_seq;
    struct {
        int on, tries, locked;
        long long until;
        char id[33], client[CLIENT_ID_MAX + 1], name[CLIENT_NAME_MAX + 1], code[8];
    } pair;
    upload_t up[UPLOADS];
    u64 item, of, received;
    long long sync_until, last;
    char state[512];
    unsigned long used;
    volatile int quit, cancel;
    int port, disc_port, autorun, net_kept;
} L;

static char body[BODY_MAX + 1], scratch[1 << 16];
static conn_t conns[CONNS];

/* ---- files ---- */

static int write_all(int fd, const void *data, unsigned n) {
    const char *p = data;
    while (n) {
        int w = write(fd, p, n);
        if (w < 0 && ERRNO == EINTR) continue;
        if (w <= 0) return -1;
        p += w, n -= (unsigned)w;
    }
    return 0;
}

static int fd_flush(void *ctx, const char *data, unsigned n) {
    return write_all(*(int *)ctx, data, n);
}

/* path written whole: to path.tmp, fsynced, renamed over it; mode 0600 when secret */
static int save_json(const char *path, void (*fill)(jw_t *), int secret) {
    char tmp[256];
    snprintf(tmp, sizeof tmp, "%s.tmp", path);
    int fd = open64(tmp, O_WRONLY | O_CREAT | O_TRUNC, secret ? 0600 : 0644);
    if (fd < 0) return -1;
    char buf[8192];
    jw_t w;
    jw_init(&w, buf, sizeof buf);
    w.flush = fd_flush, w.ctx = &fd;
    fill(&w);
    int ok = !jw_end(&w) && !fsync(fd);
    close(fd);
    if (!ok || rename(tmp, path)) {
        unlink(tmp);
        return -1;
    }
    return 0;
}

/* The file at path into buf (size bytes, a NUL after the text): its length, -1 when unreadable or
 * too big */
static long read_file(const char *path, char *buf, unsigned long size) {
    int fd = open64(path, O_RDONLY);
    if (fd < 0) return -1;
    unsigned long n = 0, cap = size - 1;
    for (int r; n < cap && (r = read(fd, buf + n, (unsigned)(cap - n))) > 0;) n += (unsigned)r;
    char extra;
    int more = n >= cap && read(fd, &extra, 1) == 1;
    close(fd);
    if (more || n > cap) return -1;
    buf[n] = 0;
    return (long)n;
}

static int random_bytes(unsigned char *out, unsigned n) {
    int fd = open64("/dev/urandom", O_RDONLY);
    unsigned got = 0;
    for (int r; fd >= 0 && got < n && (r = read(fd, out + got, n - got)) > 0;) got += (unsigned)r;
    if (fd >= 0) close(fd);
    return got == n ? 0 : -1;
}

static int card_present(void) {
    char m[8192];
    long n = read_file(MOUNTS, m, sizeof m);
    if (n < 0) return 0;
    for (const char *p = m; (p = strchr(p, ' ')); ++p)
        if (!strncmp(p, " " CARD " ", sizeof CARD + 1)) return 1;
    return 0;
}

static long long file_size(const char *path) {
    int fd = open64(path, O_RDONLY);
    if (fd < 0) return -1;
    long long n = lseek64(fd, 0, SEEK_END);
    close(fd);
    return n;
}

/* path's folders under the card made, each segment but the last */
static void make_dirs(const char *path) {
    char dir[sizeof CARD + PATH_MAX_BYTES + 2];
    unsigned n = (unsigned)snprintf(dir, sizeof dir, "%s/%s", CARD, path);
    for (unsigned i = sizeof CARD; i < n; ++i)
        if (dir[i] == '/') {
            dir[i] = 0;
            mkdir(dir, 0777);
            dir[i] = '/';
        }
}

/* A deleted file's folders, emptied, removed up to its Music/ or Podcasts/ */
static void prune_dirs(const char *path) {
    if (strncmp(path, "Music/", 6) && strncmp(path, "Podcasts/", 9)) return;
    unsigned root = path[0] == 'M' ? 6 : 9;
    char dir[sizeof CARD + PATH_MAX_BYTES + 2];
    int n = snprintf(dir, sizeof dir, "%s/%s", CARD, path);
    for (int i = n - 1; i > (int)(sizeof CARD + root - 1); --i)
        if (dir[i] == '/') {
            dir[i] = 0;
            if (rmdir(dir)) return;
        }
}

static void card_path(char *out, unsigned cap, const char *path) {
    snprintf(out, cap, "%s/%s", CARD, path);
}

static void part_path(char *out, unsigned cap, const char *sha) {
    snprintf(out, cap, "%s/%s.part", INCOMING, sha);
}

/* ---- the manifest and the clients ---- */

static void mf_fill(jw_t *w) { mf_write(&L.mf, L.device_id, w); }

static void mf_stamp(void) {
    unsigned mode;
    if (stat_of(MANIFEST, &mode, &L.mf_mtime)) L.mf_mtime = -1;
}

/* MANAGED written from the manifest in memory */
static void managed_write(void) {
    unsigned k = 1;
    for (unsigned i = 0; i < L.mf.n; ++i) k += 1 + link_folders(L.mf.f[i].path);
    unsigned *h = malloc(k * sizeof *h);
    const char **paths = malloc((L.mf.n + 1) * sizeof *paths);
    if (!h || !paths) {
        free(h);
        free(paths);
        return;
    }
    for (unsigned i = 0; i < L.mf.n; ++i) paths[i] = L.mf.f[i].path;
    unsigned n = link_managed(paths, L.mf.n, h); /* the files and their folders, for the sheet */
    if (n > k) n = k;
    free(paths);
    mkdir(DATA, 0700);
    int fd = open64(MANAGED ".tmp", O_WRONLY | O_CREAT | O_TRUNC, 0644);
    int ok = fd >= 0 && !write_all(fd, h, n * sizeof *h) && !fsync(fd);
    if (fd >= 0) close(fd);
    if (!ok || rename(MANAGED ".tmp", MANAGED)) unlink(MANAGED ".tmp");
    /* remove requests for files and folders no longer managed (removed at a sync) go */
    unsigned req[512] = { 0 }, managed = n;
    k = 0;
    char raw[sizeof req + 1];
    long got = read_file(REMOVING, raw, sizeof raw);
    if (got > 0) memcpy(req, raw, (unsigned)got);
    for (long i = 0; i < got / 4; ++i) {
        unsigned lo = 0, hi = managed;
        while (lo < hi) {
            unsigned mid = lo + (hi - lo) / 2;
            if (h[mid] < req[i])
                lo = mid + 1;
            else
                hi = mid;
        }
        if (lo < managed && h[lo] == req[i]) req[k++] = req[i];
    }
    if (got > 0 && k * 4 != (unsigned)got) {
        fd = open64(REMOVING ".tmp", O_WRONLY | O_CREAT | O_TRUNC, 0644);
        ok = fd >= 0 && !write_all(fd, req, k * 4) && !fsync(fd);
        if (fd >= 0) close(fd);
        if (!ok || rename(REMOVING ".tmp", REMOVING)) unlink(REMOVING ".tmp");
    }
    free(h);
}

static int mf_save(void) {
    mkdir(TETHER, 0777);
    int r = save_json(MANIFEST, mf_fill, 0);
    mf_stamp();
    managed_write();
    return r;
}

/* The card's manifest read again when it changed on the card (a USB sync), or first written: with
 * no files and this Q2's device_id on a card without one; one of another device_id (another Q2's
 * card, or this one's after a data wipe gave it a new id) rewritten with this Q2's, its files kept
 * and its generation raised */
static void mf_load(void) {
    unsigned mode;
    long long mtime;
    if (stat_of(MANIFEST, &mode, &mtime)) {
        if (!L.mf_loaded) mf_free(&L.mf);
        L.mf_loaded = 1;
        mf_save();
        return;
    }
    if (L.mf_loaded && mtime == L.mf_mtime) return;
    char *buf = malloc(16u << 20);
    long n = buf ? read_file(MANIFEST, buf, 16u << 20) : -1;
    manifest_t m = { 0 };
    const char *v, *ve;
    char id[sizeof L.device_id];
    int parsed = n >= 0 && !mf_parse(&m, buf, (unsigned)n),
        ours = parsed && json_get(buf, buf + n, "device_id", &v, &ve) &&
               json_string(v, ve, id, sizeof id) >= 0 && !strcmp(id, L.device_id);
    free(buf);
    L.mf_loaded = 1;
    L.mf_mtime = mtime;
    if (!parsed) { /* unreadable: kept as it was in memory */
        mf_free(&m);
        return;
    }
    mf_free(&L.mf);
    L.mf = m;
    if (ours) {
        managed_write();
        return;
    }
    ++L.mf.generation;
    mf_save();
}

static void cl_fill(jw_t *w) { clients_write(&L.cl, w); }

static void cl_save(void) {
    mkdir(DATA, 0700);
    if (!save_json(CLIENTS, cl_fill, 1)) L.cl_dirty = 0;
    L.cl_saved = mono();
}

static void load_identity(void) {
    char buf[64 << 10];
    long n = read_file(CLIENTS, buf, sizeof buf);
    if (n < 0 || clients_parse(&L.cl, buf, (unsigned)n)) L.cl.n = 0;
    n = read_file(DEVICE_ID, buf, 65);
    while (n > 0 && (buf[n - 1] == '\n' || buf[n - 1] == ' ')) buf[--n] = 0;
    if (n >= 4 && n < (long)sizeof L.device_id && !strncmp(buf, "q2-", 3) &&
        link_hex_ok(buf + 3, (unsigned)n - 3)) {
        memcpy(L.device_id, buf, (unsigned)n + 1);
        return;
    }
    unsigned char r[6];
    if (random_bytes(r, sizeof r)) memset(r, 0, sizeof r);
    memcpy(L.device_id, "q2-", 3);
    hex_of(r, sizeof r, L.device_id + 3);
    mkdir(DATA, 0700);
    int fd = open64(DEVICE_ID, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd >= 0) {
        write_all(fd, L.device_id, strlen(L.device_id));
        fsync(fd);
        close(fd);
    }
}

/* ---- networks: where auto sync may run ---- */

/* The network the Q2 is on now (link_network: its gateway), into out (cap bytes): 1 when on one.
 * A gateway ARP hasn't resolved yet (nothing went through it since the link came up) gets a
 * datagram to its discard port, and ARP is read again for up to a second, so it is known by its
 * hardware address rather than its address alone. */
static int network_now(char *out, unsigned cap) {
    char route[4096], arp[4096];
    if (read_file(ROUTE_FILE, route, sizeof route) < 0) return 0;
    if (read_file(ARP_FILE, arp, sizeof arp) < 0) arp[0] = 0;
    if (link_network(route, arp, out, cap) <= 0) return 0;
    unsigned ip = 0, part = 0, dots = 0;
    for (const char *p = out; *p; ++p) {
        if (*p == ':') return 1; /* its hardware address */
        if (*p == '.')
            ip |= part << 8 * dots++, part = 0;
        else
            part = part * 10 + (unsigned)(*p - '0');
    }
    ip |= part << 8 * dots; /* network order: the first number lowest */
    int s = socket(AF_INET, SOCK_DGRAM, 0);
    struct sockaddr_in a;
    memset(&a, 0, sizeof a);
    a.sin_family = AF_INET;
    a.sin_port = 9 << 8; /* discard, big-endian */
    a.sin_addr.s_addr = ip;
    if (s >= 0) {
        sendto(s, "", 1, 0, (void *)&a, sizeof a);
        close(s);
    }
    for (int i = 0; i < 10 && s >= 0; ++i) {
        poll((struct pollfd *)0, 0, 100);
        if (read_file(ARP_FILE, arp, sizeof arp) < 0) arp[0] = 0;
        if (link_network(route, arp, out, cap) > 0 && strchr(out, ':')) break;
    }
    return 1;
}

/* NETWORKS's lines into text (cap bytes): the line of net, -1 when not there */
static int network_at(const char *net, char *text, unsigned cap) {
    if (read_file(NETWORKS, text, cap) < 0) text[0] = 0;
    unsigned k = strlen(net);
    int i = 0;
    for (const char *l = text; *l; ++i) {
        const char *e = strchr(l, '\n');
        unsigned n = e ? (unsigned)(e - l) : strlen(l);
        if (n == k && !strncmp(l, net, k)) return i;
        l += n + (e != 0);
    }
    return -1;
}

/* A desktop paired or made a signed call: the network it did on kept in NETWORKS (once a run; at
 * most NETWORKS_MAX, the oldest goes) */
static void network_keep(void) {
    char net[64], text[NETWORKS_MAX * 72 + 72];
    if (L.net_kept || !network_now(net, sizeof net)) return;
    L.net_kept = 1;
    if (network_at(net, text, sizeof text) >= 0) return;
    unsigned lines = 0;
    for (const char *l = text; (l = strchr(l, '\n')); ++l) ++lines;
    char *keep = text;
    for (; lines >= NETWORKS_MAX; --lines) keep = strchr(keep, '\n') + 1;
    char out[sizeof text + sizeof net];
    int n = snprintf(out, sizeof out, "%s%s\n", keep, net);
    mkdir(DATA, 0700);
    int fd = open64(NETWORKS ".tmp", O_WRONLY | O_CREAT | O_TRUNC, 0644);
    int ok = fd >= 0 && !write_all(fd, out, (unsigned)n) && !fsync(fd);
    if (fd >= 0) close(fd);
    if (!ok || rename(NETWORKS ".tmp", NETWORKS)) unlink(NETWORKS ".tmp");
}

/* Whether an auto sync may run: 0 when a desktop is paired and has talked to the Q2 on this
 * network; 4 on no network yet (no default route: demo tries again soon); else 3 */
static int network_known(void) {
    char net[64], text[NETWORKS_MAX * 72 + 72];
    if (!L.cl.n) return 3;
    if (!network_now(net, sizeof net)) return 4;
    return network_at(net, text, sizeof text) >= 0 ? 0 : 3;
}

/* Parts untouched for PART_AGE_S go */
static void parts_clean(void) {
    void *d = opendir(INCOMING);
    long long now = time(0);
    for (struct dirent *e; d && (e = readdir(d));) {
        char path[512];
        unsigned mode, n = strlen(e->d_name);
        long long mtime;
        if (n < 6 || strcmp(e->d_name + n - 5, ".part")) continue;
        snprintf(path, sizeof path, "%s/%s", INCOMING, e->d_name);
        if (!stat_of(path, &mode, &mtime) && now - mtime > PART_AGE_S) unlink(path);
    }
    if (d) closedir(d);
}

/* ---- what demo shows ---- */

static int syncing(void) { return L.sync_until > mono(); }

static void state_write(void) {
    char s[sizeof L.state];
    int n = snprintf(s, sizeof s, "state=%s\npaired=%u\n",
                     syncing() ? "syncing"
                     : L.cl.n  ? "paired"
                               : "waiting",
                     L.cl.n);
    if (L.pair.on)
        n += snprintf(s + n, sizeof s - (unsigned)n, "code=%s\nclient=%s\n", L.pair.code,
                      L.pair.name);
    if (L.install == FW_ASKED)
        n += snprintf(s + n, sizeof s - (unsigned)n, "install=%llu\n", L.install_seq);
    if (syncing())
        snprintf(s + n, sizeof s - (unsigned)n, "item=%llu\nof=%llu\n", L.of ? L.item : L.received,
                 L.of);
    if (!strcmp(s, L.state)) return;
    int fd = open64(STATE_FILE ".tmp", O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd < 0) return;
    int ok = !write_all(fd, s, strlen(s));
    close(fd);
    if (ok && !rename(STATE_FILE ".tmp", STATE_FILE)) memcpy(L.state, s, sizeof s);
}

/* UI_FILE's key=value number, -1 when it has none */
static long long ui_value(const char *ui, const char *key) {
    unsigned k = strlen(key);
    for (const char *p = ui; p && *p; p = strchr(p, '\n') ? strchr(p, '\n') + 1 : 0)
        if (!strncmp(p, key, k) && p[k] == '=') {
            u64 v = 0;
            const char *s = p + k + 1;
            if (*s < '0' || *s > '9') return -1;
            for (; *s >= '0' && *s <= '9'; ++s) v = v * 10 + (u64)(*s - '0');
            return (long long)v;
        }
    return -1;
}

/* ---- HTTP ---- */

static const char *reason(int status) {
    switch (status) {
    case 100:
        return "Continue";
    case 200:
        return "OK";
    case 201:
        return "Created";
    case 202:
        return "Accepted";
    case 304:
        return "Not Modified";
    case 400:
        return "Bad Request";
    case 401:
        return "Unauthorized";
    case 403:
        return "Forbidden";
    case 404:
        return "Not Found";
    case 409:
        return "Conflict";
    case 413:
        return "Payload Too Large";
    case 422:
        return "Unprocessable Entity";
    case 423:
        return "Locked";
    case 503:
        return "Service Unavailable";
    case 507:
        return "Insufficient Storage";
    default:
        return "Internal Server Error";
    }
}

/* The response's head: status, a JSON body of n bytes (or none for 304), extra header lines */
static int head(conn_t *c, req_t *r, int status, u64 n, const char *extra) {
    char h[512], length[96] = "";
    if (r->left) r->close = 1; /* a body not read: the connection can't go on */
    if (status != 304)
        snprintf(length, sizeof length,
                 "Content-Type: application/json\r\nContent-Length: %llu\r\n", n);
    int k = snprintf(h, sizeof h, "HTTP/1.1 %d %s\r\n%sConnection: %s\r\n%s\r\n", status,
                     reason(status), length, r->close ? "close" : "keep-alive", extra ? extra : "");
    return write_all(c->fd, h, (unsigned)k);
}

static void reply(conn_t *c, req_t *r, int status, const char *json) {
    unsigned n = strlen(json);
    if (head(c, r, status, n + 1, 0) || write_all(c->fd, json, n) || write_all(c->fd, "\n", 1))
        r->close = 1;
}

/* An error: {"error": code, "message": text} and the extra members (", \"seq\": 4") */
static void fail_with(conn_t *c, req_t *r, int status, const char *code, const char *text,
                      const char *extra, const char *headers) {
    char buf[512];
    jw_t w;
    jw_init(&w, buf, sizeof buf);
    jw_raw(&w, "{\"error\": ");
    jw_str(&w, code);
    jw_raw(&w, ", \"message\": ");
    jw_str(&w, text);
    if (extra) jw_raw(&w, extra);
    jw_raw(&w, "}");
    if (head(c, r, status, w.n + 1, headers) || write_all(c->fd, buf, w.n) ||
        write_all(c->fd, "\n", 1))
        r->close = 1;
}

static void fail(conn_t *c, req_t *r, int status, const char *code, const char *text) {
    fail_with(c, r, status, code, text, 0, 0);
}

/* Up to n body bytes into dst, those already read with the head first: the count, 0 at its end, -1
 * when the connection failed or timed out */
static int body_read(conn_t *c, req_t *r, char *dst, unsigned n) {
    if (!r->left) return 0;
    if (n > r->left) n = (unsigned)r->left;
    int got;
    if (c->have) {
        got = (int)(c->have < n ? c->have : n);
        memcpy(dst, c->in, (unsigned)got);
        memmove(c->in, c->in + got, c->have - (unsigned)got);
        c->have -= (unsigned)got;
    } else {
        do got = read(c->fd, dst, n);
        while (got < 0 && ERRNO == EINTR);
        if (got <= 0) return -1;
    }
    r->left -= (unsigned)got;
    return got;
}

/* The whole body into body[] (at most BODY_MAX) and its hash: 0, else replied or failed */
static int body_all(conn_t *c, req_t *r, unsigned *n, char hex[65]) {
    if (r->length > BODY_MAX) {
        fail(c, r, 413, "too_large", "The request body is too large.");
        return -1;
    }
    if (r->expect && r->length) write_all(c->fd, "HTTP/1.1 100 Continue\r\n\r\n", 25);
    *n = 0;
    for (int got; (got = body_read(c, r, body + *n, BODY_MAX - *n)) > 0;) *n += (unsigned)got;
    if (r->left) return -1; /* the connection broke: no answer */
    body[*n] = 0;
    unsigned char h[32];
    sha256(body, *n, h);
    hex_of(h, 32, hex);
    return 0;
}

static int header_is(const char *line, const char *name, const char **value) {
    unsigned k = strlen(name);
    for (unsigned i = 0; i < k; ++i) {
        char a = line[i], b = name[i];
        if (a >= 'A' && a <= 'Z') a = (char)(a + 32);
        if (a != b) return 0;
    }
    if (line[k] != ':') return 0;
    const char *v = line + k + 1;
    while (*v == ' ' || *v == '\t') ++v;
    *value = v;
    return 1;
}

static void copy_to(char *dst, unsigned cap, const char *src) {
    unsigned n = strlen(src);
    if (n >= cap) n = cap - 1;
    memcpy(dst, src, n);
    dst[n] = 0;
}

/* The request in c->in's first n bytes (its head, CRLF-ended lines, NULs in place of the line
 * ends): 0, -1 for a malformed one */
static int parse_head(char *h, req_t *r) {
    memset(r, 0, sizeof *r);
    char *sp1 = strchr(h, ' '), *sp2 = sp1 ? strchr(sp1 + 1, ' ') : 0;
    if (!sp1 || !sp2 || sp1 - h >= (int)sizeof r->method || sp2 - sp1 - 1 >= TARGET_MAX) return -1;
    *sp1 = *sp2 = 0;
    copy_to(r->method, sizeof r->method, h);
    copy_to(r->target, sizeof r->target, sp1 + 1);
    if (strcmp(sp2 + 1, "HTTP/1.1")) r->close = 1;
    if (strncmp(sp2 + 1, "HTTP/1.", 7)) return -1;
    char *q = strchr(r->target, '?');
    copy_to(r->path, sizeof r->path, r->target);
    if (q) {
        r->path[q - r->target] = 0;
        copy_to(r->query, sizeof r->query, q + 1);
    }
    for (char *line = h + strlen(h) + 2; *line; line += strlen(line) + 2) {
        const char *v;
        if (header_is(line, "content-length", &v)) {
            if (!link_u64(v, &r->length)) return -1;
            r->has_length = 1;
        } else if (header_is(line, "content-range", &v))
            copy_to(r->range, sizeof r->range, v);
        else if (header_is(line, "connection", &v)) {
            if (!strcmp(v, "close") || !strcmp(v, "Close")) r->close = 1;
        } else if (header_is(line, "expect", &v))
            r->expect = !strcmp(v, "100-continue");
        else if (header_is(line, "transfer-encoding", &v))
            return -1; /* no chunked bodies */
        else if (header_is(line, "x-tether-client", &v)) {
            copy_to(r->client, sizeof r->client, v);
            r->has_auth |= 1;
        } else if (header_is(line, "x-tether-seq", &v)) {
            copy_to(r->seq_text, sizeof r->seq_text, v);
            r->has_auth |= 2;
        } else if (header_is(line, "x-tether-sig", &v)) {
            copy_to(r->sig, sizeof r->sig, v);
            r->has_auth |= 4;
        }
    }
    r->left = r->length;
    return 0;
}

/* ---- signed requests ---- */

/* A signed request's client and sequence number, before its body: the client's index, else -1
 * with the answer given */
static int auth_head(conn_t *c, req_t *r) {
    int i = r->has_auth == 7 ? clients_find(&L.cl, r->client) : -1;
    if (i < 0) {
        fail(c, r, 401, "unpaired", "This desktop is not paired with the Q2.");
        return -1;
    }
    if (!link_u64(r->seq_text, &r->seq)) {
        fail(c, r, 400, "bad_request", "X-Tether-Seq is not a number.");
        return -1;
    }
    if (r->seq <= L.cl.c[i].seq) {
        char extra[48];
        snprintf(extra, sizeof extra, ", \"seq\": %llu", L.cl.c[i].seq);
        fail_with(c, r, 401, "stale", "The sequence number was used already.", extra, 0);
        return -1;
    }
    return i;
}

static int sig_ok(int i, req_t *r, const char *body_hex) {
    char want[65];
    link_sign(L.cl.c[i].token, r->method, r->target, r->seq_text, body_hex, want);
    return link_sig_eq(want, r->sig);
}

/* The body's signature checked and the sequence number taken: 1, else 0 with the answer given */
static int auth_body(conn_t *c, req_t *r, int i, const char *body_hex) {
    if (!sig_ok(i, r, body_hex)) {
        fail(c, r, 401, "bad_signature", "The request signature is wrong.");
        return 0;
    }
    L.cl.c[i].seq = r->seq;
    L.cl_dirty = 1;
    network_keep();
    return 1;
}

/* ---- calls ---- */

static const char EMPTY_HEX[] = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855";

static void call_hello(conn_t *c, req_t *r) {
    int i = r->has_auth == 7 ? clients_find(&L.cl, r->client) : -1, paired = 0;
    u64 seq;
    if (i >= 0 && link_u64(r->seq_text, &seq) && sig_ok(i, r, EMPTY_HEX)) {
        paired = 1;
        if (seq > L.cl.c[i].seq) L.cl.c[i].seq = seq, L.cl_dirty = 1;
    }
    char buf[512];
    jw_t w;
    jw_init(&w, buf, sizeof buf);
    jw_raw(&w, "{\"tether\": 1, \"device_id\": ");
    jw_str(&w, L.device_id);
    jw_raw(&w, ", \"name\": ");
    jw_str(&w, L.name);
    jw_raw(&w, ", \"model\": \"Shanling Q2\", \"firmware\": ");
    jw_str(&w, L.firmware);
    if (L.version[0]) {
        jw_raw(&w, ", \"version\": ");
        jw_str(&w, L.version);
    }
    jw_raw(&w, ", \"features\": [\"firmware\"]");
    jw_raw(&w, paired ? ", \"paired\": true}" : ", \"paired\": false}");
    reply(c, r, 200, buf);
}

static int body_text(const char *key, char *out, unsigned cap, unsigned n) {
    const char *v, *ve;
    return json_get(body, body + n, key, &v, &ve) ? json_string(v, ve, out, cap) : -1;
}

static void call_pair_start(conn_t *c, req_t *r, unsigned n) {
    char id[CLIENT_ID_MAX + 1], name[256];
    unsigned char rnd[20];
    if (body_text("client_id", id, sizeof id, n) < 0 || !link_client_id_ok(id)) {
        fail(c, r, 400, "bad_request", "client_id is missing or not an id.");
        return;
    }
    if (body_text("client_name", name, sizeof name, n) < 0) copy_to(name, sizeof name, "A desktop");
    if (random_bytes(rnd, sizeof rnd)) {
        fail(c, r, 500, "internal", "No random numbers.");
        return;
    }
    hex_of(rnd, 16, L.pair.id);
    unsigned code =
        ((unsigned)rnd[16] << 24 | (unsigned)rnd[17] << 16 | (unsigned)rnd[18] << 8 | rnd[19]) %
        1000000;
    snprintf(L.pair.code, sizeof L.pair.code, "%06u", code);
    copy_to(L.pair.client, sizeof L.pair.client, id);
    link_name(name, L.pair.name);
    if (!L.pair.name[0]) copy_to(L.pair.name, sizeof L.pair.name, "A desktop");
    L.pair.on = 1, L.pair.tries = 0, L.pair.locked = 0, L.pair.until = mono() + PAIR_S;
    char out[128];
    snprintf(out, sizeof out, "{\"pairing\": \"%s\", \"expires_in\": %d}", L.pair.id, PAIR_S);
    reply(c, r, 200, out);
}

static void call_pair_finish(conn_t *c, req_t *r, unsigned n) {
    char pairing[40], id[CLIENT_ID_MAX + 1], code[16];
    if (body_text("pairing", pairing, sizeof pairing, n) < 0 ||
        body_text("client_id", id, sizeof id, n) < 0 ||
        body_text("code", code, sizeof code, n) < 0) {
        fail(c, r, 400, "bad_request", "pairing, client_id and code are needed.");
        return;
    }
    if (L.pair.locked && !strcmp(pairing, L.pair.id)) {
        fail(c, r, 423, "pairing_locked", "Too many wrong codes: start pairing again.");
        return;
    }
    if (!L.pair.on || strcmp(pairing, L.pair.id) || strcmp(id, L.pair.client)) {
        fail(c, r, 404, "not_found", "No such pairing: it ended or expired.");
        return;
    }
    if (strcmp(code, L.pair.code)) {
        if (++L.pair.tries >= CODE_TRIES) {
            L.pair.on = 0, L.pair.locked = 1;
            fail(c, r, 423, "pairing_locked", "Too many wrong codes: start pairing again.");
        } else
            fail(c, r, 401, "bad_code", "The code is wrong.");
        return;
    }
    unsigned char t[32];
    char token[65];
    if (random_bytes(t, sizeof t)) {
        fail(c, r, 500, "internal", "No random numbers.");
        return;
    }
    hex_of(t, 32, token);
    clients_add(&L.cl, id, L.pair.name, token, time(0));
    cl_save();
    network_keep();
    L.pair.on = 0;
    char out[192];
    snprintf(out, sizeof out, "{\"device_id\": \"%s\", \"token\": \"%s\"}", L.device_id, token);
    reply(c, r, 200, out);
}

static u64 journal_last(void);

static void call_status(conn_t *c, req_t *r) {
    char ui[512], buf[1024];
    if (read_file(UI_FILE, ui, sizeof ui) < 0) ui[0] = 0;
    long long battery = ui_value(ui, "battery"),
              left = L.last + (L.autorun ? AUTO_S : IDLE_S) - mono();
    int present = card_present();
    u64 total = 0, avail = 0;
    if (present) {
        mf_load();
        space_of(CARD, &total, &avail);
    }
    jw_t w;
    jw_init(&w, buf, sizeof buf);
    jw_raw(&w, "{\"battery\": ");
    if (battery < 0)
        jw_raw(&w, "null");
    else
        jw_i64(&w, battery);
    jw_raw(&w, ui_value(ui, "charging") > 0 ? ", \"charging\": true" : ", \"charging\": false");
    jw_raw(&w, present ? ", \"card\": {\"present\": true, \"total\": "
                       : ", \"card\": {\"present\": false, \"total\": ");
    jw_u64(&w, total);
    jw_raw(&w, ", \"free\": ");
    jw_u64(&w, avail);
    jw_raw(&w, ", \"managed\": ");
    jw_u64(&w, present ? mf_bytes(&L.mf) : 0);
    jw_raw(&w, ui_value(ui, "playing") > 0 ? "}, \"playing\": true" : "}, \"playing\": false");
    jw_raw(&w, ", \"link\": {\"via\": \"wifi\", \"idle_off_in\": ");
    jw_i64(&w, left < 0 ? 0 : left);
    jw_raw(&w, "}, \"manifest_generation\": ");
    jw_u64(&w, L.mf.generation);
    jw_raw(&w, ", \"journal_last\": ");
    jw_u64(&w, journal_last());
    jw_raw(&w, "}");
    reply(c, r, 200, buf);
}

static int need_card(conn_t *c, req_t *r) {
    if (card_present()) {
        mf_load();
        return 1;
    }
    fail(c, r, 503, "card_missing", "There is no card in the Q2, or it is in USB mode.");
    return 0;
}

static void call_manifest(conn_t *c, req_t *r) {
    char want[32];
    u64 g;
    if (link_query(r->query, "if_generation", want, sizeof want) >= 0 && link_u64(want, &g) &&
        g == L.mf.generation) {
        head(c, r, 304, 0, 0);
        return;
    }
    int fd = open64(MANIFEST, O_RDONLY);
    long long n = fd < 0 ? -1 : lseek64(fd, 0, SEEK_END);
    if (n < 0 || lseek64(fd, 0, 0) != 0) {
        if (fd >= 0) close(fd);
        fail(c, r, 500, "internal", "The manifest can't be read.");
        return;
    }
    if (head(c, r, 200, (u64)n, 0)) r->close = 1;
    for (int got; !r->close && n > 0 && (got = read(fd, scratch, sizeof scratch)) > 0; n -= got)
        if (write_all(c->fd, scratch, (unsigned)got)) r->close = 1;
    if (n) r->close = 1;
    close(fd);
}

static upload_t *upload_of(const char *sha) {
    for (int i = 0; i < UPLOADS; ++i)
        if (L.up[i].sha[0] && !strcmp(L.up[i].sha, sha)) return &L.up[i];
    return 0;
}

static int lower_sha(const char *in, char out[65]) {
    if (strlen(in) != 64 || !link_hex_ok(in, 64)) return 0;
    for (int i = 0; i < 65; ++i) out[i] = in[i] >= 'A' && in[i] <= 'F' ? (char)(in[i] + 32) : in[i];
    return 1;
}

/* A path on the card that the manifest doesn't list */
static int unmanaged(const char *path) {
    char full[sizeof CARD + PATH_MAX_BYTES + 2];
    card_path(full, sizeof full, path);
    return mf_find(&L.mf, path) < 0 && !access(full, F_OK);
}

static void call_upload_start(conn_t *c, req_t *r, unsigned n) {
    char path[PATH_MAX_BYTES + 1], sha_in[72], sha[65], kind[16], part[160];
    const char *v, *ve;
    u64 size;
    int pn = body_text("path", path, sizeof path, n), kn = body_text("kind", kind, sizeof kind, n),
        fw = kn >= 0 && !strcmp(kind, "firmware");
    /* a firmware goes only to update.tar, and nothing else does */
    if (pn < 0 || (fw ? strcmp(path, "update.tar") : !link_path_ok(path, (unsigned)pn, 0))) {
        fail(c, r, 400, "bad_path", "The path is not one the Q2 takes.");
        return;
    }
    if (body_text("sha256", sha_in, sizeof sha_in, n) < 0 || !lower_sha(sha_in, sha) || kn < 0 ||
        (!fw && !mf_kind(kind)) || !json_get(body, body + n, "size", &v, &ve) ||
        !json_u64(v, ve, &size)) {
        fail(c, r, 400, "bad_request", "size, sha256 and kind are needed.");
        return;
    }
    if (!need_card(c, r)) return;
    if (!fw && unmanaged(path)) {
        fail(c, r, 409, "conflict", "A file the desktop didn't place is at that path.");
        return;
    }
    part_path(part, sizeof part, sha);
    long long have = file_size(part);
    if (have > (long long)size) {
        unlink(part);
        have = -1;
    }
    have = have < 0 ? 0 : have;
    u64 total, avail, need = (fw ? 2 * size : size) - (u64)have; /* stock unpacks a tar beside it */
    if (space_of(CARD, &total, &avail) || avail < RESERVE || need > avail - RESERVE) {
        fail(c, r, 507, "no_space", "The card hasn't room for it.");
        return;
    }
    upload_t *u = upload_of(sha);
    if (!u) { /* a free slot, else the least recently used */
        u = &L.up[0];
        for (int i = 1; i < UPLOADS; ++i)
            if (!L.up[i].sha[0] || (u->sha[0] && L.up[i].used < u->used)) u = &L.up[i];
        memset(u, 0, sizeof *u);
        memcpy(u->sha, sha, 65);
        u->hashed = ~0ull;
    }
    copy_to(u->path, sizeof u->path, path);
    u->size = size, u->kind = fw ? 'f' : mf_kind(kind), u->used = mono();
    if (json_get(body, body + n, "progress", &v, &ve)) {
        const char *a, *ae;
        if (json_get(v, ve, "item", &a, &ae)) json_u64(a, ae, &L.item);
        if (json_get(v, ve, "of", &a, &ae)) json_u64(a, ae, &L.of);
    }
    L.sync_until = mono() + SYNC_HOLD_S;
    char out[160];
    snprintf(out, sizeof out, "{\"upload\": \"%s\", \"offset\": %lld}", sha, have);
    reply(c, r, 200, out);
}

/* The part's first n bytes into u's hash, when it doesn't hold them: 0, -1 unreadable */
static int hash_prefix(upload_t *u, int fd, u64 n) {
    if (u->hashed == n) return 0;
    sha256_init(&u->ctx);
    u->hashed = 0;
    if (lseek64(fd, 0, 0) != 0) return -1;
    while (u->hashed < n) {
        u64 want = n - u->hashed;
        int got = read(fd, scratch, want < sizeof scratch ? (unsigned)want : sizeof scratch);
        if (got <= 0) return -1;
        sha256_update(&u->ctx, scratch, (unsigned)got);
        u->hashed += (unsigned)got;
    }
    return 0;
}

/* The card's root folder's entries on the card (a rename into it, before stock reads it) */
static void card_sync(void) {
    int fd = open64(CARD, O_RDONLY);
    if (fd < 0) return;
    fsync(fd);
    close(fd);
}

/* L.fw: the card's update.tar of size bytes and that hash, its first bytes (n of head) read for
 * its version */
static void fw_found(u64 size, const char *sha, const char *head, unsigned n) {
    L.fw.known = 1, L.fw.size = size;
    memcpy(L.fw.sha, sha, 65);
    if (!link_fw_info(head, n, L.fw.version)) L.fw.version[0] = 0;
}

/* A complete firmware part in place of the card's update.tar; the manifest unchanged */
static void fw_finish(conn_t *c, req_t *r, upload_t *u, const char *part) {
    char head[1024], out[96];
    if (rename(part, FW_TAR)) {
        fail(c, r, 507, "no_space", "The file could not be put in place.");
        return;
    }
    card_sync();
    int fd = open64(FW_TAR, O_RDONLY), n = fd < 0 ? 0 : read(fd, head, sizeof head);
    if (fd >= 0) close(fd);
    fw_found(u->size, u->sha, head, n > 0 ? (unsigned)n : 0);
    ++L.received; /* "Syncing · 1 file" */
    snprintf(out, sizeof out, "{\"path\": \"update.tar\", \"generation\": %llu}", L.mf.generation);
    memset(u, 0, sizeof *u);
    reply(c, r, 201, out);
}

/* A complete part checked and moved to its path, the manifest updated */
static void upload_finish(conn_t *c, req_t *r, upload_t *u, const char *part) {
    unsigned char digest[32];
    char hex[65];
    sha256_t done = u->ctx;
    sha256_final(&done, digest);
    hex_of(digest, 32, hex);
    if (strcmp(hex, u->sha)) {
        unlink(part);
        memset(u, 0, sizeof *u);
        fail(c, r, 422, "hash_mismatch", "The file's SHA-256 is not the one announced.");
        return;
    }
    if (u->kind == 'f') {
        fw_finish(c, r, u, part);
        return;
    }
    if (unmanaged(u->path)) {
        fail(c, r, 409, "conflict", "A file the desktop didn't place is at that path.");
        return;
    }
    char full[sizeof CARD + PATH_MAX_BYTES + 2];
    card_path(full, sizeof full, u->path);
    make_dirs(u->path);
    if (rename(part, full) || mf_set(&L.mf, u->path, u->size, u->sha, u->kind, time(0))) {
        fail(c, r, 507, "no_space", "The file could not be put in place.");
        return;
    }
    ++L.mf.generation;
    mf_save();
    ++L.received;
    char out[PATH_MAX_BYTES * 2 + 64];
    jw_t w;
    jw_init(&w, out, sizeof out);
    jw_raw(&w, "{\"path\": ");
    jw_str(&w, u->path);
    jw_raw(&w, ", \"generation\": ");
    jw_u64(&w, L.mf.generation);
    jw_raw(&w, "}");
    memset(u, 0, sizeof *u);
    reply(c, r, 201, out);
}

/* PUT /v1/uploads/<sha>: the bytes at the part's end, the signature checked once they are in */
static void call_upload_put(conn_t *c, req_t *r, int ci, const char *sha_in) {
    char sha[65], part[160];
    upload_t *u = lower_sha(sha_in, sha) ? upload_of(sha) : 0;
    if (!u) {
        fail(c, r, 404, "not_found", "No such upload: start it with POST /v1/uploads.");
        return;
    }
    if (r->length > CHUNK_MAX) {
        fail(c, r, 413, "too_large", "Send at most 64 MB a request.");
        return;
    }
    u64 a = 0, b = 0, size = u->size;
    int finish = r->has_length && !r->length && !strncmp(r->range, "bytes */", 8) &&
                 link_u64(r->range + 8, &size);
    if (!r->has_length || (!finish && !link_range(r->range, &a, &b, &size))) {
        fail(c, r, 400, "bad_request", "Content-Length and Content-Range are needed.");
        return;
    }
    if (!need_card(c, r)) return;
    mkdir(TETHER, 0777);
    mkdir(INCOMING, 0777);
    part_path(part, sizeof part, sha);
    int fd = open64(part, O_WRONLY | O_CREAT, 0644);
    long long at = fd < 0 ? -1 : lseek64(fd, 0, SEEK_END);
    if (at < 0) {
        if (fd >= 0) close(fd);
        fail(c, r, 503, "card_missing", "The card can't be written.");
        return;
    }
    char extra[48];
    snprintf(extra, sizeof extra, ", \"offset\": %lld", at);
    if (size != u->size || (finish ? (u64)at != size : a != (u64)at)) {
        close(fd);
        fail_with(c, r, 400, "bad_range", "The range doesn't start at the part's end.", extra, 0);
        return;
    }
    if (!finish && b - a + 1 != r->length) {
        close(fd);
        fail(c, r, 400, "bad_request", "Content-Length doesn't match Content-Range.");
        return;
    }
    int rfd = open64(part, O_RDONLY);
    if (rfd < 0 || hash_prefix(u, rfd, (u64)at)) {
        if (rfd >= 0) close(rfd);
        close(fd);
        fail(c, r, 503, "card_missing", "The part can't be read.");
        return;
    }
    close(rfd);
    if (r->expect && r->length) write_all(c->fd, "HTTP/1.1 100 Continue\r\n\r\n", 25);
    sha256_t bh;
    sha256_init(&bh);
    u64 since = 0;
    int bad = 0;
    for (int got; (got = body_read(c, r, scratch, sizeof scratch)) > 0;) {
        sha256_update(&bh, scratch, (unsigned)got);
        if (!bad && write_all(fd, scratch, (unsigned)got)) bad = 1;
        if (!bad) sha256_update(&u->ctx, scratch, (unsigned)got), u->hashed += (unsigned)got;
        if ((since += (unsigned)got) >= SYNC_FSYNC) fsync(fd), since = 0;
    }
    fsync(fd);
    u->used = mono();
    if (r->left || bad) { /* the connection broke, or the card is full: what came stays */
        long long now = lseek64(fd, 0, SEEK_END);
        if (bad || now < 0 || (u64)now != u->hashed) u->hashed = ~0ull;
        close(fd);
        if (bad) fail(c, r, 507, "no_space", "The card is full.");
        return;
    }
    unsigned char digest[32];
    char hex[65];
    sha256_final(&bh, digest);
    hex_of(digest, 32, hex);
    if (!auth_body(c, r, ci, hex)) {
        if (ftruncate64(fd, at)) unlink(part); /* unsigned bytes go */
        u->hashed = ~0ull;
        close(fd);
        return;
    }
    close(fd);
    L.sync_until = mono() + SYNC_HOLD_S;
    if (u->hashed == u->size) {
        upload_finish(c, r, u, part);
        return;
    }
    char out[64];
    snprintf(out, sizeof out, "{\"offset\": %llu}", u->hashed);
    reply(c, r, 200, out);
}

static void call_upload_drop(conn_t *c, req_t *r, const char *sha_in) {
    char sha[65], part[160];
    if (!lower_sha(sha_in, sha)) {
        fail(c, r, 404, "not_found", "No such upload.");
        return;
    }
    if (!need_card(c, r)) return;
    part_path(part, sizeof part, sha);
    unlink(part);
    upload_t *u = upload_of(sha);
    if (u) memset(u, 0, sizeof *u);
    reply(c, r, 200, "{}");
}

static void call_file_drop(conn_t *c, req_t *r) {
    char path[PATH_MAX_BYTES + 1], full[sizeof CARD + PATH_MAX_BYTES + 2];
    int n = link_query(r->query, "path", path, sizeof path);
    if (n < 0 || !link_path_ok(path, (unsigned)n, 0)) {
        fail(c, r, 400, "bad_path", "The path is not one the Q2 takes.");
        return;
    }
    if (!need_card(c, r)) return;
    int i = mf_find(&L.mf, path);
    if (i < 0) {
        fail(c, r, 403, "not_managed", "The desktop didn't place that file.");
        return;
    }
    card_path(full, sizeof full, L.mf.f[i].path);
    unlink(full);
    prune_dirs(L.mf.f[i].path);
    mf_drop(&L.mf, i);
    ++L.mf.generation;
    mf_save();
    L.sync_until = mono() + SYNC_HOLD_S;
    char out[48];
    snprintf(out, sizeof out, "{\"generation\": %llu}", L.mf.generation);
    reply(c, r, 200, out);
}

/* A commit's added and removed paths in its n bytes of JSON written to fd as COMMIT_FILE lines
 * ("+/mnt/mmc/<path>" added, "-/mnt/mmc/<path>" removed), or only checked when fd is -1: 0, -1 for
 * a path that isn't one, -2 for a failed write */
static int commit_paths(const char *json, unsigned n, int fd) {
    static const char *const keys[] = { "added", "removed" };
    char path[PATH_MAX_BYTES + 1], line[PATH_MAX_BYTES + sizeof CARD + 4];
    if (!json_skip(json, json + n, 0)) return -1;
    for (int k = 0; k < 2; ++k) {
        const char *v, *ve, *a, *ae;
        json_iter_t it;
        if (!json_get(json, json + n, keys[k], &v, &ve)) continue;
        if (!json_iter_begin(&it, v, ve)) return -1;
        while (json_iter_next(&it, &a, &ae)) {
            int pn = json_string(a, ae, path, sizeof path);
            if (pn < 0 || !link_path_ok(path, (unsigned)pn, 0)) return -1;
            int ln = snprintf(line, sizeof line, "%c%s/%s\n", k ? '-' : '+', CARD, path);
            if (fd >= 0 && write_all(fd, line, (unsigned)ln)) return -2;
        }
        if (!it.p) return -1;
    }
    return 0;
}

/* A commit for demo, in COMMIT_FILE under a new seq: the lines of one demo hasn't taken yet (its
 * seq not in COMMIT_DONE), then this one's. The seq, 0 when it can't be written or (*bad) a path
 * isn't one. */
static u64 commit_write(const char *json, unsigned n, int *bad) {
    *bad = commit_paths(json, n, -1) < 0;
    if (*bad) return 0;
    char done[32], first[32], head[32];
    u64 seq = (u64)time(0) * 1000, last = 0, taken = 0;
    if (read_file(COMMIT_DONE, done, sizeof done) < 0 || !link_u64(done, &taken)) taken = 0;
    int old = open64(COMMIT_FILE, O_RDONLY),
        fd = open64(COMMIT_FILE ".tmp", O_WRONLY | O_CREAT | O_TRUNC, 0644);
    int got = old < 0 ? 0 : read(old, first, sizeof first - 1);
    first[got > 0 ? got : 0] = 0;
    char *nl = strchr(first, '\n');
    if (nl) *nl = 0;
    int pending = nl && link_u64(first, &last) && last != taken;
    if (last >= seq) seq = last + 1;
    int ok = fd >= 0;
    snprintf(head, sizeof head, "%llu\n", seq);
    if (ok) ok = !write_all(fd, head, strlen(head));
    if (ok && pending) {
        long long at = (long long)(nl - first) + 1;
        ok = lseek64(old, at, 0) == at;
        for (int r; ok && (r = read(old, scratch, sizeof scratch)) > 0;)
            ok = !write_all(fd, scratch, (unsigned)r);
    }
    if (old >= 0) close(old);
    if (ok) ok = !commit_paths(json, n, fd) && !fsync(fd);
    if (fd >= 0) close(fd);
    if (!ok || rename(COMMIT_FILE ".tmp", COMMIT_FILE)) {
        unlink(COMMIT_FILE ".tmp");
        return 0;
    }
    return seq;
}

/* demo's answer to commit seq: whether COMMIT_DONE holds it */
static int commit_done(u64 seq) {
    char done[32];
    u64 v;
    return read_file(COMMIT_DONE, done, sizeof done) > 0 && link_u64(done, &v) && v == seq;
}

static void call_commit(conn_t *c, req_t *r, unsigned n) {
    char ui[512];
    if (!need_card(c, r)) return;
    if (read_file(UI_FILE, ui, sizeof ui) < 0) ui[0] = 0;
    if (ui_value(ui, "busy") > 0) {
        fail_with(c, r, 409, "busy", "The Q2's library is being updated.", 0, BUSY_RETRY);
        return;
    }
    int bad;
    u64 seq = commit_write(body, n, &bad);
    if (!seq) {
        if (bad)
            fail(c, r, 400, "bad_path", "added and removed are lists of card paths.");
        else
            fail(c, r, 503, "card_missing", "The commit can't be written.");
        return;
    }
    L.sync_until = 0, L.item = L.of = L.received = 0;
    state_write();
    for (int i = 0; i < COMMIT_WAIT_S * 4 && !commit_done(seq); ++i) poll(0, 0, 250);
    reply(c, r, commit_done(seq) ? 200 : 202,
          commit_done(seq) ? "{\"library\": \"updated\"}" : "{\"library\": \"pending\"}");
}

/* A commit demo hasn't answered yet: COMMIT_FILE's seq not in COMMIT_DONE */
static int commit_pending(void) {
    char first[32];
    u64 seq;
    int fd = open64(COMMIT_FILE, O_RDONLY), got = fd < 0 ? 0 : read(fd, first, sizeof first - 1);
    if (fd >= 0) close(fd);
    first[got > 0 ? got : 0] = 0;
    char *nl = strchr(first, '\n');
    if (!nl) return 0;
    *nl = 0;
    return link_u64(first, &seq) && !commit_done(seq);
}

/* demo's answer to the install asked: declined= in UI_FILE, its seq */
static void install_poll(void) {
    char ui[512];
    if (L.install != FW_ASKED || read_file(UI_FILE, ui, sizeof ui) < 0) return;
    if (ui_value(ui, "declined") == (long long)L.install_seq) L.install = FW_DECLINED;
}

/* POST /v1/firmware/install: the card's update.tar read back and checked, then demo asked to start
 * stock's TF card update with it */
static void call_install(conn_t *c, req_t *r, unsigned n) {
    char sha_in[72], sha[65], hex[65], ui[512], head[1024];
    if (body_text("sha256", sha_in, sizeof sha_in, n) < 0 || !lower_sha(sha_in, sha)) {
        fail(c, r, 400, "bad_request", "sha256 is needed.");
        return;
    }
    if (!need_card(c, r)) return;
    if (read_file(UI_FILE, ui, sizeof ui) < 0) ui[0] = 0;
    if (ui_value(ui, "busy") > 0 || commit_pending()) {
        fail_with(c, r, 409, "busy", "The Q2's library is being updated.", 0, BUSY_RETRY);
        return;
    }
    long long battery = ui_value(ui, "battery");
    if (battery >= 0 && battery < FW_BATTERY && ui_value(ui, "charging") <= 0) {
        fail(c, r, 409, "battery_low", "The Q2's battery is low: charge it first.");
        return;
    }
    int fd = open64(FW_TAR, O_RDONLY);
    if (fd < 0) {
        L.fw.known = 0;
        fail(c, r, 404, "not_found", "There is no update.tar on the card: upload it.");
        return;
    }
    sha256_t h;
    sha256_init(&h);
    u64 size = 0;
    int got;
    while ((got = read(fd, scratch, sizeof scratch)) > 0) {
        if (size < sizeof head)
            memcpy(head + size, scratch,
                   sizeof head - size < (unsigned)got ? (unsigned)(sizeof head - size)
                                                      : (unsigned)got);
        sha256_update(&h, scratch, (unsigned)got);
        size += (unsigned)got;
    }
    close(fd);
    if (got < 0) {
        fail(c, r, 503, "card_missing", "The card can't be read.");
        return;
    }
    unsigned char digest[32];
    sha256_final(&h, digest);
    hex_of(digest, 32, hex);
    fw_found(size, hex, head, size < sizeof head ? (unsigned)size : sizeof head);
    if (strcmp(hex, sha)) {
        fail(c, r, 404, "not_found", "The card's update.tar is another one: upload it again.");
        return;
    }
    if (!L.fw.version[0]) {
        fail(c, r, 422, "bad_firmware", "update.tar is not a Shanling Q2 update.");
        return;
    }
    if (!strcmp(L.fw.version, L.version)) {
        fail(c, r, 409, "same_version", "That firmware is the one installed.");
        return;
    }
    ++L.install_seq;
    L.install = FW_ASKED;
    state_write();
    reply(c, r, 202, "{\"install\": \"asked\"}");
}

/* GET /v1/firmware: the installed version, the card's update.tar, the install's answer */
static void call_firmware(conn_t *c, req_t *r) {
    static const char *const install[] = { "none", "asked", "declined" };
    char out[384];
    install_poll();
    if (L.fw.known && (!card_present() || file_size(FW_TAR) != (long long)L.fw.size))
        L.fw.known = 0; /* gone, or another since */
    jw_t w;
    jw_init(&w, out, sizeof out);
    jw_raw(&w, "{\"version\": ");
    if (L.version[0])
        jw_str(&w, L.version);
    else
        jw_raw(&w, "null");
    if (L.fw.known) {
        jw_raw(&w, ", \"card\": {\"size\": ");
        jw_u64(&w, L.fw.size);
        jw_raw(&w, ", \"sha256\": ");
        jw_str(&w, L.fw.sha);
        jw_raw(&w, ", \"version\": ");
        if (L.fw.version[0])
            jw_str(&w, L.fw.version);
        else
            jw_raw(&w, "null");
        jw_raw(&w, "}");
    } else
        jw_raw(&w, ", \"card\": null");
    jw_raw(&w, ", \"install\": ");
    jw_str(&w, install[L.install]);
    jw_raw(&w, "}");
    reply(c, r, 200, out);
}

/* The acknowledged seq: JOURNAL_ACK's, 0 for none */
static u64 journal_acked(void) {
    char t[32];
    u64 v;
    return read_file(JOURNAL_ACK, t, sizeof t) > 0 && link_u64(t, &v) ? v : 0;
}

static void journal_ack(u64 upto) {
    char t[32];
    if (upto <= journal_acked()) return;
    mkdir(DATA, 0700);
    int fd = open64(JOURNAL_ACK ".tmp", O_WRONLY | O_CREAT | O_TRUNC, 0644);
    snprintf(t, sizeof t, "%llu", upto);
    int ok = fd >= 0 && !write_all(fd, t, strlen(t)) && !fsync(fd);
    if (fd >= 0) close(fd);
    if (!ok || rename(JOURNAL_ACK ".tmp", JOURNAL_ACK)) unlink(JOURNAL_ACK ".tmp");
}

/* q2link --card, when the card is mounted (boot, USB storage's end): its manifest read, written
 * for this Q2 when it has none or another device_id (mf_load), and MANAGED written from it; a USB
 * sync's commit.json handed to demo as a commit and deleted, its journal-ack.json taken */
static int card_back(void) {
    load_identity();
    if (card_present()) mf_load(); /* this Q2's manifest, a USB sync's taken */
    long n = read_file(USB_COMMIT, body, sizeof body);
    int bad = 0;
    if (n >= 0 && (commit_write(body, (unsigned)n, &bad) || bad))
        unlink(USB_COMMIT); /* a bad one never applies: not left to be tried at every mount */
    const char *v, *ve;
    u64 acked;
    n = read_file(USB_ACK, body, sizeof body);
    if (n > 0 && json_get(body, body + n, "acked", &v, &ve) && json_u64(v, ve, &acked))
        journal_ack(acked);
    return 0;
}

/* The journal's n bytes of text (a NUL put at each line's end): the events past seq after, at
 * most JOURNAL_PAGE and what fits, into w when given; its last seq into *last */
static void journal_read(char *text, unsigned n, u64 after, jw_t *w, u64 *last) {
    unsigned given = 0;
    *last = 0;
    for (char *p = text, *end; p < text + n; p = end + 1) {
        end = strchr(p, '\n');
        if (!end) end = text + n;
        *end = 0;
        const char *v, *ve;
        u64 seq;
        if (!json_skip(p, end, 0) || !json_get(p, end, "seq", &v, &ve) || !json_u64(v, ve, &seq))
            continue;
        if (seq > *last) *last = seq;
        if (!w || seq <= after || given >= JOURNAL_PAGE ||
            w->n + (unsigned)(end - p) + 64 >= w->cap)
            continue;
        jw_raw(w, given++ ? ",\n " : "\n ");
        jw_raw(w, p);
    }
}

static char *journal_text(long *n) {
    char *text = malloc(JOURNAL_MAX + 1);
    *n = text ? read_file(JOURNAL, text, JOURNAL_MAX + 1) : -1;
    if (*n < 0) *n = 0;
    return text;
}

static u64 journal_last(void) {
    long n;
    char *text = journal_text(&n);
    u64 last = 0;
    if (text) journal_read(text, (unsigned)n, 0, 0, &last);
    free(text);
    return last;
}

static void call_journal(conn_t *c, req_t *r) {
    char want[32];
    u64 after = 0, last, acked = journal_acked();
    if (link_query(r->query, "after", want, sizeof want) >= 0 && !link_u64(want, &after)) {
        fail(c, r, 400, "bad_request", "after is a number.");
        return;
    }
    long n;
    char *text = journal_text(&n), *out = malloc(1u << 19);
    if (!text || !out) {
        free(text), free(out);
        fail(c, r, 500, "internal", "No memory.");
        return;
    }
    jw_t w;
    jw_init(&w, out, 1u << 19);
    jw_raw(&w, "{\"events\": [");
    journal_read(text, (unsigned)n, after > acked ? after : acked, &w, &last);
    jw_raw(&w, "], \"last\": ");
    jw_u64(&w, last);
    jw_raw(&w, "}");
    reply(c, r, 200, out);
    free(text), free(out);
}

static void call_journal_ack(conn_t *c, req_t *r, unsigned n) {
    const char *v, *ve;
    u64 upto;
    if (!json_get(body, body + n, "upto", &v, &ve) || !json_u64(v, ve, &upto)) {
        fail(c, r, 400, "bad_request", "upto is needed.");
        return;
    }
    journal_ack(upto);
    reply(c, r, 200, "{}");
}

/* One request, its head in h: answered (or the connection marked broken) */
static void handle(conn_t *c, req_t *r) {
    const char *m = r->method, *p = r->path;
    int get = !strcmp(m, "GET"), post = !strcmp(m, "POST"), del = !strcmp(m, "DELETE"),
        put = !strcmp(m, "PUT");
    unsigned n;
    char hex[65];
    L.last = mono();
    if (get && !strcmp(p, "/v1/hello")) {
        if (!body_all(c, r, &n, hex)) call_hello(c, r);
        return;
    }
    if (post && (!strcmp(p, "/v1/pair/start") || !strcmp(p, "/v1/pair/finish"))) {
        if (body_all(c, r, &n, hex)) return;
        if (p[9] == 's')
            call_pair_start(c, r, n);
        else
            call_pair_finish(c, r, n);
        return;
    }
    static const char up[] = "/v1/uploads/";
    int known = (get && (!strcmp(p, "/v1/status") || !strcmp(p, "/v1/manifest") ||
                         !strcmp(p, "/v1/journal") || !strcmp(p, "/v1/firmware"))) ||
                (post && (!strcmp(p, "/v1/journal/ack") || !strcmp(p, "/v1/firmware/install"))) ||
                (del && (!strcmp(p, "/v1/pair") || !strcmp(p, "/v1/files"))) ||
                (post && (!strcmp(p, "/v1/uploads") || !strcmp(p, "/v1/commit"))) ||
                ((put || del) && !strncmp(p, up, sizeof up - 1));
    if (!known) {
        fail(c, r, 404, "not_found", "No such call.");
        return;
    }
    int ci = auth_head(c, r);
    if (ci < 0) return;
    if (put) {
        call_upload_put(c, r, ci, p + sizeof up - 1);
        return;
    }
    if (body_all(c, r, &n, hex) || !auth_body(c, r, ci, hex)) return;
    if (!strcmp(p, "/v1/status"))
        call_status(c, r);
    else if (!strcmp(p, "/v1/manifest")) {
        if (need_card(c, r)) call_manifest(c, r);
    } else if (!strcmp(p, "/v1/pair")) {
        clients_drop(&L.cl, ci);
        cl_save();
        reply(c, r, 200, "{}");
    } else if (!strcmp(p, "/v1/files"))
        call_file_drop(c, r);
    else if (!strcmp(p, "/v1/commit"))
        call_commit(c, r, n);
    else if (!strcmp(p, "/v1/journal"))
        call_journal(c, r);
    else if (!strcmp(p, "/v1/journal/ack"))
        call_journal_ack(c, r, n);
    else if (!strcmp(p, "/v1/firmware"))
        call_firmware(c, r);
    else if (!strcmp(p, "/v1/firmware/install"))
        call_install(c, r, n);
    else if (post)
        call_upload_start(c, r, n);
    else
        call_upload_drop(c, r, p + sizeof up - 1);
}

/* ---- the loop ---- */

static void conn_close(conn_t *c) {
    close(c->fd);
    c->fd = -1;
    c->have = 0;
}

static char *head_end(conn_t *c) {
    for (unsigned i = 3; i < c->have; ++i)
        if (c->in[i] == '\n' && c->in[i - 1] == '\r' && c->in[i - 2] == '\n' &&
            c->in[i - 3] == '\r')
            return c->in + i + 1;
    return 0;
}

static req_t req;

/* The requests whose heads c has read, answered in turn */
static void conn_serve(conn_t *c) {
    char *end;
    while (c->fd >= 0 && (end = head_end(c))) {
        unsigned n = (unsigned)(end - c->in);
        char h[HEAD_MAX + 1];
        memcpy(h, c->in, n);
        h[n] = 0;
        for (unsigned i = 0; i + 1 < n; ++i)
            if (h[i] == '\r' && h[i + 1] == '\n') h[i] = h[i + 1] = 0;
        memmove(c->in, c->in + n, c->have - n);
        c->have -= n;
        if (parse_head(h, &req)) {
            req.close = 1;
            fail(c, &req, 400, "bad_request", "The request is malformed.");
        } else
            handle(c, &req);
        c->seen = L.last = mono();
        c->used = ++L.used;
        if (req.close || req.left) conn_close(c);
    }
    if (c->fd >= 0 && c->have == HEAD_MAX) { /* a head too long */
        memset(&req, 0, sizeof req);
        req.close = 1;
        fail(c, &req, 400, "bad_request", "The request head is too long.");
        conn_close(c);
    }
}

static void conn_read(conn_t *c) {
    int got = read(c->fd, c->in + c->have, HEAD_MAX - c->have);
    if (got <= 0) {
        if (got < 0 && ERRNO == EINTR) return;
        conn_close(c);
        return;
    }
    c->have += (unsigned)got;
    conn_serve(c);
}

/* A new connection, in place of the one used longest ago when CONNS are open */
static void conn_accept(int s) {
    int fd = accept(s, 0, 0), one = 1;
    if (fd < 0) return;
    conn_t *c = &conns[0];
    for (int i = 1; i < CONNS && c->fd >= 0; ++i)
        if (conns[i].fd < 0 || conns[i].used < c->used) c = &conns[i];
    if (c->fd >= 0) conn_close(c);
    struct timeval t = { IO_S, 0 };
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &t, sizeof t);
    setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &t, sizeof t);
    setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
    c->fd = fd, c->have = 0, c->seen = mono(), c->used = ++L.used;
}

/* A discovery datagram answered to its sender */
static void discover(int s) {
    char in[64], out[256];
    unsigned char from[32];
    unsigned len = sizeof from;
    int n = recvfrom(s, in, sizeof in, 0, (void *)from, &len);
    if (n < 8 || memcmp(in, "TETHER?1", 8)) return;
    jw_t w;
    jw_init(&w, out, sizeof out);
    jw_raw(&w, "{\"tether\": 1, \"device_id\": ");
    jw_str(&w, L.device_id);
    jw_raw(&w, ", \"name\": ");
    jw_str(&w, L.name);
    jw_raw(&w, ", \"port\": ");
    jw_u64(&w, (u64)L.port);
    jw_raw(&w, "}");
    sendto(s, out, w.n, 0, (void *)from, len);
}

static int listener(int type, int port) {
    int s = socket(AF_INET, type, 0), one = 1;
    struct sockaddr_in a;
    memset(&a, 0, sizeof a);
    a.sin_family = AF_INET;
    a.sin_port = (unsigned short)((port & 255) << 8 | port >> 8);
    a.sin_addr.s_addr = BIND_ADDR;
    if (s < 0 || setsockopt(s, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one) ||
        bind(s, (void *)&a, sizeof a) || (type == SOCK_STREAM && listen(s, CONNS))) {
        if (s >= 0) close(s);
        return -1;
    }
    return s;
}

static void on_term(int sig) { L.quit = 1; }
static void on_cancel(int sig) { L.cancel = 1; }

/* The loop's housekeeping, about once a second */
static void tick(void) {
    long long now = mono();
    if (L.cancel || (L.pair.on && now >= L.pair.until)) L.pair.on = 0;
    L.cancel = 0;
    if (L.cl_dirty && now - L.cl_saved >= SEQ_SAVE_S) cl_save();
    install_poll();
    /* not while a pairing waits, or stock's confirm of an install may be up */
    if (!L.pair.on && L.install != FW_ASKED && now - L.last >= (L.autorun ? AUTO_S : IDLE_S))
        L.quit = 1;
    for (int i = 0; i < CONNS; ++i)
        if (conns[i].fd >= 0 && now - conns[i].seen > CONN_IDLE_S) conn_close(&conns[i]);
    state_write();
}

static void args(int argc, char **argv) {
    copy_to(L.name, sizeof L.name, "Shanling Q2");
    copy_to(L.firmware, sizeof L.firmware, "Tether");
    L.port = PORT, L.disc_port = DISC_PORT;
    for (int i = 1; i < argc; ++i) {
        u64 v = 0;
        if (!strcmp(argv[i], "--auto")) {
            L.autorun = 1;
            continue;
        }
        if (i + 1 == argc) break;
        if (!strcmp(argv[i], "--name"))
            link_name(argv[i + 1], L.name);
        else if (!strcmp(argv[i], "--firmware"))
            link_name(argv[i + 1], L.firmware);
        else if (!strcmp(argv[i], "--version"))
            copy_to(L.version, sizeof L.version, argv[i + 1]);
        else if (!strcmp(argv[i], "--port") && link_u64(argv[i + 1], &v))
            L.port = (int)v;
        else if (!strcmp(argv[i], "--discovery") && link_u64(argv[i + 1], &v))
            L.disc_port = (int)v;
        else
            continue;
        ++i; /* its value */
    }
}

int main(int argc, char **argv) {
    if (argc == 2 && !strcmp(argv[1], "--card")) return card_back();
    args(argc, argv);
    signal(SIGPIPE, SIG_IGN);
    signal(SIGTERM, on_term);
    signal(SIGUSR1, on_cancel);
    load_identity();
    int why = L.autorun ? network_known() : 0;
    if (why) return why; /* no desktop to sync with here, or no network yet */
    if (card_present()) {
        mf_load();
        parts_clean();
    }
    int s = listener(SOCK_STREAM, L.port), u = listener(SOCK_DGRAM, L.disc_port);
    if (s < 0) return 1;
    for (int i = 0; i < CONNS; ++i) conns[i].fd = -1;
    L.last = L.cl_saved = mono();
    state_write();
    while (!L.quit) {
        struct pollfd fds[2 + CONNS];
        int k = 0;
        fds[k++] = (struct pollfd){ s, POLLIN, 0 };
        if (u >= 0) fds[k++] = (struct pollfd){ u, POLLIN, 0 };
        for (int i = 0; i < CONNS; ++i)
            if (conns[i].fd >= 0) fds[k++] = (struct pollfd){ conns[i].fd, POLLIN, 0 };
        int ready = poll(fds, (unsigned long)k, 1000);
        if (ready > 0) {
            for (int j = 2 - (u < 0); j < k; ++j)
                if (fds[j].revents)
                    for (int i = 0; i < CONNS; ++i)
                        if (conns[i].fd == fds[j].fd) conn_read(&conns[i]);
            if (u >= 0 && fds[1].revents) discover(u);
            if (fds[0].revents) conn_accept(s);
        }
        tick();
    }
    if (L.cl_dirty) cl_save();
    unlink(STATE_FILE);
    return 0;
}
