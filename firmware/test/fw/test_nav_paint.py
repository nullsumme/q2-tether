"""src/ui/core/navigation.c's paint hooks: the image hook (the accent, art corners), the style colour and gradient
hooks, the background hook and Quick Settings, with volume.c's volume overlay, flat_pages.c's message screens and
Tether's list header and album page."""
import collections
import ctypes as C
import re
import struct

import pytest

import host
from conftest import O, Files, block, in_fork, Config, Deques, rgba, st

W_X, W_Y, W_W, W_H, W_PARENT = O['W_X'], O['W_Y'], O['W_W'], O['W_H'], O['W_PARENT']
CANVAS_LCD, LCD_FILL_COLOR = O['CANVAS_LCD'], O['LCD_FILL_COLOR']
EVT_DESTROY = O['EVT_DESTROY']
STOCK_RED = O['STOCK_RED']
RET_OK, RET_REMOVE, RET_REPEAT = 0, 7, 8
OFFSETS = (host.ROOT/'stock/demo/offsets.inc').read_text()
STRINGS = dict(re.findall(r'^#define (\w+) +"([^"]*)"', OFFSETS, re.M))
ACCENTS = [[int(v, 16) for v in re.findall(r'0x[0-9a-f]+', row)] for row in re.findall(r'\{ (0x[^}]*)\}', OFFSETS)][:9]
TANGERINE = host.tools_theme.builtin()['accent']  # Tether's accent, the one ACCENTS row the firmware draws in
_sets = host.tools_theme.geometry_sets(host.tools_theme.builtin())
TETHER_SET = _sets.index(host.tools_theme.geometry(host.tools_theme.builtin()))  # the set theme_boot writes
LIGHT, RED = 2, 3  # ACCENTS' columns: the light tone, the red tone
# bitmap_t's formats (u16 @0xe) and where each keeps r, g, b and a (docs/internals.md#accent)
AT = {1: (0, 1, 2, 3), 2: (3, 2, 1, 0), 3: (2, 1, 0, 3), 4: (1, 2, 3, 0)}
OPAQUE = 1


def rgb_of(color):
    """A color_t's 0xRRGGBB."""
    return (color & 255) << 16 | color & 0xff00 | color >> 16 & 255


def channels(c):
    return c >> 16 & 255, c >> 8 & 255, c & 255


def luma(c):
    r, g, b = channels(c)
    return (r * 299 + g * 587 + b * 114) // 1000


def strings(fw):
    """Stock's AWTK string tests, which the C leans on."""
    fw.mock('tk_str_start_with', lambda s, prefix, *_: C.string_at(s).startswith(C.string_at(prefix)))
    fw.mock('tk_str_end_with', lambda s, end, *_: C.string_at(s).endswith(C.string_at(end)))


def theme(fw, **values):
    """The settings the C reads at its first colour."""
    strings(fw)
    Config(fw, **values)


@pytest.fixture(scope='module')
def layout(library):
    """scratch_t's, scheme_t's and theme_t's field offsets as this build lays them out (their pointers move them), and
    volume.c's own state's, vd."""
    obj = library.parent/'navigation.o'
    return {'st': host.offsets(obj, 'scratch_t'), 'scheme': host.offsets(obj, 'scheme_t'),
            'theme': host.offsets(obj, 'theme_t'), 'vd': host.offsets(library.parent/'volume.o', 'vd')}


@pytest.fixture
def vd(fw, layout):
    """volume.c's own state by field: the dialog vol_paint last drew, its value and the poll's timer."""
    base = C.addressof(fw.var('volume__vd', C.c_char))
    return lambda name, ctype=C.c_int: ctype.from_address(base + layout['vd'][name])


@pytest.fixture
def scheme(fw, layout):
    """The live scheme's 0xRRGGBB fields by name, as the theme declares them for the half on show."""
    def read(name):
        return C.c_uint.from_address(fw.fn('scheme', C.c_void_p)() + layout['scheme'][name]).value
    return read


@pytest.fixture
def theme_t(fw, layout):
    """The live theme's fields by name, as tools/theme.py wrote them from its theme.xml: an array's index-th."""
    def read(name, ctype, index=0):
        return ctype.from_address(fw.fn('theme', C.c_void_p)() + layout['theme'][name] + index * C.sizeof(ctype)).value
    return read


@pytest.fixture(scope='module')
def stock_h(library):
    """The build's stock.h string lists: tools/build.py writes them from ipod.json and tools/art.py."""
    found = dict(re.findall(r'^#define (\w+) "(.*)"$', (library.parent/'stock.h').read_text(), re.M))
    return {k: [n for n in v.split('\\0') if n] for k, v in found.items()}


# The image hook: theme images as they are decoded, before the image manager caches them.

class Bitmap:
    """A decoded bitmap_t: w @0, h @4, flags @0xc, format @0xe, and pixels of rows stride long, each padded with
    0x5a bytes the C must leave."""
    def __init__(self, fw, rows, fmt=1, pad=2, flags=0):
        self.h, self.w, self.at = len(rows), len(rows[0]), AT.get(fmt, AT[1])
        self.stride = 4 * (self.w + pad)
        self.header = block(fw, size=0x40)
        self.data = block(fw, size=self.stride * self.h)
        C.memmove(self.header, struct.pack('<iiiHH', self.w, self.h, 0, flags, fmt), 16)
        raw = bytearray(b'\x5a' * (self.stride * self.h))
        for y, row in enumerate(rows):
            for x, p in enumerate(row):
                for k in range(4):
                    raw[y * self.stride + 4 * x + self.at[k]] = p[k]
        C.memmove(self.data, bytes(raw), len(raw))

    def get(self, x, y):
        raw = C.string_at(self.data + y * self.stride + 4 * x, 4)
        return tuple(raw[self.at[k]] for k in range(4))

    def rows(self):
        raw = C.string_at(self.data, self.stride * self.h)
        return [[tuple(raw[y * self.stride + 4 * x + self.at[k]] for k in range(4)) for x in range(self.w)]
                for y in range(self.h)]

    def padding(self):
        return {C.string_at(self.data + y * self.stride + 4 * self.w, self.stride - 4 * self.w) for y in range(self.h)}

    @property
    def flags(self):
        return C.c_ushort.from_address(self.header + 0xc).value


class Bitmaps:
    """bitmap_lock_buffer_for_write and the rest over Bitmap's, by header."""
    def __init__(self, fw):
        self.known, self.locked = {}, []
        fw.mock('bitmap_lock_buffer_for_write', lambda bm, *_: self.locked.append(bm) or self.known[bm].data)
        fw.mock('bitmap_get_line_length', lambda bm, *_: self.known[bm].stride)

    def __call__(self, fw, rows, **kw):
        bm = Bitmap(fw, rows, **kw)
        self.known[bm.header] = bm
        return bm


@pytest.fixture
def bitmaps(fw):
    return Bitmaps(fw)


def fill(w, h, px):
    return [[px] * w for _ in range(h)]


def image_add(fw, name, bm, result=0):
    """The hook, stock's own add after it answering result: what reached stock."""
    seen = []
    fw.mock('stock_image_trampoline', lambda m, n, b, *_: seen.append((m, C.string_at(n) if n else None, b)) or result)
    got = fw.fn('ringnav_image_add', C.c_int, C.c_void_p, C.c_char_p, C.c_void_p)(0x5100, name, bm.header if bm else None)
    assert got == result and seen == [(0x5100, name, bm.header if bm else 0)]
    return seen


def px(c, a=255):
    return (*channels(c), a)


RED_PX, WHITE, CLEAR = px(STOCK_RED), (255, 255, 255, 255), (0, 0, 0, 0)


@pytest.mark.parametrize('fmt', [1, 2, 3, 4])
def test_a_theme_image_s_red_takes_the_accent_s_red_tone_in_any_byte_order(fw, bitmaps, fmt):
    theme(fw)
    bm = bitmaps(fw, [[RED_PX, px(0x808080), px(0x123456)]], fmt=fmt)
    image_add(fw, b'play_mark', bm)
    assert bm.rows() == [[px(ACCENTS[TANGERINE][RED]), px(0x808080), px(0x123456)]]  # greys and other hues stay
    assert bm.padding() == {b'\x5a' * 8}


def test_an_unknown_format_or_no_bitmap_is_left_to_stock(fw, bitmaps):
    theme(fw)
    bm = bitmaps(fw, [[RED_PX]], fmt=5)
    image_add(fw, b'play_mark', bm)
    image_add(fw, b'play_mark', None, result=3)
    assert bitmaps.locked == [] and bm.get(0, 0) == RED_PX


@pytest.mark.parametrize('name', [b'file:///mnt/mmc/Music/a.jpg', b'/usr/share/x.png', b'http://host/a.png', b'menu_music'])
def test_covers_by_path_and_home_s_cards_keep_their_colours(fw, bitmaps, name):
    theme(fw)
    bm = bitmaps(fw, [[RED_PX, WHITE]])
    image_add(fw, name, bm)
    assert bm.rows() == [[RED_PX, WHITE]]


def test_the_settings_icons_keep_their_category_red(fw, bitmaps, stock_h):
    theme(fw)
    name = stock_h['SETTINGS_ICON_NAMES'][0].encode()
    bm = bitmaps(fw, [[RED_PX, WHITE]])
    image_add(fw, name, bm)
    assert bm.rows() == [[RED_PX, WHITE]]


def test_the_confirm_discs_take_the_dark_surface(fw, bitmaps):
    theme(fw)
    bm = bitmaps(fw, [[RED_PX, WHITE]])
    image_add(fw, STRINGS['CONFIRM_IMAGE'].encode() + b'ok', bm)
    assert bm.rows() == [[px(O['CONFIRM_SURFACE']), WHITE]]


def test_an_active_quick_control_takes_the_red_tone_and_keeps_its_glyph_white_on_a_dark_one(fw, bitmaps):
    """The glyph turns CONFIRM_SURFACE only on a tone brighter than GLYPH_LIGHT_MAX: tangerine is darker."""
    theme(fw)
    bm = bitmaps(fw, [[RED_PX, WHITE]])
    image_add(fw, STRINGS['DROPDOWN_IMAGE'].encode() + b'wifi_on', bm)
    assert bm.rows() == [[px(ACCENTS[TANGERINE][RED]), WHITE]]


def test_an_inactive_quick_control_keeps_its_white_glyph(fw, bitmaps):
    theme(fw)
    bm = bitmaps(fw, [[px(0x555555), WHITE]])
    image_add(fw, STRINGS['DROPDOWN_IMAGE'].encode() + b'wifi_off', bm)
    assert bm.rows() == [[px(0x555555), WHITE]]


def test_the_brightness_suns_are_not_controls(fw, bitmaps):
    """drop_light*: a sun with red under white is a surface like any other image, its glyph stays white."""
    theme(fw)
    bm = bitmaps(fw, [[RED_PX, WHITE]])
    image_add(fw, STRINGS['DROPDOWN_SUN'].encode() + b't_on', bm)
    assert bm.rows() == [[px(ACCENTS[TANGERINE][LIGHT]), WHITE]]


@pytest.mark.parametrize('name', [b'play_defaultcover', b'playlist_default', b'tidal_shanling', b'tidal_user'])
def test_the_placeholders_and_tidal_s_own_keep_their_colour(fw, bitmaps, name):
    theme(fw)
    bm = bitmaps(fw, [[px(0x2040c0)]])
    image_add(fw, name, bm)
    assert bm.rows() == [[px(0x2040c0)]]


def test_a_card_s_files_keep_their_colours(fw, bitmaps):
    theme(fw)
    bm = bitmaps(fw, [[px(0x2040c0)]])
    image_add(fw, b'file:///mnt/mmc/.q2apps/radio/cover.png', bm)
    assert bm.rows() == [[px(0x2040c0)]]


def test_the_grey_tiles_stay_whole(fw, bitmaps):
    theme(fw)
    bm = bitmaps(fw, fill(48, 48, px(0x606060)), flags=OPAQUE)
    image_add(fw, b'list_folder', bm)
    assert bm.rows() == fill(48, 48, px(0x606060)) and bm.flags == OPAQUE


# Rounded thumbnails.

SLDP = b'file:///mnt/mmc/.sldp/1f3a.jpg'


@pytest.mark.parametrize('name', [SLDP, b'file:///mnt/mmc/.downpic/fd0007.jpg'])
def test_rounded_art_rounds_stock_s_thumbnails(fw, bitmaps, name):
    theme(fw)
    bm = bitmaps(fw, fill(166, 166, WHITE), flags=OPAQUE)
    image_add(fw, name, bm)
    alpha = [[p[3] for p in row] for row in bm.rows()]
    r = O['NP_ART_RADIUS']  # at 166 px, the radius itself
    for y, x in [(0, 0), (0, 165), (165, 0), (165, 165)]:
        assert alpha[y][x] == 0
    assert alpha[r][r] == 255 and alpha[0][r] == 255 and alpha[r][0] == 255  # past the arc
    assert alpha[83][83] == 255 and all(row == row[::-1] for row in alpha) and alpha == alpha[::-1]
    assert any(0 < a < 255 for a in alpha[0][:r])  # an antialiased step on the arc
    assert all(alpha[y][:r] == sorted(alpha[y][:r]) for y in range(r))  # rising inwards along each row
    assert bm.flags & OPAQUE == 0 and {p[:3] for row in bm.rows() for p in row} == {(255, 255, 255)}


@pytest.mark.parametrize('name', [b'file:///mnt/mmc/Music/a.jpg', b'file:///mnt/mmc/.downpic/cover.jpg'])
def test_other_covers_are_not_rounded(fw, bitmaps, name):
    theme(fw)
    bm = bitmaps(fw, fill(20, 20, WHITE), flags=OPAQUE)
    image_add(fw, name, bm)
    assert bm.rows() == fill(20, 20, WHITE)


def disc(n, edge):
    """A placeholder disc: clear corners round an opaque middle whose top edge's middle is edge."""
    rows = fill(n, n, px(0x404040))
    for y in range(n):
        for x in range(n):
            if (2 * x + 1 - n) ** 2 + (2 * y + 1 - n) ** 2 > n * n:
                rows[y][x] = (0x40, 0x40, 0x40, 0)
    rows[0][n // 2] = edge
    return rows


def test_rounded_art_keeps_the_discs_round(fw, bitmaps):
    theme(fw)
    bm = bitmaps(fw, disc(10, px(0x707070)))
    before = bm.rows()
    image_add(fw, b'play_defaultcover', bm)
    assert bm.rows() == before


# The colour hooks.

def style_color(fw, stock, name, fallback=0, inner=None):
    """The colour hook over stock's answer, a color_t: what the widget gets. inner, if set, is a property stock
    asks the hook for again from inside its own answer (a mutable style through its default one): then the
    outer answer and the inner one."""
    hook = fw.fn('ringnav_style_color', C.c_void_p, C.c_void_p, C.c_void_p, C.c_char_p, C.c_uint)
    nested = []

    def stock_color(out, style, n, fb, *_):
        C.c_uint.from_address(out).value = stock
        if inner and not nested:
            nested.append(1)
            again = C.c_uint(0)
            hook(C.addressof(again), style, inner, fb)
            nested.append(again.value)
    fw.mock('stock_color_trampoline', stock_color)
    out = C.c_uint(0)
    assert hook(C.addressof(out), 0x7000, name, fallback) == C.addressof(out)
    return (out.value, nested[1]) if inner else out.value


@pytest.mark.parametrize('name, tone', [(b'bg_color', LIGHT), (b'border_color', LIGHT), (b'fg_color', LIGHT),
                                        (b'text_color', RED), (b'highlight_text_color', RED)])
@pytest.mark.parametrize('alpha', [0xff, 0x40])
def test_stock_red_takes_the_light_tone_and_text_the_red_one(fw, name, tone, alpha):
    theme(fw)
    assert style_color(fw, rgba(STOCK_RED, alpha), name) == rgba(ACCENTS[TANGERINE][tone], alpha)


@pytest.mark.parametrize('color', [rgba(0x808080), rgba(0x2050c0), rgba(0xffffff, 0x80)])
def test_other_colours_stay(fw, color):
    theme(fw)
    assert style_color(fw, color, b'bg_color') == style_color(fw, color, b'text_color') == color


def test_an_edit_s_selected_text_keeps_stock_s_colour(fw):
    theme(fw)
    assert style_color(fw, rgba(STOCK_RED), b'selected_text_color') == rgba(STOCK_RED)


@pytest.mark.parametrize('name, tone', [(b'text_color', RED), (b'bg_color', LIGHT)])
def test_only_the_outermost_ask_maps(fw, name, tone):
    """A style that asks again from inside its answer is mapped once, by the outer ask."""
    theme(fw)
    once = style_color(fw, rgba(STOCK_RED), name)
    outer, inner = style_color(fw, rgba(STOCK_RED), name, inner=name)
    assert once == outer == rgba(ACCENTS[TANGERINE][tone]) and inner == rgba(STOCK_RED)


# The style hooks read where the paint is: widgets as stock's calls see them.

class Node:
    def __init__(self, name, kind, parent):
        self.block = C.create_string_buffer(0x400)
        self.p = C.addressof(self.block)
        self.name, self.kind, self.parent = name, kind, parent
        self.props, self.children, self.text, self.visible = {}, [], None, 1


def wide(s, n=None):
    """A wide string from the C, n characters or to its NUL."""
    if not s:
        return None
    out = []
    while (n is None or len(out) < n) and (c := C.c_uint.from_address(s + 4 * len(out)).value):
        out.append(chr(c))
    return ''.join(out)


def rect(r):
    return tuple((C.c_int * 4).from_address(r)) if r else None


class World:
    """Stock's widgets: each a zeroed block holding its box and its parent, with a name, a type, properties, a
    text, its visibility and children, which stock's calls read and write as the C makes them. Timers, handlers
    and invalidations are kept."""
    def __init__(self, fw):
        self.fw, self.nodes, self.strs, self.wides = fw, {}, {}, []
        self.handlers, self.timers, self.invalid, self.removed = [], [], [], []
        self.wm = self.add(None, 'window_manager', 'window_manager', box=(0, 0, 375, 320))
        self.top = 0
        m = fw.mock
        m('window_manager', lambda *_: self.wm)
        m('window_manager_get_top_window', lambda *_: self.top)
        m('widget_lookup', self.lookup)
        m('widget_get_prop_str', self.get_str)
        m('widget_get_prop_int', self.get_int)
        m('widget_get_prop_bool', self.get_int)
        m('widget_set_prop_int', lambda w, k, v, *_: self.set(w, k, C.c_int(v).value))
        m('widget_set_prop_str', lambda w, k, v, *_: self.set(w, k, C.string_at(v).decode()))
        m('widget_get_type', lambda w, *_: self.cstr(self.nodes[w].kind) if w in self.nodes else 0)
        m('widget_count_children', lambda w, *_: len(self.nodes[w].children) if w in self.nodes else 0)
        m('widget_get_child', self.child)
        m('widget_get_text', self.get_text)
        m('widget_get_text_utf8', self.get_utf8)
        m('widget_set_text_utf8', lambda w, s, *_: self.set_text(w, C.string_at(s).decode()))
        m('widget_set_text', lambda w, s, *_: self.set_text(w, wide(s)))
        m('widget_get_visible', lambda w, *_: self.nodes[w].visible if w in self.nodes else 0)
        m('widget_set_visible', lambda w, v, *_: self.node(w).__setattr__('visible', v))
        m('widget_move_resize', lambda w, x, y, ww, h, *_: self.box(w, x, y, ww, h))
        m('widget_resize', lambda w, ww, h, *_: self.box(w, self.at(w)[0], self.at(w)[1], ww, h))
        m('widget_set_name', lambda w, s, *_: self.node(w).__setattr__('name', C.string_at(s).decode()))
        m('widget_use_style', lambda w, s, *_: self.set(w, 'style', C.string_at(s).decode()))
        for kind in ('hscroll_label', 'label', 'image', 'button'):
            m(f'{kind}_create', lambda parent, x, y, ww, h, *_, kind=kind: self.add(parent, None, kind, (x, y, ww, h)))
        m('widget_on', lambda w, evt, fn, ctx, *_: self.handlers.append((w, evt, fn, ctx)) or len(self.handlers))
        m('timer_add', lambda fn, ctx, ms, *_: self.timers.append((fn, ctx, ms)) or len(self.timers))
        m('widget_add_timer', lambda w, fn, ms, *_: self.timers.append((fn, w, ms)) or len(self.timers))
        m('timer_remove', lambda t, *_: self.removed.append(t))
        m('widget_invalidate_force', lambda w, r, *_: self.invalid.append((w, rect(r))))

    def add(self, parent, name, kind='view', box=(0, 0, 375, 320), text=None, **props):
        node = Node(name, kind, parent)
        node.props.update(props)
        node.text = text
        self.nodes[node.p] = node
        struct.pack_into('<iiii', node.block, W_X, *box)
        if parent:
            struct.pack_into('<Q', node.block, W_PARENT, parent)
            self.nodes[parent].children.append(node.p)
        return node.p

    def window(self, name, kind='window', box=(0, 0, 375, 320), top=True, **props):
        win = self.add(self.wm, name, kind, box, **props)
        if top:
            self.top = win
        return win

    def node(self, w):
        return self.nodes.get(w) or Node(None, None, 0)

    def __getitem__(self, w):
        return self.nodes[w]

    def child(self, w, i, *_):
        kids = self.nodes[w].children if w in self.nodes else []
        return kids[i] if 0 <= i < len(kids) else 0

    def at(self, w):
        return struct.unpack_from('<iiii', self.nodes[w].block, W_X)

    def box(self, w, x, y, ww, h):
        if w in self.nodes:
            struct.pack_into('<iiii', self.nodes[w].block, W_X, *(C.c_int(v).value for v in (x, y, ww, h)))

    def cstr(self, s):
        if s not in self.strs:
            self.strs[s] = C.create_string_buffer(s.encode())
        return C.addressof(self.strs[s])

    def find(self, parent, name, deep=True):
        for child in self.nodes[parent].children:
            if self.nodes[child].name == name:
                return child
            if deep and (found := self.find(child, name)):
                return found
        return 0

    def lookup(self, parent, name, deep, *_):
        return self.find(parent, C.string_at(name).decode(), bool(deep)) if parent in self.nodes else 0

    def get_str(self, w, key, default, *_):
        key, node = C.string_at(key).decode(), self.nodes.get(w)
        value = None if node is None else node.name if key == 'name' else node.props.get(key)
        return self.cstr(value) if isinstance(value, str) else default

    def get_int(self, w, key, default, *_):
        value = self.nodes[w].props.get(C.string_at(key).decode()) if w in self.nodes else None
        return value if isinstance(value, int) else C.c_int(default).value

    def set(self, w, key, value):
        self.node(w).props[C.string_at(key).decode() if isinstance(key, int) else key] = value

    def get_text(self, w, *_):
        text = self.nodes[w].text if w in self.nodes else None
        if text is None:
            return 0
        self.wides.append((C.c_uint * (len(text) + 1))(*map(ord, text), 0))
        return C.addressof(self.wides[-1])

    def get_utf8(self, w, out, size, *_):
        if w not in self.nodes:
            return 1  # RET_BAD_PARAMS
        data = (self.nodes[w].text or '').encode()[:size - 1]
        C.memmove(out, data + b'\0', len(data) + 1)
        return 0

    def set_text(self, w, s):
        self.node(w).text = s

    def on(self, w, event):
        """w's handlers for event, each run with its context as stock would."""
        return [lambda f=fn, c=ctx: C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_void_p)(f)(c, 0)
                for target, evt, fn, ctx in self.handlers if target == w and evt == event]

    def fire(self, timer):
        """Run timer (timer_add's number) as stock would: its answer."""
        fn, ctx, _ = self.timers[timer - 1]
        info = C.create_string_buffer(0x40)
        struct.pack_into('<Q', info, O['TIMER_CTX'], ctx or 0)
        return C.CFUNCTYPE(C.c_int, C.c_void_p)(fn)(C.addressof(info))


@pytest.fixture
def world(fw):
    return World(fw)


def test_the_theme_s_scrollbar_draws_its_own_thumb(fw, st, world):
    theme(fw)
    bar = world.add(world.window('list_page'), 'bar', 'scroll_bar_m')
    st('paint_w', C.c_void_p).value = bar
    assert style_color(fw, rgba(0x808080), b'fg_color') == rgba(0x808080, 0)
    assert style_color(fw, rgba(0x404040), b'bg_color') == rgba(0x404040, 0)
    assert style_color(fw, rgba(0x404040), b'border_color') == rgba(0x404040)


def test_the_bar_s_idle_text_is_the_payload_s(fw, st, world):
    """paint_caps draws the mark, so stock's label's own ink is clear."""
    theme(fw)
    idle = world.add(world.window('system_bar'), 'label_idle', 'label')
    st('bar_idle', C.c_void_p).value = st('paint_w', C.c_void_p).value = idle
    assert style_color(fw, rgba(0xffffff), b'text_color') == rgba(0xffffff, 0)


@pytest.mark.parametrize('enabled', [(1, 1), (1, 0), (0, 1)])
def test_a_playlist_row_s_delete_and_rename_grey_under_a_disabled_parent(fw, st, world, scheme, enabled):
    """Stock's grey, 0xaaaaaa, as secondary text: the scheme's quieter grey."""
    theme(fw)
    win = world.window('playlist_page', enable=enabled[0])
    label = world.add(world.add(win, 'view_bottom', enable=enabled[1]), 'label_del', 'label')
    st('paint_w', C.c_void_p).value = label
    grey = 0xffffff if all(enabled) else scheme('muted')
    assert style_color(fw, rgba(0x123456, 0xc0), b'text_color') == rgba(grey, 0xc0)


def selection(world, st):
    """A list's selected row and a label on it, being painted: (surface, row, label)."""
    surface = world.add(world.window('list_page'), 'list', 'scroll_view')
    row = world.add(surface, 'row', 'list_item')
    label = world.add(row, 'title', 'label')
    st('sel_w', C.c_void_p).value = surface
    st('paint_w', C.c_void_p).value = label
    return surface, row, label


def test_home_s_selected_row_is_white_and_the_rest_grey(fw, st, world):
    theme(fw)
    surface, row, label = selection(world, st)
    st('sel_home').value = 1
    st('sel_widget', C.c_void_p).value = row
    assert style_color(fw, rgba(0x808080), b'text_color') == rgba(0xffffff)
    other = world.add(world.add(surface, 'row2', 'list_item'), 'title', 'label')
    st('paint_w', C.c_void_p).value = other
    assert style_color(fw, rgba(0xffffff), b'text_color') == rgba(0xaaaaaa)


def test_secondary_text_is_the_scheme_s_quieter_grey(fw, st, world, scheme):
    theme(fw)
    _, row, _ = selection(world, st)
    assert style_color(fw, rgba(0xaaaaaa), b'text_color') == rgba(scheme('muted'))
    st('sel_widget', C.c_void_p).value = row  # on the selected row: stock's grey
    assert style_color(fw, rgba(0xaaaaaa), b'text_color') == rgba(0xaaaaaa)


def gradient_hook(fw, colors, name=b'bg_color', own=False):
    """A style whose vtable's get_gradient fills the caller's gradient_t with colors (its own cached one when
    own): the stops after the hook, the gradient it answered, and what must outlive the call. A gradient_t is
    0x4c bytes, 8 stops; the room past it is someone else's."""
    out = C.create_string_buffer(0x60)
    cached = C.create_string_buffer(0x60)
    target = cached if own else out
    getter = C.CFUNCTYPE(C.c_void_p, C.c_void_p, C.c_char_p, C.c_void_p)(
        lambda style, n, o: struct.pack_into(f'<I{2 * len(colors)}I', target, 8, len(colors),
                                             *(v for i, c in enumerate(colors) for v in (c, i))) or C.addressof(target))
    vtable = (C.c_void_p * 4)(0, 0, 0, C.cast(getter, C.c_void_p).value)
    style = C.c_void_p(C.addressof(vtable))
    got = fw.fn('ringnav_style_gradient', C.c_void_p, C.c_void_p, C.c_char_p, C.c_void_p)(
        C.addressof(style), name, C.addressof(out))
    stops = struct.unpack_from(f'<{2 * len(colors)}I', target, 12)
    return list(stops[::2]), got, (C.addressof(target), getter, vtable)


def test_a_gradient_s_stops_take_the_light_tone(fw):
    theme(fw)
    stops, got, keep = gradient_hook(fw, [rgba(STOCK_RED), rgba(0x808080), rgba(STOCK_RED, 0x40)])
    assert stops == [rgba(ACCENTS[TANGERINE][LIGHT]), rgba(0x808080), rgba(ACCENTS[TANGERINE][LIGHT], 0x40)]
    assert got == keep[0]


def test_a_gradient_maps_its_eight_stops_and_nothing_past_them(fw):
    theme(fw)
    stops, _, _ = gradient_hook(fw, [rgba(STOCK_RED)] * 10)  # a count past what gradient_t holds
    assert stops == [rgba(ACCENTS[TANGERINE][LIGHT])] * 8 + [rgba(STOCK_RED)] * 2


def test_a_style_s_own_cached_gradient_is_left(fw):
    theme(fw)
    stops, got, keep = gradient_hook(fw, [rgba(STOCK_RED)], own=True)
    assert stops == [rgba(STOCK_RED)] and got == keep[0]


def test_no_style_has_no_gradient(fw):
    theme(fw)
    hook = fw.fn('ringnav_style_gradient', C.c_void_p, C.c_void_p, C.c_char_p, C.c_void_p)
    out = C.create_string_buffer(0x4c)
    assert hook(None, b'bg_color', C.addressof(out)) is None
    vtable = (C.c_void_p * 4)()
    style = C.c_void_p(C.addressof(vtable))  # a vtable with no get_gradient
    assert hook(C.addressof(style), b'bg_color', C.addressof(out)) is None


def test_the_selected_row_s_background_is_clear(fw, st, world):
    """The selection painter draws it: stock's background over it would hide the bar."""
    theme(fw)
    _, row, _ = selection(world, st)
    st('sel_widget', C.c_void_p).value = row
    assert gradient_hook(fw, [rgba(STOCK_RED), rgba(0x808080)])[0] == [0, 0]
    assert gradient_hook(fw, [rgba(STOCK_RED)], name=b'border_color')[0] == [rgba(ACCENTS[TANGERINE][LIGHT])]


def test_a_gradient_asked_for_a_colour_is_left_to_the_colour_hook(fw):
    """style_get_color asks for the gradient first: the colour hook alone picks the tone, text's or not."""
    theme(fw)
    seen = []

    def stock_color(out, style, name, fb, *_):
        seen.append(gradient_hook(fw, [rgba(STOCK_RED)])[0])
        C.c_uint.from_address(out).value = rgba(STOCK_RED)
    fw.mock('stock_color_trampoline', stock_color)
    out = C.c_uint(0)
    fw.fn('ringnav_style_color', C.c_void_p, C.c_void_p, C.c_void_p, C.c_char_p, C.c_uint)(
        C.addressof(out), 0x7000, b'text_color', 0)
    assert seen == [[rgba(STOCK_RED)]] and out.value == rgba(ACCENTS[TANGERINE][RED])


# The background hook: what it paints, under what it leaves to stock.

class Canvas:
    """A canvas and its lcd, whose fill colour stock's setter writes: the fills (x, y, w, h, color), the rounded
    boxes (rect, color, radius), the theme images drawn (name, dst rect; every image 20 x 10) and the text
    (text, rect, colour, (face, px))."""
    def __init__(self, fw, fill=0xff123456, lcd=True):
        self.lcd = C.create_string_buffer(0x200)
        self.raw = C.create_string_buffer(0x100)
        if lcd:
            struct.pack_into('<Q', self.raw, CANVAS_LCD, C.addressof(self.lcd))
        struct.pack_into('<I', self.lcd, LCD_FILL_COLOR, fill)
        self.p = C.addressof(self.raw)
        self.fills, self.rounded, self.arts, self.texts, self.loaded = [], [], [], [], {}
        self.text_color, self.font = 0, (None, 0)
        fw.mock('canvas_set_fill_color', lambda c, color, *_: struct.pack_into('<I', self.lcd, LCD_FILL_COLOR, color & 0xffffffff))
        fw.mock('canvas_fill_rect', lambda c, x, y, w, h, *_: self.fills.append(
            (*(C.c_int(v).value for v in (x, y, w, h)), self.fill)))
        fw.mock('canvas_fill_rounded_rect', lambda c, r, bg, color, radius, *_: self.rounded.append(
            (rect(r), C.c_uint.from_address(color).value, radius)))
        fw.mock('canvas_set_text_color', lambda c, color, *_: setattr(self, 'text_color', color & 0xffffffff))
        fw.mock('canvas_set_font', lambda c, face, px, *_: setattr(self, 'font', (C.string_at(face).decode() if face else None, px)))
        fw.mock('canvas_draw_text_in_rect', lambda c, s, n, r, *_: self.texts.append((wide(s, n), rect(r), self.text_color, self.font)))
        fw.mock('canvas_measure_text', lambda c, s, n, *_: 10.0 * n)  # 10 px a character
        fw.mock('widget_load_image', self.load)
        fw.mock('canvas_draw_image', lambda c, bm, src, dst, *_: self.arts.append((self.loaded.get(bm), rect(dst))))
        self.clip = (0, 0, 375, 480)  # the whole screen
        fw.mock('canvas_get_clip_rect', lambda c, r, *_: C.memmove(r, struct.pack('<4i', *self.clip), 16) and 0)

    @property
    def fill(self):
        return struct.unpack_from('<I', self.lcd, LCD_FILL_COLOR)[0]

    def load(self, w, name, bitmap, *_):
        self.loaded[bitmap] = C.string_at(name).decode()
        C.memmove(bitmap, struct.pack('<ii', 20, 10), 8)
        return 0

    def art(self, name):
        return [dst for n, dst in self.arts if n == name]

    def rows(self, x=None, w=None, tall=False):
        """The one-pixel-high fills, by row: {y: color}, those at x, w wide if given; tall: each row of a taller fill
        too (paint_stops fills stops all one colour at once)."""
        return {y + k: c for fx, y, fw_, h, c in self.fills if (h == 1 or tall) and (x is None or fx == x) and (w is None or fw_ == w)
                for k in range(h)}


def paint_bg(fw, w, canvas, stock=0):
    """The hook over stock's own background paint, which answers stock: the hook's answer."""
    fw.mock('stock_paint_bg_trampoline', lambda *_: stock)
    return fw.fn('ringnav_paint_bg', C.c_int, C.c_void_p, C.c_void_p)(w, canvas.p)


PH_GREY = O['PH_GREY']


def press_row(world, width=375, h=52, style='s_btn_listitem', state='pressed', tile=False):
    """A list row and the button over its top, pressed: (row, button)."""
    surface = world.add(world.window('list_page'), 'list', 'scroll_view')
    row = world.add(surface, 'row', 'list_item', box=(0, 0, width, h))
    button = world.add(row, 'btn', 'button', box=(0, 0, width // 3 if tile else width, h), style=style,
                       state_for_style=state)
    return row, button


def test_a_pressed_row_is_grey_in_the_selection_s_shape(fw, world):
    """The selection's pill, SEL_INSET in, its ends half its height round; the button's own box is skipped."""
    theme(fw)
    inset = O['SEL_INSET']
    row, button = press_row(world)
    canvas = Canvas(fw)
    assert paint_bg(fw, row, canvas, stock=5) == 5  # the row's own (clear) background is still stock's
    _, _, w, h = world.at(row)
    assert canvas.rounded == [((inset, 0, w - 2 * inset, h), PH_GREY, h // 2)]
    assert paint_bg(fw, button, canvas, stock=5) == 0 and len(fw.calls('stock_paint_bg_trampoline')) == 1


@pytest.mark.parametrize('style', ['s_btn_forwardspeed', 's_listitem_black'])
def test_the_other_list_buttons_press_grey_too(fw, world, style):
    theme(fw)
    row, _ = press_row(world, style=style)
    canvas = Canvas(fw)
    paint_bg(fw, row, canvas)
    assert [c for _, c, _ in canvas.rounded] == [PH_GREY]


@pytest.mark.parametrize('style, state', [('s_btn_white', 'pressed'), ('s_btn_listitem', 'normal')])
def test_an_unpressed_or_other_button_is_stock_s(fw, world, style, state):
    theme(fw)
    row, button = press_row(world, style=style, state=state)
    canvas = Canvas(fw)
    paint_bg(fw, row, canvas)
    paint_bg(fw, button, canvas)
    assert canvas.rounded == [] and len(fw.calls('stock_paint_bg_trampoline')) == 2


def test_a_released_row_repaints_its_edges_once_after(fw, world):
    """The press invalidated the whole surface, the release only the button: the row's edges wait for a
    repaint of the top window, once."""
    theme(fw)
    row, button = press_row(world)
    canvas = Canvas(fw)
    paint_bg(fw, row, canvas)
    world.set(button, 'state_for_style', 'normal')
    paint_bg(fw, row, canvas)
    (fn, _, ms), = world.timers
    assert ms == 0 and world.fire(1) == RET_OK and world.invalid == [(world.top, None)]
    paint_bg(fw, row, canvas)
    assert len(world.timers) == 1  # once


def test_a_pressed_tile_is_grey_inside_its_card(fw, world):
    theme(fw)
    radius = O['SEL_RADIUS']
    row, tile = press_row(world, tile=True)
    canvas = Canvas(fw)
    paint_bg(fw, row, canvas)
    assert canvas.rounded == []  # the tile draws its own
    assert paint_bg(fw, tile, canvas, stock=5) == 0
    inset = O['TILE_INSET']
    assert canvas.rounded == [((inset, inset, 125 - 2 * inset, 52 - 2 * inset), PH_GREY, radius)]


def test_a_row_its_own_target_draws_its_pill_as_its_background(fw, world):
    """A page row (its own touch target, no button over it): its clear background is the pill's."""
    theme(fw)
    inset = O['SEL_INSET']
    surface = world.add(world.window('list_page'), 'list', 'scroll_view')
    row = world.add(surface, 'row', 'list_item', box=(0, 0, 375, 52), style='s_listitem_black', state_for_style='pressed')
    world.add(row, 'title', 'label', box=(20, 0, 300, 52))
    canvas = Canvas(fw)
    assert paint_bg(fw, row, canvas, stock=5) == 0 and canvas.rounded == [((inset, 0, 375 - 2 * inset, 52), PH_GREY, 26)]


def test_a_childless_page_is_no_row(fw, world):
    theme(fw)
    surface = world.add(world.window('playing_page'), 'list', 'scroll_view')
    page = world.add(surface, 'vis', 'list_item', box=(0, 0, 375, 52), style='s_listitem_black', state_for_style='pressed')
    canvas = Canvas(fw)
    paint_bg(fw, page, canvas)
    assert canvas.rounded == []


# Album grids' tiles.

def album_grid(world, window='album_page', w=110, h=160, kind='button'):
    tile = world.add(world.add(world.window(window), 'grid', 'scroll_view'), 'tile', kind, box=(0, 0, w, h))
    cover = world.add(tile, 'cover', 'image', box=(0, 0, 110, 110))
    overlay = world.add(cover, 'playing', 'image', box=(0, 0, 110, 110))
    badge = world.add(tile, 'badge', 'image', box=(86, 4, 20, 20))
    name = world.add(tile, 'name', 'hscroll_label', box=(0, 115, 110, 20))
    return tile, cover, overlay, badge, name


@pytest.mark.parametrize('window', ['album_page', 'artistinfo_page'])
def test_an_album_tile_insets_its_cover_and_name_inside_the_card(fw, world, window):
    theme(fw)
    fw.mock('image_set_draw_type', lambda w, t, *_: world.set(w, 'draw_type', t))
    tile, cover, overlay, badge, name = album_grid(world, window)
    paint_bg(fw, tile, Canvas(fw))
    pad = O['TILE_INSET'] + O['TILE_CLEARANCE']
    assert world.at(cover) == (pad, pad, 110 - 2 * pad, 110 - 2 * pad)  # the same margin on all four sides
    assert world.at(overlay) == (0, 0, 110 - 2 * pad, 110 - 2 * pad)  # nested: at the cover's own origin
    assert world.at(name) == (pad, 115 - O['TILE_INSET'], 110 - 2 * pad, 20)  # under the cover, as wide
    assert world.at(badge) == (86, 4, 20, 20)
    assert world[cover].props['draw_type'] == world[overlay].props['draw_type'] == O['IMAGE_DRAW_SCALE_DOWN']
    moves = len(fw.calls('widget_move_resize'))
    paint_bg(fw, tile, Canvas(fw))
    assert len(fw.calls('widget_move_resize')) == moves and world.at(name)[1] == 115 - O['TILE_INSET']  # once


@pytest.mark.parametrize('window, w, h, kind', [('home_page', 110, 160, 'button'), ('album_page', 110, 150, 'button'),
                                                 ('album_page', 100, 160, 'button'), ('album_page', 110, 160, 'view')])
def test_anything_else_keeps_its_layout(fw, world, window, w, h, kind):
    theme(fw)
    tile, cover, *_ = album_grid(world, window, w, h, kind)
    paint_bg(fw, tile, Canvas(fw))
    assert world.at(cover) == (0, 0, 110, 110) and fw.calls('widget_move_resize') == []


# Quick Settings.

def test_named_in_a_nul_separated_list(fw):
    named = fw.fn('named_in', C.c_int, C.c_char_p, C.c_char_p)
    names = b'drop_wifi\0drop_bt\0drop_lo\0'
    assert [named(names, n) for n in (b'drop_wifi', b'drop_bt', b'drop_lo', b'drop', b'drop_btx', b'')] == [1, 1, 1, 0, 0, 0]
    assert named(b'', b'drop_wifi') == 0


SILVER = O['GLYPH_LIGHT_MAX']


@pytest.mark.parametrize('tone, bright', [(0xffffff, 1), (0x000000, 0), (SILVER * 0x010101, 0), ((SILVER + 1) * 0x010101, 1),
                                          *((a[RED], int(luma(a[RED]) > SILVER)) for a in ACCENTS)])
def test_a_bright_tone_is_one_over_graphite_s_silver_line(fw, tone, bright):
    """Perceived brightness over GLYPH_LIGHT_MAX: a grey's is its own level, so the line falls between two greys."""
    assert fw.fn('bright_tone', C.c_int, C.c_uint)(tone) == bright


def quick_window(world, **icons):
    win = world.window('statusbar_dialog', 'dialog')
    view = world.add(win, 'view_backlight', box=(0, 250, 375, 60))
    slider = world.add(view, 'slider_backlight', 'slider', box=(40, 10, 300, 40), min=0, max=100, value=50)
    return win, view, slider


def fill_props(world, slider):
    return {k: v for k, v in world[slider].props.items() if k.endswith(('fg_color', 'bg_color')) or k == '_ringnav_fill'}


def test_quick_settings_brightness_clears_stock_s_bar_once_for_the_tiles(fw, world):
    """quick_scrub draws the tiles' bar over it."""
    theme(fw)
    _, _, slider = quick_window(world)
    paint_bg(fw, slider, Canvas(fw))
    states = ('normal', 'pressed', 'over', 'focused')
    assert fill_props(world, slider) == {'_ringnav_fill': 1, **{f'style:{s}:fg_color': 0 for s in states},
                                         **{f'style:{s}:bg_color': 0 for s in states}}
    sets = len(fw.calls('widget_set_prop_int'))
    paint_bg(fw, slider, Canvas(fw))
    assert len(fw.calls('widget_set_prop_int')) == sets


def test_another_slider_is_left(fw, world):
    theme(fw)
    win = world.window('playset_page')
    slider = world.add(win, 'slider_backlight', 'slider')
    paint_bg(fw, slider, Canvas(fw))
    assert fill_props(world, slider) == {}


ICONS = ['img_wifiswitch', 'img_btswitch', 'img_lock', 'img_gain', 'img_usbmode', 'img_po', 'img_playset', 'img_sysset']
LABELS = dict(zip(ICONS, ['label_wifi', 'label_bt', 'label_lock', 'label_gain', 'label_usbmode', 'label_outputway',
                          'label_playset', 'label_sysset']))


def scrub(fw, world, slider, value):
    """Quick Settings' brightness slider at value, painted after stock's: the canvas."""
    world.set(slider, 'value', value)
    canvas = Canvas(fw)
    fw.fn('quick_scrub', None, C.c_void_p, C.c_void_p)(slider, canvas.p)
    return canvas


# The background hook's own windows.

def system_bar(fw, world, **props):
    bar = world.window('system_bar', 'system_bar', box=(0, 0, 375, 26), top=False, **props)
    fw.var('fw_ctx_system_bar', C.c_void_p).value = bar
    return bar


def test_the_bar_is_black(fw, world):
    theme(fw)
    bar = system_bar(fw, world)
    canvas = Canvas(fw)
    paint_bg(fw, bar, canvas)
    assert canvas.fills[0] == (0, 0, 375, 26, rgba(0x000000)) and canvas.fill == 0xff123456


@pytest.mark.parametrize('name', ['backlight_page', 'maxvol_page', 'bootvol_page', 'balance_page', 'manualtime_page',
                                  'usbmode_page', 'saverscreen_page'])
def test_no_page_swaps_the_bar_for_a_dark_one(fw, world, name):
    """The slider pages, Set Time, USB mode and the lock screen once had a fixed dark bar: each has the bar every
    page has."""
    def painted(top):
        world.top = world.window(top)
        canvas = Canvas(fw)
        paint_bg(fw, bar, canvas)
        return [f for f in canvas.fills if f[2] == 375]  # the bar's own rows
    theme(fw)
    bar = system_bar(fw, world)
    assert painted(name) == painted('albums_page') != []


def test_painting_the_bar_keeps_its_clock_current(fw, world, st):
    theme(fw)
    bar = system_bar(fw, world)
    win = world.window('albums_page')
    paint_bg(fw, bar, Canvas(fw))
    assert st('clock_timer', C.c_uint).value and world.timers  # the clock's, at once
    timers = len(world.timers)
    paint_bg(fw, win, Canvas(fw))  # the top window: the same, but the clock is armed
    assert len(world.timers) == timers


def test_the_play_state_sits_by_the_battery_on_home_as_over_a_page(fw, world, st):
    """Home's own list is like any page for the play state: the bar's paint shows it by the battery, as over a
    page, and repaints the bar after it."""
    theme(fw)
    bar = system_bar(fw, world)
    state = world.add(bar, 'img_state', 'image', box=(250, 0, 18, 26))
    world[state].visible = 0
    fw.mock('image_base_set_image', lambda w, s, *_: world.set(w, 'image', C.string_at(s).decode()))
    status = [2]  # playing
    fw.mock('mclGetPlayStatus', lambda *_: status[0])

    def shown():
        """After the bar's paint: the state's image when it shows."""
        paint_bg(fw, bar, Canvas(fw))
        return world[state].visible and world[state].props.get('image')

    home = world.window('home_page')
    on_home = shown()
    assert on_home
    assert st('bar_timer', C.c_uint).value  # mid-paint: the bar again after this frame
    world.window('albums_page')
    assert shown() == on_home  # over a page: the same image in the same img_state
    world.top = home
    status[0] = 0  # stopped
    assert shown() == 0


def inside(r, box):
    x, y, w, h = r
    bx, by, bw, bh = box
    return bx <= x and by <= y and x + w <= bx + bw and y + h <= by + bh


# The volume (stock's dialog/volume_dialog over another window).

def volume(fw, world, st, level=37, maximum=100, under='home_page', np=False, beside=False, limit=100):
    """The dialog over a window (Now Playing's with np), Max Volume at limit: (dialog, slider_vol, label_vol)."""
    fw.var('g_maxvolume', C.c_ubyte).value = limit
    below = world.window(under, top=False)
    if np:
        slider = world.add(below, 'slider_play', 'slider', box=(66, 245, 243, 20), bar_size=4)
        times = world.add(below, 'label_playtime', 'label', box=(16, 247 if beside else 270, 46, 16))
        remain = world.add(below, 'label_ipod_remain', 'label', box=(313, 247, 46, 16))
        st('np_win', C.c_void_p).value = below
        st('np_slider', C.c_void_p).value = slider
        st('np_elapsed', C.c_void_p).value = times
        st('np_remain', C.c_void_p).value = remain if beside else None
    dialog = world.window('volume_dialog', 'dialog')
    vol = world.add(dialog, 'slider_vol', 'slider', box=(0, 100, 375, 40), max=maximum, value=level)
    label = world.add(dialog, 'label_vol', 'label', box=(0, 150, 375, 40))
    return dialog, vol, label


def vol_paint(fw, dialog, canvas):
    fw.fn('vol_paint', None, C.c_void_p, C.c_void_p)(dialog, canvas.p)


def mark(x, y):
    """Max Volume's triangle, tip up at x from row y: its six rows (x, y, w, h)."""
    return [(x - h, y + i, 2 * h, 1) for i, h in enumerate((1, 1, 2, 3, 4, 5))]


# The volume panel away from Now Playing (its look over Now Playing: test_nav_playing.py's np_column_volume): where
# volume() puts the dialog, and its bar's x, width and first row under it.
VOL_PANEL = (28 + 40, 375 - 2 * 28 - 92, 256 + 48 // 2 + 2)


def limit_paints(fw, world, st, level, limit, maximum=100):
    """The panel painted with no limit, then under limit: (canvas, canvas, the area stock's slider is on)."""
    theme(fw)
    dialog, vol, _ = volume(fw, world, st, level, maximum)
    free = Canvas(fw)
    vol_paint(fw, dialog, free)
    fw.var('g_maxvolume', C.c_ubyte).value = limit
    canvas = Canvas(fw)  # each Canvas takes the mocks over
    vol_paint(fw, dialog, canvas)
    return free, canvas, world.at(vol)


def test_the_volume_bar_marks_max_volume_under_the_limit_s_place(fw, world, st):
    """As an iPod's: Max Volume's triangle, tip up under the bar where a fill of the limit ends, white on the dark
    panel; all else as with no limit."""
    free, canvas, _ = limit_paints(fw, world, st, 30, 60)
    x, w, y = VOL_PANEL
    extra = added(canvas, free)
    assert [f[:4] for f in extra] == mark(x + w * 60 // 100, y)
    assert {f[4] for f in extra} == {rgba(0xffffff)}
    assert len(canvas.fills) == len(free.fills) + 6
    assert (canvas.rounded, canvas.texts, canvas.arts) == (free.rounded, free.texts, free.arts)
    assert canvas.fill == 0xff123456


@pytest.mark.parametrize('limit', [0, 1, 99])
def test_the_limit_s_mark_stays_inside_what_the_volume_repaints(fw, world, st, limit):
    """At either end the mark, still under the fill's end, lies inside the area the overlay moves stock's slider onto
    (what its repaints cover)."""
    free, canvas, (ax, ay, aw, ah) = limit_paints(fw, world, st, limit, limit)
    x, w, y = VOL_PANEL
    assert [f[:4] for f in added(canvas, free)] == mark(x + w * limit // 100, y)
    for x, y, w, h, _ in added(canvas, free):
        assert ax <= x and x + w <= ax + aw and ay <= y and y + h <= ay + ah, (x, y, w, h)


def test_the_volume_with_no_limit_draws_no_mark(fw, world, st):
    """The limit at the slider's max (none set, or AirPlay's 100 while a speaker plays) marks nothing: a limit under
    it adds the mark alone."""
    free, canvas, _ = limit_paints(fw, world, st, 40, 40, maximum=80)  # free: Max Volume 100, past the slider's 80
    x, w, y = VOL_PANEL
    assert [f[:4] for f in added(canvas, free)] == mark(x + w * 40 // 80, y)


def added(after, before):
    """after's fills less before's, each as many times as before has it."""
    extra = list(after.fills)
    for f in before.fills:
        extra.remove(f)
    return extra


def test_the_volume_polls_while_it_is_on_top(fw, world, st, vd):
    theme(fw)
    dialog, vol, _ = volume(fw, world, st, 37)
    vol_paint(fw, dialog, Canvas(fw))
    vol_paint(fw, dialog, Canvas(fw))
    (fn, _, ms), = world.timers
    assert ms == O['VOL_POLL_MS']  # one, however many paints
    assert world.fire(1) == RET_REPEAT and world.invalid == []
    world.set(vol, 'value', 38)
    assert world.fire(1) == RET_REPEAT and world.invalid == [(dialog, None)]  # a change repaints it whole
    world.window('home_page')
    assert world.fire(1) == RET_OK and vd('vol_dialog', C.c_void_p).value is None and vd('vol_timer', C.c_uint).value == 0


@pytest.mark.parametrize('name, below', [('home_page', 1), ('volume_dialog', 0)])
def test_no_volume_dialog_no_volume(fw, world, st, name, below):
    theme(fw)
    if below:
        world.window('below')
    dialog = world.window(name, 'dialog')
    world.add(dialog, 'slider_vol', 'slider', value=50)
    canvas = Canvas(fw)
    vol_paint(fw, dialog, canvas)
    assert canvas.rounded == [] and world.timers == []


def test_the_bar_s_paint_with_the_volume_on_top_draws_it(fw, world, st):
    """The dialog painted as the top window draws all that vol_paint draws over it."""
    theme(fw)
    system_bar(fw, world)
    dialog, *_ = volume(fw, world, st, 50)
    canvas = Canvas(fw)
    paint_bg(fw, dialog, canvas)
    alone = Canvas(fw)
    vol_paint(fw, dialog, alone)
    assert alone.fills and alone.arts
    assert collections.Counter(alone.fills) <= collections.Counter(canvas.fills)
    assert collections.Counter(alone.arts) <= collections.Counter(canvas.arts)


def test_the_volume_panel_s_colour_is_defined(fw, world, st):
    """The panel away from Now Playing: its fill is the toast's box's (navigation.h TOAST_RGBA)."""
    theme(fw)
    dialog, *_ = volume(fw, world, st, 50)
    canvas = Canvas(fw)
    vol_paint(fw, dialog, canvas)
    assert canvas.rounded[0][1] == 0xee2b2b2b


# Loading a page.

def ui_load(fw, st, name, root, parent=0x4000):
    """ringnav_ui_load over stock's loader, which builds root: its answer and the names stock was asked for."""
    st('theme_booted').value = 1  # the system bar's load booted the theme already
    asked = []
    fw.mock('stock_ui_load_trampoline', lambda n, p, *_: asked.append((C.string_at(n).decode(), p)) or root)
    got = fw.fn('ringnav_ui_load', C.c_void_p, C.c_char_p, C.c_void_p)(name, parent)
    assert asked and asked[0][1] == parent
    return got or 0, [n for n, _ in asked]


def named(world, win, name):
    return world.find(win, name)


# The slider pages (flat_pages.c; their look: test_flat_pages.py).

SLIDER_LIGHT, SLIDER_MAX, SLIDER_BALANCE, SLIDER_BOOT = range(4)
SLIDER_PAGES = ['backlight_page', 'maxvol_page', 'balance_page', 'bootvol_page']
SLIDERS = ['slider_backlight', 'slider_maxvol', 'slider_balance', 'slider_bootvol']
NUMBERS = ['label_backlight', 'label_vol', 'label_balance', 'label_vol']  # [SLIDER_*]: the value's label


def slider_page(fw, world, st, kind, value=50, band=True, number=None, **config):
    """Stock's slider page of kind as it loads (slider_open), its band's view shown or not: (window, slider)."""
    theme(fw, **config)
    win = world.window(SLIDER_PAGES[kind])
    view = world.add(win, 'view_slider', box=(0, 120, 375, 60))
    slider = world.add(view, SLIDERS[kind], 'slider', box=(81, 15, 204, 30), min=0, max=100, value=value)
    if number is not None:
        world.add(win, NUMBERS[kind], 'label', text=number)
    ui_load(fw, st, SLIDER_PAGES[kind].encode(), win)
    world[view].visible = band
    return win, slider


def slider_paint(fw, win):
    canvas = Canvas(fw)
    paint_bg(fw, win, canvas)
    return canvas


def on_page(world, w):
    """w's box in its window's coordinates."""
    x, y, ww, h = world.at(w)
    px_, py, *_ = world.at(world[w].parent)
    return x + px_, y + py, ww, h


def slider_scrub(fw, slider):
    canvas = Canvas(fw)
    fw.fn('slider_scrub', None, C.c_void_p, C.c_void_p)(slider, canvas.p)
    return canvas


def test_another_slider_is_stock_s(fw, world, st):
    _, slider = slider_page(fw, world, st, SLIDER_LIGHT)
    other = world.add(world.top, 'slider2', 'slider', box=(0, 0, 100, 30))
    assert slider_scrub(fw, other).fills == []


# The message screens (flat_pages.c msg_open; their look: test_flat_pages.py): Update Library's dialog and USB
# mode's page.

SCAN_WHOLE = O['SCAN_WHOLE']


@pytest.fixture
def whole(fw):
    """Stock's whole-library scan flag, at its fixed address: conftest's map outlives the test, so it goes back."""
    flag = C.c_ubyte.from_address(SCAN_WHOLE)
    saved = flag.value
    yield flag
    flag.value = saved


def scan_dialog(fw, world, st, text='Scanned 0', create=0, **config):
    """Stock's scan dialog at text as it loads, its count's thread made (create: its answer)."""
    theme(fw, **config)
    win = world.window('updatemusic_dialog', 'dialog')
    for name in ('img_animation', 'label_scanfolder'):
        world.add(win, name, 'image')
    world.add(win, 'label_msg', 'label', text=text)
    world.add(win, 'btn_no', 'button', box=(100, 250, 175, 40), text='Stop')
    threads = []
    fw.mock('fw_pthread_create', lambda t, attr, fn, arg, *_: threads.append(fn) or create)
    ui_load(fw, st, b'updatemusic_dialog', win)
    return win, threads


def count(fw, threads, songs):
    """Run the dialog's counting thread over a library of songs."""
    def exec_(db, sql, row, ctx, *_):
        if row and b'count(*)' in C.string_at(sql):
            values = (C.c_char_p * 1)(str(songs).encode())
            C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_int, C.c_void_p, C.c_void_p)(row)(ctx, 1, C.addressof(values), 0)
        return 0
    fw.mock('sqlite3_exec', exec_)
    (thread,) = threads
    C.CFUNCTYPE(C.c_void_p, C.c_void_p)(thread)(None)


def test_the_scan_dialog_counts_once_and_goes_with_its_window(fw, world, st):
    win, threads = scan_dialog(fw, world, st)
    for name in ('img_animation', 'label_msg', 'label_scanfolder'):
        assert world[named(world, win, name)].visible == 0  # stock's widgets stay for its look-ups, hidden
    x, y, w, h = world.at(named(world, win, 'btn_no'))
    assert 2 * x + w == world.at(win)[2]  # centred
    assert len(threads) == 1 and fw.calls('fw_pthread_detach')
    (fn, _, ms), = world.timers
    assert ms == 200 and st('msg_win', C.c_void_p).value == win
    for gone in world.on(win, EVT_DESTROY):
        gone()
    assert st('msg_win', C.c_void_p).value is None and world.removed == [1]


def test_one_count_answers_two_dialogs(fw, world, st):
    _, threads = scan_dialog(fw, world, st)
    win2 = world.window('updatemusic_dialog', 'dialog')
    world.add(win2, 'label_msg', 'label', text='0')
    world.add(win2, 'btn_no', 'button')
    ui_load(fw, st, b'updatemusic_dialog', win2)
    assert len(threads) == 1  # still running


def test_a_count_that_can_t_start_lets_the_next_dialog_try(fw, world, st):
    _, threads = scan_dialog(fw, world, st, create=11)
    assert len(threads) == 1 and fw.calls('fw_pthread_detach') == []
    win2 = world.window('updatemusic_dialog', 'dialog')
    world.add(win2, 'label_msg', 'label', text='0')
    world.add(win2, 'btn_no', 'button')
    ui_load(fw, st, b'updatemusic_dialog', win2)
    assert len(threads) == 2  # tried again


def poll(world):
    return world.fire(1)


def msg_paint(fw, win, y=0, world=None):
    if world:
        world.box(win, 0, y, 375, 320 - y)
    canvas = Canvas(fw)
    fw.mock('widget_paint', lambda w, c, *_: canvas.arts.append(('widget_paint', w)))
    paint_bg(fw, win, canvas)
    return canvas


def scan_bar(fw, fills):
    """The scan's bar among fills, if it has its track (FLAT_REST rows above Cancel's pill): the track's x, end and
    rows, and its fill's end (the accent's rows', the furthest) and rows."""
    rest, on = rgba(0x2c2c2e) & 0xffffff, rgba(fw.fn('flat_on', C.c_uint)()) & 0xffffff
    track = [f for f in fills if f[1] < 248 and f[4] & 0xffffff == rest]
    if not track:
        return None
    lit = [f for f in fills if f[1] < 248 and f[4] & 0xffffff == on]
    return (min(f[0] for f in track), max(f[0] + f[2] for f in track), {f[1] for f in track},
            max((f[0] + f[2] for f in lit), default=-1), {f[1] for f in lit})


def counted(fw, world, st, whole, text, songs=704):
    """A whole-library scan's dialog at stock's text, painted before the count answers and after: the dialog and
    what the count added (scan_bar's)."""
    whole.value = 1
    win, threads = scan_dialog(fw, world, st, text)
    before = msg_paint(fw, win)
    count(fw, threads, songs)
    return win, scan_bar(fw, added(msg_paint(fw, win), before))


def test_the_scan_counts_against_the_library_before_it(fw, world, st, whole):
    whole.value = 1
    win, threads = scan_dialog(fw, world, st, 'Scanned 312')
    before = msg_paint(fw, win)
    count(fw, threads, 704)
    assert poll(world) == RET_REPEAT
    line, button = named(world, win, 'msg_line'), named(world, win, 'btn_no')
    assert world[line].text == '312 of 704 songs'  # msg_sync's own example
    assert world[button].text == 'Cancel'  # over stock's word
    (target, box), = world.invalid
    after = msg_paint(fw, win)  # the line in its place, the bar drawn
    bar = added(after, before)
    assert target == win and scan_bar(fw, bar) and inside(world.at(line), box)
    assert all(inside(f[:4], box) for f in bar)  # the line and the bar repainted
    assert poll(world) == RET_REPEAT and len(world.invalid) == 1  # nothing new: nothing repainted


@pytest.mark.parametrize('text, held', [('704', True), ('Scanned 700 of the', True), ('Scanned 600', False)])
def test_the_bar_holds_under_its_end_until_the_dialog_closes(fw, world, st, whole, text, held):
    """A count at or near the total holds the fill at 99% of the track (docs/internals.md), so the bar never reads
    done while the dialog is up; under that it is the count's share."""
    _, (x, end, _, fill_end, _) = counted(fw, world, st, whole, text)
    share = x + (end - x) * int(re.findall(r'\d+', text)[0]) // 704
    want = x + (end - x) * 99 // 100 if held else share
    assert fill_end < end and abs(fill_end - want) <= 1 and fill_end <= share + 1  # its round end's soft pixel aside


@pytest.mark.parametrize('flag, text, songs', [(0, 'Scanned 312', 704), (1, 'Scanned 800', 704), (1, 'Scanning', 704),
                                               (1, 'Scanned 3', 0)])
def test_without_a_total_to_measure_the_line_is_stock_s_and_no_bar(fw, world, st, whole, flag, text, songs):
    """A folder's scan, a scan past the total, no number yet, or no library before it."""
    whole.value = flag
    win, threads = scan_dialog(fw, world, st, text)
    before = msg_paint(fw, win)
    count(fw, threads, songs)
    poll(world)
    assert world[named(world, win, 'msg_line')].text == text and added(msg_paint(fw, win), before) == []


def test_before_the_count_answers_the_line_is_stock_s_and_no_bar(fw, world, st, whole):
    whole.value = 1
    win, threads = scan_dialog(fw, world, st, 'Scanned 9')
    poll(world)
    before = msg_paint(fw, win)
    assert world[named(world, win, 'msg_line')].text == 'Scanned 9'
    count(fw, threads, 704)
    assert scan_bar(fw, added(msg_paint(fw, win), before))  # the track comes with the count


def test_the_scan_s_dialog_paints_the_real_status_bar(fw, world, st):
    """The dialog covers the bar, so it paints the bar itself over its page: not a dark bar of its own, and no
    battery of its own either."""
    win, _ = scan_dialog(fw, world, st, 'Scanned 9')
    bar = system_bar(fw, world)
    canvas = msg_paint(fw, win)
    page = canvas.fills[0]
    assert page[:4] == (0, 26, 375, 294) and canvas.arts.index(('widget_paint', bar)) == 0  # the page, then the bar
    assert [f for f in canvas.fills if f[1] < 26] == []
    assert st('paint_w', C.c_void_p).value == win and canvas.fill == 0xff123456


def test_a_message_window_under_the_bar_draws_no_bar_of_its_own(fw, world, st, whole):
    """The same page lower down: its own page from its top, the rest where it was on the screen; the bar above
    it is the window manager's to paint."""
    win, _ = scan_dialog(fw, world, st, 'Scanned 9')
    bar = system_bar(fw, world)
    full = msg_paint(fw, win)
    canvas = msg_paint(fw, win, 26, world)
    _, dy, w, h = world.at(win)
    assert [t for t, *_ in full.texts] == [t for t, *_ in canvas.texts]
    assert ('widget_paint', bar) in full.arts and ('widget_paint', bar) not in canvas.arts
    assert canvas.fills[0][:4] == (0, 0, w, h)  # the page from its own top
    (mark,), (was,) = canvas.art('flat_msg_note_d'), full.art('flat_msg_note_d')
    assert mark[1] + dy == was[1]  # the screen's place, in the window's rows


USB_LUN = '/sys/kernel/config/usb_gadget/storage_demo/functions/mass_storage.msg/lun.0/file'


def usb_page(fw, world, st, mode=0, **config):
    """USB mode's page as it loads, in g_usbmode mode."""
    theme(fw, **config)
    fw.var('g_usbmode', C.c_ubyte).value = mode
    win = world.window('usbmode_page')
    world.add(win, 'img_usbmode', 'image')
    world.add(win, 'scrlabel_info', 'hscroll_label', box=(20, 200, 335, 30), text='USB Connected')
    ui_load(fw, st, b'usbmode_page', win)
    return win


def test_usb_audio_mode_has_nothing_to_eject(fw, world, st):
    win = usb_page(fw, world, st, mode=1)
    assert world[named(world, win, 'msg_line')].text is None and world.timers == []


@pytest.mark.parametrize('files', [{}, {USB_LUN: b''}])
def test_no_lun_open_yet_is_no_eject(fw, world, st, files):
    """No file: the gadget isn't built; an empty one before it ever read open isn't an eject either."""
    Files(fw, dict(files))
    usb_page(fw, world, st)
    assert [poll(world) for _ in range(3)] == [RET_REPEAT] * 3 and st('usb_lun').value == 0


# Loading a window.

def test_a_loaded_window_is_stock_s_root(fw, world, st):
    theme(fw)
    win = world.window('albums_page')
    assert ui_load(fw, st, b'albums_page', win) == (win, ['albums_page'])
    assert ui_load(fw, st, b'albums_page', 0)[0] == 0


def test_now_playing_loads_its_own_page(fw, world, st):
    theme(fw)
    win = world.window('playing_page')
    _, asked = ui_load(fw, st, b'playing_page', win)
    assert asked[0].endswith('playing_page')  # the set's own copy, if it has one


@pytest.mark.parametrize('name', ['showsn_dialog', 'checkfw_dialog', 'msginfo_dialog'])
def test_a_dialog_s_highlight_is_stock_s(fw, world, st, name):
    theme(fw)
    win = world.window(name, 'dialog', highlight='default(alpha=200)')
    ui_load(fw, st, name.encode(), win)
    assert world[win].props['highlight'] == 'default(alpha=200)'


# The full-screen art (bigcover_page_init).

def test_the_full_screen_art_shows_its_name_then_fades_it(fw, world, st):
    """The name and its shade shown BC_MS, then faded together, BC_STEPS steps BC_STEP_MS apart, to nothing."""
    theme(fw)
    fw.mock('stock_bigcover_trampoline', lambda *_: 4)
    win = world.window('bigcover_page')
    title, shade = world.add(win, 'scrlabel_title', 'hscroll_label'), world.add(win, 'view_shade')
    assert fw.fn('ringnav_bigcover', C.c_int, C.c_void_p, C.c_void_p)(win, 0x55) == 4
    assert (st('bc', C.c_void_p * 3)[:]) == [title, shade, win]

    def shown():
        seen = {}
        for _, a in fw.calls('widget_set_opacity'):
            seen.setdefault(a[0], []).append(a[1])
        return seen
    assert shown() == {title: [255], shade: [255]}
    (_, _, ms), = world.timers
    assert ms == O['BC_MS'] and world.fire(1) == RET_OK  # the wait ends, the steps begin
    (_, _, step), = world.timers[1:]
    while world.fire(2) == RET_REPEAT:
        pass
    steps = shown()[title]
    assert step == O['BC_STEP_MS'] and shown()[shade] == steps and len(steps) == 1 + O['BC_STEPS']
    assert steps == sorted(steps, reverse=True) and len(set(steps)) == len(steps) and steps[-1] == 0
    for gone in world.on(win, EVT_DESTROY):
        gone()
    assert st('bc', C.c_void_p * 3)[:] == [None, None, None]


def test_closing_the_full_screen_art_drops_its_fade(fw, world, st):
    theme(fw)
    fw.mock('stock_bigcover_trampoline', lambda *_: 4)
    win = world.window('bigcover_page')
    world.add(win, 'scrlabel_title', 'hscroll_label'), world.add(win, 'view_shade')
    fw.fn('ringnav_bigcover', C.c_int, C.c_void_p, C.c_void_p)(win, 0x55)
    for gone in world.on(win, EVT_DESTROY):
        gone()
    assert world.removed == [1] and st('bc', C.c_void_p * 3)[:] == [None, None, None]


def test_no_full_screen_art_window_is_stock_s_answer(fw, world):
    theme(fw)
    fw.mock('stock_bigcover_trampoline', lambda *_: 3)
    assert fw.fn('ringnav_bigcover', C.c_int, C.c_void_p, C.c_void_p)(None, 0x55) == 3
    assert world.handlers == [] and world.timers == []


def test_a_set_date_page_is_painted_as_the_time_form(fw, world, st):
    """The slider window with no slider is Set Date's or Set Time's: its own painter, its Save under it."""
    theme(fw)
    win = world.window('manualtime_page')
    st('slider_win', C.c_void_p).value = win
    canvas = Canvas(fw)
    paint_bg(fw, win, canvas)
    assert 'Save' in [t for t, *_ in canvas.texts]


# The theme's boot, at the system bar's load (application_init's first window).

def boot(fw, world, st):
    bar = world.window('system_bar', 'system_bar', top=False)
    fw.mock('stock_ui_load_trampoline', lambda *_: bar)
    load = fw.fn('ringnav_ui_load', C.c_void_p, C.c_char_p, C.c_void_p)
    assert load(b'system_bar', 0) == bar
    return load


def test_a_set_the_boot_can_t_write_stays_set0(fw, world, st):
    theme(fw)
    fw.mock('theme_mprotect', lambda *_: -1)
    boot(fw, world, st)
    assert st('theme_booted').value == 1 and st('geom').value == 0


@in_fork
def test_the_system_bar_s_load_boots_the_theme_s_set_once(fw, world, st, theme_t):
    """In a child: the boot writes the set's values into stock's code pages, which outlive a test here."""
    theme(fw)
    load = boot(fw, world, st)
    assert st('geom').value == theme_t('geom', C.c_ubyte) != 0
    calls = len(fw.calls('theme_mprotect'))
    assert calls and load(b'system_bar', 0)
    assert len(fw.calls('theme_mprotect')) == calls  # once


# Boot may paint Home before the screen is usable: once the list is reachable, it is repainted.

def test_the_first_reachable_list_is_repainted_once(fw, world, st):
    theme(fw)
    bar = system_bar(fw, world)
    win = world.window('era_page')
    rows = world.add(win, 'list', 'scroll_view')
    C.c_ubyte.from_buffer(world[rows].block, O['VIEW_VERTICAL']).value = 1
    paint_bg(fw, bar, Canvas(fw))
    assert (rows, None) not in world.invalid  # the screen isn't usable yet
    fw.var('g_backlight_status', C.c_ubyte).value = 1
    paint_bg(fw, bar, Canvas(fw))
    paint_bg(fw, bar, Canvas(fw))
    assert world.invalid.count((rows, None)) == 1


# Tether's list header (list_head.c, geometry head, list.head.pill): a pill centred 6 px from the screen's top, the
# back mark and the page's title, as wide as they are; the room above the list the window's ground. On the window's
# ground where the toolbar hides, on the toolbar where stock keeps it; the bar paints the pill's top (glass_bar).
HEAD = 14


def head_page(fw, st, world, toolbar=0, list_y=HEAD):
    """Stock's album page under its hidden (or kept) toolbar, its list from list_y."""
    theme(fw)
    st('geom').value = TETHER_SET
    win = world.window('albuminfo_page')
    nav = world.add(win, 'view_navbar', box=(0, 0, 375, HEAD if toolbar else 50))
    world[nav].visible = toolbar
    world.add(nav, 'scrlabel_title', 'hscroll_label', box=(70, 0, 276, 50), text='Blue Train')
    lst = world.add(win, 'list_view', 'list_view', box=(0, list_y, 375, 296 - list_y))
    view = world.add(lst, 'scroll_view', 'scroll_view', box=(0, 0, 375, 600), _ringnav_index=2, _ringnav_count=12)
    return win, nav, view


def head(fw, w):
    canvas = Canvas(fw)
    fw.fn('list_head', None, C.c_void_p, C.c_void_p)(w, canvas.p)
    return canvas


def test_a_list_page_s_header_is_a_pill_of_its_back_mark_and_title(fw, st, world):
    win, nav, view = head_page(fw, st, world)
    canvas = head(fw, win)
    # every image 20 wide, 10 px a character: 15 + 20 + 8 + 101 + 15, centred, 28 high from y 6
    assert canvas.rounded[0][:2] == ((0, 0, 375, HEAD), rgba(0))  # the room above the list cleared
    assert [f[:4] for f in canvas.fills if f[1] == 20] == [(108, 20, 1, 1), (266, 20, 1, 1), (109, 20, 157, 1)]  # ends soft
    assert {y for x, y, w, h, c in canvas.fills if c == rgba(0x161618)} == set(range(6, 34))
    assert [(t, r, c, f) for t, r, c, f in canvas.texts] == [('Blue Train', (151, 6, 101, 28), rgba(0xf5f5f7), ('bold', 15))]
    assert 'flat_head_back' in canvas.loaded.values()
    assert fw.fn('list_head_window', C.c_int, C.c_void_p)(win) == 1
    assert fw.fn('list_pill_foot', C.c_int)() == 35


def test_a_header_cuts_a_long_title_within_the_pill(fw, st, world):
    win, nav, view = head_page(fw, st, world)
    world[world.find(nav, 'scrlabel_title')].text = 'x' * 40
    (text, r, _, _), = head(fw, win).texts
    assert len(text) == 17 and text.endswith('…') and r[2] == 171  # 236 less the ends and the back mark: 178 px
    assert (375 - 229) // 2 + 15 + 28 == r[0]


def test_a_kept_toolbar_draws_the_header_and_its_window_none(fw, st, world):
    win, nav, view = head_page(fw, st, world, toolbar=1)
    assert head(fw, win).texts == []
    assert [t for t, *_ in head(fw, nav).texts] == ['Blue Train']


@pytest.mark.parametrize('geom, list_y', [(0, HEAD), (TETHER_SET, 0)])
def test_no_header_without_the_set_s_or_over_a_page_s_own_top(fw, st, world, geom, list_y):
    win, nav, view = head_page(fw, st, world, list_y=list_y)
    st('geom').value = geom
    canvas = head(fw, win)
    assert canvas.texts == [] and canvas.fills == [] and canvas.rounded == []


def test_tether_s_list_into_is_a_small_quiet_line(fw, bitmaps):
    theme(fw)
    rows = fill(50, 50, CLEAR)
    for y in range(16, 34):
        rows[y][25] = WHITE  # stock's `>`, as a stroke
    bm = bitmaps(fw, rows, flags=OPAQUE)
    image_add(fw, b'list_into', bm)
    inked = {(x, y): p for y, row in enumerate(bm.rows()) for x, p in enumerate(row) if p[3]}
    assert {p[:3] for p in inked.values()} == {(0x6e, 0x6e, 0x73)} and max(p[3] for p in inked.values()) == 255
    xs, ys = {x for x, _ in inked}, {y for _, y in inked}
    assert (min(xs), max(xs), min(ys), max(ys)) == (21, 28, 19, 30)  # 7 x 12 in the middle, the stroke's edges soft
    assert inked[(21, 19)][3] > 0 and (28, 19) not in inked and inked.get((27, 25), (0,) * 4)[3] > 0  # its point at the right
    assert not bm.flags & OPAQUE and bm.padding() == {b'\x5a' * 8}


# Tether's album page (album_page.c, list.album.head): an album's songs under a 96 px card that scrolls with them, no
# Play All row, each song a 46 px row of its number, title and length.
CARD, TRACK = 96, 46


def album_page(fw, st, world, albums=(b'Blue Train', b'Blue Train'), mcl=None, playing=-1):
    """Stock's album page as stock leaves it: Play All's row under the header, the list under it, a row a song (its
    button, the title and artist labels), and the show list its songs; the queue them too, playing one."""
    from test_nav_library_pages import Songs
    theme(fw)
    st('geom').value = TETHER_SET
    win = world.window('albuminfo_page')
    bar = world.add(win, 'view_navbar_allplay', box=(0, HEAD, 375, 50))
    lst = world.add(win, 'list_view', 'list_view', box=(0, HEAD + 50, 375, 296 - HEAD - 50))
    view = world.add(lst, 'scroll_view', 'scroll_view', box=(0, 0, 375, 210))
    songs, rows = Songs(), []
    for i, album in enumerate(albums):
        item = world.add(view, f'row{i}', 'list_item', box=(0, 52 * i, 375, 52))
        button = world.add(item, 'button', 'button', box=(0, 0, 375, 52))
        info = world.add(button, 'view_info', box=(0, 0, 200, 52))
        world.add(info, 'labeltrack', 'hscroll_label', box=(0, 4, 197, 24), text=f'Song {i + 1}')
        world.add(info, 'labelartist', 'hscroll_label', box=(0, 28, 197, 16), text='Coltrane')
        rows.append(item)
    deques = Deques(fw)
    records = [songs(b'/m/A/%02d.flac' % i, b'Song', b'John Coltrane', album) for i, album in enumerate(albums)]
    fw.var('fw_ctx_p_deque_showlist', C.c_ulong).value = deques.new(records)
    if mcl is not None and playing >= 0:
        fw.var('fw_ctx_mcl_pdeqplaylist', C.c_ulong).value = deques.new(records)
        mcl.pos = playing
    fw._songs = songs  # held while the test runs
    return win, bar, lst, view, rows


def album_layout(fw, lst, view, after):
    fw.fn('album_layout', None, C.c_void_p, C.c_void_p, C.c_int)(lst, view, after)


def test_an_album_s_songs_lose_play_all_and_sit_under_the_card(fw, st, world):
    win, bar, lst, view, rows = album_page(fw, st, world)
    album_layout(fw, lst, view, 0)
    assert not world[bar].visible and world.at(lst)[1:4:2] == (HEAD, 296 - HEAD)
    assert struct.unpack_from('<i', world[lst].block, O['ROW_HEIGHT'])[0] == TRACK
    for i, row in enumerate(rows):  # stock's layout stacks them at its item height
        world.box(row, 0, TRACK * i, 375, TRACK)
    struct.pack_into('<i', world[view].block, O['VIEW_CONTENT_H'], 2 * TRACK)
    album_layout(fw, lst, view, 1)
    assert [world.at(r)[1] for r in rows] == [CARD, CARD + TRACK]
    assert struct.unpack_from('<i', world[view].block, O['VIEW_CONTENT_H'])[0] == CARD + 2 * TRACK


def test_a_list_of_more_albums_keeps_stock_s_page(fw, st, world):
    win, bar, lst, view, rows = album_page(fw, st, world, albums=(b'A', b'B'))
    album_layout(fw, lst, view, 0)
    album_layout(fw, lst, view, 1)
    assert world[bar].visible and world.at(lst)[1] == HEAD + 50 and [world.at(r)[1] for r in rows] == [0, 52]
    assert struct.unpack_from('<i', world[lst].block, O['ROW_HEIGHT'])[0] == 0
    fw.fn('album_row_layout', None, C.c_void_p)(world.find(rows[0], 'button'))
    assert world[world.find(rows[0], 'labelartist')].visible


def test_an_album_s_row_is_its_number_title_and_no_artist(fw, st, world, mcl):
    win, bar, lst, view, rows = album_page(fw, st, world, mcl=mcl, playing=1)
    album_layout(fw, lst, view, 0)
    for i, row in enumerate(rows):
        world.box(row, 0, CARD + TRACK * i, 375, TRACK)
        world.box(world.find(row, 'button'), 0, 0, 375, TRACK)
        fw.fn('album_row_layout', None, C.c_void_p)(world.find(row, 'button'))
    title = world.find(rows[0], 'labeltrack')
    assert not world[world.find(rows[0], 'labelartist')].visible
    assert world.at(world.find(rows[0], 'view_info')) == (54, 0, 375 - 24 - 36 - 12 - 54, TRACK)
    assert world.at(title) == (0, (TRACK - 24) // 2, 375 - 24 - 36 - 12 - 54, 24)
    canvas = Canvas(fw)
    fw.fn('album_paint', None, C.c_void_p, C.c_void_p)(rows[0], canvas.p)
    assert [(t, r, c) for t, r, c, _ in canvas.texts] == [('1', (20, 0, 22, TRACK), rgba(0x6e6e73))]
    canvas = Canvas(fw)
    fw.fn('album_paint', None, C.c_void_p, C.c_void_p)(rows[1], canvas.p)  # the playing one: the EQ mark
    assert canvas.texts == [] and [(r, radius) for r, _, radius in canvas.rounded] == [
        ((24, 21, 3, 8), 1), ((29, 17, 3, 12), 1), ((35, 23, 3, 6), 1)]
    assert [world[world.find(r, 'labeltrack')].props['_q2_now'] for r in rows] == [0, 1]  # its title in the accent
    mcl.pos = 0  # the next song: the list is drawn again whole, from a timer, as stock restyles only the titles
    fw.fn('album_paint', None, C.c_void_p, C.c_void_p)(rows[0], Canvas(fw).p)
    (fn, _, ms), = world.timers
    assert ms == 0 and world.fire(1) == RET_OK and world.invalid == [(view, None)]


def test_an_album_s_card_names_it_and_counts_its_songs(fw, st, world):
    win, bar, lst, view, rows = album_page(fw, st, world)
    album_layout(fw, lst, view, 0)
    canvas = Canvas(fw)
    fw.fn('album_paint', None, C.c_void_p, C.c_void_p)(view, canvas.p)
    texts = [(t, r, c, f) for t, r, c, f in canvas.texts]
    h = 20 + 3 + 17 + 3 + 14
    top = (CARD - h) // 2
    assert texts == [('Blue Train', (104, top, 101, 20), rgba(0xf5f5f7), ('bold', 17)),
                     ('John Coltrane', (104, top + 23, 131, 17), rgba(0xa1a1a6), (None, 14)),
                     ('2 songs · FLAC', (104, top + 43, 141, 14), rgba(0x6e6e73), (None, 12))]
    struct.pack_into('<i', world[view].block, O['SCROLL_Y'], CARD)  # scrolled off
    canvas = Canvas(fw)
    fw.fn('album_paint', None, C.c_void_p, C.c_void_p)(view, canvas.p)
    assert canvas.texts == []
