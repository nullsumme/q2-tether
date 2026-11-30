"""The built-in theme, Tether: assets/themes/tether/theme.xml in the Q2 theme XML, read, checked and written out
as the payload's theme table (themes.inc)."""
import dataclasses
import json
import math
import re
from typing import NoReturn
from build import ROOT, check, need
from ipod import AUDIT, GEOM_VALS, INC, O, SET0, SLIDE, VALUE_NAMES, Geometry, corner_inset, immediate_values


ACCENTS_BLOCK = need(re.search(r'#define ACCENTS (?:.*\\\n)*.*', INC), 'Missing ACCENTS')[0]
ACCENT_NAMES = [n.lower() for n in re.findall(r'\}\s*,?\s*/\* (\w+)', ACCENTS_BLOCK)]
# coverflow.shelf's thumb: each value's top (docs/internals.md#coverflow-thumb); fold_near past 50 would
# let the fold start with the caption still on the album before the letter's; jump_at, jump_ms and jump_pace are only Fast Navigation off's
# (1.7.6's letters), big_jump_at and big_jump_ms its own
CF_THUMB = {'thumb': 1, 'ticks_turn': 200, 'ticks_album': 200, 'fast_at': 1000, 'fast_full': 1000, 'top_speed': 100, 'track': 1000,
            'snap': 1000, 'spin': 1000, 'far_left': 2000, 'detent': 100, 'hold_ms': 30000, 'stop_ms': 1000, 'stop_left': 500,
            'rate_up': 1000, 'rate_down': 1000, 'back': 500, 'dead': 20, 'contact_ms': 200, 'aim_snap': 100, 'lead_from': 500,
            'lead_full': 1000, 'lead_ms': 1000, 'row_shift': 200, 'row_from': 1000, 'row_full': 2000, 'row_shrink': 50, 'row_flat': 800,
            'row_out': 100, 'row_edge': 800, 'row_width': 100, 'row_key': 100,
            'jump_ms': 5000, 'jump_ticks': 200, 'jump_at': 1000, 'jump_pace': 2000, 'big_jump_at': 1000, 'big_jump_ms': 5000,
            'enter_albums': 12, 'slide_ms': 1000, 'fold_near': 50,
            'arch_at': 100, 'arch_full': 100, 'arch_span': 700, 'arch_in': 1000, 'arch_out': 1000, 'arch_tau': 1000}
CF_WIDE = 2 * int(need(re.search(r'#define CF_WIDE_REACH (\d+)', (ROOT/'src/ui/coverflow/coverflow.h').read_text()),
                       'Missing CF_WIDE_REACH')[1]) + 1  # the row's window
# AWTK's easing_type_t, in enum order: a value's index is its number
EASINGS = ('linear', 'quadratic_in', 'quadratic_out', 'quadratic_inout', 'cubic_in', 'cubic_out', 'sin_in', 'sin_out', 'sin_inout',
           'pow_in', 'pow_out', 'pow_inout', 'circular_in', 'circular_out', 'circular_inout', 'elastic_in', 'elastic_out', 'elastic_inout',
           'back_in', 'back_out', 'back_inout', 'bounce_in', 'bounce_out', 'bounce_inout', 'follow')  # follow: ours, EASE_FOLLOW
ANIMS = ('htranslate', 'vtranslate', 'fade', 'center_scale', 'popup', 'popdown', 'slide_up', 'slide_down', 'slide_left', 'slide_right')
# theme.h's MOTION_* order: what a window animates on load or open, what a widget glide takes
MOTION_WINDOW = ('page', 'playing', 'coverflow')
MOTION_WIDGET = ('inplace', 'swap', 'step', 'step_fast', 'coverflow_step', 'coverflow_step_fast')


@dataclasses.dataclass(frozen=True)
class Key:
    path: str
    field: str
    type: str
    lo: int
    hi: int
    default: object
    cls: str  # 'live' | 'open' | 'boot' | 'motion'


def key(path, field, type, hi=None):
    hi = {'bool': 1, 'color': 0xffffff}.get(type, hi)
    return Key(path, field, type, 0, hi, 0, 'live')


# theme_t declaration order; the scheme.* keys are scheme_t's.
SCHEMA = {k.path: k for k in (
    key('list.art.x', 'art_x', 'int', 375),  # a row with art, on screen: the cover, 0: stock's layout
    key('list.art.text_x', 'art_text_x', 'int', 375),  # ... its text's first and last columns
    key('list.art.text_end', 'art_text_end', 'int', 375),
    key('list.row.text_end', 'row_text_end', 'int', 375),  # a two-line row without art (Songs'): its text's last column on screen
    key('list.row.tall_px', 'font_px[ROLE_TALL]', 'int', 64),  # a two-line row's title
    key('home.rows.caps', 'caps_home', 'bool'),
    key('playing.title.font_px', 'font_px[ROLE_NP]', 'int', 64),
    key('playing.info.font_size', 'font_px[ROLE_INFO]', 'int', 64),  # small text: the QR pages, the Time Zone caption, page notes
    key('home.rows.top', 'home_top', 'int', 375),
    key('home.rows.full_row', 'home_full_row', 'int', 375),
    key('home.rows.text_x', 'home_text_x', 'int', 375),
    key('home.rows.label_end_split', 'home_label_end[0]', 'int', 375),
    key('home.rows.label_end_full', 'home_label_end[1]', 'int', 375),
    key('home.rows.font_px', 'font_px[ROLE_HOME]', 'int', 64),
    Key('home.pane.stops', 'home_pane', 'stops', 0, 0, (), 'live'),  # Split with no cover; (): the placeholder image
    key('home.pane.icon_x', 'pane_icon_x', 'int', 375),  # a row's icon's top-left in the panel; 0: the pane doesn't follow the row
    key('home.pane.icon_y', 'pane_icon_y', 'int', 320),
    key('home.pane.note_x', 'pane_note_x', 'int', 375),
    key('home.pane.note_y', 'pane_note_y', 'int', 320),
    key('home.pane.count_y', 'pane_count_y', 'int', 320),
    key('home.pane.count_w', 'pane_count_w', 'int', 375),
    key('home.pane.count_px', 'pane_count_px', 'int', 64),
    key('settings.rows.top', 'set_top', 'int', 375),
    key('playing.scrubber.height', 'np_bar', 'int', 375),
    key('playing.scrubber.scrub_height', 'np_scrub', 'int', 375),
    key('playing.count.format', 'np_format', 'bool'),  # the count carries the file's type and the rate (np_bar.c np_format)
    key('dialog.toast.y', 'toast_y', 'int', 280),  # the toast's box top; 0: 138, mid-screen
    key('dialog.toast.px', 'toast_px', 'int', 40),  # its text's px; 0: 22
    key('dialog.hold.sheet', 'hold_sheet', 'bool'),  # the flat hold menu a sheet from the bottom (queue_menu.c hold_open)
    key('playing.art.ground', 'np_ground', 'bool'),  # Now Playing's ground the cover's colour (np_bar.c np_ground)
    key('bar.battery.lead', 'batt_lead', 'bool'),  # Icon + Percent's number before the icon (navigation.c paint_battery)
    key('home.pane.card', 'pane_card', 'bool'),  # Split's pane a card that previews the selected row (coverflow.c home_card)
    key('home.shortcut.after_library', 'home_shortcut_up', 'bool'),  # the Shortcut's row after the Library's (coverflow_home_layout)
    key('home.folder.hidden', 'home_no_folder', 'bool'),  # Folder's row off Home
    key('list.selection.inset_y', 'sel_inset_y', 'int', 8),  # the card's px in from a list row's top and bottom
    key('list.selection.radius', 'sel_radius', 'int', 40),  # ... and its corners' radius; 0: as round as the row allows
    key('list.chevron.flat', 'chevron_flat', 'bool'),  # stock's `>` a 7 x 12 line in t3 (list_head.c flat_chevron)
    key('list.library.tiles', 'lib_tiles', 'bool'),  # the Library's icons small tiles, its counts after the names (home.c library_look)
    key('list.art.every', 'art_every', 'bool'),  # list.art's columns on a row of the set's pitch too, not only a taller one
    key('list.album.head', 'album_head', 'bool'),  # an album's songs: a cover card heading them, numbered rows with lengths (album_page.c)
    key('playing.column.flat', 'np_column', 'bool'),  # Now Playing's details a painted column beside the cover, Up next a card (np_column.c)
    key('list.podcasts.pages', 'pod_pages', 'bool'),  # Podcasts as its own shows and episodes pages, not Folder's browser (podcasts.c)
    key('dialog.toast.w', 'toast_w', 'int', 331),  # the toast's widest box, its lines 14 px in from its sides; 0: 331, the lines as wide
    key('home.pane.glass', 'pane_glass', 'bool'),  # the card a D after the glass from x 178, its contents centred (coverflow.c home_card)
    key('home.rows.glass', 'home_glass', 'bool'),  # Home's rows centred on the glass's middle line, their dots on its curve (home_menu.c)
    key('list.selection.inset_x', 'sel_inset_x', 'int', 40),  # the card's px in from a list row's sides; 0: SEL_INSET
    key('list.chin.top', 'chin_top', 'int', 320),  # a list shows whole rows only, ending by list_end, and a pill at this screen row names the next (glass.c); 0: rows run on
    key('dialog.toast.pill', 'toast_pill', 'int', 40),  # the toast over the bar, which it hides: a capsule this high for one line, its lines 8 less apart; 0: the box
    key('bar.battery.px', 'batt_px', 'int', 24),  # the battery's number's px; 0: BATT_PX
    key('list.head.pill', 'head_pill', 'int', 40),  # list pages' header a pill this far from the screen's top, over the bar's strip (list_head.c list_pill); 0: under the bar
    key('list.row.title_px', 'font_px[ROLE_TITLE]', 'int', 64),
    key('list.row.meta_px', 'font_px[ROLE_META]', 'int', 64),
    key('bar.title.font_size', 'font_px[ROLE_BAR]', 'int', 64),
    *(key(f'list.scrollbar.{a}', f'sb_{a}', 'int', 375) for a in ('w', 'right', 'top', 'bottom', 'min')),  # paint_scrollbar's thumb
    key('list.scrollbar.thumb', 'sb_thumb', 'color'),
    key('scheme.fill', 'fill', 'color'),
    key('scheme.chevron', 'chevron', 'color'),
    key('scheme.muted', 'muted', 'color'),
    *(Key(f'coverflow.{e}.{a}', f'cf.{a}', 'int', lo, hi, 0, 'open') for e, a, lo, hi in (
        ('shelf', 'top', 0, 50), ('shelf', 'x1', 0, 1023), ('shelf', 'xs', 0, 799), ('shelf', 'z1', 0, 799),
        ('shelf', 'zs', 0, 799), ('shelf', 'eye', 1, 2046), ('shelf', 'bright1', 1, 256), ('shelf', 'bright2', 1, 256),
        ('shelf', 'reflect', 1, 50), ('shelf', 'reflect_top', 0, 256), ('shelf', 'stride', 1, 375),
        ('shelf', 'radius', 0, 83), ('shelf', 'tilt', 30, 90), ('shelf', 'horizon', 1, 99), ('shelf', 'third', 0, 1),
        ('shelf', 'swing', 0, 2), ('shelf', 'lift', 0, 40), ('shelf', 'eye_turn', 0, 400), ('shelf', 'view_h', O['CF_VIEW_H'], 294),
        *(('shelf', a, 0, hi) for a, hi in CF_THUMB.items()), ('caption', 'name_px', 1, 32), ('caption', 'artist_px', 1, 28),
        ('caption', 'text_y', 210, 290), ('caption', 'artist_y', 20, 32))),
    # % of the plane's own spacing of a cover's art, from even (0); 100, the plane's, is the default
    Key('coverflow.shelf.art_persp', 'cf.art_persp', 'int', 0, 100, 100, 'open'),
    Key('page.rows.height', 'page_row', 'int', 20, 64, 48, 'open'),
    Key('page.rows.detail_height', 'page_detail', 'int', 20, 80, 64, 'open'),
    Key('page.title.height', 'page_title_h', 'int', 0, 48, 48, 'open'),
    Key('page.rows.text_x', 'page_x', 'int', 0, 64, 36, 'open'),  # CF_EDGE
    # a detail row's two labels, each box at least its font's px (a label draws nothing in a shorter one)
    Key('page.rows.title_y', 'page_cap_y', 'int', -4, 16, 4, 'open'),
    Key('page.rows.title_h', 'page_cap_h', 'int', 16, 48, 32, 'open'),
    Key('page.rows.detail_y', 'page_det_y', 'int', 16, 60, 36, 'open'),
    Key('page.rows.detail_h', 'page_det_h', 'int', 12, 40, 24, 'open'),
    Key('geometry.set', 'geom_set', 'set', 0, 0, 'ipod', 'boot'),
    *(Key(f'motion.{k}.{a}', f'motion.{k}.{a}', t, 0, hi, 0, 'motion')
      for k in (*MOTION_WINDOW, *MOTION_WIDGET) for a, t, hi in (('ms', 'int', 2000), ('easing', 'easing', len(EASINGS) - 1))),
    *(Key(f'motion.{k}.anim', f'motion.{k}.anim', 'anim', 0, len(ANIMS) - 1, 0, 'motion') for k in MOTION_WINDOW),
    Key('motion.recall.ms', 'recall_ms', 'int', 0, 2000, 0, 'motion'),
    Key('motion.bump.px', 'bump_px', 'int', 0, 12, 0, 'motion'))}
FIELDS = {k.field: k for k in SCHEMA.values()}


def view_attr(path):
    """Whether a SCHEMA path is a view element's attribute (list.selection.painter), not a view's own
    (playing.layout) or a scheme role (scheme.sel.stops)."""
    return path.count('.') == 2 and not path.startswith('scheme.')


ELEMENTS = {p.rpartition('.')[0] for p in SCHEMA if view_attr(p)}
VIEWS = {e.partition('.')[0] for e in ELEMENTS}
CHILDREN = {'theme': {'colorScheme', 'geometry', 'view'}, 'view': {'element'}}
# The numbers offsets.inc holds: C field -> its expression over O.
CF_ROLES = {'cf.top': 'CF_TOP',
            'cf.bright1': 'CF_BRIGHT1', 'cf.bright2': 'CF_BRIGHT2', 'cf.reflect': 'CF_REFLECT',
            'cf.reflect_top': 'CF_REFLECT_TOP', 'cf.stride': 'CF_STRIDE', 'cf.radius': 'NP_ART_RADIUS',
            'cf.third': 'CF_THIRD', 'cf.view_h': 'CF_VIEW_H',
            'cf.name_px': 'CF_NAME_PX', 'cf.artist_px': 'CF_ARTIST_PX', 'cf.text_y': 'CF_TEXT_Y', 'cf.artist_y': 'CF_NAME_H'}
MOTION_ROLES = {'motion.page.ms': 'PAGE_SLIDE_MS', 'motion.page.easing': 'EASE_CUBIC_OUT',
                'motion.swap.ms': 'PAGE_SLIDE_MS', 'motion.swap.easing': 'SLIDE_EASING',
                'motion.step.ms': 'HOME_SLIDE_MS', 'motion.step.easing': 'SLIDE_EASING',
                'motion.step_fast.ms': 'HOME_FAST_SLIDE_MS', 'motion.step_fast.easing': 'SLIDE_EASING',
                'motion.coverflow_step.ms': 'HOME_SLIDE_MS', 'motion.coverflow_step.easing': 'SLIDE_EASING',
                'motion.coverflow_step_fast.ms': 'HOME_FAST_SLIDE_MS', 'motion.coverflow_step_fast.easing': 'SLIDE_EASING',
                'recall_ms': 'GLIDE_MS', 'bump_px': 'BUMP_PX'}
ROLE_MACROS = {'home_top': 'HOME_TOP', 'home_full_row': 'HOME_FULL_ROW', 'home_text_x': 'HOME_DOT_X + HOME_DOT + HOME_DOT_GAP',
               'home_label_end[0]': 'HOME_SPLIT_LABEL_END', 'home_label_end[1]': 'HOME_LABEL_END',
               'np_bar': 'NP_BAR_MINIMAL', 'np_scrub': 'NP_BAR_CLASSIC',
               'chevron': 'MINIMAL_CHEVRON', 'muted': 'SUDO_MUTED', **CF_ROLES, **MOTION_ROLES}

GEOMETRIES = {SET0.name: SET0}  # the built-in set; the theme declares its own (t['geoms'])
GEOM_NAME = re.compile('(?!n$)[a-z][a-z0-9-]{0,23}')  # GEOM_<NAME> stays one C name per set, never GEOM_N
# Geometry field -> its inclusive (lo, hi), each an int or a function of the finished set.
GEOM_RANGES = {
    'bar': (24, 40),  # 24: Home's scratch frame (DRIFT_TEXELS, 4 x 188 x 296) holds a client of 296 at most; 40: an eighth of the screen
    'pitch': (28, 78),  # 28: the smallest row proved to fill the stock row pool at h 294; 78: stock's own row
    'body': (24, lambda g: g.pitch),  # inside its row, and tall enough for stock's 24 px title box
    'art': (0, lambda g: min(52, g.art_body)),  # stock covers are 52 px, drawn 1:1 or smaller; 0 hides them
    'art_inset': (0, lambda g: (g.art_body - g.art) // 2),  # the art and its insets fit the body
    'art_pitch': (28, 78),
    'art_body': (24, lambda g: g.art_pitch),
    'text_art': (0, lambda g: min(52, g.body)),
    'text_art_inset': (0, lambda g: (g.body - g.text_art) // 2),
    'lib_pitch': (28, 78),  # the Library's own rows
    'lib_body': (24, lambda g: g.lib_pitch),
    'lib_art': (0, lambda g: min(52, g.lib_body)),
    'lib_inset': (0, lambda g: (g.lib_body - g.lib_art) // 2),
    'title24_y': (0, lambda g: g.body - 24),  # stock's 24 px label box inside the body
    'title_y': (0, lambda g: g.body - 20),  # the 20 px box
    'meta_y': (0, lambda g: g.body - 16),  # the 16 px boxes
    'count_y': (0, lambda g: g.body - 16),
    'art_title24_y': (0, lambda g: g.art_body - 24),
    'art_meta_y': (0, lambda g: g.art_body - 16),
    'song_pitch': (28, 78),  # Songs' own rows
    'song_body': (24, lambda g: g.song_pitch),
    'song_title24_y': (0, lambda g: g.song_body - 24),
    'song_meta_y': (0, lambda g: g.song_body - 16),
    'set_row': (28, 78),
    'set_top': (0, 40),  # a short header at most under the bar
    'set_rows': (1, lambda g: (320 - g.bar - g.set_top) // g.set_row),  # the settings list fits the client
    'set_icon': (0, lambda g: g.set_row),
    'stream_row': (28, 78),
    'crown_left': (0, 187),  # the crown's groups each side of the centre line
    'crown_right': (lambda g: g.crown_left and 188, lambda g: 375 * bool(g.crown_left)),
    'crown_bare': (0, lambda g: int(bool(g.crown_left))),  # the crown off-screen, the top page painting the bar
    'batt_w': (1, 40),
    'batt_h': (1, lambda g: g.bar - 2),  # inside the bar, clear of its line row
    'text_x': (0, 60),  # the glass rule stays test/build.py's
    'list_end': (0, lambda g: 320 - g.bar),  # ... and list_end's, inside the window
    'np_flat': (0, 1),  # Now Playing as Tether's (tools/ipod.py playing_flat)
    'home_row': (28, lambda g: (320 - g.bar - O['HOME_TOP']) // 7),  # seven Home rows under HOME_TOP fit the client
    'stock_row': (28, 78),
    'stock_body': (24, lambda g: g.stock_row),
    'stock_title_y': (0, lambda g: g.stock_body - 20),
    'stock_title_h': (20, lambda g: g.stock_body),
    'search_row': (28, 78),
    'search_body': (24, lambda g: g.search_row),
    'search_art': (0, 50),
    'search_title_y': (0, lambda g: g.search_body - g.search_title_h),
    'search_title24_y': (0, lambda g: g.search_body - g.search_title_h),
    'search_title_h': (20, lambda g: g.search_body),
    'search_meta_y': (0, lambda g: g.search_body - g.search_meta_h),
    'search_meta_h': (16, lambda g: g.search_body),
    'head': (0, 40),  # a short header at most under the bar
}
THEME_GEOM_OFF = 4  # offsetof(theme_t, geom), right after name so no field moves it; asserted in navigation.c; test/patch.py pokes it
THEME_MOTION_OFF = 8  # offsetof(theme_t, motion), right after geom; asserted in navigation.c; test/patch.py pokes it


def sets(t):
    """The sets theme t can name: the built-in ipod and those it declares."""
    return {**GEOMETRIES, **t['geoms']}


def check_set(g):
    """The first field of g, in Geometry order, outside its range: its message; else None."""
    for f in dataclasses.fields(Geometry)[1:]:
        v = getattr(g, f.name)
        lo, hi = (b(g) if callable(b) else b for b in GEOM_RANGES[f.name])
        if not lo <= v <= hi:
            return f'geometry.{f.name}: {v} outside {lo}..{hi}'
    return None


def declare(node, known):
    """One <geometry name> over its extends= set (default ipod), checked, as a Geometry; known: the sets it can name."""
    def err(message): fail(node.file, node.line, message)
    name = node.attrs['name']
    if not GEOM_NAME.fullmatch(name):
        err('geometry.name: expected [a-z][a-z0-9-]*, 1..24 bytes, not n')
    if name in known:
        err(f'geometry set {name} declared twice')
    ints = {}
    for k, text in node.attrs.items():
        if k in ('name', 'extends'):
            continue
        if k not in GEOM_RANGES:
            err(f'unknown key geometry.{k}')
        if not re.fullmatch('-?[0-9]+', text):
            err(f'geometry.{k}: expected an integer')
        ints[k] = int(text)
    base = node.attrs.get('extends', SET0.name)
    if base not in known:
        err(f'unknown geometry set "{base}"')
    g = dataclasses.replace(known[base], name=name, **ints)
    message = check_set(g)
    if message:
        err(message)
    return g


def geometry(t):
    """The set t boots: its <geometry set>."""
    return sets(t)[t['geom_set']]


def geometry_sets(t):
    """SET0 and the set t boots, each once: boot_values[]' rows."""
    found = list(dict.fromkeys([SET0, geometry(t)]))
    for g in found:
        v = immediate_values(g)
        for n, x in v.items():
            check(0 <= x < 0x8000, f'{g.name}: {n} {x} does not fit an immediate')
    return found


class ThemeError(Exception):
    pass


def fail(file, line, message) -> NoReturn:
    raise ThemeError(f'{file}:{line}: {message}')


@dataclasses.dataclass
class Node:
    tag: str
    attrs: dict
    children: list
    line: int
    file: str


# A strict XML subset: comments, elements with double-quoted lowercase attributes, and whitespace.
# WS, not \s, which also accepts \xa0 and other characters XML calls text.
WS = '[ \t\r\n]'
# Values exclude controls (etree folds \t\r\n to spaces) and comments '--' (etree rejects it).
TOKEN = re.compile(rf'<!--(?:(?!--).)*-->|<(/?)([A-Za-z][A-Za-z0-9]*)'
                   rf'((?:{WS}+[a-z0-9_.]+="[^"<\x00-\x1f]*")*){WS}*(/?)>|{WS}+', re.S)
ENTITIES = {'amp': '&', 'lt': '<', 'gt': '>', 'quot': '"'}


def tokenize(text, file):
    """(kind, tag, attrs, line) for each tag, kind 'open', 'empty' or 'close'."""
    tokens, pos = [], 0
    while pos < len(text):
        line = text.count('\n', 0, pos) + 1
        m = TOKEN.match(text, pos)
        if not m:
            rest = text[pos:]
            fail(file, line, 'unclosed comment' if rest.startswith('<!--') else
                 'malformed tag' if rest.startswith('<') else 'text between tags')
        pos = m.end()
        if m[2] is None:
            continue  # a comment or whitespace
        if m[1] and (m[3] or m[4]):
            fail(file, line, 'malformed tag')
        attrs = {}
        for name, value in re.findall(r'([a-z0-9_.]+)="([^"]*)"', m[3]):
            if name in attrs:
                fail(file, line, f'duplicate attribute {name}')
            if re.search(r'&(?!(?:amp|lt|gt|quot);)', value):
                fail(file, line, 'unknown entity')
            attrs[name] = re.sub(r'&(amp|lt|gt|quot);', lambda e: ENTITIES[e[1]], value)
        tokens.append(('close' if m[1] else 'empty' if m[4] else 'open', m[2], attrs, line))
    return tokens


def parse(text, file):
    """The root <theme format="1"> Node of a theme file's text."""
    root, stack = None, []
    for kind, tag, attrs, line in tokenize(text, file):
        if root and not stack:
            fail(file, line, 'more than one root element')
        if kind == 'close':
            if not stack or stack[-1].tag != tag:
                fail(file, line, f'mismatched </{tag}>')
            stack.pop()
            continue
        node = Node(tag, attrs, [], line, file)
        if root:
            stack[-1].children.append(node)
        elif tag != 'theme' or attrs.get('format') != '1':
            fail(file, line, 'root must be <theme format="1">')
        else:
            root = node
        if kind == 'open':
            stack.append(node)
    if stack:
        fail(file, stack[-1].line, f'unclosed <{stack[-1].tag}>')
    if not root:
        fail(file, 1, 'root must be <theme format="1">')
    return root


def load(path):
    """parse() a theme.xml, named <id>/theme.xml in errors."""
    file = f'{path.parent.name}/{path.name}'
    data = path.read_bytes()
    if len(data) > 32768:
        fail(file, 1, 'larger than 32 KB')
    try:
        text = data.decode()
    except UnicodeDecodeError:
        fail(file, 1, 'not UTF-8')
    return parse(text, file)


def check_tags(node):
    for c in node.children:
        if c.tag not in CHILDREN.get(node.tag, ()):
            fail(c.file, c.line, f'unknown element <{c.tag}>')
        check_tags(c)


def ranged(node, k, v):
    if not k.lo <= v <= k.hi:
        fail(node.file, node.line, f'{k.path}: {v} outside {k.lo}..{k.hi}')
    return v


def value(node, path, text):
    """SCHEMA[path]'s value for an attribute's text."""
    def err(message) -> NoReturn: fail(node.file, node.line, message)
    k = SCHEMA.get(path)
    if not k:
        err(f'unknown key {path}')
    # ponytail: a colour's 0 means unset (theme.h), so it has no black; a role needs #010101 until one wants a flag
    if k.type == 'color' and text.lower() == '#000000':
        err(f'{path}: #000000 reads as unset; use #010101')
    if k.field in ROLE_MACROS:
        err(f'{path} comes from stock/demo/offsets.inc')
    if k.type == 'bool':
        if text not in ('0', '1'):
            err(f'{path}: expected 0 or 1')
        v = int(text)
    elif k.type in ('easing', 'anim'):
        names = EASINGS if k.type == 'easing' else ANIMS
        if text not in names:
            err(f'{path}: {text} is not one of {", ".join(names)}')
        v = names.index(text)
    elif k.type == 'color':
        if not re.fullmatch('#[0-9a-fA-F]{6}', text):
            err(f'{path}: expected #rrggbb')
        v = int(text[1:], 16)
    elif k.type == 'stops':  # "#rrggbb N, ...": 2 to 13 stops (stops_t), N rising from 0 to 100
        stops = [re.fullmatch(r'#([0-9a-fA-F]{6}) ([0-9]{1,3})', s.strip()) for s in text.split(',')]
        if not all(stops):
            err(f'{path}: expected "#rrggbb N, ..."')
        v = tuple((int(m[2]), int(m[1], 16)) for m in stops if m)
        if not 2 <= len(v) <= 13:
            err(f'{path}: 2 to 13 stops')
        if v[0][0] != 0 or v[-1][0] != 100 or any(a[0] >= b[0] for a, b in zip(v, v[1:])):
            err(f'{path}: positions must rise from 0 to 100')
        return v
    else:
        if not re.fullmatch('-?[0-9]+', text):
            err(f'{path}: expected an integer')
        v = int(text)
    return ranged(node, k, v)


def resolve(root):
    """C field -> value for the theme: the defaults, then its body, then ROLE_MACROS."""
    def err(node, message): fail(node.file, node.line, message)
    a = root.attrs
    for k in a:
        if k not in ('format', 'id', 'name'):
            err(root, f'unknown key theme.{k}')
    tid = a.get('id', '')
    if not re.fullmatch('[a-z][a-z0-9_-]*', tid):
        err(root, 'id: expected [a-z][a-z0-9_-]*')
    if not 0 < len(a.get('name', '').encode()) <= 48 or re.search('[\x00-\x1f\x7f-\x9f]', a['name']):
        err(root, 'name: expected 1..48 bytes, no control characters')
    check_tags(root)
    t = {k.field: k.default for k in SCHEMA.values()}
    t.update(id=tid, name=a['name'], line=root.line, geoms={}, accent=None)
    for c in root.children:
        if c.tag == 'colorScheme':
            if t['accent'] is not None:
                err(c, 'one colorScheme')
            n = c.attrs.get('accent', '')
            if n not in ACCENT_NAMES:
                err(c, f'unknown accent {n}')
            t['accent'] = ACCENT_NAMES.index(n)
            for attr, text in c.attrs.items():
                if attr != 'accent':
                    t[SCHEMA[f'scheme.{attr}'].field] = value(c, f'scheme.{attr}', text)  # value() refuses an unknown key
        elif c.tag == 'geometry':
            if 'name' in c.attrs:
                g = declare(c, sets(t))
                t['geoms'][g.name] = g
                continue
            for k, text in c.attrs.items():
                if k != 'set':
                    err(c, f'unknown key geometry.{k}')
                if text not in sets(t):
                    err(c, f'unknown geometry set "{text}"')
                t['geom_set'] = text
        else:  # view
            v = c.attrs.get('name', '')
            if v not in VIEWS:
                err(c, f'unknown view {v}')
            for k in c.attrs:
                if k != 'name':
                    err(c, f'unknown key view.{k}')
            for e in c.children:
                el = f'{v}.{e.attrs.get("name", "")}'
                if el not in ELEMENTS:
                    err(e, f'unknown element {el}')
                for attr, text in e.attrs.items():
                    if attr != 'name':
                        t[SCHEMA[f'{el}.{attr}'].field] = value(e, f'{el}.{attr}', text)
    if t['accent'] is None:
        err(root, 'no colorScheme: its accent')
    for field, expr in ROLE_MACROS.items():
        t[field] = ranged(root, FIELDS[field], eval(expr, {'__builtins__': {}}, O))
    return t


def validate(t, name):
    """The whole-theme rules resolve() can't check per attribute."""
    def err(message) -> NoReturn: fail(name, t['line'], message)
    if 0 < t['toast_w'] <= 2 * 14:  # navigation.c toast_paint: its lines 14 px in from each side
        err(f"dialog.toast.w: {t['toast_w']} leaves its lines no room")
    if t['pane_glass'] and not t['pane_card']:  # coverflow.c home_card: the D is the card's shape
        err('home.pane.glass needs home.pane.card')
    for end in ('top', 'bottom') if t['sb_w'] else ():  # the thumb's round end gives its corner pixel to the glass
        y = t['sb_' + end]
        if corner_inset(y) > t['sb_right'] + 1:
            err(f'list.scrollbar: {end} {y} is under the glass (inset {corner_inset(y)} > right {t["sb_right"]} + 1)')
    if t['sb_w']:
        if t['sb_top'] >= t['sb_bottom']:
            err(f"list.scrollbar: top {t['sb_top']} is not above bottom {t['sb_bottom']}")
        if not t['sb_min']:
            err('list.scrollbar: no min')
        if not t['sb_thumb']:
            err('list.scrollbar: no thumb colour')
    g = geometry(t)  # the flat page's column, marks and card are painted (np_column.c) over the labels its set lays out
    if bool(g.np_flat) != bool(t['np_column']):
        err(f"set {g.name}'s np_flat needs playing.column.flat, and that key the set")
    for k in SCHEMA.values():  # every value, those from a default too (coverflow divides by some)
        if k.type not in ('set', 'stops') and not k.lo <= t[k.field] <= k.hi:
            err(f'{k.path}: {t[k.field]} outside {k.lo}..{k.hi}')
    shelf = t['cf.top'] + 160 + t['cf.reflect']  # 160: coverflow.c's ART_SIZE
    if shelf > t['cf.view_h']:
        err(f"coverflow.shelf: top + 160 + reflect = {shelf} exceeds {t['cf.view_h']}")
    near = 80 * math.sin(math.radians(t['cf.tilt']))  # half a side cover's width turned toward the eye
    if t['cf.eye'] + t['cf.z1'] <= near:
        err(f"coverflow.shelf: eye + z1 = {t['cf.eye'] + t['cf.z1']} doesn't clear 80 sin(tilt) = {near:.1f}")
    if t['cf.swing'] == 1:  # and all through a step: depth follows the turn, less lift at most a quarter's worth mid-way
        clear = t['cf.eye'] - max(0, 80 - t['cf.z1'] / math.sin(math.radians(t['cf.tilt']))) - t['cf.lift'] / 4
        if clear <= 0:
            err(f"coverflow.shelf: swing's near edge reaches the eye mid-step: eye - max(0, 80 - z1 / sin(tilt)) - lift / 4 = {clear:.1f}")
        rest = (t['cf.x1'] + 80 * math.cos(math.radians(t['cf.tilt']))) * t['cf.eye'] / (t['cf.eye'] + t['cf.z1'] - near)
        if rest >= 2048:  # pose()'s 1/16 px products stay in 32 bits below this
            err(f"coverflow.shelf: swing's near edge rests {rest:.0f} px out, past 2048")
    if t['cf.eye'] + t['cf.eye_turn'] > 2046:  # unproject's 1/16 px eye times a 16.16 cosine stays in 32 bits
        err(f"coverflow.shelf: eye + eye_turn = {t['cf.eye'] + t['cf.eye_turn']} exceeds 2046")
    if t['cf.thumb']:  # coverflow_wheel_poll, draw_row and the entry divide by these
        for a in ('ticks_turn', 'ticks_album', 'track', 'snap', 'spin', 'far_left', 'rate_up', 'rate_down', 'lead_ms', 'row_edge',
                  'enter_albums', 'slide_ms'):
            if not t[f'cf.{a}']:
                err(f'coverflow.shelf: thumb needs {a}')
        if t['cf.arch_span']:  # th_arch and arch_pose divide by these; a span under an album would break a step's turn
            for a in ('arch_in', 'arch_out', 'arch_tau'):
                if not t[f'cf.{a}']:
                    err(f'coverflow.shelf: arch_span needs {a}')
            if t['cf.arch_span'] < 100 or t['cf.arch_full'] <= t['cf.arch_at']:
                err('coverflow.shelf: arch_span must be an album (100) or more, and arch_full must pass arch_at')
        for lo, hi in (('fast_at', 'fast_full'), ('fast_at', 'jump_at'), ('fast_at', 'big_jump_at'), ('lead_from', 'lead_full'), ('row_from', 'row_full')):
            if t[f'cf.{hi}'] <= t[f'cf.{lo}']:
                err(f'coverflow.shelf: {hi} {t[f"cf.{hi}"]} must pass {lo} {t[f"cf.{lo}"]}')
        # The held row's covers on the screen, which entry_window's CF_WIDE must all draw: formed
        # and shrunk, row_out px apart, each the side pose()'s at row_flat (1 album at least: a
        # nearer one is mid-turn) narrowed by row_width
        sh, f, a = 1 - t['cf.row_shrink'] / 100, max(t['cf.row_flat'] / 100, 1), math.radians(t['cf.tilt'])
        x, z, eye = t['cf.x1'] + t['cf.xs'] * (f - 1), t['cf.z1'] + t['cf.zs'] * (f - 1), t['cf.eye']
        edge = [(x + u * math.cos(a)) * eye / (eye + z - u * math.sin(a)) for u in (80, -80)]  # project()'s
        w = (edge[0] - edge[1]) * (1 - t['cf.row_width'] / 100) * sh
        n = math.ceil((O['CF_VIEW_W'] + w) / (t['cf.row_out'] * sh)) if t['cf.row_out'] else math.inf
        if n > CF_WIDE:
            err(f"coverflow.shelf: row_out {t['cf.row_out']} puts {n} covers of the held row on the screen, past CF_WIDE {CF_WIDE}")
    for k in (*MOTION_WINDOW, *MOTION_WIDGET):
        if not k.startswith('coverflow_step') and EASINGS[t[f'motion.{k}.easing']] == 'follow':
            err(f'motion.{k}.easing: follow is only for coverflow_step and coverflow_step_fast')
    if t['cf.bright2'] > t['cf.bright1']:
        err(f'coverflow.shelf: bright2 {t["cf.bright2"]} exceeds bright1 {t["cf.bright1"]}')
    h = O['CF_NAME_H'] + O['CF_ARTIST_H']
    bar = geometry(t).bar
    if t['cf.view_h'] > 320 - bar:
        err(f"coverflow.shelf: view_h {t['cf.view_h']} exceeds the client height {320 - bar}")
    if t['cf.text_y'] + h > 320 - bar:
        err(f'coverflow.caption: text_y + {h} = {t["cf.text_y"] + h} exceeds the client height {320 - bar}')
    for box, y, h in (('title', t['page_cap_y'], t['page_cap_h']), ('detail', t['page_det_y'], t['page_det_h'])):
        if y + h > t['page_detail']:
            err(f"page.rows: {box} box ends at {y + h}, past the {t['page_detail']} px row")
    # a label draws nothing in a box shorter than its font
    for box, h, role in (('title_h', t['page_cap_h'], 'ROLE_TALL'), ('detail_h', t['page_det_h'], 'ROLE_META'), ('height', t['page_row'], 'ROLE_TITLE')):
        if h < t[f'font_px[{role}]']:
            err(f"page.rows.{box}: {h} is shorter than its {t[f'font_px[{role}]']} px font")


def builtin(path=ROOT/'assets/themes/tether/theme.xml'):
    """The theme at path, resolved and validated."""
    n = load(path)
    t = resolve(n)
    validate(t, n.file)
    if t['id'] != n.file.partition('/')[0]:
        fail(n.file, n.line, f'id {t["id"]} is not its folder name')
    return t


def stops_c(v):
    """A stops value's stops_t initialiser."""
    return '{0}' if not v else '{%d, {%s}, {%s}}' % (len(v), ', '.join(str(p) for p, _ in v), ', '.join(f'0x{c:06x}' for _, c in v))


def motion_fields(t):
    """theme_t.motion's rows and the recall and bump after them, as emit's (C field, value) pairs."""
    def hint(k):
        ms, anim, easing = (t[f'motion.{k}.{a}'] for a in ('ms', 'anim', 'easing'))
        tail = '' if EASINGS[easing] == 'cubic_out' else f',easing={EASINGS[easing]}'  # cubic_out: the window animator's own default
        h = f'{ANIMS[anim]}(duration={ms}{tail})'
        return 0 if not ms or k == 'page' and h == SLIDE else json.dumps(h)  # 0: the window keeps its asset hint, page's already being SLIDE
    return [*((f'motion[MOTION_{k.upper()}].hint', hint(k)) for k in MOTION_WINDOW),
            *((f'motion[MOTION_{k.upper()}].{a}', t[f'motion.{k}.{a}']) for k in MOTION_WIDGET for a in ('ms', 'easing')),
            ('recall_ms', t['recall_ms']), ('bump_px', t['bump_px'])]


def emit(t, out, redirects={}):
    """out/'themes.inc': the scheme and the theme theme_engine.c includes, then the boot tables;
    out/'themes.h': their enums and macros, which every file of tools/build.py's NAVIGATION reads.
    redirects: ui name -> bitmask of the sets with their own <set>_<name>.bin."""
    sets = geometry_sets(t)
    def gname(name): return f'GEOM_{name.upper().replace("-", "_")}'
    def c(k, v): return stops_c(v) if k.type == 'stops' else v
    lines = ['/* tools/theme.py wrote this from assets/themes/tether/theme.xml; edit that. */',
             f'#define ACCENT {t["accent"]} /* {ACCENT_NAMES[t["accent"]]}: its ACCENTS row */',
             f'static const scheme_t tether_scheme = {{ .tones = accents[ACCENT], .fill = 0x{t["fill"]:06x}, '
             f'.chevron = 0x{t["chevron"]:06x}, .muted = 0x{t["muted"]:06x} }};']
    # theme_t order: the live element fields, the scheme, then the 'open' fields.
    fields = [('name', json.dumps(t['name'])),
              *((k.field, c(k, t[k.field])) for k in SCHEMA.values() if k.cls == 'live' and view_attr(k.path)),
              ('scheme', '&tether_scheme'),
              *((k.field, t[k.field]) for k in SCHEMA.values() if k.cls == 'open'),
              ('geom', sets.index(geometry(t))), *motion_fields(t)]
    lines += ['const theme_t tether_theme = {', *(f'    .{k} = {v},' for k, v in fields), '};']
    for name, bits in redirects.items():
        check(not bits & 1, f'{name}: SET0 never redirects')
        check(len(name) + 1 + max(len(g.name) for g in sets) < 64, f'{name}: its set path exceeds ringnav_ui_load\'s 64 bytes')
    sites = [(int(a, 16), g['value']) for g in AUDIT['immediates'] if isinstance(g['value'], str) for a, _ in g['sites']]
    ui = [f'{{{json.dumps(n)}, {redirects[n]}}}' for n in sorted(redirects)] + ['{0, 0}']
    check(len(sets) <= 8, f'{len(sets)} geometry sets: ui_redirect_t.sets holds 8')
    lines += ['enum { ' + ', '.join(gname(g.name) for g in sets) + ', GEOM_N };',
              'enum { ' + ', '.join(f'G_{n.upper()}' for n in VALUE_NAMES) + ', G_N };',
              f'#define BOOT_SITES {len(sites)}', f'#define CLIENT_H_MAX {max(320 - g.bar for g in sets)}',
              # volatile: -Oz can't fold the initialisers, which theme_boot and test/patch.py read
              'const volatile unsigned short boot_values[GEOM_N][G_N] = {' + ', '.join(
                  '{' + ', '.join(str(immediate_values(g)[n]) for n in VALUE_NAMES) + '}' for g in sets) + '};',
              'enum { ' + ', '.join(f'V_{n.upper()}' for n in GEOM_VALS) + ', V_N };',
              # volatile as boot_values: test/patch.py pokes it
              'static const volatile short geom_vals[GEOM_N][V_N] = {' + ', '.join(
                  '{' + ', '.join(str(getattr(g, n)) for n in GEOM_VALS) + '}' for g in sets) + '};',
              f'#define THEME_GEOM_OFF {THEME_GEOM_OFF}',
              f'#define THEME_MOTION_OFF {THEME_MOTION_OFF}',
              'const boot_site_t boot_sites[BOOT_SITES] = {' + ', '.join(
                  f'{{{a:#x}, G_{v.upper()}}}' for a, v in sites) + '};',
              'const char *const geom_names[GEOM_N] = {' + ', '.join(json.dumps(g.name) for g in sets) + '};',
              'const volatile ui_redirect_t ui_redirects[] = {' + ', '.join(ui) + '};',
              '']
    names = [l for l in lines[1:] if l.startswith(('enum {', '#define '))]
    globals = ['extern ' + l.split(' = ')[0] + ';' for l in lines if l.startswith('const ')]  # theme_engine.c defines them
    (out/'themes.h').write_text('\n'.join([lines[0], *names, *globals, '']))
    (out/'themes.inc').write_text('\n'.join(l for l in lines if l not in names))
