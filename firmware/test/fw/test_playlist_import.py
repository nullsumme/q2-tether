"""src/ui/library/playlist_import.c: the Tether link's playlists through stock's Import Playlists, limited to the files a
commit names, Playlists' list loaded first; and library_safe, the windows and states under which the library may change."""
import ctypes as C
import struct

import pytest

from conftest import O, Deques, text
from test_qr_page import World

LIB_DIR = '/mnt/mmc/_explaylist_data/'
REC_NAME, REC_PATH = O['REC_NAME'], O['REC_PATH']


def string_at(record, offset):
    return C.string_at(C.c_uint64.from_address(record + offset).value)


class Import:
    """The card's exports in LIB_DIR, stock's listing of them (toolsGetDirectoryM3u8), and stock's Import Playlists,
    whose listing is playlist_m3u_dir's; Playlists' list (p_deque_playlist), which load_localclass_list 0xf00b fills."""
    def __init__(self, fw, *exports):
        self.fw, self.keep, self.loads, self.imports = fw, [], [], []
        self.world = World(fw)
        self.exports = [e.encode() for e in exports]
        self.deques = Deques(fw)
        self.playlists, self.shown = self.deques.new(), self.deques.new()
        fw.var('fw_ctx_p_deque_playlist', C.c_uint).value = self.playlists
        fw.var('fw_ctx_p_deque_showlist', C.c_uint).value = self.shown
        fw.mock('stock_localclass_trampoline', lambda cls, *_: self.loads.append(cls) or 0)
        fw.mock('toolsGetDirectoryM3u8', self.listing)
        fw.mock('importPlayList', self.import_)

    def record(self, offset, value):
        chars, r = C.create_string_buffer(value), C.create_string_buffer(0x60)
        struct.pack_into('<Q', r, offset, C.addressof(chars))
        self.keep += [chars, r]
        return C.addressof(r)

    def listing(self, folder, dq, *_):
        assert C.string_at(folder) == LIB_DIR.encode()
        self.deques[dq][:] = [self.record(REC_PATH, LIB_DIR.encode() + e) for e in self.exports]
        return len(self.exports)

    def import_(self, *_):
        self.imports.append(self.list_m3u())
        return 0

    def list_m3u(self):
        listed = self.deques.new()
        n = self.fw.fn('playlist_m3u_dir', C.c_int, C.c_char_p, C.c_void_p)(LIB_DIR.encode(), listed)
        names = [string_at(r, REC_PATH)[len(LIB_DIR):] for r in self.deques[listed]]
        assert n == len(names)
        return names

    def run(self, only):
        return self.fw.fn('library_import', C.c_int, C.c_char_p)(only)


def test_the_import_takes_only_the_files_it_names(fw):
    imp = Import(fw, 'a.m3u', 'b.m3u', 'mine.m3u')
    assert imp.run(b'ia.m3u\0ib.m3u\0\0') == 0
    # Playlists' list loaded first, so stock's replace finds a same-named one; the user's own export left alone
    assert imp.loads == [0xf00b] and imp.imports == [[b'a.m3u', b'b.m3u']]


def test_stocks_own_import_gets_the_whole_folder(fw):
    imp = Import(fw, 'a.m3u', 'mine.m3u')
    imp.run(b'ia.m3u\0\0')
    assert imp.list_m3u() == [b'a.m3u', b'mine.m3u']  # the import over, its limit is gone


@pytest.mark.parametrize('path,yes', [(f'{LIB_DIR}a.m3u', 1), (f'{LIB_DIR}b.m3u', 0), (f'{LIB_DIR}c.m3u', 0),
                                      ('/mnt/mmc/a.m3u', 0), (f'{LIB_DIR}x/a.m3u', 0)])
def test_only_an_i_entry_in_the_folder_is_listed(fw, path, yes):
    imp = Import(fw)
    seen = []
    fw.mock('importPlayList', lambda *_: seen.append(fw.fn('playlist_import__listed', C.c_int, C.c_char_p)(path.encode())) or 0)
    imp.run(b'ia.m3u\0eb.m3u\0\0')
    assert seen == [yes]


class Windows:
    """The window manager's children, the status bar first; a window here is its name."""
    def __init__(self, fw, *names):
        self.bar = text(b'status_bar')
        fw.var('fw_ctx_system_bar', C.c_void_p).value = C.addressof(self.bar)
        self.open = [self.bar, *(text(n) for n in names)]
        fw.mock('widget_count_children', lambda *_: len(self.open))
        fw.mock('widget_get_child', lambda wm, i, *_: C.addressof(self.open[i]))
        fw.mock('widget_get_prop_str', lambda w, key, default, *_: w)


def safe(fw):
    return fw.fn('library_safe', C.c_int)()


@pytest.mark.parametrize('names,ok', [((b'home_page', b'playing_page', b'qrcode_page', b'equalizer_page'), 1),
                                      ((b'home_page', b'localmusic_page'), 0), ((b'home_page', b'unknown_page'), 0),
                                      ((b'home_page', b''), 0)])
def test_only_windows_with_no_library_records_let_it_change(fw, names, ok):
    Windows(fw, *names)
    assert safe(fw) == ok


def test_music_playing_holds_it(fw):
    Windows(fw, b'home_page')
    fw.mock('mclGetPlayStatus', lambda *_: 2)
    assert safe(fw) == 0
