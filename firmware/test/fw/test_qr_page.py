"""src/ui/system/qr_page.c: the QR code page over a key=value state file (Wi-Fi setup's hotspot's): the code drawn on its
plate, the address and the PIN in halves beside it, the file's own lines without a code, Return, and the close's call."""
import ctypes as C

import pytest

import host
from conftest import O, Config, Dirent, block, card_fread
from fuzz import hostile

QR_HEX = 640
CANVAS_LCD = O['CANVAS_LCD']
RETURN, CENTRE = O['KEY_RETURN'], 218


class Qp(C.Structure):
    _fields_ = [*((n, C.c_void_p) for n in ('page', 'qr', 'col', 'msg', 'addr', 'pin', 'note', 'say', 'sub')),
                *((n, C.c_uint) for n in ('timer', 'leave', 'seen')), ('state', C.c_void_p), ('size', C.c_int), ('hex', C.c_void_p),
                ('pinl', C.c_void_p), ('done', C.c_void_p)]


class World:
    """The card, /tmp and the clocks: files by path, folders listed as given, every effect logged."""
    def __init__(self, fw, files=None, dirs=None, now=1000):
        self.fw, self.files, self.dirs, self.now, self.ms = fw, dict(files or {}), dict(dirs or {}), now, 1000
        self.log, self.at, self.names, self.written, self.lists, self.mtime = [], {}, {}, {}, {}, {}
        self.owner = {}  # a path's st_uid, root's by default
        self.fail_write = lambda name: False
        fw.mock('tk_str_start_with', lambda s, p, *_: C.string_at(s).startswith(C.string_at(p)))
        fw.mock('tk_str_end_with', lambda s, e, *_: C.string_at(s).endswith(C.string_at(e)))
        for stub, fn in (('fw_fopen', self.fopen), ('fw_fread', self.fread), ('fw_fseek', self.fseek), ('fw_fwrite', self.fwrite), ('fw_rename', self.rename),
                         ('fw_unlink', self.unlink), ('fw_system', self.system), ('chapter_kill', self.chapter_kill), ('fw_access', self.access), ('fw___xstat', self.stat),
                         ('fw_opendir', self.opendir), ('fw_readdir', self.readdir)):
            fw.mock(stub, fn)
        fw.mock('fw_time', lambda *_: self.now)
        fw.mock('time_now_ms', lambda *_: self.ms)
        fw.mock('fw_clock_gettime', self.clock)

    def clock(self, which, ts, *_):
        t = C.cast(ts, C.POINTER(C.c_long))  # now_ms's and boot_s's: a struct of two longs
        t[0], t[1] = self.now, 0

    def fopen(self, path, mode, *_):
        name, how = C.string_at(path), C.string_at(mode)
        if b'r' in how and name not in self.files:
            return 0
        f = len(self.names) + 1
        self.names[f], self.at[f] = name, 0
        if b'w' in how:
            self.written[name] = b''
        elif b'a' in how:
            self.written.setdefault(name, self.files.get(name, b''))
        return f

    fread = card_fread

    def fseek(self, f, off, *_):
        self.at[f] = off
        return 0

    def fwrite(self, buf, size, n, f, *_):
        if self.fail_write(self.names[f]):
            return 0
        self.written[self.names[f]] += C.string_at(buf, size * n)
        return n

    def rename(self, a, b, *_):
        a, b = C.string_at(a), C.string_at(b)
        self.log.append(('rename', a, b))
        self.files[b] = self.written.get(a, self.files.get(a, b''))

    def unlink(self, p, *_):
        self.log.append(('unlink', C.string_at(p)))
        self.files.pop(C.string_at(p), None)

    def system(self, cmd, *_):
        self.log.append(('system', C.string_at(cmd)))

    def chapter_kill(self, pid, sig, *_):
        self.log.append(('chapter_kill', pid, sig))

    def access(self, p, *_):
        name = C.string_at(p)
        return 0 if name in self.files or name in self.dirs else -1

    def stat(self, version, path, info, *_):
        name = C.string_at(path)
        if name not in self.files and name not in self.dirs:
            return -1
        st = C.cast(info, C.POINTER(C.c_uint))
        st[5] = 0o100644 if name in self.files else 0o040755
        st[7] = self.owner.get(name, 0)
        st[16] = self.mtime.get(name, 1)

    def opendir(self, path, *_):
        name = C.string_at(path)
        if name not in self.dirs:
            return 0
        d = len(self.lists) + 1
        self.lists[d] = [e if isinstance(e, Dirent) else Dirent(d_name=e) for e in self.dirs[name]]
        return d

    def readdir(self, d, *_):
        rows = self.lists[d]
        if not rows:
            return 0
        self.keep = rows.pop(0)
        return C.addressof(self.keep)

    def of(self, kind):
        return [e[1:] for e in self.log if e[0] == kind]


def key_event(fw, code):
    e = block(fw, size=0x40)
    C.c_int.from_address(e + 0x18).value = code  # EVENT_KEY
    return e


DONE = C.CFUNCTYPE(None)


def qr_open(fw, done=None, via=b'or open', pin=b'PIN'):
    """The QR page over /tmp/q2-a.state, as an app's row opens it, or with the hotspot's captions and done"""
    fw.fn('qr_open', None, C.c_char_p, C.c_char_p, C.c_char_p, C.c_char_p, DONE)(
        b'/tmp/q2-a.state', b'Title', via, pin, done or DONE())  # DONE(): a NULL function


class Qr:
    def __init__(self, fw, raw, **opened):
        self.fw, self.texts, self.shown, self.widths = fw, [], {}, {}
        self.world = World(fw, {} if raw is None else {b'/tmp/q2-a.state': raw})
        self.ids = [100]
        def widget(*_):
            self.ids[0] += 8
            return self.ids[0]
        def view(factory, kind, parent, x, y, w, *_):  # its height is a seventh argument, past a stub's six
            made = widget()
            self.widths[made] = w
            return made
        fw.mock('window_create', lambda *_: 99)
        fw.mock('widget_factory_create_widget', view)
        fw.mock('hscroll_label_create', widget)
        fw.mock('widget_set_text_utf8', lambda w, s, *_: self.texts.append(C.string_at(s)))
        fw.mock('widget_set_visible', lambda w, on, *_: self.shown.__setitem__(w, on))
        self.qp = fw.var('qr_page__qp', Qp)
        qr_open(fw, **opened)

    def again(self, raw):
        self.world.files[b'/tmp/q2-a.state'] = raw
        self.fw.fn('qr_page__qr_refresh', None)()

    @property
    def code(self):
        return self.shown.get(self.qp.qr)


HEX21 = b'f' * (6 * 21)


def qr_state(size=21, code=HEX21, addr=b'192.168.1.2:8080', pin=b'548001', note=b'Hi'):
    return b'addr=%s\nhold=1\npin=%s\nnote=%s\nqrsize=%d\nqr=%s\n' % (addr, pin, note, size, code)


def test_a_code_shows_with_its_address_and_spaced_pin(fw):
    q = Qr(fw, qr_state())
    assert q.code == 1 and C.string_at(q.qp.hex) == HEX21 and q.qp.size == 21
    assert b'192.168.1.2:8080' in q.texts and b'548 001' in q.texts and b'Hi' in q.texts


def test_no_pin_hides_its_caption(fw):
    # an app whose sign-in needs no PIN (one approved in the account, say) has no "PIN" over nothing
    q = Qr(fw, qr_state(pin=b''))
    assert q.code == 1 and q.shown.get(q.qp.pinl) == 0
    q.again(qr_state())
    assert q.shown.get(q.qp.pinl) == 1 and b'548 001' in q.texts


def test_a_pin_of_another_length_shows_as_it_is(fw):
    assert b'12345' in Qr(fw, qr_state(pin=b'12345')).texts


def test_an_eight_digit_pin_shows_in_halves(fw):
    # Wi-Fi setup's hotspot password
    assert b'2231 6561' in Qr(fw, qr_state(pin=b'22316561')).texts


def test_the_captions_are_the_openers(fw):
    q = Qr(fw, qr_state(), via=b'or join', pin=b'Password')
    assert b'or join' in q.texts and b'Password' in q.texts and b'or open' not in q.texts


@pytest.mark.parametrize('raw,say,sub', [
    (b'phase=starting\nsay=Starting\nsub=Wait\n', b'Starting', b'Wait'),
    (b'say=Failed\n', b'Failed', b'Then come back here'),  # its own line, the other as the file has none
    (qr_state() + b'say=Starting\n', None, None),           # a code wins over its lines
])
def test_a_state_files_own_lines_without_a_code(fw, raw, say, sub):
    q = Qr(fw, raw)
    if say is None:
        assert q.code == 1 and b'Starting' not in q.texts
    else:
        assert not q.code and say in q.texts and sub in q.texts


def test_closing_the_page_calls_its_opener_once(fw):
    told = []
    done = DONE(lambda: told.append(1))
    q = Qr(fw, qr_state(), done=done)
    fw.fn('qr_page__qr_closed', C.c_int, C.c_void_p, C.c_void_p)(None, None)
    assert told == [1] and not q.qp.page and not q.qp.done


@pytest.mark.parametrize('raw,say', [
    (None, b'Not running'), (b'', b'Not running'),
    (b'hold=1\n', b'Connect the Q2 to Wi-Fi'),
    (b'addr=x\n', b'No code yet'),
    (qr_state(size=20), b'No code yet'), (qr_state(size=178), b'No code yet'),
    (qr_state(code=HEX21[:-1]), b'No code yet'), (qr_state(code=HEX21 + b'f'), b'No code yet'),
    (qr_state(addr=b''), b'Connect the Q2 to Wi-Fi'),
])
def test_no_code_says_why(fw, raw, say):
    q = Qr(fw, raw)
    assert not q.code and say in q.texts


def test_a_code_longer_than_its_buffer_is_cut_and_never_shown(fw):
    q = Qr(fw, qr_state(size=61, code=b'f' * (16 * 61)))
    assert not q.code and len(C.string_at(q.qp.hex)) < QR_HEX


def test_the_same_file_again_writes_nothing(fw):
    q = Qr(fw, qr_state())
    count = len(q.texts)
    fw.fn('qr_page__qr_refresh', None)()
    assert len(q.texts) == count


def test_closing_the_code_frees_it(fw):
    q = Qr(fw, qr_state())
    fw.fn('qr_page__qr_closed', C.c_int, C.c_void_p, C.c_void_p)(None, None)
    assert not q.qp.page and not q.qp.hex


def qr_rects(fw, q):
    lcd, canvas = block(fw, size=4096), block(fw, size=4096)
    C.c_void_p.from_address(canvas + CANVAS_LCD).value = lcd
    rects = []
    fw.mock('canvas_fill_rect', lambda c, x, y, w, h, *_: rects.append((x, y, w, h)))
    fw.fn('qr_paint', None, C.c_void_p, C.c_void_p)(q.qp.qr, canvas)
    return rects


def test_a_full_row_of_modules_is_one_rectangle(fw):
    q = Qr(fw, qr_state())
    m, o = 186 // 25, (186 - 186 // 25 * 21) // 2
    assert qr_rects(fw, q) == [(o, o + y * m, 21 * m, m) for y in range(21)]


def test_modules_read_from_the_high_bit_and_a_bad_digit_is_blank(fw):
    code = b'800000' + b'000000' * 19 + b'0z8000'
    q = Qr(fw, qr_state(code=code))
    m, o = 7, (186 - 7 * 21) // 2
    assert qr_rects(fw, q) == [(o, o, m, m), (o + 8 * m, o + 20 * m, m, m)]


def test_hostile_status_files(fw):
    q = Qr(fw, b'')
    samples = [qr_state(), qr_state(size=25, code=b'a' * (7 * 25)), qr_state(size=49, code=b'0f' * 318 + b'0')]
    lcd, canvas = block(fw, size=4096), block(fw, size=4096)
    C.c_void_p.from_address(canvas + CANVAS_LCD).value = lcd
    paint = fw.fn('qr_paint', None, C.c_void_p, C.c_void_p)
    for raw in hostile(45, samples, 800, b'0af=z\n ', 120, b'\n'):
        q.again(raw)
        if q.code:
            paint(q.qp.qr, canvas)  # a hidden widget isn't painted


def test_the_code_is_read_again_only_while_the_screen_is_lit(fw):
    q = Qr(fw, qr_state(pin=b'111111'))
    tick = fw.fn('qr_page__qr_tick', C.c_int, C.c_void_p)
    q.world.files[b'/tmp/q2-a.state'] = qr_state(pin=b'222222')
    lit = fw.var('g_backlight_status', C.c_ubyte)
    lit.value = 0
    assert tick(None) == 8 and b'222 222' not in q.texts  # RET_REPEAT
    lit.value = 1
    assert tick(None) == 8 and b'222 222' in q.texts


def test_return_on_the_code_goes_back(fw):
    q = Qr(fw, qr_state())
    timers = []
    fw.mock('timer_add', lambda fn, *_: timers.append(fn) or len(timers))
    keyup = fw.fn('qr_page__qr_keyup', C.c_int, C.c_void_p, C.c_void_p)
    assert keyup(None, key_event(fw, CENTRE)) == 0 and timers == []
    assert keyup(None, key_event(fw, RETURN)) == 11 and len(timers) == 1  # RET_STOP: its leave, next pass
    assert not fw.calls('navigator_back')
    C.CFUNCTYPE(C.c_int, C.c_void_p)(timers[0])(None)
    assert len(fw.calls('navigator_back')) == 1 and q.qp.leave == 0


def test_a_code_page_that_cant_open_keeps_nothing(fw):
    World(fw)
    fw.mock('window_create', lambda *_: 0)
    qr_open(fw)
    qp = fw.var('qr_page__qp', Qp)
    assert not qp.page and not qp.hex and not qp.timer


@pytest.fixture(scope='module')
def settings_read(library):
    """navigation.c's st.settings_read in this build (test_navigation.py's scratch): theme() reads config.ini once."""
    return host.offsets(library.parent/'navigation.o', 'scratch_t')['settings_read']


def boot(fw, settings_read, theme):
    """theme() as a boot under theme has it: config.ini read again at its next use."""
    Config(fw, THEME=theme)
    C.c_int.from_address(C.addressof(fw.var('st', C.c_char)) + settings_read).value = 0


def drawn(fw, paint, rounds=True):
    """What paint(canvas) draws: the rounded plates it asks for, (x, y, w, h, colour), and its fills, (x, y, w, h,
    the colour set then). A canvas that can't round (rounds False) leaves it to fill square ones."""
    lcd, canvas = block(fw, size=4096), block(fw, size=4096)
    C.c_void_p.from_address(canvas + CANVAS_LCD).value = lcd
    plates, fills, ink = [], [], [0]
    def rounded(c, r, g, colour, radius, *_):
        if rounds:
            plates.append((*C.cast(r, C.POINTER(C.c_int))[:4], C.c_uint.from_address(colour).value))
        return 0 if rounds else 1
    fw.mock('canvas_fill_rounded_rect', rounded)
    fw.mock('canvas_set_fill_color', lambda c, colour, *_: ink.__setitem__(0, colour & 0xffffffff))
    fw.mock('canvas_fill_rect', lambda c, *box: fills.append((*(C.c_int(v).value for v in box[:4]), ink[0])))  # ints
    paint(canvas)
    return plates, fills


def paint_of(fw, widget):
    return lambda canvas: fw.fn('qr_paint', None, C.c_void_p, C.c_void_p)(widget, canvas)


def code_in(plate, fills, n=21):
    """A code whose every module is dark (HEX21's), each row one rectangle, centred in the plate drawn inside a
    quiet zone of two modules, its modules as big as that leaves room for; their side."""
    x, y, side, high = plate[:4]
    m = fills[0][3]
    left = fills[0][0] - x
    right = side - left - n * m
    assert side == high and [f[:4] for f in fills] == [(x + left, y + left + r * m, n * m, m) for r in range(n)]
    assert abs(left - right) <= 1 and min(left, right) >= 2 * m and (n + 4) * (m + 1) > side
    return m


def test_classics_code_is_smaller_on_a_shadowed_plate_its_name_the_bars(fw, settings_read):
    looks = []
    for theme in (b'0', b'1'):  # Minimal, then Classic
        boot(fw, settings_read, theme)
        named = len(fw.calls('widget_set_name'))
        q = Qr(fw, qr_state())
        plates, fills = drawn(fw, paint_of(fw, q.qp.qr))
        looks.append(dict(titled=b'_page_title' in [C.string_at(a[1]) for _, a in fw.calls('widget_set_name')[named:]],
                          plates=plates, module=code_in(plates[-1], fills), view=q.widths[q.qp.qr]))
        assert b'Title' in q.texts and plates[-1][2] == q.widths[q.qp.qr]  # the plate is the code's whole view
        fw.fn('qr_page__qr_closed', C.c_int, C.c_void_p, C.c_void_p)(None, None)
    minimal, classic = looks
    assert not minimal['titled'] and len(minimal['plates']) == 1
    assert classic['titled'] and len(classic['plates']) == 2  # its title the bar's; a shadow first, under the plate
    (sx, sy, sw, sh, shade), (px, py, pw, ph, white) = classic['plates']
    assert sx < px and sy < py and sx + sw > px + pw and sy + sh > py + ph and shade >> 24 < white >> 24
    assert classic['view'] < minimal['view'] and classic['module'] < minimal['module']


@pytest.mark.parametrize('theme', [b'0', b'1'])  # Minimal, Classic
def test_a_canvas_that_cant_round_gets_square_plates(fw, theme):
    Config(fw, THEME=theme)
    q = Qr(fw, qr_state())
    plates, code = drawn(fw, paint_of(fw, q.qp.qr))
    # each plate filled square where it would have been rounded, in its colour, under the same code
    assert plates and drawn(fw, paint_of(fw, q.qp.qr), rounds=False) == ([], plates + code)
