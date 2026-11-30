/* The Wi-Fi setup hotspot's pure parts (hotspot_core.h). */
#include "helpers/hotspot_core.h"

#include <stdlib.h>
#include <string.h>

/* QR codes (ISO/IEC 18004), versions 1 to 6 at level M, each version's blocks all one length:
 * error correction codewords a block, blocks, all codewords */
static const unsigned char QR_ECC[7] = { 0, 10, 16, 26, 18, 24, 16 };
static const unsigned char QR_BLOCKS[7] = { 0, 1, 1, 1, 2, 2, 4 };
static const unsigned char QR_RAW[7] = { 0, 26, 44, 70, 100, 134, 172 };

typedef struct {
    int size;
    unsigned char *m;  /* the modules, 1 dark */
    unsigned char *fn; /* 1 where a function pattern is, which data and masks leave alone */
} qr_t;

static void qr_set(qr_t *q, int x, int y, int dark) {
    q->m[y * q->size + x] = (unsigned char)(dark != 0);
    q->fn[y * q->size + x] = 1;
}

static unsigned gf_mul(unsigned x, unsigned y) { /* GF(2^8) over x^8 + x^4 + x^3 + x^2 + 1 */
    unsigned z = 0;
    for (int i = 7; i >= 0; --i) {
        z = (z << 1) ^ ((z >> 7) * 0x11d);
        z ^= ((y >> i) & 1) * x;
    }
    return z & 255;
}

/* The block's error correction codewords (degree d) after its data (n bytes) */
static void rs_ecc(const unsigned char *data, unsigned n, unsigned d, unsigned char *out) {
    unsigned char div[32] = { 0 };
    unsigned root = 1;
    div[d - 1] = 1;
    for (unsigned i = 0; i < d; ++i) {
        for (unsigned j = 0; j < d; ++j) {
            div[j] = (unsigned char)gf_mul(div[j], root);
            if (j + 1 < d) div[j] ^= div[j + 1];
        }
        root = gf_mul(root, 2);
    }
    memset(out, 0, d);
    for (unsigned i = 0; i < n; ++i) {
        unsigned factor = data[i] ^ out[0];
        memmove(out, out + 1, d - 1);
        out[d - 1] = 0;
        for (unsigned j = 0; j < d; ++j) out[j] ^= (unsigned char)gf_mul(div[j], factor);
    }
}

static void qr_format(qr_t *q, int mask) { /* level M's bits (00) and the mask's, both copies */
    unsigned data = (unsigned)mask, rem = data;
    for (int i = 0; i < 10; ++i) rem = (rem << 1) ^ ((rem >> 9) * 0x537);
    unsigned bits = ((data << 10) | rem) ^ 0x5412;
    int s = q->size;
    for (int i = 0; i <= 5; ++i) qr_set(q, 8, i, bits >> i & 1);
    qr_set(q, 8, 7, bits >> 6 & 1);
    qr_set(q, 8, 8, bits >> 7 & 1);
    qr_set(q, 7, 8, bits >> 8 & 1);
    for (int i = 9; i < 15; ++i) qr_set(q, 14 - i, 8, bits >> i & 1);
    for (int i = 0; i < 8; ++i) qr_set(q, s - 1 - i, 8, bits >> i & 1);
    for (int i = 8; i < 15; ++i) qr_set(q, 8, s - 15 + i, bits >> i & 1);
    qr_set(q, 8, s - 8, 1); /* the dark module */
}

static void qr_patterns(qr_t *q, int version) {
    int s = q->size, at[3][2] = { { 3, 3 }, { s - 4, 3 }, { 3, s - 4 } };
    for (int i = 0; i < s; ++i) qr_set(q, 6, i, i % 2 == 0), qr_set(q, i, 6, i % 2 == 0);
    for (int k = 0; k < 3; ++k) /* finders, with their separators */
        for (int dy = -4; dy <= 4; ++dy)
            for (int dx = -4; dx <= 4; ++dx) {
                int x = at[k][0] + dx, y = at[k][1] + dy, d = abs(dx) > abs(dy) ? abs(dx) : abs(dy);
                if (x >= 0 && x < s && y >= 0 && y < s) qr_set(q, x, y, d != 2 && d != 4);
            }
    if (version >= 2) /* one alignment pattern, bottom right, in versions 2 to 6 */
        for (int dy = -2; dy <= 2; ++dy)
            for (int dx = -2; dx <= 2; ++dx)
                qr_set(q, s - 7 + dx, s - 7 + dy, (abs(dx) > abs(dy) ? abs(dx) : abs(dy)) != 1);
    qr_format(q, 0); /* reserves the format modules */
}

static void qr_data(qr_t *q, const unsigned char *code, unsigned n) {
    unsigned i = 0;
    int s = q->size;
    for (int right = s - 1; right >= 1; right -= 2) {
        if (right == 6) right = 5; /* the vertical timing pattern */
        for (int vert = 0; vert < s; ++vert)
            for (int j = 0; j < 2; ++j) {
                int x = right - j, y = ((right + 1) & 2) == 0 ? s - 1 - vert : vert;
                if (q->fn[y * s + x] || i >= n * 8) continue;
                q->m[y * s + x] = code[i >> 3] >> (7 - (i & 7)) & 1;
                ++i;
            }
    }
}

static int mask_bit(int mask, int x, int y) {
    switch (mask) {
    case 0:
        return (x + y) % 2 == 0;
    case 1:
        return y % 2 == 0;
    case 2:
        return x % 3 == 0;
    case 3:
        return (x + y) % 3 == 0;
    case 4:
        return (x / 3 + y / 2) % 2 == 0;
    case 5:
        return x * y % 2 + x * y % 3 == 0;
    case 6:
        return (x * y % 2 + x * y % 3) % 2 == 0;
    default:
        return ((x + y) % 2 + x * y % 3) % 2 == 0;
    }
}

static void qr_mask(qr_t *q, int mask) { /* applied twice, undone */
    for (int y = 0; y < q->size; ++y)
        for (int x = 0; x < q->size; ++x)
            if (!q->fn[y * q->size + x])
                q->m[y * q->size + x] ^= (unsigned char)mask_bit(mask, x, y);
}

/* A module, light outside the code (its quiet zone); col reads the column for the row */
static int qr_at(const qr_t *q, int a, int b, int col) {
    int x = col ? b : a, y = col ? a : b;
    return x >= 0 && x < q->size && y >= 0 && y < q->size && q->m[y * q->size + x];
}

/* The standard's penalty: runs of five or more, 2x2 blocks, finder-like 1:1:3:1:1 runs with four
 * light modules on a side, and the dark share's distance from half */
static long qr_penalty(const qr_t *q) {
    static const unsigned char finder[2][11] = { { 1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0 },
                                                 { 0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1 } };
    int s = q->size;
    long p = 0, dark = 0;
    for (int col = 0; col < 2; ++col)
        for (int b = 0; b < s; ++b) {
            int run = 1;
            for (int a = 1; a <= s; ++a) {
                if (a < s && qr_at(q, a, b, col) == qr_at(q, a - 1, b, col)) {
                    ++run;
                    continue;
                }
                if (run >= 5) p += 3 + run - 5;
                run = 1;
            }
            for (int a = -10; a < s; ++a)
                for (int f = 0; f < 2; ++f) {
                    int k = 0;
                    while (k < 11 && qr_at(q, a + k, b, col) == finder[f][k]) ++k;
                    p += k == 11 ? 40 : 0;
                }
        }
    for (int y = 0; y < s; ++y)
        for (int x = 0; x < s; ++x) {
            int c = q->m[y * s + x];
            dark += c;
            if (x + 1 < s && y + 1 < s && c == q->m[y * s + x + 1] && c == q->m[(y + 1) * s + x] &&
                c == q->m[(y + 1) * s + x + 1])
                p += 3;
        }
    long total = (long)s * s, k = (labs(dark * 20 - total * 10) + total - 1) / total - 1;
    return p + k * 10;
}

int qr_encode(const char *text, unsigned n, unsigned char out[QR_MAX * QR_MAX]) {
    int v = 1;
    while (v <= 6 && 12 + 8 * n > (unsigned)(QR_RAW[v] - QR_ECC[v] * QR_BLOCKS[v]) * 8) ++v;
    if (v > 6) return 0;
    unsigned cap = QR_RAW[v] - QR_ECC[v] * QR_BLOCKS[v], bit = 0;
    unsigned char data[108] = { 0 }, code[172];
    /* byte mode (0100), the count, the bytes, a terminator of up to 4 bits; then 0xec 0x11 */
#define PUT(value, bits)                                                                           \
    for (int i_ = (bits) - 1; i_ >= 0; --i_, ++bit)                                                \
        if ((value) >> i_ & 1) data[bit >> 3] |= (unsigned char)(0x80 >> (bit & 7))
    PUT(4u, 4);
    PUT(n, 8);
    for (unsigned i = 0; i < n; ++i) PUT((unsigned char)text[i], 8);
#undef PUT
    for (unsigned i = (bit + 4 + 7) / 8 < cap ? (bit + 4 + 7) / 8 : cap, pad = 0xec; i < cap; ++i)
        data[i] = (unsigned char)pad, pad ^= 0xec ^ 0x11;
    unsigned blocks = QR_BLOCKS[v], k = cap / blocks, d = QR_ECC[v], at = 0;
    unsigned char ecc[4][26];
    for (unsigned b = 0; b < blocks; ++b) rs_ecc(data + b * k, k, d, ecc[b]);
    for (unsigned i = 0; i < k; ++i)
        for (unsigned b = 0; b < blocks; ++b) code[at++] = data[b * k + i];
    for (unsigned i = 0; i < d; ++i)
        for (unsigned b = 0; b < blocks; ++b) code[at++] = ecc[b][i];
    unsigned char fn[QR_MAX * QR_MAX] = { 0 };
    qr_t q = { 4 * v + 17, out, fn };
    memset(out, 0, (unsigned)(q.size * q.size));
    qr_patterns(&q, v);
    qr_data(&q, code, at);
    int best = 0;
    long least = -1;
    for (int mask = 0; mask < 8; ++mask) {
        qr_mask(&q, mask);
        qr_format(&q, mask);
        long p = qr_penalty(&q);
        if (least < 0 || p < least) least = p, best = mask;
        qr_mask(&q, mask);
    }
    qr_mask(&q, best);
    qr_format(&q, best);
    return q.size;
}

void qr_hex(const unsigned char *m, int size, char *out) {
    static const char digits[] = "0123456789abcdef";
    for (int y = 0; y < size; ++y)
        for (int x = 0; x < size; x += 4) {
            unsigned nib = 0;
            for (int i = 0; i < 4; ++i) nib = nib << 1 | (x + i < size && m[y * size + x + i]);
            *out++ = digits[nib];
        }
    *out = 0;
}

unsigned wifi_uri(const char *ssid, const char *pass, char *out, unsigned cap) {
    unsigned n = 0;
    const char *parts[] = { "WIFI:T:WPA;S:", ssid, ";P:", pass, ";;" };
    for (unsigned k = 0; k < 5; ++k)
        for (const char *p = parts[k]; *p; ++p) {
            int esc = k % 2 && strchr("\\;,:\"", *p);
            if (n + (unsigned)esc + 1 >= cap) return 0;
            if (esc) out[n++] = '\\';
            out[n++] = *p;
        }
    out[n] = 0;
    return n;
}

unsigned dns_reply(const unsigned char *q, unsigned n, const unsigned char addr[4],
                   unsigned char *out, unsigned cap) {
    /* a standard query (QR 0, opcode 0) with one question */
    if (n < 17 || (q[2] & 0xf8) || q[4] || q[5] != 1) return 0;
    unsigned p = 12;
    while (p < n && q[p]) {
        if (q[p] > 63) return 0; /* no compression in a question */
        p += q[p] + 1u;
    }
    if (p + 5 > n || p + 5 + 16 > cap) return 0;
    unsigned end = p + 5, type = (unsigned)q[p + 1] << 8 | q[p + 2],
             cls = (unsigned)q[p + 3] << 8 | q[p + 4];
    memcpy(out, q, end);
    out[2] = (unsigned char)(0x84 | (q[2] & 1)); /* a response, authoritative, RD as asked */
    out[3] = 0x80;                               /* recursion available, NOERROR */
    memset(out + 6, 0, 6);
    if ((type != 1 && type != 255) || cls != 1) return end;
    static const unsigned char rr[] = { 0xc0, 12, 0, 1, 0, 1, 0, 0, 0, 0, 0, 4 };
    out[7] = 1;
    memcpy(out + end, rr, sizeof rr);
    memcpy(out + end + sizeof rr, addr, 4);
    return end + (unsigned)sizeof rr + 4;
}

static int hex_digit(int c) {
    return c >= '0' && c <= '9'   ? c - '0'
           : c >= 'a' && c <= 'f' ? c - 'a' + 10
           : c >= 'A' && c <= 'F' ? c - 'A' + 10
                                  : -1;
}

int form_value(const char *body, const char *key, char *out, unsigned cap) {
    unsigned k = (unsigned)strlen(key);
    for (const char *p = body; p; p = strchr(p, '&') ? strchr(p, '&') + 1 : 0) {
        if (strncmp(p, key, k) || p[k] != '=') continue;
        unsigned n = 0;
        for (p += k + 1; *p && *p != '&' && n + 1 < cap; ++p) {
            int hi = *p == '%' ? hex_digit(p[1]) : -1, lo = hi >= 0 ? hex_digit(p[2]) : -1;
            if (lo >= 0)
                out[n++] = (char)(hi << 4 | lo), p += 2;
            else
                out[n++] = *p == '+' ? ' ' : *p;
        }
        out[n] = 0;
        return 1;
    }
    out[0] = 0;
    return 0;
}

unsigned cli_unescape(const char *s, unsigned char *out, unsigned cap) {
    unsigned n = 0;
    while (*s && n < cap) {
        if (*s != '\\' || !s[1]) {
            out[n++] = (unsigned char)*s++;
            continue;
        }
        char c = s[1];
        s += 2;
        int hi = c == 'x' ? hex_digit(s[0]) : -1, lo = hi >= 0 ? hex_digit(s[1]) : -1;
        if (lo >= 0)
            out[n++] = (unsigned char)(hi << 4 | lo), s += 2;
        else
            out[n++] = c == 'n'   ? '\n'
                       : c == 'r' ? '\r'
                       : c == 't' ? '\t'
                       : c == 'e' ? 27
                                  : (unsigned char)c;
    }
    return n;
}

unsigned scan_line(const char *line, unsigned char ssid[32], int *dbm, int *locked, int *sae) {
    const char *f[5];
    unsigned k = 0;
    for (const char *p = line; k < 5; ++k) {
        f[k] = p;
        if (k < 4 && !(p = strchr(p, '\t'))) return 0;
        if (k < 4) ++p;
    }
    char flags[160];
    unsigned fl = (unsigned)(strchr(f[3], '\t') - f[3]);
    if (fl >= sizeof flags) return 0;
    memcpy(flags, f[3], fl);
    flags[fl] = 0;
    char name[160]; /* 32 bytes, each at most \xNN */
    unsigned nl = (unsigned)strcspn(f[4], "\r\n");
    if (nl >= sizeof name) return 0;
    memcpy(name, f[4], nl);
    name[nl] = 0;
    unsigned n = cli_unescape(name, ssid, 32);
    if (!n) return 0;
    *dbm = atoi(f[2]);
    *locked = strstr(flags, "WPA") || strstr(flags, "WEP") || strstr(flags, "RSN") ||
              strstr(flags, "SAE");
    *sae = strstr(flags, "SAE") && !strstr(flags, "PSK");
    return n;
}

unsigned html_text(const unsigned char *s, unsigned n, char *out, unsigned cap) {
    unsigned w = 0;
    for (unsigned i = 0; i < n; ++i) {
        const char *e = s[i] == '<'                   ? "&lt;"
                        : s[i] == '>'                 ? "&gt;"
                        : s[i] == '&'                 ? "&amp;"
                        : s[i] == '"'                 ? "&quot;"
                        : s[i] == '\''                ? "&#39;"
                        : s[i] < 0x20 || s[i] == 0x7f ? "\xef\xbf\xbd"
                                                      : 0;
        unsigned len = e ? (unsigned)strlen(e) : 1;
        if (w + len >= cap) break;
        if (e)
            memcpy(out + w, e, len);
        else
            out[w] = (char)s[i];
        w += len;
    }
    if (cap) out[w] = 0;
    return w;
}

void to_hex(const unsigned char *s, unsigned n, char *out) {
    static const char digits[] = "0123456789abcdef";
    for (unsigned i = 0; i < n; ++i)
        out[2 * i] = digits[s[i] >> 4], out[2 * i + 1] = digits[s[i] & 15];
    out[2 * n] = 0;
}

unsigned from_hex(const char *s, unsigned char *out, unsigned cap) {
    unsigned n = 0;
    for (; s[0] && n < cap; s += 2) {
        int hi = hex_digit(s[0]), lo = hi >= 0 ? hex_digit(s[1]) : -1;
        if (lo < 0) return 0;
        out[n++] = (unsigned char)(hi << 4 | lo);
    }
    return s[0] ? 0 : n;
}
