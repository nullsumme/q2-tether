/* The QR code page (qrcode_page): a key=value state file's qr (qrsize rows of hex, the leftmost
 * module the high bit), drawn on a white plate, beside its address (addr), PIN (pin) and note,
 * read again every second. Without an address (no Wi-Fi) or a file (not running), it says so, in
 * the file's own say and sub lines when it has them. A six- or eight-digit PIN shows in two halves.
 * Wi-Fi setup's hotspot (hotspot_ui.c) shows its join code here, with its own captions for the
 * address and PIN and a call when the page closes. */
#include "stock/demo/offsets.inc"
#include "common/peq.h"
#include "stock.h"

#define QR_PX 186       /* the code's white plate: 5 px modules up to a 33-module code */
#define QR_COL 214      /* the text beside it */
#define QR_LIGHT_PX 166 /* Classic's plate: 5 px modules up to 29, 4 up to 37 */
#define QR_RAW 1536     /* the state file as far as it is read */

#define QR_HEX 640
static struct {
    widget_t *page, *qr, *col, *msg, *addr, *pin, *note, *say, *sub;
    unsigned timer, leave, seen; /* seen: the state file as last read, hashed */
    const char *state;
    int size;
    char *hex;  /* the code's rows, QR_HEX bytes calloc'd with the page */
    void *pinl; /* the PIN's caption, hidden with no PIN: a sign-in approved elsewhere has none */
    void (*done)(void); /* told when the page closes */
} qp __attribute__((section(".scratch")));

static void set(widget_t *w, const char *s) {
    if (tk_strcmp(widget_get_prop_str(w, "text", ""), s)) widget_set_text_utf8(w, s);
}

/* Classic's QR page: its layout, and a label in the info role's face for the text it holds now,
 * at the label's own size.
 * ponytail: a font-only theme_font role would save the size rewrite. */
static int qr_light(void) { return classic_pages(); }
static widget_t *qr_face(widget_t *l, int px) {
    if (qr_light()) {
        theme_font(l, ROLE_INFO, FONT_ROW);
        widget_set_prop_int(l, "style:normal:font_size", px);
    }
    return l;
}

static void qr_refresh(void) {
    char raw[QR_RAW], addr[64], pin[16], note[128], spaced[16], say[96], sub[96];
    int n = (int)state_read(qp.state, raw, sizeof raw);
    unsigned h = hash_bytes(FNV_SEED, (const unsigned char *)raw, (unsigned)n + 1);
    if (h == qp.seen) return;
    qp.seen = h;
    field(raw, "addr", addr, sizeof addr);
    field(raw, "pin", pin, sizeof pin);
    field(raw, "note", note, sizeof note);
    field(raw, "say", say, sizeof say);
    field(raw, "sub", sub, sizeof sub);
    field(raw, "qr", qp.hex, QR_HEX);
    qp.size = (int)number(raw, "qrsize");
    int w = (qp.size + 3) / 4,
        code = addr[0] && qp.size >= 21 && qp.size <= 177 && (int)strlen(qp.hex) == w * qp.size;
    widget_set_visible(qp.qr, code, 0);
    widget_set_visible(qp.col, code, 0);
    widget_set_visible(qp.msg, !code, 0);
    if (!code) {
        set(qp.say, say[0]    ? say
                    : !n      ? tr("Not running")
                    : addr[0] ? tr("No code yet")
                              : tr("Connect the Q2 to Wi-Fi"));
        set(qp.sub, sub[0]    ? sub
                    : !n      ? tr("Open it again")
                    : addr[0] ? tr("Wait a moment")
                              : tr("Then come back here"));
        return;
    }
    unsigned half = strlen(pin) == 6 || strlen(pin) == 8 ? (unsigned)strlen(pin) / 2 : 0;
    if (half) /* 548 001, 2231 6561 */
        tk_snprintf(spaced, sizeof spaced, "%.*s %s", (int)half, pin, pin + half);
    widget_set_prop_int(qp.addr, "style:normal:font_size",
                        qr_light()          ? 19
                        : strlen(addr) > 17 ? 14
                                            : 16); /* 192.168.100.200:8080 */
    set(qp.addr, addr);
    set(qp.pin, half ? spaced : pin);
    widget_set_visible(qp.pinl, pin[0] != 0, 0);
    set(qp.note, note);
    qr_face(qp.note, qr_light() ? 16 : 14);
    widget_invalidate_force(qp.qr, 0);
}

static int qr_tick(const void *unused) {
    if (g_backlight_status) qr_refresh();
    return 8; /* RET_REPEAT */
}

static int qr_leave(const void *unused) {
    qp.leave = 0;
    navigator_back();
    return 0;
}

static int qr_keyup(void *ctx, event_t *event) { return return_key(event, &qp.leave, qr_leave); }

static int qr_closed(void *ctx, event_t *event) {
    void (*done)(void) = qp.done;
    stop_timer(&qp.timer);
    stop_timer(&qp.leave);
    free(qp.hex);
    memset(&qp, 0, sizeof qp);
    if (done) done();
    return 0;
}

static widget_t *qr_label(widget_t *parent, int x, int y, int w, int h, const char *style, int px,
                          unsigned color) {
    return qr_face(label(parent, x, y, w, h, style, px, color), px);
}

/* via and pin: the captions of the address and the PIN ("or open", "PIN" for an app) */
void qr_open(const char *state, const char *title, const char *via, const char *pin,
             void (*done)(void)) {
    if (qp.page || !(qp.hex = calloc(QR_HEX, 1))) return;
    if (!(qp.page = page_open("qrcode_page", qr_closed, qr_keyup))) {
        free(qp.hex), qp.hex = 0;
        return;
    }
    widget_factory_t *f = widget_factory();
    widget_t *page = qp.page;
    int h = widget_get_prop_int(page, "h", client_h()), cl = qr_light();
    /* the two text lines, or open, the address, PIN, its value, the note: y, height, px */
    static const short rows[2][7][3] = {
        { { 2, 22, 18 },
          { 24, 22, 18 },
          { 60, 18, 14 },
          { 78, 22, 16 },
          { 112, 18, 14 },
          { 130, 28, 24 },
          { 172, 20, 14 } },
        { { 17, 23, 19 },
          { 38, 23, 19 },
          { 71, 20, 16 },
          { 88, 23, 19 },
          { 119, 20, 16 },
          { 133, 28, 24 },
          { 213, 20, 16 } },
    };
    const short (*r)[3] = rows[cl];
    /* Classic's column has the page, as its note runs under the plate; its name is the bar's
     */
    int x = cl ? 200 : 0, w = cl ? 163 : 375 - QR_COL - 12, short_w = cl ? 163 : 140;
    qp.state = state;
    qp.done = done;
    widget_t *name = qr_label(page, 16, 12, 240, 16, "s_scrlabel_white20l", 16, SPOT_GREY);
    widget_set_text_utf8(name, title);
    qr_face(name, 16);
    if (cl) {
        widget_set_name(name, PAGE_TITLE);
        widget_set_visible(name, 0, 0);
    }
    qp.qr = cl ? widget_factory_create_widget(f, "view", page, 22, 18, QR_LIGHT_PX, QR_LIGHT_PX)
               : widget_factory_create_widget(f, "view", page, 16, 40, QR_PX, QR_PX);
    qp.col = cl ? widget_factory_create_widget(f, "view", page, 0, 0, 375, h)
                : widget_factory_create_widget(f, "view", page, QR_COL, 40, w, QR_PX);
    widget_set_text_utf8(
        qr_label(qp.col, x, r[0][0], short_w, r[0][1], "s_scrlabel_white20l", r[0][2], 0xffffffffu),
        cl ? tr("Scan with your phone's") : tr("Scan with your"));
    widget_set_text_utf8(
        qr_label(qp.col, x, r[1][0], short_w, r[1][1], "s_scrlabel_white20l", r[1][2], 0xffffffffu),
        cl ? tr("camera") : tr("phone's camera"));
    widget_set_text_utf8(
        qr_label(qp.col, x, r[2][0], short_w, r[2][1], "s_scrlabel_white20l", r[2][2], SPOT_GREY),
        via);
    qp.addr = qr_label(qp.col, x, r[3][0], w, r[3][1], "s_scrlabel_white20l", r[3][2], 0xffffffffu);
    qp.pinl =
        qr_label(qp.col, x, r[4][0], short_w, r[4][1], "s_scrlabel_white20l", r[4][2], SPOT_GREY);
    widget_set_text_utf8(qp.pinl, pin);
    qp.pin =
        qr_label(qp.col, x, r[5][0], short_w, r[5][1], "s_scrlabel_white20l", r[5][2], 0xffffffffu);
    qp.note = qr_label(qp.col, cl ? 24 : 0, r[6][0], cl ? 330 : w, r[6][1], "s_scrlabel_white20l",
                       r[6][2], SPOT_GREY);
    widget_t *scroll[] = { qp.addr, qp.note };
    for (unsigned i = 0; i < 2; ++i)
        hscroll_label_set_only_focus(scroll[i], 0), hscroll_label_set_ellipses(scroll[i], 0);
    qp.msg = widget_factory_create_widget(f, "view", page, 0, 0, 375, h);
    qp.say = qr_label(qp.msg, CF_EDGE, 100, 375 - 2 * CF_EDGE, 30, "s_scrlabel_white20c", 20,
                      0xffffffffu);
    qp.sub =
        qr_label(qp.msg, CF_EDGE, 134, 375 - 2 * CF_EDGE, 24, "s_scrlabel_white20c", 16, SPOT_GREY);
    qp.seen = 0; /* nothing read yet: no read hashes to 0 but by chance, and then only once */
    qr_refresh();
    qp.timer = timer_add(qr_tick, 0, 1000);
}

/* ringnav_paint, every widget after stock painted it: the code, dark modules on the white plate, a
 * row's run of them one rectangle, inside a quiet zone of two modules. */
void qr_paint(widget_t *w, canvas_t *canvas) {
    if (!qp.page || w != qp.qr || !P(canvas, CANVAS_LCD) || qp.size < 21) return;
    unsigned fill = (unsigned)I(P(canvas, CANVAS_LCD), LCD_FILL_COLOR);
    int side = qr_light() ? QR_LIGHT_PX : QR_PX;
    int n = qp.size, m = side / (n + 4), o = (side - m * n) / 2, digits = (n + 3) / 4;
    unsigned raw = ui_ink_raw(qr_light()); /* Classic's code reads dark on white in either half */
    if (qr_light()) fill_box(canvas, &(rect_t){ -1, -1, side + 2, side + 2 }, 0x22000000u, 9);
    fill_box(canvas, &(rect_t){ 0, 0, side, side }, 0xffffffffu, qr_light() ? 8 : 10);
    canvas_set_fill_color(canvas, rgba(0x000000, 255));
    for (int y = 0; y < n; ++y)
        for (int x = 0; x < n;) {
            int run = 0;
            for (; x + run < n; ++run) {
                int d = hex(qp.hex[y * digits + (x + run) / 4]);
                if (d < 0 || !(d >> (3 - (x + run) % 4) & 1)) break;
            }
            if (run) canvas_fill_rect(canvas, o + x * m, o + y * m, run * m, m);
            x += run ? run : 1;
        }
    ui_ink_raw(raw);
    stock_canvas_set_fill_color(canvas, fill);
}
