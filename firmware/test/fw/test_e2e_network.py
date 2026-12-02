"""End to end: the online features as a user meets them, through their real entry points, with stock's
network, card, thread and UI calls stubbed at their boundary (docs/internals.md: System Update, the Tether link's
install, the lyrics and cover match).

One world stands in for the Q2 around the firmware: the card and /tmp as dicts (the card with its room),
the shell for the commands the firmware runs (rm, busybox unzip, find, kill), demo's
libcurl over routes by URL, AF_UNIX sockets to the card's programs, and the window manager: its widgets,
timers, toasts and threads. A worker thread runs at the next UI pass after it starts, as it would beside
the UI loop, or when a test says; a transfer can hand the UI passes, presses or another track while it
runs, which is where cancels and skips land."""
import ctypes as C
import fnmatch
import json
import hashlib
import re
import shlex
import struct

import pytest

import host
from conftest import O, Deques, Dirent, block, high_halves, libc
from test_lyrics import Ly

RET_REPEAT = 8
TOAST = 'dialog/msginfo_dialog'
MB = 1 << 20

TIMER = C.CFUNCTYPE(C.c_int, C.c_void_p)
HANDLER = C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_void_p)
THREAD = C.CFUNCTYPE(C.c_void_p, C.c_void_p)
WRITE = C.CFUNCTYPE(C.c_uint, C.c_void_p, C.c_uint, C.c_uint, C.c_void_p)
XFER = C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_longlong, C.c_longlong, C.c_longlong, C.c_longlong)


def s(p):
    return C.string_at(p).decode('utf-8', 'surrogateescape')


class Clock:
    """time_now_ms and CLOCK_MONOTONIC, one clock in ms; the firmware's sleeps move it."""
    def __init__(self, w, ms=50_000_000):
        self.ms, self.slept, self.hooks = ms, [], []  # hooks: what else moves with time (librespot)
        def gettime(which, ts, *_):
            t = C.cast(ts, C.POINTER(C.c_long))  # struct { long s, ns; }
            t[0], t[1] = self.ms // 1000, self.ms % 1000 * 1000000
        w.mock('time_now_ms', lambda *_: self.ms & 0xffffffff)
        w.mock('fw_clock_gettime', gettime)
        w.mock('sleep_ms', lambda ms, *_: self.sleep(ms))
        w.mock('fw_usleep', lambda us, *_: self.sleep(us // 1000))

    def sleep(self, ms):
        self.slept.append(ms)
        self.ms += ms
        self.moved()

    def moved(self):
        for hook in self.hooks:
            hook()


class Handle:
    def __init__(self, path, write):
        self.path, self.at, self.write, self.error = path, 0, write, 0


class Card:
    """The card and /tmp: files by path, folders as a set, stdio and the calls around it; the card (and only
    it) has room, which writes take and unlinks give back. Everything that changes a file is logged."""
    def __init__(self, w, room=4 << 30):
        self.w, self.room, self.log = w, room, w.log
        self.files, self.dirs, self.mtime, self.reads = {}, {'/', '/mnt', '/mnt/mmc', '/tmp', '/etc', '/proc'}, {}, {}
        self.files['/proc/mounts'] = b'/dev/mmcblk0p1 /mnt/mmc vfat rw 0 0\n'  # the card is in (card_mounted)
        self.handles, self.lists, self.listed, self.next = {}, {}, {}, 0x3000
        for name in ('fopen', 'fread', 'fwrite', 'fputs', 'fseek', 'ftell', 'fclose', 'fflush', 'ferror', 'fileno', 'fsync', 'rename',
                     'unlink', 'mkdir', 'access', '__xstat', 'statfs', 'opendir', 'readdir', 'closedir'):
            w.mock('fw_' + name, getattr(self, name.strip('_')))

    @staticmethod
    def oncard(p):
        return p.startswith('/mnt/mmc/')

    @staticmethod
    def parent(p):
        return p.rsplit('/', 1)[0] or '/'

    def exists(self, p):
        return p in self.files or p in self.dirs

    def take(self, p, size):
        """size more bytes for p: whether the card had them."""
        if self.oncard(p):
            if size > self.room:
                return False
            self.room -= size
        return True

    def put(self, p, data=b'', count=True):
        """p's bytes, its folders made; counted against the room unless count is off (a card as it came)."""
        old = len(self.files.get(p, b''))
        if count and not self.take(p, len(data) - old):
            return False
        d = self.parent(p)
        while d not in self.dirs:
            self.dirs.add(d)
            d = self.parent(d)
        self.files[p] = bytes(data)
        return True

    def drop(self, p):
        """rm -rf p."""
        for f in [f for f in self.files if f == p or f.startswith(p + '/')]:
            if self.oncard(f):
                self.room += len(self.files[f])
            del self.files[f]
        self.dirs -= {d for d in self.dirs if d == p or d.startswith(p + '/')}

    def tree(self, top='/mnt/mmc'):
        return {p[len(top) + 1:]: d for p, d in self.files.items() if p.startswith(top + '/')}

    def fopen(self, path, mode, *_):
        p, how = s(path), s(mode)
        self.reads[p] = self.reads.get(p, 0) + ('r' in how)
        if 'r' in how and not self.exists(p) or 'r' not in how and self.parent(p) not in self.dirs:
            return 0
        if 'w' in how:
            if self.oncard(p):
                self.room += len(self.files.get(p, b''))
            self.files[p] = b''
            self.log.append(('create', p))
        self.files.setdefault(p, b'')  # 'a' on a file not there yet
        f, self.next = self.next, self.next + 1
        self.handles[f] = Handle(p, 'r' not in how)
        return f

    def fread(self, out, size, n, f, *_):
        h = self.handles[f]
        data = self.files.get(h.path, b'')
        have = max(0, min(n, (len(data) - h.at) // size)) if size else 0
        C.memmove(out, data[h.at:h.at + have * size], have * size)
        h.at += have * size
        return have

    def written(self, f, data, items, size):
        h = self.handles[f]
        fits = items if not self.oncard(h.path) else min(items, self.room // size if size else items)
        self.take(h.path, fits * size)
        self.files[h.path] += data[:fits * size]
        if fits < items:
            h.error = 1
        return fits

    def fwrite(self, data, size, n, f, *_):
        return self.written(f, C.string_at(data, size * n), n, size)

    def fputs(self, text, f, *_):
        data = C.string_at(text)
        return 1 if self.written(f, data, len(data), 1) == len(data) else -1

    def fseek(self, f, offset, whence, *_):
        h = self.handles[f]
        h.at = C.c_long(offset).value + {0: 0, 1: h.at, 2: len(self.files.get(h.path, b''))}[whence]
        return 0

    def ftell(self, f, *_):
        return self.handles[f].at

    def fclose(self, f, *_):
        return -1 if self.handles.pop(f).error else 0

    def fflush(self, f, *_):
        return -1 if self.handles[f].error else 0

    def ferror(self, f, *_):
        return self.handles[f].error

    def fileno(self, f, *_):
        return f

    def fsync(self, fd, *_):
        self.log.append(('fsync', self.handles[fd].path))
        return 0

    def rename(self, a, b, *_):
        a, b = s(a), s(b)
        if a not in self.files or self.parent(b) not in self.dirs:
            return -1
        if b in self.files and self.oncard(b):
            self.room += len(self.files[b])
        self.files[b] = self.files.pop(a)
        self.log.append(('rename', a, b))
        return 0

    def unlink(self, path, *_):
        p = s(path)
        if p not in self.files:
            return -1
        if self.oncard(p):
            self.room += len(self.files[p])
        del self.files[p]
        self.log.append(('unlink', p))
        return 0

    def mkdir(self, path, mode, *_):
        p = s(path)
        if self.exists(p) or self.parent(p) not in self.dirs:
            return -1
        self.dirs.add(p)
        return 0

    def access(self, path, mode, *_):
        return 0 if self.exists(s(path)) else -1

    def xstat(self, version, path, info, *_):
        p = s(path)
        if not self.exists(p):
            return -1
        st = C.cast(info, C.POINTER(C.c_uint))  # glibc 2.28 MIPS o32: mode word 5, size 12, mtime 16
        st[5] = 0o100644 if p in self.files else 0o040755
        st[12], st[16] = len(self.files.get(p, b'')), self.mtime.get(p, 1)
        return 0

    def statfs(self, path, buf, *_):
        words = C.cast(buf, C.POINTER(C.c_uint))  # MIPS o32: f_bsize word 1, f_bavail word 7
        words[1], words[7] = 4096, self.room // 4096 if s(path).startswith('/mnt/mmc') else 1 << 20
        return 0

    def opendir(self, path, *_):
        p = s(path)
        if p not in self.dirs:
            return 0
        names = sorted({x[len(p) + 1:].split('/')[0] for x in [*self.files, *self.dirs] if x.startswith(p + '/')})
        d, self.next = self.next, self.next + 1
        self.lists[d], self.listed[d] = [Dirent(d_name=n.encode()) for n in names], 0
        return d

    def readdir(self, d, *_):
        """The next entry, kept to the test's end: the C reads its d_name after readdir returns, as
        from a DIR's own buffer."""
        rows, k = self.lists[d], self.listed[d]
        if k == len(rows):
            return 0
        self.listed[d] = k + 1
        return C.addressof(rows[k])

    def closedir(self, d, *_):
        return 0


ZIP = b'PK-fake\n'


def zipped(files):
    """A release's zip as the shell's unzip reads it: its entries and their text."""
    return ZIP + json.dumps(sorted(files.items())).encode()


class Shell:
    """system(): the firmware's commands run on the card, each '; '-separated piece by the first hook that
    matches it, else as rm, busybox unzip or find; anything else is answered 0."""
    def __init__(self, w):
        self.w, self.ran, self.hooks, self.watch = w, [], [], None
        w.mock('fw_system', self.system)

    def hook(self, pattern, fn):
        """fn(match) runs what matches pattern, ahead of the hooks before it (librespot's run before any app's)."""
        self.hooks.insert(0, (re.compile(pattern), fn))

    def system(self, cmd, *_):
        line = s(cmd)
        self.ran.append(line)
        self.w.log.append(('system', line))
        if self.watch:
            self.watch(line)
        status = 0
        for piece in line.split('; '):
            status = self.one(piece)
        return status

    def one(self, piece):
        for pattern, fn in self.hooks:
            m = pattern.fullmatch(piece)
            if m:
                return fn(m) or 0
        found = re.fullmatch(r'cd (\S+) && find (\S+) -type f > (\S+)', piece)
        if found:
            top, sub, out = found.groups()
            names = sorted(p[len(top) + 1:] for p in self.w.card.files if p.startswith(f'{top}/{sub}/'))
            return 0 if self.w.card.put(out, ''.join(n + '\n' for n in names).encode()) else 1
        if piece.startswith(('rm ', 'busybox ')):
            words = shlex.split(piece)
            if words[0] == 'rm':
                for p in words[2:]:
                    self.w.card.drop(p)
                return 0
            return self.unzip(words[2:])
        return 0

    def unzip(self, args):
        """busybox unzip [-l] [-o] -qq [-d DIR] ZIP PATTERN... -x PATTERN... [> OUT]: fnmatch without
        FNM_PATHNAME, so * spans /, as busybox 1.31.1 matches."""
        out, dest = None, None
        if '>' in args:
            out, args = args[args.index('>') + 1], args[:args.index('>')]
        opts, i = [], 0
        while args[i].startswith('-'):
            if args[i] == '-d':
                dest, i = args[i + 1], i + 2
            else:
                opts, i = opts + [args[i]], i + 1
        data, rest = self.w.card.files.get(args[i], b''), args[i + 1:]
        keep, skip = (rest[:rest.index('-x')], rest[rest.index('-x') + 1:]) if '-x' in rest else (rest, [])
        if not data.startswith(ZIP):
            return 9
        chosen = [(n, c.encode()) for n, c in json.loads(data[len(ZIP):])
                  if any(fnmatch.fnmatchcase(n, p) for p in keep) and not any(fnmatch.fnmatchcase(n, p) for p in skip)]
        if '-l' in opts:
            return 0 if self.w.card.put(out, ''.join(f'{len(c):9}  10-06-2026 13:18   {n}\n' for n, c in chosen).encode()) else 50
        return 0 if all(self.w.card.put(f'{dest}/{n}', c) for n, c in chosen) else 50


class Reply:
    """One transfer's answer: its code, body (Content-Length), redirect; cut: the byte of the body after which
    the connection drops; during(sent): called after each chunk and its progress call. A transfer carried on
    from a byte (RESUME_FROM) gets the body from there, as a 206."""
    def __init__(self, code=200, body=b'', location=None, cut=None, chunk=16384, during=None, fail=0):
        self.code, self.body, self.location, self.cut, self.chunk, self.during, self.fail = code, body, location, cut, chunk, during, fail


class Curl:
    def __init__(self):
        self.opts, self.code, self.location = {}, 0, None


class Net:
    """demo's libcurl: each transfer answered by the latest route its URL starts with; none, or the network
    down, is a host that can't be resolved. Bodies go through the write callback in chunks, the transfer's
    progress callback (when on) before and after each, as curl calls it."""
    def __init__(self, w):
        self.w, self.routes, self.asked, self.up, self.handles, self.keep = w, [], [], True, {}, []
        w.mock('fw_curl_easy_init', self.init)
        w.mock('fw_curl_easy_setopt', lambda c, opt, value, *_: self.handles[c].opts.__setitem__(opt, value))
        w.mock('fw_curl_easy_perform', self.perform)
        w.mock('fw_curl_easy_getinfo', self.getinfo)
        w.mock('fw_curl_easy_cleanup', lambda c, *_: self.handles.pop(c) and 0)

    def route(self, prefix, reply):
        self.routes.insert(0, (prefix, reply))

    def init(self, *_):
        c = 0x7000 + len(self.asked) * 16 + len(self.handles)
        self.handles[c] = Curl()
        return c

    def perform(self, c, *_):
        h = self.handles[c]
        url = s(h.opts[10002])
        self.asked.append(url)
        self.w.log.append(('get', url))
        reply = next((r for prefix, r in self.routes if url.startswith(prefix)), None)
        if not self.up or reply is None:
            return 6  # CURLE_COULDNT_RESOLVE_HOST
        reply = reply(url) if callable(reply) else reply
        h.code, h.location = reply.code, reply.location
        if reply.fail or h.opts.get(44):  # NOBODY: the headers alone
            return reply.fail
        write = WRITE(h.opts[20011]) if 20011 in h.opts else None
        progress = XFER(h.opts[20219]) if h.opts.get(43, 1) == 0 and 20219 in h.opts else None
        start = h.opts.get(21, 0)  # RESUME_FROM
        body, sent = reply.body[start:], 0
        end = len(body) if reply.cut is None else max(0, min(reply.cut - start, len(body)))
        if start and reply.code == 200:
            h.code = 206
        if progress and progress(h.opts.get(10057), len(body), 0, 0, 0):
            return 42  # CURLE_ABORTED_BY_CALLBACK
        while sent < end:
            piece = body[sent:min(end, sent + reply.chunk)]
            buf = C.create_string_buffer(piece, len(piece))
            if write and write(C.addressof(buf), 1, len(piece), h.opts.get(10001)) != len(piece):
                return 23  # CURLE_WRITE_ERROR
            sent += len(piece)
            if progress and progress(h.opts.get(10057), len(body), sent, 0, 0):
                return 42
            if reply.during:
                reply.during(sent)
        return 18 if sent < len(body) else 0  # CURLE_PARTIAL_FILE: shorter than its Content-Length

    def getinfo(self, c, what, out, *_):
        h = self.handles[c]
        if what == 0x200002:  # RESPONSE_CODE
            C.c_long.from_address(out).value = h.code
        elif what == 0x10001f:  # REDIRECT_URL
            loc = C.create_string_buffer(h.location.encode()) if h.location else None
            self.keep.append(loc)
            C.c_void_p.from_address(out).value = C.addressof(loc) if loc else None
        return 0


class Server:
    """A card program's socket: whether it listens now, its answer to a stream request, its datagrams."""
    def __init__(self, listening, answer=None, datagram=None):
        self.listening, self.answer, self.datagram = listening, answer, datagram


class Sockets:
    """AF_UNIX sockets to the card's programs, by path. A stream connection carries one request, answered
    once the firmware shuts its writing side, and read back 4 KB a recv; a datagram goes to its server."""
    def __init__(self, w):
        self.servers, self.fds, self.next = {}, {}, 40
        w.mock('fw_socket', self.socket)
        w.mock('fw_connect', self.connect)
        w.mock('fw_fcntl', lambda *_: 0)
        w.mock('fw_select', lambda *_: 1)
        w.mock('fw_send', lambda fd, buf, n, *_: self.fds[fd].__setitem__('out', self.fds[fd]['out'] + C.string_at(buf, n)) or n)
        w.mock('spot_shut', self.shut)
        w.mock('fw_recv', self.recv)
        w.mock('fw_close', lambda fd, *_: self.fds.pop(fd, None) and 0)
        w.mock('fw_sendto', self.sendto)

    def socket(self, *_):
        fd, self.next = self.next, self.next + 1
        self.fds[fd] = {'path': None, 'out': b'', 'in': None}
        return fd

    def connect(self, fd, addr, *_):
        server = self.servers.get(s(addr + 2))  # struct sockaddr_un: the family, then the path
        if not server or not server.listening():
            return -1
        self.fds[fd]['path'] = s(addr + 2)
        return 0

    def shut(self, fd, *_):
        sock = self.fds[fd]
        sock['in'] = self.servers[sock['path']].answer(sock['out'])
        return 0

    def recv(self, fd, buf, n, *_):
        sock = self.fds[fd]
        piece, sock['in'] = sock['in'][:min(n, 4096)], sock['in'][min(n, 4096):]
        C.memmove(buf, piece, len(piece))
        return len(piece)

    def sendto(self, fd, data, n, flags, to, *_):
        server = self.servers.get(s(to + 2))
        if server and server.listening() and server.datagram:
            server.datagram(C.string_at(data, n))
        return n


class Widget:
    def __init__(self, parent, kind, name, text):
        self.parent, self.kind, self.name, self.text = parent, kind, name, text
        self.children, self.visible, self.live = [], True, True


class Ui:
    """The window manager: widgets as a tree (each a zeroed block, its parent at W_PARENT), their handlers,
    texts and visibility; timers on the clock; toasts; Wi-Fi's bars; and pthreads, run at the next UI pass
    (or at once, eager) and joined by running what is left of them."""
    CREATORS = ('window_create', 'list_view_create', 'scroll_view_create', 'list_item_create', 'hscroll_label_create',
                'image_create', 'label_create', 'view_create', 'button_create')

    def __init__(self, w, clock):
        self.w, self.clock = w, clock
        self.widgets, self.keep, self.handlers, self.stale = {}, [], [], []
        self.timers, self.tid = {}, 0
        self.threads, self.started, self.eager = [], 0, False
        self.toasts, self.loop, self.wifi, self.selected, self.dialogs, self.names, self.props = [], [], -1, {}, {}, {}, {}
        self.root = self.new(0, 'window_manager')  # the windows' parent: window_manager()
        w.mock('window_manager', lambda *_: self.root)
        w.mock('widget_get_prop_str', self.prop_str)
        for name in self.CREATORS:
            if name in w.fw.stubs:
                w.mock(name, lambda parent, *_, k=name: self.new(parent, k[:-7]))
        w.mock('widget_factory_create_widget', lambda f, kind, parent, *_: self.new(parent, s(kind)))
        w.mock('widget_get_child', lambda p, i, *_: self.get(p).children[i] if p in self.widgets and i < len(self.get(p).children) else 0)
        w.mock('widget_count_children', lambda p, *_: len(self.get(p).children) if p in self.widgets else 0)
        w.mock('widget_destroy_children', lambda p, *_: p in self.widgets and [self.destroy(c) for c in list(self.get(p).children)] and 0)
        w.mock('widget_destroy', lambda p, *_: self.destroy(p))
        w.mock('window_close', lambda p, *_: self.destroy(p))
        w.mock('navigator_back', lambda *_: self.back())
        w.mock('window_manager_get_top_window', lambda *_: self.top())
        w.mock('widget_lookup', lambda p, name, *_: self.lookup(p, s(name)))
        w.mock('widget_set_name', lambda p, name, *_: setattr(self.get(p), 'name', s(name)) if p in self.widgets else 0)
        w.mock('widget_on', self.on)
        w.mock('widget_set_text_utf8', lambda p, t, *_: self.write(p, s(t)))
        w.mock('widget_set_tr_text', lambda p, t, *_: self.write(p, 'tr:' + s(t)))
        w.mock('widget_get_text_utf8', self.read)
        w.mock('widget_set_visible', lambda p, v, *_: setattr(self.get(p), 'visible', bool(v)) if p in self.widgets else 0)
        w.mock('widget_get_prop_int', lambda p, name, default, *_: self.selected.get(p, 0) if s(name) == '_ringnav_index'
               else self.props.get((p, s(name)), default))
        w.mock('widget_set_prop_int', lambda p, name, v, *_: self.props.__setitem__((p, s(name)), C.c_int(v).value) or 0)
        w.mock('timer_add', self.timer_add)
        w.mock('timer_remove', lambda i, *_: self.timers.pop(i, None) and 0)
        w.mock('navigator_to_with_context', self.navigate)
        w.mock('get_wifisignal', lambda *_: self.wifi)
        w.mock('fw_pthread_create', self.create)
        w.mock('fw_pthread_join', self.join)
        w.mock('fw_pthread_self', lambda *_: 7)

    def get(self, p):
        return self.widgets[p]

    def prop_str(self, p, name, default, *_):
        """A widget's name, as AWTK hands out its widget->name: one buffer per name a widget has had,
        kept to the test's end, so a name the C holds stays readable while it asks again."""
        if s(name) != 'name' or p not in self.widgets:
            return default
        key = (p, self.get(p).name)
        if key not in self.names:
            self.names[key] = C.create_string_buffer(key[1].encode())
        return C.addressof(self.names[key])

    def new(self, parent, kind, name='', text=''):
        if kind == 'window' and not parent:
            parent = self.root
        buf = C.create_string_buffer(0x400)
        self.keep.append(buf)
        p = C.addressof(buf)
        C.c_void_p.from_address(p + O['W_PARENT']).value = parent or None
        self.widgets[p] = Widget(parent, kind, name, text)
        if parent in self.widgets:
            self.get(parent).children.append(p)
        return p

    def write(self, p, text):
        if p in self.widgets and self.get(p).live:
            self.get(p).text = text
        elif p in self.widgets:
            self.stale.append((self.get(p).kind, text))

    def read(self, p, out, n, *_):
        data = self.get(p).text.encode() if p in self.widgets else b''
        C.memmove(out, data[:n - 1] + b'\0', min(len(data), n - 1) + 1)
        return 0

    def on(self, p, event, fn, ctx, *_):
        self.handlers.append((p, event, fn, ctx))
        return len(self.handlers)

    def fire(self, p, event):
        e = block(self.w.fw, size=0x40)
        for q, ev, fn, ctx in list(self.handlers):
            if q == p and ev == event:
                HANDLER(fn)(ctx, e)

    def destroy(self, p):
        if p not in self.widgets or not self.get(p).live:
            return 0
        for c in list(self.get(p).children):
            self.destroy(c)
        self.fire(p, O['EVT_DESTROY'])
        self.get(p).live = False
        parent = self.get(p).parent
        if parent in self.widgets and p in self.get(parent).children:
            self.get(parent).children.remove(p)
        return 0

    def windows(self):
        return [p for p, x in self.widgets.items() if x.kind == 'window' and x.live]

    def top(self):
        return (self.windows() or [0])[-1]

    def back(self):
        self.destroy(self.top())
        return 0

    def lookup(self, p, name):
        for c in self.under(p):
            if self.get(c).name == name:
                return c
        return 0

    def under(self, p):
        for c in self.get(p).children if p in self.widgets else ():
            yield c
            yield from self.under(c)

    # what the user sees
    def texts(self, p):
        """The texts on a page, in order, of what shows (each widget and its parents visible)."""
        return [self.get(c).text for c in self.under(p) if self.get(c).text and self.shows(c)]

    def shows(self, p):
        while p in self.widgets:
            if not self.get(p).visible:
                return False
            p = self.get(p).parent
        return True

    def rows(self, page):
        """A page_list's rows: each list item's caption and, when it has one, its detail."""
        out = []
        for c in self.under(page):
            if self.get(c).kind == 'list_item':
                labels = [self.get(x).text for x in self.get(c).children if self.get(x).kind == 'hscroll_label']
                out.append(tuple(labels) if len(labels) > 1 else labels[0] if labels else '')
        return out

    def row(self, page, caption):
        for c in self.under(page):
            x = self.get(c)
            if x.kind == 'list_item' and x.children and self.get(x.children[0]).text == caption:
                return c
        raise AssertionError(f'no row {caption!r} in {self.rows(page)}')

    def click(self, p):
        self.fire(p, O['EVT_CLICK'])

    def press(self, page, caption):
        self.click(self.row(page, caption))

    def navigate(self, path, info, *_):
        if s(path) in self.dialogs:  # a modal dialog: its own loop runs until it closes
            self.dialogs[s(path)]()
        if s(path) == TOAST:
            self.toasts.append(s(info + 8))
            self.w.log.append(('toast', self.toasts[-1]))
        return 0

    # time
    def timer_add(self, fn, ctx, ms, *_):
        self.tid += 1
        self.timers[self.tid] = [fn, ctx, ms, self.clock.ms + ms]
        return self.tid

    def due(self):
        while True:
            ready = sorted((t[3], i) for i, t in self.timers.items() if t[3] <= self.clock.ms)
            if not ready:
                return
            i = ready[0][1]
            fn, ctx, ms, _ = self.timers[i]
            again = TIMER(fn)(ctx) == RET_REPEAT
            if i in self.timers:
                if again:
                    self.timers[i][3] = self.clock.ms + max(ms, 1)
                else:
                    del self.timers[i]

    def run(self, ms=0, step=50):
        """ms of UI loop passes, step apart: the threads started meanwhile run, then each pass's polls
        (ringnav_sleep's) and the timers due."""
        self.work()
        self.due()
        end = self.clock.ms + ms
        while self.clock.ms < end:
            self.clock.ms = min(end, self.clock.ms + step)
            self.clock.moved()
            self.work()
            for poll in self.loop:
                poll()
            self.due()

    # threads
    def create(self, t, attr, fn, arg, *_):
        self.started += 1
        C.c_ulong.from_address(t).value = self.started
        if self.eager:
            THREAD(fn)(arg)
        else:
            self.threads.append((self.started, fn, arg))
        return 0

    def work(self):
        while self.threads:
            _, fn, arg = self.threads.pop(0)
            THREAD(fn)(arg)

    def join(self, thread, ret, *_):
        for k, (i, fn, arg) in enumerate(self.threads):
            if i == thread:
                del self.threads[k]
                THREAD(fn)(arg)
                break
        return 0


class World:
    """The Q2 around the firmware, and the calls its fakes saw, in order (log)."""
    def __init__(self, fw):
        self.fw, self.log, self.errors = fw, [], []
        self.clock = Clock(self)
        self.card = Card(self)
        self.shell = Shell(self)
        self.net = Net(self)
        self.sockets = Sockets(self)
        self.ui = Ui(self, self.clock)
        self.playing = 1  # the local player: 1 stopped, 2 playing, 3 paused
        self.mock('mclGetPlayStatus', lambda *_: self.playing)
        self.mock('tk_str_start_with', lambda a, b, *_: bool(a and b) and C.string_at(a).startswith(C.string_at(b)))  # AWTK's

    def mock(self, name, fn):
        if name not in self.fw.stubs:  # nothing in this build calls it
            return
        def safe(*args):
            try:
                return fn(*args)
            except BaseException as e:  # a fake's own failure: kept for the test, as ctypes would drop it
                self.errors.append(e)
                return 0
        self.fw.mock(name, safe)

    def fn(self, name, restype, *argtypes):
        return self.fw.fn(name, restype, *argtypes)

    def calls(self, name):
        return [c[1] for c in self.fw.calls(name)]

    def byte(self, name, value):
        self.fw.var(name, C.c_ubyte).value = value


@pytest.fixture
def w(fw, mcl):
    world = World(fw)
    yield world
    if world.errors:
        raise world.errors[0]
    assert not world.ui.stale, f'text written to widgets already gone: {world.ui.stale}'


# System Update: stock's TF card update, and its online update (Shanling's firmware) hidden

class SystemUpdate:
    """Stock's System Update page as its builder leaves it, two rows of a button (named by its index) over
    its label, with ringnav_fwupdate run on it."""
    def __init__(self, w):
        self.w, ui = w, w.ui
        self.page = ui.new(0, 'window', 'systemset_fwupdate_page')
        view = ui.new(self.page, 'view', 'scroll_view_fwupdate')
        self.rows = [ui.new(view, 'row') for _ in range(2)]
        for i, row in enumerate(self.rows):
            ui.new(row, 'button', str(i))
        w.mock('stock_fwupdate_trampoline', lambda *_: 0)
        assert w.fn('ringnav_fwupdate', C.c_int, C.c_void_p, C.c_void_p)(self.page, None) == 0


def test_system_update_keeps_the_tf_card_update_and_hides_stocks_online_one(w):
    page = SystemUpdate(w)
    assert w.ui.get(page.rows[0]).visible and not w.ui.get(page.rows[1]).visible


# A desktop's firmware install over the Tether link (link_ui.c link_install)

LINK_STATE, LINK_UI = '/tmp/q2link.state', '/tmp/q2link.ui'


class Link:
    """q2link as demo runs it: forked by link_poll on a connected Wi-Fi and running, its state file what it says (open and read, as
    link_read reads it), demo's LINK_UI what demo answers; System Update's page opened by navigator_to, stock's TF
    card update a mock (ok: past its confirm and checks, it opens checkfw_dialog, which flashes)."""
    def __init__(self, w, top=None):
        self.w, self.fds, self.ok = w, {}, False
        w.byte('g_backlight_status', 1)
        w.mock('fw_fork', lambda *_: 4242)
        w.mock('fw_waitpid', lambda *_: 0)  # running
        w.mock('fw_open', self.open)
        w.mock('fw_read', self.read)
        w.mock('fw_close', lambda fd, *_: self.fds.pop(fd, None) and 0)
        w.mock('window_manager_is_animating', lambda *_: 0)
        w.mock('navigator_to', lambda name, *_: w.ui.new(0, 'window', s(name).rsplit('/', 1)[-1]) and 0)
        w.mock('dialog_quit', lambda win, *_: w.ui.destroy(win) or 0)
        w.mock('fwupdate_tf', self.tf)
        w.mock('navigator_window_is_exist', lambda name, *_: any(w.ui.get(p).name == s(name) for p in w.ui.windows()))
        self.home = w.ui.new(0, 'window', 'home_page')
        if top:
            w.ui.new(0, 'window', top)
        w.byte('g_wififlag', 1)
        w.mock('networkGetConnectStatus', lambda *_: 1)
        w.fn('link_poll', None)()
        assert w.fn('link_running', C.c_int)() == 1

    def open(self, path, flags, *_):
        if s(path) not in self.w.card.files:
            return -1
        fd = 40 + len(self.fds)
        self.fds[fd] = [self.w.card.files[s(path)], 0]
        return fd

    def read(self, fd, out, n, *_):
        data, at = self.fds[fd]
        piece = data[at:at + n]
        C.memmove(out, piece, len(piece))
        self.fds[fd][1] += len(piece)
        return len(piece)

    def tf(self, *_):
        self.w.log.append(('fwupdate_tf', self.w.ui.get(self.w.ui.top()).name))
        if self.ok:
            self.w.ui.new(0, 'window', 'checkfw_dialog')
        return 0

    def says(self, state):
        self.w.card.put(LINK_STATE, state.encode())

    def poll(self):
        self.w.clock.sleep(600)  # link_poll's LINK_POLL_MS apart
        self.w.fn('link_poll', None)()

    def declined(self):
        return dict(line.split('=', 1) for line in self.w.card.files[LINK_UI].decode().splitlines())['declined']

    def tfs(self):
        return [e for e in self.w.log if e[0] == 'fwupdate_tf']


def test_the_link_runs_while_wifi_is_connected_and_stops_once_it_is_gone(w):
    """link_keep: q2link forked on a connected Wi-Fi, SIGTERM (MIPS 15) LINK_DOWN_MS after the link went (not on a
    blip), reaped, and started again on the next connection."""
    killed, forks, status = [], [], [1]
    w.mock('fw_fork', lambda *_: forks.append(1) or 4242)
    w.mock('fw_waitpid', lambda *_: 0)
    w.mock('chapter_kill', lambda pid, sig, *_: killed.append((pid, sig)) or 0)
    w.mock('networkGetConnectStatus', lambda *_: status[0])
    w.byte('g_wififlag', 1)
    running = w.fn('link_running', C.c_int)

    def poll(ms=600):
        w.clock.sleep(ms)
        w.fn('link_poll', None)()

    poll()
    assert running() == 1 and len(forks) == 1
    status[0] = 0
    poll()
    status[0] = 1
    poll()  # back within LINK_DOWN_MS: kept
    status[0] = 0
    poll()
    poll(9000)
    assert killed == []
    poll(1500)
    assert killed == [(4242, 15)]
    w.mock('fw_waitpid', lambda *_: 4242)  # it ended
    poll()
    assert running() == 0
    w.mock('fw_waitpid', lambda *_: 0)
    status[0] = 1
    poll()
    assert running() == 1 and len(forks) == 2
    w.byte('g_wififlag', 0)  # the radio off: gone at once as far as the link goes
    poll()
    poll(10500)
    assert killed[-1] == (4242, 15)


def card(w):
    """link_card's title, line and whether the link runs, as Quick Settings' Q2-Tether card shows them."""
    title, line = C.create_string_buffer(48), C.create_string_buffer(96)
    on = w.fn('link_card', C.c_int, C.c_char_p, C.c_uint, C.c_char_p, C.c_uint)(title, 48, line, 96)
    return title.value.decode(), line.value.decode(), on


def test_quick_settings_card_says_what_the_link_does(w):
    """Ready with the desktop last heard from and when (kept over q2link's restart), syncing with its count and that
    desktop, pairing, not paired; offline once the radio is off."""
    link = Link(w)
    link.says('state=paired\npaired=1\nactive=0\n')
    link.poll()
    assert card(w) == ('Q2-Tether', 'Ready · waiting for your computer', 1)
    link.says('state=paired\npaired=1\nactive=1\npeer=MacBook Pro\ncontacts=3\n')
    link.poll()
    assert card(w) == ('Q2-Tether', 'Ready · MacBook Pro · just now', 1)
    w.clock.sleep(5 * 60000)
    assert card(w)[1] == 'Ready · MacBook Pro · 5 min ago'
    link.says('state=syncing\npaired=1\nactive=1\nitem=3\nof=12\npeer=MacBook Pro\ncontacts=9\n')
    link.poll()
    assert card(w) == ('Syncing · 3 of 12', 'From MacBook Pro', 1) and w.fn('link_sync_pct', C.c_int)() == 25
    link.says('state=waiting\npaired=0\nactive=1\ncode=123456\nclient=Studio\n')
    link.poll()
    assert card(w)[1] == 'Pairing with Studio'
    link.says('state=waiting\npaired=0\nactive=1\n')
    link.poll()
    assert card(w)[1] == 'Not paired · pair it in Q2-Tether'
    w.byte('g_wififlag', 0)
    assert card(w) == ('Q2-Tether', 'Offline · turn on Wi-Fi to sync', 1)


def test_a_desktop_s_install_opens_system_update_and_its_cancel_is_told_to_q2link(w):
    link = Link(w)
    link.says('state=paired\npaired=1\n')
    link.poll()
    assert link.declined() == '' and not link.tfs()
    link.says('state=paired\npaired=1\ninstall=1\n')
    link.poll()
    assert w.ui.get(w.ui.top()).name == 'fwupdate_page' and not link.tfs()
    link.poll()  # on System Update's page: stock's TF card update, its confirm modal; Cancel
    assert link.tfs() == [('fwupdate_tf', 'fwupdate_page')] and link.declined() == ''
    for _ in range(3): link.poll()
    assert link.declined() == ''  # its checkfw_dialog may come yet
    link.poll()  # none 2 s on: declined
    assert link.declined() == '1'
    link.poll()
    assert len(link.tfs()) == 1  # asked once
    link.says('state=paired\npaired=1\ninstall=2\n')  # asked again: the page is open already
    link.poll()
    assert len(link.tfs()) == 2 and len(w.ui.windows()) == 2  # Home and System Update
    for _ in range(4): link.poll()
    assert link.declined() == '2'


def test_a_desktop_s_install_ok_d_flashes_and_a_flash_that_gives_up_is_declined(w):
    link = Link(w)
    link.ok = True
    link.says('state=paired\npaired=1\ninstall=1\n')
    for _ in range(8): link.poll()
    assert len(link.tfs()) == 1 and link.declined() == ''  # checkfw_dialog up: flashing
    w.ui.destroy(w.ui.top())  # closed without the restart
    link.poll()
    assert link.declined() == '1'


def test_a_desktop_s_install_closes_quick_settings_first_and_waits_for_a_dialog(w):
    link = Link(w, top='statusbar_dialog')
    link.says('state=paired\npaired=1\ninstall=1\n')
    link.poll()
    assert w.calls('dialog_quit') and not w.calls('navigator_to')
    confirm = w.ui.new(0, 'window', 'confirminfo_dialog')  # a pairing's, say
    link.poll()
    assert not w.calls('navigator_to')
    w.ui.destroy(confirm)
    w.byte('g_backlight_status', 0)  # the screen off: not usable
    link.poll()
    assert not w.calls('navigator_to')
    w.byte('g_backlight_status', 1)
    link.poll()
    assert len(w.calls('navigator_to')) == 1
    w.ui.back()  # Return before stock's confirm came: declined, not opened again
    link.poll()
    assert link.declined() == '1' and not link.tfs()
    link.poll()
    assert len(w.calls('navigator_to')) == 1


class Low:
    """Strings where stock's 32-bit record layout holds them on this 64-bit host: below 4 GB (a field whose
    high half is the next field, left 0), or at a low half of 0 (a field whose low half is the one
    before's high half), its high half one of this file's (conftest.high_halves). Unmapped after the test."""
    HIGHS = high_halves(0x40)

    def __init__(self):
        self.maps = []
        libc.munmap.argtypes = [C.c_void_p, C.c_size_t]

    def map(self, at, data):
        got = libc.mmap(at, 0x1000, 3, 0x100022, -1, 0)  # MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE
        assert got == at, f'{at:#x} is taken'
        self.maps.append(at)
        C.memmove(at, data + b'\0', len(data) + 1)
        return at

    def below_4g(self, data):
        return self.map(0x5e000000 + len(self.maps) * 0x1000, data)

    def zero_low_half(self, data):
        return self.map(self.HIGHS[len(self.maps)] << 32, data)

    def close(self):
        for at in self.maps:
            libc.munmap(at, 0x1000)


@pytest.fixture
def low():
    strings = Low()
    yield strings
    strings.close()


# Online match: lyrics for the playing song, found, saved beside it and loaded; the cover search

class CJson:
    """demo's cJSON over json.loads: items laid out as the Q2's (valuestring at +16)."""
    def __init__(self, w):
        self.nodes, self.keep = {}, []
        w.mock('cJSON_Parse', self.parse)
        w.mock('cJSON_GetArraySize', lambda n, *_: len(self.nodes[n]))
        w.mock('cJSON_GetArrayItem', lambda n, i, *_: self.node(self.nodes[n][i]))
        w.mock('cJSON_GetObjectItem', self.member)

    def node(self, value):
        raw = C.create_string_buffer(32)
        if isinstance(value, str):
            text = C.create_string_buffer(value.encode())
            self.keep.append(text)
            C.c_void_p.from_buffer(raw, 16).value = C.addressof(text)
        self.keep.append(raw)
        self.nodes[C.addressof(raw)] = value
        return C.addressof(raw)

    def parse(self, text, *_):
        try:
            return self.node(json.loads(C.string_at(text)))
        except ValueError:
            return 0

    def member(self, n, key, *_):
        value, name = self.nodes.get(n), s(key)
        return self.node(value[name]) if isinstance(value, dict) and name in value else 0


def keywords(w, title, album, artist):
    """Stock's lyric and cover keywords (online_getkeyword_info): title at 0x200, album 0x400, artist 0x500."""
    def fill(key, *_):
        for at, value in ((0x200, title), (0x400, album), (0x500, artist)):
            C.memmove(key + at, value.encode() + b'\0', len(value.encode()) + 1)
    w.mock('online_getkeyword_info', fill)


SONG = '/mnt/mmc/Music/B/01 Song 2.flac'
LRC = '/mnt/mmc/Music/B/01 Song 2.lrc'
SHADOW = '/mnt/mmc/.downpic/01 Song 2.lrc'  # stock's Download Cover & Lyrics copy, which its loader tries first
LRCLIB = 'https://lrclib.net/api/search?track_name='
SYNCED = '[00:00.50] Mix Engineer : Someone\n[00:01.50] First line\n[00:02.00]\n[00:03.25] Second line\n'
STOCK_CP = 'cp -rf %s "/mnt/mmc/.downpic/%s"'


class Lyrics:
    """The playing song, on the card, and stock's lyric list (MCL_LYRICS: whole seconds and text) and
    loader, which opens the song's .lrc through LYRIC_OPEN, lists it as stock does, blank lines and all,
    and leaves ringnav_lyric the rest.

    The song's queue record holds REC_NAME, REC_PATH and REC_TYPE alone. Read 8 bytes wide on this host,
    REC_PATH runs into REC_TITLE, so REC_TITLE reads the path's high half as an address nothing maps.
    The paths here (lrc_song, ringnav_lyric_save, ringnav_lyric) read no other pointer in it. One that came
    to read REC_TITLE would crash the whole test/fw run rather than fail its test: it belongs with
    test/patch.py, as Download Album Lyrics does (docs/building.md, Limits)."""
    def __init__(self, w, mcl, low):
        self.w, self.lines, self.keep, self.stock = w, [], [], []
        w.card.put(SONG, b'fLaC', count=False)
        w.card.put(SHADOW, b'stale', count=False)
        record = C.create_string_buffer(0x60)
        self.keep.append(record)
        struct.pack_into('<I', record, O['REC_NAME'], low.below_4g(SONG.rsplit('/', 1)[1].encode()))
        struct.pack_into('<Q', record, O['REC_PATH'], low.zero_low_half(SONG.encode()))  # its high half in REC_TITLE
        struct.pack_into('<i', record, O['REC_TYPE'], 8)
        self.deques = Deques(w.fw)
        self.queue = self.deques.new([C.addressof(record)])
        w.fw.var('fw_ctx_mcl_pdeqplaylist', C.c_uint).value = self.queue
        mcl.type, mcl.pos = 1, 0  # a folder play, its first song
        self.cell = C.c_uint.from_address(O['MCL_LYRICS'])
        self.saved, self.cell.value = self.cell.value, 0x4ee0
        w.mock('fw_deque_clear', lambda q, *_: self.lines.clear() if q & 0xffffffff == 0x4ee0 else self.deques[q].clear())
        w.mock('fw__deque_push_back', self.push)
        w.mock('mclGetLyricSize', lambda *_: len(self.lines))
        w.mock('stock_lyric_trampoline', self.stock_load)
        CJson(w)
        keywords(w, 'Song 2', 'Album B', 'Artist B')

    def push(self, q, v, *_):
        if q & 0xffffffff == 0x4ee0:  # struct { int time; const char *text; }
            self.lines.append((C.c_int.from_address(v).value, s(C.c_void_p.from_address(v + 8).value)))
        else:
            self.deques[q].append(v)

    def stock_load(self, *_):
        f = self.w.fn('ringnav_lrc_open', C.c_void_p, C.c_char_p, C.c_char_p)(LRC.encode(), b'r')
        if not f:
            return 0
        self.lines[:] = [(int(m[1]) * 60 + int(m[2]), m[4]) for m in re.finditer(r'\[(\d+):(\d+)\.(\d+)\] ?(.*)', self.w.card.files[LRC].decode())]
        self.stock = list(self.lines)
        return 1

    def close(self):
        self.cell.value = self.saved


@pytest.fixture
def lyrics(w, mcl, low):
    playing = Lyrics(w, mcl, low)
    yield playing
    playing.close()


def published(w):
    """The lyrics page's next table: its lines' start, in ms."""
    t = w.fw.var('lyrics__ly', Ly).next.contents
    return [t.line[i].ms for i in range(t.n)]


def test_lyrics_for_the_playing_song_go_beside_it_and_load_to_the_millisecond(w, lyrics):
    w.net.route(LRCLIB, Reply(200, json.dumps([{'id': 1, 'syncedLyrics': None}, {'id': 2, 'syncedLyrics': SYNCED}]).encode()))
    # stock's lyric thread, Download Cover & Lyrics' search
    assert w.fn('ringnav_lyric_search', C.c_int, C.c_char_p, C.c_char_p)(b'Song 2 Artist B', b'/tmp/oslyric_0') == 1
    assert w.net.asked == [LRCLIB + 'Song%202&artist_name=Artist%20B']
    found = w.card.files['/tmp/oslyric_0']
    assert found == '﻿'.encode() + SYNCED.split('\n', 1)[1].encode()  # a BOM as Kugou's, its credits gone
    # the user takes them: stock's cp to .downpic becomes nothing, the lyrics go beside the song
    cmd = C.create_string_buffer(512)
    w.fn('ringnav_lyric_save', C.c_int, C.c_void_p, C.c_uint, C.c_char_p, C.c_char_p, C.c_char_p)(
        cmd, 512, STOCK_CP.encode(), b'/tmp/oslyric_0', b'01 Song 2.lrc')
    assert cmd.value == b':' and w.card.files[LRC] == found and SHADOW not in w.card.files
    assert LRC + '.part' not in w.card.files
    # stock reloads them: its list in whole seconds, blank line and all, until ringnav_lyric's replace it
    assert w.fn('ringnav_lyric', C.c_int)() == 1
    assert lyrics.stock == [(1, 'First line'), (2, ''), (3, 'Second line')]
    assert lyrics.lines == [(1, 'First line'), (3, 'Second line')] and published(w) == [1500, 3250]


def test_lyrics_on_a_full_card_leave_it_as_it_was_and_run_nothing(w, lyrics):
    w.net.route(LRCLIB, Reply(200, json.dumps([{'id': 2, 'syncedLyrics': SYNCED}]).encode()))
    w.fn('ringnav_lyric_search', C.c_int, C.c_char_p, C.c_char_p)(b'Song 2', b'/tmp/oslyric_0')
    w.card.room = 10  # full
    cmd = C.create_string_buffer(512)
    w.fn('ringnav_lyric_save', C.c_int, C.c_void_p, C.c_uint, C.c_char_p, C.c_char_p, C.c_char_p)(
        cmd, 512, STOCK_CP.encode(), b'/tmp/oslyric_0', b'01 Song 2.lrc')
    assert cmd.value == b':'  # never stock's command, which runs the name through the shell (GHSA-qp92-mq7c-6r64)
    assert LRC not in w.card.files and LRC + '.part' not in w.card.files and w.card.files[SHADOW] == b'stale'
    assert SHADOW + '.part' not in w.card.files


def test_lyrics_with_lrclib_unreachable_leave_nothing_to_take(w, lyrics):
    w.net.up = False
    assert w.fn('ringnav_lyric_search', C.c_int, C.c_char_p, C.c_char_p)(b'Song 2', b'/tmp/oslyric_0') == 1
    assert len(w.net.asked) == 1 and '/tmp/oslyric_0' not in w.card.files  # once: offline is not busy


MB_SEARCH = 'https://musicbrainz.org/ws/2/release/?fmt=json&limit=10&query=release%3A%22Album%20B%22%20AND%20artist%3A%22Artist%20B%22'
GROUP = 'abcdefgh-0000-0000-0000-00000000000%d'


def test_the_cover_search_offers_musicbrainz_and_itunes_first_then_stocks(w):
    CJson(w)
    keywords(w, 'Song 2', 'Album B', 'Artist B')
    covers = []
    w.mock('online_addcoverlist', lambda url, *_: covers.append(s(url)))
    w.mock('online_getsize_coverlist', lambda *_: len(covers))
    w.mock('stock_kugoucover_trampoline', lambda *_: w.log.append(('kugou', list(covers))))
    groups = [GROUP % 1, GROUP % 1, GROUP % 2]  # two releases of one group
    w.net.route(MB_SEARCH, Reply(200, json.dumps({'releases': [{'release-group': {'id': g}} for g in groups]}).encode()))
    w.net.route('https://coverartarchive.org/release-group/' + GROUP % 1, Reply(307, location='https://archive.org/download/mbid-1/front-500.jpg'))
    w.net.route('https://coverartarchive.org/release-group/' + GROUP % 2, Reply(404))
    w.net.route('https://itunes.apple.com/search', Reply(200, json.dumps({'results': [{'artworkUrl100': 'https://is1.mzstatic.com/a/100x100bb.jpg'}]}).encode()))
    w.fn('ringnav_cover_search', None, C.c_char_p)(b'Album B Artist B')
    ours = ['https://archive.org/download/mbid-1/front-500.jpg', 'https://is1.mzstatic.com/a/600x600bb.jpg']
    assert covers == ours and ('kugou', ours) in w.log  # stock's sources after ours
    assert [u for u in w.net.asked if 'coverartarchive' in u] == [f'https://coverartarchive.org/release-group/{g}/front-500' for g in (GROUP % 1, GROUP % 2)]


def test_the_cover_search_offline_asks_once_and_leaves_stocks_sources(w):
    CJson(w)
    keywords(w, 'Song 2', 'Album B', 'Artist B')
    w.net.up = False
    covers = []
    w.mock('online_addcoverlist', lambda url, *_: covers.append(s(url)))
    w.mock('stock_kugoucover_trampoline', lambda *_: w.log.append(('kugou',)))
    w.fn('ringnav_cover_search', None, C.c_char_p)(b'Album B Artist B')
    assert w.net.asked == [MB_SEARCH] and not covers and ('kugou',) in w.log
