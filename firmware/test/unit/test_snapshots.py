"""Snapshots of what the drawing code makes, so a change to any icon shows: each test compares a hash an image (or the
command that would draw it) has with snapshots.json. The other tests check an icon gets drawn, its size and its inks;
these pin its pixels, which is what kills mutmut's mutants in the drawing code.

Change an icon on purpose? Look at it on the emulator, then write the new hashes:
    UPDATE_SNAPSHOTS=1 python3 -m pytest test/unit/test_snapshots.py
art's hashes are of pure-Python rasterising: the same on the box and on CI (x86-64, glibc); another libm may round
a pixel differently."""
import hashlib
import json
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parents[2]/'tools'))
import art
import ipod
from test_art_flat import afresh, tether  # afresh: mutmut's stats pass draws again, so it ties art to these tests
from test_ipod import Magick

SNAPSHOTS = pathlib.Path(__file__).with_name('snapshots.json')
UPDATE = os.environ.get('UPDATE_SNAPSHOTS') == '1' and 'MUTANT_UNDER_TEST' not in os.environ


def sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else json.dumps(data).encode()).hexdigest()[:16]


def matches(kind, got):
    """got ({name: hash}) is snapshots.json's kind; with UPDATE_SNAPSHOTS=1 it becomes it."""
    saved = json.loads(SNAPSHOTS.read_text()) if SNAPSHOTS.exists() else {}
    if UPDATE:
        SNAPSHOTS.write_text(json.dumps({**saved, kind: got}, indent=1, sort_keys=True) + '\n')
        return
    want = saved.get(kind, {})
    changed = sorted(n for n in want.keys() | got.keys() if want.get(n) != got.get(n))
    assert not changed, f'{kind} changed: {", ".join(changed)} (UPDATE_SNAPSHOTS=1 if on purpose, see the docstring)'


def test_tethers_images():
    matches('art.images', {name: sha(data) for name, data in tether().items()})


def test_pane_glyphs():
    """Drawn once as art loads (the note's flat glyph), so its mutants need a call of their own."""
    matches('art.pane_glyph', {name: sha(art.pane_glyph(name, 28)) for name in art.PANE_ICONS})


def commands(monkeypatch, draw, names, audit=None):
    """{name: hash of the ImageMagick calls draw(name, data) makes}, each name's stock data audited if audit is."""
    got = {}
    for name in names:
        data = b'stock ' + name.encode()
        if audit is not None:
            monkeypatch.setitem(audit, name, ipod.sha(data))
        m = Magick()
        monkeypatch.setattr(ipod, 'imagemagick', m)
        draw(name, data)
        got[name] = sha([[list(args), sha(d)] for args, d in m.calls])
    return got


def test_status_icons(monkeypatch):
    matches('ipod.status_icon', commands(monkeypatch, ipod.status_icon, list(ipod.STATUS_ICONS), ipod.STATUS_ICONS))


def test_quiet_icons(monkeypatch):
    matches('ipod.quiet_icon', commands(monkeypatch, ipod.quiet_icon, list(ipod.QUIET_ICONS), ipod.QUIET_ICONS))


def test_settings_tiles(monkeypatch):
    matches('ipod.settings_tile', commands(monkeypatch, ipod.settings_tile, list(ipod.SETTINGS_ICONS)))


def test_art_placeholders(monkeypatch):
    matches('ipod.sized_art', commands(monkeypatch, lambda name, data: ipod.sized_art(data, ipod.ART_PLACEHOLDERS[name]),
                                       list(ipod.ART_PLACEHOLDERS)))

