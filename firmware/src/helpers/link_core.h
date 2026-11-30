/* The Tether link's pure parts (link_core.c): paths, JSON, ranges, signatures, the manifest and the
 * paired clients, kept apart from link.c's sockets and files so test/link.py checks them through
 * ctypes. companion/docs/protocol.md is the contract. */
#ifndef LINK_CORE_H
#define LINK_CORE_H

#ifdef LINK_HOST
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#else /* no MIPS sysroot: glibc 2.28's declarations (start.c's note) */
void *memcpy(void *, const void *, unsigned);
void *memmove(void *, const void *, unsigned);
void *memset(void *, int, unsigned);
int memcmp(const void *, const void *, unsigned);
unsigned strlen(const char *);
int strcmp(const char *, const char *);
int strncmp(const char *, const char *, unsigned);
char *strchr(const char *, int);
void *malloc(unsigned);
void *realloc(void *, unsigned);
void free(void *);
int snprintf(char *, unsigned, const char *, ...);
#endif

typedef unsigned long long u64;

#define PATH_MAX_BYTES 1024
#define SEGMENT_MAX 255
#define MF_MAX 30000  /* managed files */
#define CLIENTS_MAX 8 /* paired desktops: the oldest goes */
#define CLIENT_ID_MAX 64
#define CLIENT_NAME_MAX 64

/* A card path as protocol.md's Paths has it, n bytes (no NUL needed): 1 when it may be used.
 * folder: a trailing / is allowed (an options-sheet request for a folder). */
int link_path_ok(const char *p, unsigned n, int folder);
/* n bytes are well-formed UTF-8 with no NUL or other control character */
int link_utf8_ok(const char *p, unsigned n);
/* n bytes of lowercase or uppercase hex digits */
int link_hex_ok(const char *p, unsigned n);

/* JSON reading over [p, e): the end of the value at p (white space skipped first), 0 when it isn't
 * one; nesting deeper than 16 is refused. */
const char *json_skip(const char *p, const char *e, int depth);
/* The object at [p, e)'s member key: its value's bounds, 1 when there */
int json_get(const char *p, const char *e, const char *key, const char **v, const char **ve);
/* The string at [v, ve) decoded into out (cap bytes with its NUL): its length, -1 when it isn't a
 * string, holds a NUL or doesn't fit */
int json_string(const char *v, const char *ve, char *out, unsigned cap);
/* A whole non-negative number: 1 when it is one (at most 2^53) */
int json_u64(const char *v, const char *ve, u64 *out);
/* true or false: 1 or 0, -1 for anything else */
int json_bool(const char *v, const char *ve);
typedef struct {
    const char *p, *e;
    int first;
} json_iter_t;
/* An array's items: begin is 1 when [v, ve) is an array; next gives each item's bounds, then 0 (and
 * it->p 0 when the array was malformed). */
int json_iter_begin(json_iter_t *it, const char *v, const char *ve);
int json_iter_next(json_iter_t *it, const char **v, const char **ve);

/* JSON writing into buf (cap bytes): over is set when it didn't fit, and flush (when set) is given
 * each full buffer, its result nonzero for a failed write. */
typedef struct {
    char *buf;
    unsigned cap, n;
    int over;
    int (*flush)(void *ctx, const char *data, unsigned n);
    void *ctx;
} jw_t;
void jw_init(jw_t *w, char *buf, unsigned cap);
void jw_raw(jw_t *w, const char *s);
void jw_str(jw_t *w, const char *s);
void jw_u64(jw_t *w, u64 v);
void jw_i64(jw_t *w, long long v);
/* The rest flushed: 0 when everything was written */
int jw_end(jw_t *w);

/* "bytes A-B/SIZE": 1 with its numbers, A <= B < SIZE */
int link_range(const char *s, u64 *a, u64 *b, u64 *size);
/* The query string q's (after the ?) key, percent-decoded ('+' a space) into out (cap bytes with
 * its NUL): its length, -1 when missing, malformed or too long */
int link_query(const char *q, const char *key, char *out, unsigned cap);
/* A decimal number in s (all of it): 1 when it is one */
int link_u64(const char *s, u64 *out);
/* The request signature: HMAC-SHA256 keyed with token's 64 hex characters as text, over
 * METHOD \n PATH_AND_QUERY \n SEQ \n BODY_SHA256_HEX, as 64 lowercase hex digits into out */
void link_sign(const char *token, const char *method, const char *target, const char *seq,
               const char *body_hex, char out[65]);
/* sig (64 hex digits, either case) is the right one, compared in constant time */
int link_sig_eq(const char *want, const char *sig);

/* The manifest (protocol.md "On the card"). kind: 'm' music, 'p' podcast, 'l' playlist. */
typedef struct {
    char *path;
    u64 size;
    long long added;
    char sha[65], kind;
} mf_file_t;
typedef struct {
    mf_file_t *f;
    unsigned n, cap;
    u64 generation;
} manifest_t;
/* kind's letter for its name ("music" ...), 0 for none; the name for a letter */
char mf_kind(const char *name);
const char *mf_kind_name(char kind);
/* The file at path (ASCII case folded, as FAT folds it): its index, -1 for none */
int mf_find(const manifest_t *m, const char *path);
/* path added or replaced: 0, -1 when full or out of memory */
int mf_set(manifest_t *m, const char *path, u64 size, const char *sha, char kind, long long added);
void mf_drop(manifest_t *m, int i);
void mf_free(manifest_t *m);
/* The managed files' bytes */
u64 mf_bytes(const manifest_t *m);
/* m from manifest.json's n bytes (m emptied first): 0, -1 when it isn't one. Entries with a bad
 * path, kind or hash are left out. */
int mf_parse(manifest_t *m, const char *json, unsigned n);
/* m as manifest.json, with device_id */
void mf_write(const manifest_t *m, const char *device_id, jw_t *w);

/* The paired desktops (clients.json). */
typedef struct {
    char id[CLIENT_ID_MAX + 1], name[CLIENT_NAME_MAX + 1], token[65];
    u64 seq;
    long long paired_at;
} client_t;
typedef struct {
    client_t c[CLIENTS_MAX];
    unsigned n;
} clients_t;
/* A client id: 1 to CLIENT_ID_MAX of letters, digits, - _ . */
int link_client_id_ok(const char *id);
int clients_find(const clients_t *cs, const char *id);
/* id paired anew (replacing its old entry, or the oldest when full): its index */
int clients_add(clients_t *cs, const char *id, const char *name, const char *token, long long now);
void clients_drop(clients_t *cs, int i);
int clients_parse(clients_t *cs, const char *json, unsigned n);
void clients_write(const clients_t *cs, jw_t *w);
/* A display name from n bytes of UTF-8: control characters left out, cut at CLIENT_NAME_MAX on a
 * character's start, into out (CLIENT_NAME_MAX + 1) */
void link_name(const char *s, char *out);

/* The managed list demo reads (link_ui.c link_hash, the same function): FNV-1a 32 over a card path,
 * ASCII folded to lower case, as FAT folds it */
unsigned link_hash(const char *path);
/* n numbers sorted ascending (heapsort: no recursion, no allocation) */
void u32_sort(unsigned *a, unsigned n);
/* The managed list's entries for n paths: each path's link_hash and its folders' below the top one
 * ("Music/A/" and "Music/A/B/" for "Music/A/B/c.flac"), sorted, each once, into h (link_folders'
 * count at most): how many */
unsigned link_folders(const char *path);
unsigned link_managed(const char *const *paths, unsigned n, unsigned *h);

/* The network the Q2 is on, from /proc/net/route's and /proc/net/arp's text: the default route's
 * gateway's hardware address ("aa:bb:cc:dd:ee:ff"), else its address ("192.168.1.1") when ARP has
 * none, into out (cap bytes): its length, -1 for no default route */
int link_network(const char *route, const char *arp, char *out, unsigned cap);

/* An update.tar's first n bytes (n at least its first member's end): 1 when its first member is
 * firmware_v20.info for a Shanling Q2 (protocol.md's Firmware), with the version (its second line,
 * 5 characters) into version */
int link_fw_info(const char *tar, unsigned n, char version[8]);

#endif
