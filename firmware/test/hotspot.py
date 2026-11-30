#!/usr/bin/env python3
"""Wi-Fi setup from a phone (src/helpers/hotspot.c, docs/internals.md#wi-fi-setup-from-a-phone) on the host: its pure
parts through ctypes (the join code against a code a phone's camera read, the DNS answer, the form, wpa_cli's scan
list), then q2hotspot itself on 127.0.0.1 with stand-ins for hostapd, udhcpd, ifconfig and wpa_cli: a phone's
captive-portal check, the page, a join, and each way the hotspot ends."""
import ctypes
import os
import pathlib
import signal
import socket
import struct
import subprocess
import tempfile
import time
import urllib.parse

ROOT = pathlib.Path(__file__).resolve().parents[1]
FLAGS = ['-O1', '-Wall', '-Wextra', '-Werror', '-Wshadow', '-I', str(ROOT/'src')]
SOURCES = [str(ROOT/'src/helpers/hotspot.c'), str(ROOT/'src/helpers/hotspot_core.c')]
QR_MAX = 41
# WIFI:T:WPA;S:Q2-setup-070E;P:22316561;; as qr_encode makes it, a phone's camera's and OpenCV's QRCodeDetector's read
GOLDEN = ('fe1a13f882412a08badaaae8baedf2e8bad612e8829dc208feaaabf800938000be05ebe0b4061ab0eb0d2f40ac2aae9837f189e03ce439b0a7'
          'f7852058a508402e63ed58a9585ad09779ed80b1b20e8892a18fe000b608a0fe673aa082ac38c8babbefc0bae05cd8baf567f082303ad0'
          'febdf0c0')


def core(tmp):
    so = tmp/'hotspot_core.so'
    subprocess.run(['cc', '-shared', '-fPIC', *FLAGS, SOURCES[1], '-o', str(so)], check=True)
    return ctypes.CDLL(str(so))


def qr(lib, text):
    m = (ctypes.c_ubyte * (QR_MAX * QR_MAX))()
    size = lib.qr_encode(text, len(text), m)
    return size, [[m[y * size + x] for x in range(size)] for y in range(size)]


def format_bits(rows):
    """The format information's first copy, unmasked: (level bits, mask)"""
    s = rows
    bits = [s[i][8] for i in range(6)] + [s[7][8], s[8][8], s[8][7]] + [s[8][14 - i] for i in range(9, 15)]
    word = sum(b << i for i, b in enumerate(bits)) ^ 0x5412
    return word >> 13, (word >> 10) & 7


def qr_checks(lib):
    size, rows = qr(lib, b'WIFI:T:WPA;S:Q2-setup-070E;P:22316561;;')
    hexed = ctypes.create_string_buffer(QR_MAX * 11 + 1)
    m = (ctypes.c_ubyte * (QR_MAX * QR_MAX))(*[v for row in rows for v in row])
    lib.qr_hex(m, size, hexed)
    assert size == 29 and hexed.value.decode() == GOLDEN
    for n, want in ((1, 21), (14, 21), (15, 25), (26, 25), (27, 29), (42, 29), (43, 33), (62, 33), (63, 37), (84, 37),
                    (85, 41), (106, 41), (107, 0)):  # level M's byte capacities, versions 1 to 6
        assert qr(lib, b'x' * n)[0] == want, n
    for text in (b'a', b'x' * 50, b'WIFI:T:WPA;S:A very long network name 1234567;P:12345678;;', bytes(range(1, 100))):
        size, rows = qr(lib, text)
        finder = [[1] * 7, [1, 0, 0, 0, 0, 0, 1], *[[1, 0, 1, 1, 1, 0, 1]] * 3, [1, 0, 0, 0, 0, 0, 1], [1] * 7]
        for ox, oy in ((0, 0), (size - 7, 0), (0, size - 7)):
            assert [row[ox:ox + 7] for row in rows[oy:oy + 7]] == finder
        assert [rows[6][x] for x in range(8, size - 8)] == [(x + 1) % 2 for x in range(8, size - 8)]  # timing
        assert rows[size - 8][8] == 1  # the dark module
        level, mask = format_bits(rows)
        assert level == 0 and 0 <= mask < 8  # M
    one = ctypes.create_string_buffer(21 * 6 + 1)  # the top left module alone: the high bit of the first digit
    lib.qr_hex((ctypes.c_ubyte * 441)(*([1] + [0] * 440)), 21, one)
    assert one.value == b'800000' + b'0' * 120


def uri_checks(lib):
    out = ctypes.create_string_buffer(96)
    assert lib.wifi_uri(b'Q2-setup-070E', b'22316561', out, 96) == 39 and out.value == b'WIFI:T:WPA;S:Q2-setup-070E;P:22316561;;'
    assert lib.wifi_uri(b'a;b,c:d"e\\f', b'p;w', out, 96) and out.value == b'WIFI:T:WPA;S:a\\;b\\,c\\:d\\"e\\\\f;P:p\\;w;;'
    assert lib.wifi_uri(b'Q2', b'12345678', out, 28) == 0 and lib.wifi_uri(b'Q2', b'12345678', out, 29) == 28  # its NUL


def query(name, qtype=1, qclass=1, flags=0x0100, qd=1, raw_name=None):
    labels = raw_name if raw_name is not None else b''.join(bytes([len(p)]) + p for p in name.split(b'.')) + b'\0'
    return struct.pack('>HHHHHH', 0x1234, flags, qd, 0, 0, 0) + labels + struct.pack('>HH', qtype, qclass)


def dns_checks(lib):
    out = (ctypes.c_ubyte * 600)()
    addr = bytes([192, 168, 4, 1])
    def reply(q, cap=600):
        n = lib.dns_reply(q, len(q), addr, out, cap)
        return bytes(out[:n])
    q = query(b'captive.apple.com')
    r = reply(q)
    assert r[:2] == q[:2] and r[2:4] == b'\x85\x80' and r[4:12] == b'\0\x01\0\x01\0\0\0\0'
    assert r[12:len(q)] == q[12:] and r[len(q):] == b'\xc0\x0c\0\x01\0\x01\0\0\0\0\0\x04' + addr
    assert reply(query(b'connectivitycheck.gstatic.com', qtype=255))[-4:] == addr  # ANY
    for q in (query(b'example.com', qtype=28), query(b'example.com', qclass=3)):  # AAAA, CHAOS: none
        r = reply(q)
        assert len(r) == len(q) and r[6:8] == b'\0\0'
    assert reply(query(b'x', flags=0))[2] == 0x84  # RD not asked, not set
    for q in (query(b'a', flags=0x8100), query(b'a', flags=0x2900), query(b'a', qd=2), query(b'a', qd=0), b'\0' * 16,
              query(b'', raw_name=b'\xc0\x0c'), query(b'a')[:-1], query(b'', raw_name=b'\x05ab')):
        assert reply(q) == b'', q  # a response, an opcode, two or no questions, short, compressed, cut off
    assert reply(query(b'a.b'), cap=30) == b''


def form_checks(lib):
    out = ctypes.create_string_buffer(64)
    body = b'net=other&ssid=My+Home%21%3d&psk=pa%2Bss%zz&ssid2=no'
    assert lib.form_value(body, b'ssid', out, 64) == 1 and out.value == b'My Home!='
    assert lib.form_value(body, b'psk', out, 64) == 1 and out.value == b'pa+ss%zz'
    assert lib.form_value(body, b'nope', out, 64) == 0 and out.value == b''
    assert lib.form_value(b'ssid=abcdef', b'ssid', out, 4) == 1 and out.value == b'abc'
    assert lib.form_value(b'net=', b'net', out, 64) == 1 and out.value == b''


def cli_checks(lib):
    out = (ctypes.c_ubyte * 40)()
    def un(s, cap=32):
        return bytes(out[:lib.cli_unescape(s, out, cap)])
    assert un(b'Home \\"Net\\" \\\\ \\x41\\xzz\\n\\r\\t\\e') == b'Home "Net" \\ Axzz\n\r\t\x1b'
    assert un(b'abc\\') == b'abc\\' and un(b'abcdef', 3) == b'abc'


def scan_checks(lib):
    ssid, dbm, locked, sae = (ctypes.c_ubyte * 32)(), ctypes.c_int(), ctypes.c_int(), ctypes.c_int()
    def line(s):
        n = lib.scan_line(s, ssid, ctypes.byref(dbm), ctypes.byref(locked), ctypes.byref(sae))
        return bytes(ssid[:n]), dbm.value, locked.value, sae.value
    assert line(b'aa:bb:cc:00:00:01\t2437\t-41\t[WPA2-PSK-CCMP][ESS]\tHome \\"Net\\"') == (b'Home "Net"', -41, 1, 0)
    assert line(b'aa:bb\t2412\t-70\t[ESS]\tCafe\n')[1:] == (-70, 0, 0)
    assert line(b'aa:bb\t5180\t-60\t[WPA2-SAE-CCMP][ESS]\tWPA3')[2:] == (1, 1)
    assert line(b'aa:bb\t5180\t-60\t[WPA2-PSK+SAE-CCMP][ESS]\tMixed')[2:] == (1, 0)
    assert line(b'aa:bb\t2412\t-60\t[WEP][ESS]\tOld')[2] == 1
    for s in (b'bssid / frequency / signal level / flags / ssid', b'aa:bb\t2412\t-80\t[ESS]\t', b'aa:bb\t2412\t-80',
              b'aa:bb\t2412\t-80\t' + b'[X]' * 60 + b'\tLong', b'aa:bb\t2412\t-80\t[ESS]\t' + b'\\x41' * 40 + b'!'):
        assert lib.scan_line(s, ssid, ctypes.byref(dbm), ctypes.byref(locked), ctypes.byref(sae)) == 0, s


def html_checks(lib):
    out = ctypes.create_string_buffer(64)
    s = b'<a href="x">\'&\x01\x7f'
    assert lib.html_text(s, len(s), out, 64) == len(out.value)
    assert out.value == b'&lt;a href=&quot;x&quot;&gt;&#39;&amp;\xef\xbf\xbd\xef\xbf\xbd'
    assert lib.html_text(b'abc<', 4, out, 6) == 3 and out.value == b'abc'  # &lt; doesn't fit: cut before it


def hex_checks(lib):
    out, back = ctypes.create_string_buffer(65), (ctypes.c_ubyte * 32)()
    lib.to_hex(b'\x00\xffHi', 4, out)
    assert out.value == b'00ff4869'
    assert lib.from_hex(b'00FF4869', back, 32) == 4 and bytes(back[:4]) == b'\x00\xffHi'
    for s, cap in ((b'0', 32), (b'zz', 32), (b'00ff', 1)):
        assert lib.from_hex(s, back, cap) == 0, s


def core_checks(tmp):
    lib = core(tmp)
    lib.wifi_uri.restype = lib.qr_encode.restype = ctypes.c_uint
    for check in (qr_checks, uri_checks, dns_checks, form_checks, cli_checks, scan_checks, html_checks, hex_checks):
        check(lib)


# ---- q2hotspot itself ----

SCAN = ('bssid / frequency / signal level / flags / ssid\n'
        'aa:bb:cc:00:00:01\t2437\t-41\t[WPA2-PSK-CCMP][ESS]\tHome \\"Net\\"\n'
        'aa:bb:cc:00:00:02\t5180\t-60\t[WPA2-PSK-CCMP][ESS]\tHome \\"Net\\"\n'
        'aa:bb:cc:00:00:03\t2412\t-70\t[ESS]\t<script>alert(1)</script>\n'
        'aa:bb:cc:00:00:04\t2412\t-75\t[WPA2-SAE-CCMP][ESS]\tWPA3 only\n'
        'aa:bb:cc:00:00:05\t2412\t-80\t[ESS]\t\n')
NETWORKS = 'network id / ssid / bssid / flags\n0\tCafe\tany\t\n1\tHome \\"Net\\"\tany\t[CURRENT]\n'


class Fakes:
    """hostapd, udhcpd, ifconfig and wpa_cli as shell scripts in d: each logs its arguments to calls; hostapd says
    AP-ENABLED (unless d/hostapd.fail), and a station's arrival or leaving once d/join or d/leave appears; wpa_cli
    answers as wpa_supplicant 2.9 does, add_network with 3, FAIL to everything with d/cli.fail, to set_network with
    d/set.fail, and nothing at all with d/cli.dead"""
    def __init__(self, d):
        self.d = d
        self.calls = d/'calls'
        (d/'scan').write_text(SCAN)
        (d/'networks').write_text(NETWORKS)
        script = {
            'hostapd': f'''echo "hostapd $*" >> {self.calls}
[ -e {d}/hostapd.fail ] && {{ echo "nl80211: could not configure driver mode"; exit 1; }}
trap 'echo "hostapd TERM" >> {self.calls}; exit 0' TERM
echo "wlan1: interface state UNINITIALIZED->ENABLED"; echo "wlan1: AP-ENABLED"
while :; do
  [ -e {d}/join ] && rm {d}/join && echo "wlan1: AP-STA-CONNECTED aa:66:c3:eb:6c:46"
  [ -e {d}/leave ] && rm {d}/leave && echo "wlan1: AP-STA-DISCONNECTED aa:66:c3:eb:6c:46"
  [ -e {d}/die ] && exit 1
  sleep 0.05
done''',
            'udhcpd': f'''echo "udhcpd $*" >> {self.calls}
trap 'exit 0' TERM
while :; do sleep 0.05; done''',
            'ifconfig': f'echo "ifconfig $*" >> {self.calls}',
            'wpa_cli': f'''shift 2
printf 'wpa_cli' >> {self.calls}; for a in "$@"; do printf ' [%s]' "$a" >> {self.calls}; done; echo >> {self.calls}
[ -e {d}/cli.dead ] && exit 255
case "$1" in
status) printf 'bssid=aa\\nfreq=2437\\nssid=Home\\nwpa_state=COMPLETED\\n' ;;
scan_results) cat {d}/scan ;;
list_networks) cat {d}/networks ;;
add_network) [ -e {d}/cli.fail ] && echo FAIL || echo 3 ;;
set_network) [ -e {d}/cli.fail ] || [ -e {d}/set.fail ] && echo FAIL || echo OK ;;
*) [ -e {d}/cli.fail ] && echo FAIL || echo OK ;;
esac''',
        }
        for name, body in script.items():
            p = d/name
            p.write_text('#!/bin/sh\n' + body + '\n')
            p.chmod(0o755)

    def log(self):
        return self.calls.read_text().splitlines() if self.calls.exists() else []

    def touch(self, name):
        (self.d/name).write_text('')


def free_port(kind):
    s = socket.socket(socket.AF_INET, kind)
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


class Helper:
    """q2hotspot built for d (its fakes, files and ports), WAIT_S wait"""
    def __init__(self, d, wait=30, name='q2hotspot'):
        self.d, self.fakes = d, Fakes(d)
        self.net, self.run, self.state, self.conf = d/'net', d/'run', d/'q2hotspot.state', d/'wpa_supplicant.conf'
        (self.net/'wlan1').mkdir(parents=True, exist_ok=True)
        (self.net/'wlan1/address').write_text('2a:f5:2b:9d:07:0e\n')
        self.dns, self.http = free_port(socket.SOCK_DGRAM), free_port(socket.SOCK_STREAM)
        self.bin = d/name
        defines = dict(HOSTAPD=d/'hostapd', UDHCPD=d/'udhcpd', IFCONFIG=d/'ifconfig', WPA_CLI=d/'wpa_cli',
                       WPA_CONF=self.conf, SYS_NET=self.net, RUN_DIR=self.run, STATE_FILE=self.state, ADDR='127.0.0.1')
        subprocess.run(['cc', *FLAGS, *[f'-D{k}="{v}"' for k, v in defines.items()], f'-DDNS_PORT={self.dns}',
                        f'-DHTTP_PORT={self.http}', f'-DWAIT_S={wait}', '-DSCAN_WAIT_S=0', *SOURCES, '-o', str(self.bin)],
                       check=True)
        self.proc = None

    def start(self, *args):
        for f in ('join', 'leave', 'die', 'hostapd.fail', 'cli.fail', 'set.fail', 'cli.dead', 'calls'):
            (self.d/f).unlink(missing_ok=True)
        self.state.unlink(missing_ok=True)
        self.proc = subprocess.Popen([str(self.bin), *args])
        return self

    def phase(self):
        return self.fields().get('phase')

    def fields(self):
        try:
            text = self.state.read_text()
        except FileNotFoundError:
            return {}
        return dict(line.split('=', 1) for line in text.splitlines() if '=' in line)

    def wait_phase(self, want, timeout=10):
        until = time.time() + timeout
        while self.phase() != want:
            assert time.time() < until, (want, self.fields())
            time.sleep(0.02)
        return self.fields()

    def end(self, timeout=10):
        return self.proc.wait(timeout)

    def request(self, method='GET', path='/', host='127.0.0.1', body=None, raw=None):
        with socket.create_connection(('127.0.0.1', self.http), timeout=10) as s:
            if raw is None:
                data = urllib.parse.urlencode(body).encode() if isinstance(body, dict) else (body or b'')
                head = f'{method} {path} HTTP/1.1\r\nHost: {host}:80\r\nContent-Length: {len(data)}\r\n'
                raw = (head + ('Content-Type: application/x-www-form-urlencoded\r\n' if data else '') + '\r\n').encode() + data
            s.sendall(raw)
            reply = b''
            while chunk := s.recv(65536):
                reply += chunk
        head, _, page = reply.partition(b'\r\n\r\n')
        return head.decode(), page.decode()

    def ask(self, name):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(5)
        s.sendto(query(name), ('127.0.0.1', self.dns))
        reply = s.recv(600)
        s.close()
        return socket.inet_ntoa(reply[-4:])


def page_checks(h):
    f = h.wait_phase('waiting')
    assert f['addr'] == 'Q2-setup-070E' and len(f['pin']) == 8 and f['pin'].isdigit(), f
    assert f['qrsize'] == '29' and len(f['qr']) == 29 * 8 and f['note'] == 'Your phone then opens the setup page'
    conf = (h.run/'hostapd.conf').read_text()
    assert 'interface=wlan1\n' in conf and 'ssid=Q2-setup-070E\n' in conf and f'wpa_passphrase={f["pin"]}\n' in conf
    assert 'hw_mode=g\nchannel=6\n' in conf and (h.run/'hostapd.conf').stat().st_mode & 0o777 == 0o600
    log = h.fakes.log()
    assert 'ifconfig wlan1 127.0.0.1 netmask 255.255.255.0 up' in log
    assert f'udhcpd -f {h.run}/udhcpd.conf' in log and 'opt dns 127.0.0.1' in (h.run/'udhcpd.conf').read_text()
    assert 'wpa_cli [scan]' in log  # results ready for the page
    # a phone's captive-portal check: every name is the Q2, every other host is sent to its page
    assert h.ask(b'captive.apple.com') == '127.0.0.1' and h.ask(b'connectivitycheck.gstatic.com') == '127.0.0.1'
    head, page = h.request(path='/hotspot-detect.html', host='captive.apple.com')
    assert head.startswith('HTTP/1.1 302') and 'Location: http://127.0.0.1/' in head and page == ''
    assert h.request(path='/favicon.ico')[0].startswith('HTTP/1.1 302')
    head, page = h.request()
    assert head.startswith('HTTP/1.1 200') and 'Cache-Control: no-store' in head
    assert page.count('class=net>') == 4  # Home "Net" once, the script, WPA3 only, Other network
    assert 'Home &quot;Net&quot;' in page and '&lt;script&gt;alert(1)&lt;/script&gt;' in page and '<script>' not in page
    assert 'value=486f6d6520224e657422 checked' in page and '&#128274; -41 dBm' in page and '>-70 dBm' in page
    h.request(path='/?scan')
    assert h.fakes.log().count('wpa_cli [scan]') == 2
    assert h.request(method='POST', path='/join', body={'net': '486f6d6520224e657422', 'psk': 'short'})[1].count('8 to 63')
    assert 'Choose a network' in h.request(method='POST', path='/join', body={'net': 'other', 'ssid': ''})[1]
    assert 'Choose a network' in h.request(method='POST', path='/join', body={'net': 'zz'})[1]
    assert '8 to 63' in h.request(method='POST', path='/join', body={'net': '41', 'psk': 'pass\x01word'})[1]
    assert h.request(raw=b'GET / HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: 999999\r\n\r\n') == ('', '')
    assert h.request(raw=b'GET / HTTP/1.1\r\n') == ('', '')  # never ends its head
    h.fakes.touch('join')
    assert h.wait_phase('joined')['note'] == 'Phone connected: finish on its screen'
    h.fakes.touch('leave')
    h.wait_phase('waiting')
    h.fakes.touch('join')
    h.wait_phase('joined')


def join_checks(h, tmp):
    h.start()
    page_checks(h)
    head, page = h.request(method='POST', path='/join', body={'net': '486f6d6520224e657422', 'psk': 'pa ss"word&1'})
    assert head.startswith('HTTP/1.1 200') and '<h1>Saved</h1>' in page and 'joins <b>Home &quot;Net&quot;</b>.' in page
    f = h.wait_phase('saved')
    assert f['saved'] == 'Home "Net"' and f['addr'] == 'Q2-setup-070E'
    assert h.end() == 0
    log = h.fakes.log()
    cli = [line for line in log if line.startswith('wpa_cli') and 'scan' not in line and 'status' not in line]
    assert cli == ['wpa_cli [add_network]', 'wpa_cli [set_network] [3] [ssid] [486f6d6520224e657422]',
                   'wpa_cli [set_network] [3] [psk] ["pa ss"word&1"]', 'wpa_cli [list_networks]',
                   'wpa_cli [remove_network] [1]', 'wpa_cli [enable_network] [3]', 'wpa_cli [save_config]',
                   'wpa_cli [reconnect]'], cli
    assert 'hostapd TERM' in log and log[-1] == 'ifconfig wlan1 down'
    assert not (h.run/'hostapd.conf').exists() and not h.conf.exists()

    # another network by its name, open; one with WPA3 alone
    h.start('-n', 'Scan me')
    assert h.wait_phase('waiting')['note'] == 'Scan me'
    h.request(method='POST', path='/join', body={'net': 'other', 'ssid': 'Cafe', 'psk': ''})
    assert h.end() == 0 and h.fields()['saved'] == 'Cafe'
    assert 'wpa_cli [set_network] [3] [key_mgmt] [NONE]' in h.fakes.log() and 'wpa_cli [remove_network] [0]' in h.fakes.log()
    h.start()
    h.wait_phase('waiting')
    h.request(method='POST', path='/join', body={'net': '57504133206f6e6c79', 'psk': '12345678'})
    assert h.end() == 0
    log = h.fakes.log()
    assert 'wpa_cli [set_network] [3] [key_mgmt] [WPA-PSK SAE]' in log and 'wpa_cli [set_network] [3] [ieee80211w] [1]' in log

    # wpa_supplicant refusing, or not running: the network goes to its file, and a name with a control character
    # is one line for demo's toast
    for refusal in ('cli.fail', 'set.fail', 'cli.dead'):
        h.start()
        h.wait_phase('waiting')
        h.fakes.touch(refusal)
        page = h.request(method='POST', path='/join', body={'net': 'other', 'ssid': 'Tab\there', 'psk': '12345678'})[1]
        assert 'the next time its Wi-Fi turns on' in page and h.end() == 0 and h.fields()['saved'] == 'Tab?here'
        # a network half set is taken out again
        assert ('wpa_cli [remove_network] [3]' in h.fakes.log()) == (refusal == 'set.fail')
    assert h.conf.read_text() == '\nnetwork={\n\tssid=5461620968657265\n\tpsk="12345678"\n}\n' * 3
    h.conf.write_text('')
    h.start()
    h.wait_phase('waiting')
    h.fakes.touch('cli.dead')
    h.request(method='POST', path='/join', body={'net': 'other', 'ssid': 'Open', 'psk': ''})
    assert h.end() == 0 and h.conf.read_text() == '\nnetwork={\n\tssid=4f70656e\n\tkey_mgmt=NONE\n}\n'
    h.conf.chmod(0o400)
    h.start()
    h.wait_phase('waiting')
    h.fakes.touch('cli.dead')
    page = h.request(method='POST', path='/join', body={'net': 'other', 'ssid': 'Open', 'psk': ''})[1]
    assert "couldn't be saved" in page and h.phase() == 'waiting'  # still up for another try
    h.proc.send_signal(signal.SIGTERM)
    assert h.end() == 3
    h.conf.chmod(0o600)


def end_checks(h, short):
    # SIGTERM (the page's Return): ended, everything stopped
    h.start()
    h.wait_phase('waiting')
    h.proc.send_signal(signal.SIGTERM)
    assert h.end() == 3 and h.phase() == 'ended'
    assert 'hostapd TERM' in h.fakes.log() and h.fakes.log()[-1] == 'ifconfig wlan1 down'
    # hostapd ending under it
    h.start()
    h.wait_phase('waiting')
    h.fakes.touch('die')
    assert h.end() == 1 and h.fields() == {'phase': 'failed', 'say': "Can't start the hotspot",
                                           'sub': 'Turn Wi-Fi off and on, then try again'}
    # hostapd never enabling the hotspot, in the screen's own words
    h.start('-f', 'Kein Hotspot', '-r', 'Nochmal')
    h.fakes.touch('hostapd.fail')
    assert h.end() == 1 and h.fields()['say'] == 'Kein Hotspot' and h.fields()['sub'] == 'Nochmal'
    # no second interface
    (h.net/'wlan1/address').unlink()
    h.start()
    assert h.end() == 1 and h.phase() == 'failed' and not any(l.startswith('hostapd') for l in h.fakes.log())
    (h.net/'wlan1/address').write_text('2a:f5:2b:9d:07:0e\n')
    # the port taken
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # past the last run's connections in TIME_WAIT
        s.bind(('127.0.0.1', h.http))
        s.listen(1)
        h.start()
        assert h.end() == 1 and h.phase() == 'failed'
    # the time up with nothing saved
    short.start('-s', 'Los', '-w', 'Moment', '-j', 'Da')
    short.wait_phase('waiting')
    assert short.end() == 2 and short.phase() == 'ended' and 'hostapd TERM' in short.fakes.log()
    assert subprocess.run([str(short.bin), '-x'], stderr=subprocess.DEVNULL).returncode == 64


def main():
    with tempfile.TemporaryDirectory(prefix='q2-hotspot-') as d:
        tmp = pathlib.Path(d)
        core_checks(tmp)
        (tmp/'long').mkdir()
        (tmp/'short').mkdir()
        h = Helper(tmp/'long')
        join_checks(h, tmp)
        end_checks(h, Helper(tmp/'short', wait=2))
    print('hotspot: ok')


if __name__ == '__main__':
    os.environ.setdefault('LC_ALL', 'C')
    main()
