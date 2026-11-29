"""Tether's glass-native lists and bar (src/ui/theme/glass.c): a list page's list shows whole rows above list_end, the
chin's pill names the row after them, the wheel's scroll keeps rows whole, and the crown's sync mark."""
import ctypes as C
import struct

import pytest

from conftest import O, rgba, st  # noqa: F401  (st: the fixture)
from test_nav_paint import TETHER, MINIMAL, World, Canvas, head_page, paint_bg, rect, theme

ROW_HEIGHT, TABLE_ROWS, TABLE_TOP = O['ROW_HEIGHT'], O['TABLE_ROWS'], O['TABLE_TOP']
VIEW_CONTENT_H, SCROLL_Y, ROW_INDEX = O['VIEW_CONTENT_H'], O['SCROLL_Y'], O['ROW_INDEX']
BAND = 260 - 36  # list_end under the 36 px header
S1, T2 = 0x161618, 0xa1a1a6


@pytest.fixture
def world(fw):
    return World(fw)


def put(world, w, at, value):
    struct.pack_into('<i', world[w].block, at, value)


def table(fw, st, world, t=TETHER, row=56, rows=10, top=0):
    """A list page's table: its client, the window's height under the header, ROW_HEIGHT rows from TABLE_TOP, each row
    a pooled widget titled by its index."""
    win, _, _ = head_page(fw, st, world, t)
    view = world.add(win, 'table_view', 'table_view', box=(0, 36, 375, 260))
    client = world.add(view, 'client', 'table_client', box=(0, 0, 375, 260))
    put(world, client, ROW_HEIGHT, row)
    put(world, client, TABLE_ROWS, rows)
    put(world, client, TABLE_TOP, top)
    for i in range(top // row, min(rows, (top + 260) // row + 1)):
        r = world.add(client, f'row{i}', 'table_row', box=(0, i * row - top, 375, row))
        put(world, r, ROW_INDEX, i)
        world.add(r, 'title', 'hscroll_label', box=(72, 6, 260, 24), text=f'Song {i}')
    return client


def scroll(fw, st, world, rows=(96, 46, 46, 46, 46)):
    """A list page's scroll view: its rows' heights, the first an album's card, painted on the view, no child."""
    _, _, view = head_page(fw, st, world)
    lst = world.nodes[view].parent
    world[lst].children.remove(view)
    view = world.add(lst, 'view', 'scroll_view', box=(0, 0, 375, 260))
    y = 0
    for i, h in enumerate(rows):
        if i:
            row = world.add(view, f'row{i}', 'list_item', box=(0, y, 375, h))
            world.add(row, 'title', 'hscroll_label', box=(54, 0, 240, h), text=f'Track {i}')
        y += h
    put(world, view, VIEW_CONTENT_H, y)
    return view


def fn(fw, name, *args):
    return fw.fn(name, C.c_int, *[C.c_void_p] + [C.c_int] * (len(args) - 1))(*args)


def test_a_tether_list_page_s_band_ends_at_list_end(fw, st, world):
    assert fn(fw, 'glass_band', table(fw, st, world)) == BAND


def test_no_band_without_the_chin_or_off_a_list(fw, st, world):
    assert fn(fw, 'glass_band', table(fw, st, world, t=MINIMAL)) == 0
    assert fn(fw, 'glass_band', world.add(world.window('page'), 'v', 'scroll_view')) == 0


@pytest.mark.parametrize('y, at, near', [(0, 0, 0), (-5, 0, 0), (56, 56, 56), (60, 112, 56), (100, 112, 112),
                                         (600, 560, 560)])
def test_a_table_s_rows_meet_every_row_height(fw, st, world, y, at, near):
    client = table(fw, st, world)
    assert (fn(fw, 'glass_row_at', client, y), fn(fw, 'glass_row_near', client, y)) == (at, near)


@pytest.mark.parametrize('y, at, near', [(50, 96, 96), (100, 142, 96), (150, 188, 142), (300, 280, 280)])
def test_a_scroll_view_s_rows_are_its_children_and_the_card_heading_them(fw, st, world, y, at, near):
    view = scroll(fw, st, world)
    assert (fn(fw, 'glass_row_at', view, y), fn(fw, 'glass_row_near', view, y)) == (at, near)


def clip_paint(fw, world, w):
    """w's paint: (the clips set, in order; the canvas, chin painted)"""
    canvas, clips = Canvas(fw), []
    fw.mock('canvas_set_clip_rect', lambda c, r, *_: clips.append(rect(r)))
    paint_bg(fw, w, canvas)
    fw.fn('glass_chin', None, C.c_void_p, C.c_void_p)(w, canvas.p)
    return clips, canvas


def test_a_list_at_rest_draws_its_whole_rows_and_names_the_next_in_the_pill(fw, st, world):
    """Rows of 52 from the top: four whole ones (208 px), the clip their band; the fifth named under it."""
    client = table(fw, st, world, row=52)
    clips, canvas = clip_paint(fw, world, client)
    assert clips[0] == (0, 0, 375, 208) and clips[-1] == (0, 0, 375, 480)  # the canvas's own back for the pill
    (box, color, r), = canvas.rounded
    assert box == ((375 - 103) // 2, 288, 103, 26) and color == rgba(S1) and r == 13  # 13 + 9 + 7 + 61 (6 chars) + 13
    assert [(t, c) for t, _, c, _ in canvas.texts] == [('Song 4', rgba(T2))]
    assert canvas.art('flat_chin_down') == [(box[0] + 13, 288 + 10, 20, 10)]


def test_the_last_rows_have_no_pill(fw, st, world):
    client = table(fw, st, world, rows=4)
    _, canvas = clip_paint(fw, world, client)
    assert not canvas.rounded and not canvas.texts


def test_the_playing_row_is_named_in_the_accent_without_its_mark(fw, st, world):
    client = table(fw, st, world)
    title = world.find(world.find(client, 'row4'), 'title')
    world[title].text, world[title].props['style'] = '▶ Breakwater', 's_scrlabel_red24l'
    _, canvas = clip_paint(fw, world, client)
    (text, _, color, font), = canvas.texts
    assert text == 'Breakwater' and color != rgba(T2) and font == (None, 13)


def test_a_long_title_is_cut_to_the_pill_s_widest(fw, st, world):
    client = table(fw, st, world)
    world[world.find(world.find(client, 'row4'), 'title')].text = 'x' * 40
    _, canvas = clip_paint(fw, world, client)
    ((_, _, w, _), _, _), = canvas.rounded
    (text, _, _, _), = canvas.texts
    assert w <= 220 and text.endswith('…')


def test_an_album_s_card_is_a_whole_row(fw, st, world):
    """The card (96) and three tracks (46) fill 234 > the band: the card and two, the third named."""
    view = scroll(fw, st, world)
    clips, canvas = clip_paint(fw, world, view)
    assert clips[0] == (0, 0, 375, 188)
    assert [t for t, *_ in canvas.texts] == ['Track 3']


def test_a_list_under_a_finger_clips_at_the_band(fw, st, world):
    client = table(fw, st, world, row=52, top=30)
    fw.mock('window_manager_get_pointer_pressed', lambda *_: 1)
    clips, _ = clip_paint(fw, world, client)
    assert clips[0] == (0, 0, 375, BAND)


def test_another_widget_keeps_its_clip(fw, st, world):
    clips, canvas = clip_paint(fw, world, world.add(world.window('page'), 'v', 'view'))
    assert clips == [] and not canvas.rounded


def test_the_crown_s_sync_mark_hides_while_the_link_is_off(fw, st, world):
    bar = world.add(world.window('system_bar', top=False), 'view_left', 'view', box=(0, 0, 162, 24))
    mark = world.add(bar, 'view_sync', 'view', box=(0, 0, 0, 0))
    st('bar_crown', C.c_void_p).value = mark
    world[mark].visible = 1
    fw.fn('bar_crown_sync', None)()
    assert not world[mark].visible
    fw.fn('bar_crown_poll', None)()  # the link's state unchanged: no repaint
    assert world.invalid == []


def test_the_crown_s_sync_mark_paints_its_icon(fw, st, world):
    mark = world.add(world.window('system_bar', top=False), 'view_sync', 'view', box=(0, 0, 13, 24))
    canvas = Canvas(fw)
    fw.fn('bar_crown_paint', None, C.c_void_p, C.c_void_p)(mark, canvas.p)
    assert canvas.art('bar_sync_on') == [(0, (24 - 13) // 2, 20, 10)]
