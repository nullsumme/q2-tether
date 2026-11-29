"""The flat look's own pages (pages.own painter flat, Modern's): Quick Settings' page, buttons and brightness bar,
src/ui/theme/flat.c's colours and bar, and its images through the image hook. Classic's are test_nav_paint's."""
import calendar
import ctypes as C
import struct

import pytest

from conftest import O, Config, rgba
from test_nav_paint import (ACCENTS, GRAPHITE, ICONS, LABELS, MODERN, PAPER, RED, RED_PX, TIDAL, WHITE, Canvas, bitmaps,
                            channels, fill_props, image_add, layout, luma, paint_bg, quick_window, rgb_of, scheme, scrub,
                            SLIDER_PAGES, SLIDERS, USB_LUN, Files, added, count, inside, msg_paint, named, poll,
                            whole, on_page, slider_scrub, slider_paint, ui_load, NUMBERS, slider_page, scan_dialog, usb_page,
                            st, stock_h, theme, vol_paint, volume, world)  # noqa: F401 (fixtures, by name)
from test_nav_painters import Quick as QuickInit
from test_nav_paint import World, quick_page as paint_quick_page
import test_nav_loop as loop
from test_nav_loop import SELECTOR_INDEX, keys, stock_bytes  # noqa: F401 (fixtures, by name)
from test_nav_display_library import POINTER_MOVE, SLIDE_PX, QuickPage, Stock, Ui, pressdown
MODERN_ACCENTS = [0, 1, 2, 3, 4, 5, 6, 8]  # Modern's colorSchemes, by ACCENT


def mix(a, b):
    """Halfway from a to b, per channel, as theme_engine.c's mix(a, b, 1, 2)."""
    return sum(((a >> s & 255) + (b >> s & 255)) // 2 << s for s in (0, 8, 16))


def flip(fw, c):
    return fw.fn('flip', C.c_uint, C.c_uint)(c)


def bright(fw, c):
    return fw.fn('bright_tone', C.c_int, C.c_uint)(c)


@pytest.mark.parametrize('accent', MODERN_ACCENTS)
@pytest.mark.parametrize('light', ['0', '1'])
def test_what_is_on_is_modern_s_selection_bar(fw, accent, light):
    """The bar's middle row, its top and bottom tones halfway, final: flipped in the light half as the bar's ink is.
    Graphite's bar, a grey like a button at rest, gives way to its silver red tone."""
    theme(fw, MODERN, LIGHT=light, ACCENT=str(accent))
    want = ACCENTS[accent][RED] if accent == GRAPHITE else mix(ACCENTS[accent][0], ACCENTS[accent][1])
    assert fw.fn('flat_on', C.c_uint)() == (flip(fw, want) if light == '1' else want)


@pytest.mark.parametrize('light, paper', [('0', 0), ('1', PAPER * 0x010101)])
def test_a_flat_page_s_ground_is_the_half_s_paper(fw, light, paper):
    theme(fw, MODERN, LIGHT=light)
    assert fw.fn('flat_page', C.c_uint)() == paper


def quick_page(fw, world, images, light='0', pressed=None, **config):
    return paint_quick_page(fw, world, images, light, pressed, number=MODERN, size=54, **config)


def face(canvas, icon_box, row=27):
    """A quick button's disc, over its icon's box, on one of its rows: its colour there, the row's widest fill."""
    x, y, w, _ = icon_box
    return max((fw_, c) for fx, fy, fw_, h, c in canvas.fills if (fy, h) == (y + row, 1) and x <= fx and fx + fw_ <= x + w)[1]


def grey(color):
    r, g, b = channels(rgb_of(color))
    return max(r, g, b) - min(r, g, b) <= 4


@pytest.mark.parametrize('light', ['0', '1'])
def test_the_quick_page_is_the_paper_under_two_cards(fw, world, light):
    win, _, canvas = quick_page(fw, world, {}, light=light)
    ground = canvas.fills[0]
    assert ground == (0, 0, *world.at(win)[2:], rgba(fw.fn('flat_page', C.c_uint)()))  # the whole window, one fill
    wide = max(f[2] for f in canvas.fills[1:])
    rows = [f for f in canvas.fills[1:] if f[2] == wide]  # the cards' rows between their corners
    ys = [f[1] for f in rows]
    assert len([b for a, b in zip(ys, ys[1:]) if b - a > 1]) == 1  # two runs of rows: two cards, one under the other
    assert len({(f[0], f[2], f[4]) for f in rows}) == 1 and rows[0][4] != ground[4]  # alike, off the ground
    assert canvas.fill == 0xff123456


@pytest.mark.parametrize('accent', MODERN_ACCENTS)
def test_an_on_button_is_modern_s_bar_under_a_glyph_that_shows(fw, world, stock_h, accent):
    on, off = stock_h['QS_LIT'][0], 'drop_wifi'
    assert off not in stock_h['QS_LIT']
    _, icons, canvas = quick_page(fw, world, {'img_wifiswitch': on, 'img_btswitch': off}, ACCENT=str(accent))
    lit = fw.fn('flat_on', C.c_uint)()
    assert face(canvas, world.at(icons['img_wifiswitch'])) == rgba(lit)
    plain = face(canvas, world.at(icons['img_btswitch']))
    assert grey(plain) and luma(rgb_of(plain)) < 0x60  # a dark grey at rest
    ink = '_l' if bright(fw, lit) else ''
    assert canvas.art(f'flat_{on}{ink}') == [world.at(icons['img_wifiswitch'])[:2] + (20, 10)]
    assert canvas.art(f'flat_{off}') == [world.at(icons['img_btswitch'])[:2] + (20, 10)]  # white at rest, in the dark half
    assert not [n for n, _ in canvas.arts if n.startswith('classic_light_')]


def test_a_light_button_at_rest_is_a_flat_light_grey_under_a_dark_glyph(fw, world):
    _, icons, canvas = quick_page(fw, world, {'img_wifiswitch': 'drop_wifi'}, light='1')
    box = world.at(icons['img_wifiswitch'])
    shades = {face(canvas, box, row) for row in (5, 27, 48)}
    assert len(shades) == 1 and grey(*shades) and luma(rgb_of(*shades)) > 0xc0  # no gradient, no ring
    assert canvas.art('flat_drop_wifi_l') and not canvas.art('flat_drop_wifi')


@pytest.mark.parametrize('image', ['drop_wifi', 'drop_wifiopen'])
def test_a_pressed_quick_button_is_a_sixth_darker(fw, world, image):
    _, icons, canvas = quick_page(fw, world, {'img_wifiswitch': image, 'img_btswitch': image}, pressed='img_wifiswitch')
    pressed, shown = face(canvas, world.at(icons['img_wifiswitch'])), face(canvas, world.at(icons['img_btswitch']))
    assert channels(rgb_of(pressed)) == tuple(v * 5 // 6 for v in channels(rgb_of(shown)))


def test_each_quick_button_has_its_label_under_it_in_the_system_face(fw, world):
    _, icons, canvas = quick_page(fw, world, {name: 'drop_wifi' for name in ICONS})
    for name, icon in icons.items():
        x, y, w, h = world.at(icon)
        lx, ly, lw, _ = world.at(world.find(world.top, LABELS[name]))
        assert 2 * lx + lw == 2 * x + w and ly >= y + h  # centred under its icon
    assert sorted(r[:2] for _, r, *_ in canvas.texts) == sorted(world.at(world.find(world.top, LABELS[n]))[:2] for n in icons)
    assert {(c, f) for _, _, c, f in canvas.texts} == {(rgba(0x98989d), (None, 14))}  # the dark half's quiet ink, final


@pytest.mark.parametrize('text, lines', [('Wi-Fi', ['Wi-Fi']), ('Output Way', ['Output', 'Way']),
                                         ('Low Gain', ['Low Gain']), ('Equalisers', ['Equalise', 'rs']),
                                         ('Sys Settings', ['Sys', 'Settings']), ('x' * 40, ['x' * 8, 'x' * 31])])
def test_a_flat_quick_label_wraps_at_the_last_space_that_fits(fw, world, text, lines):
    """10 px a character here, 86 px a line: a word too long for one breaks where the line is full; a line holds
    31 characters at most."""
    theme(fw, MODERN, LIGHT='1')
    win = world.window('statusbar_dialog', 'dialog')
    label = world.add(win, 'label_wifi', 'label', text=text)
    canvas = Canvas(fw)
    x, y = 100, 200  # its first line's box
    draw = fw.fn('quick_settings__quick_label_flat', None, C.c_void_p, C.c_void_p, C.c_int, C.c_int, C.c_int)
    draw(canvas.p, label, x, y, 86)  # QS_FLAT_W, the four-button page's
    assert [t for t, *_ in canvas.texts] == lines
    boxes = [r for _, r, *_ in canvas.texts]
    box = world.at(label)
    assert boxes[0][:2] == box[:2] == (x, y) and {(b[0], b[2], b[3]) for b in boxes} == {(x, box[2], boxes[0][3])}
    assert all(0 < b[1] - a[1] < a[3] for a, b in zip(boxes, boxes[1:]))  # each under the last, tighter than a box
    assert box[1] + box[3] == boxes[-1][1] + boxes[-1][3]  # stock's box round all its lines, for its repaint
    assert {c for _, _, c, _ in canvas.texts} == {rgba(0x6e6e73)}  # the light half's quiet ink, final
    assert world[label].props['style:normal:text_color'] == 0  # its own ink clear
    sets = len(fw.calls('widget_set_prop_int'))
    draw(canvas.p, label, x, y, 86)
    assert len(fw.calls('widget_set_prop_int')) == sets  # the box once


def test_an_empty_flat_quick_label_draws_nothing(fw, world):
    theme(fw, MODERN)
    label = world.add(world.window('statusbar_dialog', 'dialog'), 'label_wifi', 'label', text='')
    canvas = Canvas(fw)
    fw.fn('quick_settings__quick_label_flat', None, C.c_void_p, C.c_void_p, C.c_int, C.c_int, C.c_int)(canvas.p, label, 100, 200, 86)
    assert canvas.texts == [] and fw.calls('widget_move_resize') == []


def test_modern_s_page_lays_its_buttons_on_the_flat_grid(fw, st):
    quick = QuickInit(fw, st, 2)
    boxes = [quick.icons[n].box for n in QuickInit.ICONS]
    assert [b[0] for b in boxes] == [33, 118, 203, 288] * 2 and [b[1] for b in boxes] == [34] * 4 + [122] * 4
    assert {b[2:] for b in boxes} == {(54, 54)}
    assert quick.menu.box == (0, 0, quick.menu_was[2], 226)  # the buttons' card and the gap under it
    view = quick.slider.parent
    assert view.box[1:] == (233, 375, 48) and quick.slider.box == (33, 0, 309, 48)  # the bar's box, its 48 rows about it
    assert [c[1][1] for c in fw.calls('widget_set_opacity')] == [0] * 8
    down = quick.fn('quick_down')
    assert all(len(quick.ui.handled(quick.icons[n], down)) == 1 for n in QuickInit.ICONS)
    assert quick.ui.handled(quick.slider, quick.fn('quick_moved')) == [view.addr] * 2


def test_tether_s_quick_settings_lays_out_tiles_round_buttons_and_sliders(fw, st):
    """pages.quick.tiles (quick_tiles.c), under the bar: Bluetooth, High Gain and Touch Lock 75 px columns centred 75
    apart from 75, 8 px down (Stay Online the third), in the glass's shoulders; Wi-Fi a 162 x 64 tile 88 px down, 22
    px in; stock's other four buttons out of sight; the brightness slider 331 x 40 at 22, 164 px down. The wheel starts
    on Wi-Fi."""
    quick = QuickInit(fw, st, 4)
    wifi = quick.icons['img_wifiswitch'].box
    top = wifi[1] - 88
    assert wifi == (22, top + 88, 162, 64)
    cols = [quick.icons[n].box for n in ('img_btswitch', 'img_gain', 'img_lock')]
    assert [b[0] + b[2] // 2 for b in cols] == [75, 150, 300] and {b[1:] for b in cols} == {(top + 8, 75, 74)}
    assert all(quick.icons[n].box[1] >= 320 for n in ('img_usbmode', 'img_po', 'img_playset', 'img_sysset'))
    view = quick.slider.parent
    assert view.box[1] == top + 164 and quick.slider.box == (22, 0, 331, 40)
    assert qt(fw).focus == Q_WIFI  # the page opens on Wi-Fi


def test_modern_s_brightness_clears_stock_s_bar_for_its_own(fw, world):
    theme(fw, MODERN)
    _, _, slider = quick_window(world)
    paint_bg(fw, slider, Canvas(fw))
    states = ('normal', 'pressed', 'over', 'focused')
    assert fill_props(world, slider) == {'_ringnav_fill': 1, **{f'style:{s}:fg_color': 0 for s in states},
                                         **{f'style:{s}:bg_color': 0 for s in states}}


def flat_scrub(fw, world, value, **config):
    theme(fw, MODERN, **config)
    return scrub(fw, world, quick_window(world)[2], value)


def lit_of(fw, canvas):
    on = rgba(fw.fn('flat_on', C.c_uint)())
    return [f for f in canvas.fills if f[4] == on], [f for f in canvas.fills if f[4] != on]


def test_the_brightness_fill_grows_with_the_value_from_its_round_end(fw, world):
    """Never less than the bar's own height, its round end; from there the value's share of the rest."""
    theme(fw, MODERN, ACCENT=str(TIDAL))
    _, _, slider = quick_window(world)
    ends, bars = {}, set()
    for value in (0, 25, 50, 100):
        canvas = scrub(fw, world, slider, value)
        lit, rest = lit_of(fw, canvas)
        x = min(f[0] for f in rest)
        bars.add((x, max(f[0] + f[2] for f in rest) - x, min(f[1] for f in rest), len({f[1] for f in rest})))
        assert {f[1] for f in lit} == {f[1] for f in rest}  # on every one of its rows
        ends[value] = max(f[0] + f[2] for f in lit) - x
    (_, w, _, h), = bars  # the bar stays
    assert (w, h) == (309, 36) and ends == {v: h + (w - h) * v // 100 for v in ends}


@pytest.mark.parametrize('value, light, accent', [(50, '1', TIDAL), (50, '0', TIDAL), (90, '0', TIDAL), (100, '0', TIDAL), (50, '0', GRAPHITE),
                                                  (100, '1', GRAPHITE)])
def test_the_bar_s_suns_take_the_ink_that_shows(fw, world, value, light, accent):
    """The small one is on the fill: white, or dark on a bright one. The large one is quiet in the half until the
    fill reaches it, then the small one's ink."""
    canvas = flat_scrub(fw, world, value, LIGHT=light, ACCENT=str(accent))
    small = '_l' if bright(fw, fw.fn('flat_on', C.c_uint)()) else ''
    large = small if value == 100 else '_ql' if light == '1' else '_qd'
    assert [n for n, _ in canvas.arts] == ['flat_drop_dim' + small, 'flat_drop_bright' + large]
    _, rest = lit_of(fw, canvas)
    x, top = min(f[0] for f in rest), min(f[1] for f in rest)
    (_, dim), (_, bright_) = canvas.arts
    assert dim[:2] == (x + 6, top + 6) and bright_[:2] == (x + 309 - 33, top + 3)


@pytest.mark.parametrize('loud, quiet, light', [(1, 'spk_quiet', '0'), (0, 'spk_quiet', '1')])
def test_the_flat_bar_s_speakers(fw, world, loud, quiet, light):
    """flat_bar's other marks, the slider pages': the near speaker white on the fill, the far one in the half's ink
    until the fill reaches it."""
    theme(fw, MODERN, LIGHT=light, ACCENT=str(TIDAL))
    canvas = Canvas(fw)
    r = (C.c_int * 4)(10, 20, 300, 36)
    fw.fn('flat_bar', None, C.c_void_p, C.c_void_p, C.c_void_p, C.c_int, C.c_uint, C.c_int)(
        None, canvas.p, r, 300 if loud else 100, 0x2c2c2e, 2)
    far = 'spk_loud' if loud else 'spk_loud_ql' if light == '1' else 'spk_loud_qd'
    assert canvas.arts and [(n, d[:2]) for n, d in canvas.arts] == [('flat_' + quiet, (22, 31)), ('flat_' + far, (276, 31))]


@pytest.mark.parametrize('light', ['0', '1'])
def test_the_flat_look_s_images_are_final(fw, bitmaps, light):
    theme(fw, MODERN, LIGHT=light)
    bm = bitmaps(fw, [[RED_PX, WHITE]])
    image_add(fw, b'flat_drop_wifi', bm)
    assert bm.rows() == [[RED_PX, WHITE]]


def test_classic_s_images_are_not_final_under_modern(fw, bitmaps):
    """art_final is the look's own prefix: Classic's names under Modern flip as before."""
    theme(fw, MODERN, LIGHT='1', STATUSBAR='2')
    bm = bitmaps(fw, [[WHITE]])
    image_add(fw, b'classic_light_band_top', bm)
    assert bm.rows() != [[WHITE]]


@pytest.mark.parametrize('level', [0, 50, 100])
def test_over_the_flat_quick_settings_the_volume_is_the_bar_s_card(fw, world, st, level):
    """The wheel on stock's volume over Modern's Quick Settings: the bar's card with the volume in the bar's place,
    between the speakers, no number; stock's slider moved onto the card for its repaints."""
    theme(fw, MODERN, ACCENT=str(TIDAL))
    dialog, vol, label = volume(fw, world, st, level, under='statusbar_dialog')
    canvas = Canvas(fw)
    vol_paint(fw, dialog, canvas)
    card = (18, 226, 339, 62)
    assert world.at(vol) == card and world[vol].visible == world[label].visible == 0
    assert min(f[1] for f in canvas.fills) == card[1] and max(f[1] + f[3] for f in canvas.fills) == card[1] + card[3]
    lit, rest = lit_of(fw, canvas)
    assert max(f[0] + f[2] for f in lit) - 33 == 36 + 273 * level // 100 and min(f[1] for f in lit) == 239
    assert [n for n, _ in canvas.arts][0] == 'flat_spk_quiet' and not canvas.texts and not canvas.rounded
    assert canvas.fill == 0xff123456


@pytest.mark.parametrize('accent', [TIDAL, GRAPHITE])
def test_the_flat_volume_in_the_light_half_is_final(fw, world, st, accent):
    """The card white, the bar's rest the light half's grey and its fill what is on, as Quick Settings' own bar."""
    theme(fw, MODERN, ACCENT=str(accent), LIGHT='1')
    dialog, vol, label = volume(fw, world, st, 50, under='statusbar_dialog')
    canvas = Canvas(fw)
    vol_paint(fw, dialog, canvas)
    lit, rest = lit_of(fw, canvas)
    card = [f for f in rest if f[1] == 232 and f[2] > 1]  # a row of the card above the bar, its corners aside
    bar = [f for f in rest if f[1] == 239 + 18 and 33 <= f[0] < 342 and f[2] > 1]
    assert lit and {f[4] for f in card} == {rgba(0xffffff)} and {f[4] for f in bar} == {rgba(0xe9e9ec)}  # qs_card, qs_rest
    assert canvas.fill == 0xff123456


@pytest.mark.parametrize('light, ink', [('0', 0xffffff), ('1', 0x1c1c1e)])
def test_over_the_flat_quick_settings_max_volume_is_marked_where_its_fill_would_end(fw, world, st, light, ink):
    """Max Volume's triangle under the bar, its tip where the fill ends at the limit, in the half's ink, inside the
    card; nothing else changes."""
    theme(fw, MODERN, ACCENT=str(TIDAL), LIGHT=light)
    dialog, *_ = volume(fw, world, st, 60, under='statusbar_dialog')
    free = Canvas(fw)
    vol_paint(fw, dialog, free)
    lit, _ = lit_of(fw, free)
    end = max(f[0] + f[2] for f in lit)  # the fill's end at 60
    fw.var('g_maxvolume', C.c_ubyte).value = 60
    canvas = Canvas(fw)
    vol_paint(fw, dialog, canvas)
    extra = list(canvas.fills)
    for f in free.fills:
        extra.remove(f)
    assert [f[:4] for f in extra] == [(end - h, 239 + 36 + i, 2 * h, 1) for i, h in enumerate((1, 1, 2, 3, 4, 5))]
    assert {f[4] for f in extra} == {rgba(ink)} and 239 + 36 + 6 <= 226 + 62  # inside the card
    assert (canvas.rounded, canvas.arts) == (free.rounded, free.arts) and canvas.fill == 0xff123456


@pytest.mark.parametrize('light', ['0', '1'])
@pytest.mark.parametrize('level, maximum, part', [(0, 100, 0), (1, 100, 4), (50, 100, 113), (100, 100, 227), (40, 80, 113)])
def test_over_modern_s_other_windows_the_volume_is_the_flat_panel(fw, world, st, light, level, maximum, part):
    """The toast's box, as wide as Classic's panel, the same in both halves: a thin white bar on grey, its share
    level / maximum of the track (never less than its round ends) between the white speakers, and no number."""
    theme(fw, MODERN, ACCENT=str(TIDAL), LIGHT=light)
    dialog, vol, label = volume(fw, world, st, level, maximum)
    canvas = Canvas(fw)
    vol_paint(fw, dialog, canvas)
    x, y, w, h = 28, O['VOL_PANEL_Y'], 375 - 56, O['VOL_PANEL_H']
    assert world.at(vol) == (x, y, w, h) and world[vol].visible == world[label].visible == 0
    assert canvas.rounded == [((x, y, w, h), 0xee2b2b2b, 12)]
    track = [f for f in canvas.fills if f[1] in range(y + h // 2 - 2, y + h // 2 + 2)]
    lit = [f for f in track if f[4] & 0xffffff == 0xffffff]  # with its round ends' softer columns
    assert {f[4] for f in track if f[2] > 4} - {rgba(0xffffff)} == {rgba(0x6b6b6b)}  # the corners aside
    assert (max(f[0] + f[2] for f in lit) - (x + 40) if lit else 0) == part
    assert [(n, r[:2]) for n, r in canvas.arts] == [('flat_spk_quiet', (x + 16, y + 17)), ('flat_spk_loud', (x + w - 38, y + 17))]
    assert not canvas.texts and canvas.fill == 0xff123456


# The slider pages (slider_open, slider_paint, slider_scrub) in the flat look.

SLIDER_LIGHT, SLIDER_MAX, SLIDER_BALANCE, SLIDER_BOOT = range(4)


@pytest.mark.parametrize('kind, ends', [(SLIDER_MAX, ('spk_quiet', 'spk_loud_qd')), (SLIDER_BOOT, ('spk_quiet', 'spk_loud_qd')),
                                        (SLIDER_LIGHT, ('drop_dim', 'drop_bright_qd')), (SLIDER_BALANCE, ())])
def test_each_flat_slider_page_s_bar_has_its_marks(fw, world, st, kind, ends):
    """In the bar's ends, the near one on the fill and the far one quiet (the dark half's, here); none on Balance.
    The page under it draws no image."""
    win, slider = slider_page(fw, world, st, kind, look=MODERN, ACCENT=str(TIDAL))
    canvas = slider_scrub(fw, slider)
    assert [n for n, _ in canvas.arts] == ['flat_' + e for e in ends]
    if ends:
        w = world.at(slider)[2]
        (_, low), (_, high) = canvas.arts
        assert 0 < low[0] < w / 2 < high[0] < w and min(low[1], high[1]) >= 17  # one in each end, on the bar's rows
    assert slider_paint(fw, win).arts == []


def test_a_flat_slider_page_s_caption_is_a_quiet_line_that_turns_with_the_half(fw, world, st):
    win, slider = slider_page(fw, world, st, SLIDER_MAX, look=MODERN, ACCENT=str(TIDAL))
    canvas = slider_paint(fw, win)
    caption = named(world, win, 'caption')
    props = world[caption].props
    assert canvas.texts == [] and len(canvas.fills) == 1  # the page alone: no shadow, the caption its own widget
    assert (props['style:normal:font_name'], props['_final_n']) == ('default', 0)  # not final: Light Mode's hook flips it
    r, g, b = channels(rgb_of(props['style:normal:text_color'] & 0xffffffff))
    assert max(r, g, b) - min(r, g, b) <= O['LIGHT_SPREAD'] and 0x60 < g < 0xc0  # a grey, which the hook flips
    assert on_page(world, caption)[1] >= sum(on_page(world, slider)[1::2])  # under the slider


@pytest.mark.parametrize('light', ['0', '1'])
def test_a_flat_slider_page_is_the_half_s_paper(fw, world, st, light):
    win, _ = slider_page(fw, world, st, SLIDER_LIGHT, LIGHT=light, look=MODERN, ACCENT=str(TIDAL))
    canvas = slider_paint(fw, win)
    assert canvas.fills == [(0, 0, 375, 294, rgba(fw.fn('flat_page', C.c_uint)()))] and canvas.fill == 0xff123456


def test_a_hidden_band_draws_no_flat_bar(fw, world, st):
    """Stock hides the slider's view while Default Volume is off: the slider never paints, and the page has none of it."""
    win, _ = slider_page(fw, world, st, SLIDER_MAX, band=False, look=MODERN, ACCENT=str(TIDAL))
    canvas = slider_paint(fw, win)
    assert canvas.arts == [] and len(canvas.fills) == 1 and world[named(world, win, 'caption')].visible  # the caption still


@pytest.mark.parametrize('kind, text', [(SLIDER_LIGHT, '4'), (SLIDER_MAX, '80'), (SLIDER_BALANCE, 'L 3'), (SLIDER_BOOT, '50')])
def test_the_flat_value_s_label_is_over_the_bar_and_turns_with_the_half(fw, world, st, kind, text):
    """Every page's value, as stock's page showed it (#476)."""
    win, slider = slider_page(fw, world, st, kind, number='', look=MODERN, ACCENT=str(TIDAL))
    label = named(world, win, NUMBERS[kind])
    world.set_text(label, text)
    slider_paint(fw, win)
    x, y, w, h = world.at(label)
    _, sy, _, sh = on_page(world, slider)
    assert (x, w) == (0, world.at(win)[2]) and y + h <= sy + (sh - 36) // 2 and world[label].visible  # over the bar
    assert world[label].props['_final_n'] == 0  # its ink turns with the half


@pytest.mark.parametrize('image, held', [('switch_on', 1), ('switch_off', 0)])
def test_default_volume_s_flat_switch_is_a_pill_with_the_half_that_holds_lit(fw, world, st, image, held):
    win, _ = slider_page(fw, world, st, SLIDER_BOOT, look=MODERN, ACCENT=str(TIDAL))
    world.add(win, 'img_bootswitch', 'image', image=image)
    canvas = slider_paint(fw, win)
    on = rgba(fw.fn('flat_on', C.c_uint)())
    lit = [f for f in canvas.fills if f[4] == on]
    assert min(f[0] for f in lit) == (188 if held else 128) and max(f[0] + f[2] for f in lit) == (248 if held else 188)
    assert [(t, r, face) for t, r, _, face in canvas.texts] == [('Off', (128, 32, 60, 36), ('bold', 19)), ('On', (188, 32, 60, 36), ('bold', 19))]
    assert canvas.arts == []


@pytest.mark.parametrize('value', [0, 50, 100])
def test_the_flat_slider_s_bar_is_quick_settings_bar_on_its_own_rows(fw, world, st, value):
    """The slider's width, 36 rows in the middle of its touch; its fill never less than its round end."""
    _, slider = slider_page(fw, world, st, SLIDER_BALANCE, value, look=MODERN, ACCENT=str(TIDAL))
    canvas = slider_scrub(fw, slider)
    w, h = world.at(slider)[2:]
    lit, rest = lit_of(fw, canvas)
    x, rows = min(f[0] for f in rest), {f[1] for f in rest}
    assert (x, max(f[0] + f[2] for f in rest) - x, w) == (0, 309, 309) and len(rows) == 36 and 2 * min(rows) + 36 == h
    assert max(f[0] + f[2] for f in lit) == 36 + (w - 36) * value // 100 and {f[1] for f in lit} == rows
    assert canvas.fill == 0xff123456


@pytest.mark.parametrize('start, counts', [(226, 1), (240, 1), (225, 0)])
def test_the_flat_swipe_up_starts_at_the_bar_s_card(fw, st, start, counts):
    """The flat bar's touch starts at 233, above Classic's line: a swipe from its card counts, as Classic's from its."""
    ui = Ui(fw)
    Config(fw, THEME='2')
    qs = QuickPage(fw, ui, st)
    stock = Stock(fw, ui)
    pressdown(fw).value = start
    stock.send(qs.dialog, POINTER_MOVE, x=100, y=start - SLIDE_PX)
    assert pressdown(fw).value == (O['QS_SWIPE_STOCK'] if counts else start)


@pytest.mark.parametrize('part, lit_w', [(0, 0), (10, 36), (36, 36), (200, 200)])
def test_the_flat_bar_s_fill_is_none_or_at_least_its_round_end(fw, part, lit_w):
    """Nothing lit at 0, and less than the round end is the round end: no corner's pixels inside the bar or past it."""
    theme(fw, MODERN, ACCENT=str(TIDAL))
    canvas = Canvas(fw)
    r = (C.c_int * 4)(10, 20, 300, 36)
    fw.fn('flat_bar', None, C.c_void_p, C.c_void_p, C.c_void_p, C.c_int, C.c_uint, C.c_int)(None, canvas.p, r, part, 0x2c2c2e, 0)
    lit, rest = lit_of(fw, canvas)
    assert all(10 <= f[0] and f[0] + f[2] <= 310 for f in canvas.fills)
    assert (max(f[0] + f[2] for f in lit) - 10 if lit else 0) == lit_w and (not lit or min(f[0] for f in lit) >= 10)


class Rect(C.Structure):
    _fields_ = [('x', C.c_int), ('y', C.c_int), ('w', C.c_int), ('h', C.c_int)]


@pytest.mark.parametrize('accent', [a for a in MODERN_ACCENTS if a != GRAPHITE])
def test_what_is_on_is_the_bar_paint_selection_draws(fw, layout, accent):
    """The lit colour against the bar itself: paint_selection's gradient of the live scheme's tones, its middle
    row, so the bar and what is lit can't drift apart."""
    theme(fw, MODERN, ACCENT=str(accent))
    row = C.c_void_p.from_address(fw.fn('scheme', C.c_void_p)() + layout['scheme']['tones']).value  # its ACCENTS row
    tones = (C.c_uint * 5).from_address(row or 0)
    canvas = Canvas(fw)
    fw.fn('navigation__gradient', None, C.c_void_p, Rect, C.c_uint, C.c_uint, C.c_uint, C.c_int)(
        canvas.p, Rect(0, 0, 375, 49), tones[0], tones[1], tones[4], 0)
    assert canvas.rows(x=0, w=375)[24] == rgba(fw.fn('flat_on', C.c_uint)())


@pytest.mark.parametrize('light', ['0', '1'])
def test_classic_s_status_bar_keeps_its_images_final_under_modern(fw, bitmaps, light):
    """Status Bar: Classic under Modern: the bar's theme is art_final under its own prefix, the flat look's aside."""
    theme(fw, MODERN, LIGHT=light, STATUSBAR='3')
    bm = bitmaps(fw, [[RED_PX, WHITE]])
    image_add(fw, b'classic_light_bolt', bm)
    assert bm.rows() == [[RED_PX, WHITE]]


# The message screens (msg_open, msg_paint) in the flat look: Update Library's dialog and USB mode's page.

def test_the_flat_scan_dialog_is_a_heading_a_line_and_cancel_s_pill(fw, world, st):
    win, threads = scan_dialog(fw, world, st, look=MODERN, ACCENT=str(TIDAL))
    heading, line, btn = (named(world, win, n) for n in ('msg_heading', 'msg_line', 'btn_no'))
    assert world[heading].text and world.at(heading)[3] > world.at(line)[3] == 22
    assert world.at(btn) == (127, 248, 121, 36) and world[btn].props['style:normal:font_name'] == 'bold'
    assert (world[heading].props['style:normal:font_name'], world[heading].props['style:normal:font_size']) == ('bold', 27)
    canvas = msg_paint(fw, win)
    rest = rgba(0x2c2c2e)
    pill = [f for f in canvas.fills if f[4] == rest and 248 <= f[1] < 284]
    assert {f[1] for f in pill} == set(range(248, 284)) and canvas.texts == []
    assert [n for n, _ in canvas.arts if n != 'widget_paint'] == ['flat_msg_note_d'] and len(threads) == 1


def test_the_flat_scan_s_bar_is_thin_and_fills_to_its_part(fw, world, st, whole):
    whole.value = 1
    win, threads = scan_dialog(fw, world, st, 'Scanned 352', look=MODERN, ACCENT=str(TIDAL))
    before = msg_paint(fw, win)
    count(fw, threads, 704)
    assert poll(world) == 8 and world[named(world, win, 'msg_line')].text == '352 of 704 songs'
    (target, box), = world.invalid
    bar = added(msg_paint(fw, win), before)
    on = rgba(fw.fn('flat_on', C.c_uint)())
    lit = [f for f in bar if f[4] == on]
    assert {f[1] for f in bar} == set(range(222, 226)) and min(f[0] for f in bar) == 88 and max(f[0] + f[2] for f in bar) == 288
    assert abs(max(f[0] + f[2] for f in lit) - (88 + 200 * 352 // 704)) <= 1  # its round end's soft pixel aside
    assert target == win and all(inside(f[:4], box) for f in bar) and inside(world.at(named(world, win, 'msg_line')), box)


@pytest.mark.parametrize('light, ink, quiet', [('0', 0xffffff, 0x98989d), ('1', 0x1c1c1e, 0x6e6e73)])
def test_a_flat_message_page_is_the_half_s_paper_under_its_ink(fw, world, st, light, ink, quiet):
    win = usb_page(fw, world, st, look=MODERN, LIGHT=light)
    canvas = msg_paint(fw, win)
    final = lambda n: world[named(world, win, n)].props['_final'] & 0xffffffff
    assert canvas.fills[0][4] == rgba(fw.fn('flat_page', C.c_uint)()) and canvas.art(f'flat_msg_usb_{"l" if light == "1" else "d"}')
    assert (final('msg_heading'), final('msg_line')) == (0xff000000 | ink, 0xff000000 | quiet) and canvas.texts == []


def test_modern_s_usb_page_says_connected_eject_and_then_ok_to_disconnect(fw, world, st):
    """Modern takes the own pages' words: Connected over Eject before disconnecting, stock's line hidden; the eject
    turns the heading to OK to Disconnect and empties the line, as Classic's."""
    files = Files(fw, {USB_LUN: b'/dev/mmcblk0p1\n'})
    win = usb_page(fw, world, st, look=MODERN)
    text = lambda n: world[named(world, win, n)].text
    assert (text('msg_heading'), text('msg_line')) == ('Connected', 'Eject before disconnecting')
    assert world[named(world, win, 'scrlabel_info')].visible == 0
    assert poll(world) == 8
    files.files[USB_LUN] = b''
    assert poll(world) == 7 and (text('msg_heading'), text('msg_line')) == ('OK to Disconnect', '')


# Set Date and Set Time (time_open, time_paint) in the flat look, on test_nav_loop's selectors.

class TimeCanvas(loop.Canvas):
    """test_nav_loop's canvas, its rounded boxes kept: (x, y, w, h, colour)."""
    def __init__(self, fw):
        super().__init__(fw)
        self.fills = []
        fw.mock('canvas_fill_rounded_rect', self.box)

    def box(self, c, r, bg, color, radius, *_):
        self.drawn.append('canvas_fill_rounded_rect')
        self.fills.append((*struct.unpack_from('<4i', C.string_at(r, 16)), C.c_uint.from_address(color).value))
        return 0

    def over(self, w):
        """The colour of the last rounded box over the middle of w's box."""
        x, y, ww, h = w.box()
        return [c for fx, fy, fw_, fh, c in self.fills if fx <= x + ww // 2 < fx + fw_ and fy <= y + h // 2 < fy + fh][-1]


@pytest.mark.parametrize('edited', range(len(loop.DATE)))
def test_modern_paints_the_date_page_flat(fw, keys, edited):
    Config(fw, THEME=b'2')
    top, _ = loop.open_time(fw, loop.Ui(fw), at=(4, 2, 4, 21, 5))
    top.ints[b'_edit_field'] = edited
    canvas = TimeCanvas(fw)
    loop.time_paint(fw, top, canvas)
    cells = [top.find(n) for n in loop.DATE]
    assert [[int(t) for t in loop.in_box(canvas, w)] for w in cells] == [[w.int(SELECTOR_INDEX) + first] for w, first in zip(cells, loop.DATE.values())]
    assert calendar.month_abbr[loop.held(top)[0]] in [t for t, _ in canvas.texts]  # the tile's month
    faces = [canvas.over(w) for w in cells]
    assert len(set(faces)) == 2 and faces.count(faces[edited]) == 1  # the edited field's cell alone holds
    assert canvas.art == [] and canvas.fill() == 0xff123456  # the tile and the cells are boxes, not images


@pytest.mark.parametrize('twelve, hour, shown', [(True, 21, ['9', '05', 'PM']), (False, 21, ['21', '05'])])
def test_modern_paints_the_time_page_flat(fw, keys, twelve, hour, shown):
    Config(fw, THEME=b'2')
    top, _ = loop.open_time(fw, loop.Ui(fw), twelve=twelve, at=(4, 2, 4, hour, 5))
    top.find(b'slide_view').ints[b'value'] = 1
    top.ints[b'_edit_field'] = 3
    canvas = TimeCanvas(fw)
    loop.time_paint(fw, top, canvas)
    boxes = [top.find(b'tselector_hour'), top.find(b'tselector_min')] + [w for w in top.find(b'time').children if w.kind == b'image']
    assert [t for w in boxes for t in loop.in_box(canvas, w)] == shown
    ok = top.find(b'btn_enter')
    assert ok.box() == (127, 224, 121, 36) and loop.in_box(canvas, ok) == [ok.utf8.decode()]  # Save's pill, its touch
    faces = [canvas.over(w) for w in boxes]
    assert ':' in [t for t, _ in canvas.texts] and len(set(faces)) == 2 and faces.count(faces[0]) == 1  # the hour holds
    assert canvas.art == ['flat_clock_face_d'] and canvas.over(ok) == faces[1]  # the dark half's face; Save at rest


def test_modern_s_date_page_in_the_light_half_is_final(fw, keys):
    """The boxes in their final colours, Light Mode's ink held off them (flat_box): the tile and Save at the light
    half's rest, the field being set in what is on, as Quick Settings has them."""
    Config(fw, THEME=b'2', LIGHT=b'1')
    top, _ = loop.open_time(fw, loop.Ui(fw), at=(4, 2, 4, 21, 5))
    top.ints[b'_edit_field'] = 1
    canvas = TimeCanvas(fw)
    loop.time_paint(fw, top, canvas)
    on, rest = fw.fn('flat_on', C.c_uint)(), fw.var('flat_rest', C.c_uint * 2)[1]
    final = rgba
    assert canvas.over(top.find(b'tselector_month')) == final(on)  # the field being set
    assert canvas.over(top.find(b'tselector_year')) == canvas.over(top.find(b'btn_enter')) == final(rest)  # Save at rest
    assert canvas.fills[0][4] == final(rest) and canvas.fills[0][:2] != top.find(b'btn_enter').box()[:2]  # the tile first


@pytest.mark.parametrize('twelve, last', [(True, 5), (False, 4)])
def test_modern_set_time_walks_its_fields_then_saves(fw, keys, twelve, last):
    """Classic's model under Modern: Centre walks every field, AM/PM the sixth in 12-hour, and the next Centre saves,
    with no stop on OK; the side buttons stop at the last field."""
    Config(fw, THEME=b'2')
    ui = loop.Ui(fw)
    top, _ = loop.open_time(fw, ui, twelve=twelve)
    assert fw.fn('fields', C.c_int, C.c_void_p)(top.p) == last + 1
    seen = []
    for _ in range(last):
        loop.centre(ui, keys)
        seen.append(loop.field(top))
    assert seen == list(range(1, last + 1)) and ui.clicks == []
    loop.centre(ui, keys)
    assert ui.clicks == [(b'btn_enter', loop.EVT_CLICK)]
    top, _ = loop.open_time(fw, loop.Ui(fw), twelve=twelve)
    for _ in range(8):
        keys(loop.KEY_FWD_BTN, 10)
    assert loop.field(top) == last


# Home's pane where no cover shows (coverflow.c home_pane_paint), Modern's: flat, the note and the queue's count.

def modern_home(fw, **keys):
    import test_coverflow as cf
    _, ui, h, home = cf.home_open(fw, cf.MODERN, **keys)
    return cf, ui, h, home


@pytest.mark.parametrize('light, pane, note, quiet', [('0', 0x1c1c1c, 'flat_pane_note', 0x98989d),
                                                      ('1', 0xf2f2f7, 'flat_pane_note_l', 0x6e6e73)])
def test_modern_s_pane_is_flat_with_the_half_s_note_and_a_quiet_count(fw, mcl, light, pane, note, quiet):
    cf, ui, h, home = modern_home(fw, LIGHT=light)
    fw.var('fw_ctx_mcl_pdeqplaylist', C.c_void_p).value = cf.Deques(fw).new(range(1, 4))
    home.kind = cf.PANE_NOW
    bitmaps, canvas = cf.Bitmaps(fw, {note: (100, 115, cf.rgba(1, 1, lambda x, y: (0, 0, 0, 0)))}), cf.Canvas(fw)
    inks = []
    fw.mock('canvas_set_text_color', lambda c, colour, *_: inks.append(colour & 0xffffffff))
    fw.fn('home_pane_paint', None, C.c_void_p, C.c_int, C.c_int, C.c_int, C.c_int)(canvas.p, 5, -3, cf.HOME_PW, 294)
    assert {r[0] for r in canvas.rects} == {rgba(pane)}  # one colour: no light across it, no shadow
    assert bitmaps.loads == [note] and [i[2] for i in canvas.images] == [(5 + 40, -3 + 57, 100, 115)]
    assert canvas.texts == [('3 Songs', (5, -3 + 185, 182, 24), 17)] and canvas.fonts[-1][0] == ''  # the system's face
    assert rgba(quiet) in inks and canvas.fills[-1] == 0x12345678


def test_modern_s_pane_stays_now_playing_s_on_every_row(fw):
    """icon_x 0: the highlighted row doesn't change the pane."""
    cf, ui, h, home = modern_home(fw)
    home.kind = cf.PANE_NOW
    for name in cf.Homes.ROWS:
        assert cf.home_row(fw, h.view, h.rows[name]) == cf.PANE_NOW


@pytest.mark.parametrize('mode, shown', [('0', 1), ('1', 0), ('2', 0)])
def test_only_split_shows_modern_s_pane(fw, mode, shown):
    """Split's art, the pane where no cover shows, is hidden in Full and Carousel."""
    cf, ui, h, home = modern_home(fw, HOME=mode)
    assert ui[h.art].visible == shown


# Classic Modern's pane: Classic's, which follows the rows, in the flat look's colours, icons and caption.

PANE_ICON = ['note', 'note', 'note', 'icon_stack', 'icon_folder', 'icon_game', 'icon_game', 'icon_wave', 'icon_gear']  # pane_icons


@pytest.mark.parametrize('light, pane, k, quiet', [('0', 0x1c1c1c, '', 0x98989d), ('1', 0xf2f2f7, '_l', 0x6e6e73)])
def test_classic_modern_s_pane_is_flat_each_row_s_icon_the_half_s(fw, mcl, light, pane, k, quiet):
    """Each kind's icon flat at Classic's places (the note's for Now Playing's, Library's and Shuffle's), the pane one
    colour, and the count quiet at 17 px in the system's face."""
    import test_coverflow as cf
    t, ui, h, home = cf.home_open(fw, 3, LIGHT=light)
    fw.var('fw_ctx_mcl_pdeqplaylist', C.c_void_p).value = cf.Deques(fw).new(range(1, 4))
    for kind, name in enumerate(PANE_ICON):
        art = f'flat_pane_{name}{k}'
        bitmaps, canvas = cf.Bitmaps(fw, {art: (100, 115, cf.rgba(1, 1, lambda x, y: (0, 0, 0, 0)))}), cf.Canvas(fw)
        inks = []
        fw.mock('canvas_set_text_color', lambda c, colour, *_: inks.append(colour & 0xffffffff))
        home.kind = kind
        fw.fn('home_pane_paint', None, C.c_void_p, C.c_int, C.c_int, C.c_int, C.c_int)(canvas.p, 5, -3, cf.HOME_PW, 294)
        note = kind <= cf.PANE_SHUFFLE
        at = (t['pane_note_x'], t['pane_note_y']) if note else (t['pane_icon_x'], t['pane_icon_y'])
        assert {r[0] for r in canvas.rects} == {rgba(pane)} and bitmaps.loads == [art], kind
        assert [i[2] for i in canvas.images] == [(5 + at[0], -3 + at[1], 100, 115)], kind
        assert all(px == 17 for _, _, px in canvas.texts) and canvas.fills[-1] == 0x12345678
        if kind == cf.PANE_NOW:
            assert canvas.texts == [('3 Songs', (5, -3 + t['pane_count_y'], t['pane_count_w'], 24), 17)]
            assert canvas.fonts[-1][0] == '' and rgba(quiet) in inks


@pytest.mark.parametrize('light, k', [('0', ''), ('1', '_l')])
def test_classic_modern_s_service_pane_keeps_its_icon_and_names_it_quiet(fw, light, k):
    import test_coverflow as cf
    t, ui, h, home = cf.home_open(fw, 3, LIGHT=light)
    row = ui.make(0, 'view')
    image, label = ui.make(row, 'image'), ui.make(row, 'hscroll_label')
    ui[image].image, ui[label].text = 'stream_radio', 'Internet Radio Stations'
    home.kind, home.row, home.row_image, home.row_label = cf.PANE_SERVICE, row, image, label
    side = t['pane_svc_px']
    bitmaps = cf.Bitmaps(fw, {'classic_light_stream_radio': (side, side, cf.rgba(1, 1, lambda x, y: (0, 0, 0, 0)))})
    canvas = cf.Canvas(fw)
    fw.fn('home_pane_paint', None, C.c_void_p, C.c_int, C.c_int, C.c_int, C.c_int)(canvas.p, 5, -3, cf.HOME_PW, 294)
    assert bitmaps.loads == ['classic_light_stream_radio']  # the service's own icon, as Classic's
    (text, box, px), = canvas.texts
    assert box == (5, -3 + t['pane_count_y'], t['pane_count_w'], 24) and 17 * 3 // 4 <= px <= 17 and text.endswith('…')
    assert all(face == '' for face, _ in canvas.fonts[1:])  # the system's face


@pytest.mark.parametrize('index, light, fill', [(3, 0, 0x1c1c1c), (3, 1, 0x63717b), (1, 1, 0x63717b), (2, 1, 0xf2f2f7)],
                         ids=['Classic Modern dark', 'Classic Modern light', 'Classic light', 'Modern light'])
def test_the_lock_screen_s_page_keeps_classic_s_colours(fw, index, light, fill):
    """paint_page (the lock screen's info page) in pages.own.fill, Classic's slate under Classic Modern though its
    pane is the flat grey; a theme without it fills with its pane's colour, as Modern's."""
    import test_coverflow as cf
    cf.themed(fw, index, LIGHT=str(light))
    canvas = cf.Canvas(fw)
    fw.fn('paint_page', None, C.c_void_p, C.c_void_p, C.c_int)(None, canvas.p, 26)
    assert [r[0] for r in canvas.rects] == [rgba(fill)]


# Tether's Quick Settings painted and driven (quick_tiles.c): tiles, round buttons, sliders, the wheel's focus.
TETHER = '4'
Q_BT, Q_GAIN, Q_STAY, Q_LOCK, Q_WIFI, Q_SYNC, Q_BRIGHT, Q_VOL = range(8)  # the wheel's order
QS_T1, QS_T2, QS_T3, QS_S1, QS_FILL, QS_ON_FILL, QS_ACK = 0xf5f5f7, 0xa1a1a6, 0x6e6e73, 0x161618, 0xe5e5ea, 0x3a3a3c, 0x1f0e00
OFF_IMAGES = {'img_wifiswitch': 'drop_wifi', 'img_btswitch': 'drop_bt', 'img_gain': 'drop_gain', 'img_lock': 'drop_keylock'}


class Tiles(C.Structure):
    """quick_tiles.c's qt: the control the wheel is on, its slider taken, the volume slider's touch (it, its start, its
    slide), the volume last drawn, the link's state last drawn."""
    _fields_ = [*((n, C.c_int) for n in ('focus', 'grab', 'vol', 'vx', 'vy', 'vslide', 'drawn')), ('link', C.c_uint)]


def qt(fw):
    return fw.var('quick_tiles__qt', Tiles)


def tiles_top(fw):
    return fw.fn('quick_tiles__top_y', C.c_int)()


def sixth_darker(c):
    return sum((c >> s & 255) * 5 // 6 << s for s in (0, 8, 16))


def tiles_page(fw, world, images=OFF_IMAGES, pressed=None, focus=Q_WIFI, grab=0, volume=0, **config):
    """The page painted under Tether with stock's buttons showing images, the wheel on focus: the canvas."""
    fw.var('g_volume', C.c_ubyte).value = volume
    q = qt(fw)
    q.focus, q.grab = focus, grab
    return paint_quick_page(fw, world, images, '0', pressed, number=TETHER, **config)[2]


def extent(fills):
    """The box round fills: (x, y, w, h)."""
    x, y = min(f[0] for f in fills), min(f[1] for f in fills)
    return x, y, max(f[0] + f[2] for f in fills) - x, max(f[1] + f[3] for f in fills) - y


def test_tether_s_quick_settings_paints_each_control_by_what_stock_shows(fw, world, stock_h):
    """Wi-Fi on: its circle the accent, its icon the accent's ink, "On"; Sync "Off" (no link running); Bluetooth off, High Gain
    disabled (its icon and label quiet), Stay Online on (Smart Wi-Fi off), Touch Lock off; the volume's icon dark on its
    fill; the ground black under it all and the grab handle last."""
    on = stock_h['QS_LIT'][0]
    canvas = tiles_page(fw, world, {**OFF_IMAGES, 'img_wifiswitch': on, 'img_gain': 'drop_gaindisable'}, volume=40)
    top = tiles_top(fw)
    assert canvas.fills[0] == (0, 0, 375, 320, rgba(0))
    by = top + 8 + (52 - 20) // 2  # the buttons' icons, centred in their 52 px circles
    assert canvas.arts == [('flat_qs_bt', (65, by, 20, 10)), ('flat_qs_gain_q', (140, by, 20, 10)),
                           ('flat_qs_globe_k', (215, by, 20, 10)), ('flat_qs_lock', (290, by, 20, 10)),
                           ('flat_qs_wifi_a', (43, top + 110, 20, 10)), ('flat_qs_sync', (212, top + 110, 20, 10)),
                           ('flat_qs_vol_k', (34, top + 222, 20, 10))]
    texts = {t: (r, c, f) for t, r, c, f in canvas.texts}
    assert texts['Wi-Fi'] == ((82, top + 102, 51, 19), rgba(QS_T1), ('bold', 15))
    assert texts['On'] == ((82, top + 123, 21, 15), rgba(QS_T2), (None, 12))
    assert texts['Sync'][0][:2] == (251, top + 102) and texts['Off'][0][:2] == (251, top + 123)
    labels = [(t, r, c) for t, r, c, f in canvas.texts if r[1] == top + 8 + 52 + 6]
    assert [t[:4] for t, _, _ in labels] == ['Blue', 'High', 'Stay', 'Touc']
    assert [c for _, _, c in labels] == [rgba(QS_T2), rgba(QS_T3), rgba(QS_T2), rgba(QS_T2)]  # High Gain's quiet
    assert all(abs(2 * r[0] + r[2] - 2 * (75 + 75 * k)) <= 1 for k, (_, r, _) in enumerate(labels))  # centred, cut to 75
    assert texts['40'] == ((341 - 21, top + 212, 21, 40), rgba(QS_T2), ('bold', 13))  # ends 12 px in from the right
    handle = [f for f in canvas.fills if f[4] == rgba(QS_T3)]
    assert extent(handle)[1:] == (top + 272, 34, 4) and canvas.fills[-1] in handle and canvas.fill == 0xff123456


def test_tether_s_wifi_off_reads_off_and_a_lit_button_is_white_under_a_dark_icon(fw, world, stock_h):
    lit = [n for n in stock_h['QS_LIT'] if 'bt' in n][0]
    canvas = tiles_page(fw, world, {**OFF_IMAGES, 'img_btswitch': lit}, SMARTWIFI='1')
    names = [n for n, _ in canvas.arts]
    assert names[:6] == ['flat_qs_bt_k', 'flat_qs_gain', 'flat_qs_globe', 'flat_qs_lock', 'flat_qs_wifi', 'flat_qs_sync']  # Smart Wi-Fi on
    assert 'Off' in [t for t, *_ in canvas.texts] and 'On' not in [t for t, *_ in canvas.texts]
    assert rgba(QS_T1) in {f[4] for f in canvas.fills}  # Bluetooth's circle


@pytest.mark.parametrize('pressed, card', [('img_wifiswitch', QS_S1), ('img_btswitch', 0x26262a)])
def test_tether_s_pressed_control_is_a_sixth_darker(fw, world, pressed, card):
    assert rgba(sixth_darker(card)) in {f[4] for f in tiles_page(fw, world, pressed=pressed).fills}
    assert rgba(sixth_darker(card)) not in {f[4] for f in tiles_page(fw, World(fw)).fills}


@pytest.mark.parametrize('focus, ring', [*((i, (37 + 80 * (i - Q_BT), 4, 60, 60)) for i in range(Q_BT, Q_WIFI)),
                                         (Q_WIFI, (12, 86, 173, 68)), (Q_SYNC, (190, 86, 173, 68)),
                                         (Q_BRIGHT, (12, 162, 351, 44)), (Q_VOL, (12, 210, 351, 44))])
def test_tether_s_focus_is_an_accent_ring_round_its_control(fw, world, focus, ring):
    """Everything off and the volume at 0: the accent is the ring's alone, 2 px round a tile or a slider, 4 px round a
    button with 2 px of the ground between."""
    canvas = tiles_page(fw, world, focus=focus)
    accent = rgba(fw.fn('accent_tone', C.c_uint, C.c_int)(3))  # TONE_RED
    x, y, w, h = extent([f for f in canvas.fills if f[4] == accent])
    rx, ry, rw, rh = ring
    top = tiles_top(fw)
    assert (x, w) == (rx, rw) and ry + top <= y and y + h <= ry + top + rh and h >= rh - 2
    if focus <= Q_LOCK:  # the gap inside the ring
        assert any(f[4] == rgba(0) and f[0] == rx + 2 and f[2] == rw - 4 for f in canvas.fills)


@pytest.mark.parametrize('grab', [0, 1])
@pytest.mark.parametrize('volume', [0, 3, 50, 95, 98, 100])
def test_tether_s_volume_slider_fills_to_the_level(fw, world, volume, grab):
    """Its share of 331 px from the left, round at its left end and square at its right until the track's corner; the
    icon dark (the accent's ink while taken) once the fill passes it, and the number once the fill reaches it."""
    canvas = tiles_page(fw, world, focus=Q_VOL, grab=grab, volume=volume)
    part = 331 * volume // 100
    icon = [n for n, _ in canvas.arts][-1]
    assert icon == 'flat_qs_vol' + (('_a' if grab else '_k') if part > 34 else '')
    (r, c, f), = [(r, c, f) for t, r, c, f in canvas.texts if t == str(volume)]
    assert c == rgba((QS_ACK if grab else QS_ON_FILL) if part > 331 - 35 else QS_T2) and r[0] + r[2] == 341
    top = tiles_top(fw) + 212
    lit = [f for f in canvas.fills if f[4] == rgba(QS_FILL) and top <= f[1] < top + 40]
    if grab or not part:
        assert lit == []
    else:
        assert extent(lit)[0] == 22 and max(f[0] + f[2] for f in lit) == 22 + part


@pytest.mark.parametrize('value, lo, hi, icon, text', [(25, 0, 100, 'flat_qs_sun_k', '25'), (60, 50, 60, 'flat_qs_sun_k', '100'),
                                                       (5, 0, 100, 'flat_qs_sun', '5'), (50, 50, 50, 'flat_qs_sun', '0')])
def test_tether_s_brightness_slider_is_its_value_s_share_of_its_range(fw, world, value, lo, hi, icon, text):
    theme(fw, TETHER)
    _, view, slider = quick_window(world)
    world.set(slider, 'min', lo)
    world.set(slider, 'max', hi)
    canvas = scrub(fw, world, slider, value)
    vx, vy, _, _ = world.at(view)
    sx, sy, _, _ = world.at(slider)
    r = (14 - vx - sx, tiles_top(fw) + 164 - vy - sy)  # the slider's box in the canvas's coordinates
    assert canvas.arts == [(icon, (r[0] + 12, r[1] + 10, 20, 10))]
    assert [t for t, *_ in canvas.texts] == [text]


KEY_PREV, KEY_NEXT, KEY_CENTER, KEY_RETURN, KEY_PLAY = (O[k] for k in ('KEY_PREV', 'KEY_NEXT', 'KEY_CENTER', 'KEY_RETURN', 'KEY_PLAY'))


class TilesPage:
    """Tether's Quick Settings on top: stock's Wi-Fi button and the brightness slider (0 to 100 at 50), the volume at
    30 of 100; tiles_key, tiles_touch and tiles_poll as navigation.c and quick_settings.c call them."""
    def __init__(self, fw, world, number=TETHER):
        theme(fw, number)
        self.fw, self.world = fw, world
        self.win, _, self.slider = quick_window(world)
        self.wifi = world.add(self.win, 'img_wifiswitch', 'image', image='drop_wifi')
        self.volume, self.limit = fw.var('g_volume', C.c_ubyte), fw.var('g_maxvolume', C.c_ubyte)
        self.volume.value, self.limit.value = 30, 100
        self.state = fw.var('fw_ctx_g_dropdown_menu_state', C.c_int)
        self.state.value = 3  # open
        fw.mock('pointer_event_init', lambda out, kind, *_: C.memmove(out, struct.pack('<i', C.c_int(kind).value), 4) or out)
        self.events = []

    def key(self, key, top=True):
        return self.fw.fn('tiles_key', C.c_int, C.c_void_p, C.c_uint)(self.win if top else None, key)

    def touch(self, kind, x, y):
        e = C.create_string_buffer(0x40)
        struct.pack_into('<i', e, O['EVENT_TYPE'], kind)
        struct.pack_into('<ii', e, O['EVENT_X'], x, y)
        self.events.append(e)
        self.fw.fn('tiles_touch', None, C.c_void_p, C.c_void_p)(self.win, C.addressof(e))

    def sliding(self):
        return self.fw.fn('tiles_sliding', C.c_int)()

    def drawn(self):
        return [w for w, _ in self.world.invalid if w == self.win]


def test_tether_s_wheel_walks_the_eight_controls_top_to_bottom_and_stops_at_either_end(fw, world):
    """The buttons, the tiles, the sliders: Bluetooth first, the volume last."""
    page = TilesPage(fw, world)
    q = qt(fw)
    q.focus = Q_BT
    assert page.key(KEY_PREV) == 1 and q.focus == Q_BT
    seen = []
    for _ in range(9):
        assert page.key(KEY_NEXT) == 1
        seen.append(q.focus)
    assert seen == [*range(1, 8), Q_VOL, Q_VOL] and len(page.drawn()) == 10
    assert page.key(KEY_PREV) == 1 and q.focus == Q_BRIGHT


def test_the_wheel_is_stock_s_off_a_tiles_page(fw, world):
    assert TilesPage(fw, world, number=MODERN).key(KEY_NEXT) == 0


def test_tether_s_page_leaves_other_keys_and_a_free_return_to_stock(fw, world):
    page = TilesPage(fw, world)
    assert page.key(KEY_NEXT, top=False) == 0 and page.key(KEY_PLAY) == 0
    qt(fw).grab = 0
    assert page.key(KEY_RETURN) == 0  # nothing taken: Return closes the page, as before
    assert page.drawn() == []


def test_tether_s_centre_takes_the_volume_the_wheel_turns_it_and_return_lets_go(fw, world):
    page = TilesPage(fw, world)
    q = qt(fw)
    q.focus, q.grab = Q_VOL, 0
    assert page.key(KEY_CENTER) == 1 and q.grab == 1
    assert page.key(KEY_NEXT) == 1 and page.volume.value == 31 and q.focus == Q_VOL
    assert page.key(KEY_PREV) == 1 and page.key(KEY_PREV) == 1 and page.volume.value == 29
    assert [a[:2] for _, a in fw.calls('device_set_volume')] == [(31, 1), (30, 1), (29, 1)]
    assert page.key(KEY_RETURN) == 1 and q.grab == 0
    assert page.key(KEY_NEXT) == 1 and page.volume.value == 29 and q.focus == Q_VOL  # the focus's again, at the end
    assert page.key(KEY_CENTER) == 1 and q.grab == 1 and page.key(KEY_CENTER) == 1 and q.grab == 0  # Centre lets go too


def test_tether_s_wheel_turns_a_taken_brightness_within_its_range(fw, world):
    page = TilesPage(fw, world)
    q = qt(fw)
    q.focus, q.grab = Q_BRIGHT, 1
    assert page.key(KEY_NEXT) == 1 and world[page.slider].props['value'] == 51
    world.set(page.slider, 'value', 100)
    sets = len(fw.calls('widget_set_prop_int'))
    assert page.key(KEY_NEXT) == 1 and world[page.slider].props['value'] == 100
    assert len(fw.calls('widget_set_prop_int')) == sets  # at its end: no write
    world[page.slider].name = 'gone'
    assert page.key(KEY_PREV) == 1 and world[page.slider].props['value'] == 100  # no slider: taken, nothing to turn


def test_tether_s_centre_clicks_stock_s_button_and_sync_starts_and_stops_the_link(fw, world):
    """Sync with Wi-Fi off presses the Wi-Fi tile first, then starts q2link (link_ui.c); again, SIGTERM (MIPS 15)."""
    page = TilesPage(fw, world)
    q = qt(fw)
    clicks, killed = [], []
    fw.mock('stock_dispatch_trampoline', lambda w, e, *_: clicks.append((w, C.c_int.from_address(e).value)))
    fw.mock('fw_fork', lambda *_: 4242)
    fw.mock('chapter_kill', lambda pid, sig, *_: killed.append((pid, sig)))
    running = fw.fn('link_running', C.c_int)
    q.focus, q.grab = Q_WIFI, 0
    assert page.key(KEY_CENTER) == 1 and clicks == [(page.wifi, O['EVT_CLICK'])]
    q.focus = Q_SYNC
    assert page.key(KEY_CENTER) == 1 and clicks[1:] == [(page.wifi, O['EVT_CLICK'])] and running() == 1
    assert page.key(KEY_CENTER) == 1 and killed == [(4242, 15)] and len(clicks) == 2
    fw.mock('fw_waitpid', lambda *_: 4242)  # it ended: link_poll reaps it
    fw.fn('link_poll', None)()
    assert running() == 0
    q.focus = Q_BT  # no Bluetooth button on this page
    assert page.key(KEY_CENTER) == 1 and len(clicks) == 2


def test_tether_s_stay_online_turns_smart_wifi_round_and_saves_it(fw, world, st):
    page = TilesPage(fw, world)
    q = qt(fw)
    q.focus, q.grab = Q_STAY, 0
    assert page.key(KEY_CENTER) == 1 and st('smart_wifi').value == 1
    assert page.key(KEY_CENTER) == 1 and st('smart_wifi').value == 0
    saved = [(C.c_int(a[0]).value, C.string_at(a[1]), C.string_at(a[2])) for _, a in fw.calls('write_int_config')]
    assert saved == [(1, b'Q2POD', b'SMARTWIFI'), (0, b'Q2POD', b'SMARTWIFI')]


POINTER_DOWN, POINTER_MOVE, POINTER_UP = O['EVT_POINTER_DOWN'] - 1, O['EVT_POINTER_MOVE_BEFORE'] - 1, O['EVT_POINTER_UP_BEFORE'] - 1


def test_tether_s_volume_slider_takes_a_sideways_drag_and_follows_the_finger(fw, world):
    page = TilesPage(fw, world)
    y = tiles_top(fw) + 212 + 20
    qt(fw).focus = Q_WIFI
    page.touch(POINTER_DOWN, 100, y)
    assert qt(fw).focus == Q_VOL and not page.sliding()
    page.touch(POINTER_MOVE, 105, y + 1)
    assert not page.sliding() and page.volume.value == 30  # under SLIDE_PX: undecided
    page.touch(POINTER_MOVE, 22 + 166, y + 2)
    assert page.sliding() and page.volume.value == 50  # (166 * 100 + 165) // 331
    page.touch(POINTER_MOVE, 400, y + 30)
    assert page.volume.value == 100  # the slider's: past its end, its end
    page.touch(POINTER_UP, 0, y)
    assert page.volume.value == 0 and not page.sliding() and qt(fw).vol == 0
    page.touch(POINTER_MOVE, 200, y)
    assert page.volume.value == 0  # the touch is over


def test_tether_s_volume_slider_takes_a_tap(fw, world):
    page = TilesPage(fw, world)
    y = tiles_top(fw) + 212 + 5
    page.touch(POINTER_DOWN, 22 + 331 // 4, y)
    page.touch(POINTER_UP, 22 + 331 // 4 + 2, y + 3)
    assert page.volume.value == 25


@pytest.mark.parametrize('opened, sliding, down, first', [(3, 3, (100, 240), (100, 280)), (3, 1, (100, 240), (200, 240)),
                                                          (3, 3, (100, 150), (200, 150)), (2, 2, (100, 240), (200, 240))])
def test_tether_s_volume_slider_leaves_the_swipe_its_touch(fw, world, opened, sliding, down, first):
    """Up or down first, the page sliding by then, a touch off the slider or one before the page is open: the swipe's,
    the volume left."""
    page = TilesPage(fw, world)
    top = tiles_top(fw)
    page.state.value = opened
    page.touch(POINTER_DOWN, down[0], top + down[1])
    page.state.value = sliding
    page.touch(POINTER_MOVE, first[0], top + first[1])
    page.touch(POINTER_MOVE, 300, top + down[1])
    assert not page.sliding()
    page.touch(POINTER_UP, 300, top + down[1])
    assert page.volume.value == 30 and not page.sliding()


def test_tether_s_swipe_up_starts_at_the_sliders(fw, world):
    TilesPage(fw, world)
    assert fw.fn('tiles_swipe_y', C.c_int)() == tiles_top(fw) + 164


def test_tether_s_page_paints_again_for_a_volume_changed_elsewhere(fw, world):
    page = TilesPage(fw, world)
    poll = fw.fn('tiles_poll', None, C.c_void_p)
    qt(fw).drawn = 30
    poll(page.win)
    assert page.drawn() == []
    page.volume.value = 35
    poll(page.win)
    poll(page.win)
    assert len(page.drawn()) == 1 and qt(fw).drawn == 35


def test_another_theme_s_quick_settings_leave_the_volume_to_stock(fw, world):
    page = TilesPage(fw, world, number=MODERN)
    page.volume.value = 40
    fw.fn('tiles_poll', None, C.c_void_p)(page.win)
    assert page.drawn() == []


def test_tether_s_touch_on_a_control_moves_the_focus_to_it(fw, world):
    page = TilesPage(fw, world)
    touched = fw.fn('tiles_touched', None, C.c_void_p)
    q = qt(fw)
    q.focus, q.grab = Q_VOL, 1
    touched(page.wifi)
    assert (q.focus, q.grab, len(page.drawn())) == (Q_WIFI, 0, 1)
    touched(page.wifi)  # there already
    touched(page.win)  # no control's
    touched(None)
    assert (q.focus, len(page.drawn())) == (Q_WIFI, 1)
    q.focus, q.grab = Q_BRIGHT, 1
    touched(page.slider)  # its own slider, taken: let go
    assert (q.focus, q.grab, len(page.drawn())) == (Q_BRIGHT, 0, 2)
