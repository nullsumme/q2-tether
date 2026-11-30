"""tools/art.py: the drawing primitives and the theme images it draws from Tether's values."""
import math
import os
import pathlib
import re
import struct
import sys
import zlib

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parents[2]/'tools'))
import art
import theme


@pytest.fixture(autouse=True)
def afresh():
    """mutmut's stats pass gives a test the art.py functions it calls: there each test draws afresh, with no cache an
    earlier test filled. Anywhere else, one drawing."""
    if os.environ.get('MUTANT_UNDER_TEST') == 'stats':
        for f in [f for f in vars(art).values() if hasattr(f, 'cache_clear')]:
            f.cache_clear()


def pixels(data):
    w, h = struct.unpack('>II', data[16:24])
    idat = data.index(b'IDAT')
    raw = zlib.decompress(data[idat + 4:idat + 4 + struct.unpack('>I', data[idat - 4:idat])[0]])
    return w, h, lambda x, y: tuple(raw[y * (4 * w + 1) + 1 + 4 * x + i] for i in range(4))


def test_the_pane_icons_fit_their_box_and_keep_their_holes():
    got = art.images(theme.builtin())
    for name, side in (('pane_icon_folder', 96), ('pane_icon_stack', 96), ('pane_icon_game', 96), ('pane_icon_gear', 96), ('pane_note', 100)):
        w, h, at = pixels(got[f'flat_{name}'])
        assert w == side
        ink = [(x, y) for x in range(w) for y in range(h) if at(x, y)[3]]
        xs, ys = [p[0] for p in ink], [p[1] for p in ink]
        if name != 'pane_note':  # 92 px on its longer side, centred on (278, 124)
            assert max(max(xs) - min(xs), max(ys) - min(ys)) in range(91, 96), name
            assert abs((min(xs) + max(xs)) / 2 + 230 - 278) <= 1 and abs((min(ys) + max(ys)) / 2 + 76 - 124) <= 1, name
    x, y = 278 - 230, 124 - 76
    assert pixels(got['flat_pane_icon_gear'])[2](x, y)[3] == 0  # the gear's hole, even-odd
    assert pixels(got['flat_pane_icon_folder'])[2](x, y)[3] > 0
    assert pixels(got['flat_pane_icon_folder'])[2](x, y)[:3] == (255, 255, 255)


def test_laid_leaves_a_pixel_a_clear_paint_covers():
    red = lambda x, y: (0xff0000, 1)
    clear = lambda x, y: (0x00ff00, 0)
    assert art.laid(2, 1, [([1, 1], clear)]) == bytes(8)  # on nothing: nothing
    assert art.laid(2, 1, [([1, 0], red), ([1, 1], clear)]) == bytes((255, 0, 0, 255, 0, 0, 0, 0))  # on red: red


def test_images_are_the_flat_looks_and_what_tethers_values_add():
    """Each set of Tether's own images comes with the value that paints them: without those, the flat look's and the
    Quick Settings tiles' icons alone."""
    t = {**theme.builtin(), 'geoms': {}, **dict.fromkeys(('pane_icon_x', 'pane_card', 'np_column', 'lib_tiles', 'chin_top', 'hold_sheet'), 0)}
    assert set(art.images(t)) == set(art.flat_images()) | {f'flat_qs_{n}{k}' for n in art.QS_ICONS for k in art.QS_INK_LINE}


def test_path_reads_arcs_and_further_subpaths():
    polys = art.path('M0 0H10V10H0ZM20 0H30V10H20Z')
    assert len(polys) == 2 and polys[1][0] == (20, 0)
    arc = art.path('M0 0A5 5 0 1 1 10 0Z')[0]
    assert min(y for _, y in arc) >= -5.01 and max(abs(x - 5) for x, _ in arc) <= 5.01 and len(arc) > 40
    assert art.coverage([[(0, 0), (2, 0), (2, 2), (0, 2)]], (0, 0, 3, 1)) == [1.0, 1.0, 0.0]
    # a span inside another adds nothing: the union, not a sum
    assert art.coverage([[(0, 0), (3, 0), (3, 1), (0, 1)], [(1, 0), (1.5, 0), (1.5, 1), (1, 1)]], (0, 0, 3, 1)) == [1.0, 1.0, 1.0]


def test_coverage_counts_the_sub_rows_each_polygon_crosses():
    rect = lambda x0, y0, x1, y1: [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    ring = [*rect(1, 2, 7, 3), (1, 2), *rect(3, 2.25, 5, 2.75), (3, 2.25)]  # one polygon: its hole joined by a seam walked twice
    polys = [rect(.5, .0625, 5.25, .5625), rect(-1, 1, 4, 2), rect(2.25, 1, 2.75, 2), rect(4.25, 1, 4.75, 2), ring, rect(0, 5, 8, 6)]
    assert art.coverage(polys, (0, 0, 8, 3)) == [
        .25, .5, .5, .5, .5, .125, 0, 0,  # half the sub-rows, from the one at the shape's top (y 1/16); the ends in part
        1, 1, 1, 1, .5, 0, 0, 0,  # cut at the box; a span inside the union adds nothing, one within a pixel after it does
        0, 1, 1, .5, .5, 1, 1, 0]  # even-odd: the hole clear in its half of the sub-rows; the shape off the box, nothing


@pytest.mark.parametrize('rx, ry, sweep', [(1, 1, 1), (1, 2, 1), (2, 1, 0)])
def test_path_arc_too_small_for_its_chord_grows_to_fit(rx, ry, sweep):
    # SVG's rule (F.6.6): radii that can't span the ends scale up, in proportion, until they just do: half an
    # ellipse about the chord's middle, on the side sweep says (1: the positive angles, up in SVG's y-down space)
    arc, = art.path(f'M0 0A{rx} {ry} 0 0 {sweep} 10 0')
    rx, ry = 5, 5 * ry / rx  # the chord is 10 along x
    assert math.dist(arc[-1], (10, 0)) < 1e-9
    assert all(abs(((x - 5) / rx)**2 + (y / ry)**2 - 1) < 1e-9 for x, y in arc)
    assert all(y * (1 if sweep else -1) < 1e-9 for _, y in arc) and abs(max(abs(y) for _, y in arc) - ry) < 1e-9


def test_every_literal_corner_radius_is_in_the_table():
    source = ''.join(p.read_text() for p in sorted((pathlib.Path(__file__).parents[2] / 'src').rglob('*.c'), key=lambda p: p.name))
    def literal(names):
        return {int(r) for r in re.findall(rf'(?:{names})\([^;]*?,\s*(\d+)(?:,[^;]*?)?\);', source)}
    radii = literal('paint_round_rows|round_row|row_below|inset_top|round_ring')
    assert radii and radii <= set(art.CORNERS)
    assert {r - 1 for r in literal('round_ring')} <= set(art.CORNERS)  # a ring reads its radius less one too


def test_the_round_corners_cover_their_arcs():
    for r in art.CORNERS:
        cover = art.corner_cover(r)
        assert len(cover) == r * r and cover == bytes(cover[x * r + y] for y in range(r) for x in range(r))  # about its diagonal
        assert cover[0] == {2: 81, 3: 6}.get(r, 0) and cover[-1] == 255  # the small corners' outer pixels keep some cover
        drawn = art.coverage(art.path(art.circle(r, r, r)), (0, 0, r, r))  # the images' own corners: a circle's quarter
        for y in range(r):
            for x in range(r):
                assert abs(cover[y * r + x] - drawn[y * r + x] * 255) <= 16, (r, x, y)  # their sampling apart
    assert all(f'[{r}] = ' in art.corner_table() for r in art.CORNERS)
