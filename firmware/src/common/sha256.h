/* SHA-256 (FIPS 180-4) and HMAC-SHA256 (RFC 2104), freestanding: no libc. The link helper's
 * (src/helpers/link.c) upload hashes and request signatures. */
#ifndef SHA256_H
#define SHA256_H

typedef struct {
    unsigned h[8];
    unsigned long long n; /* bytes hashed */
    unsigned char block[64];
    unsigned used; /* bytes in block */
} sha256_t;

void sha256_init(sha256_t *s);
void sha256_update(sha256_t *s, const void *data, unsigned n);
void sha256_final(sha256_t *s, unsigned char out[32]);
void sha256(const void *data, unsigned n, unsigned char out[32]);
void hmac_sha256(const void *key, unsigned key_n, const void *msg, unsigned msg_n,
                 unsigned char out[32]);
/* n bytes as 2n lowercase hex digits and a NUL */
void hex_of(const unsigned char *bytes, unsigned n, char *out);

#endif
