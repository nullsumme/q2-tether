/* The Tether journal (docs/internals.md#tether-link): what happened on the Q2 to the files a
 * desktop manages, for q2link's GET /v1/journal and a USB sync. Each event is a JSON object a line
 * in JOURNAL ({"seq", "at", "type", "path", ...}): played (a track's last 30 s reached), position
 * (a spoken track's place at a pause, a stop or a change of track), favourite (My Fav, fav_told),
 * plays (a listen, play_count) and remove_request / keep_request (the hold sheet's Tether options).
 * Only a managed file's: its link_hash in q2link's MANAGED. Events a desktop acknowledged
 * (JOURNAL_ACK, q2link's) go at the next poll, and at most JOURNAL_KEEP stay; MIRROR on the card
 * holds the same lines for a USB sync. */
#include "ui/core/navigation.h"

#define JOURNAL "/mnt/data/tether/journal"
#define JOURNAL_ACK "/mnt/data/tether/journal-ack"
#define MANAGED "/mnt/data/tether/managed"   /* link.c's: sorted link_hash()es */
#define REMOVING "/mnt/data/tether/removing" /* the hold sheet's remove requests: link_hash()es */
#define REMOVING_MAX 512
#define TETHER_DIR "/mnt/mmc/.tether"
#define MIRROR TETHER_DIR "/journal.jsonl"
#define CARD_PREFIX "/mnt/mmc/"
#define JOURNAL_KEEP 10000
#define JOURNAL_MAX (4u << 20)
#define JOURNAL_POLL_MS 5000
#define PLAYED_S 30 /* a track's last seconds that count as played */

/* seq: the last event's (0 before the journal was read); lines: the journal's; acked: the ack the
 * journal was last trimmed to; the track journal_track last saw: its path, place, whether spoken
 * (its place is kept), played told, the place a position last told, polls it stood still */
static struct {
    unsigned seq, lines, acked, polled;
    int read, sec, spoken, played, told, still;
    char path[512];
} jn __attribute__((section(".scratch")));

/* link.c link_hash: FNV-1a 32 over the card path, ASCII folded to lower case */
static unsigned link_hash(const char *path) {
    unsigned h = 2166136261u;
    for (const unsigned char *p = (const unsigned char *)path; *p; ++p)
        h = (h ^ (*p >= 'A' && *p <= 'Z' ? *p + 32u : *p)) * 16777619u;
    return h;
}

/* A file the desktop placed, or a folder (a trailing /) holding one below the card's top folders:
 * its card path (past /mnt/mmc/) in MANAGED, which q2link writes with each file's folders
 * (link_core.c link_managed), a binary search. */
static int managed(const char *rel) {
    void *f = fopen(MANAGED, "rb");
    long size = f && !fseek(f, 0, 2) ? ftell(f) : 0;
    unsigned n = size > 0 ? (unsigned)size / 4 : 0, *h = n ? calloc(n, 4) : 0, key = link_hash(rel);
    int found = 0;
    if (h && !fseek(f, 0, 0) && fread(h, 4, n, f) == n)
        for (unsigned lo = 0, hi = n; lo < hi && !found;) {
            unsigned mid = lo + (hi - lo) / 2;
            if (h[mid] == key)
                found = 1;
            else if (h[mid] < key)
                lo = mid + 1;
            else
                hi = mid;
        }
    if (f) fclose(f);
    free(h);
    return found;
}

static unsigned number_of(const char *s) {
    unsigned v = 0;
    while (*s >= '0' && *s <= '9') v = v * 10 + (unsigned)(*s++ - '0');
    return v;
}

/* The journal whole (its size into *n), or 0 */
static char *journal_load(long *n) {
    void *f = fopen(JOURNAL, "rb");
    *n = f && !fseek(f, 0, 2) ? ftell(f) : 0;
    char *t = *n > 0 && *n < (long)JOURNAL_MAX ? calloc(1, (unsigned)*n + 1) : 0;
    if (t && (fseek(f, 0, 0) || fread(t, 1, (unsigned)*n, f) != (unsigned)*n)) {
        free(t);
        t = 0;
    }
    if (f) fclose(f);
    if (!t) *n = 0;
    return t;
}

/* A line's seq ({"seq": N, ... as journal_add writes it}) */
static unsigned seq_of(const char *line) {
    return tk_str_start_with(line, "{\"seq\": ") ? number_of(line + 8) : 0;
}

/* The journal's last seq and line count, once. A journal a desktop took whole is empty: the seq
 * goes on from the last one acknowledged, so events after a restart don't reuse seqs a desktop
 * has already seen (and would never ask for again). */
static void journal_open(void) {
    if (jn.read) return;
    long n;
    char *t = journal_load(&n), ack[24];
    jn.read = 1, jn.seq = jn.lines = 0;
    for (char *p = t; p && *p;) {
        unsigned s = seq_of(p);
        if (s > jn.seq) jn.seq = s;
        ++jn.lines;
        while (*p && *p != '\n') ++p;
        if (*p) ++p;
    }
    free(t);
    if (state_read(JOURNAL_ACK, ack, sizeof ack) && number_of(ack + 1) > jn.seq)
        jn.seq = number_of(ack + 1);
}

/* path written whole from text's n bytes, none too (temp, fsync, rename; blob_io writes no empty
 * file) */
static void write_whole(const char *path, const char *tmp, const char *text, unsigned n) {
    void *f = fopen(tmp, "wb");
    int ok = f && (!n || fwrite(text, n, 1, f) == 1) && !fflush(f) && !fsync(fileno(f));
    if (f && fclose(f)) ok = 0;
    if (!ok || rename(tmp, path)) unlink(tmp);
}

/* The journal and its mirror rewritten without the acknowledged events, and with at most
 * JOURNAL_KEEP */
static void journal_trim(unsigned acked) {
    long n;
    char *t = journal_load(&n), *w = t;
    unsigned lines = 0, skip = jn.lines > JOURNAL_KEEP ? jn.lines - JOURNAL_KEEP : 0;
    for (char *p = t; p && *p;) {
        char *end = p;
        while (*end && *end != '\n') ++end;
        if (*end) ++end;
        unsigned k = (unsigned)(end - p);
        if (skip)
            --skip;
        else if (seq_of(p) > acked) {
            memmove(w, p, k);
            w += k, ++lines;
        }
        p = end;
    }
    unsigned size = t ? (unsigned)(w - t) : 0;
    write_whole(JOURNAL, JOURNAL ".tmp", t ? t : "", size);
    if (!access(TETHER_DIR, 0)) write_whole(MIRROR, MIRROR ".tmp", t ? t : "", size);
    free(t);
    jn.lines = lines, jn.acked = acked;
}

/* A line appended to path */
static void append(const char *path, const char *line, unsigned n) {
    void *f = fopen(path, "ab");
    if (!f) return;
    fwrite(line, n, 1, f);
    fflush(f);
    fsync(fileno(f));
    fclose(f);
}

/* An event of type for path (/mnt/mmc/...), extra its other members (", \"on\": true"), when the
 * desktop manages the file (a folder, ending in /, as given). */
void journal_add(const char *type, const char *path, const char *extra) {
    if (!path || !tk_str_start_with(path, CARD_PREFIX)) return;
    const char *rel = path + sizeof CARD_PREFIX - 1;
    unsigned k = strlen(rel);
    if (!k || (rel[k - 1] != '/' && !managed(rel)) || access("/mnt/data/tether", 0)) return;
    journal_open();
    char line[1200];
    int n =
        tk_snprintf(line, sizeof line, "{\"seq\": %u, \"at\": %ld, \"type\": \"%s\", \"path\": \"",
                    ++jn.seq, (long)wall_time(), type);
    for (const unsigned char *p = (const unsigned char *)rel; *p && n < (int)sizeof line - 80; ++p)
        if (*p == '"' || *p == '\\')
            line[n++] = '\\', line[n++] = (char)*p;
        else if (*p >= 0x20)
            line[n++] = (char)*p;
    n += tk_snprintf(line + n, sizeof line - (unsigned)n, "\"%s}\n", extra ? extra : "");
    append(JOURNAL, line, (unsigned)n);
    if (!access(TETHER_DIR, 0)) append(MIRROR, line, (unsigned)n);
    if (++jn.lines > JOURNAL_KEEP) journal_trim(jn.acked);
}

/* link_poll's: acknowledged events trimmed, every JOURNAL_POLL_MS */
void journal_poll(void) {
    unsigned ms = time_now_ms();
    if (jn.polled && ms - jn.polled < JOURNAL_POLL_MS) return;
    jn.polled = ms | !ms;
    char t[24];
    if (!state_read(JOURNAL_ACK, t, sizeof t)) return;
    unsigned acked = number_of(t + 1);
    if (acked <= jn.acked) return;
    journal_open();
    journal_trim(acked);
}

static void tell_position(void) {
    char extra[32];
    if (!jn.spoken || !jn.path[0] || jn.told == jn.sec) return;
    jn.told = jn.sec;
    tk_snprintf(extra, sizeof extra, ", \"seconds\": %d", jn.sec);
    journal_add("position", jn.path, extra);
}

/* resume_poll's, once a second with a track playing (spoken: its place is kept): played once its
 * last PLAYED_S are reached; a spoken one's position when it stands still (a pause) or another
 * starts */
void journal_track(const char *path, int sec, int total, int spoken) {
    if (!path) return;
    if (strcmp(path, jn.path)) {
        tell_position();
        tk_snprintf(jn.path, sizeof jn.path, "%s", path);
        jn.played = jn.still = 0, jn.told = -1, jn.sec = sec;
    }
    jn.spoken = spoken;
    jn.still = sec == jn.sec ? jn.still + 1 : 0;
    jn.sec = sec;
    if (jn.still == 2) tell_position();
    if (!jn.played && total > PLAYED_S && sec >= total - PLAYED_S) {
        jn.played = 1;
        journal_add("played", path, (const char *)0);
    }
}

/* The player stopped: a spoken track's place */
void journal_stopped(void) { tell_position(); }

/* The remove requests kept (REMOVING): their count, into h (REMOVING_MAX) */
static unsigned removing(unsigned *h) {
    void *f = fopen(REMOVING, "rb");
    unsigned n = f ? fread(h, 4, REMOVING_MAX, f) : 0;
    if (f) fclose(f);
    return n;
}

int journal_managed(const char *path) {
    if (!path || !tk_str_start_with(path, CARD_PREFIX)) return 0;
    const char *rel = path + sizeof CARD_PREFIX - 1;
    if (!managed(rel)) return 0;
    unsigned h[REMOVING_MAX], n = removing(h), key = link_hash(rel);
    for (unsigned i = 0; i < n; ++i)
        if (h[i] == key) return 2;
    return 1;
}

void journal_request(const char *path, int remove) {
    if (!journal_managed(path)) return;
    unsigned h[REMOVING_MAX], n = removing(h), key = link_hash(path + sizeof CARD_PREFIX - 1),
                              k = 0;
    for (unsigned i = 0; i < n; ++i)
        if (h[i] != key) h[k++] = h[i];
    if (remove) {
        if (k == REMOVING_MAX) memmove(h, h + 1, --k * 4); /* the oldest goes */
        h[k++] = key;
    }
    write_whole(REMOVING, REMOVING ".tmp", (const char *)h, k * 4);
    journal_add(remove ? "remove_request" : "keep_request", path, (const char *)0);
}
