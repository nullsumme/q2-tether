/* key=value state files (q2link's, q2hotspot's, the link journal's): read whole, behind a '\n' so
 * every key follows one, and a key's value or number taken from them. */
#include "common/peq.h"
#ifndef PEQ_HOST
#include "stock.h"
#endif

/* path's bytes in a calloc'd buffer of *size + 1 (NUL-terminated), or 0 and *size 0 when it can't
 * be opened or read or holds over max bytes. */
void *read_all(const char *path, unsigned max, unsigned *size) {
    void *f = fopen(path, "rb");
    char *p = 0;
    long n = f && !fseek(f, 0, 2) ? ftell(f) : -1;
    if (n >= 0 && (unsigned long)n <= max && !fseek(f, 0, 0) && (p = calloc(1, (unsigned)n + 1)) &&
        fread(p, 1, (unsigned)n, f) != (unsigned)n) {
        free(p);
        p = 0;
    }
    if (f) fclose(f);
    *size = p ? (unsigned)n : 0;
    return p;
}

/* A hex digit's value, -1 for any other character. */
int hex(char c) {
    return c >= '0' && c <= '9'                 ? c - '0'
           : (c | 32) >= 'a' && (c | 32) <= 'f' ? (c | 32) - 'a' + 10
                                                : -1;
}

/* The value of key in raw into out (n bytes), "" without one. */
void field(const char *raw, const char *key, char *out, unsigned n) {
    char k[16];
    tk_snprintf(k, sizeof k, "\n%s=", key);
    const char *v = strstr(raw, k), *e;
    unsigned len = 0;
    if (v)
        for (v += strlen(k), e = v; *e && *e != '\n' && len + 1 < n; ++e) ++len;
    while (len && ((unsigned char)v[len] & 0xc0) == 0x80) --len;
    if (len) memcpy(out, v, len);
    out[len] = 0;
}

/* key's leading decimal digits as a number, 0 without any. */
unsigned long long number(const char *raw, const char *key) {
    char v[24];
    unsigned long long x = 0;
    field(raw, key, v, sizeof v);
    for (const char *c = v; *c >= '0' && *c <= '9'; ++c) x = x * 10 + (unsigned)(*c - '0');
    return x;
}

/* path's bytes into raw behind a '\n', as field() reads; their count, 0 for no file. */
unsigned state_read(const char *path, char *raw, unsigned size) {
    void *f = fopen(path, "rb");
    unsigned n = f ? fread(raw + 1, 1, size - 2, f) : 0;
    if (f) fclose(f);
    raw[0] = '\n';
    raw[n + 1] = 0;
    return n;
}
