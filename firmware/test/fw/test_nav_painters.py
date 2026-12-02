"""src/ui/core/navigation.c's painters and settings rows, with the scheme (now theme_engine.c's) and a row
action's confirm (now playlists.c's): the marquee's lull, the confirm and the toast, the selection and the
scrollbar, ringnav_paint, the settings pages' rows and Quick Settings, the tag and scan hooks, the lyrics'
follow and the status bar's play state.

The widgets are a small AWTK of their own (Ui): each a zeroed block whose box and parent the C reads
by offset, its type, name, props, text and children answered by the stubs; the canvas (Canvas) keeps
what was drawn, pixel by pixel, in the colours the C set."""
import contextlib
import ctypes as C
import random
import re
import struct
import typing

import pytest

import host
from conftest import NAVIGATION_SOURCE, O, POD, c_enum, pod_value, Deques, Files, claim, high_halves, libc, rgba, ui_name, opus

STRINGS = dict(re.findall(r'^#define (\w+) "([^"]*)"', (host.ROOT/'stock/demo/offsets.inc').read_text(), re.M))
BT_GLYPH = STRINGS['BT_GLYPH']

W_X, W_Y, W_W, W_H, W_PARENT, W_EMITTER = O['W_X'], O['W_Y'], O['W_W'], O['W_H'], O['W_PARENT'], O['W_EMITTER']
EVT_CLICK, EVT_DESTROY = O['EVT_CLICK'], O['EVT_DESTROY']
CANVAS_X, CANVAS_Y, CANVAS_LCD = O['CANVAS_X'], O['CANVAS_Y'], O['CANVAS_LCD']
LCD_FILL, LCD_STROKE = O['LCD_FILL_COLOR'], O['LCD_STROKE_COLOR']
THEMES = [host.tools_theme.builtin()]  # the one theme, Tether
TETHER = 0
SETS = host.tools_theme.geometry_sets(THEMES[TETHER])  # boot_values' rows: st.geom indexes them
TETHER_SET = SETS.index(host.tools_theme.geometry(THEMES[TETHER]))  # the set theme_boot writes


def i32(v):
    return C.c_int(v).value


def wide(s):
    return [ord(ch) for ch in s]


def bright(c):
    """A colour's channels summed, in either byte order: which of two is the darker."""
    return sum(c >> s & 255 for s in (0, 8, 16))


SETTING = c_enum('SETTING_SHORTCUT')  # Display's rows, st.setting_label's slots


class Node:
    """A widget: a zeroed block the C reads its box (+0) and parent (+0x48) from, and what the stubs answer."""
    def __init__(self, kind, parent, box, name):
        self.block = C.create_string_buffer(0x200)
        self.addr = C.addressof(self.block)
        self.kind, self.name, self.parent = kind, name, parent
        self.props: dict = {}
        self.children: list = []
        self.visible = 1
        self.text: list = []
        self.wide = None
        self.handlers: list = []
        self.items: list = []
        self.emitter = C.create_string_buffer(8)
        self.move(*box)
        struct.pack_into('<Q', self.block, W_PARENT, parent.addr if parent else 0)

    def move(self, x, y, w, h):
        struct.pack_into('<iiii', self.block, W_X, x, y, w, h)

    @property
    def box(self):
        return struct.unpack_from('<iiii', self.block, W_X)

    def int_at(self, offset):
        return C.c_int.from_address(self.addr + offset)

    def byte_at(self, offset):
        return C.c_ubyte.from_address(self.addr + offset)

    def clickable(self, ctx=0):
        """An EVT_CLICK on its emitter (V1.36: emitter @0x60, its first item, type @8, next @0x20)."""
        item = C.create_string_buffer(0x28)
        struct.pack_into('<Q', item, 0, ctx)
        struct.pack_into('<i', item, O['EMIT_TYPE'], EVT_CLICK)
        if self.items:
            struct.pack_into('<Q', self.items[-1], O['EMIT_NEXT'], C.addressof(item))
        else:
            struct.pack_into('<Q', self.emitter, 0, C.addressof(item))
            struct.pack_into('<Q', self.block, W_EMITTER, C.addressof(self.emitter))
        self.items.append(item)
        return self

    def child(self, name):
        return next(c for c in self.walk() if c.name == name)

    def walk(self):
        for c in self.children:
            yield c
            yield from c.walk()

    def __repr__(self):
        return f'<{self.kind} {self.name!r} {self.box}>'


class Ui:
    """AWTK's widget calls over Nodes; the window manager's top window is top."""
    CREATE = {'list_item_create': 'list_item', 'button_create': 'button', 'image_create': 'image',
              'hscroll_label_create': 'hscroll_label', 'label_create': 'label', 'scroll_view_create': 'scroll_view'}

    def __init__(self, fw):
        self.fw = fw
        self.nodes: dict = {}
        self.cstr: dict = {}
        self.wm = self.add('window_manager', None)
        self.top: typing.Any = None  # the top window, a Node
        self.pressed = 0  # the pointer's down: window_manager_get_pointer_pressed
        m = fw.mock
        m('window_manager', lambda *_: self.wm.addr)
        m('window_manager_get_top_window', lambda *_: self.top.addr if self.top else 0)
        m('window_manager_get_pointer_pressed', lambda *_: self.pressed)
        m('widget_get_type', lambda w, *_: self.c(self.nodes[w].kind) if w in self.nodes else 0)
        m('widget_get_prop_str', self.prop_str)
        m('widget_get_prop_int', self.prop_int)
        m('widget_get_prop_bool', lambda w, name, default, *_: i32(default))
        m('widget_set_prop_int', lambda w, name, v, *_: self.nodes[w].props.__setitem__(C.string_at(name).decode(), i32(v)))
        m('widget_set_prop_str', lambda w, name, v, *_: self.nodes[w].props.__setitem__(C.string_at(name).decode(), C.string_at(v).decode()))
        m('widget_count_children', lambda w, *_: len(self.nodes[w].children) if w in self.nodes else 0)
        m('widget_get_child', lambda w, i, *_: self.nodes[w].children[i & 0xffffffff].addr
          if w in self.nodes and (i & 0xffffffff) < len(self.nodes[w].children) else 0)
        m('widget_lookup', self.lookup)
        m('widget_lookup_by_type', self.lookup_by_type)
        m('widget_get_visible', lambda w, *_: self.nodes[w].visible if w in self.nodes else 0)
        m('widget_set_visible', lambda w, v, *_: setattr(self.nodes[w], 'visible', int(bool(i32(v)))))
        m('widget_move_resize', lambda w, x, y, ww, h, *_: self.nodes[w].move(i32(x), i32(y), i32(ww), i32(h)))
        m('widget_resize', lambda w, ww, h, *_: self.nodes[w].move(*self.nodes[w].box[:2], i32(ww), i32(h)))
        m('widget_get_text', self.get_text)
        m('widget_set_text', self.set_wide)
        m('widget_set_text_utf8', lambda w, s, *_: self.set_text(self.nodes[w], C.string_at(s).decode()))
        m('widget_get_text_utf8', self.get_utf8)
        m('image_base_set_image', lambda w, s, *_: self.nodes[w].props.__setitem__('image', C.string_at(s).decode()))
        m('widget_set_name', lambda w, s, *_: setattr(self.nodes[w], 'name', C.string_at(s).decode()))
        m('widget_use_style', lambda w, s, *_: self.nodes[w].props.__setitem__('style', C.string_at(s).decode()))
        m('widget_destroy', self.destroy)
        m('widget_destroy_children', lambda w, *_: [self.destroy(c.addr) for c in list(self.nodes[w].children)] and 0)
        m('widget_restack', self.restack)
        m('widget_on', self.on)
        for name, kind in self.CREATE.items():
            m(name, lambda parent, x, y, w, h, *_, kind=kind: self.add(kind, self.nodes[parent], (i32(x), i32(y), i32(w), i32(h))).addr)

    def c(self, s):
        if s is None:
            return 0
        if s not in self.cstr:
            self.cstr[s] = C.create_string_buffer(s.encode())
        return C.addressof(self.cstr[s])

    def add(self, kind, parent, box=(0, 0, 0, 0), name='', **props):
        node = Node(kind, parent, box, name)
        node.props.update(props)
        self.nodes[node.addr] = node
        if parent:
            parent.children.append(node)
        return node

    def window(self, name, box=(0, 0, 375, 320), kind='window', top=True):
        win = self.add(kind, self.wm, box, name)
        if top:
            self.top = win
        return win

    def prop_str(self, w, name, default, *_):
        node, key = self.nodes.get(w), C.string_at(name).decode()
        if node is None:
            return default
        if key == 'name':
            return self.c(node.name)
        value = node.props.get(key)
        return self.c(value) if isinstance(value, str) else default

    def prop_int(self, w, name, default, *_):
        node = self.nodes.get(w)
        value = node.props.get(C.string_at(name).decode()) if node else None
        return value if isinstance(value, int) else i32(default)

    def lookup_by_type(self, w, kind, recursive, *_):
        node, key = self.nodes.get(w), C.string_at(kind).decode()
        if node is None:
            return 0
        found = node.walk() if i32(recursive) else iter(node.children)
        return next((c.addr for c in found if c.kind == key), 0)

    def lookup(self, w, name, recursive, *_):
        node, key = self.nodes.get(w), C.string_at(name).decode()
        if node is None:
            return 0
        found = node.walk() if i32(recursive) else iter(node.children)
        return next((c.addr for c in found if c.name == key), 0)

    def set_text(self, node, s):
        node.text = wide(s)
        node.wide = (C.c_uint * (len(node.text) + 1))(*node.text)

    def get_text(self, w, *_):
        node = self.nodes.get(w)
        return C.addressof(node.wide) if node is not None and node.wide is not None else 0

    def get_utf8(self, w, out, size, *_):
        text = self.text(self.nodes[w]).encode()[:i32(size) - 1] if w in self.nodes else b''
        C.memmove(out, text + b'\0', len(text) + 1)
        return 0

    def set_wide(self, w, s, *_):
        chars = []
        while s and (ch := C.c_uint.from_address(s + 4 * len(chars)).value):
            chars.append(ch)
        self.set_text(self.nodes[w], ''.join(map(chr, chars)))

    def destroy(self, w, *_):
        node = self.nodes[w]
        node.parent.children.remove(node)

    def restack(self, w, index, *_):
        node = self.nodes[w]
        siblings = node.parent.children
        siblings.remove(node)
        siblings.insert(min(i32(index), len(siblings)), node)

    def on(self, w, event, fn, ctx, *_):
        node = self.nodes[w]
        node.handlers.append((i32(event), fn, ctx))
        if i32(event) == EVT_CLICK:
            node.clickable(ctx)
        return len(node.handlers)

    def fire(self, node, event, data=0):
        """node's handlers for event, as AWTK calls them: (ctx, event)."""
        return [C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_void_p)(fn)(own, data) for kind, fn, own in node.handlers if kind == event]

    def handled(self, node, fn):
        """The contexts node's handlers that are fn were given."""
        return [own for _, f, own in node.handlers if f == fn]

    def text(self, node):
        return ''.join(map(chr, node.text))


class Canvas:
    """A canvas and its lcd: the fill as the C sets it (lcd's fill too, as stock's setter does), every
    rect and row it fills into px, clipped as stock clips, rounded boxes and text as drawn."""
    def __init__(self, fw, x=0, y=0, clip=(0, 0, 375, 320), fill=0xff0a0b0c, stroke=0xff0d0e0f, char_w=10):
        self.block, self.lcd = C.create_string_buffer(0x100), C.create_string_buffer(0x200)
        self.addr = C.addressof(self.block)
        struct.pack_into('<ii', self.block, CANVAS_X, x, y)
        struct.pack_into('<Q', self.block, CANVAS_LCD, C.addressof(self.lcd))
        struct.pack_into('<II', self.lcd, LCD_FILL, fill, stroke)
        self.start = (fill, stroke)
        self.clip = list(clip)
        self.char_w = char_w  # every character this wide: a text's width is its length's
        self.px: dict = {}
        self.rects: list = []
        self.boxes: list = []
        self.frames: list = []
        self.texts: list = []
        self.icons: list = []
        self.images: list = []
        self.art: dict = {}  # the theme images widget_load_image finds: name -> (width, height)
        self.text_color = 0
        m = fw.mock
        m('canvas_set_fill_color', lambda c, color, *_: struct.pack_into('<I', self.lcd, LCD_FILL, color & 0xffffffff))
        m('canvas_set_stroke_color', lambda c, color, *_: struct.pack_into('<I', self.lcd, LCD_STROKE, color & 0xffffffff))
        m('canvas_set_text_color', lambda c, color, *_: setattr(self, 'text_color', color & 0xffffffff))
        m('canvas_fill_rect', lambda c, x, y, w, h, *_: self.fill_rect(i32(x), i32(y), i32(w), i32(h)))
        m('canvas_stroke_rect', lambda c, x, y, w, h, *_: self.frames.append(((i32(x), i32(y), i32(w), i32(h)), self.stroke, 0)))
        m('canvas_fill_rounded_rect', self.rounded)
        m('canvas_stroke_rounded_rect', lambda c, r, _, color, radius, *rest: self.stroke_round(r, color, radius))
        m('canvas_get_clip_rect', lambda c, out, *_: C.memmove(out, struct.pack('<4i', *self.clip), 16) and 0)
        m('canvas_set_clip_rect', lambda c, r, *_: setattr(self, 'clip', list(struct.unpack('<4i', C.string_at(r, 16)))))
        m('canvas_measure_text', lambda c, s, n, *_: float(self.char_w * (n & 0xffffffff)))
        m('canvas_draw_text_in_rect', self.draw_text)
        m('canvas_draw_icon', lambda c, bitmap, x, y, *_: self.icons.append((struct.unpack('<II', C.string_at(bitmap, 8)), i32(x), i32(y))))
        m('canvas_draw_image', lambda c, bitmap, src, dst, *_: self.images.append(struct.unpack('<4i', C.string_at(dst, 16))))
        m('widget_load_image', self.load_image)

    @property
    def fill(self):
        return struct.unpack_from('<I', self.lcd, LCD_FILL)[0]

    @property
    def stroke(self):
        return struct.unpack_from('<I', self.lcd, LCD_STROKE)[0]

    def fill_rect(self, x, y, w, h):
        self.rects.append(((x, y, w, h), self.fill))
        cx, cy, cw, ch = self.clip
        for yy in range(max(y, cy), min(y + h, cy + ch)):
            for xx in range(max(x, cx), min(x + w, cx + cw)):
                self.px[xx, yy] = self.fill

    def rounded(self, c, r, _, color, radius, *rest):
        """A rounded box, painted as its rect; it leaves the fill alone, as stock's vgcanvas does."""
        box, ink = struct.unpack('<4i', C.string_at(r, 16)), C.c_uint.from_address(color).value
        self.boxes.append((box, ink, i32(radius)))
        saved = self.fill
        struct.pack_into('<I', self.lcd, LCD_FILL, ink)
        self.fill_rect(*box)
        self.rects.pop()
        struct.pack_into('<I', self.lcd, LCD_FILL, saved)
        return 0

    def stroke_round(self, r, color, radius):
        self.frames.append((struct.unpack('<4i', C.string_at(r, 16)), C.c_uint.from_address(color).value, i32(radius)))
        return 0

    def draw_text(self, c, s, n, r, *_):
        chars = [C.c_uint.from_address(s + 4 * i).value for i in range(n & 0xffffffff)]
        self.texts.append((''.join(map(chr, chars)), struct.unpack('<4i', C.string_at(r, 16)), self.text_color))
        return 0

    def load_image(self, w, name, bitmap, *_):
        size = self.art.get(C.string_at(name).decode())
        if size is None:
            return 1
        C.memmove(bitmap, struct.pack('<II', *size), 8)
        return 0

    def restored(self):
        """Whether the painter left the fill and stroke as it found them."""
        return (self.fill, self.stroke) == self.start

    def row(self, y, x0=0, x1=375):
        return [self.px.get((x, y)) for x in range(x0, x1)]


class Settings:
    """config.ini through toolsReadConfig: a key's value, or the default; written keys as toolsWriteConfig
    and write_int_config left them."""
    def __init__(self, fw, **values):
        self.values = {k.encode(): v for k, v in values.items()}
        self.written: list = []
        fw.mock('toolsReadConfig', self.read)
        fw.mock('write_int_config', lambda v, section, key, *_: self.written.append((C.string_at(key).decode(), i32(v))))
        fw.mock('toolsWriteConfig', lambda path, section, key, v, *_: self.written.append((C.string_at(key).decode(), C.string_at(v))))

    def read(self, path, section, key, out, default, *_):
        value = self.values.get(C.string_at(key), C.string_at(default))
        if value or C.string_at(key) in self.values:
            C.memmove(out, value + b'\0', len(value) + 1)


def strings(fw):
    fw.mock('tk_str_start_with', lambda s, prefix, *_: C.string_at(s).startswith(C.string_at(prefix)))


def theme(fw, **values):
    """config.ini's [IPOD] values, read as accent() reads them."""
    settings = Settings(fw, **values)
    fw.fn('accent', C.c_int)()
    return settings


def g(fw, name, value=None):
    """One of stock's byte globals."""
    v = fw.var(name, C.c_ubyte)
    if value is not None:
        v.value = value
    return v.value


# The genre's strcpy: whole " / " entries within 0x7f bytes, or whole characters of one too long.
def kept_as_the_genre(joined, out):
    """Whether out is what the comment over ringnav_genre_copy keeps of joined: asserted, a property
    at a time."""
    assert joined.startswith(out) and len(out) <= 0x7f
    out.decode()  # whole characters
    rest, first = joined[len(out):], joined.split(b' / ')[0]
    if len(first) > 0x7f:  # the first entry alone is too long: as many of its whole characters as fit
        lead = rest[0]
        size = 1 if lead < 0x80 else 2 if lead >> 5 == 6 else 3 if lead >> 4 == 14 else 4
        assert len(out) + size > 0x7f
    else:  # whole entries: it ends on a boundary, and the next whole entry would pass 0x7f
        assert not rest or rest.startswith(b' / ')
        if rest:
            assert len(out) + 3 + len(rest[3:].split(b' / ')[0]) > 0x7f
    return True


@pytest.mark.parametrize('joined, kept', [
    (b'Rock', b'Rock'), (b'Rock / Pop', b'Rock / Pop'), (b'', b''),
    (b'a' * 100 + b' / ' + b'b' * 30, b'a' * 100),
    (b'a' * 0x7f, b'a' * 0x7f), (b'a' * 0x80, b'a' * 0x7f),
    (('é' * 100).encode(), ('é' * 63).encode()),  # one too long: 126 bytes of whole characters
    (b'x' * 60 + b' / ' + b'y' * 64, b'x' * 60 + b' / ' + b'y' * 64),
    (b'x' * 60 + b' / ' + b'y' * 65, b'x' * 60),
    (b' / ' + b'z' * 200, b''),  # the ponytail: an empty first entry before one too long
    (b'Rock/Pop; Jazz', b'Rock/Pop; Jazz'),
])
def test_genre_copy(fw, joined, kept):
    dst = (C.c_char * 0x80)()
    back = fw.fn('ringnav_genre_copy', C.c_void_p, C.c_void_p, C.c_char_p)(dst, joined)
    assert back == C.addressof(dst) and dst.value == kept and len(kept) <= 0x7f


def test_genre_copy_any_tag(fw):
    """Whole entries, never past 0x7f bytes, never inside a UTF-8 character, and no shorter than
    those rules make it."""
    copy = fw.fn('ringnav_genre_copy', C.c_void_p, C.c_void_p, C.c_void_p)
    calloc = fw.fn('calloc', C.c_void_p, C.c_size_t, C.c_size_t)
    free = fw.fn('free', None, C.c_void_p)
    rng = random.Random(0x6e7e)
    pieces = [b'Rock', b'Hip-Hop', b' / ', b'/', b' ', 'é'.encode(), '音楽'.encode(), '\U0001f3b8'.encode(), b'x' * 40]
    for _ in range(1500):
        joined = b''.join(rng.choice(pieces) for _ in range(rng.randrange(0, 30)))
        src, dst = calloc(len(joined) + 1, 1), calloc(0x80, 1)
        C.memmove(src, joined, len(joined))
        copy(dst, src)
        assert kept_as_the_genre(joined, C.string_at(dst)), joined
        free(src), free(dst)


# The marquee's lull: each pass of a looping label ends here, on its end or (yoyo) its way back.
HOLD, PASSES = O['MARQUEE_HOLD_MS'], O['MARQUEE_PASSES']
LULL = C.CFUNCTYPE(C.c_int, C.c_void_p)


class Lull:
    """ringnav_hscroll_lull's timer, fired as stock's timer manager would, over stock's own lull callback."""
    def __init__(self, fw, label, loop=1, yoyo=0, answer=8):
        self.fw, self.label, self.seen = fw, label, []
        label.byte_at(O['HSCROLL_LOOP']).value, label.byte_at(O['HSCROLL_YOYO']).value = loop, yoyo
        self.timers: list = []
        fw.mock('widget_add_timer', lambda w, fn, ms, *_: self.timers.append((w, fn, i32(ms))) or 41)
        self.stock = LULL(lambda info: self.seen.append(len(fw.calls('hscroll_label_set_xoffset'))) or answer)
        self.info = C.create_string_buffer(0x30)
        struct.pack_into('<Q', self.info, O['TIMER_CTX'], label.addr)
        fw.fn('ringnav_hscroll_lull', C.c_uint, C.c_void_p, C.c_void_p, C.c_uint)(label.addr, C.cast(self.stock, C.c_void_p), 3000)

    def end(self):
        return LULL(self.timers[-1][1])(C.addressof(self.info))


@pytest.mark.parametrize('loop, yoyo, ms', [(1, 0, HOLD), (0, 0, HOLD), (0, 1, HOLD), (1, 1, 0)])
def test_a_lull_holds_the_end_unless_a_yoyo_turns_there(fw, loop, yoyo, ms):
    """Stock's 2000 or 3000 ms lull gives way to MARQUEE_HOLD_MS; a looping yoyo label holds its
    turn with its start's delay, so its lull is none."""
    ui = Ui(fw)
    lull = Lull(fw, ui.add('hscroll_label', None), loop, yoyo)
    assert [(w, ms) for w, _, ms in lull.timers] == [(lull.label.addr, ms)]


def test_a_pass_ends_back_on_the_start_and_stock_restarts_it(fw):
    ui = Ui(fw)
    lull = Lull(fw, ui.add('hscroll_label', None), answer=8)
    assert lull.end() == 8
    # the start is back before stock's callback restarts the label, so its delay holds there
    assert [c[1][:2] for c in fw.calls('hscroll_label_set_xoffset')] == [(lull.label.addr, 0)]
    assert lull.seen == [1] and not fw.calls('hscroll_label_stop')


def test_a_yoyo_pass_turns_on_its_end(fw):
    ui = Ui(fw)
    lull = Lull(fw, ui.add('hscroll_label', None), yoyo=1)
    lull.end()
    assert lull.seen == [0] and not fw.calls('hscroll_label_set_xoffset')


def test_a_label_that_doesnt_loop_stops_on_its_start(fw):
    ui = Ui(fw)
    label = ui.add('hscroll_label', None)
    label.int_at(O['HSCROLL_TIMER']).value = 41
    lull = Lull(fw, label, loop=0)
    assert lull.end() == 7  # RET_REMOVE: this firing timer is the one stopped
    assert label.int_at(O['HSCROLL_TIMER']).value == 0 and lull.seen == []
    assert [c[1][0] for c in fw.calls('hscroll_label_stop')] == [label.addr]


def library(fw, ui, rows=4, pitch=48, name='localmusic_page', titles=None):
    """A lit, usable screen: a Library-style page over a vertical scroll_view of tappable rows, each a
    list_item holding a button and its title's hscroll_label. Returns the view and the buttons."""
    for flag, value in (('g_backlight_status', 1), ('g_usblink_status', 0), ('g_poweroff_state', 0)):
        g(fw, flag, value)
    win = ui.window(name)
    view = ui.add('scroll_view', win, (0, 26, 375, 294), 'scroll_view_list')
    view.byte_at(O['VIEW_VERTICAL']).value = 1
    view.int_at(O['VIEW_CONTENT_H']).value = rows * pitch
    buttons = []
    for i in range(rows):
        item = ui.add('list_item', view, (0, i * pitch, 375, pitch))
        button = ui.add('button', item, (20, 0, 335, pitch), f'row{i}').clickable()
        label = ui.add('hscroll_label', button, (10, 0, 260, pitch), f'title{i}')
        ui.set_text(label, titles[i] if titles else f'Row {i}')
        buttons.append(button)
    return view, buttons


def test_the_selected_rows_title_scrolls_its_passes_then_rests(fw, st):
    ui = Ui(fw)
    view, rows = library(fw, ui)
    label = rows[1].children[0]
    st('sel_w', C.c_void_p).value, st('sel_row').value = view.addr, 1
    st('marq_row', C.c_void_p).value, st('marq_id').value = rows[1].addr, 1
    st('marq_label', C.c_void_p).value = label.addr
    lull = Lull(fw, label)
    for passes in range(1, PASSES + 1):
        lull.end()
        assert st('marq_passes').value == passes
        assert bool(fw.calls('hscroll_label_stop')) == (passes == PASSES)
    # the last pass gives the label back its ellipsis: only_focus again, and no longer the marquee's
    assert [c[1][:2] for c in fw.calls('hscroll_label_set_only_focus')] == [(label.addr, 1)]
    assert st('marq_label', C.c_void_p).value is None


@pytest.mark.parametrize('lit, moved', [(0, 0), (1, 1)])
def test_a_marquee_off_its_row_or_screen_ends_with_the_pass(fw, st, lit, moved):
    """A dark screen, or a selection moved to another row, stops it at once, and the next paint with a
    selection starts over (marq_row 0)."""
    ui = Ui(fw)
    view, rows = library(fw, ui)
    g(fw, 'g_backlight_status', lit)
    label = rows[1].children[0]
    st('sel_w', C.c_void_p).value, st('sel_row').value = view.addr, 2 if moved else 1
    st('marq_row', C.c_void_p).value, st('marq_id').value = rows[1].addr, 1
    st('marq_label', C.c_void_p).value = label.addr
    Lull(fw, label).end()
    assert st('marq_row', C.c_void_p).value is None and st('marq_label', C.c_void_p).value is None
    assert [c[1][0] for c in fw.calls('hscroll_label_stop')] == [label.addr]


# The theme's scrollbar: a thumb alone, drawn after a list's children (ringnav_paint).
class Lists:
    """A list_view holding its scroll_view (or a table's client) and stock's scroll_bar_m, under Tether's thumb
    on its own set: the list's top at screen row y, under the bar."""
    def __init__(self, fw, st, y=24, h=296, content=1200, value=0, table=0):
        self.ui, self.fw = Ui(fw), fw
        theme(fw)
        st('geom').value = TETHER_SET
        self.T, self.content = THEMES[TETHER], content
        s = SETS[TETHER_SET]
        band = s.bar + s.list_end - y  # list.chin: the rows above the band, where whole rows end
        self.shown = band if 0 < band < h else h
        win = self.ui.window('allmusic_page')
        self.list = self.ui.add('list_view', win, (0, y, 375, h))
        client = self.ui.add('table_client' if table else 'scroll_view', self.list, (0, 0, 375, h))
        client.int_at(O['VIEW_CONTENT_H']).value = content
        fw.mock('table_client_get_virtual_h', lambda *_: content)
        self.bar = self.ui.add('scroll_bar_m', self.list, (369, 0, 6, h))
        self.bar.int_at(O['BAR_MAX']).value = 1000 if table else content  # a table's bar: an asset's 1000
        self.bar.int_at(O['BAR_VALUE']).value = value
        self.canvas = Canvas(fw, y=y)

    def paint(self):
        self.fw.fn('ringnav_paint', C.c_int, C.c_void_p, C.c_void_p)(self.list.addr, self.canvas.addr)
        return sorted(self.canvas.px)

    def track(self):
        """The screen rows the thumb travels, in the list's own rows."""
        y, h = struct.unpack_from('<i', self.canvas.block, CANVAS_Y)[0], self.list.box[3]
        return max(y, self.T['sb_top']) - y, min(y + h, self.T['sb_bottom']) - y

    def length(self):
        """The thumb's length: the shown rows' share of the track, never under sb_min."""
        top, bottom = self.track()
        return min(max((bottom - top) * self.shown // self.content, self.T['sb_min']), bottom - top)


def thumb_box(pixels):
    xs, ys = [x for x, _ in pixels], [y for _, y in pixels]
    return min(xs), min(ys), max(xs) + 1, max(ys) + 1


def test_the_thumb_sits_at_the_lists_right_edge_and_starts_at_the_tracks_top(fw, st):
    lists = Lists(fw, st)
    x0, y0, x1, y1 = thumb_box(lists.paint())
    top, bottom = lists.track()
    T = lists.T
    assert (x0, x1) == (375 - T['sb_right'] - T['sb_w'], 375 - T['sb_right'])
    assert y0 == top and y1 - y0 == (bottom - top) * lists.shown // 1200  # the shown rows' share of the content
    assert lists.canvas.restored()


def test_the_thumb_ends_at_the_tracks_bottom_at_the_lists_end(fw, st):
    lists = Lists(fw, st, value=1200)
    _, y0, _, y1 = thumb_box(lists.paint())
    assert y1 == lists.track()[1]


@pytest.mark.parametrize('value', [-50, 0, 300, 906, 1200, 5000])
def test_the_thumb_moves_with_the_list_and_stays_on_its_track(fw, st, value):
    """Under the chin the thumb is where the band's top is: the scrolled share of the whole track."""
    lists = Lists(fw, st, value=value)
    _, y0, _, y1 = thumb_box(lists.paint())
    top, bottom = lists.track()
    length, at = y1 - y0, max(0, min(value, 1200))
    assert top <= y0 and y1 <= bottom and length == lists.length()
    assert y0 == top + min((bottom - top) * at // 1200, bottom - top - length)


def test_a_long_list_keeps_the_thumbs_least_length(fw, st):
    lists = Lists(fw, st, content=100000)
    _, y0, _, y1 = thumb_box(lists.paint())
    assert y1 - y0 == lists.T['sb_min']


def test_a_list_that_fits_has_no_thumb(fw, st):
    lists = Lists(fw, st, content=296)
    assert lists.paint() == []


def test_a_table_measures_by_its_virtual_height(fw, st):
    """Before its first scroll a table's bar holds an asset's 1000: the client's height counts."""
    lists = Lists(fw, st, content=2000, table=1)
    _, y0, _, y1 = thumb_box(lists.paint())
    top, bottom = lists.track()
    assert y1 - y0 == (bottom - top) * lists.shown // 2000 > lists.T['sb_min']


def test_a_list_under_the_bar_keeps_the_thumb_below_it(fw, st):
    """The track's ends are screen rows: a list from the top of the screen starts its thumb at sb_top."""
    lists = Lists(fw, st, y=0, h=320)
    _, y0, _, _ = thumb_box(lists.paint())
    assert y0 == lists.T['sb_top']


def test_the_thumb_is_the_themes_colour(fw, st):
    lists = Lists(fw, st)
    assert {c & 0xffffff for c in (lists.canvas.px[p] for p in lists.paint())} == {rgba(lists.T['sb_thumb']) & 0xffffff}  # its round ends blended


# The status bar's play state (ringnav_showface, each second).
class Bar:
    NAMES = ('img_bt', 'img_wifi', 'label_battery', 'view_battery', 'img_battery', 'label_idle', 'img_state',
             'label_eq', 'label_title', 'label_clock')

    def __init__(self, fw, status=0):
        self.fw, self.ui = fw, Ui(fw)
        self.status = status
        fw.mock('mclGetPlayStatus', lambda *_: self.status)
        self.bar = self.ui.window('statusbar', (0, 0, 375, 26), top=False)
        fw.var('fw_ctx_system_bar', C.c_void_p).value = self.bar.addr
        for name in self.NAMES:
            self.ui.add('image' if name.startswith('img') else 'label', self.bar, (0, 0, 20, 20), name)
        self.w = {n.name: n for n in self.bar.children}

    def sync(self):
        self.fw.fn('ringnav_showface', C.c_int, C.c_void_p)(self.bar.addr)


@pytest.mark.parametrize('status, shown, image', [(2, 1, 'bar_play'), (3, 1, 'bar_pause'), (0, 0, None), (1, 0, None)])
def test_the_bar_shows_whats_playing(fw, status, shown, image):
    theme(fw)
    bar = Bar(fw, status)
    bar.w['label_eq'].visible = 0
    bar.sync()
    assert bar.w['img_state'].visible == shown and bar.w['img_state'].props.get('image') == image
    assert not bar.w['label_idle'].visible  # no idle wordmark, whatever shows


def test_idle_stays_hidden_under_eq(fw):
    theme(fw)
    bar = Bar(fw, 0)
    bar.sync()
    assert bar.w['label_eq'].visible and not bar.w['label_idle'].visible


def test_a_second_sync_with_nothing_new_sets_no_image(fw):
    """The image is set only when it changes (a set image is a relayout and a repaint); visibility
    writes are stock's no-ops when unchanged."""
    theme(fw)
    bar = Bar(fw, 2)
    bar.sync()
    shown = {n: w.visible for n, w in bar.w.items()}
    bar.sync()
    assert len(fw.calls('image_base_set_image')) == 1 and {n: w.visible for n, w in bar.w.items()} == shown
    bar.status = 3
    bar.sync()
    assert bar.w['img_state'].props['image'] == 'bar_pause'


@pytest.mark.parametrize('status', [2, 3])
def test_on_homes_list_the_state_stays_by_the_battery_and_the_title_shows(fw, status):
    """Home's own list is like any page: the play state shows in img_state and leaves the title alone."""
    theme(fw)
    bar = Bar(fw, status)
    home = bar.ui.window('home_page')
    bar.sync()
    on_home = bar.w['img_state'].props.get('image')
    assert bar.w['img_state'].visible and on_home and bar.w['label_title'].visible
    bar.ui.window('allmusic_page')
    bar.sync()
    assert bar.w['img_state'].visible and bar.w['img_state'].props['image'] == on_home  # as over a page
    bar.ui.top = home
    bar.status = 0
    bar.sync()
    assert not bar.w['img_state'].visible and bar.w['label_title'].visible


# The selection, painted behind the rows (ringnav_paint_bg).
@pytest.fixture(scope='module')
def layout(library):
    obj = library.parent/'navigation.o'
    return host.offsets(obj, 'scheme_t'), host.offsets(obj, 'stops_t')


class Scheme:
    """The live scheme's fields (theme.h scheme_t), as the theme table states them."""
    def __init__(self, fw, layout):
        at, _ = layout
        base = fw.fn('scheme', C.c_void_p)()
        tones = C.c_void_p.from_address(base + at['tones']).value or 0
        self.tones = [C.c_uint.from_address(tones + 4 * i).value for i in range(5)]
        get = lambda name: C.c_uint.from_address(base + at[name]).value
        self.fill, self.chevron, self.muted = get('fill'), get('chevron'), get('muted')


class Page:
    """A list page, its row sel the one selected and settled (its count and scope the view's), painted as stock
    paints a widget's background."""
    def __init__(self, fw, rows=4, pitch=48, sel=1, name='localmusic_page', **config):
        self.fw = fw
        theme(fw, **config)
        self.ui = Ui(fw)
        self.view, self.rows = library(fw, self.ui, rows, pitch, name)
        if sel is not None:
            self.view.props.update({'_ringnav_count': rows, '_ringnav_scope': 1, '_ringnav_index': sel})
        self.timers: list = []
        fw.mock('timer_add', lambda fn, ctx, ms, *_: self.timers.append(fn) or len(self.timers))
        self.canvas = Canvas(fw)

    def paint(self, w=None):
        self.fw.fn('ringnav_paint_bg', C.c_int, C.c_void_p, C.c_void_p)((w or self.view).addr, self.canvas.addr)
        return self.canvas


@pytest.mark.parametrize('rgb, h', [((0x1c1c1c, 0x1c1c1c), 320), ((0x1c1c1c,) * 3, 7), ((0x1c1c1c, 0x2c2c2c), 320),
                                    ((0x1c1c1c, 0x1c1c1c, 0x2c2c2c), 7), ((0x1c1c1c, 0x2c2c2c, 0x1c1c1c), 7),
                                    ((0x1c1c1c, 0x1c1c1c), 0), ((0x1c1c1c,), 5)])
def test_stops_of_one_colour_are_one_fill_of_the_box(fw, layout, rgb, h):
    """paint_stops: a rect a row down a ramp; stops all one colour (Quick Settings' and Home's pane's ground) one opaque
    rect of the whole box, the same pixels; no rows, or under two stops, nothing."""
    _, at = layout
    stops = C.create_string_buffer(at['rgb'] + 4 * 13)
    struct.pack_into('B', stops, at['n'], len(rgb))
    for i, c in enumerate(rgb):
        struct.pack_into('B', stops, at['pos'] + i, 100 * i // max(len(rgb) - 1, 1))
        struct.pack_into('<I', stops, at['rgb'] + 4 * i, c)
    canvas = Canvas(fw)
    fw.fn('paint_stops', None, C.c_void_p, C.c_int, C.c_int, C.c_int, C.c_int, C.c_void_p)(canvas.addr, 3, 4, 50, h, stops)
    if len(rgb) < 2 or not h:
        assert canvas.rects == []
    elif len(set(rgb)) == 1:
        assert canvas.rects == [((3, 4, 50, h), rgba(rgb[0]))]
    else:
        assert [r[0] for r in canvas.rects] == [(3, 4 + j, 50, 1) for j in range(h)]


def style_ink(fw, color=0xffffffff):
    """The text colour stock's style lookup answers (ringnav_style_color) for the widget painting now:
    stock's white text, as the row paints it."""
    fw.mock('tk_str_end_with', lambda s, end, *_: C.string_at(s).endswith(C.string_at(end)))
    c = C.c_uint(color)
    fw.fn('ringnav_style_color', C.c_void_p, C.c_void_p, C.c_void_p, C.c_char_p, C.c_uint)(C.byref(c), None, b'text_color', 0)
    return c.value


def text_ink(fw, st, w, color=0xffffffff):
    """style_ink while w paints (stock's paint of w under way, as ringnav_paint_bg marks it)."""
    st('paint_w', C.c_void_p).value = w.addr
    return style_ink(fw, color)


def card(y, h=48):
    """Tether's card for a row at y, h high: inset from the glass by the theme's sel_inset, its corners sel_radius."""
    T = THEMES[TETHER]
    return (T['sel_inset_x'], y + T['sel_inset_y'], 375 - 2 * T['sel_inset_x'], h - 2 * T['sel_inset_y'])


def test_the_selected_row_is_a_card_of_the_scheme_s_fill_inset_from_the_glass(fw, st, layout):
    page = Page(fw)
    S = Scheme(fw, layout)
    page.paint()
    assert page.canvas.boxes == [(card(48), rgba(S.fill), THEMES[TETHER]['sel_radius'])]
    assert page.canvas.restored() and page.canvas.clip == [0, 0, 375, 320]
    # the card's row keeps its own white ink, as the other rows do
    assert text_ink(fw, st, page.rows[1].children[0]) == text_ink(fw, st, page.rows[2].children[0]) == 0xffffffff


def test_a_fresh_page_settles_on_its_first_row(fw, layout):
    page = Page(fw, sel=None)
    page.paint()
    assert [b[0] for b in page.canvas.boxes] == [card(0)]
    assert page.view.props['_ringnav_index'] == 0 and page.view.props['_ringnav_count'] == 4


def test_touch_hides_the_selection_until_the_wheel(fw, st):
    page = Page(fw)
    st('touch_mode').value = 1
    assert not page.paint().px and page.view.props['_ringnav_index'] == 1


def test_a_boundary_bump_nudges_the_card_by_the_themes_detent(fw, st):
    page = Page(fw)
    st('fx_surface', C.c_void_p).value, st('fx_token').value, st('bump_dir').value = page.view.addr, 5, 1
    page.view.props['_ringnav_fx'] = 5
    page.paint()
    assert [b[0] for b in page.canvas.boxes] == [card(48 - THEMES[TETHER]['bump_px'])]


def test_the_card_takes_a_rows_whole_pitch_under_its_button(fw):
    """The Library's row is a button over its pitch's top: the card fills the row."""
    page = Page(fw)
    for item in page.view.children:
        item.move(*item.box[:3], 56)
        item.children[0].move(20, 0, 335, 48)
    for i, item in enumerate(page.view.children):
        item.move(0, 56 * i, 375, 56)
    page.paint()
    assert [b[0] for b in page.canvas.boxes] == [card(56, 56)]


def test_a_new_row_starts_its_marquee_timer_and_the_same_row_doesnt(fw, st):
    page = Page(fw)
    marq_moved = C.cast(fw.lib.list_paint__marq_moved, C.c_void_p).value
    page.paint()
    assert page.timers.count(marq_moved) == 1 and st('marq_row', C.c_void_p).value == page.rows[1].addr
    page.paint()
    assert page.timers.count(marq_moved) == 1
    page.view.props['_ringnav_index'] = 2
    page.paint()
    assert page.timers.count(marq_moved) == 2 and st('marq_id').value == 2


def grid(page, columns=3):
    """The view's rows as an album grid's: each item a row of tiles, each a third of the width."""
    w = 375 // columns
    for item in page.view.children:
        button = item.children[0]
        button.move(0, 0, w - 1, item.box[3])
        for k in range(1, columns):
            page.ui.add('button', item, (k * w, 0, w - 1, item.box[3]), f'{button.name}.{k}').clickable()


def test_a_grid_tile_keeps_its_own_card_inset_all_round(fw):
    page = Page(fw)
    grid(page)
    page.view.props.update({'_ringnav_count': 12, '_ringnav_index': 4})  # the second row's middle tile
    page.paint()
    t = O['TILE_INSET']
    assert page.canvas.boxes == [((125 + t, 48 + t, 124 - 2 * t, 48 - 2 * t), page.canvas.boxes[0][1], O['SEL_RADIUS'])]


def test_a_page_under_a_sliding_one_draws_the_row_it_holds(fw, st):
    """The snapshot of the page under a sliding page: its own held row, nothing loaded or settled."""
    page = Page(fw)
    top = page.ui.window('playset_page')
    top.props['anim_hint'] = 'htranslate'
    page.view.props['_ringnav_index'] = 3
    page.paint()
    assert [b[0] for b in page.canvas.boxes] == [card(144)]


def test_homes_list_marks_its_row_with_the_accent_s_dot(fw, st, layout):
    theme(fw)
    ui = Ui(fw)
    view, rows = library(fw, ui, name='home_page')
    view.props.update({'_ringnav_count': 4, '_ringnav_scope': 0, '_ringnav_index': 2})
    canvas = Canvas(fw)
    paint_bg(fw, view, canvas)
    dot = O['HOME_DOT']
    assert canvas.boxes == [((O['HOME_DOT_X'], 96 + (48 - dot) // 2, dot, dot), rgba(Scheme(fw, layout).tones[0]), dot // 2)]
    lit, other = (text_ink(fw, st, rows[k].children[0]) for k in (2, 0))
    assert bright(lit) > bright(other)  # the dot's row bright, the rest of the list dimmed


def test_a_list_mid_layout_paints_nothing_and_ends_a_pending_centre(fw, st):
    page = Page(fw)
    page.view.int_at(O['VIEW_CONTENT_H']).value = -1  # stock's relayout under way
    st('center_timer').value = 7  # a centre press pending on this list
    st('center_top', C.c_void_p).value, st('center_surface', C.c_void_p).value = page.ui.top.addr, page.view.addr
    assert not page.paint().px and st('center_timer').value == 0 and fw.calls('timer_remove')


def buttons_page(fw, name='playlistsmore_page', **config):
    """A BUTTONS window, its own tappable buttons the rows: three tiles side by side."""
    theme(fw, **config)
    ui = Ui(fw)
    for flag, value in (('g_backlight_status', 1), ('g_usblink_status', 0)):
        g(fw, flag, value)
    win = ui.window(name, kind='dialog')
    tiles = [ui.add('button', win, (20 + 112 * i, 200, 110, 40), f'b{i}').clickable() for i in range(3)]
    win.props.update({'_ringnav_count': 3, '_ringnav_scope': 0, '_ringnav_index': 1})  # a dynamic page: no scope
    return ui, win, tiles


def test_a_pop_ups_button_is_framed_white(fw):
    ui, win, tiles = buttons_page(fw)
    canvas = Canvas(fw)
    fw.fn('ringnav_paint_bg', C.c_int, C.c_void_p, C.c_void_p)(win.addr, canvas.addr)
    assert canvas.frames[0][:2] == (tiles[1].box, 0xffffffff)  # the selected tile's own box
    assert canvas.restored()


# The confirm pop-up, the flat look's: the page or, for a row action's question, the tray.
def paint_bg(fw, w, canvas):
    return fw.fn('ringnav_paint_bg', C.c_int, C.c_void_p, C.c_void_p)(w.addr, canvas.addr)


class Confirm:
    """Stock's confirminfo_dialog as dialog_confirminfo_dialog_init leaves it: full-screen and clear, its
    prompt's hscroll_label lines, maybe msg_delcheckbutton, and the asset's two buttons."""
    def __init__(self, fw, ui, lines=('Delete this song?',), check=None, cells=('Cancel', 'OK')):
        self.fw, self.ui = fw, ui
        self.win = ui.window('confirminfo_dialog', kind='dialog')
        self.lines = []
        for text in lines:
            self.lines.append(ui.add('hscroll_label', self.win, (0, 100, 375, 30)))
            ui.set_text(self.lines[-1], text)
        if check is not None:
            self.check = ui.add('check_button', self.win, (40, 124, 295, 40), 'msg_delcheckbutton', value=check)
            ui.set_text(self.check, 'Also delete source file')
        self.cancel = ui.add('button', self.win, (40, 250, 140, 50), 'img_cancel').clickable()
        self.enter = ui.add('button', self.win, (195, 250, 140, 50), 'img_enter', tr_text=cells[1]).clickable()
        ui.set_text(self.cancel, cells[0])
        ui.set_text(self.enter, cells[1])
        self.canvas = Canvas(fw)

    def paint(self):
        paint_bg(self.fw, self.win, self.canvas)
        return self.canvas


def tether(fw, st, **config):
    """Tether on its own set, the screen lit and no USB link."""
    theme(fw, **config)
    st('geom').value = TETHER_SET
    for flag, value in (('g_backlight_status', 1), ('g_usblink_status', 0)):
        g(fw, flag, value)
    return Ui(fw)


def test_a_confirm_lays_its_buttons_side_by_side_centred_under_its_prompt(fw, st):
    confirm = Confirm(fw, tether(fw, st))
    confirm.paint()
    (x0, y0, w0, h0), (x1, y1, w1, h1) = confirm.cancel.box, confirm.enter.box
    assert (y0, h0) == (y1, h1) and x0 + w0 + 8 == x1  # one row, the cells 8 apart
    assert abs((x0 + x1 + w1) - 375) <= 1 and y0 + h0 <= 320  # centred, on the screen
    assert w0 > 6 * 10 and w1 > 2 * 10  # each wider than its text
    lx, ly, lw, lh = confirm.lines[0].box
    assert 2 * lx + lw == 375 and confirm.lines[0].props['style:normal:text_align_h'] == 'center'  # the prompt centred
    assert ly + lh <= y0  # over the cells
    for cell in (confirm.cancel, confirm.enter):  # confirm_labels draws their text
        assert all(cell.props[f'style:{s}:text_color'] == 0 for s in ('normal', 'pressed', 'over', 'focused'))
    assert confirm.win.props['style:normal:bg_color'] == 0  # clear: the bar and the page show through
    moves = len(fw.calls('widget_move_resize'))
    confirm.paint()
    assert len(fw.calls('widget_move_resize')) == moves  # dressed once: the cells' height says so


def test_a_cell_grows_with_its_text_past_a_least_width(fw, st):
    """Short words share one least width, wider than either; past it a cell grows as its text does."""
    widths = []
    for cells in (('No', 'Yes'), ('Cancel', 'Remove'), ('Cancel!!', 'Remove')):
        confirm = Confirm(fw, tether(fw, st), cells=cells)
        confirm.paint()
        widths.append((confirm.cancel.box[2], confirm.enter.box[2]))
    (no, yes), (cancel, remove), (longer, _) = widths
    assert no == yes > 3 * 10 and cancel == remove > no
    assert longer - cancel == 2 * 10  # two characters more, their width more


def test_a_long_prompt_line_breaks_at_its_last_space_that_fits(fw, st):
    text = 'Remove every song of this album from the playlist?'
    confirm = Confirm(fw, tether(fw, st), [text])
    confirm.paint()
    line, rest = confirm.lines[0], confirm.win.children[-1]
    head, tail = confirm.ui.text(line), confirm.ui.text(rest)
    x, y, w, h = line.box
    assert head + ' ' + tail == text and len(head) * 10 <= w < len(head + ' ' + tail.split()[0]) * 10
    assert rest.box == (x, y + h, w, h)  # the next line, under it
    assert y + 2 * h <= confirm.cancel.box[1]  # the cells under both


def test_a_long_prompt_with_nowhere_to_break_keeps_its_marquee(fw, st):
    confirm = Confirm(fw, tether(fw, st), ['x' * 60])
    confirm.paint()
    assert confirm.ui.text(confirm.lines[0]) == 'x' * 60 and len(confirm.win.children) == 3


def test_a_row_actions_question_is_the_tray_its_cell_the_verb(fw, st):
    ui = tether(fw, st)
    seen: dict = {}

    def open_dialog(name, prompt, *_):
        confirm = Confirm(fw, ui, ['Delete "Song"?'])
        confirm.paint()
        seen['tray'] = (ui.text(confirm.enter), confirm.lines[0].visible)
        g(fw, 'g_poweroff_state', 1)  # a held power key: stock opens Shut Down? over it, a question
        over = Confirm(fw, ui, ['Shut down?'])
        over.paint()
        g(fw, 'g_poweroff_state', 0)
        seen['over'] = (ui.text(over.enter), over.lines[0].visible, over.lines[0].box, over.enter.box)
        return 1

    fw.mock('navigator_to_with_context', open_dialog)
    verb = C.create_string_buffer(b'Delete')
    assert fw.fn('confirm_over', C.c_int, C.c_char_p, C.c_char_p, C.c_int)(b'', verb, 1) == 1
    text, shown = seen['tray']
    assert text == 'Delete' and not shown  # the cell says what it's for; no question
    text, shown, (lx, ly, lw, lh), (_, y, _, _) = seen['over']
    assert text == 'Shut Down' and shown and ly + lh <= y  # its own verb, its prompt asked, the cells under it
    after = Confirm(fw, ui, ['Shut down?'])  # the row action answered: the next confirm is a question
    after.paint()
    assert ui.text(after.enter) == 'OK' and after.lines[0].visible


def test_a_confirms_second_cell_is_its_verb(fw, st):
    """Restart to apply? says Restart, Shut Down? Shut Down and Delete File Delete; the cell is measured with its
    verb."""
    ui = tether(fw, st)
    seen = {}

    def open_dialog(name, prompt, *_):
        confirm = Confirm(fw, ui, ['Restart to apply?'])
        confirm.paint()
        seen['restart'] = (ui.text(confirm.enter), confirm.lines[0].visible, confirm.enter.box[2])
        return 10

    fw.mock('navigator_to_with_context', open_dialog)
    assert fw.fn('restart_asked', C.c_int)() == 1
    text, shown, width = seen['restart']
    assert text == 'Restart' and shown  # the page, not the tray: its question asked
    g(fw, 'g_poweroff_state', 1)
    down = Confirm(fw, ui, ['Shut Down?'])
    down.paint()
    g(fw, 'g_poweroff_state', 0)
    delete = Confirm(fw, ui, ['Delete this song?'], check=0)
    delete.paint()
    assert (ui.text(down.enter), ui.text(delete.enter)) == ('Shut Down', 'Delete')
    assert down.enter.box[2] > width > delete.enter.box[2]  # a longer verb, a wider cell


def test_shut_down_names_only_its_own_prompt(fw, st):
    """g_poweroff_state 1 names the top window's cell alone: a prompt under Shut Down? keeps OK, and one that was top
    when the power key set the state reads OK again, as its tr_text has it, once the state clears."""
    ui = tether(fw, st)
    fw.mock('widget_set_tr_text', lambda w, s, *_: ui.set_text(ui.nodes[w], C.string_at(s).decode()) or 0)
    under = Confirm(fw, ui, ['Remove from playlist?'])
    g(fw, 'g_poweroff_state', 1)
    Confirm(fw, ui, ['Shut Down?']).paint()  # over it, top
    under.paint()
    assert ui.text(under.enter) == 'OK'
    ui.top = under.win  # top when the state was set, before Shut Down? opened
    under.paint()
    assert ui.text(under.enter) == 'Shut Down'
    g(fw, 'g_poweroff_state', 0)
    under.paint()
    assert ui.text(under.enter) == 'OK'


# The toast and the update's dialog: Tether's capsule in the bar's place (dialog.toast), sized to its lines.
TOAST_RGBA = int(host.tools_build.need(re.search(r'#define TOAST_RGBA (0x[0-9a-f]+)u', NAVIGATION_SOURCE), 'No TOAST_RGBA')[1], 16)
TOAST_WRAP_SIDE = 16  # navigation.c: a toast's lines this far in from the box's sides
def toast(fw, st, lines, name='msginfo_dialog'):
    ui = tether(fw, st)
    win = ui.window(name, kind='dialog')
    labels = []
    for text in lines:
        labels.append(ui.add('hscroll_label', win, (0, 140, 375, 30)))
        ui.set_text(labels[-1], text)
    canvas = Canvas(fw)
    paint_bg(fw, win, canvas)
    return win, labels, canvas


@pytest.mark.parametrize('lines', [['Done'], ['Saved', 'Artwork rebuilds']])
def test_a_toasts_box_holds_its_lines_centred(fw, st, lines):
    win, labels, canvas = toast(fw, st, lines)
    bar, ((x, y, w, h), _, radius), _ = canvas.boxes  # the bar's strip cleared, the capsule's ring, its ground
    assert bar[0] == (0, 0, 375, SETS[TETHER_SET].bar) and y == THEMES[TETHER]['toast_y']
    assert abs(2 * x + w - 375) <= 1 and 0 < radius <= h // 2  # centred, its corners round
    for label, text in zip(labels, lines):
        lx, ly, lw, lh = label.box
        assert abs(2 * lx + lw - 375) <= 1 and label.props['style:normal:text_align_h'] == 'center'  # each line centred
        assert x < (375 - 10 * len(text)) // 2 and (375 + 10 * len(text)) // 2 < x + w  # its text inside the box
        assert y < ly and ly + lh < y + h
    ys = [label.box[1] for label in labels]
    assert [b - a for a, b in zip(ys, ys[1:])] == [labels[0].box[3]] * (len(ys) - 1)  # the lines abut
    assert all(label.props['_final'] == i32(0xffffffff) for label in labels)  # white, a final colour
    assert win.props['style:normal:bg_color'] == 0 and win.props['_toast'] == 1  # the window clear


def test_a_toast_grows_a_line_at_a_time_and_with_its_widest_line(fw, st):
    boxes = [toast(fw, st, lines)[2].boxes[1][0] for lines in (['Done'], ['Done'] * 2, ['Done'] * 3, ['Done', 'Done!!'])]
    one, two, three, wider = boxes
    pitch = two[3] - one[3]
    assert pitch > 0 and three[3] - two[3] == pitch and one[1] == two[1] == three[1]  # down from one top
    assert pitch == toast(fw, st, ['Done'])[1][0].box[3]  # a line's height a line
    assert (wider[2] - two[2], wider[3]) == (2 * 10, two[3])  # two characters wider


def test_a_line_too_long_scrolls_in_its_label_never_a_wider_box(fw, st):
    _, labels, canvas = toast(fw, st, ['x' * 40])
    (x, _, w, _), _, _ = canvas.boxes[1]
    assert w == THEMES[TETHER]['toast_w'] == labels[0].box[2] + 2 * TOAST_WRAP_SIDE and abs(2 * x + w - 375) <= 1


def test_v134s_wrapping_label_gets_the_box_its_wrapped_lines_need(fw, st):
    """V1.36's plain toast is one word-wrapping label: AWTK sizes it, the box follows its height."""
    ui = tether(fw, st)
    win = ui.window('msginfo_dialog', kind='dialog')
    label = ui.add('label', win, (10, 100, 355, 120))
    ui.set_text(label, 'Playlists are ready in Library\'s Playlists page')
    fw.mock('label_resize_to_content', lambda w, lo, hi, lo_h, hi_h, *_: ui.nodes[w].move(*ui.nodes[w].box[:2], hi, 3 * lo_h))
    canvas = Canvas(fw)
    paint_bg(fw, win, canvas)
    (x, y, w, h), _, _ = canvas.boxes[1]
    lx, ly, lw, lh = label.box
    line = THEMES[TETHER]['toast_pill'] - 8  # a line: the one line's capsule less its pads
    assert lw == w - 2 * TOAST_WRAP_SIDE and lh == 3 * line and y < ly and ly + lh < y + h  # three lines inside
    assert label.props['style:normal:text_align_h'] == 'center' and label.props['_final'] == i32(0xffffffff)


def test_a_toast_moves_its_lines_once(fw, st):
    win, labels, canvas = toast(fw, st, ['Done'])
    moves = len(fw.calls('widget_move_resize'))
    paint_bg(fw, win, canvas)
    assert len(fw.calls('widget_move_resize')) == moves and len(canvas.boxes) == 2 * 3


def test_the_serials_qr_takes_the_boxs_colour_on_its_own_rect(fw, st):
    win, labels, canvas = toast(fw, st, ['SN'], name='showsn_dialog')
    assert win.props['style:normal:bg_color'] == i32(TOAST_RGBA) and win.props['style:normal:round_radius'] == 12
    assert not canvas.boxes and labels[0].box == (0, 140, 375, 30)  # no box: its lines where stock put them


def test_another_dialog_is_not_a_toast(fw, st):
    win, labels, canvas = toast(fw, st, ['?'], name='other_dialog')
    assert '_toast' not in win.props and not canvas.boxes


# ringnav_paint's own work around the painters.
def test_ringnav_paint_returns_stocks_answer(fw, st):
    page = Page(fw)
    page.paint()
    fw.mock('stock_paint_trampoline', lambda *_: 5)
    assert fw.fn('ringnav_paint', C.c_int, C.c_void_p, C.c_void_p)(page.rows[1].children[0].addr, Canvas(fw).addr) == 5


def cf_letter(fw, st, elapsed, drawn):
    theme(fw)
    ui = Ui(fw)
    w = ui.add('slide_menu', ui.window('coverflow_page'), (0, 0, 375, 294))
    st('cf_letter_surface', C.c_void_p).value, st('cf_letter').value, st('cf_letter_at').value = w.addr, ord('M'), 1000
    fw.mock('time_now_ms', lambda *_: 1000 + elapsed)
    canvas = Canvas(fw)
    fw.fn('ringnav_paint', C.c_int, C.c_void_p, C.c_void_p)(w.addr, canvas.addr)
    box = O['LETTER_BOX']
    assert [b[0] for b in canvas.boxes] == [((375 - box) // 2, (294 - box) // 2, box, box)] * drawn
    assert [t[0] for t in canvas.texts] == ['M'] * drawn and canvas.restored()


@pytest.mark.parametrize('elapsed', [0, O['LETTER_MS'] - 1])
def test_cover_flows_letter_shows_for_its_time_centred(fw, st, elapsed):
    cf_letter(fw, st, elapsed, 1)


def test_cover_flows_letter_is_gone_after_its_time(fw, st):
    cf_letter(fw, st, O['LETTER_MS'], 0)


@pytest.mark.parametrize('same, kept', [(1, 1), (0, 0)])
def test_a_paint_ends_a_pending_centre_once_the_top_window_changed(fw, st, same, kept):
    ui = Ui(fw)
    g(fw, 'g_backlight_status', 1)
    first = ui.window('playset_page')
    if not same:
        ui.window('about_page')
    st('center_timer').value, st('center_top', C.c_void_p).value = 7, first.addr
    fw.fn('ringnav_paint', C.c_int, C.c_void_p, C.c_void_p)(first.addr, Canvas(fw).addr)
    assert st('center_timer').value == 7 * kept and len(fw.calls('timer_remove')) == 1 - kept


# The settings pages' rows: stock's builders, then ours in the same widgets and styles.
def settings_page(fw, win_name, view_name, stock_rows=0, row_h=70, **config):
    """A settings window and its list, stock's own rows (each list_item named s<id>, row_h high, its
    button a settings row's) built by stock's init, as its trampoline does."""
    settings = theme(fw, **config)
    ui = Ui(fw)
    win = ui.window(win_name)
    view = ui.add('scroll_view', win, (0, 26, 375, 294), view_name)

    def build(*_):
        for i in range(stock_rows):
            item = ui.add('list_item', view, (0, 0, 375, row_h), f's{i}')
            ui.add('button', item, (20, 0, 335, row_h), str(i)).clickable()
        return 3
    fw.mock('fw___xstat', lambda *_: -1)  # no card
    return ui, win, view, settings, build


def label_of(item):
    """A row's title: its first hscroll_label."""
    return next(c for c in item.walk() if c.kind == 'hscroll_label')


def row(ui, view, text):
    return next(item for item in view.children if any(ui.text(c) == text for c in item.walk()))


def switch(item):
    s = next((c for c in item.walk() if c.name == '_setting_switch'), None)
    return s and s.props['image']


def value(ui, item):
    v = next((c for c in item.walk() if c.name == '_setting_value'), None)
    return v and ui.text(v)


def click(ui, item):
    button = item.children[0]
    return ui.fire(button, EVT_CLICK)


def test_power_adds_standby_charge_and_in_vehicle_rows_after_stocks(fw):
    ui, win, view, settings, build = settings_page(fw, 'powermanager_page', 'scroll_view_powermanager', 2)
    fw.mock('stock_power_trampoline', build)
    assert fw.fn('ringnav_powermanager', C.c_int, C.c_void_p, C.c_void_p)(win.addr, None) == 3
    stock, ours = view.children[:2], view.children[2:]
    assert [s.name for s in stock] == ['s0', 's1'] and len(ours) == 6
    icons = [next(c.props['image'] for c in r.walk() if c.kind == 'image') for r in ours]
    # Standby, Charge, USB DAC Charging, Smart Wi-Fi, In-Vehicle, Battery History
    assert icons == ['system_powermanager', 'usb_chargeswitch', 'usb_chargeswitch', 'wifiset_wifi', 'system_carmode',
                     'system_powermanager']
    standby, charge, *_, history = (ui.text(label_of(r)) for r in ours)
    assert standby.endswith('Off') and f'{O["CHARGE_STOP"]}%' in charge  # Standby off; where Charge stops
    assert history == 'Battery History' and 'list_into' in [c.props.get('image') for c in ours[-1].walk()]  # opens a page
    assert [switch(r) for r in ours] == [None, 'switch_off', None, 'switch_off', 'switch_off', None]  # USB DAC Charging: a value
    for r in ours:  # stock's settings row: its button, the title clear of the icon, both the row's height
        button, label = r.children[0], label_of(r)
        icon = next(c for c in r.walk() if c.kind == 'image')
        assert button.box == stock[0].children[0].box
        assert icon.box[0] + icon.box[2] <= label.box[0] and label.box[0] + label.box[2] <= button.box[2]
        assert icon.box[3] == label.box[3] == button.box[3]
    tr = [C.string_at(c[1][1]) for c in fw.calls('widget_set_tr_text')]
    assert tr == [b'system_carmode']  # stock's row, stock's translation


def sleep_power(fw, running, seconds, name='0'):
    """Power with stock's Sleep Timer row as systemset_powermanager_page_init builds it (its list_item and button both
    named "0", its title the button's hscroll_label, tr_text powerm_sleep), the timer switched on or off with seconds
    left on stock's count: (ui, win, the title)."""
    ui, win, view, settings, build = settings_page(fw, 'powermanager_page', 'scroll_view_powermanager')
    title: list = []

    def stock(*_):
        item = ui.add('list_item', view, (0, 0, 375, 70), name)
        button = ui.add('button', item, (20, 0, 335, 70), name)
        title.append(ui.add('hscroll_label', button, (10, 0, 246, 70)))
        ui.set_text(title[0], 'Sleep Timer')
        return 3
    fw.mock('stock_power_trampoline', stock)
    fw.var('g_sleepflag', C.c_ubyte).value = running
    fw.var('fw_ctx_g_sleep_time', C.c_int).value = seconds
    fw.fn('ringnav_powermanager', C.c_int, C.c_void_p, C.c_void_p)(win.addr, None)
    return ui, win, title[0]


def tr_texts(fw, label):
    return [C.string_at(c[1][1]) for c in fw.calls('widget_set_tr_text') if c[1][0] == label.addr]


@pytest.mark.parametrize('seconds, shown', [(1, 'Sleep Timer: 1 min'), (60, 'Sleep Timer: 1 min'),
                                            (61, 'Sleep Timer: 2 min'), (2700, 'Sleep Timer: 45 min'),
                                            (3541, 'Sleep Timer: 1:00'), (3600, 'Sleep Timer: 1:00'),
                                            (5400, 'Sleep Timer: 1:30'),
                                            (23 * 3600 + 59 * 60, 'Sleep Timer: 23:59')])
def test_power_s_sleep_timer_row_shows_the_time_left_while_it_runs(fw, seconds, shown):
    """Stock's own count, g_sleep_time's seconds left, in whole minutes rounded up, in the row's title."""
    ui, win, title = sleep_power(fw, 1, seconds)
    assert ui.text(title) == shown


@pytest.mark.parametrize('running, seconds', [(0, 0), (0, 1800), (1, 0)])
def test_power_s_sleep_timer_row_is_stock_s_while_it_does_not_run(fw, running, seconds):
    """Off, or on with no time set (stock counts nothing at 0): stock's title, from its own tr_text."""
    ui, win, title = sleep_power(fw, running, seconds)
    assert ui.text(title) == 'Sleep Timer' and tr_texts(fw, title)[-1:] == [b'powerm_sleep']


def test_power_s_sleep_timer_row_follows_the_timer_when_power_is_back(fw):
    ui, win, title = sleep_power(fw, 0, 0)
    fw.var('g_sleepflag', C.c_ubyte).value = 1
    fw.var('fw_ctx_g_sleep_time', C.c_int).value = 1800  # set on the Sleep Timer page, then Return
    ui.fire(win, O['EVT_WINDOW_FOREGROUND'])
    assert ui.text(title) == 'Sleep Timer: 30 min'
    fw.var('g_sleepflag', C.c_ubyte).value = 0  # switched off there
    ui.fire(win, O['EVT_WINDOW_FOREGROUND'])
    assert tr_texts(fw, title) == [b'powerm_sleep'] * 2  # the open's, then the return's


def test_a_power_page_without_stock_s_named_row_is_left_alone(fw):
    """No row named "0" (another stock's Power): the timer running, nothing is set, as Power opens or comes back."""
    ui, win, title = sleep_power(fw, 1, 1800, name=None)
    ui.fire(win, O['EVT_WINDOW_FOREGROUND'])
    assert ui.text(title) == 'Sleep Timer' and tr_texts(fw, title) == []


def system_update(fw, **config):
    ui, win, view, settings, build = settings_page(fw, 'fwupdate_page', 'scroll_view_fwupdate', 2, **config)

    def stock(*_):
        build()
        return 3
    fw.mock('stock_fwupdate_trampoline', stock)
    assert fw.fn('ringnav_fwupdate', C.c_int, C.c_void_p, C.c_void_p)(win.addr, None) == 3
    return ui, view, settings


def test_system_update_hides_stock_s_online_update_and_keeps_the_tf_card_s(fw):
    """Stock's second row would fetch Shanling's own firmware: hidden, its taps too. The TF card's stays, under
    Software Update's Version, Channel and Check for Updates."""
    ui, view, settings = system_update(fw)
    version, channel, check, tf, online = view.children
    assert tf.visible and not online.visible
    assert [ui.text(label_of(r)) for r in (version, channel, check)] == [
        f'Version: {host.tools_build.VERSION}', 'Channel: Stable', 'Check for Updates']


def test_software_update_s_channel_switches_and_saves(fw):
    ui, view, settings = system_update(fw)
    channel = view.children[1]
    click(ui, channel)
    assert ui.text(label_of(channel)) == 'Channel: Development'
    assert settings.written == [('UPDATECHANNEL', b'dev')]


def test_software_update_shows_the_saved_channel(fw):
    ui, view, settings = system_update(fw, UPDATECHANNEL=b'dev')
    assert ui.text(label_of(view.children[1])) == 'Channel: Development'


def test_standby_limit_cycles_its_four_choices_and_saves_each(fw):
    ui, win, view, settings, build = settings_page(fw, 'powermanager_page', 'scroll_view_powermanager')
    fw.fn('ringnav_powermanager', C.c_int, C.c_void_p, C.c_void_p)(win.addr, None)
    standby = view.children[0]
    texts = []
    for _ in range(4):
        click(ui, standby)
        texts.append(ui.text(label_of(standby)))
    hours = [O[f'STANDBY_LIMIT_{k}'] for k in (1, 2, 3)]
    assert [re.findall(r'\d+', t) for t in texts] == [[str(h)] for h in hours] + [[]]  # each limit's hours, then none
    assert texts[-1].endswith('Off')
    assert settings.written == [('STANDBYLIMIT', v) for v in (1, 2, 3, 0)]


def test_charge_limit_switches_and_takes_effect_on_the_next_pass(fw, st):
    ui, win, view, settings, build = settings_page(fw, 'powermanager_page', 'scroll_view_powermanager')
    fw.fn('ringnav_powermanager', C.c_int, C.c_void_p, C.c_void_p)(win.addr, None)
    charge = view.children[1]
    st('charge_at', C.c_uint).value = 12345
    click(ui, charge)
    assert switch(charge) == 'switch_on' and settings.written == [('CHARGELIMIT', 1)] and st('charge_at', C.c_uint).value == 0
    click(ui, charge)
    assert switch(charge) == 'switch_off' and settings.written[-1] == ('CHARGELIMIT', 0)


def dac_power(fw, **charging):
    """The Power page over usb_charge.c's guard, its settings loaded (test_usb_charge.Charging); its USB DAC
    Charging row."""
    from test_usb_charge import Charging
    ui, win, view, settings, build = settings_page(fw, 'powermanager_page', 'scroll_view_powermanager')
    q = Charging(fw, **charging)
    q.config()
    fw.fn('ringnav_powermanager', C.c_int, C.c_void_p, C.c_void_p)(win.addr, None)
    dac = view.children[2]
    assert ui.text(label_of(dac)).startswith('USB DAC Charging: ')
    return ui, win, dac, q


def test_usb_dac_charging_cycles_off_on_never_and_drives_the_pin_at_once(fw):
    ui, win, dac, q = dac_power(fw, cable=1, never=0)  # Audio and DAC, a wall adapter: no host, no DAC screen
    assert ui.text(label_of(dac)) == 'USB DAC Charging: Off' and q.gpio == 0
    click(ui, dac)
    assert ui.text(label_of(dac)) == 'USB DAC Charging: On' and q.flag.value == 1 and q.gpio == 0
    assert q.saved == [('PLAYSET', 'USBDAC_CHARGE', 1), ('Q2POD', 'DACCHARGENEVER', 0)]
    click(ui, dac)
    assert ui.text(label_of(dac)) == 'USB DAC Charging: Never' and q.flag.value == 0
    assert q.saved[2:] == [('PLAYSET', 'USBDAC_CHARGE', 0), ('Q2POD', 'DACCHARGENEVER', 1)]
    assert q.gpio == 1  # inhibited now, not at the next poll
    click(ui, dac)
    assert ui.text(label_of(dac)) == 'USB DAC Charging: Off' and q.saved[4:] == [
        ('PLAYSET', 'USBDAC_CHARGE', 0), ('Q2POD', 'DACCHARGENEVER', 0)]
    assert q.gpio == 0


def test_off_chosen_with_a_host_linked_stops_charging_as_the_dac_screen_does(fw):
    ui, win, dac, q = dac_power(fw, pref=1, cable=1, never=0)
    fw.mock('navigator_window_is_exist', lambda name, *_: C.string_at(name) == b'usbmode_page')
    assert q.gpio == 0
    click(ui, dac)  # Never
    click(ui, dac)  # Off
    assert ui.text(label_of(dac)) == 'USB DAC Charging: Off' and q.gpio == 1
    click(ui, dac)  # On
    assert q.gpio == 0


def test_never_leaves_usb_storage_charging(fw):
    ui, win, dac, q = dac_power(fw, cable=1, never=1, mode=0)
    assert ui.text(label_of(dac)) == 'USB DAC Charging: Never' and q.gpio == 0


def test_the_dac_screens_switch_shows_in_the_row_when_power_is_back(fw):
    ui, win, dac, q = dac_power(fw, pref=1)
    q.flag.value = 0  # the DAC screen's switch, over this page
    ui.fire(win, O['EVT_WINDOW_FOREGROUND'])
    assert ui.text(label_of(dac)) == 'USB DAC Charging: Never'  # the fixture's saved Never


def test_charge_limits_hold_wins_over_usb_dac_charging_on(fw, st):
    ui, win, dac, q = dac_power(fw, pref=0, cable=1, never=0)  # Off, then clicked On
    st('charge_held').value = 1
    q.charge(0)  # charge_poll's hold
    click(ui, dac)
    assert q.flag.value == 1 and q.gpio == 1
    st('charge_held').value = 0
    q.charge(1)  # its hand-back at CHARGE_RESUME
    assert q.gpio == 0


def test_in_vehicle_mode_is_stocks_byte_and_key(fw):
    ui, win, view, settings, build = settings_page(fw, 'powermanager_page', 'scroll_view_powermanager')
    fw.fn('ringnav_powermanager', C.c_int, C.c_void_p, C.c_void_p)(win.addr, None)
    g(fw, 'g_carmode_state', 4)
    standby, charge, dac, smart, car, history = view.children
    click(ui, car)
    assert (g(fw, 'g_carmode'), g(fw, 'g_carmode_state')) == (1, 0) and settings.written == [('CARMODE', 1)]
    assert switch(car) == 'switch_on'


def test_smart_wifi_switches_and_saves_its_own_key(fw, st):
    ui, win, view, settings, build = settings_page(fw, 'powermanager_page', 'scroll_view_powermanager')
    fw.fn('ringnav_powermanager', C.c_int, C.c_void_p, C.c_void_p)(win.addr, None)
    car_mode = g(fw, 'g_carmode')
    standby, charge, dac, smart, car, history = view.children
    click(ui, smart)
    assert switch(smart) == 'switch_on' and settings.written == [('SMARTWIFI', 1)] and st('smart_wifi').value == 1
    assert switch(charge) == switch(car) == 'switch_off' and g(fw, 'g_carmode') == car_mode  # the other rows as they were
    click(ui, smart)
    assert switch(smart) == 'switch_off' and settings.written[-1] == ('SMARTWIFI', 0) and st('smart_wifi').value == 0


@pytest.mark.parametrize('bt', [1, 0])
def test_bluetooth_adds_resume_device_volume_and_receive_after_its_fourth_row(fw, bt):
    """Iconless and as high as stock's rows (78 px on this page), each saving its own key."""
    ui, win, view, settings, build = settings_page(fw, 'bluetooth_page', 'scroll_view_bluetooth', 7, row_h=78)
    fw.mock('stock_btrows_trampoline', build)
    g(fw, 'g_bluetoothflag', bt)
    fw.fn('ringnav_btrows', C.c_int, C.c_void_p, C.c_void_p)(win.addr, None)
    rows = view.children
    if not bt:
        assert [r.name for r in rows] == [f's{i}' for i in range(7)]
        return
    ours = rows[4:7]
    assert [r.name for r in rows[:4] + rows[7:]] == [f's{i}' for i in range(7)]
    for r in ours:
        click(ui, r)
    # Resume on Connect, Control Device Volume, Receive Audio
    assert settings.written == [('RESUME', 1), ('BTVOLLINK', 1), ('BTRECEIVE', 0)]
    assert [r.box[3] for r in ours] == [rows[0].box[3]] * 3
    beside = ui.add('scroll_view', win, (0, 0, 375, 100), 'beside')  # a settings row with an icon
    with_icon = ui.nodes[fw.fn('list_row', C.c_void_p, C.c_void_p, C.c_char_p, C.c_void_p, C.c_void_p)(beside.addr, b'icon', None, None)]
    assert [c.name for r in ours for c in r.walk() if c.kind == 'image'] == ['_setting_switch'] * 3  # no icon
    assert [label_of(r).box[0] for r in ours] == [with_icon.parent.children[0].box[0]] * 3  # in the icon's place


@pytest.mark.parametrize('way, sent', [(1, 1), (0, 0)])
def test_device_volume_off_gives_stock_its_gain_back_at_once(fw, way, sent):
    ui, win, view, settings, build = settings_page(fw, 'bluetooth_page', 'scroll_view_bluetooth', 0, BTVOLLINK=b'1')
    g(fw, 'g_bluetoothflag', 1)
    g(fw, 'g_volume', 37)
    fw.mock('mclGetOutputWay', lambda *_: way)
    fw.fn('ringnav_btrows', C.c_int, C.c_void_p, C.c_void_p)(win.addr, None)
    link = row(ui, view, 'Control Device Volume')
    bt_link = lambda: pod_value(fw, 'POD_BT_LINK')
    assert switch(link) == 'switch_on' and bt_link() == 1
    click(ui, link)
    assert switch(link) == 'switch_off' and settings.written == [('BTVOLLINK', 0)] and bt_link() == 0
    assert [c[1][:2] for c in fw.calls('device_set_volume')] == [(37, 0)] * sent


def playset(fw, ui, view, stock_rows=13):
    """Stock's Playback rows, s0-s12: s8 Require Output, s11 Volume and Album Display, s12 Folder skip."""
    def build(*_):
        for i in range(stock_rows):
            item = ui.add('list_item', view, (0, 0, 375, 70), f's{i}')
            ui.add('button', item, (20, 0, 335, 70)).clickable()
        return 0
    fw.mock('stock_audioset_trampoline', build)


def icon(item):
    return next((c.props.get('image') for c in item.walk() if c.kind == 'image' and c.box[0] < 72), None)


def section_names(view):
    """view's rows: a section label row as its name after a §, any other as None."""
    def name(v):
        return v.decode() if isinstance(v, bytes) else v if isinstance(v, str) else C.string_at(v).decode()
    return ['§' + name(r.props['_section']) if r.props.get('_section') else None for r in view.children]


def test_sound_orders_its_rows_under_five_sections(fw):
    """Home's Sound: stock's Playback page, its rows under Listening, Resume, Level, Channels and Output; the library's
    rows are the Library's page, Enlarged Album Art Display's."""
    ui, win, view, settings, _ = settings_page(fw, 'playset_page', 'scroll_view_playset')
    playset(fw, ui, view)
    fw.fn('ringnav_audioset', C.c_int, C.c_void_p, C.c_void_p)(win.addr, None)
    rows = view.children
    ids = [r.name for r in rows]
    # stock's Volume and Album Display is not offered; Folder skip is the Library's
    assert len(rows) == 22 and 's11' not in ids and 's12' not in ids
    assert [n for n in section_names(view) if n] == ['§Listening', '§Resume', '§Level', '§Channels', '§Output']
    at = {r.name or icon(r) or section_names(view)[k]: k for k, r in enumerate(rows)}
    assert (at['§Listening'], at['s3'], at['s2']) == (0, 1, 2)  # Play Mode, then EQ
    assert at['playset_gapless'] == at['s7'] + 1 and at['playset_memplay'] == at['s6'] + 1  # Crossfade, Resume Songs
    assert at['§Resume'] == at['s6'] - 1 and at['s8'] == at['playset_memplay'] + 1  # Require Output, after Resume Songs
    assert at['§Level'] == at['s0'] - 1
    balance = [k for k, r in enumerate(rows) if icon(r) == 'playset_balance']
    assert balance == [at['§Channels'] + 1, at['§Channels'] + 2] and at['§Channels'] == at['s10'] + 1  # Mono, Swap L/R
    assert at['§Output'] == balance[1] + 1 and (at['s1'], at['s4'], at['s5']) == (19, 20, 21)  # Filters, DSD, USB last
    # that page's rows, where V1.32 had them: the two volumes before Balance
    assert [at['playset_maxvol'], at['playset_bootvol'], at['s10']] == list(range(at['s9'] + 1, at['s9'] + 4))
    assert 'playset_covermode' not in at and 'playset_folderjump' not in at


@pytest.mark.parametrize('crossfade', [0, 1])
def test_playback_s_gapless_row_is_refused_ahead_of_stocks_click_while_crossfade_is_on(fw, stock_gapless, crossfade):
    ui, win, view, settings, _ = settings_page(fw, 'playset_page', 'scroll_view_playset', XFADE=str(crossfade).encode())
    stock_clicks, toasts = [], []
    stock = C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_void_p)(lambda ctx, event: stock_clicks.append(ctx) or 0)

    def stock_rows(*_):
        for i in range(13):
            item = ui.add('list_item', view, (0, 0, 375, 70), f's{i}')
            button = ui.add('button', item, (20, 0, 335, 70), str(i))
            if i == 7:  # Gapless: its switch in its button, stock's click on the button
                ui.add('image', button, (282, 0, 50, 70), 'img_gapless7', image='switch_on')
                ui.on(button.addr, EVT_CLICK, C.cast(stock, C.c_void_p).value, button.addr)
        return 0
    fw.mock('stock_audioset_trampoline', stock_rows)
    fw.mock('navigator_to_with_context', lambda page, info, *_: toasts.append(C.string_at(info + 8).decode()) or 0)
    fw.fn('ringnav_audioset', C.c_int, C.c_void_p, C.c_void_p)(win.addr, None)
    button = next(r for r in view.children if r.name == 's7').children[0]
    for kind, fn, ctx in reversed(button.handlers):  # AWTK: the newest first, until one returns RET_STOP
        if kind == EVT_CLICK and C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_void_p)(fn)(ctx, 0) == 11:
            break
    assert (len(stock_clicks), toasts) == ((0, ['Crossfade needs Gapless']) if crossfade else (1, []))


def test_sound_s_volume_rows_open_stock_s_pages(fw):
    ui, win, view, settings, _ = settings_page(fw, 'playset_page', 'scroll_view_playset')
    playset(fw, ui, view)
    fw.fn('ringnav_audioset', C.c_int, C.c_void_p, C.c_void_p)(win.addr, None)
    ours = {icon(r): r for r in view.children if not r.name}
    opened = []
    fw.mock('navigator_to', lambda name, *_: opened.append(C.string_at(name).decode()))
    for key in ('playset_maxvol', 'playset_bootvol'):
        assert 'list_into' in [c.props.get('image') for c in ours[key].walk()]
        click(ui, ours[key])
    assert opened == ['playset/maxvol_page', 'playset/bootvol_page']
    # stock's rows, stock's translations
    assert [C.string_at(c[1][1]) for c in fw.calls('widget_set_tr_text')] == [b'playset_maxvol', b'playset_bootvol']


def test_the_library_is_stocks_playback_page_again_with_the_library_rows(fw, st):
    """Home's Library (settings_open): Playback's page with the library's rows under Artists and Folders, the Library's
    two hide switches and a row for Cover Flow's page."""
    ui, win, view, settings, _ = settings_page(fw, 'playset_page', 'scroll_view_playset')
    fw.var('fw_ctx_artist_type', C.c_int).value = 1
    audioset = fw.fn('ringnav_audioset', C.c_int, C.c_void_p, C.c_void_p)
    sub = {}

    def open_page(name, *_):
        page = ui.window('playset_page')
        nav = ui.add('view', page, (0, 0, 375, 26), 'view_navbar')
        ui.add('label', nav, (0, 0, 375, 26), 'title')
        sub_view = ui.add('scroll_view', page, (0, 26, 375, 294), 'scroll_view_playset')
        playset(fw, ui, sub_view)
        audioset(page.addr, None)
        sub.update(name=C.string_at(name), title=ui.text(nav.children[0]), rows=list(sub_view.children), view=sub_view)
        return 0

    fw.mock('navigator_to', open_page)
    fw.fn('settings_open', C.c_int, C.c_void_p, C.c_void_p)(0, None)  # SETTINGS_LIBRARY
    assert sub['name'] == b'playset/playset_page' and sub['title'] == 'Library'
    assert section_names(sub['view']) == ['§Artists'] + [None] * 4 + ['§Folders'] + [None] * 6
    rows = sub['rows']
    ours, (skip, art), hides, (cover,) = rows[1:5] + rows[6:7], rows[7:9], rows[9:11], rows[11:]
    # stock's Folder skip, then Folder Album Cover (a row of stock's Volume and Album Display)
    assert skip.name == 's12' and icon(art) == 'playset_foldercover' and ui.text(label_of(art)) == 'Folder Album Cover'
    assert [ui.text(label_of(h)).split(': ')[0] for h in hides] == ['Hide Folder', 'Hide Hi-Res']
    assert ui.text(label_of(cover)) == 'Cover Flow' and 'list_into' in [c.props.get('image') for c in cover.walk()]
    was = g(fw, 'g_foldercover_flag')
    for r in ours + [art] + hides:
        click(ui, r)
    # the library's rows, by the setting each saves: Artists, Album View under it, Artist album order, Year order, Folder
    # Root, Folder Album Cover, the hides
    assert [key for key, _ in settings.written] == ['ARTISTTYPE', 'ALBUMTYPE', 'ARTISTAZ', 'YEAROLD', 'FOLDERROOT',
                                                     'FOLDERCOVER', 'HIDEFOLDER', 'HIDEHIRES']
    assert g(fw, 'g_foldercover_flag') == (not was) and switch(art) == ('switch_off' if was else 'switch_on')
    again = ui.add('scroll_view', ui.window('playset_page'), (0, 26, 375, 294), 'scroll_view_playset')
    playset(fw, ui, again)
    audioset(ui.top.addr, None)
    assert len(again.children) == 22  # the next open is Sound again


def test_artists_toggles_stocks_artist_type(fw):
    ui, win, view, settings, _ = settings_page(fw, 'playset_page', 'scroll_view_playset')
    fw.var('fw_ctx_artist_type', C.c_int).value = 1
    fw.fn('pod_rows', None, C.c_void_p, C.c_char_p, C.c_int, C.c_int, C.c_void_p)(win.addr, b'scroll_view_playset', 4, 1, (C.c_char_p * 1)(b'x'))
    artists = view.children[0]
    assert ui.text(label_of(artists)) == 'Artists: Album Artist'
    click(ui, artists)
    assert fw.var('fw_ctx_artist_type', C.c_int).value == 0 and ui.text(label_of(artists)) == 'Artists: Artist'
    assert settings.written == [('ARTISTTYPE', 0)]


POD_ALBUM_GRID = POD['POD_ALBUM_GRID']  # navigation.h


def album_view(fw, grid):
    """Library & Folders' Album View row alone, stock's Albums mode at grid."""
    ui, win, view, settings, _ = settings_page(fw, 'playset_page', 'scroll_view_playset')
    mode = fw.var('fw_ctx_album_modetype', C.c_int)
    mode.value = grid
    fw.fn('pod_rows', None, C.c_void_p, C.c_char_p, C.c_int, C.c_int, C.c_void_p)(win.addr, b'scroll_view_playset', POD_ALBUM_GRID, 1, (C.c_char_p * 1)(b'x'))
    return ui, view.children[0], settings, mode


@pytest.mark.parametrize('grid', [0, 1])
def test_album_view_reads_and_flips_stocks_albums_mode(fw, grid):
    """Albums' list or grid is stock's album_modetype and PLAYSET ALBUMTYPE; its switch is on the toolbar the themes hide."""
    ui, row_, settings, mode = album_view(fw, grid)
    words = ['List', 'Grid']
    assert ui.text(label_of(row_)) == f'Album View: {words[grid]}'
    click(ui, row_)
    assert mode.value == 1 - grid and ui.text(label_of(row_)) == f'Album View: {words[1 - grid]}'
    assert settings.written == [('ALBUMTYPE', 1 - grid)] and not fw.calls('album_covermode')  # no Albums page open: none to rebuild


@pytest.mark.parametrize('acts', [1, 0])
def test_album_view_runs_stocks_switch_on_an_open_albums_page(fw, acts):
    """Quick Settings opens the settings over Albums. Stock's own click then flips the mode, saves it and rebuilds that page's
    table; where it does nothing (no switch in the toolbar: its batch-select state) the row still flips and saves."""
    ui, row_, settings, mode = album_view(fw, 0)
    albums = ui.window('album_page', top=False)

    def switch(win, event, *_):
        mode.value ^= acts
        return 0
    fw.mock('album_covermode', switch)
    click(ui, row_)
    assert [a[0] for _, a in fw.calls('album_covermode')] == [albums.addr] and mode.value == 1
    assert ui.text(label_of(row_)) == 'Album View: Grid' and settings.written == ([] if acts else [('ALBUMTYPE', 1)])


def pod_rows(fw, win, view_name, first, n):
    fw.fn('pod_rows', None, C.c_void_p, C.c_char_p, C.c_int, C.c_int, C.c_void_p)(
        win.addr, view_name.encode(), first, n, (C.c_char_p * n)(*[b'icon'] * n))


def test_cover_flow_sort_steps_and_refresh_says_when(fw):
    ui, win, view, settings, _ = settings_page(fw, 'display_page', 'scroll_view_display')
    Files(fw)
    toasts = []
    fw.mock('navigator_to_with_context', lambda name, info, *_: toasts.append(C.string_at(info + 8)) and 0)
    assert POD['POD_CF_REFRESH'] == POD['POD_CF_SORT'] + 1  # one call builds both
    pod_rows(fw, win, 'scroll_view_display', POD['POD_CF_SORT'], 2)
    sort, refresh = view.children
    first, action = ui.text(label_of(sort)), ui.text(label_of(refresh))
    click(ui, sort)
    assert ui.text(label_of(sort)) != first and not toasts  # the next sort, shown
    click(ui, refresh)
    assert ui.text(label_of(refresh)) == action and fw.calls('image_manager_unload_all')
    assert len(toasts) == 1 and toasts[0]  # nothing in view changes: a toast says when


def test_scan_song_durations_turned_off_cancels_a_pass(fw):
    from test_durations import Ds
    ui, win, view, settings, _ = settings_page(fw, 'display_page', 'scroll_view_display', SCANDURATIONS=b'1')
    pod_rows(fw, win, 'scroll_view_display', POD['POD_SCAN_DURATIONS'], 1)
    state = fw.var('durations__ds', Ds)
    state.due = 1  # an update's end, its paths not read yet
    click(ui, view.children[0])
    assert settings.written == [('SCANDURATIONS', 0)] and state.cancel and not state.due


@pytest.mark.parametrize('was', [0, 1])
def test_key_tone_shows_click_with_headphones_while_on(fw, st, scratch, was):
    ui, win, view, settings, _ = settings_page(fw, 'controls_page', 'scroll_view_controls')
    g(fw, 'g_keytone_flag', was)
    pod_rows(fw, win, 'scroll_view_controls', POD['POD_KEYTONE'], 1)
    item = ui.add('list_item', view, (0, 0, 375, 70), 'click_hp')
    button = ui.add('button', item, (20, 0, 335, 70))
    hp = ui.add('hscroll_label', button, (72, 0, 260, 70))
    slot = scratch['setting_label'] + SETTING['SETTING_KEYTONEHP'] * C.sizeof(C.c_void_p)  # Click With Headphones' label
    C.c_void_p.from_address(C.addressof(fw.var('st', C.c_char)) + slot).value = hp.addr
    tone = view.children[0]
    assert switch(tone) == ('switch_on' if was else 'switch_off')
    click(ui, tone)
    assert g(fw, 'g_keytone_flag') == (not was) and item.visible == (not was)
    assert settings.written == [('KEYTONE', int(not was))] and [c[1][0] for c in fw.calls('widget_layout')] == [view.addr]


@pytest.mark.parametrize('on', [1, 0])
def test_eq_per_output_turned_off_forgets_the_outputs_eq(fw, on):
    config = Settings(fw, EQOUTPUT=str(on).encode())
    assert pod_value(fw, 'POD_EQ_OUTPUT') == on
    fw.fn('ringnav_eq_output_toggle', None)()
    assert pod_value(fw, 'POD_EQ_OUTPUT') == (not on) and config.written == [('EQOUTPUT', int(not on))]
    assert bool(fw.calls('fw_unlink')) == bool(on)  # off: what plays stays, the owner's file goes


def test_the_librarys_rows_take_its_constructors_live_words(fw):
    """Under the Library's own list the row's body and icon x are the ipod.json words theme_boot wrote."""
    body, icon_x = O['LIBRARY_ROW_BODY'], O['LIBRARY_ROW_ICON_X']
    saved = C.c_ushort.from_address(body).value, C.c_ushort.from_address(icon_x).value
    try:
        C.c_ushort.from_address(body).value, C.c_ushort.from_address(icon_x).value = 52, 14
        ui, win, view, settings, _ = settings_page(fw, 'localmusic_page', 'scroll_view_localmusic')
        list_row = fw.fn('list_row', C.c_void_p, C.c_void_p, C.c_char_p, C.c_void_p, C.c_void_p)
        label = ui.nodes[list_row(view.addr, b'music_artist', None, None)]
        other = ui.nodes[list_row(ui.add('scroll_view', win, (0, 26, 375, 294), 'scroll_view_playset').addr, b'icon', None, None)]
        button, icon = label.parent, label.parent.children[0]
        assert button.box[:3] == other.parent.box[:3] and button.box[3] == 52  # a settings row, the body's height
        assert icon.box[0] == 14 != other.parent.children[0].box[0] and icon.props['image'] == 'music_artist'
        assert icon.box[3] == label.box[3] == 52 and icon.box[0] + icon.box[2] <= label.box[0]
        assert not button.handlers  # no click: a row that only shows
    finally:
        C.c_ushort.from_address(body).value, C.c_ushort.from_address(icon_x).value = saved


# Buttons lock and Quick Settings.
def test_buttons_lock_lists_its_four_choices_and_a_pick_moves_the_check(fw):
    ui, win, view, settings, _ = settings_page(fw, 'keylock_page', 'scroll_view_keylock')
    old = ui.add('list_item', view)
    assert fw.fn('ringnav_keylock_rows', C.c_int, C.c_void_p)(win.addr) == 0
    names = [ui.text(label_of(r)) for r in view.children]
    assert old not in view.children and len(set(names)) == 4 and all(names)  # four choices, named apart
    checks = lambda: [r.children[0].children[0].props['image'] for r in view.children]
    assert checks() == ['select', 'unselect', 'unselect', 'unselect']
    click(ui, view.children[2])
    assert checks() == ['unselect', 'unselect', 'select', 'unselect']
    assert (g(fw, 'g_keylock_flag'), g(fw, 'g_keylock_mode')) == (1, 2)  # stock's: 2 the buttons
    assert settings.written == [('LOCKMODE', 2), ('LOCKFLAG', 1)]


class Quick:
    """Quick Settings (statusbar_dialog): its icons and labels by stock's names, opened through its init."""
    ICONS = ['img_wifiswitch', 'img_btswitch', 'img_lock', 'img_gain', 'img_usbmode', 'img_po', 'img_playset', 'img_sysset']

    def __init__(self, fw, st):
        self.fw, self.st = fw, st
        theme(fw)
        self.ui = Ui(fw)
        g(fw, 'g_backlight_status', 1)
        self.win = self.ui.window('statusbar_dialog', kind='dialog')
        self.menu = self.ui.add('view', self.win, (0, 40, 375, 200), 'view_menu')
        self.menu_was = self.menu.box
        self.icons = {n: self.ui.add('image', self.menu, (10 * i, 10, 50, 50), n) for i, n in enumerate(self.ICONS)}
        self.ui.add('label', self.menu, (0, 0, 80, 20), 'label_lock')
        for n in ('image0', 'image1'):
            self.ui.add('image', self.win, (0, 0, 10, 10), n)
        self.slider = self.ui.add('slider', self.ui.add('view', self.win, (0, 250, 375, 60)), (20, 10, 335, 30), 'slider_backlight')
        self.timers: list = []
        fw.mock('timer_add', lambda fn, ctx, ms, *_: self.timers.append((fn, i32(ms))) or len(self.timers))
        fw.mock('pointer_event_init', lambda out, kind, *_: C.memmove(out, struct.pack('<i', i32(kind)), 4) or out)
        self.dispatched: list = []
        fw.mock('widget_dispatch_event_to_target_recursive',
                lambda w, e, *_: self.dispatched.append((w, C.c_int.from_address(e).value)) and 0)
        self.opened = fw.fn('ringnav_quick_settings', C.c_int, C.c_void_p, C.c_void_p)(self.win.addr, None)

    def fn(self, name):
        return C.cast(getattr(self.fw.lib, ui_name(self.fw.lib, name)), C.c_void_p).value

    def press(self, name, x=30, y=40):
        event = C.create_string_buffer(0x40)
        struct.pack_into('<iii', event, O['EVENT_X'], x, y, 0)
        self.event = event
        self.ui.pressed = 1
        return self.ui.fire(self.icons[name], O['EVT_POINTER_DOWN'], C.addressof(event))

    def dispatch(self, name, kind):
        event = C.create_string_buffer(0x40)
        struct.pack_into('<i', event, O['EVENT_TYPE'], kind)
        return self.fw.fn('ringnav_dispatch', C.c_int, C.c_void_p, C.c_void_p)(self.icons[name].addr, event)

    def hold(self):
        """The hold timer, run as the timer manager would at RATE_HOLD_MS."""
        fn = [f for f, ms in self.timers if f == self.fn('quick_long')][-1]
        return C.CFUNCTYPE(C.c_int, C.c_void_p)(fn)(None)


def test_quick_settings_names_the_lock_and_arms_three_holds(fw, st):
    quick = Quick(fw, st)
    assert quick.ui.text(quick.win.child('label_lock')) == 'Off' and quick.icons['img_lock'].props['image'] == 'drop_keylock'
    assert [quick.icons[n].props.get('_quick_hold') for n in Quick.ICONS] == [1, 2, None, None, None, None, 3, None]
    down = quick.fn('quick_down')  # the three holds, and the lock's and the gain's tiles (stock's other buttons gone)
    assert [len(quick.ui.handled(quick.icons[n], down)) for n in Quick.ICONS] == [1, 1, 1, 1, 0, 0, 1, 0]
    cancel = quick.fn('quick_cancel')
    assert quick.ui.handled(quick.win, cancel) == [quick.win.addr] * 3  # destroy, close, background


@pytest.mark.parametrize('name, page', [('img_wifiswitch', b'systemset/wifi_page'), ('img_btswitch', b'systemset/bluetooth_page'),
                                        ('img_playset', b'playset/equalizer_page')])
def test_a_held_icon_opens_its_page_and_its_release_doesnt_click(fw, st, name, page):
    quick = Quick(fw, st)
    quick.press(name)
    assert quick.timers[-1] == (quick.fn('quick_long'), O['RATE_HOLD_MS'])
    quick.hold()
    assert [C.string_at(c[1][0]) for c in fw.calls('navigator_to')] == [page]
    assert [c[1][0] for c in fw.calls('dialog_quit')] == [quick.win.addr]
    assert quick.dispatched == [(quick.win.addr, O['EVT_POINTER_ABORT'])]  # the press ends before the window does
    assert quick.dispatch(name, EVT_CLICK) == 11 and not fw.calls('stock_dispatch_trampoline')  # STOP
    quick.press(name)  # the next press is a press again
    assert quick.icons[name].props['_quick_hold'] > 0


def test_a_release_before_the_hold_is_stocks_tap(fw, st):
    quick = Quick(fw, st)
    quick.press('img_btswitch')
    quick.dispatch('img_btswitch', O['EVT_POINTER_UP_BEFORE'])
    assert fw.calls('timer_remove')
    quick.ui.pressed = 0
    quick.hold()  # a timer that fired anyway: the finger is up, nothing opens
    assert not fw.calls('navigator_to') and not fw.calls('dialog_quit')


def eq_under(quick, *over):
    """The EQ page open with the windows named over it, then the status bar, then Quick Settings on top."""
    ui = quick.ui
    eq = ui.window('equalizer_page', top=False)
    pages = [ui.window(name, top=False) for name in over]
    ui.add('system_bar', ui.wm, name='system_bar')
    ui.wm.children.remove(quick.win)
    ui.wm.children.append(quick.win)
    return eq, pages


def test_an_open_eq_page_on_top_is_already_the_goal(fw, st):
    quick = Quick(fw, st)
    eq_under(quick)
    quick.press('img_playset')
    quick.hold()
    assert fw.calls('dialog_quit') and not fw.calls('navigator_to') and not fw.calls('window_manager_close_window_force')


def test_an_eq_page_under_another_closes_and_the_new_one_opens_over_that_page(fw, st):
    """#397: Quick Settings' hold opened the EQ, Return's hold opened Now Playing over it, and the next hold opened
    nothing, as the EQ page was open. Its one state is let go and its window closed, then the new one opens over
    Now Playing, so its Return goes back there."""
    quick = Quick(fw, st)
    eq, (np_,) = eq_under(quick, 'playing_page')
    quick.press('img_playset')
    quick.hold()
    assert [a[1] for _, a in fw.calls('window_manager_close_window_force')] == [eq.addr]
    assert [C.string_at(c[1][0]) for c in fw.calls('navigator_to')] == [b'playset/equalizer_page']
    assert np_ in quick.ui.wm.children


def test_a_tap_on_the_lock_turns_touch_lock_on_and_off(fw, st):
    """The tile's Touch Lock: Everything (stock's mode 3, both) or off."""
    quick = Quick(fw, st)
    first = quick.ui.text(quick.win.child('label_lock'))
    names, images, locks = [], [], []
    for _ in range(4):
        fw.fn('ringnav_quick_lock', C.c_int, C.c_void_p, C.c_void_p)(quick.win.addr, None)
        names.append(quick.ui.text(quick.win.child('label_lock')))
        images.append(quick.icons['img_lock'].props['image'])
        locks.append((g(fw, 'g_keylock_flag'), g(fw, 'g_keylock_mode')))
    assert locks == [(1, 3), (0, 3)] * 2
    assert names[1] == names[3] == first != names[0] == names[2]  # named, back to where it began
    assert images[0] == images[2] != images[1] == images[3]  # one image locked, another not


def icons_invalidated(fw, quick):
    """The tiles repainted, in order (the window's own repaint, for the focus a touch moves, left out)."""
    return [c[1][0] for c in fw.calls('widget_invalidate_force') if c[1][0] != quick.win.addr]


def test_a_pressed_tile_repaints_under_the_finger_and_after(fw, st):
    quick = Quick(fw, st)
    gain, lock = quick.icons['img_gain'].addr, quick.icons['img_lock'].addr
    quick.press('img_gain')
    assert icons_invalidated(fw, quick) == [gain]
    quick.press('img_lock')
    assert icons_invalidated(fw, quick)[1:] == [gain, lock]
    quick.dispatch('img_lock', O['EVT_POINTER_UP_BEFORE'])
    assert icons_invalidated(fw, quick)[-1] == lock


def test_closing_quick_settings_forgets_the_press(fw, st):
    quick = Quick(fw, st)
    quick.press('img_gain')
    quick.ui.fire(quick.win, EVT_DESTROY)
    quick.dispatch('img_gain', O['EVT_POINTER_UP_BEFORE'])  # nothing pressed now: nothing repainted
    assert icons_invalidated(fw, quick) == [quick.icons['img_gain'].addr]


# The library scan's refresh of a row it already holds.
MAP = 0x100022  # MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE
ROW_HIGHS = high_halves(2)  # song_row's
libc.munmap.argtypes = [C.c_void_p, C.c_size_t]


@contextlib.contextmanager
def mapped(*pages):
    """The pages (address, size) mapped where asked for the test; whatever got mapped is unmapped after,
    whether the setup failed or not."""
    held = []
    try:
        for at, size in pages:
            got = libc.mmap(at, size, 3, MAP, -1, 0)
            if got not in (None, C.c_void_p(-1).value):
                held.append((got, size))
            assert got == at, f'{at:#x} is taken'
        yield
    finally:
        for got, size in held:
            libc.munmap(got, size)


@pytest.fixture
def song_row():
    """A songtable row with its name (+8) and path (+0xc), as a 64-bit read of each finds them: on the
    Q2 they are 4-byte pointers, here P() reads 8, so the name's high half is the path's low half.
    Their pages sit at addresses that make that so, at this file's two high halves (conftest.high_halves):
    the name at the first << 32, the path at the second << 32 | the first. The trick holds two pointers
    only: the CUE branch reads the row's tags at a 4-byte stride (0x10, 0x14...), which no 64-bit layout
    holds, so it belongs to test/patch.py, which runs the MIPS build (docs/building.md, Limits)."""
    name_at, path_at = ROW_HIGHS[0] << 32, ROW_HIGHS[1] << 32 | ROW_HIGHS[0]
    record = C.create_string_buffer(0x60)

    def fill(name, path, cue=(0, 0)):
        C.memmove(name_at, name + b'\0', len(name) + 1)
        C.memmove(path_at, path + b'\0', len(path) + 1)
        struct.pack_into('<Q', record, O['REC_NAME'], name_at)
        struct.pack_into('<I', record, O['REC_PATH'] + 4, path_at >> 32)  # with the name's high half, the path
        struct.pack_into('<ii', record, O['REC_CUE_START'], *cue)
        return C.addressof(record)
    with mapped((name_at, 0x1000), (path_at & ~0xfff, 0x10000)):
        yield fill


class Scan:
    """toolsGetMusicInfo's tags for the file, TagLib's open, and the statements the database got."""
    FIELDS = {'album': 0, 'songer': 0x100, 'style': 0x200, 'name': 0x280, 'composer': 0x480, 'albumsonger': 0x580}

    def __init__(self, fw, readable=1, info=1, exists=1, **tags):
        self.tags = {'album': b'Record', 'songer': b'Band', 'style': b'Rock', 'name': b'Song', 'composer': b'Writer',
                     'albumsonger': b'The Band'} | tags
        self.numbers = (1999, 2, 7)  # year, disc, track: toolsGetMusicInfo's from +0x680
        self.sql: list = []
        Files(fw)
        fw.mock('toolsCheckItemExist', lambda *_: exists)
        fw.mock('taglib_file_new', lambda *_: 0x5000)
        fw.mock('taglib_file_tag', lambda *_: readable)
        fw.mock('toolsGetMusicInfo', lambda a, out, path, *_: self.info(out) if info else 0)
        fw.mock('toolsHanziToPinyin', lambda s, key, *_: C.memmove(key, C.string_at(s) + b'\0', len(C.string_at(s)) + 1) and 0)
        fw.mock('toolsTrimLeft', lambda s, *_: self.trim(s, bytes.lstrip))
        fw.mock('toolsTrimRight', lambda s, *_: self.trim(s, bytes.rstrip))
        fw.mock('toolsUpdateDbTable', lambda db, sql, *_: self.sql.append((C.string_at(db), C.string_at(sql).decode())) and 0)
        self.refresh = fw.fn('ringnav_scan_refresh', C.c_int, C.c_void_p, C.c_char_p, C.c_int)

    def info(self, out):
        for key, at in self.FIELDS.items():
            C.memmove(out + at, self.tags[key] + b'\0', len(self.tags[key]) + 1)
        C.memmove(out + 0x680, struct.pack('<3i', *self.numbers), 12)
        return 1

    @staticmethod
    def trim(s, how):
        value = how(C.string_at(s))
        C.memmove(s, value + b'\0', len(value) + 1)


def test_a_rescanned_song_keeps_its_row_and_takes_its_files_tags(fw, song_row):
    """Only that row (its name, path and CUE bounds) is updated: its ID, creation time and play count stay,
    so saved queues and favourites still name the same song."""
    scan = Scan(fw)
    assert scan.refresh(song_row(b'01 Song.flac', b'/mnt/mmc/Band/01 Song.flac'), b'songtable', 0) == 1
    assert scan.sql == [(b'/mnt/data/database.db',
                         "update songtable set album='Record',songer='Band',style='Rock',name='Song',composer='Writer',"
                         f"albumsonger='The Band',Initial={ord('S')},year=1999,track=7,cd_num=2 where filename='01 Song.flac' "
                         "and fileurl='/mnt/mmc/Band/01 Song.flac' and time=0 and time_end=0")]


def test_a_quote_in_a_tag_or_path_is_doubled(fw, song_row):
    scan = Scan(fw, songer=b"Guns N' Roses")
    scan.refresh(song_row(b"It's.flac", b"/mnt/mmc/It's.flac"), b'songtable', 0)
    sql = scan.sql[0][1]
    assert "songer='Guns N'' Roses'" in sql and "filename='It''s.flac'" in sql and "fileurl='/mnt/mmc/It''s.flac'" in sql


@pytest.mark.parametrize('title, initial', [(b'abc', 'A'), (b'  zed', 'Z'), (b'9 Lives', '*'), (b'!Hey', '#'), (b'', 'N'), (b'(null)', 'N')])
def test_the_initial_is_the_titles_else_the_file_names(fw, song_row, title, initial):
    scan = Scan(fw, name=title)
    scan.refresh(song_row(b'name.flac', b'/mnt/mmc/name.flac'), b'songtable', 0)
    assert f',Initial={ord(initial)},' in scan.sql[0][1]


@pytest.mark.parametrize('readable, info', [(0, 1), (1, 0)])
def test_a_file_without_readable_tags_keeps_the_old_ones(fw, song_row, readable, info):
    scan = Scan(fw, readable=readable, info=info)
    assert scan.refresh(song_row(b'a.flac', b'/mnt/mmc/a.flac'), b'songtable', 0) == 1 and not scan.sql


def test_a_statement_that_wont_fit_is_never_run(fw, song_row):
    scan = Scan(fw)
    assert scan.refresh(song_row(b'a.flac', b'/mnt/mmc/' + b"'" * 4200), b'songtable', 0) == 1 and not scan.sql


# The crash log's records (crash_note): the file in progress, and every nth a line with demo's memory.
class Proc:
    """open/read/write/close over files in memory: /proc/self/statm's pages, and what the C wrote."""
    def __init__(self, fw, statm=b'5000 1234 300 10 0 900 0\n'):
        self.files = {'/proc/self/statm': statm} if statm is not None else {}
        self.fds: dict = {}
        self.flags: list = []
        fw.mock('fw_open', self.open)
        fw.mock('fw_read', lambda fd, out, n, *_: self.read(fd, out, n))
        fw.mock('fw_write', lambda fd, data, n, *_: self.write(fd, C.string_at(data, n)))
        fw.mock('fw_close', lambda fd, *_: self.fds.pop(fd) and 0)

    def open(self, path, flags, *_):
        path = C.string_at(path).decode()
        if not flags & 3 and path not in self.files:
            return -1
        self.flags.append((path, flags & 0xffffffff))
        if flags & 0x200:
            self.files[path] = b''
        self.files.setdefault(path, b'')
        fd = 10 + len(self.fds)
        self.fds[fd] = [path, 0]
        return fd

    def read(self, fd, out, n):
        path, at = self.fds[fd]
        data = self.files[path][at:at + n]
        C.memmove(out, data, len(data))
        self.fds[fd][1] += len(data)
        return len(data)

    def write(self, fd, data):
        self.files[self.fds[fd][0]] += data
        return len(data)


def crash_note(fw, n, path, every=3):
    fw.fn('crash_note', None, C.c_char_p, C.c_char_p, C.c_char_p, C.c_uint, C.c_void_p)(path, b'/tmp/file', b'/tmp/log', every, n)


def test_the_crash_log_holds_the_file_in_progress_and_every_nth_with_demos_memory(fw):
    proc, n = Proc(fw), (C.c_uint * 2)()
    for i in range(1, 8):
        crash_note(fw, n, b'/mnt/mmc/%d.flac' % i)
        assert proc.files['/tmp/file'] == b'/mnt/mmc/%d.flac\n' % i
    assert proc.files['/tmp/log'] == b'3 4936 /mnt/mmc/3.flac\n6 4936 /mnt/mmc/6.flac\n'  # resident pages of 4 kB
    assert list(n) == [7, len(proc.files['/tmp/log'])]
    log_opens = [f for p, f in proc.flags if p == '/tmp/log']  # the Q2's (MIPS) flags: O_APPEND 8, O_TRUNC 0x200
    assert log_opens[0] & 0x200 and not log_opens[0] & 8 and log_opens[1] & 8 and not log_opens[1] & 0x200


def test_a_new_demo_starts_the_log_afresh_and_it_stops_at_64_kb(fw):
    proc, n = Proc(fw), (C.c_uint * 2)()
    proc.files['/tmp/log'] = b'last demo\n'
    crash_note(fw, n, b'/a', every=1)
    assert proc.files['/tmp/log'] == b'1 4936 /a\n'
    n[1] = 65536
    crash_note(fw, n, b'/b', every=1)
    assert proc.files['/tmp/log'] == b'1 4936 /a\n' and proc.files['/tmp/file'] == b'/b\n'


def test_a_long_path_is_cut_in_the_log_and_unreadable_memory_is_0(fw):
    proc, n = Proc(fw, statm=None), (C.c_uint * 2)()
    crash_note(fw, n, b'/' + b'p' * 700, every=1)
    assert proc.files['/tmp/log'] == b'1 0 /' + b'p' * 499 + b'\n'


def test_the_library_scan_notes_each_file_it_reads(fw):
    proc = Proc(fw)
    Files(fw)
    info = (C.c_char * 0x698)()
    for i in range(500):
        fw.fn('ringnav_music_info', C.c_int, C.c_int, C.c_void_p, C.c_char_p)(0, info, b'/mnt/mmc/%d.mp3' % i)
    assert proc.files['/tmp/q2-scan-file'] == b'/mnt/mmc/499.mp3\n'
    assert proc.files['/tmp/q2-scan.log'] == b'500 4936 /mnt/mmc/499.mp3\n'


# An Ogg file whose comment header is over OGG_TAGS_MAX: xiph.c reads it, not TagLib.
def comments(*items, vendor=b'libopus'):
    return struct.pack('<I', len(vendor)) + vendor + struct.pack('<I', len(items)) + b''.join(struct.pack('<I', len(c)) + c for c in items)


BIG = b'P=' + b'v' * (4 << 20)


def fix_id3(fw):
    """Stock's toolsFixId3ErrorCode as it treats UTF-8 text: out is the text."""
    fw.mock('toolsFixId3ErrorCode', lambda latin, latin1, utf8, out, k, *_: C.memmove(out, C.string_at(utf8) + b'\0', len(C.string_at(utf8)) + 1) and 0)


@pytest.mark.parametrize('a', [0, 1])
def test_an_oversized_ogg_header_is_read_field_by_field(fw, a):
    genre = b' / '.join(b'g%02d' % i + b'x' * 20 for i in range(8))
    Files(fw, {'/mnt/mmc/a.opus': opus(b'OpusTags' + comments(
        b'TITLE=Song', b'ARTIST=Band', b'ALBUM=Record', b'GENRE=' + genre, b'COMPOSER=Writer', b'ALBUMARTIST=The Band',
        b'DATE=1999', b'TRACKNUMBER=7', b'DISCNUMBER=2', b'MQAENCODER=x', BIG))})
    fix_id3(fw)
    info = (C.c_char * 0x698)()
    assert fw.fn('ringnav_music_info', C.c_int, C.c_int, C.c_void_p, C.c_char_p)(a, info, b'/mnt/mmc/a.opus') == 1
    at = lambda o: C.string_at(C.addressof(info) + o)
    assert [at(o) for o in (0x280, 0x100, 0, 0x480, O['MUSIC_INFO_ALBUM_ARTIST'])] == [b'Song', b'Band', b'Record', b'Writer', b'The Band']
    assert at(0x200) == b' / '.join(genre.split(b' / ')[:5]) and len(at(0x200)) == 0x7f  # whole entries in 0x7f bytes
    year, disc, track, flags, rate = struct.unpack_from('<5i', info, 0x680)
    assert (year, disc, track) == (1999, 2, 7) and flags & 0x100  # MQA
    assert (rate, flags & 16) == ((48000, 16) if a else (0, 0))  # the audio properties, asked for
    assert not fw.calls('stock_music_info_trampoline')


def test_a_small_ogg_header_is_taglibs(fw):
    Files(fw, {'/mnt/mmc/a.opus': opus(b'OpusTags' + comments(b'TITLE=Song'))})
    fw.mock('stock_music_info_trampoline', lambda *_: 1)
    info = (C.c_char * 0x698)()
    fw.fn('ringnav_music_info', C.c_int, C.c_int, C.c_void_p, C.c_char_p)(0, info, b'/mnt/mmc/a.opus')
    assert len(fw.calls('stock_music_info_trampoline')) == 1


# The paused seek, and Bluetooth's start on connect.
@pytest.mark.parametrize('status, held', [(3, 43), (2, 0)])
def test_a_paused_seek_waits_for_play(fw, mcl, status, held):
    deques = Deques(fw)
    record = C.create_string_buffer(0x60)
    struct.pack_into('<i', record, O['REC_CUE_START'], 120)
    fw.var('fw_ctx_mcl_pdeqplaylist', C.c_uint).value = deques.new([C.addressof(record)])
    fw.mock('mclGetPlayStatus', lambda *_: status)
    fw.mock('player_playtime_and_length', lambda sec, total, *_: C.memmove(sec, struct.pack('<i', 42), 4) and 0)
    assert fw.fn('seek_position', C.c_int, C.c_int)(30) == held
    if status == 3:  # stock's seek resumes: the player's own, at the CUE track's offset, plays nothing
        assert [c[1][0] for c in fw.calls('mclSetSeek')] == [150] and not fw.calls('player_seek_time')
    else:
        assert [c[1][0] for c in fw.calls('player_seek_time')] == [30] and not fw.calls('mclSetSeek')


@pytest.mark.parametrize('resume, saved, start', [(1, 0, (1,)), (0, 2, (0,)), (0, 3, (1,)), (0, 1, ()), (0, 0, ())])
def test_a_headset_resumes_only_what_was_going(fw, resume, saved, start):
    Settings(fw, RESUME=str(resume).encode())
    fw.mock('mclGetSavePlayStatus', lambda *_: saved)
    fw.mock('player_save_start', lambda pause, *_: 5)
    got = fw.fn('ringnav_bt_connect_start', C.c_int, C.c_int)(1)
    assert [c[1][0] for c in fw.calls('player_save_start')] == list(start) and got == (5 if start else 0)


# The lyrics' follow (LYRIC_FOLLOW) and the page's rebuild of its rows (LYRIC_ROWS).
def lyrics(fw, st, ui, rows=20, row_h=20, h=178, np=False, page=1):
    g(fw, 'g_backlight_status', 1)
    win = ui.window('playing_page')
    lrc = ui.add('scroll_view', win, (0, 60, 375, h), 'scroll_lrc')
    for i in range(rows):
        ui.add('label', lrc, (0, i * row_h, 375, row_h))
    lrc.int_at(O['VIEW_CONTENT_H']).value = rows * row_h
    if np:
        slide = ui.add('slide_view', win, (0, 0, 375, 320), 'slide', value=page)
        st('np_lrc', C.c_void_p).value, st('np_slide', C.c_void_p).value, st('np_win', C.c_void_p).value = lrc.addr, slide.addr, win.addr
    return lrc


def follow(fw, lrc, y, ms=300):
    return fw.fn('ringnav_lyric_follow', C.c_int, C.c_void_p, C.c_int, C.c_int, C.c_int)(lrc.addr, 0, y, ms)


def test_the_lyrics_end_on_a_whole_row(fw, st):
    """178 px is no whole number of 20 px rows: the content grows to the first row top at or past the
    end plus the view, so the last offset shows a row whole at the top."""
    lrc = lyrics(fw, st, Ui(fw))
    follow(fw, lrc, 60)
    content = lrc.int_at(O['VIEW_CONTENT_H']).value
    assert (content - 178) % 20 == 0 and 400 - 178 <= content - 178 < 400 - 178 + 20
    assert [c[1][:4] for c in fw.calls('scroll_view_scroll_to')] == [(lrc.addr, 0, 60, 300)]


@pytest.fixture
def ly(fw, library):
    """np_lyrics.c's own state, ly, by field."""
    base, at = C.addressof(fw.var('np_lyrics__nl', C.c_char)), host.offsets(library.parent/'np_lyrics.o', 'nl')
    return lambda name, ctype=C.c_int: ctype.from_address(base + at[name])


@pytest.mark.parametrize('held, spun, pressed', [(1, 0, 0), (0, 2, 0), (0, 0, 1)])
def test_lyrics_the_wheel_or_a_finger_moved_stay(fw, st, ly, held, spun, pressed):
    ui = Ui(fw)
    lrc = lyrics(fw, st, ui, np=True)
    st('lyric_held').value, ly('lyric_spun').value = held, spun
    ui.pressed = pressed
    assert follow(fw, lrc, 60) == 0 and not fw.calls('scroll_view_scroll_to')


def clock(fw, start=1000):
    """time_now_ms: the list's one item, which the test moves on."""
    now = [start]
    fw.mock('time_now_ms', lambda *_: now[0])
    return now


def glided(fw, lrc, now, passes=60, ms=16):
    """The offsets the glide's steps (lyric_step, each UI pass, ms apart on the clock now) move the
    lyrics through, the view taking each one as stock's setter does."""
    fw.mock('scroll_view_set_offset', lambda w, x, y, *_: struct.pack_into('<i', lrc.block, O['SCROLL_Y'], i32(y)))
    step = fw.fn('np_lyrics__lyric_step', None, C.c_void_p)
    seen = []
    for _ in range(passes):
        now[0] += ms
        step(lrc.addr)
        seen.append(lrc.int_at(O['SCROLL_Y']).value)
    return seen


def eased(offsets, start, end):
    """Whether the offsets ease from start to end: the first step part of the way, each on from the
    last, none past the end, and there."""
    path = [start] + offsets
    return start < offsets[0] < end and all(a <= b <= end for a, b in zip(path, path[1:])) and offsets[-1] == end


def test_on_the_lyrics_page_the_follow_glides(fw, st):
    ui = Ui(fw)
    lrc = lyrics(fw, st, ui, np=True)
    animator = C.create_string_buffer(8)
    struct.pack_into('<Q', lrc.block, O['VIEW_ANIMATOR'], C.addressof(animator))
    now = clock(fw)
    follow(fw, lrc, 60)
    assert not fw.calls('scroll_view_scroll_to') and fw.calls('widget_animator_destroy')  # no jump
    assert struct.unpack_from('<Q', lrc.block, O['VIEW_ANIMATOR'])[0] == 0  # stock's animator stopped
    assert eased(glided(fw, lrc, now), 0, 60)  # the steps carry it there
    follow(fw, lrc, 10000)  # within the content: no further than its end
    assert eased(glided(fw, lrc, now), 60, lrc.int_at(O['VIEW_CONTENT_H']).value - 178)


def test_off_the_lyrics_page_the_follow_scrolls(fw, st):
    ui = Ui(fw)
    lrc = lyrics(fw, st, ui, np=True, page=0)
    st('lyric_glide').value = 1
    follow(fw, lrc, 60)
    assert st('lyric_glide').value == 0 and fw.calls('scroll_view_scroll_to')


def test_the_follow_owed_from_the_dark_scrolls_at_once(fw, st):
    """The first lit update after skipped dark ticks (ringnav_np_tick) puts the line where it is, as a dark follow
    did, rather than gliding from where the screen went off."""
    lrc = lyrics(fw, st, Ui(fw), np=True)
    st('np_stale', C.c_ubyte).value = 1
    follow(fw, lrc, 60)
    assert fw.calls('scroll_view_scroll_to') and st('lyric_glide').value == 0


NP_UPDATE = 0x53cf08  # Now Playing's update, whose lyric follow is ringnav_lyric_follow (LYRIC_FOLLOW)


@pytest.mark.parametrize('wake', ['tick', 'frame'])
def test_the_update_owed_from_the_dark_follows_at_once_whichever_runs_it_first(fw, st, wake):
    """At wake the page's timer can run before the first lit paint's update (np_update_poll): either way the owed
    update's follow scrolls, and only the next one glides."""
    lrc = lyrics(fw, st, Ui(fw), np=True)
    update = C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_int)(lambda win, force: follow(fw, lrc, 60) and 0)
    saved = C.string_at(NP_UPDATE, 12)
    claim(NP_UPDATE)
    C.memmove(NP_UPDATE, b'\x48\xb8' + struct.pack('<Q', C.cast(update, C.c_void_p).value) + b'\xff\xe0', 12)
    try:
        tick = fw.fn('ringnav_np_tick', C.c_int, C.c_void_p, C.c_int)
        g(fw, 'g_backlight_status', 0)
        tick(st('np_win', C.c_void_p).value, 0)
        g(fw, 'g_backlight_status', 1)
        if wake == 'tick':
            tick(st('np_win', C.c_void_p).value, 0)
        else:
            fw.mock('widget_set_text_utf8', lambda *_: 0)  # np_sync's album and place, none on this page
            fw.fn('np_update_poll', None)()
        assert fw.calls('scroll_view_scroll_to') and st('lyric_glide').value == 0
        tick(st('np_win', C.c_void_p).value, 0)
        assert st('lyric_glide').value == 1
    finally:
        C.memmove(NP_UPDATE, saved, 12)
        assert not libc.mprotect(NP_UPDATE & ~0xfff, 0x2000, 3)


LYRIC_ROWS = 0x53b67c  # stock's rebuild of scroll_lrc's rows, which ringnav_lyric_rows calls


def rows_rebuilt(fw, win, result=0):
    """ringnav_lyric_rows over stock's builder at its address: x86-64 standing in, returning result,
    and the page as conftest's map had it again after (bytes and protection), as nothing else runs there."""
    page = LYRIC_ROWS & ~0xfff
    saved = C.string_at(LYRIC_ROWS, 6)
    claim(LYRIC_ROWS)
    C.memmove(LYRIC_ROWS, b'\xb8' + struct.pack('<I', result) + b'\xc3', 6)  # mov eax, result; ret
    try:
        return fw.fn('ringnav_lyric_rows', C.c_int, C.c_void_p)(win.addr)
    finally:
        C.memmove(LYRIC_ROWS, saved, 6)
        assert not libc.mprotect(page, 0x2000, 3)


def test_a_rebuild_keeps_the_offset_for_the_same_song(fw, st):
    ui = Ui(fw)
    lrc = lyrics(fw, st, ui)
    lrc.int_at(O['SCROLL_Y']).value = 120
    assert rows_rebuilt(fw, ui.top, 9) == 9
    assert [c[1][:3] for c in fw.calls('scroll_view_set_offset')] == [(lrc.addr, 0, 120)]


def test_rows_for_another_song_start_at_the_top(fw, st):
    """Whatever held the old song's lyrics goes with them: the page's follow moves the new ones, and
    the rows are this song's, so the next rebuild keeps their offset."""
    ui = Ui(fw)
    lrc = lyrics(fw, st, ui, np=True)
    offsets = lambda: [c[1][:3] for c in fw.calls('scroll_view_set_offset')]
    lrc.int_at(O['SCROLL_Y']).value = 120
    st('lyric_rows_song', C.c_uint).value = 0x1234  # the last rows' song; nothing plays now
    st('lyric_held').value = 1  # the wheel moved them
    rows_rebuilt(fw, ui.top)
    assert offsets() == [(lrc.addr, 0, 0)]
    # held no more: the page's follow (off the page, a jump) takes them to the playing line, none yet
    lrc.int_at(O['SCROLL_Y']).value = 50
    fw.fn('np_lyrics__lyric_follow', None, C.c_void_p, C.c_int, C.c_int, C.c_int)(lrc.addr, 0, 0, 0)
    assert offsets() == [(lrc.addr, 0, 0)] * 2
    rows_rebuilt(fw, ui.top)
    assert offsets()[2:] == [(lrc.addr, 0, 50)]


# The status bar: the codec badge's fade, the percentage's width, the bar over the slider pages.
RET_REPEAT = 8  # AWTK's ret_t: a timer that answers it runs again, any other answer ends it


def test_a_codec_badge_fades_out_into_the_glyph_and_the_glyph_fades_in(fw, st):
    ui = Ui(fw)
    bt = ui.add('image', None, (0, 0, 30, 20), 'img_bt', image='bar_ldac')
    st('bar_bt', C.c_void_p).value = bt.addr
    timers = []
    fw.mock('timer_add', lambda fn, ctx, ms, *_: timers.append(i32(ms)) or 3)
    fade = fw.fn('status_bar__codec_fade', C.c_int, C.c_void_p)
    steps = O['CODEC_STEPS']
    answers, opacity, images = [], [], []
    for _ in range(2 * steps):
        answers.append(fade(None))
        opacity.append(fw.calls('widget_set_opacity')[-1][1][1])
        images.append(bt.props['image'])
    out, back = opacity[:steps], opacity[steps - 1:]  # CODEC_STEPS steps each way
    assert all(a > b for a, b in zip(out, out[1:])) and out[-1] == 0  # out to nothing
    assert all(a < b for a, b in zip(back, back[1:])) and back[-1] == 255  # in to whole
    swap = images.index(BT_GLYPH)  # the badge becomes the glyph unseen, and stays
    assert opacity[swap] == 0 and set(images[:swap]) == {'bar_ldac'} and set(images[swap:]) == {BT_GLYPH}
    # the CODEC_MS one-shot that ran the first step ends, a CODEC_STEP_MS timer repeats the rest, then ends
    assert answers[0] != RET_REPEAT and timers == [O['CODEC_STEP_MS']]
    assert answers[1:-1] == [RET_REPEAT] * (2 * steps - 2) and answers[-1] != RET_REPEAT
    assert st('codec_timer', C.c_uint).value == 0


@pytest.mark.parametrize('level, digits', [(5, 1), (42, 2), (100, 3)])
def test_the_percentage_is_as_wide_as_its_digits(fw, st, level, digits):
    width = fw.fn('status_bar__pct_width', C.c_int, C.c_uint)
    assert width(level) == O['BATT_PCT_W']  # until the first paint measures
    st('pct_digit').value, st('pct_sign').value = 11, 13
    assert width(level) == digits * 11 + 13


class PageBar(Bar):
    def __init__(self, fw, st):
        theme(fw)
        st('geom').value = TETHER_SET
        super().__init__(fw, 2)
        fw.mock('fw___xstat', lambda *_: -1)
        self.w['label_title'].move(60, 3, 200, 20)
        self.w['view_battery'].move(300, 2, 30, 20)
        self.w['img_state'].move(345, 2, 20, 20)
        self.ui.set_text(self.w['label_title'], 'Songs')
        self.timers: list = []
        fw.mock('timer_add', lambda fn, ctx, ms, *_: self.timers.append(fn) or 5)
        self.sync()  # stock's showface: finds the bar's widgets

    def to(self, name):
        self.ui.window(name)
        self.fw.fn('bar_sync', None, C.c_void_p)(self.bar.addr)

    def shown(self):
        """The bar as its widgets stand: each one's box, whether it shows, its image and its style."""
        return {n: (w.box, w.visible, dict(w.props)) for n, w in self.w.items()}


@pytest.mark.parametrize('name', ['backlight_page', 'maxvol_page', 'bootvol_page', 'balance_page', 'manualtime_page'])
def test_a_slider_page_or_set_time_keeps_the_bar_every_page_has(fw, st, name):
    """They once swapped it for a dark bar: the title across it in white, the clock hidden, Bluetooth and Wi-Fi
    off the screen, a battery of its own. Now the bar is the same over them as over any page."""
    bar = PageBar(fw, st)
    bar.to('about_page')
    plain = bar.shown()
    bar.to(name)
    assert bar.shown() == plain
    title = bar.w['label_title']
    assert title.box[:3] == (60, 3, 200) and not title.props.get('_final_n') and bar.w['label_clock'].visible
    assert bar.w['img_state'].props['image'] == 'bar_play'


def test_the_clocks_timer_shows_the_minute_and_rearms(fw, st):
    ui = Ui(fw)
    bar = ui.window('statusbar', top=False)
    clock = ui.add('label', bar, (150, 0, 75, 26), 'label_clock')
    fw.var('fw_ctx_system_bar', C.c_void_p).value = bar.addr
    Settings(fw)
    fw.mock('fw_time', lambda *_: 1700000000)
    fw.mock('fw_localtime_r', lambda when, out, *_: C.memmove(out, struct.pack('<3i', 40, 5, 18), 12) and out)
    timers = []
    fw.mock('timer_add', lambda fn, ctx, ms, *_: timers.append((fn, i32(ms))) or 6)
    st('clock_timer', C.c_uint).value = 9
    assert fw.fn('clock_due', C.c_int, C.c_void_p)(None) == 0
    assert ui.text(clock) == '6:05 PM' and timers == [(C.cast(fw.lib.clock_due, C.c_void_p).value, 20000)]
    assert not fw.calls('timer_remove')  # the firing timer is done: nothing else to stop


# A tap's row takes the selection (ringnav_dispatch's click).
def tap(fw, target):
    event = C.create_string_buffer(0x40)
    struct.pack_into('<i', event, O['EVENT_TYPE'], EVT_CLICK)
    return fw.fn('ringnav_dispatch', C.c_int, C.c_void_p, C.c_void_p)(target.addr, event)


def test_a_tapped_row_takes_the_selection(fw, st):
    page = Page(fw)
    fw.mock('stock_dispatch_trampoline', lambda *_: 4)
    assert tap(fw, page.rows[2].children[0]) == 4  # its title: the row that owns it
    assert page.view.props['_ringnav_index'] == 2 and st('touch_mode').value == 1
    assert page.view.addr in [c[1][0] for c in fw.calls('widget_invalidate_force')]


def test_a_tap_in_one_pane_clears_the_others(fw, st):
    page = Page(fw)
    other = page.ui.add('scroll_view', page.ui.top, (0, 200, 375, 120), 'other')
    other.byte_at(O['VIEW_VERTICAL']).value = 1
    item = page.ui.add('list_item', other, (0, 0, 375, 48))
    page.ui.add('button', item, (0, 0, 375, 48)).clickable()
    other.props['_ringnav_index'] = 0
    tap(fw, page.rows[3])
    assert other.props['_ringnav_index'] == -1 and page.view.props['_ringnav_index'] == 3
    assert other.addr in [c[1][0] for c in fw.calls('widget_invalidate_force')]


def test_a_tap_off_every_row_changes_nothing(fw, st):
    page = Page(fw)
    tap(fw, page.view)
    assert page.view.props['_ringnav_index'] == 1


def test_a_tapped_row_the_list_cuts_leaves_the_list_where_it_is(fw, st):
    """Only the wheel brings a cut row whole: a tap selects it where it stands."""
    page = Page(fw, rows=8)
    st('geom').value = TETHER_SET
    tap(fw, page.rows[6])  # 288 to 336 in a 294 px view
    assert not fw.calls('scroll_view_set_offset') and page.view.props['_ringnav_index'] == 6
