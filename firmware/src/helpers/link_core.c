/* The Tether link's pure parts: link_core.h. */
#include "helpers/link_core.h"
#include "common/sha256.h"

/* ---- paths ---- */

int link_utf8_ok(const char *p, unsigned n) {
    const unsigned char *s = (const unsigned char *)p;
    static const unsigned least[4] = { 0, 0x80, 0x800, 0x10000 };
    for (unsigned i = 0; i < n;) {
        unsigned c = s[i];
        if (c < 0x80) {
            if (c < 0x20 || c == 0x7f) return 0;
            ++i;
            continue;
        }
        unsigned need = (c & 0xe0) == 0xc0   ? 1
                        : (c & 0xf0) == 0xe0 ? 2
                        : (c & 0xf8) == 0xf0 ? 3
                                             : 0;
        if (!need || n - i <= need) return 0;
        unsigned v = c & (0x3f >> need);
        for (unsigned k = 1; k <= need; ++k) {
            if ((s[i + k] & 0xc0) != 0x80) return 0;
            v = v << 6 | (s[i + k] & 0x3f);
        }
        /* overlong, past U+10FFFF, a surrogate or a C1 control */
        if (v < least[need] || v > 0x10ffff || (v >= 0xd800 && v < 0xe000) || v < 0xa0) return 0;
        i += need + 1;
    }
    return 1;
}

int link_hex_ok(const char *p, unsigned n) {
    for (unsigned i = 0; i < n; ++i) {
        char c = p[i];
        if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F'))) return 0;
    }
    return 1;
}

static int starts(const char *p, unsigned n, const char *prefix) {
    unsigned k = strlen(prefix);
    return n >= k && !memcmp(p, prefix, k);
}

int link_path_ok(const char *p, unsigned n, int folder) {
    if (n == 0 || n > PATH_MAX_BYTES || !link_utf8_ok(p, n)) return 0;
    if (!starts(p, n, "Music/") && !starts(p, n, "Podcasts/") && !starts(p, n, "_explaylist_data/"))
        return 0;
    if (folder && p[n - 1] == '/') --n;
    unsigned slash = 0;
    while (slash < n && p[slash] != '/') ++slash;
    if (slash == n) return 0; /* a root folder itself */
    for (unsigned i = 0; i < n;) {
        unsigned j = i;
        while (j < n && p[j] != '/') {
            if (strchr("\"*:<>?|\\", p[j])) return 0;
            ++j;
        }
        unsigned len = j - i;
        if (len == 0 || len > SEGMENT_MAX || p[i] == '.') return 0;
        if (p[j - 1] == '.' || p[j - 1] == ' ') return 0;
        i = j + 1;
        if (j == n - 1) return 0; /* a trailing / */
    }
    return 1;
}

/* ---- JSON reading ---- */

static const char *ws(const char *p, const char *e) {
    while (p < e && (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r')) ++p;
    return p;
}

static const char *skip_string(const char *p, const char *e) {
    for (++p; p < e; ++p) {
        if (*p == '"') return p + 1;
        if ((unsigned char)*p < 0x20) return 0;
        if (*p == '\\' && ++p >= e) return 0;
    }
    return 0;
}

const char *json_skip(const char *p, const char *e, int depth) {
    p = ws(p, e);
    if (p >= e || depth > 16) return 0;
    if (*p == '"') return skip_string(p, e);
    if (*p == '{' || *p == '[') {
        char close = *p == '{' ? '}' : ']';
        p = ws(p + 1, e);
        if (p < e && *p == close) return p + 1;
        for (;;) {
            if (close == '}') {
                if (p >= e || *p != '"' || !(p = skip_string(p, e))) return 0;
                p = ws(p, e);
                if (p >= e || *p++ != ':') return 0;
            }
            if (!(p = json_skip(p, e, depth + 1))) return 0;
            p = ws(p, e);
            if (p >= e) return 0;
            if (*p == close) return p + 1;
            if (*p++ != ',') return 0;
            p = ws(p, e);
        }
    }
    const char *s = p;
    if (*p == '-') ++p;
    if (p < e && *p >= '0' && *p <= '9') {
        while (p < e && ((*p >= '0' && *p <= '9') || *p == '.' || *p == 'e' || *p == 'E' ||
                         *p == '+' || *p == '-'))
            ++p;
        return p;
    }
    static const char *const words[] = { "true", "false", "null" };
    for (int i = 0; i < 3; ++i) {
        unsigned k = strlen(words[i]);
        if ((unsigned)(e - s) >= k && !memcmp(s, words[i], k)) return s + k;
    }
    return 0;
}

int json_get(const char *p, const char *e, const char *key, const char **v, const char **ve) {
    p = ws(p, e);
    if (p >= e || *p != '{') return 0;
    p = ws(p + 1, e);
    unsigned k = strlen(key);
    while (p < e && *p == '"') {
        const char *ke = skip_string(p, e);
        if (!ke) return 0;
        int hit = (unsigned)(ke - p) == k + 2 && !memcmp(p + 1, key, k);
        p = ws(ke, e);
        if (p >= e || *p++ != ':') return 0;
        const char *start = ws(p, e), *end = json_skip(start, e, 1);
        if (!end) return 0;
        if (hit) {
            *v = start, *ve = end;
            return 1;
        }
        p = ws(end, e);
        if (p >= e || *p != ',') return 0;
        p = ws(p + 1, e);
    }
    return 0;
}

static int hex4(const char *p, unsigned *out) {
    *out = 0;
    for (int i = 0; i < 4; ++i) {
        char c = p[i];
        int d = c >= '0' && c <= '9'   ? c - '0'
                : c >= 'a' && c <= 'f' ? c - 'a' + 10
                : c >= 'A' && c <= 'F' ? c - 'A' + 10
                                       : -1;
        if (d < 0) return 0;
        *out = *out << 4 | (unsigned)d;
    }
    return 1;
}

static int put_utf8(char *out, unsigned cap, unsigned *n, unsigned c) {
    unsigned char b[4];
    unsigned k = c < 0x80 ? 1 : c < 0x800 ? 2 : c < 0x10000 ? 3 : 4;
    if (k == 1)
        b[0] = (unsigned char)c;
    else {
        for (unsigned i = k - 1; i > 0; --i, c >>= 6) b[i] = (unsigned char)(0x80 | (c & 0x3f));
        b[0] = (unsigned char)((0xf00 >> k) | c);
    }
    if (*n + k >= cap) return 0;
    memcpy(out + *n, b, k);
    *n += k;
    return 1;
}

int json_string(const char *v, const char *ve, char *out, unsigned cap) {
    if (!v || v >= ve || *v != '"' || ve[-1] != '"' || ve - v < 2 || !cap) return -1;
    unsigned n = 0;
    for (const char *p = v + 1; p < ve - 1; ++p) {
        unsigned c = (unsigned char)*p;
        if (c == '\\') {
            if (++p >= ve - 1) return -1;
            static const char from[] = "\"\\/bfnrt", to[] = "\"\\/\b\f\n\r\t";
            const char *at = *p ? strchr(from, *p) : 0;
            if (at)
                c = (unsigned char)to[at - from];
            else if (*p == 'u' && ve - 1 - p > 4 && hex4(p + 1, &c)) {
                p += 4;
                if (c >= 0xd800 && c < 0xdc00) {
                    unsigned lo;
                    if (ve - 1 - p > 6 && p[1] == '\\' && p[2] == 'u' && hex4(p + 3, &lo) &&
                        lo >= 0xdc00 && lo < 0xe000) {
                        c = 0x10000 + ((c - 0xd800) << 10) + (lo - 0xdc00);
                        p += 6;
                    } else
                        return -1;
                } else if (c >= 0xdc00 && c < 0xe000)
                    return -1;
                if (!c || !put_utf8(out, cap, &n, c)) return -1;
                continue;
            } else
                return -1;
        }
        if (!c || n + 1 >= cap) return -1;
        out[n++] = (char)c;
    }
    out[n] = 0;
    return (int)n;
}

int json_u64(const char *v, const char *ve, u64 *out) {
    if (!v || v >= ve) return 0;
    u64 x = 0;
    for (const char *p = v; p < ve; ++p) {
        if (*p < '0' || *p > '9' || x > (1ull << 53) / 10) return 0;
        x = x * 10 + (u64)(*p - '0');
    }
    if (x > 1ull << 53) return 0;
    *out = x;
    return 1;
}

int json_bool(const char *v, const char *ve) {
    if (v && ve - v == 4 && !memcmp(v, "true", 4)) return 1;
    if (v && ve - v == 5 && !memcmp(v, "false", 5)) return 0;
    return -1;
}

int json_iter_begin(json_iter_t *it, const char *v, const char *ve) {
    it->p = v, it->e = ve, it->first = 1;
    if (!v || v >= ve || *v != '[') return 0;
    it->p = v + 1;
    return 1;
}

int json_iter_next(json_iter_t *it, const char **v, const char **ve) {
    if (!it->p) return 0;
    const char *p = ws(it->p, it->e);
    if (p < it->e && *p == ']') return 0;
    if (!it->first) {
        if (p >= it->e || *p != ',') {
            it->p = 0;
            return 0;
        }
        p = ws(p + 1, it->e);
    }
    const char *end = json_skip(p, it->e, 1);
    if (!end) {
        it->p = 0;
        return 0;
    }
    it->first = 0;
    *v = p, *ve = end;
    it->p = end;
    return 1;
}

/* ---- JSON writing ---- */

void jw_init(jw_t *w, char *buf, unsigned cap) {
    w->buf = buf, w->cap = cap, w->n = 0, w->over = 0, w->flush = 0, w->ctx = 0;
    if (cap) buf[0] = 0;
}

static void jw_put(jw_t *w, const char *s, unsigned n) {
    while (n && !w->over) {
        if (w->n + 1 >= w->cap) {
            if (!w->flush || w->flush(w->ctx, w->buf, w->n)) {
                w->over = 1;
                break;
            }
            w->n = 0;
        }
        unsigned k = w->cap - 1 - w->n;
        k = k < n ? k : n;
        memcpy(w->buf + w->n, s, k);
        w->n += k, s += k, n -= k;
    }
    if (w->cap) w->buf[w->n < w->cap ? w->n : w->cap - 1] = 0;
}

void jw_raw(jw_t *w, const char *s) { jw_put(w, s, strlen(s)); }

void jw_str(jw_t *w, const char *s) {
    jw_put(w, "\"", 1);
    for (const char *p = s; *p; ++p) {
        unsigned char c = (unsigned char)*p;
        char esc[8];
        if (c == '"' || c == '\\') {
            esc[0] = '\\', esc[1] = (char)c;
            jw_put(w, esc, 2);
        } else if (c < 0x20) {
            static const char digits[] = "0123456789abcdef";
            esc[0] = '\\', esc[1] = 'u', esc[2] = esc[3] = '0';
            esc[4] = digits[c >> 4], esc[5] = digits[c & 15];
            jw_put(w, esc, 6);
        } else
            jw_put(w, p, 1);
    }
    jw_put(w, "\"", 1);
}

/* libc's %llu: a 64-bit division here would need libgcc's __udivdi3, which the Q2's libc lacks */
void jw_u64(jw_t *w, u64 v) {
    char d[24];
    snprintf(d, sizeof d, "%llu", v);
    jw_raw(w, d);
}

void jw_i64(jw_t *w, long long v) {
    if (v < 0) {
        jw_raw(w, "-");
        jw_u64(w, (u64)0 - (u64)v);
    } else
        jw_u64(w, (u64)v);
}

int jw_end(jw_t *w) {
    if (!w->over && w->flush && w->n) {
        if (w->flush(w->ctx, w->buf, w->n)) w->over = 1;
        w->n = 0;
    }
    return w->over ? -1 : 0;
}

/* ---- requests ---- */

static const char *number(const char *s, u64 *out) {
    if (*s < '0' || *s > '9') return 0;
    u64 x = 0;
    for (; *s >= '0' && *s <= '9'; ++s) {
        u64 d = (u64)(*s - '0');
        if (x > 1844674407370955161ull || (x == 1844674407370955161ull && d > 5))
            return 0; /* past 2^64 - 1 */
        x = x * 10 + d;
    }
    *out = x;
    return s;
}

int link_u64(const char *s, u64 *out) {
    const char *e = number(s, out);
    return e && !*e;
}

int link_range(const char *s, u64 *a, u64 *b, u64 *size) {
    if (strncmp(s, "bytes ", 6)) return 0;
    const char *p = number(s + 6, a);
    if (!p || *p != '-' || !(p = number(p + 1, b)) || *p != '/' || !(p = number(p + 1, size)))
        return 0;
    return !*p && *a <= *b && *b < *size;
}

static int hexval(char c) {
    return c >= '0' && c <= '9'   ? c - '0'
           : c >= 'a' && c <= 'f' ? c - 'a' + 10
           : c >= 'A' && c <= 'F' ? c - 'A' + 10
                                  : -1;
}

int link_query(const char *q, const char *key, char *out, unsigned cap) {
    unsigned k = strlen(key);
    for (const char *p = q; p && *p;) {
        const char *end = strchr(p, '&');
        if (!end) end = p + strlen(p);
        if (!strncmp(p, key, k) && p[k] == '=') {
            unsigned n = 0;
            for (const char *s = p + k + 1; s < end; ++s) {
                int c = (unsigned char)*s;
                if (c == '+')
                    c = ' ';
                else if (c == '%') {
                    int hi = end - s > 2 ? hexval(s[1]) : -1, lo = hi >= 0 ? hexval(s[2]) : -1;
                    if (lo < 0) return -1;
                    c = hi << 4 | lo;
                    s += 2;
                }
                if (!c || n + 1 >= cap) return -1;
                out[n++] = (char)c;
            }
            out[n] = 0;
            return (int)n;
        }
        p = *end ? end + 1 : 0;
    }
    return -1;
}

void link_sign(const char *token, const char *method, const char *target, const char *seq,
               const char *body_hex, char out[65]) {
    /* key, then the message streamed: HMAC's inner hash over (key ^ ipad) and the parts */
    unsigned char k[64] = { 0 }, pad[64], inner[32], mac[32];
    unsigned kn = strlen(token);
    if (kn > 64)
        sha256(token, kn, k);
    else
        for (unsigned i = 0; i < kn; ++i) k[i] = (unsigned char)token[i];
    sha256_t s;
    for (int i = 0; i < 64; ++i) pad[i] = k[i] ^ 0x36;
    sha256_init(&s);
    sha256_update(&s, pad, 64);
    const char *parts[4] = { method, target, seq, body_hex };
    for (int i = 0; i < 4; ++i) {
        if (i) sha256_update(&s, "\n", 1);
        sha256_update(&s, parts[i], strlen(parts[i]));
    }
    sha256_final(&s, inner);
    for (int i = 0; i < 64; ++i) pad[i] = k[i] ^ 0x5c;
    sha256_init(&s);
    sha256_update(&s, pad, 64);
    sha256_update(&s, inner, 32);
    sha256_final(&s, mac);
    hex_of(mac, 32, out);
}

int link_sig_eq(const char *want, const char *sig) {
    if (strlen(sig) != 64) return 0;
    unsigned diff = 0;
    for (int i = 0; i < 64; ++i) {
        char c = sig[i];
        if (c >= 'A' && c <= 'F') c = (char)(c - 'A' + 'a');
        diff |= (unsigned)(c ^ want[i]);
    }
    return !diff;
}

/* ---- the manifest ---- */

char mf_kind(const char *name) {
    return !strcmp(name, "music")      ? 'm'
           : !strcmp(name, "podcast")  ? 'p'
           : !strcmp(name, "playlist") ? 'l'
                                       : 0;
}

const char *mf_kind_name(char kind) {
    return kind == 'p' ? "podcast" : kind == 'l' ? "playlist" : "music";
}

static int same_path(const char *a, const char *b) {
    for (;; ++a, ++b) {
        char x = *a >= 'A' && *a <= 'Z' ? (char)(*a + 32) : *a,
             y = *b >= 'A' && *b <= 'Z' ? (char)(*b + 32) : *b;
        if (x != y) return 0;
        if (!x) return 1;
    }
}

int mf_find(const manifest_t *m, const char *path) {
    for (unsigned i = 0; i < m->n; ++i)
        if (same_path(m->f[i].path, path)) return (int)i;
    return -1;
}

int mf_set(manifest_t *m, const char *path, u64 size, const char *sha, char kind, long long added) {
    int i = mf_find(m, path);
    unsigned len = strlen(path);
    char *copy = malloc(len + 1);
    if (!copy) return -1;
    memcpy(copy, path, len + 1);
    if (i < 0) {
        if (m->n >= MF_MAX) {
            free(copy);
            return -1;
        }
        if (m->n == m->cap) {
            unsigned cap = m->cap ? m->cap * 2 : 64;
            mf_file_t *f = realloc(m->f, cap * sizeof *f);
            if (!f) {
                free(copy);
                return -1;
            }
            m->f = f, m->cap = cap;
        }
        i = (int)m->n++;
    } else
        free(m->f[i].path);
    mf_file_t *f = &m->f[i];
    f->path = copy, f->size = size, f->added = added, f->kind = kind;
    memcpy(f->sha, sha, 64);
    f->sha[64] = 0;
    for (int k = 0; k < 64; ++k)
        if (f->sha[k] >= 'A' && f->sha[k] <= 'F') f->sha[k] = (char)(f->sha[k] + 32);
    return 0;
}

void mf_drop(manifest_t *m, int i) {
    if (i < 0 || (unsigned)i >= m->n) return;
    free(m->f[i].path);
    memmove(&m->f[i], &m->f[i + 1], (m->n - (unsigned)i - 1) * sizeof *m->f);
    --m->n;
}

void mf_free(manifest_t *m) {
    for (unsigned i = 0; i < m->n; ++i) free(m->f[i].path);
    free(m->f);
    m->f = 0, m->n = m->cap = 0;
}

u64 mf_bytes(const manifest_t *m) {
    u64 n = 0;
    for (unsigned i = 0; i < m->n; ++i) n += m->f[i].size;
    return n;
}

static int file_of(manifest_t *m, const char *v, const char *ve) {
    const char *a, *ae;
    char path[PATH_MAX_BYTES + 1], sha[65], kind[16];
    u64 size, added = 0;
    int n;
    if (!json_get(v, ve, "path", &a, &ae) || (n = json_string(a, ae, path, sizeof path)) < 0 ||
        !link_path_ok(path, (unsigned)n, 0))
        return 0;
    if (!json_get(v, ve, "size", &a, &ae) || !json_u64(a, ae, &size)) return 0;
    if (!json_get(v, ve, "sha256", &a, &ae) || json_string(a, ae, sha, sizeof sha) != 64 ||
        !link_hex_ok(sha, 64))
        return 0;
    if (!json_get(v, ve, "kind", &a, &ae) || json_string(a, ae, kind, sizeof kind) < 0 ||
        !mf_kind(kind))
        return 0;
    if (json_get(v, ve, "added", &a, &ae)) json_u64(a, ae, &added);
    return !mf_set(m, path, size, sha, mf_kind(kind), (long long)added);
}

int mf_parse(manifest_t *m, const char *json, unsigned n) {
    mf_free(m);
    m->generation = 0;
    const char *e = json + n, *v, *ve;
    if (!json_skip(json, e, 0)) return -1;
    if (json_get(json, e, "generation", &v, &ve)) json_u64(v, ve, &m->generation);
    json_iter_t it;
    if (!json_get(json, e, "files", &v, &ve) || !json_iter_begin(&it, v, ve)) return -1;
    while (json_iter_next(&it, &v, &ve)) file_of(m, v, ve);
    return 0;
}

void mf_write(const manifest_t *m, const char *device_id, jw_t *w) {
    jw_raw(w, "{\"v\": 1, \"device_id\": ");
    jw_str(w, device_id);
    jw_raw(w, ", \"generation\": ");
    jw_u64(w, m->generation);
    jw_raw(w, ",\n \"files\": [");
    for (unsigned i = 0; i < m->n; ++i) {
        const mf_file_t *f = &m->f[i];
        jw_raw(w, i ? ",\n  {\"path\": " : "\n  {\"path\": ");
        jw_str(w, f->path);
        jw_raw(w, ", \"size\": ");
        jw_u64(w, f->size);
        jw_raw(w, ", \"sha256\": \"");
        jw_raw(w, f->sha);
        jw_raw(w, "\", \"kind\": \"");
        jw_raw(w, mf_kind_name(f->kind));
        jw_raw(w, "\", \"added\": ");
        jw_i64(w, f->added);
        jw_raw(w, "}");
    }
    jw_raw(w, "]}\n");
}

/* ---- paired clients ---- */

int link_client_id_ok(const char *id) {
    unsigned n = strlen(id);
    if (!n || n > CLIENT_ID_MAX) return 0;
    for (unsigned i = 0; i < n; ++i) {
        char c = id[i];
        if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') ||
              c == '-' || c == '_' || c == '.'))
            return 0;
    }
    return 1;
}

int clients_find(const clients_t *cs, const char *id) {
    for (unsigned i = 0; i < cs->n; ++i)
        if (!strcmp(cs->c[i].id, id)) return (int)i;
    return -1;
}

void clients_drop(clients_t *cs, int i) {
    if (i < 0 || (unsigned)i >= cs->n) return;
    memmove(&cs->c[i], &cs->c[i + 1], (cs->n - (unsigned)i - 1) * sizeof *cs->c);
    --cs->n;
}

int clients_add(clients_t *cs, const char *id, const char *name, const char *token, long long now) {
    clients_drop(cs, clients_find(cs, id));
    if (cs->n == CLIENTS_MAX) {
        int oldest = 0;
        for (unsigned i = 1; i < cs->n; ++i)
            if (cs->c[i].paired_at < cs->c[oldest].paired_at) oldest = (int)i;
        clients_drop(cs, oldest);
    }
    client_t *c = &cs->c[cs->n];
    memset(c, 0, sizeof *c);
    memcpy(c->id, id, strlen(id) + 1);
    link_name(name, c->name);
    memcpy(c->token, token, 64);
    c->paired_at = now;
    return (int)cs->n++;
}

void link_name(const char *s, char *out) {
    unsigned n = 0, len = strlen(s);
    for (unsigned i = 0; i < len;) {
        unsigned k = 1;
        while (i + k < len && ((unsigned char)s[i + k] & 0xc0) == 0x80) ++k;
        if (link_utf8_ok(s + i, k)) {
            if (n + k > CLIENT_NAME_MAX) break;
            memcpy(out + n, s + i, k);
            n += k;
        }
        i += k;
    }
    out[n] = 0;
}

int clients_parse(clients_t *cs, const char *json, unsigned n) {
    cs->n = 0;
    const char *e = json + n, *v, *ve, *a, *ae;
    json_iter_t it;
    if (!json_iter_begin(&it, json, json + n)) {
        const char *p = ws(json, e);
        if (!json_iter_begin(&it, p, json_skip(p, e, 0))) return -1;
    }
    while (json_iter_next(&it, &v, &ve)) {
        char id[CLIENT_ID_MAX + 1], name[256], token[65];
        u64 seq = 0, at = 0;
        if (!json_get(v, ve, "client_id", &a, &ae) || json_string(a, ae, id, sizeof id) < 0 ||
            !link_client_id_ok(id))
            continue;
        if (!json_get(v, ve, "token", &a, &ae) || json_string(a, ae, token, sizeof token) != 64 ||
            !link_hex_ok(token, 64))
            continue;
        if (!json_get(v, ve, "name", &a, &ae) || json_string(a, ae, name, sizeof name) < 0)
            name[0] = 0;
        if (json_get(v, ve, "seq", &a, &ae)) json_u64(a, ae, &seq);
        if (json_get(v, ve, "paired_at", &a, &ae)) json_u64(a, ae, &at);
        int i = clients_add(cs, id, name, token, (long long)at);
        cs->c[i].seq = seq;
    }
    return it.p ? 0 : -1;
}

void clients_write(const clients_t *cs, jw_t *w) {
    jw_raw(w, "[");
    for (unsigned i = 0; i < cs->n; ++i) {
        const client_t *c = &cs->c[i];
        jw_raw(w, i ? ",\n {\"client_id\": " : "\n {\"client_id\": ");
        jw_str(w, c->id);
        jw_raw(w, ", \"name\": ");
        jw_str(w, c->name);
        jw_raw(w, ", \"token\": \"");
        jw_raw(w, c->token);
        jw_raw(w, "\", \"seq\": ");
        jw_u64(w, c->seq);
        jw_raw(w, ", \"paired_at\": ");
        jw_i64(w, c->paired_at);
        jw_raw(w, "}");
    }
    jw_raw(w, "]\n");
}

/* ---- the managed list ---- */

unsigned link_hash(const char *path) {
    unsigned h = 2166136261u;
    for (const unsigned char *p = (const unsigned char *)path; *p; ++p)
        h = (h ^ (*p >= 'A' && *p <= 'Z' ? *p + 32u : *p)) * 16777619u;
    return h;
}

static void sift(unsigned *a, unsigned i, unsigned n) {
    for (unsigned c; (c = 2 * i + 1) < n; i = c) {
        if (c + 1 < n && a[c + 1] > a[c]) ++c;
        if (a[i] >= a[c]) return;
        unsigned t = a[i];
        a[i] = a[c], a[c] = t;
    }
}

void u32_sort(unsigned *a, unsigned n) {
    for (unsigned i = n / 2; i-- > 0;) sift(a, i, n);
    for (unsigned end = n; end > 1;) {
        unsigned t = a[0];
        a[0] = a[--end], a[end] = t;
        sift(a, 0, end);
    }
}

/* The folders under path's top one: the slashes past its first, but its last segment's */
unsigned link_folders(const char *path) {
    unsigned k = 0;
    for (const char *p = strchr(path, '/'); p && (p = strchr(p + 1, '/'));) ++k;
    return k;
}

unsigned link_managed(const char *const *paths, unsigned n, unsigned *h) {
    unsigned k = 0;
    char folder[PATH_MAX_BYTES + 1];
    for (unsigned i = 0; i < n; ++i) {
        h[k++] = link_hash(paths[i]);
        unsigned len = strlen(paths[i]);
        if (len > PATH_MAX_BYTES) continue;
        memcpy(folder, paths[i], len + 1);
        for (char *p = strchr(folder, '/'); p && (p = strchr(p + 1, '/'));) {
            char was = p[1];
            p[1] = 0;
            h[k++] = link_hash(folder);
            p[1] = was;
        }
    }
    u32_sort(h, k);
    unsigned out = 0;
    for (unsigned i = 0; i < k; ++i)
        if (!out || h[out - 1] != h[i]) h[out++] = h[i];
    return out;
}

/* s's field i (white space apart) on its line, into out (cap bytes): 1 when there */
static int field(const char *s, unsigned i, char *out, unsigned cap) {
    for (;;) {
        while (*s == ' ' || *s == '\t') ++s;
        if (!*s || *s == '\n') return 0;
        const char *e = s;
        while (*e && *e != ' ' && *e != '\t' && *e != '\n') ++e;
        if (!i--) {
            unsigned n = (unsigned)(e - s);
            if (n >= cap) return 0;
            memcpy(out, s, n);
            out[n] = 0;
            return 1;
        }
        s = e;
    }
}

static const char *next_line(const char *s) {
    const char *e = strchr(s, '\n');
    return e ? e + 1 : 0;
}

int link_network(const char *route, const char *arp, char *out, unsigned cap) {
    char f[32], ip[16] = "";
    for (const char *l = route ? next_line(route) : 0; l && !ip[0]; l = next_line(l)) {
        unsigned g = 0, k = 0;
        if (!field(l, 1, f, sizeof f) || strcmp(f, "00000000") || !field(l, 2, f, sizeof f))
            continue;
        for (; f[k] && k < 8; ++k) {
            char c = f[k];
            g = g << 4 | (unsigned)(c >= 'a' ? c - 'a' + 10 : c >= 'A' ? c - 'A' + 10 : c - '0');
        }
        if (k == 8 && !f[k] && g &&
            link_hex_ok(f, 8)) /* the kernel's order: the first byte lowest */
            snprintf(ip, sizeof ip, "%u.%u.%u.%u", g & 255, g >> 8 & 255, g >> 16 & 255, g >> 24);
    }
    if (!ip[0]) return -1;
    for (const char *l = arp ? next_line(arp) : 0; l; l = next_line(l))
        if (field(l, 0, f, sizeof f) && !strcmp(f, ip) && field(l, 2, f, sizeof f) &&
            strcmp(f, "0x0") && field(l, 3, f, sizeof f) && strlen(f) == 17 &&
            strcmp(f, "00:00:00:00:00:00")) {
            for (char *p = f; *p; ++p)
                if (*p >= 'A' && *p <= 'Z') *p = (char)(*p + 32);
            return snprintf(out, cap, "%s", f) < (int)cap ? (int)strlen(f) : -1;
        }
    return snprintf(out, cap, "%s", ip) < (int)cap ? (int)strlen(ip) : -1;
}

/* ---- firmware ---- */

int link_fw_info(const char *tar, unsigned n, char version[8]) {
    static const char name[] = "firmware_v20.info", model[] = "Shanling Q2\n";
    u64 size = 0;
    unsigned i = 124;
    if (n < 512 || memcmp(tar, name, sizeof name) || (tar[156] != '0' && tar[156]))
        return 0; /* the first member, a file of that name */
    while (i < 136 && tar[i] == ' ') ++i;
    for (; i < 136 && tar[i] >= '0' && tar[i] <= '7'; ++i) size = size * 8 + (u64)(tar[i] - '0');
    if ((i < 136 && tar[i] && tar[i] != ' ') || size > n - 512) return 0;
    const char *text = tar + 512, *v = text + sizeof model - 1;
    if (size < sizeof model + 5 || memcmp(text, model, sizeof model - 1) || v[5] != '\n')
        return 0; /* the model's line, then the version's */
    for (i = 0; i < 5; ++i)
        if (v[i] <= ' ' || v[i] >= 127) return 0;
    memcpy(version, v, 5);
    version[5] = 0;
    return 1;
}
