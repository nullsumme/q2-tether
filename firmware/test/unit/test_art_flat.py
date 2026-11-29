"""tools/art.py: the flat look's images (FLAT_ART), drawn for a theme whose pages.own painter is flat."""
import functools
import os
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parents[2]/'tools'))
import art
import ipod
import theme
from test_art import QS_NAMES, pixels


@functools.cache
def flat():
    """The images of a theme like Modern but with flat pages, drawn once a session."""
    return art.images({**theme.builtins()[0], 'id': 'any-theme', 'painter[PAINT_PAGES]': art.FLAT})


@pytest.fixture(autouse=True)
def afresh():
    """As test_art's: mutmut's stats pass draws afresh in each test."""
    if os.environ.get('MUTANT_UNDER_TEST') == 'stats':
        for f in [flat, *(f for f in vars(art).values() if hasattr(f, 'cache_clear'))]:
            f.cache_clear()


def ink(name):
    """name's opaque pixels' colours and its alphas."""
    w, h, at = pixels(flat()[name])
    px = [at(x, y) for x in range(w) for y in range(h)]
    return {p[:3] for p in px if p[3]}, [p[3] for p in px]


def test_the_family_is_the_looks_not_the_themes():
    got = flat()
    assert set(got) == {'flat_' + n for n in (
        *(f'drop_{b}{k}' for b in QS_NAMES for k in ('', '_l')), 'drop_dim', 'drop_dim_l',
        *(f'drop_bright{k}' for k in ('', '_l', '_ql', '_qd')), 'msg_usb_l', 'msg_usb_d', 'msg_note_l', 'msg_note_d',
        'clock_face_l', 'clock_face_d', 'spk_quiet', 'spk_quiet_l', *(f'spk_loud{k}' for k in ('', '_l', '_ql', '_qd')),
        'pane_note', 'pane_note_l',
        *(f'np_{g}_{h}' for g in ('more', 'more_q', 'order', 'shuffle', 'repeat', 'repeat1', 'heart_on', 'heart_off') for h in 'ld'))}
    assert set(art.FLAT_BUTTONS) == set(art.QS_BUTTONS)  # the same stock names: QS_LIT says which are on
    for t in theme.builtins():  # no shipped theme draws them before its theme.xml says flat
        assert t['painter[PAINT_PAGES]'] & art.FLAT or not any(k.startswith('flat_') for k in art.images(t))
    classic = art.images(theme.builtins()[1])
    assert not any(k.startswith('flat_') for k in classic)
    assert set(art.images(theme.builtins()[2])) == set(art.flat_images())  # Modern: the flat look's alone


def test_classic_modern_draws_only_its_flat_row_icons():
    """Classic Modern's images are Classic's and the flat look's, the same bytes, and its pane's row icons flat (its pane
    follows the rows, coverflow.c pane_art), white and the ink, each the drawing Classic's gradient icon fills."""
    _, classic, modern, cm, _ = theme.builtins()
    got, known = art.images(cm), {**art.images(classic), **art.images(modern)}
    own = {f'flat_pane_icon_{n}{k}' for n in art.PANE_ICONS if n != 'note' for k in ('', '_l')}
    assert set(got) - set(known) == own and all(known[k] == v for k, v in got.items() if k not in own)
    assert set(art.flat_images()) <= set(got) and 'classic_light_chevron' in got
    for n in set(art.PANE_ICONS) - {'note'}:
        for k, ink in (('', (255, 255, 255)), ('_l', (0x1c, 0x1c, 0x1e))):
            w, h, at = pixels(got[f'flat_pane_icon_{n}{k}'])
            seen = {at(x, y) for x in range(w) for y in range(h)}
            assert (w, h) == art.ICON_BOX[2:] and {c[:3] for c in seen if c[3]} == {ink} and any(c[3] == 255 for c in seen)


@pytest.mark.parametrize('name, side', [('drop_wifi', 54), ('drop_dim', 24), ('drop_bright_qd', 30), ('msg_usb_d', 84), ('clock_face_l', 110)])
def test_each_image_is_its_square(name, side):
    w, h, _ = pixels(flat()['flat_' + name])
    assert (w, h) == (side, side)


@pytest.mark.parametrize('name, rgb', [('drop_wifi', 0xffffff), ('drop_sysset_l', 0x1c1c1e), ('drop_dim_l', 0x1c1c1e),
                                       ('drop_bright_ql', 0x6e6e73), ('drop_bright_qd', 0x98989d), ('msg_note_l', 0x1c1c1e),
                                       ('msg_usb_d', 0xffffff), ('spk_loud', 0xffffff), ('spk_quiet_l', 0x1c1c1e),
                                       ('spk_loud_qd', 0x98989d), ('pane_note', 0xffffff), ('pane_note_l', 0x1c1c1e),
                                       ('np_order_l', 0x1c1c1e), ('np_repeat1_d', 0xffffff), ('np_heart_on_l', 0x1c1c1e),
                                       ('np_heart_off_d', 0xffffff), ('np_more_q_l', 0x6e6e73), ('np_more_q_d', 0x98989d)])
def test_a_glyph_is_one_ink(name, rgb):
    colours, alphas = ink('flat_' + name)
    assert colours == {tuple(rgb.to_bytes(3, 'big'))} and max(alphas) == 255


def test_the_pane_s_note_is_on_classic_s_note_box():
    """note.svg's viewBox, as Classic's note: note_x and note_y place either alike."""
    assert pixels(flat()['flat_pane_note'])[:2] == pixels(art.images(theme.builtins()[1])['classic_light_note'])[:2] == art.NOTE_BOX[2:]


@pytest.mark.parametrize('half', 'ld')
def test_each_now_playing_state_reads_apart(half):
    """More, pressed or not, each play mode and the heart on and off: no two the same drawing, each 32 px square."""
    names = [f'flat_np_{g}_{half}' for g in ('more', 'order', 'shuffle', 'repeat', 'repeat1', 'heart_on', 'heart_off')]
    shapes = [tuple(p[3] > 128 for p in (pixels(flat()[n])[2](x, y) for x in range(32) for y in range(32))) for n in names]
    assert len(set(shapes)) == len(names) and all(pixels(flat()[n])[:2] == (32, 32) for n in names)
    assert sum(shapes[names.index(f'flat_np_heart_on_{half}')]) > sum(shapes[names.index(f'flat_np_heart_off_{half}')])  # filled


def test_a_disabled_button_is_dimmed_and_low_gain_is_the_smaller_wave():
    assert max(ink('flat_drop_highgaindisable')[1]) == round(255 * art.FLAT_DIM)
    def rows(name):
        w, h, at = pixels(flat()[name])
        return sum(any(at(x, y)[3] for x in range(w)) for y in range(h))
    assert rows('flat_drop_lowgain') < rows('flat_drop_highgain')


def test_a_glyph_sits_in_the_middle_and_the_gear_keeps_its_hole():
    for name in ('drop_wifi', 'drop_bt', 'drop_sysset', 'msg_note_d'):
        w, h, at = pixels(flat()['flat_' + name])
        xs = [x for x in range(w) for y in range(h) if at(x, y)[3] > 128]
        ys = [y for x in range(w) for y in range(h) if at(x, y)[3] > 128]
        assert abs((min(xs) + max(xs)) / 2 - w / 2) <= 2 and abs((min(ys) + max(ys)) / 2 - h / 2) <= 2, name
    assert pixels(flat()['flat_drop_sysset'])[2](27, 27)[3] == 0


def test_set_times_face_is_a_disc_with_quiet_numerals():
    for half, (rest, quiet) in art.CLOCK_FACE.items():
        w, h, at = pixels(flat()[f'flat_clock_face_{half}'])
        assert at(55, 55) == (*rest.to_bytes(3, 'big'), 255) and at(0, 0)[3] == 0
        assert (*quiet.to_bytes(3, 'big'), 255) in {at(x, y) for x in range(w) for y in range(h)}


@functools.cache
def tether():
    """Tether's images: the flat look's, its card pane's row icons, the Library's tiles and the header's back mark."""
    return art.images(next(t for t in theme.builtins() if t['id'] == 'tether'))


def test_tether_draws_card_icons_tiles_and_the_back_mark():
    got = tether()
    cards = {f'flat_card_{n}{k}' for n in art.CARD_ICONS for k in art.CARD_INK}
    tiles = {f'flat_tile_{n}' for n in art.TILES}
    pane = {f'flat_pane_icon_{n}{k}' for n in art.PANE_ICONS for k in ('', '_l')}
    marks = {f'flat_np_line_{n}{k}' for n in art.NP_LINES for k in art.FLAT_INK}
    qs = {f'flat_qs_{n}{k}' for n in art.QS_ICONS for k in art.QS_INK_LINE}
    sheet = {f'flat_sheet_{n}' for n in art.SHEET_ICONS} | {'flat_sheet_trash', 'flat_sheet_down'}
    vol = {f'flat_np_vol{k}' for k in art.FLAT_INK}
    chin = {f'flat_chin_down{k}' for k in art.CHIN_INK}
    assert {k for k in set(got) - set(art.flat_images()) - pane if k.startswith('flat_')} == cards | tiles | marks | qs | sheet | vol | chin | {'flat_head_back'}
    for n in art.CARD_ICONS:  # each a line drawing on clear, CARD_ICON square, in one ink per half
        for k, rgb in art.CARD_INK.items():
            w, h, at = pixels(got[f'flat_card_{n}{k}'])
            seen = {at(x, y) for x in range(w) for y in range(h)}
            assert (w, h) == (art.CARD_ICON,) * 2 and {c[:3] for c in seen if c[3]} == {tuple(rgb.to_bytes(3, 'big'))}
            assert any(c[3] == 255 for c in seen) and at(0, 0)[3] == 0
    w, h, at = pixels(got['flat_head_back'])
    assert (w, h) == art.HEAD_BACK_BOX[2:] and {at(x, y)[:3] for x in range(w) for y in range(h) if at(x, y)[3]} == {(0xa1, 0xa1, 0xa6)}
    assert at(1, 7)[3] == 255 and at(7, 7)[3] == 0  # the point at the left, open to the right


@pytest.mark.parametrize('k', sorted(art.CHIN_INK))
def test_tethers_chin_down_mark_is_a_quiet_v(k):
    w, h, at = pixels(tether()[f'flat_chin_down{k}'])
    assert (w, h) == art.SHEET_DOWN_BOX[2:] and {at(x, y)[:3] for x in range(w) for y in range(h) if at(x, y)[3]} == {tuple(art.CHIN_INK[k].to_bytes(3, 'big'))}
    assert at(4, 4)[3] == 255 and at(4, 0)[3] == 0  # the point at the foot, open at the top


def test_tethers_crown_sync_mark_is_stock_red():
    w, h, at = pixels(tether()['bar_sync_on'])
    assert (w, h) == (art.CROWN_ICON,) * 2 and {at(x, y)[:3] for x in range(w) for y in range(h) if at(x, y)[3]} == {(0xff, 0x14, 0x48)}


@pytest.mark.parametrize('name', sorted(art.NP_LINES))
def test_tethers_now_playing_marks_are_quiet_lines_or_stock_red(name):
    """Now Playing's marks (np_column.c): NP_LINE square line drawings, at NP_LINE_A in each half's ink, and on in stock's
    red, which the image hook turns the accent; the heart on is filled."""
    got = tether()
    for k, rgb in art.FLAT_INK.items():
        w, h, at = pixels(got[f'flat_np_line_{name}{k}'])
        seen = {at(x, y) for x in range(w) for y in range(h) if at(x, y)[3]}
        assert (w, h) == (art.NP_LINE,) * 2 and {c[:3] for c in seen} == {tuple(rgb.to_bytes(3, 'big'))}
        assert max(c[3] for c in seen) == round(255 * art.NP_LINE_A)
    w, h, at = pixels(got[f'np_line_{name}_on'])
    seen = {at(x, y) for x in range(w) for y in range(h) if at(x, y)[3]}
    assert {c[:3] for c in seen} == {tuple(ipod.inc('STOCK_RED').to_bytes(3, 'big'))} and max(c[3] for c in seen) == 255
    if name == 'heart':  # its middle: filled when on, open off
        assert at(11, 12)[3] == 255 and pixels(got['flat_np_line_heart'])[2](11, 12)[3] == 0


def test_tethers_volume_dial_has_a_quiet_speaker_in_each_half():
    """The dial's speaker (np_column.c): NP_VOL square, at NP_LINE_A in each half's ink, on clear."""
    for k, rgb in art.FLAT_INK.items():
        w, h, at = pixels(tether()[f'flat_np_vol{k}'])
        seen = {at(x, y) for x in range(w) for y in range(h) if at(x, y)[3]}
        assert (w, h) == (art.NP_VOL,) * 2 and {c[:3] for c in seen} == {tuple(rgb.to_bytes(3, 'big'))}
        assert max(c[3] for c in seen) == round(255 * art.NP_LINE_A) and at(0, 0)[3] == 0


def test_the_sheets_chin_points_down_in_t3():
    """The sheet's chin (queue_menu.c): a 9 x 6 `v` in t3 on clear, its point in the bottom middle."""
    w, h, at = pixels(tether()['flat_sheet_down'])
    assert (w, h) == art.SHEET_DOWN_BOX[2:]
    assert {at(x, y)[:3] for x in range(w) for y in range(h) if at(x, y)[3]} == {(0x6e, 0x6e, 0x73)}
    assert at(4, 4)[3] > 128 and at(4, 1)[3] == 0  # the point, and the open top above it


@pytest.mark.parametrize('name, size, inks', [*((n, art.QS_ICON, art.QS_INK_LINE) for n in art.QS_ICONS),
                                               *((n, art.SHEET_ICON, {'': art.SHEET_INK}) for n in art.SHEET_ICONS)])
def test_quick_settings_and_sheet_icons_are_line_drawings_in_each_ink(name, size, inks):
    """Quick Settings' tiles page draws each control's icon QS_ICON px in four inks; the hold sheet each option's
    SHEET_ICON px in t2: one ink on clear, solid somewhere, clear at the corner."""
    for k, rgb in inks.items():
        w, h, at = pixels(tether()[f'flat_{"qs" if size == art.QS_ICON else "sheet"}_{name}{k}'])
        seen = {at(x, y) for x in range(w) for y in range(h)}
        assert (w, h) == (size, size) and {c[:3] for c in seen if c[3]} == {tuple(rgb.to_bytes(3, 'big'))}
        assert any(c[3] == 255 for c in seen) and at(0, 0)[3] == 0


def test_the_sheets_tether_options_are_the_red_trash_and_the_accents_undo():
    """Remove at Next Sync's trash in the design's red, final; Keep After All's undo in stock's red, which the image hook
    turns the accent: each SHEET_ICON square, one ink on clear."""
    got = tether()
    for name, rgb in (('flat_sheet_trash', art.SHEET_RED), ('sheet_undo_on', ipod.inc('STOCK_RED'))):
        w, h, at = pixels(got[name])
        seen = {at(x, y) for x in range(w) for y in range(h)}
        assert (w, h) == (art.SHEET_ICON,) * 2 and {c[:3] for c in seen if c[3]} == {tuple(rgb.to_bytes(3, 'big'))}
        assert any(c[3] == 255 for c in seen) and at(0, 0)[3] == 0


@pytest.mark.parametrize('name', sorted(art.TILES))
def test_a_library_tile_is_its_colour_round_a_white_drawing(name):
    drawing, rgb = art.TILES[name]
    assert drawing in art.CARD_ICONS or drawing in art.TILE_DRAWINGS
    w, h, at = pixels(tether()[f'flat_tile_{name}'])
    assert (w, h) == (art.TILE, art.TILE)
    assert at(0, 0)[3] == 0 and at(art.TILE // 2, 1) == (*rgb.to_bytes(3, 'big'), 255)  # a round corner, a solid edge
    assert (255, 255, 255, 255) in {at(x, y) for x in range(w) for y in range(h)}  # the drawing, white on it
    inner = [at(x, y) for x in range(3) for y in range(art.TILE // 2 - 2, art.TILE // 2 + 2)]  # the margin round it
    assert all(p == (*rgb.to_bytes(3, 'big'), 255) for p in inner)


def test_the_card_icon_is_its_line_drawing():
    """card_icon draws line_icon's polygons, the 24 px drawing at CARD_ICON px from the corner."""
    ds = art.CARD_ICONS['songs']
    assert art.card_icon('songs', 0xffffff) == art.png(art.CARD_ICON, art.CARD_ICON, art.compose(
        (0, 0, art.CARD_ICON, art.CARD_ICON), [(art.line_icon(ds, art.CARD_ICON), lambda x, y: (0xffffff, 1))]))
    xs = [x for p in art.line_icon(('M0 0h24',), 12, 3) for x, _ in p]  # half size, 3 px in, its round ends past
    assert (min(xs), max(xs)) == pytest.approx((3 - art.CARD_STROKE / 4, 15 + art.CARD_STROKE / 4))
