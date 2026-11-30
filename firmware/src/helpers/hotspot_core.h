/* The Wi-Fi setup hotspot's pure parts (hotspot_core.c): the join code, the DNS answer, the form
 * and wpa_cli's scan list, kept apart from hotspot.c's processes and sockets so test/hotspot.py
 * checks them through ctypes. */
#ifndef HOTSPOT_CORE_H
#define HOTSPOT_CORE_H

#define QR_MAX 41 /* version 6, the largest qr_encode makes: the QR page's code fits it */

/* text's QR code, byte mode at level M, in the smallest of versions 1 to 6 that holds it: its
 * size (21 to 41), the modules row by row in out (1 dark), or 0 when it is too long */
int qr_encode(const char *text, unsigned n, unsigned char out[QR_MAX * QR_MAX]);
/* The code as the QR page reads it (qr_page.c qr_refresh): size rows of (size + 3) / 4 hex digits,
 * the leftmost module the high bit; out holds size * ((size + 3) / 4) + 1 bytes */
void qr_hex(const unsigned char *m, int size, char *out);

/* The join text a phone's camera reads (WIFI:T:WPA;S:...;P:...;;), its \ ; , : and " escaped:
 * its length, 0 when it doesn't fit cap */
unsigned wifi_uri(const char *ssid, const char *pass, char *out, unsigned cap);

/* A DNS reply to the query q (n bytes) in out (cap at least n + 16): every A question answered
 * with addr (4 bytes, network order), any other an empty NOERROR; its length, 0 to send nothing */
unsigned dns_reply(const unsigned char *q, unsigned n, const unsigned char addr[4],
                   unsigned char *out, unsigned cap);

/* An urlencoded form's key, decoded into out (cap bytes with its NUL): 1 when there */
int form_value(const char *body, const char *key, char *out, unsigned cap);

/* wpa_cli's printf_encode'd text back to bytes, at most cap: how many */
unsigned cli_unescape(const char *s, unsigned char *out, unsigned cap);

/* One line of wpa_cli's scan_results (bssid, frequency, signal, flags, ssid, tab-separated): the
 * network's name (1 to 32 bytes) into ssid and its length, its signal in dBm, whether it asks for a
 * password and whether it is WPA3 only (SAE without PSK); 0 for the header, a hidden network or
 * anything else */
unsigned scan_line(const char *line, unsigned char ssid[32], int *dbm, int *locked, int *sae);

/* n bytes into out as HTML text: < > & " ' escaped, control characters as U+FFFD; the bytes
 * written, at most cap - 1, NUL-ended */
unsigned html_text(const unsigned char *s, unsigned n, char *out, unsigned cap);

/* n bytes as lowercase hex into out (2n + 1 bytes); back again: the bytes, 0 when s isn't an even
 * run of hex digits or holds more than cap */
void to_hex(const unsigned char *s, unsigned n, char *out);
unsigned from_hex(const char *s, unsigned char *out, unsigned cap);

#endif
