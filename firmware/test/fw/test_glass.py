"""Tether's glass-native lists and bar (src/ui/theme/glass.c): a list page's list shows whole rows above list_end, the
chin's pill names the row after them, the wheel's scroll keeps rows whole, the crown's sync mark, and the bare crown
painted for the page under it."""
import ctypes as C
import struct

import pytest

from conftest import O, rgba, st  # noqa: F401  (st: the fixture)
from test_nav_paint import bitmaps  # noqa: F401  (the fixture)
from test_nav_paint import HEAD, TETHER_SET, World, Canvas, head_page, paint_bg, rect, system_bar, theme

ROW_HEIGHT, TABLE_ROWS, TABLE_TOP = O['ROW_HEIGHT'], O['TABLE_ROWS'], O['TABLE_TOP']
VIEW_CONTENT_H, SCROLL_Y, ROW_INDEX = O['VIEW_CONTENT_H'], O['SCROLL_Y'], O['ROW_INDEX']
BAND = 260 - 36  # list_end under the 36 px header
S1, T2 = 0x161618, 0xa1a1a6


@pytest.fixture
def world(fw):
    return World(fw)


def put(world, w, at, value):
    struct.pack_into('<i', world[w].block, at, value)


def table(fw, st, world, row=56, rows=10, top=0):
    """A list page's table: its client, the window's height under the header, ROW_HEIGHT rows from TABLE_TOP, each row
    a pooled widget titled by its index."""
    win, _, _ = head_page(fw, st, world)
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
    view = world.add(lst, 'view', 'scroll_view', box=(0, 0, 375, 296 - HEAD))  # the window's foot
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


def test_no_band_without_the_set_s_list_end_or_off_a_list(fw, st, world):
    client = table(fw, st, world)
    st('geom').value = 0  # SET0, before theme_boot writes Tether's
    assert fn(fw, 'glass_band', client) == 0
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
    """The card (96) and four tracks (46) fill 280 > the band (260 - 14): the card and three, the fourth named."""
    view = scroll(fw, st, world)
    clips, canvas = clip_paint(fw, world, view)
    assert clips[0] == (0, 0, 375, 234)
    assert [t for t, *_ in canvas.texts] == ['Track 4']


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


def bare(fw, st, world, page):
    """Tether's bare crown: the bar with its view_glass and the crown's sync mark off-screen, page in front."""
    theme(fw)
    st('geom').value = TETHER_SET
    bar = system_bar(fw, world)
    view = world.add(bar, 'view_glass', 'view', box=(0, 0, 375, 24))
    st('bar_crown', C.c_void_p).value = world.add(bar, 'view_sync', 'view', box=(-400, 0, 0, 0))
    win = world.window(page)
    fw.mock('canvas_set_clip_rect', lambda *_: 0)
    return view, win


def test_a_bare_crown_paints_a_list_page_s_ground_alone(fw, st, world):
    view, _ = bare(fw, st, world, 'albuminfo_page')
    canvas = Canvas(fw)
    paint_bg(fw, view, canvas)
    assert [f[:4] for f in canvas.fills] == [(0, 0, 375, 24)] and canvas.texts == []
    assert fw.fn('glass_bare', C.c_int)() == 1


def test_a_bare_crown_paints_the_top_of_a_list_page_s_head_pill(fw, st, world):
    """The pill from y 6 (list_head.c list_pill), its title the page's; the page paints its foot under the bar."""
    view, win = bare(fw, st, world, 'albuminfo_page')
    nav = world.add(win, 'view_navbar', box=(0, 0, 375, 50))
    world[nav].visible = 0
    world.add(nav, 'scrlabel_title', 'hscroll_label', box=(70, 0, 276, 50), text='Blue Train')
    world.add(win, 'list_view', 'list_view', box=(0, 14, 375, 282))
    canvas = Canvas(fw)
    paint_bg(fw, view, canvas)
    assert [f[:4] for f in canvas.fills][0] == (0, 0, 375, 24) and (109, 20, 157, 1) in [f[:4] for f in canvas.fills]
    assert [(t, r) for t, r, *_ in canvas.texts] == [('Blue Train', (151, 6, 101, 28))]


def test_a_bare_crown_paints_the_top_of_home_s_pane(fw, st, world):
    """The D from y 8 on the screen, as Home paints the rest of it under the bar."""
    view, _ = bare(fw, st, world, 'home_page')
    canvas = Canvas(fw)
    paint_bg(fw, view, canvas)
    rows = [f[:4] for f in canvas.fills]
    assert rows[0] == (0, 0, 375, 24) and (178, 100, 189, 1) in rows and not any(r[1] < 8 for r in rows[1:])


def test_a_bare_crown_puts_now_playing_s_battery_on_its_ground(fw, st, world):
    """The level centred on the bar, 4 px down, after the glyph (0% with no battery read)."""
    view, win = bare(fw, st, world, 'playing_page')
    st('np_win', C.c_void_p).value = win
    canvas = Canvas(fw)
    paint_bg(fw, view, canvas)
    assert [(t, r) for t, r, *_ in canvas.texts] == [('0%', (162 + 23 + 6, 4, 21, 16))]


def test_another_bar_paints_nothing_of_the_glass(fw, st, world):
    view, _ = bare(fw, st, world, 'albuminfo_page')
    st('bar_crown', C.c_void_p).value = 0
    canvas = Canvas(fw)
    paint_bg(fw, view, canvas)
    assert canvas.fills == [] and fw.fn('glass_bare', C.c_int)() == 0


def test_a_window_s_paint_paints_the_bar_again_when_it_shows_another_page(fw, st, world):
    """The frame after (a paint can't invalidate), and a tick for the minute and the battery; none when the bar
    already shows the page."""
    view, win = bare(fw, st, world, 'home_page')
    due, tick = (C.cast(getattr(fw.lib, f'glass__{n}'), C.c_void_p).value for n in ('bar_due', 'head_tick'))
    paint_bg(fw, win, Canvas(fw))
    mine = [(i + 1, fn) for i, (fn, _, _) in enumerate(world.timers) if fn in (due, tick)]
    assert {fn for _, fn in mine} == {due, tick}
    world.fire(next(i for i, fn in mine if fn == due))
    assert world.invalid[-1] == (world.nodes[view].parent, None)
    paint_bg(fw, view, Canvas(fw))  # the bar shows Home now
    world.timers.clear()
    paint_bg(fw, win, Canvas(fw))
    assert [fn for fn, _, _ in world.timers if fn in (due, tick)] == []


def battery(world, st, bar, image, level):
    """The bar's battery as stock writes it: its icon's image and its label's "71%"."""
    st('bar_icon', C.c_void_p).value = world.add(bar, 'img_battery', 'image', box=(-400, 0, 22, 12), image=image)
    st('bar_pct', C.c_void_p).value = world.add(bar, 'label_battery', 'label', box=(-400, 0, 40, 24), text=f'{level}%')


@pytest.mark.parametrize('image, level, color', [('bar_charge', 71, 0x3ccf7c), ('bar_lowcharge', 12, 0xff6b61)])
def test_the_head_line_greens_a_charge_and_reds_a_low_battery(fw, st, world, image, level, color):
    view, win = bare(fw, st, world, 'playing_page')
    st('np_win', C.c_void_p).value = win
    battery(world, st, world.nodes[view].parent, image, level)
    canvas = Canvas(fw)
    paint_bg(fw, view, canvas)
    (text, _, ink, _), = canvas.texts
    assert text == f'{level}%' and ink == rgba(color)


def test_the_head_line_carries_the_time_and_what_is_on(fw, st, world):
    """With the time first, bold, and every mark: the heart left of the battery and the play mode's right."""
    view, _ = bare(fw, st, world, 'home_page')
    bar = world.nodes[view].parent
    world.add(bar, 'label_clock', 'hscroll_label', box=(-400, 0, 80, 24), text='14:32')
    canvas = Canvas(fw)
    head = fw.fn('glass_head', None, C.c_void_p, C.c_void_p, C.c_int, C.c_int, C.c_uint, C.c_int, C.c_uint)
    for marks in (1 | 2, 4, 8, 0):
        head(canvas.p, bar, 187, 12, 0x161618, 1, marks)
    assert [t for t, *_ in canvas.texts] == ['14:32', '0%'] * 4
    assert [n for n, _ in canvas.arts] == ['np_hint_heart_on', 'np_hint_shuffle_on', 'np_hint_repeat_on', 'np_hint_repeat1_on']


def test_the_tick_paints_home_s_head_line_and_the_bar_when_the_battery_changes(fw, st, world):
    view, win = bare(fw, st, world, 'home_page')
    bar = world.nodes[view].parent
    battery(world, st, bar, 'bar_full', 80)
    tick = C.cast(getattr(fw.lib, 'glass__head_tick'), C.c_void_p).value
    paint_bg(fw, view, Canvas(fw))
    i = next(i + 1 for i, (fn, _, _) in enumerate(world.timers) if fn == tick)
    world.invalid.clear()
    assert world.fire(i) == 8 and world.invalid == []  # nothing changed: nothing painted
    world.set_text(st('bar_pct', C.c_void_p).value, '79%')
    assert world.fire(i) == 8 and world.invalid == [(win, (178, 0, 189, 16))]
    st('bar_crown', C.c_void_p).value = 0
    assert world.fire(i) == 0  # no bare crown: the tick ends


# The settings kit (design/tether-settings.html): the switch, a row's value at its right, its choices as a segmented
# capsule, a section's label row.

def test_stock_s_switch_images_load_as_the_kit_s_capsule(fw, bitmaps):
    from test_nav_paint import fill, image_add, OPAQUE
    theme(fw)
    lit = fw.fn('flat_on', C.c_uint)()
    for name, knob, ground in ((b'switch_on', 33, lit), (b'switch_off', 17, 0x36363b)):
        bm = bitmaps(fw, fill(50, 30, (0, 0, 0, 0)), flags=OPAQUE)
        image_add(fw, name, bm)
        rows = bm.rows()
        assert rows[15][knob][:3] == (255, 255, 255) and rows[15][knob][3] == 255  # the knob, at the end that says which
        other = 50 - knob
        assert rows[15][other][:3] == ((ground >> 16) & 255, (ground >> 8) & 255, ground & 255)
        assert rows[0][0][3] == rows[2][25][3] == rows[3][5][3] == 0 and rows[3][25][3] == 255  # 24 high from y 3, ends round
        assert not bm.flags & OPAQUE


def test_stock_s_gain_images_load_as_the_capsule_with_their_letter(fw, bitmaps):
    from test_nav_paint import fill, image_add, OPAQUE
    theme(fw)
    lit = fw.fn('flat_on', C.c_uint)()
    for name, knob, ground, letter in ((b'gain_high', 33, lit, 14), (b'gain_low', 17, 0x36363b, 30)):
        bm = bitmaps(fw, fill(50, 50, (0, 0, 0, 0)), flags=OPAQUE)
        image_add(fw, name, bm)
        rows = bm.rows()
        assert rows[25][knob][:3] == (255, 255, 255)  # the knob, at the end that says which
        g = ((ground >> 16) & 255, (ground >> 8) & 255, ground & 255)
        assert rows[20][letter][:3] == (255, 255, 255) and rows[20][letter + 2][:3] == g  # the letter's stem, white
        assert rows[29][letter + 4][:3] == (255, 255, 255)  # L's foot, H's right stem
        assert rows[24][letter + 3][:3] == ((255, 255, 255) if name == b'gain_high' else g)  # H's bar
        assert not bm.flags & OPAQUE


def settings_row(fw, st, world, text, segs=None, section=None):
    """A settings list's row (settings_list: its default item height the set's row) holding a label of text."""
    theme(fw)
    st('geom').value = TETHER_SET
    win = world.window('display_page')
    lst = world.add(win, 'list_view', 'list_view', box=(0, 14, 375, 282))
    put(world, lst, O['LIST_DEFAULT_ITEM_HEIGHT'], 52)  # Tether's set_row
    view = world.add(lst, 'scroll_view', 'scroll_view', box=(0, 0, 375, 282))
    item = world.add(view, 'row', 'list_item', box=(0, 0, 375, 52))
    button = world.add(item, 'button', 'button', box=(20, 0, 335, 52))
    label = world.add(button, 'label', 'hscroll_label', box=(72, 0, 260, 52), text=text)
    if segs:
        world[label].props['_segs'] = segs
    if section:
        sec = world.add(view, 'sec', 'list_item', box=(0, 52, 375, 30))
        world[sec].props['_section'] = section
        return label, sec
    return label, None


def widget_paint(fw, w):
    canvas = Canvas(fw)
    spaced = []
    fw.mock('canvas_draw_text', lambda c, s, n, x, y, *_: spaced.append((n, C.c_int(x).value, C.c_int(y).value)))
    fw.fn('ringnav_paint', C.c_int, C.c_void_p, C.c_void_p)(w, canvas.p)
    return canvas, spaced


def test_a_settings_row_s_name_and_value_split_the_label(fw, st, world):
    label, _ = settings_row(fw, st, world, 'Artist Album Order: Year')
    assert fw.fn('value_label', C.c_int, C.c_void_p)(label) == 18
    canvas, _ = widget_paint(fw, label)
    (name, nr, nc, nf), (value, vr, vc, vf) = sorted(canvas.texts, key=lambda t: t[1][0])
    # from stock's 2 px margin, where a plain row's title starts
    assert (name, nr[0], nf) == ('Artist Album Order', 2, (None, 16)) and nc == rgba(0xf5f5f7)
    assert (value, vr[0] + vr[2], vf, vc) == ('Year', 260, (None, 13), rgba(0xa1a1a6))  # at the label's right end, t2
    plain, _ = settings_row(fw, st, World(fw), 'Gapless')
    assert fw.fn('value_label', C.c_int, C.c_void_p)(plain) == 0


def test_a_row_s_choices_draw_as_a_segmented_capsule_the_chosen_one_lit(fw, st, world):
    label, _ = settings_row(fw, st, world, 'Artist Album Order: A–Z', segs='Year\x1fA–Z')
    canvas, _ = widget_paint(fw, label)
    words = sorted((t, r[0], f) for t, r, c, f in canvas.texts if f == ('bold', 12))
    assert [w for w, _, _ in words] == ['A–Z', 'Year'] and all(x > 130 for _, x, _ in words)
    lit = [f for f in canvas.fills if f[4] == rgba(0x36363b)]
    assert lit and min(f[0] for f in lit) > [x for w, x, _ in words if w == 'Year'][0]  # A–Z's, after Year's


def test_a_section_label_row_names_its_section_in_capitals(fw, st, world):
    _, sec = settings_row(fw, st, world, 'Gain: High', section='Level')
    _, spaced = widget_paint(fw, sec)
    assert spaced and all(y == 30 - 6 - 12 for _, _, y in spaced) and min(x for _, x, _ in spaced) == 22
