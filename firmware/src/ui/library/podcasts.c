/* Podcasts under list.podcasts.pages (media_click; without it, stock's folder browser): the card's
 * Podcasts folder as a page of shows and a page of a show's episodes. A show is a folder in it
 * holding songs, its cover the folder's image (cover.jpg, folder.jpg, cover.png, folder.png) or
 * else its newest episode's embedded art, read once a boot into /tmp; its episodes the folder's
 * songs, newest first: by the number their file names lead with, then by date. A show is named by
 * its newest episode's album tag (the desktop's tags carry the feed's title, which a folder's name
 * can't when it has a "?" or ":"), else by its folder. A show's page is
 * headed by the album page's card (album_page.c): the cover, the show's name, its episodes' artist
 * and "3 episodes · 2 h 10 min". An episode's row is its title (the library's tag, else the file's
 * name less its number) over "#12 · 42 min"; one with a saved place (Resume) leads with an accent
 * ring, says "18 min left" and has a progress line at its foot. Its length is the duration cache's
 * (Scan Song Durations). The firmware keeps no played or new state: a finished episode forgets its
 * place, as one never played has none, so the pages have no NEW or PLAYED tags and no filled dot.
 * Centre plays the show's episodes from the row's, oldest first as stock's folder play does, each
 * resuming where it stopped. */
#include "ui/core/navigation.h"

#define SHOWS_PAGE "podcasts_page"
#define SHOW_PAGE "podshow_page"
#define ROW_H 56             /* a show's and an episode's row */
#define ROW_IN 10            /* the row's box, px in from the screen's sides */
#define LEAD_X (ROW_IN + 10) /* the lead: the box's 10 px padding in */
#define ART 40               /* a show's cover, rounded ART_R */
#define ART_R 5
#define GAP 12                      /* between a row's lead, text and tail */
#define SHOW_X (LEAD_X + ART + GAP) /* 72: a show's text */
#define SHOW_END 332                /* ... to GAP before the chevron */
#define DOT 8                       /* an episode's dot, in a column DOT_COL wide */
#define DOT_COL 12
#define EP_X (LEAD_X + DOT_COL + GAP) /* 44: an episode's text */
#define TAIL_END (375 - ROW_IN - 14)  /* 351: the box's 14 px padding in */
#define TITLE_Y 6                     /* the title's 24 px box, the second line's 20 px one */
#define META_Y 30
#define BAR_X (ROW_IN + 32) /* an episode's progress line, 2 px, BAR_FOOT over the box's foot */
#define BAR_FOOT 5
#define SHOWS_MAX 256    /* ponytail: the first 256 folders by the card's order */
#define EPISODES_MAX 500 /* ponytail: ringnav navigates at most MAX_ENTRIES rows */
#define COVER_PX 144     /* an embedded cover, read at twice the card's */

/* final: a missing cover's tile, the progress line's track */
static const unsigned pod_none = 0x1d1d20, pod_s3 = 0x36363b;

typedef struct {
    char *name, *newest; /* the folder's name; its newest episode's path, for its art */
    char *title;         /* its newest episode's album, 0 none: show_name's first choice */
    int n;               /* its episodes */
    void *tile;          /* its cover, ART square, made at its first paint */
    int tried;
} show_t;

static struct {
    widget_t *shows, *show;           /* the two pages, 0 while closed */
    widget_t *shows_view, *show_view; /* their lists */
    show_t *list;
    unsigned n;
    char root[32], dir[512]; /* the Podcasts folder; the open show's */
    void *eps;               /* the open show's episodes, newest first (a song deque) */
    int *no;                 /* their numbers, -1 none */
    void *tile;              /* its cover, HEAD_COVER square */
    int tried, total;        /* total: its episodes' seconds, -1 when one has no length */
    unsigned cur;            /* its show's index */
    char by[128];            /* its episodes' artist */
    unsigned timer;
} pod;

/* A file name's leading date, as the desktop names an episode without a number ("2026-11-24
 * Title.mp3": 20261124), 0 none */
static int lead_date(const char *name) {
    static const char form[] = "dddd-dd-dd";
    int d = 0;
    for (int k = 0; form[k]; ++k) {
        if (!name || (form[k] == 'd' ? name[k] < '0' || name[k] > '9' : name[k] != '-')) return 0;
        if (form[k] == 'd') d = d * 10 + name[k] - '0';
    }
    return name[10] == ' ' || name[10] == '.' || name[10] == '_' ? d : 0;
}

/* A file name's leading number ("012 Title.mp3": 12), -1 none (a leading date is none) */
static int lead_number(const char *name) {
    int n = -1;
    if (lead_date(name)) return -1;
    for (int k = 0; name && name[k] >= '0' && name[k] <= '9' && k < 7; ++k)
        n = (n < 0 ? 0 : n * 10) + name[k] - '0';
    return n;
}

/* A show's name: its newest episode's album, else its folder's */
static const char *show_name(const show_t *s) { return s->title ? s->title : s->name; }

/* An episode's title: its tag, else its file's name less a leading number, the separators after it
 * and the extension */
static void episode_title(void *r, char *to, unsigned size) {
    const char *t = P(r, REC_TITLE), *f = P(r, REC_NAME);
    if (t && *t && tk_strcmp(t, "(null)")) {
        tk_snprintf(to, size, "%s", t);
        return;
    }
    const char *s = f && lead_date(f) ? f + 10 : f ? f : "";
    while (*s >= '0' && *s <= '9') ++s;
    while (*s == ' ' || *s == '.' || *s == '-' || *s == '_') ++s;
    tk_snprintf(to, size, "%s", *s ? s : f ? f : "");
    char *dot = strrchr(to, '.');
    if (dot && dot != to) *dot = 0;
}

/* "42 min", "2 h 10 min" */
static void minutes_text(char *to, unsigned size, int sec) {
    int min = sec < 90 ? 1 : (sec + 30) / 60;
    if (min < 60)
        tk_snprintf(to, size, tr("%d min"), min);
    else
        tk_snprintf(to, size, tr("%d h %d min"), min / 60, min % 60);
}

/* r's length in seconds from the duration cache, with Scan Song Durations on; 0 unknown */
static int episode_length(void *r) {
    char len[24];
    return *duration_text(len, sizeof len, r) ? duration_seconds(r) : 0;
}

/* The second line of episode i: "#12 · 42 min" (a dated one's "24 Nov 2026 · 42 min"), or the time
 * left once it has a place */
static void episode_line(unsigned i, char *to, unsigned size) {
    static const char *const months[] = { N_("Jan"), N_("Feb"), N_("Mar"), N_("Apr"),
                                          N_("May"), N_("Jun"), N_("Jul"), N_("Aug"),
                                          N_("Sep"), N_("Oct"), N_("Nov"), N_("Dec") };
    void *r = deque_at(pod.eps, i);
    int no = pod.no[i], len = episode_length(r), at = resume_place(P(r, REC_PATH));
    char t[48] = "", m[32];
    int date = lead_date(P(r, REC_NAME)), month = date / 100 % 100;
    if (len > 0 && at > 0 && at < len) {
        minutes_text(m, sizeof m, len - at);
        tk_snprintf(t, sizeof t, tr("%s left"), m);
    } else if (len > 0)
        minutes_text(t, sizeof t, len);
    if (no >= 0)
        tk_snprintf(to, size, *t ? "#%d \xc2\xb7 %s" : "#%d", no, t);
    else if (date && month >= 1 && month <= 12)
        tk_snprintf(to, size, *t ? "%d %s %d \xc2\xb7 %s" : "%d %s %d", date % 100,
                    tr(months[month - 1]), date / 10000, t);
    else
        tk_snprintf(to, size, "%s", t);
}

/* A page of ours: a black window, headed by list_head (the page's title, its back mark, the
 * position), its list under the header; the list's scroll view. */
static widget_t *pod_page(widget_t *page, const char *caption, int content) {
    int head = geom_val(V_HEAD), h = client_h() - head;
    widget_set_prop_int(page, LIST_HEAD_PAGE, 1);
    widget_t *title = text(page, 0, 0, 0, 0);
    widget_set_name(title, PAGE_TITLE);
    widget_set_text_utf8(title, caption);
    widget_set_visible(title, 0, 0);
    widget_t *lv = list_view_create(page, 0, head, 375, h);
    widget_set_prop_int(lv, "style:normal:bg_color", (int)0xff000000u);
    widget_set_prop_int(lv, "style:normal:border_color", 0);
    widget_t *view = scroll_view_create(lv, 0, 0, 375, h);
    widget_set_prop_int(view, "yslidable", 1);
    widget_set_prop_int(view, "xslidable", 0);
    widget_set_prop_int(view, "virtual_h", content);
    return view;
}

/* A row at y: its title and second line (empty: the title alone, in the middle), from x to end */
static widget_t *pod_row(widget_t *view, int y, int x, int end, const char *title, const char *line,
                         int (*click)(void *, event_t *), long ctx) {
    widget_t *item = list_item_create(view, 0, y, 375, ROW_H);
    widget_use_style(item, "s_listitem_black");
    widget_t *label = text(item, x, *line ? TITLE_Y : 0, end - x, *line ? 24 : ROW_H);
    widget_use_style(label, "s_scrlabel_white20l");
    widget_set_text_utf8(label, title);
    theme_font(label, ROLE_TALL, FONT_ROW);
    label = text(item, x, META_Y, end - x, 20);
    widget_use_style(label, "s_scrlabel_white20l");
    widget_set_prop_int(label, "style:normal:text_color", (int)SPOT_GREY);
    widget_set_text_utf8(label, line);
    theme_font(label, ROLE_META, FONT_ROW);
    if (!*line) widget_set_visible(label, 0, 0);
    if (click) widget_on(item, EVT_CLICK, click, (void *)ctx);
    return item;
}

/* dir's cover as a file:// url in url: its folder image, else track's embedded art, read once a
 * boot into /tmp (an empty file there: none); 0 when it has none. */
static int show_cover(const char *dir, const char *track, char *url, unsigned size) {
    static const char *const names[] = { "cover.jpg", "folder.jpg", "cover.png", "folder.png" };
    for (unsigned i = 0; i < sizeof names / sizeof *names; ++i)
        if (tk_snprintf(url, size, "file://%s/%s", dir, names[i]) < (int)size &&
            !access(url + 7, 4))
            return 1;
    tk_snprintf(url, size, "file:///tmp/q2pod-show-%08x.jpg",
                fnv(FNV_SEED, (const unsigned char *)dir));
    if (!access(url + 7, 0)) return file_size(url + 7) > 0;
    /* its own lock alone (ringnav_album_cover): one picture's read on the UI thread, once a boot */
    if (track && toolsGetAlbumCover(track, url + 7, COVER_PX, COVER_PX) == 1) return 1;
    void *f = fopen(url + 7, "wb");
    if (f) fclose(f);
    return 0;
}

/* A cover, side px at x, y, or a missing one's tile with the podcast mark */
static void cover_paint(canvas_t *canvas, void *tile, int x, int y, int side, int R) {
    if (tile) {
        int src[4] = { 0, 0, side, side }, dst[4] = { x, y, side, side };
        canvas_draw_image(canvas, tile, src, dst);
        return;
    }
    rect_t r = { x, y, side, side };
    round_fill(canvas, &r, pod_none, R);
    cover_icon(canvas, "podcasts", x + side / 2, y + side / 2, side / 2);
}

/***************************************************************************************************
 * A show's episodes
 **************************************************************************************************/

typedef struct {
    void *r;
    int no, date;
    long mtime;
} ep_t;
/* Newest first: the higher number, a numbered one before one without, then the later date its name
 * leads with, then the newer file */
static int ep_newer(const void *a, const void *b) {
    const ep_t *x = a, *y = b;
    if (x->no != y->no) return y->no > x->no ? 1 : -1;
    if (x->date != y->date) return y->date > x->date ? 1 : -1;
    return (y->mtime > x->mtime) - (y->mtime < x->mtime);
}

/* dir's episodes, newest first, into pod.eps and pod.no: the library's record of each (its tags),
 * else the folder's; the show's artist and total seconds. 0 without memory. */
static int episodes_read(const char *dir) {
    int count = 0;
    void *rows = staged(directory, (void *)dir, &count);
    unsigned size = deque_size(rows), n = 0, info[36];
    ep_t *v = calloc(size + 1, sizeof *v);
    const char **paths = calloc(size + 1, sizeof *paths);
    for (unsigned i = 0; v && paths && i < size && n < EPISODES_MAX; ++i) {
        void *r = deque_at(rows, i);
        if (I(r, REC_TYPE) != 8 || !P(r, REC_PATH)) continue;
        v[n] = (ep_t){ r, lead_number(P(r, REC_NAME)), lead_date(P(r, REC_NAME)),
                       __xstat(3, P(r, REC_PATH), info) ? 0 : (long)info[16] };
        paths[n++] = P(r, REC_PATH);
    }
    void *tagged = n ? songs_by_path(paths, n) : 0;
    unsigned tn = tagged ? deque_size(tagged) : 0;
    for (unsigned i = 0; i < n; ++i) /* the library's record, where it has one */
        for (unsigned j = 0; j < tn; ++j)
            if (!tk_strcmp(P(deque_at(tagged, j), REC_PATH), paths[i])) {
                v[i].r = deque_at(tagged, j);
                break;
            }
    if (n) qsort(v, n, sizeof *v, ep_newer);
    pod.eps = song_list();
    pod.no = calloc(n + 1, sizeof *pod.no);
    pod.by[0] = 0;
    pod.total = 0;
    for (unsigned i = 0; pod.no && i < n; ++i) {
        _deque_push_back(pod.eps, v[i].r);
        pod.no[i] = v[i].no;
        const char *by = P(v[i].r, REC_ARTIST);
        if (!pod.by[0] && by && *by && tk_strcmp(by, "(null)"))
            tk_snprintf(pod.by, sizeof pod.by, "%s", by);
        int len = episode_length(v[i].r);
        pod.total = pod.total < 0 || len <= 0 ? -1 : pod.total + len;
    }
    if (tagged) deque_destroy(tagged);
    deque_destroy(rows);
    free(v), free(paths);
    return pod.no != 0;
}

/* Episode i's row: the show's episodes play from it, oldest first (stock's folder order), the
 * queue copied as the player opens */
static int episode_play(void *ctx, event_t *event) {
    unsigned i = (unsigned)(long)ctx, n = pod.eps ? deque_size(pod.eps) : 0;
    if (i >= n || access(P(deque_at(pod.eps, i), REC_PATH), 0)) {
        toast(tr("It isn't on the card any more"));
        return 0;
    }
    void *q = song_list();
    for (unsigned j = n; j-- > 0;) _deque_push_back(q, deque_at(pod.eps, j));
    play_folder(q, (int)(n - 1 - i), 0xf001);
    deque_destroy(q);
    return 0;
}

static int show_closed(void *ctx, event_t *event) {
    pod.show = pod.show_view = 0;
    if (pod.eps) deque_destroy(pod.eps);
    if (pod.tile) bitmap_destroy(pod.tile);
    free(pod.no);
    pod.eps = pod.tile = 0, pod.no = 0, pod.tried = 0;
    stop_timer(&pod.timer);
    return 0;
}

/* Show s's page */
static int show_open(void *ctx, event_t *event) {
    unsigned at = (unsigned)(long)ctx;
    if (pod.show || at >= pod.n ||
        tk_snprintf(pod.dir, sizeof pod.dir, "%s/%s", pod.root, pod.list[at].name) >=
            (int)sizeof pod.dir)
        return 0;
    show_t *s = pod.list + (pod.cur = at);
    if (!(pod.show = page_open(SHOW_PAGE, show_closed, page_keyup))) return 0;
    if (!episodes_read(pod.dir)) {
        navigator_back();
        return 0;
    }
    unsigned n = deque_size(pod.eps);
    widget_t *view = pod.show_view = pod_page(pod.show, show_name(s), HEAD_CARD_H + (int)n * ROW_H);
    widget_t *card = list_item_create(view, 0, 0, 375, HEAD_CARD_H); /* no click: not a row */
    widget_use_style(card, "s_listitem_black");
    char title[256], line[64];
    for (unsigned i = 0; i < n; ++i) {
        episode_title(deque_at(pod.eps, i), title, sizeof title);
        episode_line(i, line, sizeof line);
        pod_row(view, HEAD_CARD_H + (int)i * ROW_H, EP_X, TAIL_END, title, line, episode_play,
                (long)i);
    }
    return 0;
}

/* Page's list, its rows' second lines read again (a place saved since), drawn again from a timer:
 * mid-paint an invalidate is lost */
static int pod_due(const void *info) {
    pod.timer = 0;
    if (pod.show_view) widget_invalidate_force(pod.show_view, (void *)0);
    return 0;
}

/* The started mark: a DOT px ring RING_W wide in rgb at x, y, its edges' coverage its alpha, so it
 * lies on the row and on the selection alike; made once a colour. */
#define RING_W 1.6f
static void ring_paint(canvas_t *canvas, int x, int y, unsigned rgb) {
    static void *ring;
    static unsigned made;
    if (!ring) ring = bitmap_create_ex(DOT, DOT, DOT * 4, 1);
    unsigned *d =
        ring && made != (rgb | 0xff000000u) ? (unsigned *)bitmap_lock_buffer_for_write(ring) : 0;
    if (d) {
        int pitch = (int)(bitmap_get_line_length(ring) / 4);
        float R = DOT / 2.f, r = R - RING_W;
        for (int j = 0; j < DOT; ++j)
            for (int i = 0; i < DOT; ++i) {
                unsigned in = 0; /* of 16, sampled 4 x 4 */
                for (int b = 0; b < 4; ++b)
                    for (int a = 0; a < 4; ++a) {
                        float dx = i + (a + .5f) / 4 - R, dy = j + (b + .5f) / 4 - R,
                              e = dx * dx + dy * dy;
                        in += e <= R * R && e >= r * r;
                    }
                d[j * pitch + i] = (in < 16 ? in * 16 : 255u) << 24 | (RGBA(rgb) & 0xffffffu);
            }
        bitmap_unlock_buffer(ring);
        made = rgb | 0xff000000u;
    }
    int src[4] = { 0, 0, DOT, DOT }, dst[4] = { x, y, DOT, DOT };
    if (ring && made == (rgb | 0xff000000u)) canvas_draw_image(canvas, ring, src, dst);
}

/* Episode i's row: the ring of one started, its progress line, its second line kept true */
static void episode_paint(widget_t *row, unsigned i, canvas_t *canvas) {
    if (!pod.eps || i >= deque_size(pod.eps)) return;
    void *r = deque_at(pod.eps, i);
    int h = I(row, W_H), len = episode_length(r), at = resume_place(P(r, REC_PATH));
    unsigned ac = accent_tone(TONE_RED);
    char line[64];
    episode_line(i, line, sizeof line);
    widget_t *label = widget_count_children(row) > 1 ? widget_get_child(row, 1) : 0;
    if (label && widget_get_visible(label) && *line && text_differs(label, line)) {
        widget_set_text_utf8(label, line);
        if (!pod.timer) pod.timer = timer_add(pod_due, (void *)0, 0);
    }
    if (at <= 0) return;
    ring_paint(canvas, LEAD_X + (DOT_COL - DOT) / 2, (h - DOT) / 2, ac);
    if (len <= 0) return;
    int y = h - 2 - BAR_FOOT - 2, w = TAIL_END - BAR_X, part = at >= len ? w : w * at / len;
    rect_t track = { BAR_X, y, w, 2 }, fill = { BAR_X, y, part, 2 };
    round_fill(canvas, &track, pod_s3, 1);
    if (part > 0) round_fill(canvas, &fill, ac, 1);
}

/* The show's card, from its own ground */
static void card_paint(canvas_t *canvas) {
    show_t *s = pod.cur < pod.n ? pod.list + pod.cur : 0;
    if (!s || !pod.eps) return;
    if (!pod.tried) {
        char url[600];
        pod.tried = 1;
        pod.tile = show_cover(pod.dir, s->newest, url, sizeof url)
                       ? cover_tile(url, HEAD_COVER, HEAD_COVER_R)
                       : 0;
    }
    cover_paint(canvas, pod.tile, HEAD_COVER_X, (HEAD_CARD_H - HEAD_COVER) / 2, HEAD_COVER,
                HEAD_COVER_R);
    unsigned n = deque_size(pod.eps);
    char meta[96], mins[32] = "";
    int k = tk_snprintf(meta, sizeof meta, n == 1 ? tr("%u episode") : tr("%u episodes"), n);
    if (pod.total > 0 && k >= 0 && (unsigned)k < sizeof meta) {
        minutes_text(mins, sizeof mins, pod.total);
        tk_snprintf(meta + k, sizeof meta - (unsigned)k, " \xc2\xb7 %s", mins);
    }
    head_card_text(canvas, 0, show_name(s), pod.by[0] ? pod.by : (const char *)0, meta);
}

/***************************************************************************************************
 * The shows
 **************************************************************************************************/

static int show_name_cmp(const void *a, const void *b) {
    return strcasecmp(show_name(a), show_name(b));
}

/* Each show's title: its newest episode's album, where the library has one */
static void shows_titled(void) {
    const char **paths = pod.n ? calloc(pod.n, sizeof *paths) : 0;
    unsigned k = 0;
    for (unsigned i = 0; paths && i < pod.n; ++i)
        if (pod.list[i].newest) paths[k++] = pod.list[i].newest;
    void *tagged = k ? songs_by_path(paths, k) : 0;
    for (unsigned j = 0, tn = tagged ? deque_size(tagged) : 0; j < tn; ++j) {
        void *r = deque_at(tagged, j);
        const char *album = P(r, REC_ALBUM), *path = P(r, REC_PATH);
        if (!album || !*album || !tk_strcmp(album, "(null)") || !path) continue;
        for (unsigned i = 0; i < pod.n; ++i)
            if (!pod.list[i].title && pod.list[i].newest && !tk_strcmp(path, pod.list[i].newest)) {
                pod.list[i].title = strdup(album);
                break;
            }
    }
    if (tagged) deque_destroy(tagged);
    free(paths);
}

/* root's shows: its folders holding songs, by name, each with its count and newest episode */
static void shows_read(const char *root) {
    void *dir = opendir(root);
    pod.list = calloc(SHOWS_MAX, sizeof *pod.list);
    pod.n = 0;
    for (struct dirent *e; dir && pod.list && pod.n < SHOWS_MAX && (e = readdir(dir));) {
        char path[512];
        if ((e->d_type != 4 && e->d_type) || e->d_name[0] == '.' ||
            tk_snprintf(path, sizeof path, "%s/%s", root, e->d_name) >= (int)sizeof path)
            continue;
        int count = 0, best = -2, best_date = -1;
        long newest = 0;
        void *rows = staged(directory, (void *)path, &count);
        show_t s = { 0 };
        unsigned info[36];
        for (unsigned i = 0, size = deque_size(rows); i < size; ++i) {
            void *r = deque_at(rows, i);
            if (I(r, REC_TYPE) != 8 || !P(r, REC_PATH)) continue;
            ++s.n;
            int no = lead_number(P(r, REC_NAME)), date = lead_date(P(r, REC_NAME));
            long t = __xstat(3, P(r, REC_PATH), info) ? 0 : (long)info[16];
            if (no > best ||
                (no == best && (date > best_date || (date == best_date && t > newest)))) {
                best = no, best_date = date, newest = t;
                free(s.newest);
                s.newest = strdup(P(r, REC_PATH));
            }
        }
        deque_destroy(rows);
        if (s.n && (s.name = strdup(e->d_name)))
            pod.list[pod.n++] = s;
        else
            free(s.newest);
    }
    if (dir) closedir(dir);
    shows_titled();
    if (pod.n) qsort(pod.list, pod.n, sizeof *pod.list, show_name_cmp);
}

static int shows_closed(void *ctx, event_t *event) {
    for (unsigned i = 0; pod.list && i < pod.n; ++i) {
        free(pod.list[i].name), free(pod.list[i].newest), free(pod.list[i].title);
        if (pod.list[i].tile) bitmap_destroy(pod.list[i].tile);
    }
    free(pod.list);
    pod.list = 0, pod.n = 0;
    pod.shows = pod.shows_view = 0;
    return 0;
}

/* media_click's Podcasts under list.podcasts.pages: root's shows */
void podcasts_open(const char *root) {
    if (pod.shows || !(pod.shows = page_open(SHOWS_PAGE, shows_closed, page_keyup))) return;
    tk_snprintf(pod.root, sizeof pod.root, "%s", root);
    shows_read(root);
    widget_t *view = pod.shows_view = pod_page(pod.shows, tr("Podcasts"), (int)pod.n * ROW_H);
    char line[32];
    for (unsigned i = 0; i < pod.n; ++i) {
        tk_snprintf(line, sizeof line, pod.list[i].n == 1 ? tr("%u episode") : tr("%u episodes"),
                    pod.list[i].n);
        widget_t *item = pod_row(view, (int)i * ROW_H, SHOW_X, SHOW_END, show_name(pod.list + i),
                                 line, show_open, (long)i);
        widget_t *into = image_create(item, 375 - FLAT_CHEVRON_END - 25, 0, 50, ROW_H);
        image_base_set_image(into, "list_into");
    }
    if (!pod.n) {
        widget_t *none = text(pod.shows, 0, geom_val(V_HEAD) + ROW_H, 375, ROW_H);
        widget_set_prop_int(none, "style:normal:text_color", (int)SPOT_GREY);
        widget_set_text_utf8(none, tr("No podcasts"));
        theme_font(none, ROLE_TITLE, FONT_ROW);
    }
}

/* Show i's row: its cover */
static void show_paint(unsigned i, canvas_t *canvas, int h) {
    show_t *s = i < pod.n ? pod.list + i : 0;
    if (!s) return;
    if (!s->tried) {
        char dir[512], url[600];
        s->tried = 1;
        if (tk_snprintf(dir, sizeof dir, "%s/%s", pod.root, s->name) < (int)sizeof dir &&
            show_cover(dir, s->newest, url, sizeof url))
            s->tile = cover_tile(url, ART, ART_R);
    }
    cover_paint(canvas, s->tile, LEAD_X, (h - ART) / 2, ART, ART_R);
}

/* From ringnav_paint_bg: a show's cover, the show's card and an episode's marks, each from its
 * row's ground */
void podcasts_paint(widget_t *w, canvas_t *canvas) {
    widget_t *view = w ? P(w, W_PARENT) : 0;
    if (!view || !P(canvas, CANVAS_LCD) || (view != pod.shows_view && view != pod.show_view))
        return;
    void *lcd = P(canvas, CANVAS_LCD);
    unsigned fill = (unsigned)I(lcd, LCD_FILL_COLOR), i = 0, n = widget_count_children(view);
    while (i < n && widget_get_child(view, i) != w) ++i;
    if (view == pod.shows_view)
        show_paint(i, canvas, I(w, W_H));
    else if (!i)
        card_paint(canvas);
    else
        episode_paint(w, i - 1, canvas);
    canvas_set_fill_color(canvas, fill);
}

/* queue_menu.c's hold on page: the open show's episodes, as its rows list them; else 0 */
void *podcasts_tracks(widget_t *page) { return page && page == pod.show ? pod.eps : 0; }
