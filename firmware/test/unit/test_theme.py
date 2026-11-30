"""tools/theme.py: the Q2 theme XML reader, the schema and the generated theme table of Tether, the one theme."""
import dataclasses
import math
import re
import xml.etree.ElementTree as ET

import pytest

import ipod
import theme
from ipod import Geometry, O, SET0
from theme import ThemeError

THEMES = theme.ROOT/'assets/themes'
TETHER_XML = (THEMES/'tether/theme.xml').read_text()
TETHER_SET = theme.geometry(theme.builtin())  # Tether's set: its theme.xml
ROOT_LINE = theme.load(THEMES/'tether/theme.xml').line


def error(f, *args):
    with pytest.raises(ThemeError) as e:
        f(*args)
    return str(e.value)


def message(f, *args):
    """error() without its file:line: prefix."""
    return re.sub(r'^[^:]+:\d+: ', '', error(f, *args))


VALID = ['<!-- c -->\n<theme format="1">\n\t<view name="a&amp;&lt;&gt;&quot;"/>\r\n</theme>\n',
         '<theme format="1" id="t">\n<view name="list"><element name="row"/></view>\n</theme>']


def test_tokenize():
    assert theme.tokenize(VALID[0], 't.xml') == [('open', 'theme', {'format': '1'}, 2),
                                                 ('empty', 'view', {'name': 'a&<>"'}, 3),
                                                 ('close', 'theme', {}, 4)]
    assert theme.tokenize('<a b="&amp;lt;"/>', 't.xml') == [('empty', 'a', {'b': '&lt;'}, 1)]


@pytest.mark.parametrize('text, message', [
    ('<a/>x', 't.xml:1: text between tags'),
    ('<a/>\n\xa0', 't.xml:2: text between tags'),
    ('\nx', 't.xml:2: text between tags'),
    ('<![CDATA[x]]>', 't.xml:1: malformed tag'),
    ('<!DOCTYPE a>', 't.xml:1: malformed tag'),
    ('<?xml version="1.0"?>', 't.xml:1: malformed tag'),
    ("<a b='1'/>", 't.xml:1: malformed tag'),
    ('<a B="1"/>', 't.xml:1: malformed tag'),
    ('<a x:y="1"/>', 't.xml:1: malformed tag'),
    ('<a b="<"/>', 't.xml:1: malformed tag'),
    ('</a b="1">', 't.xml:1: malformed tag'),
    ('</a/>', 't.xml:1: malformed tag'),
    ('<a\n b="1" b="2"/>', 't.xml:1: duplicate attribute b'),
    ('<a b="&apos;"/>', 't.xml:1: unknown entity'),
    ('<a b="&"/>', 't.xml:1: unknown entity'),
    ('<a/>\n<!-- x', 't.xml:2: unclosed comment'),
    ('<a b="x\ty"/>', 't.xml:1: malformed tag'),
    ('<a b="x\ny"/>', 't.xml:1: malformed tag'),
    ('<a b="x\x01y"/>', 't.xml:1: malformed tag'),
    ('<!-- a -- b -->', 't.xml:1: unclosed comment'),
])
def test_tokenize_rejects(text, message):
    assert error(theme.tokenize, text, 't.xml') == message


def test_parse():
    root = theme.parse(VALID[1], 't.xml')
    assert (root.tag, root.attrs, root.line, root.file) == ('theme', {'format': '1', 'id': 't'}, 1, 't.xml')
    view, = root.children
    assert (view.tag, view.attrs, view.line) == ('view', {'name': 'list'}, 2)
    assert [(c.tag, c.attrs, c.children, c.line) for c in view.children] == [('element', {'name': 'row'}, [], 2)]


def test_tokenizer_matches_etree():
    """The format is an XML subset: every accepted document reads the same through xml.etree."""
    def mine(n): return (n.tag, n.attrs, [mine(c) for c in n.children])
    def etree(e): return (e.tag, e.attrib, [etree(c) for c in e])
    assert sorted(p.parent.name for p in THEMES.glob('*/theme.xml')) == ['tether']  # the one theme
    for text in VALID + [TETHER_XML]:
        assert mine(theme.parse(text, 't.xml')) == etree(ET.fromstring(text))


@pytest.mark.parametrize('text, message', [
    ('', 't.xml:1: root must be <theme format="1">'),
    ('<view/>', 't.xml:1: root must be <theme format="1">'),
    ('<theme format="2"/>', 't.xml:1: root must be <theme format="1">'),
    ('<theme format="1"/>\n<theme format="1"/>', 't.xml:2: more than one root element'),
    ('<theme format="1">\n</view>', 't.xml:2: mismatched </view>'),
    ('</theme>', 't.xml:1: mismatched </theme>'),
    ('<theme format="1">\n<view>', 't.xml:2: unclosed <view>'),
    ('<theme format="1">\n<view>\n<element>', 't.xml:3: unclosed <element>'),
    ('<theme format="1">x', 't.xml:1: text between tags'),
])
def test_parse_rejects(text, message):
    assert error(theme.parse, text, 't.xml') == message


def test_load(tmp_path):
    path = tmp_path/'t'/'theme.xml'
    path.parent.mkdir()
    path.write_bytes('<theme format="1" name="Ünï"/>'.encode())
    assert theme.load(path).attrs == {'format': '1', 'name': 'Ünï'}
    assert theme.load(path).file == 't/theme.xml'
    path.write_bytes(b'<theme format="1"/>' + b' ' * (32768 - 19))
    assert theme.load(path).tag == 'theme'
    path.write_bytes(b'<theme format="1"/>' + b' ' * (32769 - 19))
    assert error(theme.load, path) == 't/theme.xml:1: larger than 32 KB'
    path.write_bytes(b'<theme format="1" name="\xff"/>')
    assert error(theme.load, path) == 't/theme.xml:1: not UTF-8'


def resolved(body='', attrs='id="t" name="T"'):
    """Tether's theme.xml as t.xml, its id and name attrs, body after its own children."""
    text = TETHER_XML.replace('<theme format="1" id="tether" name="Tether">', f'<theme format="1" {attrs}>', 1)
    return theme.resolve(theme.parse(text.replace('</theme>', body + '</theme>'), 't.xml'))


def bare(body='', attrs='id="t" name="T"', scheme='<colorScheme accent="graphite"/>'):
    """A theme of body alone (and a colorScheme), on line 1."""
    return theme.resolve(theme.parse(f'<theme format="1" {attrs}>{scheme}{body}</theme>', 't.xml'))


def tether():
    return theme.builtin()


# Tether's values beside SCHEMA's defaults: its theme.xml's, then offsets.inc's (ROLE_MACROS)
TETHER = {
    'art_x': 20, 'art_text_x': 72, 'art_text_end': 332, 'row_text_end': 332, 'font_px[ROLE_TALL]': 16, 'caps_home': 1,
    'home_top': 8, 'home_full_row': 375, 'home_text_x': 39, 'home_label_end[0]': 8, 'home_label_end[1]': 33,
    'home_pane': ((0, 0x161618), (100, 0x161618)), 'pane_icon_x': 43, 'pane_icon_y': 67, 'pane_note_x': 40, 'pane_note_y': 57,
    'pane_count_y': 185, 'pane_count_w': 182, 'pane_count_px': 17, 'set_top': 14, 'np_bar': 4, 'np_scrub': 8, 'np_format': 1,
    'toast_y': 4, 'toast_px': 13, 'hold_sheet': 1, 'np_ground': 1, 'batt_lead': 1, 'pane_card': 1, 'home_shortcut_up': 1,
    'home_no_folder': 1, 'sel_inset_y': 2, 'sel_radius': 16, 'chevron_flat': 1, 'lib_tiles': 1, 'art_every': 1, 'album_head': 1,
    'np_column': 1, 'pod_pages': 1, 'toast_w': 236, 'pane_glass': 1, 'home_glass': 1, 'sel_inset_x': 10, 'chin_top': 288,
    'toast_pill': 24, 'batt_px': 12, 'head_pill': 6, 'font_px[ROLE_TITLE]': 16, 'font_px[ROLE_META]': 13,
    'sb_w': 3, 'sb_right': 6, 'sb_top': 62, 'sb_bottom': 236, 'sb_min': 18, 'sb_thumb': 0x6e6e73,
    'fill': 0x26262a, 'chevron': 0x777777, 'muted': 0x8c8c8c,
    'cf.top': 13, 'cf.x1': 128, 'cf.xs': 35, 'cf.z1': 77, 'cf.zs': 0, 'cf.eye': 256, 'cf.bright1': 192, 'cf.bright2': 128,
    'cf.reflect': 46, 'cf.reflect_top': 90, 'cf.stride': 110, 'cf.radius': 12, 'cf.tilt': 90, 'cf.horizon': 64, 'cf.third': 1,
    'cf.swing': 2, 'cf.view_h': 220, 'cf.name_px': 24, 'cf.artist_px': 20, 'cf.text_y': 212, 'cf.artist_y': 32,
    'geom_set': 'tether', 'motion.page.ms': 120, 'motion.page.easing': 5, 'motion.swap.ms': 120, 'motion.swap.easing': 8,
    'motion.step.ms': 200, 'motion.step.easing': 8, 'motion.step_fast.ms': 120, 'motion.step_fast.easing': 8,
    'motion.coverflow_step.ms': 200, 'motion.coverflow_step.easing': 8, 'motion.coverflow_step_fast.ms': 120,
    'motion.coverflow_step_fast.easing': 8, 'recall_ms': 300, 'bump_px': 6,
    'id': 'tether', 'name': 'Tether', 'line': ROOT_LINE, 'accent': 5}
# coverflow.shelf's thumb and arch, Tether's numbers (docs/internals.md#coverflow-thumb)
TETHER_THUMB = dict(thumb=1, ticks_turn=36, ticks_album=7, fast_at=23, fast_full=90, top_speed=20, track=30, snap=25, spin=130, far_left=250,
                    detent=80, hold_ms=5000, stop_ms=60, stop_left=60, rate_up=120, rate_down=50, back=50, dead=1, contact_ms=40, aim_snap=30,
                    lead_from=25, lead_full=100, lead_ms=45, row_shift=20, row_from=100, row_full=300, row_shrink=8, row_flat=200, row_out=33,
                    row_edge=160, row_width=40, row_key=72, jump_ms=700, jump_ticks=5, jump_at=32, jump_pace=140,
                    big_jump_at=75, big_jump_ms=240, enter_albums=8, slide_ms=160, fold_near=50,
                    arch_at=8, arch_full=16, arch_span=500, arch_in=100, arch_out=62, arch_tau=56)


def test_accent_names():
    assert theme.ACCENT_NAMES == ['graphite', 'crimson', 'tidal', 'champagne', 'cobalt', 'tangerine', 'plum', 'ivory', 'green']
    assert theme.ACCENT_NAMES[theme.O['CRIMSON']] == 'crimson'
    assert theme.ACCENT_NAMES[tether()['accent']] == 'tangerine'


def test_frozen_table():
    """Tether: its theme.xml's and offsets.inc's numbers, every other key its SCHEMA default."""
    t = tether()
    assert set(t) == {*theme.FIELDS, 'id', 'name', 'line', 'geoms', 'accent'}
    defaults = {k.field: k.default for k in theme.SCHEMA.values()}
    expected = {**defaults, **{f'cf.{a}': v for a, v in TETHER_THUMB.items()}, **TETHER}
    assert {k: v for k, v in t.items() if k != 'geoms'} == expected
    assert t['geoms'] == {'tether': TETHER_SET} and theme.builtin(THEMES/'tether/theme.xml') == t


def test_role_macros_are_offsets_inc():
    t = tether()
    for field, expr in theme.ROLE_MACROS.items():
        assert t[field] == eval(expr, {'__builtins__': {}}, O), field
    assert (t['home_top'], t['np_bar'], t['chevron'], t['cf.view_h']) == (O['HOME_TOP'], O['NP_BAR_MINIMAL'], O['MINIMAL_CHEVRON'], O['CF_VIEW_H'])


def test_resolve_takes_a_body():
    assert resolved('<view name="list"><element name="selection" radius="12"/></view>')['sel_radius'] == 12  # the later wins
    assert resolved('', 'id="t" name="T"')['id'] == 't'
    assert bare('<view name="playing"><element name="count" format="1"/></view>')['np_format'] == 1
    assert bare(scheme='<colorScheme accent="cobalt" fill="#AbCdEf"/>')['fill'] == 0xabcdef
    assert bare(scheme='<colorScheme accent="cobalt"/>')['accent'] == 4


@pytest.mark.parametrize('body, attrs, scheme, message', [
    ('<font name="x"/>', None, None, 'unknown element <font>'),
    ('<view name="list"><element name="selection" radius="1"><element name="x"/></element></view>', None, None, 'unknown element <element>'),
    ('<view name="modal"/>', None, None, 'unknown view modal'),
    ('<view name="list" layout="x"/>', None, None, 'unknown key view.layout'),
    ('<view name="list"><element name="tile"/></view>', None, None, 'unknown element list.tile'),
    ('<view name="list"><element name="row" grey="1"/></view>', None, None, 'unknown key list.row.grey'),
    ('', None, '<colorScheme accent="blue"/>', 'unknown accent blue'),
    ('', None, '<colorScheme/>', 'unknown accent '),
    ('', None, '<colorScheme accent="cobalt" tint="#010101"/>', 'unknown key scheme.tint'),
    ('<colorScheme accent="green"/>', None, None, 'one colorScheme'),
    ('', None, '', 'no colorScheme: its accent'),
    ('<view name="home"><element name="rows" caps="2"/></view>', None, None, 'home.rows.caps: expected 0 or 1'),
    ('<view name="list"><element name="selection" radius="x"/></view>', None, None, 'list.selection.radius: expected an integer'),
    ('<view name="list"><element name="selection" radius="41"/></view>', None, None, 'list.selection.radius: 41 outside 0..40'),
    ('<view name="list"><element name="selection" radius="-1"/></view>', None, None, 'list.selection.radius: -1 outside 0..40'),
    ('', None, '<colorScheme accent="cobalt" fill="eeeeec"/>', 'scheme.fill: expected #rrggbb'),
    ('', None, '<colorScheme accent="cobalt" fill="#112233fe"/>', 'scheme.fill: expected #rrggbb'),
    ('', None, '<colorScheme accent="cobalt" fill="#000000"/>', 'scheme.fill: #000000 reads as unset; use #010101'),
    ('', None, '<colorScheme accent="cobalt" chevron="#eeeeec"/>', 'scheme.chevron comes from stock/demo/offsets.inc'),
    ('<view name="list"><element name="scrollbar" thumb="#000000"/></view>', None, None, 'list.scrollbar.thumb: #000000 reads as unset; use #010101'),
    ('<view name="home"><element name="rows" top="8"/></view>', None, None, 'home.rows.top comes from stock/demo/offsets.inc'),
    ('', 'id="T" name="T"', None, 'id: expected [a-z][a-z0-9_-]*'),
    ('', 'name="T"', None, 'id: expected [a-z][a-z0-9_-]*'),
    ('', 'id="t" name=""', None, 'name: expected 1..48 bytes, no control characters'),
    ('', 'id="t"', None, 'name: expected 1..48 bytes, no control characters'),
    ('', 'id="t" name="T" index="2"', None, 'unknown key theme.index'),
    ('', 'id="t" name="T" extends="tether"', None, 'unknown key theme.extends'),
    ('<view/>', None, None, 'unknown view '),
    ('<view name="list"><element/></view>', None, None, 'unknown element list.'),
    ('<option setting="accent"/>', None, None, 'unknown element <option>'),
    ('<colorSchemes accents="cobalt"/>', None, None, 'unknown element <colorSchemes>'),
])
def test_resolve_rejects(body, attrs, scheme, message):
    kw = {'attrs': attrs} if attrs else {}
    if scheme is not None:
        kw['scheme'] = scheme
    assert error(lambda: bare(body, **kw)) == f't.xml:1: {message}'


@pytest.mark.parametrize('name', ['A\x7fB', 'A\x85B', 'x' * 49, 'é' * 25])
def test_resolve_rejects_a_bad_name(name):
    assert error(resolved, '', f'id="t" name="{name}"') == f't.xml:{ROOT_LINE}: name: expected 1..48 bytes, no control characters'


def test_resolve_takes_a_long_name():
    assert resolved('', f'id="t" name="{"é" * 24}"')['name'] == 'é' * 24


def test_resolve_checks_role_macros(monkeypatch):
    monkeypatch.setitem(theme.ROLE_MACROS, 'np_bar', '400')
    assert error(theme.builtin) == f'tether/theme.xml:{ROOT_LINE}: playing.scrubber.height: 400 outside 0..375'
    monkeypatch.setitem(theme.ROLE_MACROS, 'np_bar', 'abs(4)')
    with pytest.raises(NameError):  # offsets.inc names only, no builtins
        theme.builtin()


def test_builtin_wants_its_folder_name(tmp_path):
    path = tmp_path/'b'/'theme.xml'
    path.parent.mkdir()
    path.write_text(TETHER_XML)
    assert error(theme.builtin, path) == f'b/theme.xml:{ROOT_LINE}: id tether is not its folder name'
    path.write_text(TETHER_XML.replace('id="tether"', 'id="b"'))
    assert theme.builtin(path)['id'] == 'b'


def test_key():
    assert theme.key('a.b.c', 'f', 'bool') == theme.Key('a.b.c', 'f', 'bool', 0, 1, 0, 'live')
    assert theme.key('a.b.c', 'f', 'color').hi == 0xffffff
    assert theme.key('a.b.c', 'f', 'int', 255).hi == 255


def test_view_attr():
    assert theme.view_attr('list.selection.radius') and theme.view_attr('home.rows.top')
    assert not theme.view_attr('playing.layout') and not theme.view_attr('scheme.fill')
    assert 'list.selection' in theme.ELEMENTS and theme.VIEWS == {'list', 'home', 'playing', 'settings', 'dialog', 'bar', 'coverflow',
                                                                  'page', 'motion'}


def test_validate_accepts_tether():
    assert theme.validate(tether(), 't.xml') is None


# Each coverflow.* key at its low end, but the eye, which must clear a side cover's near edge, and those offsets.inc
# gives: a theme with nothing else states them all.
CF_LO = '<view name="coverflow">' + ''.join(
    f'<element name="{e}" ' + ' '.join(f'{k.path.rpartition(".")[2]}="{41 if k.path.endswith(".eye") else k.lo}"' for k in theme.SCHEMA.values()
                                       if k.path.startswith(f'coverflow.{e}.') and k.field not in theme.ROLE_MACROS) + '/>'
    for e in ('shelf', 'caption')) + '</view>'


def test_validate_rejects_unset_coverflow():
    """A theme with no coverflow.* has 0 for keys whose range starts at 1 (the eye divides)."""
    assert error(theme.validate, bare(), 't.xml') == 't.xml:1: coverflow.shelf.eye: 0 outside 1..2046'
    assert theme.validate(bare(CF_LO), 't.xml') is None


def test_the_flat_now_playing_and_its_column_come_together():
    t = tether()
    assert t['np_column'] == 1 and TETHER_SET.np_flat == 1
    with pytest.raises(ThemeError, match="np_flat needs playing.column.flat"):
        theme.validate({**t, 'np_column': 0}, 't.xml')
    with pytest.raises(ThemeError, match="np_flat needs playing.column.flat"):
        theme.validate({**t, 'geom_set': 'ipod'}, 't.xml')


def test_a_toast_width_leaves_its_lines_room():
    assert message(theme.validate, resolved('<view name="dialog"><element name="toast" w="28"/></view>'), 't.xml') == \
        'dialog.toast.w: 28 leaves its lines no room'
    theme.validate(resolved('<view name="dialog"><element name="toast" w="29"/></view>'), 't.xml')
    theme.validate(resolved('<view name="dialog"><element name="toast" w="0"/></view>'), 't.xml')


def test_the_glass_pane_is_the_card_s_shape():
    assert message(theme.validate, resolved('<view name="home"><element name="pane" card="0"/></view>'), 't.xml') == \
        'home.pane.glass needs home.pane.card'
    theme.validate(resolved('<view name="home"><element name="pane" glass="0" card="0"/></view>'), 't.xml')


@pytest.mark.parametrize('ends, message', [('top="58" bottom="261"', 'list.scrollbar: top 58 is under the glass (inset 4 > right 2 + 1)'),
                                           ('top="59" bottom="263"', 'list.scrollbar: bottom 263 is under the glass (inset 4 > right 2 + 1)')])
def test_scrollbar_clears_the_glass(ends, message):
    t = resolved(f'<view name="list"><element name="scrollbar" w="4" right="2" {ends}/></view>')
    assert error(theme.validate, t, 't.xml') == f't.xml:{ROOT_LINE}: {message}'


@pytest.mark.parametrize('attrs, want', [('top="100" bottom="100"', 'list.scrollbar: top 100 is not above bottom 100'),
                                            ('top="200" bottom="100"', 'list.scrollbar: top 200 is not above bottom 100'),
                                            ('min="0"', 'list.scrollbar: no min')])
def test_scrollbar_rejects(attrs, want):
    t = resolved(f'<view name="list"><element name="scrollbar" {attrs}/></view>')
    assert error(theme.validate, t, 't.xml') == f't.xml:{ROOT_LINE}: {want}'


def test_scrollbar_needs_a_thumb_colour():
    assert message(theme.validate, {**tether(), 'sb_thumb': 0}, 't.xml') == 'list.scrollbar: no thumb colour'


def test_scrollbar_at_the_glass_or_absent_passes():
    theme.validate(resolved('<view name="list"><element name="scrollbar" w="4" right="2" top="59" bottom="261"/></view>'), 't.xml')
    theme.validate(resolved('<view name="list"><element name="scrollbar" w="0" right="2" top="0" bottom="320" min="0"/></view>'), 't.xml')


@pytest.mark.parametrize('field,value', [('eye', 2047), ('eye', 0), ('xs', 800), ('zs', 800), ('x1', 1024), ('reflect', 0),
    ('bright2', 0), ('text_y', 209), ('name_px', 33), ('artist_px', 29), ('radius', 84), ('stride', 0),
    ('tilt', 29), ('tilt', 91), ('horizon', 0), ('horizon', 100), ('third', 2), ('swing', 3), ('lift', 41), ('eye_turn', 401), ('view_h', 209), ('view_h', 295),
    ('thumb', 2), ('detent', 101), ('hold_ms', 30001), ('dead', 21), ('row_width', 101), ('art_persp', 101),
    ('jump_ms', 5001), ('jump_ticks', 201), ('jump_at', 1001), ('jump_pace', 2001), ('big_jump_at', 1001), ('big_jump_ms', 5001),
    ('enter_albums', 13), ('slide_ms', 1001), ('fold_near', 51)])
def test_coverflow_range_rejects(monkeypatch, field, value):
    if f'cf.{field}' not in theme.CF_ROLES:  # Tether's theme.xml states the thumb and where the covers stand, not offsets.inc
        with pytest.raises(ThemeError, match=rf'coverflow\.shelf\.{field}: {value} outside'):
            resolved(f'<view name="coverflow"><element name="shelf" {field}="{value}"/></view>')
        return
    monkeypatch.setitem(theme.ROLE_MACROS, f'cf.{field}', str(value))
    with pytest.raises(ThemeError, match=rf'coverflow\.\w+\.{field}: {value} outside'):
        theme.builtin()


def test_validate_checks_every_value():
    """A value that never went through value() (a default, a ROLE_MACROS one) is checked too."""
    assert message(theme.validate, {**tether(), 'cf.art_persp': 101}, 't.xml') == 'coverflow.shelf.art_persp: 101 outside 0..100'


@pytest.mark.parametrize('field,value,message', [
    ('cf.top', 15, 'top \\+ 160 \\+ reflect = 221 exceeds 220'), ('cf.reflect', 48, 'top \\+ 160 \\+ reflect = 221 exceeds 220'),
    ('cf.bright2', 193, 'bright2 193 exceeds bright1 192'), ('cf.text_y', 237, 'text_y \\+ 60 = 297 exceeds the client height 296'),
    ('cf.row_out', 29, 'row_out 29 puts 16 covers of the held row on the screen, past CF_WIDE 15')])
def test_coverflow_cross_rejects(field, value, message):
    with pytest.raises(ThemeError, match=message):
        theme.validate({**tether(), field: value}, 't.xml')


def test_coverflow_eye_turn_stays_in_range():
    theme.validate({**tether(), 'cf.eye': 1646, 'cf.eye_turn': 400}, 't.xml')
    with pytest.raises(ThemeError, match='eye \\+ eye_turn = 2047 exceeds 2046'):
        theme.validate({**tether(), 'cf.eye': 1647, 'cf.eye_turn': 400}, 't.xml')


def test_coverflow_thumb_is_tethers():  # the page's numbers, all retunable
    assert set(TETHER_THUMB) == set(theme.CF_THUMB)
    assert {a: tether()[f'cf.{a}'] for a in TETHER_THUMB} == TETHER_THUMB


def test_coverflow_arch_needs_its_numbers():  # th_arch's divisors, and a span of an album at least
    c = tether()
    for bad in ({'cf.arch_tau': 0}, {'cf.arch_in': 0}, {'cf.arch_out': 0}, {'cf.arch_span': 99}, {'cf.arch_full': c['cf.arch_at']}):
        with pytest.raises(ThemeError, match='coverflow.shelf: arch_span'):
            theme.validate({**c, **bad}, 't.xml')
    theme.validate({**c, 'cf.arch_span': 0, 'cf.arch_tau': 0, 'cf.arch_full': 0}, 't.xml')  # no arch: the row at speed, none read


@pytest.mark.parametrize('field', ['ticks_turn', 'ticks_album', 'track', 'snap', 'spin', 'far_left', 'rate_up', 'rate_down', 'lead_ms', 'row_edge',
                                   'enter_albums', 'slide_ms'])
def test_coverflow_thumb_needs_its_divisors(field):
    with pytest.raises(ThemeError, match=f'coverflow.shelf: thumb needs {field}'):
        theme.validate({**tether(), f'cf.{field}': 0}, 't.xml')


@pytest.mark.parametrize('lo,hi', [('fast_at', 'fast_full'), ('fast_at', 'jump_at'), ('fast_at', 'big_jump_at'), ('lead_from', 'lead_full'),
                                   ('row_from', 'row_full')])
def test_coverflow_thumb_ranges_run_upward(lo, hi):
    c = tether()
    with pytest.raises(ThemeError, match=f'coverflow.shelf: {hi} {c[f"cf.{lo}"]} must pass {lo} {c[f"cf.{lo}"]}'):
        theme.validate({**c, f'cf.{hi}': c[f'cf.{lo}']}, 't.xml')
    theme.validate({**c, 'cf.thumb': 0, f'cf.{hi}': 0}, 't.xml')  # off, they're not read


def test_coverflow_shelf_near_edge_clears_the_eye():
    with pytest.raises(ThemeError, match="eye \\+ z1 = 69 doesn't clear 80 sin\\(tilt\\) = 69\\.3$"):
        theme.validate({**tether(), 'cf.eye': 39, 'cf.z1': 30, 'cf.tilt': 60}, 't.xml')
    theme.validate({**tether(), 'cf.eye': 40, 'cf.z1': 30, 'cf.tilt': 60, 'cf.thumb': 0}, 't.xml')  # no held row to fit


def test_coverflow_swing_near_edge_clears_the_eye_mid_step():
    tight = {**tether(), 'cf.eye': 41, 'cf.z1': 0, 'cf.tilt': 30, 'cf.thumb': 0}  # rest clears by 1, mid-step it doesn't; no held row to fit
    theme.validate(tight, 't.xml')
    with pytest.raises(ThemeError, match="lift / 4 = -39\\.0$"):
        theme.validate({**tight, 'cf.swing': 1}, 't.xml')
    theme.validate({**tight, 'cf.swing': 1, 'cf.eye': 86}, 't.xml')
    with pytest.raises(ThemeError, match='lift / 4 = 0\\.0$'):
        theme.validate({**tight, 'cf.swing': 1, 'cf.eye': 85, 'cf.lift': 20}, 't.xml')
    with pytest.raises(ThemeError, match='rests 10368 px out, past 2048$'):
        theme.validate({**tether(), 'cf.swing': 1, 'cf.eye': 81, 'cf.z1': 0, 'cf.tilt': 90}, 't.xml')


def test_coverflow_view_and_caption_follow_the_bar(monkeypatch):
    monkeypatch.setitem(theme.GEOMETRIES, 'tall', Geometry(name='tall', bar=34))
    t = {**tether(), 'geom_set': 'tall', 'np_column': 0}
    with pytest.raises(ThemeError, match='text_y \\+ 60 = 287 exceeds the client height 286'):
        theme.validate({**t, 'cf.text_y': 227}, 't.xml')
    with pytest.raises(ThemeError, match='view_h 287 exceeds the client height 286'):
        theme.validate({**t, 'cf.view_h': 287}, 't.xml')
    theme.validate({**t, 'cf.text_y': 226, 'cf.view_h': 286}, 't.xml')


def test_coverflow_edges_pass():   # each limit itself is allowed
    for edge in ({'cf.top': 14}, {'cf.text_y': 236}, {'cf.bright2': 192}):
        theme.validate({**tether(), **edge}, 't.xml')
    theme.validate({**tether(), 'cf.eye': 2046, 'cf.x1': 1023, 'cf.xs': 0}, 't.xml')


def test_tether_shelf():  # where its side covers stand; the frame holds the reflection and fits the page
    t = tether()
    eye, c, s = t['cf.eye'], math.cos(math.radians(t['cf.tilt'])), math.sin(math.radians(t['cf.tilt']))
    assert (t['cf.swing'], t['cf.lift'], t['cf.eye_turn']) == (2, 0, 0)  # straight out, as #329's lab
    def outer(n):
        z = eye + t['cf.z1'] + n * t['cf.zs'] - 80 * s
        return (t['cf.x1'] + n * t['cf.xs'] + 80 * c) * eye / z, 160 * eye / z
    assert t['cf.top'] + 160 + t['cf.reflect'] <= t['cf.view_h'] <= 320 - TETHER_SET.bar
    foot = t['cf.top'] + 160 * t['cf.horizon'] // 100 + outer(0)[1] * (100 - t['cf.horizon']) / 100
    assert foot + outer(0)[1] * t['cf.reflect'] / 160 <= t['cf.view_h']  # a side cover's reflection isn't cut either


# page_list's rows, detail rows and in-page title: 48/64/48 unless the theme sets them (open class).
def test_page_rows():
    t = tether()
    assert (t['page_row'], t['page_detail'], t['page_title_h'], t['page_x']) == (48, 64, 48, O['CF_EDGE'])
    assert (t['page_cap_y'], t['page_cap_h'], t['page_det_y'], t['page_det_h']) == (4, 32, 36, 24)
    t = resolved('<view name="page"><element name="rows" height="30" detail_height="56" detail_y="30" detail_h="24"/><element name="title" height="0"/></view>')
    theme.validate(t, 't.xml')
    assert (t['page_row'], t['page_detail'], t['page_title_h']) == (30, 56, 0)
    assert all(theme.SCHEMA[p].cls == 'open' for p in ('page.rows.height', 'page.rows.detail_height', 'page.title.height', 'page.rows.title_y'))


@pytest.mark.parametrize('body, want', [
    ('<view name="page"><element name="rows" height="19"/></view>', 'page.rows.height: 19 outside 20..64'),
    ('<view name="page"><element name="rows" detail_height="81"/></view>', 'page.rows.detail_height: 81 outside 20..80'),
    ('<view name="page"><element name="title" height="49"/></view>', 'page.title.height: 49 outside 0..48'),
    ('<view name="page"><element name="rows" detail_height="52" detail_y="36" detail_h="24"/></view>', 'page.rows: detail box ends at 60, past the 52 px row'),
    ('<view name="page"><element name="rows" detail_height="30" title_y="4" title_h="32" detail_y="16" detail_h="12"/></view>', 'page.rows: title box ends at 36, past the 30 px row'),
    ('<view name="page"><element name="rows" title_h="27"/></view><view name="list"><element name="row" tall_px="28"/></view>', 'page.rows.title_h: 27 is shorter than its 28 px font'),
    ('<view name="page"><element name="rows" detail_h="16"/></view><view name="list"><element name="row" meta_px="17"/></view>', 'page.rows.detail_h: 16 is shorter than its 17 px font'),
    ('<view name="page"><element name="rows" height="26"/></view><view name="list"><element name="row" title_px="27"/></view>', 'page.rows.height: 26 is shorter than its 27 px font'),
])
def test_page_rows_reject(body, want):
    assert message(lambda: theme.validate(resolved(body), 't.xml')) == want


TEST = Geometry(name='test', pitch=28)


@pytest.fixture
def test_set(monkeypatch):
    monkeypatch.setitem(theme.GEOMETRIES, 'test', TEST)


def test_tether_boots_its_set():
    t = tether()
    assert theme.sets(t) == {'ipod': SET0, 'tether': TETHER_SET} and theme.geometry(t) == TETHER_SET
    assert theme.geometry_sets(t) == [SET0, TETHER_SET]
    assert theme.geometry_sets({**t, 'geom_set': 'ipod'}) == [SET0]  # each once
    assert not hasattr(ipod, 'TETHER')  # no tool names it: its theme.xml does


def test_tether_set_from_its_theme_file():
    """Tether's set is its theme.xml's, over SET0 for the fields it leaves out."""
    decl = {e.attrs['name']: e.attrs for e in theme.load(THEMES/'tether/theme.xml').children if e.tag == 'geometry' and 'name' in e.attrs}
    assert list(decl) == ['tether']
    stated = {k: int(v) for k, v in decl['tether'].items() if k != 'name'}
    assert TETHER_SET == dataclasses.replace(SET0, name='tether', **stated)
    assert (TETHER_SET.bar, TETHER_SET.head, TETHER_SET.np_flat, TETHER_SET.crown_bare) == (24, 14, 1, 1)


@pytest.mark.parametrize('geometry, message', [
    ('<geometry set="other"/>', 'unknown geometry set "other"'),
    ('<geometry set="ipod" bar="26"/>', 'unknown key geometry.bar')])
def test_geometry_rejects(geometry, message):
    with pytest.raises(ThemeError, match=message):
        resolved(geometry)


def test_geometry_set_names_a_set():
    assert resolved('<geometry set="ipod"/>')['geom_set'] == 'ipod'


def test_geometry_sets_set0_first(test_set):
    assert theme.geometry_sets(dict(tether(), geom_set='test')) == [SET0, TEST]


def test_geometry_sets_refuse_a_wide_value(monkeypatch):
    monkeypatch.setitem(theme.GEOMETRIES, 'wide', Geometry(name='wide', pitch=0x8000))
    with pytest.raises(ValueError, match='wide: pitch 32768 does not fit an immediate'):
        theme.geometry_sets(dict(tether(), geom_set='wide'))


def test_geometry_declared():
    # An omitted field is SET0's, or its extends= set's; <geometry set> names a declared set.
    t = bare('<geometry name="pico" bar="26"/><geometry name="pico-2" extends="pico" text_x="20"/><geometry set="pico-2"/>')
    pico = dataclasses.replace(SET0, name='pico', bar=26)
    assert t['geoms'] == {'pico': pico, 'pico-2': dataclasses.replace(pico, name='pico-2', text_x=20)}
    assert theme.geometry(t) == t['geoms']['pico-2'] and theme.geometry_sets(t) == [SET0, t['geoms']['pico-2']]


def test_geometry_ranges():
    """Every Geometry field has a range, so a task that adds a field adds one; SET0 and Tether's set lie inside."""
    assert set(theme.GEOM_RANGES) == {f.name for f in dataclasses.fields(Geometry)} - {'name'}
    assert [theme.check_set(g) for g in (SET0, TETHER_SET)] == [None, None]
    assert theme.check_set(dataclasses.replace(SET0, name='x', set_rows=5)) == 'geometry.set_rows: 5 outside 1..4'


@pytest.mark.parametrize('body, message', [
    ('<geometry name="Pico"/>', 'geometry.name: expected [a-z][a-z0-9-]*, 1..24 bytes, not n'),
    ('<geometry name="pico-text-and-much-much-more"/>', 'geometry.name: expected [a-z][a-z0-9-]*, 1..24 bytes, not n'),
    ('<geometry name="n"/>', 'geometry.name: expected [a-z][a-z0-9-]*, 1..24 bytes, not n'),
    ('<geometry name="ipod"/>', 'geometry set ipod declared twice'),
    ('<geometry name="pico"/><geometry name="pico"/>', 'geometry set pico declared twice'),
    ('<geometry name="pico" tint="1"/>', 'unknown key geometry.tint'),
    ('<geometry name="pico" set="ipod"/>', 'unknown key geometry.set'),
    ('<geometry name="pico" pitch="2x"/>', 'geometry.pitch: expected an integer'),
    ('<geometry name="pico" bar="22"/>', 'geometry.bar: 22 outside 24..40'),
    ('<geometry name="pico" pitch="28"/>', 'geometry.body: 68 outside 24..28'),
    ('<geometry name="pico" art_inset="9"/>', 'geometry.art_inset: 9 outside 0..8'),
    ('<geometry name="pico" pitch="28" body="28"/>', 'geometry.text_art: 52 outside 0..28'),
    ('<geometry name="pico" home_row="41"/>', 'geometry.home_row: 41 outside 28..40'),
    ('<geometry name="pico" extends="flat"/>', 'unknown geometry set "flat"'),
    ('<geometry set="pico"/><geometry name="pico" bar="26"/>', 'unknown geometry set "pico"'),
])
def test_geometry_declare_rejects(body, message):
    assert error(bare, body) == f't.xml:1: {message}'


NB = '#08a6e7 0, #009ade 17, #008ade 38, #007dde 58, #006dd6 79, #0065d6 100'
NB_STOPS = ((0, 0x08a6e7), (17, 0x009ade), (38, 0x008ade), (58, 0x007dde), (79, 0x006dd6), (100, 0x0065d6))


def test_stops_resolve():
    assert resolved(f'<view name="home"><element name="pane" stops="{NB}"/></view>')['home_pane'] == NB_STOPS
    assert bare()['home_pane'] == () and theme.stops_c(()) == '{0}'
    assert theme.stops_c(NB_STOPS) == '{6, {0, 17, 38, 58, 79, 100}, {0x08a6e7, 0x009ade, 0x008ade, 0x007dde, 0x006dd6, 0x0065d6}}'


@pytest.mark.parametrize('stops, message', [
    ('#94c7de 0', '2 to 13 stops'),
    (', '.join(f'#000000 {p}' for p in (0, *range(10, 61, 5), 70, 100)), '2 to 13 stops'),
    ('#94c7de 0, #0065d6 50', 'positions must rise from 0 to 100'),
    ('#94c7de 10, #0065d6 100', 'positions must rise from 0 to 100'),
    ('#94c7de 0, #08a6e7 40, #009ade 40, #0065d6 100', 'positions must rise from 0 to 100'),
    ('#94c7de 0, #0065d6 100, #000000 60', 'positions must rise from 0 to 100'),
    ('94c7de 0, #0065d6 100', 'expected "#rrggbb N, ..."'),
    ('#94c7de0, #0065d6 100', 'expected "#rrggbb N, ..."'),
    ('#94c7defe 0, #0065d6 100', 'expected "#rrggbb N, ..."'),
    ('#94c7de 0, #0065d6 1000', 'expected "#rrggbb N, ..."'),
])
def test_stops_reject(stops, message):
    assert error(bare, f'<view name="home"><element name="pane" stops="{stops}"/></view>') == f't.xml:1: home.pane.stops: {message}'


def boot_inc(tmp_path, t, **kw):
    theme.emit(t, tmp_path, **kw)
    return (tmp_path/'themes.h').read_text() + (tmp_path/'themes.inc').read_text()


HEAD = '/* tools/theme.py wrote this from assets/themes/tether/theme.xml; edit that. */'


def test_emit(tmp_path):
    t = tether()
    theme.emit(t, tmp_path)
    inc, h = (tmp_path/'themes.inc').read_text(), (tmp_path/'themes.h').read_text()
    assert inc.startswith('\n'.join([
        HEAD,
        'static const scheme_t tether_scheme = { .tones = accents[ACCENT], .fill = 0x26262a, .chevron = 0x777777, .muted = 0x8c8c8c };',
        'const theme_t tether_theme = {', '    .name = "Tether",', '    .art_x = 20,']))
    fields = re.findall(r'^    \.(\S+) = (.*),$', inc.split('const theme_t tether_theme = {\n')[1].split('};')[0], re.M)
    live = [k.field for k in theme.SCHEMA.values() if k.cls == 'live' and theme.view_attr(k.path)]
    opened = [k.field for k in theme.SCHEMA.values() if k.cls == 'open']
    motion = [f'motion[MOTION_{k.upper()}].hint' for k in theme.MOTION_WINDOW] + [
        f'motion[MOTION_{k.upper()}].{a}' for k in theme.MOTION_WIDGET for a in ('ms', 'easing')] + ['recall_ms', 'bump_px']
    assert [f for f, _ in fields] == ['name', *live, 'scheme', *opened, 'geom', *motion]  # theme_t's order
    values = dict(fields)
    assert (values['scheme'], values['geom'], values['home_pane'], values['cf.eye'], values['cf.text_y']) == (
        '&tether_scheme', '1', '{2, {0, 100}, {0x161618, 0x161618}}', '256', '212')
    assert all(values[k] == str(v) for k, v in TETHER.items() if k in values and k != 'name' and not isinstance(v, tuple)) and values['sb_thumb'] == str(0x6e6e73)
    # the names every NAVIGATION file reads, the globals theme_engine.c defines
    assert h.startswith(f'{HEAD}\n#define ACCENT 5 /* tangerine: its ACCENTS row */\nenum {{ GEOM_IPOD, GEOM_TETHER, GEOM_N }};\n')
    assert 'extern const theme_t tether_theme;' in h and 'tether_scheme' not in h and '#define ACCENT' not in inc
    assert not re.search(r'\b(THEME_N|THEME_DEFAULT|THEME_KEYS|OWN_|SETTING_N_|theme_keys|themes\[)', h + inc)


def test_emit_boot_tables(tmp_path):
    inc = boot_inc(tmp_path, tether())
    names = ipod.VALUE_NAMES
    sites = [(int(a, 16), g['value']) for g in ipod.AUDIT['immediates'] if isinstance(g['value'], str) for a, _ in g['sites']]
    assert len(sites) == 89
    assert 'GEOM_N };' not in (tmp_path/'themes.inc').read_text()
    assert 'enum { ' + ', '.join(f'G_{n.upper()}' for n in names) + ', G_N };' in inc
    assert '#define BOOT_SITES 89' in inc and '#define CLIENT_H_MAX 296' in inc
    assert 'const boot_site_t boot_sites[BOOT_SITES] = {' + ', '.join(f'{{{a:#x}, G_{v.upper()}}}' for a, v in sites) + '};' in inc
    rows = ['{' + ', '.join(str(ipod.immediate_values(g)[n]) for n in names) + '}' for g in (SET0, TETHER_SET)]
    assert f'const volatile unsigned short boot_values[GEOM_N][G_N] = {{{", ".join(rows)}}};' in inc
    assert 'const char *const geom_names[GEOM_N] = {"ipod", "tether"};' in inc
    assert 'const volatile ui_redirect_t ui_redirects[] = {{0, 0}};' in inc
    assert re.findall(r'\.geom = (\d+)', inc) == ['1']
    assert all(s in inc for s in geom_vals_text([SET0, TETHER_SET]))
    assert '#define THEME_GEOM_OFF 4' in inc and '#define THEME_MOTION_OFF 8' in inc


def geom_vals_text(sets):
    return ('enum { ' + ', '.join(f'V_{n.upper()}' for n in ipod.GEOM_VALS) + ', V_N };',
            'geom_vals[GEOM_N][V_N] = {' + ', '.join('{' + ', '.join(str(getattr(g, n)) for n in ipod.GEOM_VALS) + '}' for g in sets) + '};')


def test_emit_geom_vals(tmp_path):
    assert ipod.GEOM_VALS[:3] == ('bar', 'set_row', 'set_icon')
    assert [[getattr(g, n) for n in ipod.GEOM_VALS[:3]] for g in (SET0, TETHER_SET)] == [[30, 68, 40], [24, 52, 36]]
    inc = boot_inc(tmp_path, {**tether(), 'geom_set': 'ipod'})  # a theme on SET0 alone
    assert all(s in inc for s in geom_vals_text([SET0])) and 'enum { GEOM_IPOD, GEOM_N };' in inc and '.geom = 0,' in inc
    assert '#define CLIENT_H_MAX 290' in inc


def test_emit_refuses_a_long_redirect(tmp_path):
    # 'tether_' + 56 characters is 63 bytes plus the NUL: it fits; 57 does not.
    boot_inc(tmp_path, tether(), redirects={'x' * 56: 2})
    with pytest.raises(ValueError, match='exceeds ringnav_ui_load'):
        boot_inc(tmp_path, tether(), redirects={'x' * 57: 2})


def test_emit_second_set(tmp_path, test_set):
    inc = boot_inc(tmp_path, dict(tether(), geom_set='test'), redirects={'system_bar': 2, 'dialog/volume_dialog': 2})
    assert 'enum { GEOM_IPOD, GEOM_TEST, GEOM_N };' in inc and '{"ipod", "test"}' in inc
    rows = ['{' + ', '.join(str(ipod.immediate_values(g)[n]) for n in ipod.VALUE_NAMES) + '}' for g in (SET0, TEST)]
    assert '= {' + ', '.join(rows) + '};' in inc
    assert 'ui_redirects[] = {{"dialog/volume_dialog", 2}, {"system_bar", 2}, {0, 0}};' in inc
    assert re.findall(r'\.geom = (\d+)', inc) == ['1']


def test_emit_refuses_a_set0_redirect(tmp_path):
    with pytest.raises(ValueError, match='system_bar: SET0 never redirects'):
        boot_inc(tmp_path, tether(), redirects={'system_bar': 1})


def test_easings_are_awtk():
    assert len(theme.EASINGS) == 25 and theme.EASINGS[O['SLIDE_EASING']] == 'sin_inout' \
        and theme.EASINGS[O['EASE_CUBIC_OUT']] == 'cubic_out' and theme.EASINGS[2] == 'quadratic_out' \
        and theme.EASINGS[19] == 'back_out' and theme.EASINGS[23] == 'bounce_inout' \
        and theme.EASINGS[O['EASE_FOLLOW']] == 'follow'  # ours, one past AWTK's 24
    assert 'split' not in theme.ANIMS


def test_motion_today(tmp_path):  # the asset hint kept (0), offsets.inc's numbers
    inc = boot_inc(tmp_path, tether())
    assert inc.count('.motion[MOTION_PAGE].hint = 0,') == 1 and ipod.SLIDE == 'htranslate(duration=120)'
    for f, v in (('motion[MOTION_SWAP].ms', 120), ('motion[MOTION_SWAP].easing', 8), ('motion[MOTION_STEP].ms', 200),
                 ('motion[MOTION_STEP_FAST].ms', 120), ('motion[MOTION_STEP].easing', 8), ('recall_ms', 300), ('bump_px', 6)):
        assert inc.count(f'.{f} = {v},') == 1, f
    assert inc.count('.motion[MOTION_COVERFLOW].hint = 0,') == 1 and inc.count('.motion[MOTION_INPLACE].ms = 0,') == 1
    assert '.anim' not in inc and '.hint = "' not in inc  # no window animates beyond stock's own slide
    # theme.h's order is the emitted kinds', which test/patch.py indexes by
    motions = re.search(r'enum \{\s*MOTION_PAGE.*?\}', (theme.ROOT/'src/ui/theme/theme.h').read_text(), re.S)
    assert motions
    assert re.findall(r'MOTION_\w+', motions[0]) \
        == [f'MOTION_{k.upper()}' for k in (*theme.MOTION_WINDOW, *theme.MOTION_WIDGET)] + ['MOTION_N']


@pytest.mark.parametrize('kind', [k for k in (*theme.MOTION_WINDOW, *theme.MOTION_WIDGET) if not k.startswith('coverflow_step')])
def test_follow_is_cover_flow_steps_alone(kind):  # stock's easing_get has no such id, and a window's anim_hint no such name
    with pytest.raises(ThemeError, match=rf'motion\.{kind}\.easing: follow is only for coverflow_step and coverflow_step_fast'):
        theme.validate({**tether(), f'motion.{kind}.easing': theme.EASINGS.index('follow')}, 't.xml')


def test_follow_takes_cover_flow_steps():
    theme.validate({**tether(), 'motion.coverflow_step.easing': theme.EASINGS.index('follow')}, 't.xml')


def test_motion_composes_hints(tmp_path):
    t = resolved('<view name="motion"><element name="coverflow" anim="slide_left" ms="230" easing="cubic_out"/>'  # the animator's default: no easing=
                 '<element name="playing" anim="fade" easing="back_out" ms="0"/>'  # 0: the window as it is
                 '<element name="inplace" ms="300" easing="quadratic_out"/></view>')
    assert t['motion.playing.anim'] == 2 and t['motion.inplace.easing'] == 2
    # page's is offsets.inc's, SLIDE, the asset's own; another is a hint
    inc = boot_inc(tmp_path, {**t, 'motion.page.ms': 300, 'motion.page.easing': theme.EASINGS.index('sin_inout')})
    for line in ('.motion[MOTION_PAGE].hint = "htranslate(duration=300,easing=sin_inout)",',
                 '.motion[MOTION_COVERFLOW].hint = "slide_left(duration=230)",',
                 '.motion[MOTION_INPLACE].ms = 300,', '.motion[MOTION_INPLACE].easing = 2,',
                 '.motion[MOTION_PLAYING].hint = 0,'):
        assert inc.count(line) == 1, line


@pytest.mark.parametrize('element, message', [
    ('<element name="coverflow" easing="springy"/>', r'motion\.coverflow\.easing: springy'),
    ('<element name="playing" ms="2001"/>', r'motion\.playing\.ms: 2001 outside'),
    ('<element name="page" ms="300"/>', r'motion\.page\.ms comes from stock/demo/offsets\.inc'),  # MOTION_ROLES
    ('<element name="bump" px="0"/>', r'motion\.bump\.px comes from stock/demo/offsets\.inc'),
    ('<element name="coverflow" anim="spin"/>', r'motion\.coverflow\.anim: spin'),
    ('<element name="coverflow" anim="split"/>', r'motion\.coverflow\.anim: split'),  # Classic's, gone with it
    ('<element name="step" anim="fade"/>', r'motion\.step\.anim'),  # widget kinds take no animator
])
def test_motion_rejects(element, message):
    with pytest.raises(ThemeError, match=message):
        resolved(f'<view name="motion">{element}</view>')
