#!/usr/bin/env python3
"""A Tether link client (companion/docs/protocol.md), for trying a Q2's or the emulator's link by hand and for
test/link.py. It signs every request as the protocol says and keeps its pairing in a state file.

    test/link_client.py [--host HOST[:PORT]] [--state FILE] COMMAND ...
      discover                    the UDP broadcast, and the answers
      hello | status | manifest   GET those calls
      pair [NAME]                 pair/start, then asks for the code the Q2 shows
      forget                      DELETE /v1/pair
      upload FILE PATH [KIND]     the whole upload, 8 MB a request (KIND: music, podcast, playlist; firmware
                                  with PATH update.tar)
      firmware | install TAR      GET /v1/firmware; POST /v1/firmware/install for that update.tar's hash
      delete PATH                 DELETE /v1/files
      commit [+ADDED|-REMOVED ...]
      journal [AFTER] | ack UPTO
      raw METHOD TARGET [JSON]    any signed call

The emulator's link is at 127.0.0.1:7474 on the Mac (docs/internals.md#tether-link)."""
import argparse
import hashlib
import hmac
import http.client
import json
import os
import pathlib
import socket
import sys
import time
import urllib.parse
import uuid

CHUNK = 8 << 20


def sign(token, method, target, seq, body=b''):
    """X-Tether-Sig: HMAC-SHA256 keyed with the token's 64 hex characters as text."""
    message = f'{method}\n{target}\n{seq}\n{hashlib.sha256(body).hexdigest()}'.encode()
    return hmac.new(token.encode(), message, hashlib.sha256).hexdigest()


class Link:
    """One desktop's connection to one Q2: client_id, token and seq as pairing and each call leave them."""

    def __init__(self, host='127.0.0.1', port=7474, client_id=None, token=None, seq=0, timeout=30, save=None):
        self.host, self.port, self.timeout = host, port, timeout
        self.client_id, self.token, self.seq, self.save = client_id or str(uuid.uuid4()), token, seq, save
        self.conn = None

    def _connection(self):
        if self.conn is None:
            self.conn = http.client.HTTPConnection(self.host, self.port, timeout=self.timeout)
        return self.conn

    def close(self):
        if self.conn: self.conn.close()
        self.conn = None

    def request(self, method, target, body=b'', signed=True, headers=None):
        """(status, headers, body bytes); the next seq is taken for a signed call."""
        if isinstance(body, (dict, list)): body = json.dumps(body).encode()
        h = {'Content-Type': 'application/json', **(headers or {})}
        if signed and self.token:
            self.seq += 1
            h.update({'X-Tether-Client': self.client_id, 'X-Tether-Seq': str(self.seq),
                      'X-Tether-Sig': sign(self.token, method, target, self.seq, body)})
            if self.save: self.save(self)
        for attempt in range(2):  # a kept-alive connection the Q2 closed is opened again
            try:
                c = self._connection()
                c.request(method, target, body=body, headers=h)
                r = c.getresponse()
                data = r.read()
                if r.getheader('Connection', '').lower() == 'close': self.close()
                return r.status, dict(r.getheaders()), data
            except (http.client.RemoteDisconnected, ConnectionResetError, BrokenPipeError):
                self.close()
                if attempt: raise
        raise AssertionError('unreachable')

    def call(self, method, target, body=b'', **kw):
        """(status, the JSON answer or None)"""
        status, _, data = self.request(method, target, body, **kw)
        return status, json.loads(data) if data.strip() else None

    def pair_start(self, name):
        return self.call('POST', '/v1/pair/start', {'client_id': self.client_id, 'client_name': name}, signed=False)

    def pair_finish(self, pairing, code):
        status, answer = self.call('POST', '/v1/pair/finish',
                                   {'pairing': pairing, 'client_id': self.client_id, 'code': code}, signed=False)
        if status == 200: self.token, self.seq = answer['token'], 0
        if status == 200 and self.save: self.save(self)
        return status, answer

    def upload(self, data, path, kind='music', chunk=CHUNK, progress=None):
        """The whole upload (resuming a part the Q2 has): the last answer."""
        sha = hashlib.sha256(data).hexdigest()
        start = {'path': path, 'size': len(data), 'sha256': sha, 'kind': kind, **({'progress': progress} if progress else {})}
        status, answer = self.call('POST', '/v1/uploads', start)
        if status != 200: return status, answer
        offset = answer['offset']
        if offset == len(data):
            return self.call('PUT', f'/v1/uploads/{sha}', b'', headers={'Content-Range': f'bytes */{len(data)}'})
        while True:
            part = data[offset:offset + chunk]
            status, answer = self.call('PUT', f'/v1/uploads/{sha}', part,
                                       headers={'Content-Range': f'bytes {offset}-{offset + len(part) - 1}/{len(data)}'})
            if status != 200: return status, answer
            offset = answer['offset']

    def delete(self, path):
        return self.call('DELETE', '/v1/files?path=' + urllib.parse.quote(path, safe=''))


def discover(port=7475, timeout=2):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    s.settimeout(timeout)
    s.sendto(b'TETHER?1', ('255.255.255.255', port))
    found = []
    try:
        while True:
            data, sender = s.recvfrom(512)
            found.append((sender[0], json.loads(data)))
    except socket.timeout:
        return found


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--host', default='127.0.0.1:7474')
    p.add_argument('--state', default=str(pathlib.Path.home()/'.tether-link.json'))
    p.add_argument('command')
    p.add_argument('args', nargs='*')
    a = p.parse_args(argv)
    if a.command == 'discover':
        for ip, answer in discover(): print(ip, json.dumps(answer))
        return 0
    host, _, port = a.host.partition(':')
    state = pathlib.Path(a.state)
    known = json.loads(state.read_text()) if state.exists() else {}
    def save(link):
        state.write_text(json.dumps({'client_id': link.client_id, 'token': link.token, 'seq': link.seq}))
        os.chmod(state, 0o600)
    link = Link(host, int(port or 7474), known.get('client_id'), known.get('token'), known.get('seq', 0), save=save)
    c, args = a.command, a.args
    if c == 'pair':
        status, answer = link.pair_start(args[0] if args else socket.gethostname())
        print(status, answer)
        if status != 200: return 1
        result = link.pair_finish(answer['pairing'], input('The code on the Q2: ').replace(' ', ''))
    elif c in ('hello', 'status', 'manifest'):
        result = link.call('GET', f'/v1/{c}', signed=c != 'hello' or bool(link.token))
    elif c == 'forget': result = link.call('DELETE', '/v1/pair')
    elif c == 'upload':
        t = time.time()
        result = link.upload(pathlib.Path(args[0]).read_bytes(), args[1], *(args[2:3] or ['music']))
        print(f'{time.time() - t:.1f} s', file=sys.stderr)
    elif c == 'delete': result = link.delete(args[0])
    elif c == 'commit':
        result = link.call('POST', '/v1/commit', {'added': [x[1:] for x in args if x[0] == '+'],
                                                  'removed': [x[1:] for x in args if x[0] == '-']})
    elif c == 'firmware': result = link.call('GET', '/v1/firmware')
    elif c == 'install':
        result = link.call('POST', '/v1/firmware/install', {'sha256': hashlib.sha256(pathlib.Path(args[0]).read_bytes()).hexdigest()})
    elif c == 'journal': result = link.call('GET', '/v1/journal' + (f'?after={args[0]}' if args else ''))
    elif c == 'ack': result = link.call('POST', '/v1/journal/ack', {'upto': int(args[0])})
    elif c == 'raw': result = link.call(args[0], args[1], json.loads(args[2]) if len(args) > 2 else b'')
    else:
        p.error(f'unknown command {c}')
    print(result[0], json.dumps(result[1], indent=1, ensure_ascii=False))
    return 0 if result[0] < 400 else 1


if __name__ == '__main__':
    sys.exit(main())
