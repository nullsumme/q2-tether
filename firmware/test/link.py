#!/usr/bin/env python3
"""The Tether link (src/helpers/link.c, companion/docs/protocol.md) on the host: its pure parts through ctypes
(SHA-256 and HMAC against their published vectors, paths, JSON, ranges, the manifest and the clients), then the
helper itself on 127.0.0.1 over a card and data folder of its own, driven by test/link_client.py."""
import ctypes
import hashlib
import hmac
import io
import json
import os
import pathlib
import signal
import socket
import subprocess
import sys
import tarfile
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'test'))
import link_client  # noqa: E402

CORE = [ROOT/'src/helpers/link_core.c', ROOT/'src/common/sha256.c']
FLAGS = ['-DLINK_HOST', '-O1', '-Wall', '-Wextra', '-Werror', '-Wshadow', '-Wno-unused-parameter', '-I', str(ROOT/'src'), '-I', str(ROOT)]
IDLE_S, PAIR_S, AUTO_S = 6, 2, 3
INSTALLED = 'V001i'  # q2link's --version here


def update_tar(version='V002i', model='Shanling Q2', first='firmware_v20.info', info=None):
    """An update.tar as tools/build.py packs one: firmware_v20.info (model, version, the images' MD5s), then the
    recovery-update/ folder and its two images"""
    if info is None: info = f'{model}\n{version}\n{"0" * 32}  recovery-update/xImage\n{"0" * 32}  recovery-update/rootfs.squashfs\n'.encode()
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode='w', format=tarfile.GNU_FORMAT) as t:
        for name, data in [(first, info), ('recovery-update', None), ('recovery-update/xImage', os.urandom(3000)),
                           ('recovery-update/rootfs.squashfs', os.urandom(150000))]:
            m = tarfile.TarInfo(name)
            if data is None: m.type = tarfile.DIRTYPE
            else: m.size = len(data)
            t.addfile(m, io.BytesIO(data) if data is not None else None)
    return out.getvalue()


def core_checks(tmp):
    so = tmp/'core.so'
    subprocess.run(['cc', '-shared', '-fPIC', *FLAGS, *map(str, CORE), '-o', str(so)], check=True)
    lib = ctypes.CDLL(str(so))
    out = ctypes.create_string_buffer(32)

    def sha(data):
        lib.sha256(data, len(data), out)
        return out.raw.hex()
    for data in [b'', b'abc', b'abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq', b'a' * 1000000,
                 bytes(range(256)) * 9, b'x' * 55, b'x' * 56, b'x' * 63, b'x' * 64]:
        assert sha(data) == hashlib.sha256(data).hexdigest(), len(data)
    assert sha(b'abc') == 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad'  # FIPS 180-2
    # incremental: odd pieces across block edges
    ctx = ctypes.create_string_buffer(256)
    data = bytes(range(256)) * 5
    lib.sha256_init(ctx)
    for i in range(0, len(data), 37): lib.sha256_update(ctx, data[i:i + 37], len(data[i:i + 37]))
    lib.sha256_final(ctx, out)
    assert out.raw.hex() == hashlib.sha256(data).hexdigest()
    # RFC 4231 cases 1, 2 and 6 (a key longer than a block)
    for key, msg, mac in [(b'\x0b' * 20, b'Hi There', 'b0344c61d8db38535ca8afceaf0bf12b881dc200c9833da726e9376c2e32cff7'),
                          (b'Jefe', b'what do ya want for nothing?', '5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843'),
                          (b'\xaa' * 131, b'Test Using Larger Than Block-Size Key - Hash Key First',
                           '60e431591ee0b67f0d8a26aacbf5b77f8e0bc6213728c5140546040f0ee37f54')]:
        lib.hmac_sha256(key, len(key), msg, len(msg), out)
        assert out.raw.hex() == mac
    sig = ctypes.create_string_buffer(65)
    token = 'ab' * 32
    lib.link_sign(token.encode(), b'PUT', b'/v1/uploads/x?y=1', b'7', hashlib.sha256(b'body').hexdigest().encode(), sig)
    want = link_client.sign(token, 'PUT', '/v1/uploads/x?y=1', 7, b'body')
    assert sig.value.decode() == want
    assert lib.link_sig_eq(sig, want.upper().encode()) and not lib.link_sig_eq(sig, want[:-1].encode() + b'0')
    assert not lib.link_sig_eq(sig, want[:-1].encode())
    long_key = 'k' * 100  # a token past a block is hashed first, as HMAC says
    lib.link_sign(long_key.encode(), b'GET', b'/', b'1', b'', sig)
    assert sig.value.decode() == hmac.new(long_key.encode(), b'GET\n/\n1\n', hashlib.sha256).hexdigest()

    def path_ok(p, folder=0):
        b = p.encode() if isinstance(p, str) else p
        return lib.link_path_ok(b, len(b), folder) == 1
    good = ['Music/Kaito Sora/Bright Lanterns/01 Lantern.m4a', 'Podcasts/Show/001 Ep.mp3', '_explaylist_data/Mix.m3u',
            'Music/Sigur Rós/Ágætis byrjun/01 Intro.flac', 'Music/日本語/曲.flac', 'Music/a', 'Music/' + 'x' * 255,
            'Music/a b/c', 'Music/' + 'a/' * 300 + 'b']
    bad = ['', 'music/a', 'Other/a', 'Music/', 'Music//a', 'Music/./a', 'Music/../a', 'Music/.hidden', 'Music/a\\b',
           'Music/a:b', 'Music/a*b', 'Music/a?b', 'Music/a<b', 'Music/a>b', 'Music/a|b', 'Music/a"b', 'Music/a.',
           'Music/a /b', 'Music/a/', 'Music/a\x01', 'Music/a\x7f', 'Music/' + 'x' * 256, 'Music/' + 'a/' * 600 + 'b',
           b'Music/\xff', b'Music/\xc0\xaf', b'Music/\xed\xa0\x80', b'Music/\xe2\x82', b'Music/\xc2\x85', b'Music/\xf4\x90\x80\x80',
           b'Music/a\0b', '/Music/a', 'Podcasts', 'Music/a/..']
    for p in good: assert path_ok(p), p
    for p in bad: assert not path_ok(p), p
    assert path_ok('Music/Artist/Album/', 1) and path_ok('Music/Artist', 1) and not path_ok('Music/', 1)
    assert not path_ok('Music//', 1) and not path_ok('Music/a//', 1)
    assert lib.link_hex_ok(b'09afAF', 6) and not lib.link_hex_ok(b'0g', 2)

    buf = ctypes.create_string_buffer(64)

    def span(s):  # a text's bounds, as the parser takes them
        b = ctypes.create_string_buffer(s.encode())
        return b, ctypes.addressof(b), ctypes.addressof(b) + len(s.encode())

    def jstr(s, cap=64):
        keep, start, end = span(s)
        n = lib.json_string(start, end, buf, cap)
        return buf.raw[:n].decode() if n >= 0 else None
    lib.json_string.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint]
    assert jstr('"a\\"b\\\\c\\/d\\b\\f\\n\\r\\t"') == 'a"b\\c/d\b\f\n\r\t'
    assert jstr('"\\u00e9\\u20ac\\ud83d\\ude00"') == 'é€😀' and jstr('"Sönke"') == 'Sönke'
    for s in ['"\\u0000"', '"\\ud83d"', '"\\ude00"', '"\\ud83dx"', '"\\x"', '"abc', 'abc"', '"\\u12"', '"\\', '"']:
        assert jstr(s) is None, s
    assert jstr('"' + 'x' * 70 + '"') is None and jstr('"abc"', 3) is None and jstr('"abc"', 4) == 'abc'
    assert jstr('"\\u20ac"', 3) is None and jstr('"\\u20ac"', 4) == '€'

    lib.json_skip.restype = ctypes.c_void_p
    lib.json_skip.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]

    def skips(s):
        keep, start, end = span(s)
        at = lib.json_skip(start, end, 0)
        return None if at is None else at - start
    for s in ['{}', '[]', '{"a": [1, 2.5e3, -3, true, false, null, "x"], "b": {"c": {}}}', '"x"', '12', ' [ 1 , 2 ] ']:
        assert skips(s) == len(s.rstrip()), s
    for s in ['{', '[1,', '{"a"}', '{"a":}', '{a:1}', '[1 2]', 'nul', '-', '"\x01"', '[' * 20 + ']' * 20, '{"a":1,}', '']:
        assert skips(s) is None, s

    lib.link_range.argtypes = [ctypes.c_char_p] + [ctypes.POINTER(ctypes.c_ulonglong)] * 3
    a, b_, size = ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong()
    assert lib.link_range(b'bytes 0-9/10', a, b_, size) and (a.value, b_.value, size.value) == (0, 9, 10)
    for s in [b'bytes 5-4/10', b'bytes 0-10/10', b'bytes 0-9', b'bytes -9/10', b'bits 0-9/10', b'bytes 0-9/10x',
              b'bytes 99999999999999999999-1/2', b'bytes a-9/10', b'bytes 0-/10', b'bytes 0-9/']:
        assert not lib.link_range(s, a, b_, size), s
    v = ctypes.c_ulonglong()
    lib.link_u64.argtypes = [ctypes.c_char_p, ctypes.POINTER(ctypes.c_ulonglong)]
    assert lib.link_u64(b'18446744073709551615', v) and v.value == 2**64 - 1
    assert not lib.link_u64(b'18446744073709551616', v) and not lib.link_u64(b'', v) and not lib.link_u64(b'1 ', v)

    q = ctypes.create_string_buffer(32)
    def query(s, key, cap=32):
        n = lib.link_query(s.encode(), key.encode(), q, cap)
        return q.raw[:n].decode() if n >= 0 else None
    assert query('path=Music%2Fa+b%20c%2B', 'path') == 'Music/a b c+'
    assert query('x=1&path=%C3%A9&y', 'path') == 'é' and query('pathx=1&path=2', 'path') == '2'
    assert query('path=%', 'path') is None and query('path=%4', 'path') is None and query('path=%zz', 'path') is None
    assert query('path=%00', 'path') is None and query('y=1', 'path') is None and query('', 'path') is None
    assert query('path=' + 'x' * 40, 'path') is None and query('path=', 'path') == ''

    # the manifest: parse, find (FAT's case folding), set, drop, write and parse again
    class Manifest(ctypes.Structure):
        _fields_ = [('f', ctypes.c_void_p), ('n', ctypes.c_uint), ('cap', ctypes.c_uint), ('generation', ctypes.c_ulonglong)]
    m = Manifest()
    files = [{'path': f'Music/A/B/{i:02} T.m4a', 'size': 1000 + i, 'sha256': f'{i:064x}', 'kind': 'music', 'added': 1764335400 + i}
             for i in range(100)]
    files += [{'path': 'Podcasts/S/001 E.mp3', 'size': 5, 'sha256': 'A' * 64, 'kind': 'podcast'},
              {'path': 'Music/../x', 'size': 1, 'sha256': '0' * 64, 'kind': 'music'},  # left out: bad path,
              {'path': 'Music/x', 'size': 1, 'sha256': '0' * 63, 'kind': 'music'},  # hash,
              {'path': 'Music/y', 'size': 1, 'sha256': '0' * 64, 'kind': 'song'},  # kind,
              {'path': 'Music/z', 'size': -1, 'sha256': '0' * 64, 'kind': 'music'}, 7]  # size, and not an object
    text = json.dumps({'v': 1, 'device_id': 'q2-x', 'generation': 42, 'files': files}).encode()
    assert lib.mf_parse(ctypes.byref(m), text, len(text)) == 0 and m.n == 101 and m.generation == 42
    assert lib.mf_find(ctypes.byref(m), b'music/a/b/07 t.M4A') == 7 and lib.mf_find(ctypes.byref(m), b'Music/x') == -1
    lib.mf_bytes.restype = ctypes.c_ulonglong
    assert lib.mf_bytes(ctypes.byref(m)) == sum(1000 + i for i in range(100)) + 5
    assert lib.mf_set(ctypes.byref(m), b'Music/A/B/07 T.m4a', ctypes.c_ulonglong(9), b'f' * 64, ord('m'), ctypes.c_longlong(3)) == 0 and m.n == 101
    lib.mf_drop(ctypes.byref(m), 0)
    lib.mf_drop(ctypes.byref(m), 500)
    wbuf = ctypes.create_string_buffer(1 << 16)

    class Writer(ctypes.Structure):
        _fields_ = [('buf', ctypes.c_char_p), ('cap', ctypes.c_uint), ('n', ctypes.c_uint), ('over', ctypes.c_int),
                    ('flush', ctypes.c_void_p), ('ctx', ctypes.c_void_p)]
    w = Writer()
    lib.jw_init(ctypes.byref(w), wbuf, len(wbuf))
    lib.mf_write(ctypes.byref(m), b'q2-x"\\\n', ctypes.byref(w))
    assert lib.jw_end(ctypes.byref(w)) == 0
    back = json.loads(wbuf.value)
    assert back['device_id'] == 'q2-x"\\\n' and back['generation'] == 42 and len(back['files']) == 100
    assert back['files'][6] == {'path': 'Music/A/B/07 T.m4a', 'size': 9, 'sha256': 'f' * 64, 'kind': 'music', 'added': 3}
    assert back['files'][-1] == {'path': 'Podcasts/S/001 E.mp3', 'size': 5, 'sha256': 'a' * 64, 'kind': 'podcast', 'added': 0}
    small = ctypes.create_string_buffer(64)  # too small, and no flush: over
    lib.jw_init(ctypes.byref(w), small, len(small))
    lib.mf_write(ctypes.byref(m), b'q2-x', ctypes.byref(w))
    assert lib.jw_end(ctypes.byref(w)) == -1
    pieces = []
    FLUSH = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint)
    flush = FLUSH(lambda ctx, data, n: pieces.append(ctypes.string_at(data, n)) or 0)
    lib.jw_init(ctypes.byref(w), small, len(small))
    w.flush = ctypes.cast(flush, ctypes.c_void_p)
    lib.mf_write(ctypes.byref(m), b'q2-x', ctypes.byref(w))
    lib.jw_i64(ctypes.byref(w), ctypes.c_longlong(-12))
    assert lib.jw_end(ctypes.byref(w)) == 0 and b''.join(pieces).endswith(b']}\n-12')
    refuse = FLUSH(lambda ctx, data, n: 1)
    lib.jw_init(ctypes.byref(w), small, len(small))
    w.flush = ctypes.cast(refuse, ctypes.c_void_p)
    lib.mf_write(ctypes.byref(m), b'q2-x', ctypes.byref(w))
    assert lib.jw_end(ctypes.byref(w)) == -1
    for t in [b'[]', b'{"files": 3}', b'{"files": [1, }', b'{']:
        assert lib.mf_parse(ctypes.byref(m), t, len(t)) == -1, t
    assert lib.mf_kind(b'playlist') == ord('l') and lib.mf_kind(b'x') == 0
    lib.mf_kind_name.restype = ctypes.c_char_p
    assert lib.mf_kind_name(ord('l')) == b'playlist' and lib.mf_kind_name(ord('p')) == b'podcast'
    lib.mf_free(ctypes.byref(m))

    # clients: at most 8, the oldest goes; names cut on a character
    cs = ctypes.create_string_buffer(8192)
    entries = [{'client_id': f'c{i}', 'name': f'Mac {i}', 'token': f'{i:064x}', 'seq': i * 10, 'paired_at': 100 + i} for i in range(9)]
    entries += [{'client_id': 'bad id', 'token': '0' * 64}, {'client_id': 'x', 'token': 'z' * 64}, {'token': '1' * 64}]
    text = json.dumps(entries).encode()
    assert lib.clients_parse(cs, text, len(text)) == 0
    lib.jw_init(ctypes.byref(w), wbuf, len(wbuf))
    lib.clients_write(cs, ctypes.byref(w))
    back = json.loads(wbuf.value)
    assert [c['client_id'] for c in back] == [f'c{i}' for i in range(1, 9)] and back[0]['seq'] == 10 and back[0]['name'] == 'Mac 1'
    assert lib.clients_find(cs, b'c3') == 2 and lib.clients_find(cs, b'c0') == -1
    assert lib.clients_add(cs, b'c3', ('Ü' * 40).encode(), b'e' * 64, ctypes.c_longlong(5)) == 7
    lib.clients_drop(cs, 99)
    lib.jw_init(ctypes.byref(w), wbuf, len(wbuf))
    lib.clients_write(cs, ctypes.byref(w))
    back = json.loads(wbuf.value)
    assert back[-1]['name'] == 'Ü' * 32 and back[-1]['seq'] == 0 and back[-1]['paired_at'] == 5
    for t in [b'{}', b'[1,', b'x']: assert lib.clients_parse(cs, t, len(t)) == -1, t
    for i in ['a' * 64, 'A-z_0.9']: assert lib.link_client_id_ok(i.encode()), i
    for i in ['', 'a' * 65, 'a b', 'é']: assert not lib.link_client_id_ok(i.encode()), i
    name = ctypes.create_string_buffer(65)
    lib.link_name('a\x01b\nc\xc3'.encode('latin-1') + b'd', name)
    assert name.value == b'abcd'
    lib.link_hash.restype = ctypes.c_uint
    for p in ['Music/A/b.flac', 'Music/Sigur Rós/x', '']:
        assert lib.link_hash(p.encode()) == link_hash(p) == link_hash(p.upper().replace('Ó', 'ó')), p
    import random
    for n in [0, 1, 2, 7, 100, 1000]:
        values = [random.getrandbits(32) for _ in range(n)] + [5, 5]
        arr = (ctypes.c_uint * len(values))(*values)
        lib.u32_sort(arr, len(values))
        assert list(arr) == sorted(values)
    # the managed list: each file and its folders below the top one, once
    paths = [b'Music/A/B/1.flac', b'Music/A/B/2.flac', b'Music/A/C/3.flac', b'Podcasts/S/1.mp3', b'_explaylist_data/L.m3u']
    assert [lib.link_folders(p) for p in paths] == [2, 2, 2, 1, 0]
    h = (ctypes.c_uint * 16)()
    n = lib.link_managed((ctypes.c_char_p * len(paths))(*paths), len(paths), h)
    want = {link_hash(p.decode()) for p in paths} | {link_hash(f) for f in ['Music/A/', 'Music/A/B/', 'Music/A/C/', 'Podcasts/S/']}
    assert n == len(want) and list(h[:n]) == sorted(want)
    # the network: the default route's gateway, by its hardware address when ARP has one
    route = 'Iface\tDestination\tGateway \tFlags\nwlan0\t0002A8C0\t00000000\t0001\nwlan0\t00000000\t0102A8C0\t0003\n'
    arp = ('IP address       HW type     Flags       HW address            Mask     Device\n'
           '192.168.2.9      0x1         0x2         11:22:33:44:55:66     *        wlan0\n'
           '192.168.2.1      0x1         0x2         AA:bb:CC:dd:EE:ff     *        wlan0\n')
    net = ctypes.create_string_buffer(64)
    assert lib.link_network(route.encode(), arp.encode(), net, 64) == 17 and net.value == b'aa:bb:cc:dd:ee:ff'
    assert lib.link_network(route.encode(), arp.replace('0x2  ', '0x0  ').encode(), net, 64) == 11 and net.value == b'192.168.2.1'
    assert lib.link_network(route.encode(), None, net, 64) == 11 and lib.link_network(route.encode(), b'', net, 8) == -1
    for bad in ['Iface\n', 'Iface\nwlan0\t00000000\t00000000\t0001\n', 'Iface\nwlan0\t00000000\t0102XYC0\t0003\n', '']:
        assert lib.link_network(bad.encode(), arp.encode(), net, 64) == -1, bad
    # an update.tar's first member: firmware_v20.info for a Shanling Q2, its version 5 characters
    lib.link_fw_info.argtypes = [ctypes.c_char_p, ctypes.c_uint, ctypes.c_char_p]
    version = ctypes.create_string_buffer(8)
    def fw_info(tar, n=1024):
        version.value = b''
        return lib.link_fw_info(tar, min(n, len(tar)), version) and version.value.decode()
    assert fw_info(update_tar()) == 'V002i' and fw_info(update_tar('V1.36')) == 'V1.36'
    assert fw_info(update_tar(info=b'Shanling Q2\nV003i\n')) == 'V003i'  # the version line is all it needs
    v = update_tar()
    assert fw_info(v[:-1000]) == 'V002i' and not fw_info(v, 600) and not fw_info(v, 511)  # its first member whole
    head = bytearray(v[:512])
    head[124:136] = b'7777777777 \0'  # a size past what was read
    assert not fw_info(bytes(head) + v[512:])
    head[124:136] = b'00000000x22\0'
    assert not fw_info(bytes(head) + v[512:])
    for bad in [update_tar(model='Shanling Q3'), update_tar(first='readme.txt'), update_tar(first='firmware_v20.info.bak'),
                update_tar('V02i'), update_tar('V0002i'), update_tar('V0 2i'), update_tar(info=b'Shanling Q2\nV003i'),
                update_tar(info=b'Shanling Q2\n'), update_tar(info=b'Shanling Q2'), b'x' * 2048]:
        assert not fw_info(bad), bad[:600]
    d = bytearray(v)
    d[156] = ord('5')  # a folder of that name
    assert not fw_info(bytes(d))


def link_hash(path):
    """link.c's and link_journal.c's: FNV-1a 32 over the path, ASCII folded to lower case"""
    h = 2166136261
    for b in path.encode():
        h = ((h ^ (b + 32 if 65 <= b <= 90 else b)) * 16777619) & 0xffffffff
    return h


def free_port(kind=socket.SOCK_STREAM):
    s = socket.socket(socket.AF_INET, kind)
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


class Server:
    """The host build of q2link over tmp's card and data folders"""

    def __init__(self, tmp):
        self.tmp, self.card, self.data = tmp, tmp/'card', tmp/'data'
        self.card.mkdir()
        self.mounts, self.state, self.ui = tmp/'mounts', tmp/'q2link.state', tmp/'q2link.ui'
        self.commit, self.done = tmp/'q2link.commit', tmp/'q2link.commit.done'
        self.route, self.arp = tmp/'route', tmp/'arp'
        self.network('0102A8C0', 'aa:bb:cc:dd:ee:01')
        self.mount(True)
        self.exe = tmp/'q2link'
        subprocess.run(['cc', *FLAGS, f'-DCARD="{self.card}"', f'-DDATA="{self.data}"', f'-DMOUNTS="{self.mounts}"',
                        f'-DSTATE_FILE="{self.state}"', f'-DUI_FILE="{self.ui}"', f'-DIDLE_S={IDLE_S}', f'-DPAIR_S={PAIR_S}',
                        f'-DCOMMIT_FILE="{self.commit}"', '-DCOMMIT_WAIT_S=1', f'-DAUTO_S={AUTO_S}',
                        f'-DROUTE_FILE="{self.route}"', f'-DARP_FILE="{self.arp}"',
                        str(ROOT/'src/helpers/link.c'), *map(str, CORE), '-o', str(self.exe)], check=True)
        self.port, self.disc = free_port(), free_port(socket.SOCK_DGRAM)
        self.proc = None

    def network(self, gateway, mac):
        """The network the Q2 is on: its default route's gateway (the kernel's hex) and that gateway's address"""
        self.route.write_text(f'Iface\tDestination\tGateway \tFlags\nwlan0\t00000000\t{gateway}\t0003\n')
        ip = '.'.join(str(int(gateway[i:i + 2], 16)) for i in (6, 4, 2, 0))
        self.arp.write_text(f'IP address HW type Flags HW address Mask Device\n' + (f'{ip} 0x1 0x2 {mac} * wlan0\n' if mac else ''))

    def mount(self, present):
        self.mounts.write_text(f'/dev/mmcblk0p1 {self.card if present else "/elsewhere"} vfat rw 0 0\n')

    def start(self, *extra):
        self.proc = subprocess.Popen([str(self.exe), *extra, '--name', 'Pocket', '--firmware', 'Tether test', '--version', INSTALLED,
                                      '--port', str(self.port), '--discovery', str(self.disc)])
        for _ in range(100):
            try:
                socket.create_connection(('127.0.0.1', self.port), timeout=1).close()
                return
            except OSError: time.sleep(0.05)
        raise AssertionError('q2link did not start')

    def stop(self):
        self.proc.send_signal(signal.SIGTERM)
        assert self.proc.wait(timeout=5) == 0

    def state_of(self):
        for _ in range(30):  # written on the loop's next turn
            try: return dict(line.split('=', 1) for line in self.state.read_text().splitlines())
            except FileNotFoundError: time.sleep(0.1)
        return None


def raw(port, data, read_all=True):
    """A request's bytes as given, and what came back before the Q2 closed or went quiet"""
    s = socket.create_connection(('127.0.0.1', port), timeout=2)
    s.sendall(data)
    got = b''
    try:
        while True:
            chunk = s.recv(65536)
            if not chunk: break
            got += chunk
            if not read_all: break
    except (socket.timeout, ConnectionResetError): pass
    s.close()
    return got


def wait_state(server, test):
    for _ in range(40):
        st = server.state_of()
        if st is not None and test(st): return st
        time.sleep(0.1)
    raise AssertionError(server.state_of())


def link_checks(tmp):
    srv = Server(tmp)
    # auto sync with nothing paired: it exits at once
    assert subprocess.run([str(srv.exe), '--auto', '--port', str(srv.port)], timeout=5).returncode == 3
    old = srv.card/'.tether/incoming'
    old.mkdir(parents=True)
    (old/'stale.part').write_bytes(b'x')
    os.utime(old/'stale.part', (time.time() - 8 * 86400,) * 2)
    (old/'fresh.part').write_bytes(b'x')
    srv.start()
    assert not (old/'stale.part').exists() and (old/'fresh.part').exists()
    port = srv.port
    link = link_client.Link('127.0.0.1', port)
    status, hello = link.call('GET', '/v1/hello', signed=False)
    assert status == 200 and hello['tether'] == 1 and hello['name'] == 'Pocket' and hello['firmware'] == 'Tether test'
    assert hello['version'] == INSTALLED and hello['features'] == ['firmware']
    assert hello['paired'] is False and hello['model'] == 'Shanling Q2' and hello['device_id'].startswith('q2-')
    device = hello['device_id']
    assert (srv.data/'device_id').read_text() == device
    assert wait_state(srv, lambda s: s['state'] == 'waiting')['paired'] == '0'
    manifest = json.loads((srv.card/'.tether/manifest.json').read_text())
    assert manifest == {'v': 1, 'device_id': device, 'generation': 0, 'files': []}

    # discovery
    u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    u.settimeout(2)
    u.sendto(b'nope', ('127.0.0.1', srv.disc))
    u.sendto(b'TETHER?1\n', ('127.0.0.1', srv.disc))
    answer = json.loads(u.recvfrom(512)[0])
    assert answer == {'tether': 1, 'device_id': device, 'name': 'Pocket', 'port': port}

    # pairing: bad requests, wrong codes, the lock, a cancel, an expiry, then the right code
    assert link.call('POST', '/v1/pair/start', {'client_name': 'x'}, signed=False)[0] == 400
    assert link.call('POST', '/v1/pair/start', {'client_id': 'a b'}, signed=False)[0] == 400
    assert link.call('POST', '/v1/pair/finish', {'pairing': 'x'}, signed=False)[0] == 400
    status, start = link.pair_start("Sönke's MacBook\x07")
    assert status == 200 and start['expires_in'] == PAIR_S and len(start['pairing']) == 32
    st = wait_state(srv, lambda s: 'code' in s)
    assert st['client'] == "Sönke's MacBook" and len(st['code']) == 6 and st['code'].isdigit()
    code = st['code']
    wrong = f'{(int(code) + 1) % 1000000:06}'
    assert link.call('POST', '/v1/pair/finish', {'pairing': start['pairing'], 'client_id': 'other', 'code': code}, signed=False)[0] == 404
    for _ in range(4): assert link.pair_finish(start['pairing'], wrong) == (401, {'error': 'bad_code', 'message': 'The code is wrong.'})
    assert link.pair_finish(start['pairing'], wrong)[1]['error'] == 'pairing_locked'
    assert link.pair_finish(start['pairing'], code)[0] == 423
    assert 'code' not in wait_state(srv, lambda s: 'code' not in s)
    status, start = link.pair_start('')
    assert wait_state(srv, lambda s: 'code' in s)['client'] == 'A desktop'
    srv.proc.send_signal(signal.SIGUSR1)  # Return on the Q2
    code = wait_state(srv, lambda s: 'code' not in s) and None
    assert link.pair_finish(start['pairing'], '000000')[0] == 404
    status, start = link.pair_start('Mac')
    time.sleep(PAIR_S + 1.2)
    assert 'code' not in srv.state_of() and link.pair_finish(start['pairing'], '000000')[0] == 404
    status, start = link.pair_start('Studio Mac')
    code = wait_state(srv, lambda s: 'code' in s)['code']
    status, done = link.pair_finish(start['pairing'], code)
    assert status == 200 and done['device_id'] == device and len(done['token']) == 64
    clients = json.loads((srv.data/'clients.json').read_text())
    assert [(c['client_id'], c['name'], c['token']) for c in clients] == [(link.client_id, 'Studio Mac', done['token'])]
    assert (srv.data/'clients.json').stat().st_mode & 0o777 == 0o600
    assert wait_state(srv, lambda s: s['state'] == 'paired')['paired'] == '1'
    assert (srv.data/'networks').read_text() == 'aa:bb:cc:dd:ee:01\n'  # where the desktop paired

    # signatures
    assert link.call('GET', '/v1/hello')[1]['paired'] is True
    stranger = link_client.Link('127.0.0.1', port)
    assert stranger.call('GET', '/v1/status', signed=False)[1]['error'] == 'unpaired'
    stranger.token = 'f' * 64
    assert stranger.call('GET', '/v1/hello')[1]['paired'] is False
    assert stranger.call('GET', '/v1/status')[1]['error'] == 'unpaired'
    forged = link_client.Link('127.0.0.1', port, link.client_id, 'f' * 64, seq=1000)
    assert forged.call('GET', '/v1/status') == (401, {'error': 'bad_signature', 'message': 'The request signature is wrong.'})
    status, answer = link_client.Link('127.0.0.1', port, link.client_id, link.token, seq=0).call('GET', '/v1/status')
    assert (status, answer['error'], answer['seq']) == (401, 'stale', link.seq)
    h = {'X-Tether-Client': link.client_id, 'X-Tether-Seq': 'x', 'X-Tether-Sig': '0' * 64}
    assert link.call('GET', '/v1/status', signed=False, headers=h)[0] == 400

    # status, from what demo writes
    srv.ui.write_text('battery=58\ncharging=1\nplaying=0\n')
    status, st = link.call('GET', '/v1/status')
    assert status == 200 and st['battery'] == 58 and st['charging'] is True and st['playing'] is False
    assert st['card']['present'] and st['card']['total'] > 0 and st['card']['managed'] == 0 and st['manifest_generation'] == 0
    assert 0 < st['link']['idle_off_in'] <= IDLE_S and st['link']['via'] == 'wifi' and st['journal_last'] == 0
    srv.ui.write_text('battery=x\nplaying=1\n')
    st = link.call('GET', '/v1/status')[1]
    assert st['battery'] is None and st['charging'] is False and st['playing'] is True

    # the manifest
    status, headers, data = link.request('GET', '/v1/manifest')
    assert status == 200 and json.loads(data)['files'] == [] and headers['Content-Type'] == 'application/json'
    status, _, data = link.request('GET', '/v1/manifest?if_generation=0')
    assert status == 304 and data == b''
    assert link.request('GET', '/v1/manifest?if_generation=7')[0] == 200

    # uploads
    song = os.urandom(300000)
    sha = hashlib.sha256(song).hexdigest()
    path = 'Music/Kaito Sora/Bright Lanterns/01 Lantern.m4a'
    start = {'path': path, 'size': len(song), 'sha256': sha, 'kind': 'music', 'progress': {'item': 3, 'of': 12}}
    for bad, error in [({**start, 'path': 'Music/../x'}, 'bad_path'), ({**start, 'path': 'Music/a:b'}, 'bad_path'),
                       ({**start, 'kind': 'song'}, 'bad_request'), ({**start, 'sha256': 'x'}, 'bad_request'),
                       ({k: v for k, v in start.items() if k != 'size'}, 'bad_request'),
                       ({**start, 'size': 1 << 52}, 'no_space')]:
        status, answer = link.call('POST', '/v1/uploads', bad)
        assert answer['error'] == error, (bad, answer)
    (srv.card/'Music/Hand').mkdir(parents=True)
    (srv.card/'Music/Hand/copied.mp3').write_bytes(b'mine')
    assert link.call('POST', '/v1/uploads', {**start, 'path': 'Music/Hand/copied.mp3'})[1]['error'] == 'conflict'
    assert link.call('POST', '/v1/uploads', {**start, 'path': 'Music/Hand'})[1]['error'] == 'conflict'
    assert link.call('POST', '/v1/uploads', start) == (200, {'upload': sha, 'offset': 0})
    st = wait_state(srv, lambda s: s['state'] == 'syncing')
    assert (st['item'], st['of']) == ('3', '12')
    put = lambda data, rng, **kw: link.call('PUT', f'/v1/uploads/{sha}', data, headers={'Content-Range': rng}, **kw)
    assert put(song[5:10], f'bytes 5-9/{len(song)}') == (400, {'error': 'bad_range', 'message': "The range doesn't start at the part's end.", 'offset': 0})
    assert put(song[:10], f'bytes 0-9/{len(song) + 1}')[1]['error'] == 'bad_range'
    assert put(song[:10], f'bytes 0-10/{len(song)}')[1]['error'] == 'bad_request'
    assert put(song[:10], 'bytes 0-9')[1]['error'] == 'bad_request'
    assert link.call('PUT', '/v1/uploads/' + 'a' * 64, b'x', headers={'Content-Range': 'bytes 0-0/1'})[1]['error'] == 'not_found'
    assert link.call('PUT', '/v1/uploads/nothex', b'x', headers={'Content-Range': 'bytes 0-0/1'})[1]['error'] == 'not_found'
    assert put(song[:100000], f'bytes 0-99999/{len(song)}') == (200, {'offset': 100000})
    part = srv.card/f'.tether/incoming/{sha}.part'
    assert part.read_bytes() == song[:100000]
    # a body signed with the wrong token: its bytes go again
    evil = link_client.Link('127.0.0.1', port, link.client_id, 'e' * 64, seq=link.seq + 100)
    assert evil.call('PUT', f'/v1/uploads/{sha}', song[100000:200000],
                     headers={'Content-Range': f'bytes 100000-199999/{len(song)}'})[1]['error'] == 'bad_signature'
    assert part.stat().st_size == 100000
    # a connection that breaks mid-body keeps what came
    body = song[100000:150000]
    seq = link.seq = link.seq + 1
    target = f'/v1/uploads/{sha}'
    head = (f'PUT {target} HTTP/1.1\r\nHost: x\r\nContent-Length: {len(body) + 50000}\r\n'
            f'Content-Range: bytes 100000-199999/{len(song)}\r\nX-Tether-Client: {link.client_id}\r\n'
            f'X-Tether-Seq: {seq}\r\nX-Tether-Sig: {"0" * 64}\r\n\r\n').encode()
    s = socket.create_connection(('127.0.0.1', port))
    s.sendall(head + body)
    time.sleep(0.3)
    s.close()
    for _ in range(30):
        if part.stat().st_size == 150000: break
        time.sleep(0.1)
    assert part.stat().st_size == 150000
    # resumed after the helper's restart: the part's hash is read back
    srv.stop()
    assert not srv.state.exists()
    srv.start()
    link.close()
    assert link.call('POST', '/v1/uploads', start) == (200, {'upload': sha, 'offset': 150000})
    status, answer = link.upload(song, path, chunk=64 << 10)
    assert status == 201 and answer == {'path': path, 'generation': 1}, answer
    target = srv.card/path
    assert target.read_bytes() == song and not part.exists()
    manifest = json.loads((srv.card/'.tether/manifest.json').read_text())
    assert manifest['generation'] == 1 and manifest['device_id'] == device
    assert [(f['path'], f['size'], f['sha256'], f['kind']) for f in manifest['files']] == [(path, len(song), sha, 'music')]
    assert abs(manifest['files'][0]['added'] - time.time()) < 60
    assert link.call('GET', '/v1/status')[1]['card']['managed'] == len(song)
    # a managed file replaced
    song2 = song[::-1]
    assert link.upload(song2, path)[1] == {'path': path, 'generation': 2} and target.read_bytes() == song2
    # a mismatch: the part goes
    liar = {'path': 'Music/X/a.mp3', 'size': 4, 'sha256': '0' * 64, 'kind': 'music'}
    assert link.call('POST', '/v1/uploads', liar)[0] == 200
    assert link.call('PUT', '/v1/uploads/' + '0' * 64, b'abcd', headers={'Content-Range': 'bytes 0-3/4'})[1]['error'] == 'hash_mismatch'
    assert not (srv.card/'.tether/incoming'/('0' * 64 + '.part')).exists()
    # a part that is complete already finishes with an empty PUT; and an empty file
    ep = os.urandom(1000)
    esha = hashlib.sha256(ep).hexdigest()
    (srv.card/f'.tether/incoming/{esha}.part').write_bytes(ep)
    assert link.call('POST', '/v1/uploads', {'path': 'Podcasts/Show/001 Ep.mp3', 'size': 1000, 'sha256': esha.upper(), 'kind': 'podcast'})[1]['offset'] == 1000
    assert link.call('PUT', f'/v1/uploads/{esha}', b'', headers={'Content-Range': 'bytes */999'})[1]['error'] == 'bad_range'
    assert link.upload(ep, 'Podcasts/Show/001 Ep.mp3', 'podcast')[0] == 201
    assert link.upload(b'', '_explaylist_data/Empty.m3u', 'playlist') == (201, {'path': '_explaylist_data/Empty.m3u', 'generation': 4})
    # a part bigger than its file goes; a dropped one
    big = srv.card/f'.tether/incoming/{"1" * 64}.part'
    big.write_bytes(b'x' * 10)
    assert link.call('POST', '/v1/uploads', {'path': 'Music/X/b.mp3', 'size': 5, 'sha256': '1' * 64, 'kind': 'music'})[1]['offset'] == 0
    big.write_bytes(b'x' * 3)
    assert link.call('DELETE', '/v1/uploads/' + '1' * 64) == (200, {})
    assert not big.exists() and link.call('DELETE', '/v1/uploads/zz')[0] == 404
    # an upload answer's path whose place was taken by a hand-copied file since
    late = os.urandom(10)
    lsha = hashlib.sha256(late).hexdigest()
    assert link.call('POST', '/v1/uploads', {'path': 'Music/L/l.mp3', 'size': 10, 'sha256': lsha, 'kind': 'music'})[0] == 200
    (srv.card/'Music/L').mkdir()
    (srv.card/'Music/L/l.mp3').write_bytes(b'hand')
    assert link.call('PUT', f'/v1/uploads/{lsha}', late, headers={'Content-Range': 'bytes 0-9/10'})[1]['error'] == 'conflict'
    # 100-continue, pipelined requests on one connection
    seq = link.seq = link.seq + 1
    target = '/v1/hello'
    one = (f'GET {target} HTTP/1.1\r\nHost: x\r\nX-Tether-Client: {link.client_id}\r\nX-Tether-Seq: {seq}\r\n'
           f'X-Tether-Sig: {link_client.sign(link.token, "GET", target, seq)}\r\n\r\n').encode()
    got = raw(port, one + b'GET /v1/hello HTTP/1.1\r\nConnection: close\r\n\r\n')
    assert got.count(b'HTTP/1.1 200 OK') == 2 and b'"paired": true' in got and b'"paired": false' in got
    seq = link.seq = link.seq + 1
    body = json.dumps({'path': 'Music/Y/y.mp3', 'size': 3, 'sha256': 'a' * 64, 'kind': 'music'}).encode()
    s = socket.create_connection(('127.0.0.1', port), timeout=3)
    s.sendall((f'POST /v1/uploads HTTP/1.1\r\nContent-Length: {len(body)}\r\nExpect: 100-continue\r\nX-Tether-Client: {link.client_id}\r\n'
               f'X-Tether-Seq: {seq}\r\nX-Tether-Sig: {link_client.sign(link.token, "POST", "/v1/uploads", seq, body)}\r\n\r\n').encode())
    assert s.recv(100) == b'HTTP/1.1 100 Continue\r\n\r\n'
    s.sendall(body)
    assert b'"offset": 0' in s.recv(1000)
    s.close()

    # deletes
    assert link.delete('Music/Hand/copied.mp3')[1]['error'] == 'not_managed'
    assert link.delete('Music/a:b')[1]['error'] == 'bad_path'
    assert link.call('DELETE', '/v1/files')[1]['error'] == 'bad_path'
    (srv.card/'Music/Kaito Sora/Paper').mkdir()
    assert link.delete('Music/kaito sora/bright lanterns/01 lantern.M4A') == (200, {'generation': 5})
    assert not (srv.card/'Music/Kaito Sora/Bright Lanterns').exists() and (srv.card/'Music/Kaito Sora/Paper').exists()
    assert link.upload(song, 'Music/Solo.m4a')[0] == 201
    assert link.delete('Music/Solo.m4a')[0] == 200 and (srv.card/'Music').exists()
    assert link.delete('Podcasts/Show/001 Ep.mp3')[0] == 200 and (srv.card/'Podcasts').exists() and not (srv.card/'Podcasts/Show').exists()
    assert link.delete('_explaylist_data/Empty.m3u')[0] == 200 and (srv.card/'_explaylist_data').exists()

    firmware_checks(srv, link)

    # the card in USB mode, then back with a manifest a USB sync wrote
    srv.mount(False)
    assert link.call('GET', '/v1/manifest')[1]['error'] == 'card_missing'
    assert link.call('POST', '/v1/uploads', start)[1]['error'] == 'card_missing'
    assert link.call('GET', '/v1/status')[1]['card'] == {'present': False, 'total': 0, 'free': 0, 'managed': 0}
    usb = usb_manifest = {'v': 1, 'device_id': device, 'generation': 50, 'files': [
        {'path': 'Music/U/u.flac', 'size': 7, 'sha256': 'b' * 64, 'kind': 'music', 'added': 1}]}
    (srv.card/'.tether/manifest.json').write_text(json.dumps(usb))
    os.utime(srv.card/'.tether/manifest.json', (time.time() + 5,) * 2)
    srv.mount(True)
    st = link.call('GET', '/v1/status')[1]
    assert st['manifest_generation'] == 50 and st['card']['managed'] == 7
    assert json.loads(link.request('GET', '/v1/manifest')[2]) == usb
    (srv.card/'.tether/manifest.json').write_text('{"files": [')  # unreadable: the one in memory stays
    os.utime(srv.card/'.tether/manifest.json', (time.time() + 10,) * 2)
    assert link.call('GET', '/v1/status')[1]['card']['managed'] == 7
    (srv.card/'.tether/manifest.json').write_text(json.dumps(usb))
    os.utime(srv.card/'.tether/manifest.json', (time.time() + 15,) * 2)

    # malformed requests, sizes, unknown calls, too many connections
    assert raw(port, b'nonsense\r\n\r\n').startswith(b'HTTP/1.1 400')
    assert raw(port, b'GET /v1/hello FTP/1\r\n\r\n').startswith(b'HTTP/1.1 400')
    assert raw(port, b'GET /v1/hello HTTP/1.1\r\nContent-Length: x\r\n\r\n').startswith(b'HTTP/1.1 400')
    assert raw(port, b'GET /v1/hello HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n').startswith(b'HTTP/1.1 400')
    assert raw(port, b'GET /' + b'x' * (8192 - 5)).startswith(b'HTTP/1.1 400')
    assert raw(port, b'GET /v1/hello HTTP/1.0\r\n\r\n').startswith(b'HTTP/1.1 200')
    got = raw(port, b'POST /v1/pair/start HTTP/1.1\r\nContent-Length: 5000000\r\n\r\n')
    assert got.startswith(b'HTTP/1.1 413') and b'Connection: close' in got
    assert link.call('GET', '/v1/nothing', signed=False)[1]['error'] == 'not_found'
    assert link.call('POST', '/v1/uploads', start)[0] == 200
    seq = link.seq = link.seq + 1
    got = raw(port, (f'PUT /v1/uploads/{sha} HTTP/1.1\r\nContent-Length: {65 << 20}\r\nContent-Range: bytes 0-{(65 << 20) - 1}/{len(song)}\r\n'
                     f'X-Tether-Client: {link.client_id}\r\nX-Tether-Seq: {seq}\r\nX-Tether-Sig: {"0" * 64}\r\n\r\n').encode())
    assert got.startswith(b'HTTP/1.1 413')
    many = [socket.create_connection(('127.0.0.1', port), timeout=2) for _ in range(5)]
    time.sleep(0.5)  # a fifth takes the place of the one used longest ago: the first
    for s in many: s.sendall(b'GET /v1/hello HTTP/1.1\r\nConnection: close\r\n\r\n')
    answered = []
    for s in many:
        try: answered.append(s.recv(20).startswith(b'HTTP/1.1 200'))
        except ConnectionResetError: answered.append(False)
        s.close()
    assert answered == [False, True, True, True, True], answered

    # commits: refused while a scan runs, and for a path that isn't one; one demo doesn't take in time is pending,
    # and the next keeps its lines under a new seq; one demo answers is updated
    srv.ui.write_text('battery=50\nbusy=1\n')
    status, headers, data = link.request('POST', '/v1/commit', {'added': ['Music/A/a.mp3']})
    assert status == 409 and json.loads(data)['error'] == 'busy' and headers['Retry-After'] == '30'
    srv.ui.write_text('battery=50\nbusy=0\n')
    for bad in [{'added': ['Music/../a']}, {'removed': 'Music/a'}, {'added': [3]}, {'added': ['Music/a'], 'removed': ['x']}]:
        assert link.call('POST', '/v1/commit', bad)[1]['error'] == 'bad_path', bad
    assert not srv.commit.exists()
    assert link.call('POST', '/v1/commit', {'added': ['Music/A/a.mp3', 'Music/A/b.mp3'], 'removed': ['Music/Old/x.flac']}) == (202, {'library': 'pending'})
    first = srv.commit.read_text().splitlines()
    assert first[1:] == [f'+{srv.card}/Music/A/a.mp3', f'+{srv.card}/Music/A/b.mp3', f'-{srv.card}/Music/Old/x.flac']
    def answer(seq_after):  # demo: the seq it took into .done, once it is there
        for _ in range(40):
            lines = srv.commit.read_text().splitlines() if srv.commit.exists() else []
            if lines and int(lines[0]) > seq_after:
                srv.done.write_text(lines[0])
                return
            time.sleep(0.05)
    import threading
    t = threading.Thread(target=answer, args=(int(first[0]),))
    t.start()
    assert link.call('POST', '/v1/commit', {'added': ['Podcasts/S/1.mp3']}) == (200, {'library': 'updated'})
    t.join()
    second = srv.commit.read_text().splitlines()
    assert int(second[0]) > int(first[0]) and second[1:] == first[1:] + [f'+{srv.card}/Podcasts/S/1.mp3']
    t = threading.Thread(target=answer, args=(int(second[0]),))
    t.start()
    assert link.call('POST', '/v1/commit', {'removed': ['Music/B/b.mp3']})[0] == 200  # the last one taken: not kept
    t.join()
    assert srv.commit.read_text().splitlines()[1:] == [f'-{srv.card}/Music/B/b.mp3']
    # the card back from USB storage: its commit.json handed over and deleted (a bad one deleted too), its
    # journal-ack.json taken, the managed list written from its manifest
    usb = srv.card/'.tether/commit.json'
    usb.write_text(json.dumps({'added': ['Music/U/u.flac'], 'removed': []}))
    (srv.card/'.tether/journal-ack.json').write_text('{"acked": 3}')
    assert subprocess.run([str(srv.exe), '--card']).returncode == 0 and not usb.exists()
    assert srv.commit.read_text().splitlines()[1:] == [f'+{srv.card}/Music/U/u.flac']
    assert (srv.data/'journal-ack').read_text() == '3'
    usb.write_text('{"added": ["../x"]}')
    assert subprocess.run([str(srv.exe), '--card']).returncode == 0 and not usb.exists()
    managed = srv.data/'managed'
    want = sorted({link_hash(f['path']) for f in usb_manifest['files']} | {link_hash('Music/U/')})  # a folder's too
    assert list(memoryview(managed.read_bytes()).cast('I')) == want
    # a folder's remove request stays while a file under it is managed; one for a folder no longer managed goes
    (srv.data/'removing').write_bytes(memoryview((ctypes.c_uint * 2)(link_hash('Music/U/'), link_hash('Music/Gone/'))).cast('B'))
    assert subprocess.run([str(srv.exe), '--card']).returncode == 0
    assert list(memoryview((srv.data/'removing').read_bytes()).cast('I')) == [link_hash('Music/U/')]
    # the card's manifest of another device_id (another Q2's, or this one's before a data wipe): this Q2's, its files
    # kept, its generation raised; a card without one gets one with no files
    mf = srv.card/'.tether/manifest.json'
    mf.write_text(json.dumps({**usb_manifest, 'device_id': 'q2-0123456789ab'}))
    assert subprocess.run([str(srv.exe), '--card']).returncode == 0
    assert json.loads(mf.read_text()) == {**usb_manifest, 'generation': 51}
    assert subprocess.run([str(srv.exe), '--card']).returncode == 0 and json.loads(mf.read_text())['generation'] == 51
    mf.rename(tmp/'kept.json')
    assert subprocess.run([str(srv.exe), '--card']).returncode == 0
    assert json.loads(mf.read_text()) == {'v': 1, 'device_id': device, 'generation': 0, 'files': []}
    (tmp/'kept.json').rename(mf)
    assert subprocess.run([str(srv.exe), '--card']).returncode == 0

    # the journal: what demo wrote, past an after and the acknowledged ones; an ack; the status's last
    events = [{'seq': i, 'at': 1764330000 + i, 'type': 'played', 'path': f'Music/U/{i}.flac'} for i in range(1, 8)]
    (srv.data/'journal').write_text(''.join(json.dumps(e) + '\n' for e in events) + 'garbage\n{"seq": "x"}\n')
    assert link.call('GET', '/v1/journal') == (200, {'events': events[3:], 'last': 7})
    assert link.call('GET', '/v1/journal?after=5') == (200, {'events': events[5:], 'last': 7})
    assert link.call('GET', '/v1/journal?after=x')[1]['error'] == 'bad_request'
    assert link.call('POST', '/v1/journal/ack', {'upto': 6}) == (200, {})
    assert link.call('POST', '/v1/journal/ack', {'upto': 2}) == (200, {}) and (srv.data/'journal-ack').read_text() == '6'
    assert link.call('POST', '/v1/journal/ack', {})[1]['error'] == 'bad_request'
    assert link.call('GET', '/v1/journal') == (200, {'events': events[6:], 'last': 7})
    assert link.call('GET', '/v1/status')[1]['journal_last'] == 7
    (srv.data/'journal').write_text(''.join(json.dumps({**events[0], 'seq': i}) + '\n' for i in range(1, 1500)))
    page = link.call('GET', '/v1/journal')[1]
    assert len(page['events']) == 1000 and page['events'][0]['seq'] == 7 and page['last'] == 1499

    # forget, then the idle-off: not while stock's confirm of an install may be up, until demo says it was declined
    srv.done.write_text(srv.commit.read_text().split('\n')[0])  # the USB sync's commit applied
    srv.ui.write_text('battery=50\n')
    tar = (srv.card/'update.tar').read_bytes()
    assert link.call('POST', '/v1/firmware/install', {'sha256': hashlib.sha256(tar).hexdigest()})[0] == 202
    seq = wait_state(srv, lambda s: 'install' in s)['install']
    assert link.call('DELETE', '/v1/pair') == (200, {})
    assert link.call('GET', '/v1/status')[1]['error'] == 'unpaired'
    assert json.loads((srv.data/'clients.json').read_text()) == []
    time.sleep(IDLE_S + 1.5)
    assert srv.proc.poll() is None
    srv.ui.write_text(f'battery=50\ndeclined={seq}\n')
    assert srv.proc.wait(timeout=3) == 0
    assert not srv.state.exists()
    srv.start()
    assert link_client.Link('127.0.0.1', port).call('GET', '/v1/hello', signed=False)[1]['device_id'] == device
    srv.stop()

    # auto sync: on another network it exits at once (3), on none yet with 4; on the one a desktop paired on it runs,
    # AUTO_S after the last request; with no desktop paired any more it exits too
    srv.network('0101A8C0', 'aa:bb:cc:dd:ee:02')
    assert subprocess.run([str(srv.exe), '--auto', '--port', str(port)], timeout=5).returncode == 3
    (srv.data/'clients.json').write_text(json.dumps([{'client_id': link.client_id, 'name': 'Mac', 'token': link.token, 'seq': 0}]))
    assert subprocess.run([str(srv.exe), '--auto', '--port', str(port)], timeout=5).returncode == 3
    srv.route.write_text('Iface\tDestination\tGateway \tFlags\n')  # no network yet (joining): 4, demo tries again soon
    assert subprocess.run([str(srv.exe), '--auto', '--port', str(port)], timeout=5).returncode == 4
    srv.network('0102A8C0', 'aa:bb:cc:dd:ee:01')
    srv.start('--auto')
    st = link_client.Link('127.0.0.1', port, link.client_id, link.token, seq=50).call('GET', '/v1/status')[1]
    assert 0 < st['link']['idle_off_in'] <= AUTO_S
    began = time.time()
    assert srv.proc.wait(timeout=AUTO_S + 3) == 0 and time.time() - began >= AUTO_S - 1.5
    # a gateway ARP never resolves (a datagram to its discard port asks it to, for a second) is known by its address
    srv.network('0200007F', None)
    began = time.time()
    assert subprocess.run([str(srv.exe), '--auto', '--port', str(port)], timeout=5).returncode == 3
    assert time.time() - began >= 0.9
    (srv.data/'networks').write_text('aa:bb:cc:dd:ee:01\n127.0.0.2\n')
    srv.start('--auto')
    srv.stop()
    srv.network('0102A8C0', 'aa:bb:cc:dd:ee:01')
    # the networks kept: each once, the last NETWORKS_MAX
    (srv.data/'networks').write_text(''.join(f'aa:bb:cc:dd:ee:{i:02x}\n' for i in range(10, 18)))
    srv.start()
    other = link_client.Link('127.0.0.1', port, link.client_id, link.token, seq=100)
    assert other.call('GET', '/v1/status')[0] == 200 and other.call('GET', '/v1/status')[0] == 200
    srv.stop()
    assert (srv.data/'networks').read_text() == ''.join(f'aa:bb:cc:dd:ee:{i:02x}\n' for i in range(11, 18)) + 'aa:bb:cc:dd:ee:01\n'


def firmware_checks(srv, link):
    """protocol.md's Firmware: update.tar uploaded (that path for that kind only, room for it twice), put at the card's
    root without the manifest, read back by the install call, handed to demo, and the answer demo gives"""
    tar = update_tar()
    sha = hashlib.sha256(tar).hexdigest()
    start = {'path': 'update.tar', 'size': len(tar), 'sha256': sha, 'kind': 'firmware'}
    for bad in [{**start, 'path': 'Music/update.tar'}, {**start, 'path': '/update.tar'}, {**start, 'kind': 'music'},
                {**start, 'path': 'update.tar.part'}, {k: v for k, v in start.items() if k != 'kind'}]:
        assert link.call('POST', '/v1/uploads', bad)[1]['error'] == 'bad_path', bad
    assert link.call('POST', '/v1/uploads', {**start, 'path': 'Music/X/a.mp3'})[1]['error'] == 'bad_path'  # firmware: update.tar only
    assert link.call('POST', '/v1/uploads', {**start, 'kind': 'firmwares'})[1]['error'] == 'bad_path'
    assert link.call('POST', '/v1/uploads', {**start, 'sha256': 'x'})[1]['error'] == 'bad_request'
    free = link.call('GET', '/v1/status')[1]['card']['free']
    half = (free - (64 << 20)) * 3 // 4  # room for it once, not twice
    assert link.call('POST', '/v1/uploads', {**start, 'size': half, 'sha256': 'c' * 64}) == (507, {'error': 'no_space', 'message': "The card hasn't room for it."})
    assert link.call('POST', '/v1/uploads', {**start, 'path': 'Music/X/big.mp3', 'kind': 'music', 'size': half, 'sha256': 'c' * 64})[0] == 200
    assert link.call('DELETE', '/v1/uploads/' + 'c' * 64)[0] == 200
    status, fw = link.call('GET', '/v1/firmware')
    assert (status, fw) == (200, {'version': INSTALLED, 'card': None, 'install': 'none'})
    (srv.card/'update.tar').write_bytes(b'one copied by hand')  # whatever was there: replaced, managed or not
    manifest = (srv.card/'.tether/manifest.json').read_bytes()
    generation = json.loads(manifest)['generation']
    assert link.upload(tar, 'update.tar', 'firmware', chunk=64 << 10) == (201, {'path': 'update.tar', 'generation': generation})
    assert (srv.card/'update.tar').read_bytes() == tar and not (srv.card/f'.tether/incoming/{sha}.part').exists()
    assert (srv.card/'.tether/manifest.json').read_bytes() == manifest
    card = {'size': len(tar), 'sha256': sha, 'version': 'V002i'}
    assert link.call('GET', '/v1/firmware')[1] == {'version': INSTALLED, 'card': card, 'install': 'none'}
    # the install's refusals
    install = lambda h=sha: link.call('POST', '/v1/firmware/install', {'sha256': h})
    assert link.call('POST', '/v1/firmware/install', {})[1]['error'] == 'bad_request' and install('x')[1]['error'] == 'bad_request'
    assert install('d' * 64)[1]['error'] == 'not_found'
    srv.ui.write_text('battery=50\ncharging=0\nbusy=1\n')
    status, headers, data = link.request('POST', '/v1/firmware/install', {'sha256': sha})
    assert status == 409 and json.loads(data)['error'] == 'busy' and headers['Retry-After'] == '30'
    srv.ui.write_text('battery=50\nbusy=0\n')
    srv.commit.write_text(f'17\n+{srv.card}/Music/A/a.mp3\n')  # a commit demo hasn't applied yet
    assert install()[1]['error'] == 'busy'
    srv.done.write_text('16')
    assert install()[1]['error'] == 'busy'
    srv.done.write_text('17')
    srv.ui.write_text('battery=15\ncharging=0\n')
    assert install() == (409, {'error': 'battery_low', 'message': "The Q2's battery is low: charge it first."})
    srv.mount(False)
    assert install()[1]['error'] == 'card_missing'
    assert link.call('GET', '/v1/firmware')[1]['card'] is None  # the card is out
    srv.mount(True)
    srv.ui.write_text('battery=16\ncharging=0\n')
    for bad, error in [(update_tar(model='Shanling M0'), 'bad_firmware'), (update_tar(first='other.info'), 'bad_firmware'),
                       (update_tar(INSTALLED), 'same_version')]:
        (srv.card/'update.tar').write_bytes(bad)
        status, answer = install(hashlib.sha256(bad).hexdigest())
        assert (status, answer['error']) == (409 if error == 'same_version' else 422, error)
    assert link.call('GET', '/v1/firmware')[1]['card'] == {'size': len(bad), 'sha256': hashlib.sha256(bad).hexdigest(), 'version': INSTALLED}
    (srv.card/'update.tar').write_bytes(update_tar(first='other.info'))
    assert install('e' * 64)[1]['error'] == 'not_found'  # read back: found to be another, not a Q2's
    assert link.call('GET', '/v1/firmware')[1]['card']['version'] is None
    (srv.card/'update.tar').unlink()
    assert install()[1]['error'] == 'not_found' and link.call('GET', '/v1/firmware')[1]['card'] is None
    # one on the charger: asked, with an install= line for demo; demo's declined= its answer
    (srv.card/'update.tar').write_bytes(tar)
    assert link.call('GET', '/v1/firmware')[1]['card'] is None  # not known until an upload or install call reads it
    srv.ui.write_text('battery=15\ncharging=1\n')
    assert install() == (202, {'install': 'asked'})
    assert wait_state(srv, lambda s: 'install' in s)['install'] == '1'
    assert link.call('GET', '/v1/firmware')[1] == {'version': INSTALLED, 'card': card, 'install': 'asked'}
    srv.ui.write_text('battery=15\ncharging=1\ndeclined=\n')
    assert link.call('GET', '/v1/firmware')[1]['install'] == 'asked'
    srv.ui.write_text('battery=15\ncharging=1\ndeclined=1\n')
    assert link.call('GET', '/v1/firmware')[1]['install'] == 'declined'
    assert 'install' not in wait_state(srv, lambda s: 'install' not in s)
    assert install() == (202, {'install': 'asked'}) and wait_state(srv, lambda s: 'install' in s)['install'] == '2'
    assert link.call('GET', '/v1/firmware')[1]['install'] == 'asked'  # the last answer was the first's
    srv.ui.write_text('battery=15\ncharging=1\ndeclined=2\n')
    assert wait_state(srv, lambda s: 'install' not in s) and link.call('GET', '/v1/firmware')[1]['install'] == 'declined'
    (srv.card/'update.tar').write_bytes(b'x' * 10)
    assert link.call('GET', '/v1/firmware')[1]['card'] is None  # changed since: not the one found
    (srv.card/'update.tar').write_bytes(tar)
    srv.commit.unlink()
    srv.done.unlink()


def main():
    with tempfile.TemporaryDirectory(prefix='q2-link-') as d:
        tmp = pathlib.Path(d)
        core_checks(tmp)
        link_checks(tmp)
    print('link: ok')


if __name__ == '__main__':
    main()
