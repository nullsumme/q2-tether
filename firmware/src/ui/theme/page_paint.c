/* A page's paint: album tiles, pressed rows, the bar's title, the background hook, accent colours
 * and theme images, split out of navigation.c (src/ui/core/navigation.h).
 *
 * Contents, in file order; each section starts under its banner, a box of asterisks:
 * - Album tiles and the confirm prompt
 * - Pressed rows and the bar's title
 * - Background paint hook
 * - Accent colours and theme images
 */
#include "ui/core/navigation.h"

/***************************************************************************************************
 * Album tiles and the confirm prompt
 **************************************************************************************************/

/* Both native album constructors use 110px square covers, with playing overlays either
 * beside the cover or nested inside it. Keep their local origins together when padding the tile.
 * The cover is inset, so the selection card frames it rather than hiding under it. */
static void album_children(widget_t *w, int nested) {
    int pad = TILE_INSET + TILE_CLEARANCE, size = 110 - 2 * pad;
    for (unsigned i = 0; i < widget_count_children(w); ++i) {
        widget_t *c = widget_get_child(w, i);
        int x = I(c, W_X), y = I(c, W_Y), cw = I(c, W_W), h = I(c, W_H);
        if ((cw == 110 || cw == size) && cw == h) {
            album_children(c, 1);
            x = y = nested ? 0 : pad;
            cw = h = size;
            if (!tk_strcmp(widget_get_type(c), "image") &&
                widget_get_prop_int(c, "draw_type", 0) != IMAGE_DRAW_SCALE_DOWN)
                image_set_draw_type(c, IMAGE_DRAW_SCALE_DOWN);
        } else if (!nested && !tk_strcmp(widget_get_type(c), "hscroll_label")) {
            if (x != pad) y -= TILE_INSET;
            x = pad;
            cw = size;
        } else
            continue;
        if (x != I(c, W_X) || y != I(c, W_Y) || cw != I(c, W_W) || h != I(c, W_H))
            widget_move_resize(c, x, y, cw, h);
    }
}

static void album_tile(widget_t *w) {
    if (!w || I(w, W_W) != 110 || I(w, W_H) != 160 || tk_strcmp(widget_get_type(w), "button"))
        return;
    widget_t *win = window_of(w);
    const char *name = win ? widget_get_prop_str(win, "name", "") : "";
    if (!tk_strcmp(name, "album_page") || !tk_strcmp(name, "artistinfo_page")) album_children(w, 0);
}

/* 1 if name is in names, NUL-separated and ended by an empty name. */
int named_in(const char *names, const char *name) {
    for (const char *n = names; *n;) {
        if (!tk_strcmp(name, n)) return 1;
        while (*n++) {}
    }
    return 0;
}
/* 1 if an active control's white glyph turns CONFIRM_SURFACE on tone, 0xRRGGBB: perceived
 * brightness over GLYPH_LIGHT_MAX (Graphite's silver). */
int bright_tone(unsigned tone) {
    return ((tone >> 16) * 299 + (tone >> 8 & 255) * 587 + (tone & 255) * 114) / 1000 >
           GLYPH_LIGHT_MAX;
}
/* The confirm pop-up (stock's confirminfo_dialog), before its background: its verb, then its
 * dressing (confirm_dress). */
static void confirm_prompt(widget_t *w, canvas_t *canvas) {
    int form = confirm_form(w);
    if (!form) return;
    confirm_verb(w); /* before the dressing, which measures the cells */
    confirm_dress(w, canvas, form);
}

/***************************************************************************************************
 * Pressed rows and the bar's title
 **************************************************************************************************/

/* A list row's touch target: its own (page rows), else a button over its top (the Library's,
 * Settings', the More menu's); pressed with its grey (ipod.json's pressed #333333) or none. */
static int pressed_row(widget_t *b) {
    const char *s = widget_get_prop_str(b, "style", "");
    return !tk_strcmp(widget_get_prop_str(b, "state_for_style", ""), "pressed") &&
           (!tk_strcmp(s, "s_btn_listitem") || !tk_strcmp(s, "s_btn_forwardspeed") ||
            !tk_strcmp(s, "s_listitem_black"));
}
static widget_t *touch_target(widget_t *row) {
    widget_t *b = widget_count_children(row) ? widget_get_child(row, 0) : (void *)0;
    return b && !tk_strcmp(widget_get_type(b), "button") && !I(b, W_Y) ? b : row;
}
/* A button under half its row's width is a tile (the album grid's, the playlist page's pair), as
 * paint_selection tells a tile from a row. */
int tile_in(widget_t *b, widget_t *row) { return 2 * I(b, W_W) < I(row, W_W); }
static int press_repaint(const void *info) {
    st.press_timer = 0;
    widget_t *top = window_manager_get_top_window(window_manager());
    if (top) widget_invalidate_force(top, (void *)0);
    return 0;
}

/* A touched list row's grey is the selection's shape: the inset pill. Drawn as the row's
 * background; the button's own box is skipped (1). The press invalidates the whole surface
 * (ringnav_touch), its release only the button, so the row's edges repaint once after it
 * (press_repaint). A tile's grey is its selection card, inside the tile. */
static int pressed_pill(widget_t *w, canvas_t *canvas) {
    if (!w) return 0;
    if (!is_row(w)) {
        widget_t *row = P(w, W_PARENT);
        if (!is_row(row) || !pressed_row(w)) return 0;
        if (!tile_in(w, row)) /* the row drew it: skip its button's box */
            return touch_target(row) == w && I(row, W_W) > 2 * SEL_INSET + I(row, W_H);
        rect_t card = { TILE_INSET, TILE_INSET, I(w, W_W) - 2 * TILE_INSET,
                        I(w, W_H) - 2 * TILE_INSET };
        fill_box(canvas, &card, PH_GREY, SEL_RADIUS);
        return 1;
    }
    widget_t *b = touch_target(w);
    /* childless: not a row but a page, such as Now Playing's visualizer; a tile draws its own */
    if (!pressed_row(b) || tile_in(b, w) || !widget_count_children(w) ||
        I(w, W_W) <= 2 * SEL_INSET + I(w, W_H)) {
        if (w == st.press_row) {
            st.press_row = (void *)0;
            rearm(&st.press_timer, press_repaint, 0);
        }
        return 0;
    }
    st.press_row = w;
    rect_t pill = { SEL_INSET, 0, I(w, W_W) - 2 * SEL_INSET, I(w, W_H) };
    fill_box(canvas, &pill, PH_GREY, pill_radius(b, pill.h, SEL_INSET));
    return b == w; /* a page row's own (clear) background */
}

/* A payload page's caption, 48 px or page_title's: a child of win, or the first in one of its
 * children. The one on show, else the first: a hidden caption still names the page. */
static widget_t *page_caption(widget_t *win) {
    widget_t *first = 0;
    for (unsigned i = 0, n = widget_count_children(win); i < n; ++i) {
        widget_t *c = widget_get_child(win, i);
        int shown = widget_get_visible(c);
        if (widget_count_children(c) && tk_strcmp(widget_get_type(c), "hscroll_label"))
            c = widget_get_child(c, 0);
        if (tk_strcmp(widget_get_type(c), "hscroll_label") ||
            (I(c, W_H) != 48 && tk_strcmp(widget_get_prop_str(c, "name", ""), PAGE_TITLE)))
            continue;
        if (shown) return c;
        if (!first) first = c;
    }
    return first;
}

/* The bar title for window win: Now Playing, Coverflow and EQ by name; else 0, and *label is
 * a stock page's (hidden) navbar title, else a payload page's 48 px caption row (page_title). */
const char *bar_title_of(widget_t *win, widget_t **label) {
    const char *name = widget_get_prop_str(win, "name", "");
    if (tk_str_start_with(name, "playing_page")) return tr("Now Playing");
    if (!tk_strcmp(name, "coverflow_page")) return tr("Cover Flow");
    if (!tk_strcmp(name, "equalizer_page"))
        return tr("EQ"); /* its 48 px row is the tabs' own label */
    /* no wordmark (bar_title: no clock); the lock screen's date has the bar */
    if (!tk_strcmp(name, "usbmode_page") || !tk_strcmp(name, "saverscreen_page")) return "";
    if (!tk_strcmp(name, "search_dialog")) return tr("Search"); /* stock's toolbar has no label */
    if (!tk_strcmp(name, "updatemusic_dialog"))
        return tr("Update Library"); /* the row that opens it */
    widget_t *nav = widget_lookup(win, "view_navbar", 1);
    if (nav) {
        for (int i = 0, k = widget_count_children(nav); i < k && !*label; ++i) {
            widget_t *c = widget_get_child(nav, i);
            const char *t = widget_get_type(c);
            if (!tk_strcmp(t, "hscroll_label") || !tk_strcmp(t, "label")) *label = c;
        }
    } else {
        *label = page_caption(win);
    }
    return 0;
}

/***************************************************************************************************
 * Background paint hook
 **************************************************************************************************/

/* Stock paints a widget's background before its children, so the bar sits behind the rows.
 * The selection work for the surface happens here, once per frame, instead of in the border hook;
 * a BUTTONS dialog is itself top-level. Home's art is clipped to its panel until the border hook.
 * Other top-level widgets are the status bar, which gets its solid fill, and the windows. Painting
 * the top window or the bar keeps the bar's clock, Home's art and Now Playing's labels current;
 * Home's art is also checked when Home is painted under another window. */
int ringnav_paint_bg(widget_t *w, canvas_t *canvas) {
    st.paint_w = w;
    glass_clip(w, canvas);
    quick_fill(w);
    confirm_prompt(w, canvas);
    toast_paint(w, canvas);
    album_tile(w);
    int result = 0;
    if (!pressed_pill(w, canvas)) result = stock_paint_bg_trampoline(w, canvas);
    list_head(w, canvas);
    library_count_paint(w, canvas);
    album_paint(w, canvas);
    np_column_paint(w, canvas);
    hold_sheet_row(w, canvas);
    podcasts_paint(w, canvas);
    widget_t *wm = window_manager(), *bar = *(void *const *)system_bar;
    int form = w ? confirm_form(w) : FORM_NONE;
    if (form) confirm_track_flat(w, canvas, form); /* under the selection: its ground, the track */
    np_marks(w, canvas);
    hold_paint(w, canvas, 0);
    paint_selection(w, canvas);
    if (form) confirm_labels(w, canvas);
    coverflow_home_clip(w, canvas, 1);
    if (w && w == st.bar_slot) paint_battery(w, canvas);
    if (w && w == st.bar_crown) bar_crown_paint(w, canvas);
    glass_bar(w, canvas); /* a bare crown's view: what its page has there */
    if (!w || P(w, W_PARENT) != wm) return result;
    if (w != bar) glass_bar_check();
    if (w == st.slider_win) { /* one sliding out too */
        if (st.slider_w)
            slider_paint(w, canvas);
        else
            time_paint(w, canvas);
    }
    if (P(canvas, CANVAS_LCD) && !tk_strcmp(widget_get_prop_str(w, "name", ""), "statusbar_dialog"))
        quick_page(w, canvas);
    if (w == st.msg_win || w == st.usb_win) msg_paint(w, canvas);
    if (w == bar && P(canvas, CANVAS_LCD)) {
        unsigned fill = (unsigned)I(P(canvas, CANVAS_LCD), LCD_FILL_COLOR);
        canvas_set_fill_color(canvas, RGBA(BAR_COLOR));
        canvas_fill_rect(canvas, 0, 0, I(w, W_W), I(w, W_H));
        canvas_set_fill_color(canvas, fill);
    }
    widget_t *top = window_manager_get_top_window(wm);
    /* Any painted window, not only the top one: Home slides back in from a snapshot. */
    coverflow_home_art(w == bar ? top : w);
    if (w == st.bc[2]) bc_fit(w);
    if (bar && (w == bar || w == top)) {
        if (!st.clock_timer || (g_time24h_flag != 0) != st.clock_full) { /* not mid-paint */
            st.clock_full = g_time24h_flag != 0;
            rearm(&st.clock_timer, clock_due, 0);
        }
        bar_sync(bar);
        bar_title(bar, top);
        np_sync(top);
        if (w == top) vol_paint(top, canvas);
        /* Boot may paint Home before the screen is usable, so nothing chose or drew its first
         * row. Once, when the list is first reachable, repaint it. */
        widget_t *list = st.greeted ? (void *)0 : surface((void *)0, (void *)0);
        if (list) {
            st.greeted = 1;
            widget_invalidate_force(list, (void *)0);
        }
    }
    return result;
}

/***************************************************************************************************
 * Accent colours and theme images
 **************************************************************************************************/

/* Live accent (docs/internals.md#accent). Colors are mapped as style_get_color returns them: text
 * (text_color, highlight_text_color) to the red tone, fills and borders to the light tone. The name
 * is only compared for a color that maps. */
/* Resolve ancestry during painting: rebinding a pooled row never leaves a color override behind. */
int painting_in(widget_t *row) {
    for (widget_t *w = st.paint_w; row && w; w = P(w, W_PARENT)) {
        if (w == row) return 1;
        if (w == st.sel_w) break;
    }
    return 0;
}
static int selected_ink(void) { return painting_in(st.sel_widget); }

unsigned *ringnav_style_color(unsigned *color, void *style, const char *name, unsigned fallback) {
    /* A mutable style (inline style:*) answers from its default style through style_get_color
     * again: only the outermost call maps. */
    ++st.style_depth;
    stock_color_trampoline(color, style, name, fallback);
    if (--st.style_depth) return color;
    /* Text inputs' selected text (an edit's T9 pending letter) is stock near-black on their light
     * blue selected_bg_color: it stays. */
    if (name && !tk_strcmp(name, "selected_text_color")) return color;
    const scheme_t *S = scheme();
    const theme_t *T = theme();
    if (T->sb_w && st.paint_w && name &&
        (tk_str_end_with(name, "fg_color") || tk_str_end_with(name, "bg_color")) &&
        !tk_strcmp(widget_get_type(st.paint_w), "scroll_bar_m")) {
        *color &= 0xffffff; /* paint_scrollbar draws it */
        return color;
    }
    if (st.paint_w && name && tk_str_end_with(name, "text_color")) {
        if (st.paint_w == st.bar_idle || (T->caps_home && coverflow_home_owns(st.paint_w)) ||
            value_label(st.paint_w)) {
            *color &= 0xffffff; /* paint_caps draws it, or paint_value */
            return color;
        }
        const char *label = widget_get_prop_str(st.paint_w, "name", "");
        if (!tk_strcmp(label, "label_del") || !tk_strcmp(label, "label_rename")) {
            int enabled = 1;
            for (widget_t *w = P(st.paint_w, W_PARENT); w; w = P(w, W_PARENT))
                if (!widget_get_prop_bool(w, "enable", 1)) enabled = 0;
            *color = (*color & 0xff000000u) | (enabled ? 0xffffff : 0xaaaaaa);
        }
        int selected = selected_ink();
        if (selected && st.sel_home) {
            *color = (*color & 0xff000000u) | 0xffffff;
            return color;
        }
        if (st.sel_home && st.sel_w) {
            for (widget_t *w = st.paint_w; w; w = P(w, W_PARENT))
                if (w == st.sel_w) {
                    *color = ((*color & 0xff000000u) | 0xaaaaaa);
                    return color;
                }
        }
        /* secondary text is Sudo's quieter grey */
        if (S->muted && !selected && (*color & 0xffffff) == 0xaaaaaa)
            *color = (*color & 0xff000000u) | S->muted;
    }
    unsigned c = accent_map(*color, TONE_LIGHT);
    if (c != *color && name && tk_str_end_with(name, "text_color"))
        c = accent_map(*color, TONE_RED);
    *color = c;
    return color;
}

/* Backgrounds come as gradients: the whole stock leaf (null style or vtable: none), then the stops
 * of the caller's gradient_t (nr @8, 8-byte {color, offset} stops @0xc, at most 8). style_get_color
 * asks here first for every color, text included, so its own call stays unmapped and the color
 * hook picks the tone. */
void *ringnav_style_gradient(void *style, const char *name, void *out) {
    void *vt = style ? P(style, 0) : (void *)0;
    void *(*get)(void *, const char *, void *) =
        vt ? (void *(*)(void *, const char *, void *))P(vt, 0x18) : (void *)0;
    ++st.style_depth;
    void *g = get ? get(style, name, out) : (void *)0;
    int own = --st.style_depth || __builtin_return_address(0) == (void *)STYLE_COLOR_GRADIENT_RET;
    int selected_bg = name && !tk_strcmp(name, "bg_color") && selected_ink();
    for (int i = 0; !own && g && g == out && i < I(g, 8) && i < 8; ++i)
        I(g, 0xc + 8 * i) =
            selected_bg ? 0 : (int)accent_map((unsigned)I(g, 0xc + 8 * i), TONE_LIGHT);
    return g;
}

/* 1 if name is one of the settings rows' category icons (SETTINGS_ICON_NAMES in stock.h, from
 * ipod.json): their red is a category colour, like the purple and orange ones, not an accent. */
static int settings_icon(const char *name) { return named_in(SETTINGS_ICON_NAMES, name); }

/* Decoded theme images are mapped once, before the image manager caches them. Only a plain asset
 * name is the theme's: covers by path or URL (a '/' or ':') never are.
 * The confirm pop-up's discs (CONFIRM_IMAGE*) take the dark CONFIRM_SURFACE under every accent,
 * Crimson included, so their white glyphs stay legible. The quick settings' active controls
 * (DROPDOWN_IMAGE*, not the brightness suns) take the accent's red tone like everything else red,
 * but their white glyph turns CONFIRM_SURFACE on a tone brighter than GLYPH_LIGHT_MAX (Graphite's
 * silver), so an active disc stands apart from the grey inactive ones and its glyph stays legible.
 * Any other red under white (a switch's knob, a disc's glyph, a BUTTON_IMAGE*'s label) is a surface
 * and takes the light tone, which keeps the white legible; red marks on their own keep the red
 * tone. bitmap_t: w @0, h @4, format @0xe; the 32-bit formats 1-4 hold r, g, b at these byte
 * offsets. */
/* Clamp straight alpha to the arc coverage: reusing an already rounded bitmap is harmless. */
static void round_corners(unsigned char *px, int w, int h, int stride, int alpha) {
    int r = (w < h ? w : h) * NP_ART_RADIUS / 166;
    for (int y = 0; y < r; ++y) {
        int out = arc_out(r, y);
        for (int x = 0; x <= out / 16; ++x) {
            unsigned coverage = x < out / 16 ? 0 : (unsigned)(16 - (out & 15)) * 255 / 16;
            for (int c = 0; c < 4; ++c) {
                unsigned char *a =
                    px + (c & 1 ? h - 1 - y : y) * stride + (c & 2 ? w - 1 - x : x) * 4 + alpha;
                if (*a > coverage) *a = (unsigned char)coverage;
            }
        }
    }
}

/* The flat look's own images (tools/art.py, FLAT_ART) are final. */
int ringnav_image_add(void *manager, const char *name, void *bitmap) {
    static const unsigned char at[4][4] = BITMAP_RGBA_AT;
    unsigned format = bitmap ? *(unsigned short *)((char *)bitmap + 0xe) - 1u : 4;
    const theme_t *T = theme();
    const unsigned *t = tones();
    unsigned char *data = (void *)0;
    /* Before the manager copies bitmap_t: cached flags must agree with the new alpha. These
     * paths are stock's album/artist thumbnails, Folder view's (.downpic/fd*, its cover
     * thread's) and a playlist's row art (playlist_art.c, pl_ and plc_, the _s.jpg ones: Cover
     * Flow insets its covers' own corners); playing covers are rounded after scaling. */
    if (format < 4 && name &&
        (tk_str_start_with(name, "file:///mnt/mmc/.sldp/") ||
         tk_str_start_with(name, "file:///mnt/mmc/.downpic/fd") ||
         (tk_str_start_with(name, "file:///mnt/mmc/.coverflow/pl") &&
          tk_str_end_with(name, "_s.jpg")))) {
        int w = I(bitmap, 0), h = I(bitmap, 4), stride = bitmap_get_line_length(bitmap);
        if (w > 0 && h > 0 && w <= 4096 && h <= 4096 && stride >= w * 4) {
            unsigned char *px = bitmap_lock_buffer_for_write(bitmap);
            if (px) {
                round_corners(px, w, h, stride, at[format][3]);
                *(unsigned short *)((char *)bitmap + 0xc) &= ~1u;
                bitmap_unlock_buffer(bitmap);
            }
        }
    }
    if (format < 4 && name && T->chevron_flat && !tk_strcmp(name, "list_into"))
        flat_chevron(bitmap, at[format]);
    if (format < 4 && name && T->chevron_flat &&
        (!tk_strcmp(name, "switch_on") || !tk_strcmp(name, "switch_off"))) {
        flat_switch(bitmap, at[format], name[8] == 'n'); /* final: no tint after */
        return stock_image_trampoline(manager, name, bitmap);
    }
    if (format < 4 && name && T->chevron_flat &&
        (!tk_strcmp(name, "gain_low") || !tk_strcmp(name, "gain_high"))) {
        flat_gain(bitmap, at[format], name[5] == 'h');
        return stock_image_trampoline(manager, name, bitmap);
    }
    const char *s = name;
    int dark = s && tk_str_start_with(s, CONFIRM_IMAGE);
    int control = s && tk_str_start_with(s, DROPDOWN_IMAGE) && !tk_str_start_with(s, DROPDOWN_SUN);
    unsigned tone = dark ? CONFIRM_SURFACE : t[TONE_RED], glyph = 0xffffff, light = t[TONE_LIGHT];
    if (control && bright_tone(tone)) glyph = CONFIRM_SURFACE;
    while (s && *s && *s != '/' && *s != ':') ++s;
    /* Home's menu_ images keep stock's colours */
    if (s && !*s && tk_str_start_with(name, "menu_") && tk_strcmp(name, "menu_left") &&
        tk_strcmp(name, "menu_right"))
        s = (void *)0;
    if (s && !*s && tk_str_start_with(name, FLAT_ART)) s = (void *)0; /* final */
    if (format < 4 && s && !*s && !settings_icon(name)) data = bitmap_lock_buffer_for_write(bitmap);
    if (data) {
        const unsigned char *o = at[format];
        unsigned stride = bitmap_get_line_length(bitmap);
        /* Only an active control holds red; an inactive one keeps its white glyph. */
        int red = 0, white = tk_str_start_with(name, BUTTON_IMAGE);
        int scan = control ? glyph != 0xffffff : !dark && light != tone;
        for (int y = 0; scan && !(red && white) && y < I(bitmap, 4); ++y)
            for (unsigned char *p = data + y * stride, *end = p + 4 * I(bitmap, 0); p < end;
                 p += 4) {
                unsigned c = p[o[0]] | p[o[1]] << 8 | p[o[2]] << 16;
                if (red_map(c, tone, 0xffffff) != c)
                    red = 1;
                else if ((c == 0xffffff || c == 0x7f7f7f) &&
                         p[o[3]] == 255) /* or a pressed disc's */
                    white = 1;
            }
        if (!red)
            glyph = 0xffffff;
        else if (!control && white)
            tone = light;
        for (int y = 0; y < I(bitmap, 4); ++y)
            for (unsigned char *p = data + y * stride, *end = p + 4 * I(bitmap, 0); p < end;
                 p += 4) {
                unsigned c = red_map(p[o[0]] | p[o[1]] << 8 | p[o[2]] << 16, tone, glyph);
                p[o[0]] = (unsigned char)c;
                p[o[1]] = (unsigned char)(c >> 8);
                p[o[2]] = (unsigned char)(c >> 16);
            }
        bitmap_unlock_buffer(bitmap);
    }
    return stock_image_trampoline(manager, name, bitmap);
}
