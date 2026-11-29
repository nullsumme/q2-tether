"""The flat look's prompts (dialog.confirm painter flat, Modern's): the confirm's cells, track and words. Classic's are
test_nav_painters'. The hold menu a round card; the toast stays stock's under Modern."""
import ctypes as C
import struct

import pytest

import test_nav_hold as hold_
from test_nav_hold import recs, ui  # noqa: F401 (fixtures)
from conftest import rgba
from test_nav_painters import MODERN, SETS, Canvas, Confirm, Scheme, Ui, g, layout, paint_bg, theme  # noqa: F401 (layout: a fixture)

MODERN_SET = next((i for i, s in enumerate(SETS) if s.name == 'modern'), 0)


def modern(fw, st, light=0, **config):
    """test_nav_painters' classic, under Modern."""
    theme(fw, MODERN, LIGHT=str(light).encode(), **config)
    st('geom').value = MODERN_SET
    for flag, value in (('g_backlight_status', 1), ('g_usblink_status', 0)):
        g(fw, flag, value)
    return Ui(fw)


def flat_on(fw):
    return fw.fn('flat_on', C.c_uint)()


def test_the_flat_confirm_s_cells_are_side_by_side_8_apart(fw, st):
    confirm = Confirm(fw, modern(fw, st))
    confirm.paint()
    (x0, y0, w0, h0), (x1, y1, w1, h1) = confirm.cancel.box, confirm.enter.box
    assert (y0, h0) == (y1, h1) == (250, 36) and x1 == x0 + w0 + 8  # the page form's row, a gap between
    assert abs((x0 + x1 + w1) - 375) <= 1 and w0 > 6 * 10 and w1 > 2 * 10  # centred, each wider than its text
    confirm.paint()
    assert (confirm.cancel.box, confirm.enter.box) == ((x0, y0, w0, h0), (x1, y1, w1, h1))  # dressed once


@pytest.mark.parametrize('light', [0, 1])
def test_the_flat_page_form_lays_paper_and_each_cell_its_own_pill(fw, st, layout, light):
    confirm = Confirm(fw, modern(fw, st, light))
    paper = rgba((0, Scheme(fw, layout).paper)[light])  # Modern's one row holds the light half's paper
    canvas = confirm.paint()
    x0, y0, w0, h0 = confirm.cancel.box
    x1, _, w1, _ = confirm.enter.box
    drawn = [x for x in range(375) if canvas.px.get((x, y0 + h0 // 2)) != paper]
    assert (min(drawn), max(drawn) + 1) == (x0, x1 + w1) and x0 + w0 not in drawn  # both cells, the paper between
    assert canvas.px[x0 + 1, y0] == paper and canvas.images == []  # a pill: its corner the paper's; no art
    assert canvas.restored()


@pytest.mark.parametrize('light', [0, 1])
def test_the_flat_cell_that_holds_is_flat_in_what_is_on(fw, st, light):
    confirm = Confirm(fw, modern(fw, st, light))
    canvas = confirm.paint()
    mid = lambda cell: canvas.px[cell.box[0] + cell.box[2] // 2, cell.box[1] + cell.box[3] // 2]
    edge = lambda cell: canvas.px[cell.box[0] + cell.box[2] // 2, cell.box[1] + 2]
    assert confirm.win.props['_ringnav_index'] == 0
    assert mid(confirm.cancel) == edge(confirm.cancel) == rgba(flat_on(fw)) != mid(confirm.enter)
    confirm.win.props['_ringnav_index'] = 1
    confirm.paint()
    assert mid(confirm.enter) == rgba(flat_on(fw)) != mid(confirm.cancel)


@pytest.mark.parametrize('light', [0, 1])
@pytest.mark.parametrize('accent', [b'1', b'4'])  # Crimson, Tidal: a dark and a bright fill
def test_the_flat_cells_words_have_no_shadow(fw, st, light, accent):
    """White on the held cell, dark on a bright fill; the half's ink on the other; final in either half."""
    confirm = Confirm(fw, modern(fw, st, light, ACCENT=accent))
    canvas = confirm.paint()
    final = rgba
    held = 0x1c1c1e if fw.fn('bright_tone', C.c_int, C.c_uint)(flat_on(fw)) else 0xffffff
    drawn = {t: (r, c) for t, r, c in canvas.texts}
    assert len(canvas.texts) == 2 and drawn['Cancel'][0] == confirm.cancel.box and drawn['OK'][0] == confirm.enter.box
    assert (drawn['Cancel'][1], drawn['OK'][1]) == (final(held), final((0xffffff, 0x1c1c1e)[light]))


@pytest.mark.parametrize('light', [0, 1])
def test_a_row_action_s_flat_tray_is_the_toast_s_box(fw, st, light):
    """The toast's dark box in either half, final (flat_box), its words white and final too."""
    ui = modern(fw, st, light)
    seen = {}

    def open_dialog(name, prompt, *_):
        confirm = Confirm(fw, ui, ['Delete "Song"?'])
        canvas = confirm.paint()
        seen['tray'] = (ui.text(confirm.enter), confirm.lines[0].visible, list(canvas.images), list(canvas.boxes),
                        [confirm.cancel.box, confirm.enter.box], {t: c for t, r, c in canvas.texts})
        return 1
    fw.mock('navigator_to_with_context', open_dialog)
    verb = C.create_string_buffer(b'Delete')
    assert fw.fn('confirm_over', C.c_int, C.c_char_p, C.c_char_p, C.c_int)(b'', verb, 1) == 1
    text, shown, images, boxes, cells, inks = seen['tray']
    assert text == 'Delete' and not shown and images == []  # the cell says what it's for; no question, no shadow
    ((bx, by, bw, bh), color, radius), = boxes
    assert color == 0xee2b2b2b and radius == 12 and 2 * bx + bw == 375  # navigation.h TOAST_RGBA, centred
    assert all(bx <= x and x + w <= bx + bw and by <= y and y + h <= by + bh for x, y, w, h in cells)
    held = 0x1c1c1e if fw.fn('bright_tone', C.c_int, C.c_uint)(flat_on(fw)) else 0xffffff  # Graphite's silver: dark
    assert (inks['Cancel'], inks['Delete']) == (rgba(held), rgba(0xffffff))  # the other cell white on the dark box


SHEET_OPS = 320 - 8 - 33 - 4 - 54 - 32  # queue_menu.c's: the sheet's top at y 32, its options ending by y 279


def modern_hold(fw, ui, st, recs, mcl, light=0):
    """Now Playing's hold menu under Modern: (the hold, its navbar's box, its list's box, the canvas after both paints)."""
    theme(fw, MODERN, LIGHT=str(light).encode())  # read before use_set marks the config read
    hold_.use_set(st, hold_.MINIMAL)  # Modern's geometry set, Minimal's
    st('theme').value = MODERN
    hold = hold_.Hold(fw, ui, st, recs, mcl).now_playing([hold_.song(recs, i) for i in range(3)])
    hold.hold()
    hold.menu()
    canvas = Canvas(fw)
    for paint in ('ringnav_paint_bg', 'ringnav_paint'):
        fw.fn(paint, C.c_int, C.c_void_p, C.c_void_p)(hold.dialog, canvas.addr)
    box = lambda name: ui.nodes[ui.lookup(hold.dialog, name, 1)].rect()
    return hold, box('view_navbar'), box('list_view'), canvas


def test_modern_s_hold_menu_is_a_round_card_its_rows_capped_by_the_glass(fw, ui, st, recs, mcl):
    """Cover Flow's panel's width, centred under the bar: a 44 px header, the theme's 48 px rows, as many as clear
    the glass's corners with HOLD_FOOT of paper under them (four), the rest scrolling, as Classic's past six."""
    hold, nav, lst, canvas = modern_hold(fw, ui, st, recs, mcl)
    rows = [ui.nodes[item].rect() for item in ui.kids(hold.view())]
    assert len(rows) == len(hold_.PLAYING_ROWS) > 4 and all((x, w, h) == (0, 294, 48) for x, _, w, h in rows)
    assert [y for _, y, _, _ in rows] == [48 * i for i in range(len(rows))]  # each a row of the scroll, none dropped
    assert nav[0::2] == (40, 294) and nav[3] == 44 and lst == (40, nav[1] + 44, 294, 4 * 48)
    foot = lst[1] + lst[3] + 10  # HOLD_FOOT
    assert foot <= 308  # its ring's last row, foot: the glass hides 38 px there (tools/ipod.py corner_inset), the ring is at 39
    paper = [c for (x, y), c in canvas.px.items() if 40 + 12 <= x < 334 - 12 and nav[1] <= y < foot]
    assert paper and set(paper) <= {0xff000000, rgba(0x38383a)}  # the dark half's paper, the line under the header
    assert canvas.row(nav[1] + 43, 52, 322) == [rgba(0x38383a)] * 270 and canvas.row(nav[1] - 1, 60, 314) == [rgba(0x38383a)] * 254
    assert canvas.row(foot, 60, 314) == [rgba(0x38383a)] * 254  # the hairline a pixel outside the card
    assert not canvas.boxes and canvas.restored()


def test_tethers_hold_menu_is_a_sheet_from_the_bottom_over_a_dimmed_page(fw, ui, st, recs, mcl):
    """Tether's dialog.hold.sheet: the sheet 8 px in from the panel's sides and foot, concentric with the glass, as wide
    as the screen less those: a 54 px head, 4 px under it the options, 40 px rows, as many px of them as keep the
    sheet's top at y 32 (SHEET_OPS), then 33 px of the sheet; the page dimmed first; each option's label after its
    icon's column."""
    theme(fw, 4)
    hold_.use_set(st, hold_.MINIMAL)
    st('theme').value = 4
    hold = hold_.Hold(fw, ui, st, recs, mcl).now_playing([hold_.song(recs, i) for i in range(3)])
    hold.hold()
    hold.menu()
    canvas = Canvas(fw)
    for paint in ('ringnav_paint_bg', 'ringnav_paint'):
        fw.fn(paint, C.c_int, C.c_void_p, C.c_void_p)(hold.dialog, canvas.addr)
    nav, lst = (ui.nodes[ui.lookup(hold.dialog, name, 1)].rect() for name in ('view_navbar', 'list_view'))
    items = ui.kids(hold.view())
    rows = [ui.nodes[item].rect() for item in items]
    ops = min(40 * len(rows), SHEET_OPS)
    assert all((x, w, h) == (0, 359, 40) for x, _, w, h in rows)
    assert nav[0::2] == (8, 359) and nav[3] == 54 and lst == (8, nav[1] + 54 + 4, 359, ops)
    assert lst[1] + lst[3] + 33 == 320 - 8 and lst[1] + lst[3] <= 279  # the sheet's foot 8 px above the panel's
    assert ((0, 0, 375, 320), 0x99000000, 0) in canvas.boxes  # the scrim over the page
    assert {ui.nodes[ui.kids(item)[0]].rect()[0] for item in items} == {48}  # 6 + 12 + 18 + 12


def link_hash(path):
    """link_core.c's: FNV-1a 32 over a card path, ASCII folded to lower case"""
    h = 2166136261
    for b in path.encode():
        h = ((h ^ (b + 32 if 65 <= b <= 90 else b)) * 16777619) & 0xffffffff
    return h


def paint_row(fw, w, canvas):
    fw.fn('ringnav_paint_bg', C.c_int, C.c_void_p, C.c_void_p)(w, canvas.addr)


def tether_hold(fw, ui, st, recs, mcl, managed, removing=()):
    """A hold under Tether with the desktop's files and folders (q2link's managed list, card paths past /mnt/mmc/) and
    the remove requests the sheet asked for. q2link lists a file's folders too (link_core.c link_managed): given here as
    paths ending in /."""
    theme(fw, 4)
    hold_.use_set(st, hold_.MINIMAL)
    st('theme').value = 4
    hold = hold_.Hold(fw, ui, st, recs, mcl)
    files = hold.card.files
    files['/mnt/data/tether'] = b''
    files['/mnt/data/tether/managed'] = struct.pack(f'<{len(managed)}I', *sorted(map(link_hash, managed)))
    if removing:
        files['/mnt/data/tether/removing'] = struct.pack(f'<{len(removing)}I', *map(link_hash, removing))
    return hold


def test_a_managed_songs_sheet_has_the_tether_group_its_label_a_row_no_wheel_stops_on(fw, ui, st, recs, mcl):
    """The design's Options sheet: a 26 px TETHER label before the Tether options, not selectable (no click), its height
    in the scroll and the sheet's; Remove at Next Sync in red."""
    hold = tether_hold(fw, ui, st, recs, mcl, ['Music/1.flac'])
    hold.now_playing([hold_.song(recs, i) for i in range(3)])
    hold.hold()
    rows = hold.menu()
    assert rows[-2:] == [None, 'Remove at Next Sync'] and None not in rows[:-2] and len(rows) > 6
    items = ui.kids(hold.view())
    label, remove = items[-2], items[-1]
    n = len(rows) - 2
    assert ui.nodes[label].rect() == (0, 40 * n, 359, 26) and ui.nodes[remove].rect() == (0, 40 * n + 26, 359, 40)
    assert not ui.handlers(label, hold_.EVT_CLICK) and ui.handlers(remove, hold_.EVT_CLICK)
    lst = ui.nodes[ui.lookup(hold.dialog, 'list_view', 1)].rect()
    assert lst[3] == SHEET_OPS and lst[1] == 32 + 54 + 4  # past SHEET_OPS px the options scroll, the sheet's top at 32
    text = ui.kids(remove)[0]
    assert ui.nodes[text].props['style:normal:text_color'] & 0xffffffff == 0xffff6b61


def scroll_to_end(ui, hold):
    """The options scrolled to their end, the last whole at the viewport's foot."""
    view = hold.view()
    end = max(sum(ui.nodes[item].rect()[1::2]) for item in ui.kids(view))
    ui.set(view, 'yoffset', max(0, end - SHEET_OPS))


def test_the_tether_label_spaces_its_letters_in_t3_and_the_options_take_their_icons(fw, ui, st, recs, mcl):
    """TETHER at 18 px in, 11 px, each letter 0.1 em after the last; Remove's trash (final, red) and Keep's undo (stock's
    red, the accent) at the icons' column."""
    hold = tether_hold(fw, ui, st, recs, mcl, ['Music/1.flac'])
    hold.now_playing([hold_.song(recs, i) for i in range(3)])
    hold.hold()
    hold.menu()
    scroll_to_end(ui, hold)
    label, remove = ui.kids(hold.view())[-2:]
    canvas = Canvas(fw)
    paint_row(fw, label, canvas)
    assert ''.join(s for s, _, _ in canvas.texts) == 'TETHER' and {c for _, _, c in canvas.texts} == {rgba(0x6e6e73)}
    assert [r[0] for _, r, _ in canvas.texts] == [round(18 + i * 11.1 + 1e-9) for i in range(6)]  # 10 px letters, 1.1 apart
    assert not canvas.images
    canvas.art = {'flat_sheet_trash': (18, 18)}
    paint_row(fw, remove, canvas)
    assert canvas.images == [(18, 11, 18, 18)]


def test_a_song_asked_to_leave_offers_keep_after_all_with_the_accents_undo(fw, ui, st, recs, mcl):
    hold = tether_hold(fw, ui, st, recs, mcl, ['Music/1.flac'], removing=['Music/1.flac'])
    hold.now_playing([hold_.song(recs, i) for i in range(3)])
    hold.hold()
    assert hold.menu()[-2:] == [None, 'Keep After All']
    scroll_to_end(ui, hold)
    keep = ui.kids(hold.view())[-1]
    assert 'style:normal:text_color' not in ui.nodes[ui.kids(keep)[0]].props
    canvas = Canvas(fw)
    canvas.art = {'sheet_undo_on': (18, 18)}
    paint_row(fw, keep, canvas)
    assert canvas.images == [(18, 11, 18, 18)]


def sheet_paint(fw, hold, canvas):
    for paint in ('ringnav_paint_bg', 'ringnav_paint'):
        fw.fn(paint, C.c_int, C.c_void_p, C.c_void_p)(hold.dialog, canvas.addr)


def chin_of(canvas):
    """The chin's text and box, drawn in t2 at its row (y 283); None without one."""
    found = [(t, r) for t, r, c in canvas.texts if c == rgba(0xa1a1a6) and r[1] == 283]
    assert len(found) <= 1
    return found[0] if found else None


def test_the_sheets_chin_names_the_first_option_out_of_sight(fw, ui, st, recs, mcl):
    """Past SHEET_OPS px of options, a 26 px pill 29 px above the sheet's foot, centred: ⌄ 13 px in, then the first row
    not whole in view, 13 px t2; on ln. The rows from that one draw nothing: the clip ends where it starts."""
    hold = tether_hold(fw, ui, st, recs, mcl, ['Music/Other.flac'])
    hold.now_playing([hold_.song(recs, i) for i in range(3)])
    hold.hold()
    rows = hold.menu()
    assert len(rows) * 40 > SHEET_OPS
    canvas = Canvas(fw)
    canvas.art = {'flat_sheet_down': (9, 6)}
    sheet_paint(fw, hold, canvas)
    name = rows[SHEET_OPS // 40]  # four whole rows, the fifth cut
    text, box = chin_of(canvas)
    assert text == name and box[2:] == (10 * len(name) + 1, 26)
    w = 13 + 9 + 7 + box[2] + 13
    x = 8 + (359 - w) // 2
    assert box[0] == x + 13 + 9 + 7 and (x + 13, 283 + 10, 9, 6) in canvas.images
    assert canvas.px[x + w // 2, 283 + 1] == rgba(0x2c2c30) and canvas.px[x - 1, 283 + 13] != rgba(0x2c2c30)
    items = ui.kids(hold.view())
    row = Canvas(fw, y=90 + 40 * 4)
    paint_row(fw, items[4], row)
    assert row.clip == [0, 0, 375, 90 + 160]  # the cut row's top on the screen
    whole = Canvas(fw, y=90 + 40 * 3)
    paint_row(fw, items[3], whole)
    assert whole.clip == [0, 0, 375, 320]


def test_the_sheets_chin_says_tether_options_for_a_group_its_option_out_of_sight(fw, ui, st, recs, mcl):
    """The TETHER label shows only with its first option: scrolled so the label would fit and its option not, the
    label is the cut row and the chin says "Tether options"; at the end, no chin."""
    hold = tether_hold(fw, ui, st, recs, mcl, ['Music/1.flac'])
    hold.now_playing([hold_.song(recs, i) for i in range(3)])
    hold.hold()
    rows = hold.menu()
    view = hold.view()
    label = ui.kids(view)[-2]
    top = ui.nodes[label].rect()[1]
    ui.set(view, 'yoffset', top + 26 - SHEET_OPS)  # the label's foot at the viewport's
    canvas = Canvas(fw)
    sheet_paint(fw, hold, canvas)
    assert chin_of(canvas)[0] == 'Tether options' and rows[-1] == 'Remove at Next Sync'
    row = Canvas(fw, y=90 + SHEET_OPS - 26)
    paint_row(fw, label, row)
    assert row.clip[3] == 90 + SHEET_OPS - 26 and row.texts == []
    scroll_to_end(ui, hold)
    canvas = Canvas(fw)
    sheet_paint(fw, hold, canvas)
    assert chin_of(canvas) is None


def test_the_sheets_chin_is_painted_again_when_a_scroll_changes_what_it_names(fw, ui, st, recs, mcl):
    """A row's paint finds another row cut than the chin named (a scroll): a pass later the dialog paints again. A
    paint that doesn't reach the chin's band keeps what it named."""
    hold = tether_hold(fw, ui, st, recs, mcl, ['Music/Other.flac'])
    hold.now_playing([hold_.song(recs, i) for i in range(3)])
    hold.hold()
    hold.menu()
    sheet_paint(fw, hold, Canvas(fw))
    due = lambda: [t for t, (fn, _, _) in ui.timers.items() if fn == ui.fn('queue_menu__chin_due')]
    first = ui.kids(hold.view())[0]
    paint_row(fw, first, Canvas(fw))
    assert due() == []
    ui.set(hold.view(), 'yoffset', 40)
    sheet_paint(fw, hold, Canvas(fw, clip=(0, 90, 375, SHEET_OPS)))  # the list's own repaint
    paint_row(fw, ui.kids(hold.view())[1], Canvas(fw))
    paint_row(fw, ui.kids(hold.view())[2], Canvas(fw))
    assert len(due()) == 1
    ui.due('queue_menu__chin_due')
    assert due() == []
    sheet_paint(fw, hold, Canvas(fw))
    paint_row(fw, ui.kids(hold.view())[2], Canvas(fw))
    assert due() == []


def test_an_unmanaged_song_has_no_tether_group(fw, ui, st, recs, mcl):
    hold = tether_hold(fw, ui, st, recs, mcl, ['Music/Other.flac'])
    hold.now_playing([hold_.song(recs, i) for i in range(3)])
    hold.hold()
    rows = hold.menu()
    assert None not in rows and 'Remove at Next Sync' not in rows


def test_a_managed_albums_sheet_asks_for_its_folder(fw, ui, st, recs, mcl):
    """An album whose songs are all in one folder the desktop placed: its options ask for the folder (ending in /), as
    protocol.md's remove_request has it, into the journal and the requests kept."""
    hold = tether_hold(fw, ui, st, recs, mcl, ['Music/Abbey/1.flac', 'Music/Abbey/2.flac', 'Music/Abbey/'])
    songs = [recs(path=f'/mnt/mmc/Music/Abbey/{i}.flac', title=f'Song {i}', album='Abbey Road', artist='The Beatles')
             for i in (1, 2)]
    albums = [recs(path='/mnt/mmc/Music/Abbey/1.flac', album=a, artist='The Beatles', kind=4, id_=i + 1)
              for i, a in enumerate(('Abbey Road', 'Revolver'))]
    hold.songs_page('localclass_page', albums, sel=0, cls=0xf003)
    hold_.answers(hold, fw, 'getMusicByAlbum', songs)
    hold.hold()
    assert hold.menu()[-2:] == [None, 'Remove at Next Sync']
    hold.pick('Remove at Next Sync')
    files = hold.card.files
    assert struct.unpack('<I', files['/mnt/data/tether/removing']) == (link_hash('Music/Abbey/'),)
    assert b'"type": "remove_request", "path": "Music/Abbey/"' in files['/mnt/data/tether/journal']


def test_an_album_in_a_folder_the_desktop_didnt_place_has_no_tether_group(fw, ui, st, recs, mcl):
    hold = tether_hold(fw, ui, st, recs, mcl, ['Music/B/2.flac', 'Music/B/'])
    songs = [recs(path=f'/mnt/mmc/Music/A/{i}.flac', title='x', album='Mine', artist='V') for i in (1, 2)]
    album = recs(path='/mnt/mmc/Music/A/1.flac', album='Mine', artist='V', kind=4, id_=1)
    hold.songs_page('localclass_page', [album], sel=0, cls=0xf003)
    hold_.answers(hold, fw, 'getMusicByAlbum', songs)
    hold.hold()
    assert 'Remove at Next Sync' not in hold.menu() and None not in hold.menu()


def test_a_managed_folders_sheet_asks_for_the_folder(fw, ui, st, recs, mcl):
    hold = tether_hold(fw, ui, st, recs, mcl, ['Music/Jazz/1.flac', 'Music/Jazz/'], removing=['Music/Jazz/'])
    C.memmove(C.addressof(fw.var('fw_ctx_g_folder_path', C.c_char)), b'/mnt/mmc/Music\0', 15)
    hold.songs_page('folder_page', [recs(name=n, kind=4) for n in ('Jazz', 'Rock')], sel=0)
    hold.hold()
    assert hold.menu()[-2:] == [None, 'Keep After All']
    hold.pick('Keep After All')
    assert hold.card.files['/mnt/data/tether/removing'] == b''
    assert b'"type": "keep_request", "path": "Music/Jazz/"' in hold.card.files['/mnt/data/tether/journal']


def test_modern_s_hold_card_in_the_light_half_is_its_paper(fw, ui, st, recs, mcl):
    hold, nav, lst, canvas = modern_hold(fw, ui, st, recs, mcl, light=1)
    paper = fw.fn('flat_page', C.c_uint)() | 0xff000000
    assert canvas.row(nav[1] + 20, 60, 314) == [paper] * 254 and canvas.row(nav[1] + 43, 60, 314) == [rgba(0xd1d1d6)] * 254


def test_modern_s_play_mode_choices_are_the_card_s_rows(fw, ui, st, recs, mcl):
    """Repeat's six choices, four showing: the rest a wheel away."""
    hold, nav, lst, canvas = modern_hold(fw, ui, st, recs, mcl)
    hold.pick('Repeat')
    rows = [ui.nodes[i].rect() for i in ui.kids(hold.view())]
    assert len(rows) == 6 and all((x, w, h) == (0, 294, 48) for x, _, w, h in rows)
    assert ui.nodes[ui.lookup(hold.dialog, 'list_view', 1)].rect()[3] == 4 * 48


def test_modern_keeps_stocks_toast(fw, ui, st, recs, mcl):
    """As on main, where Modern's dialogs were stock's: no toast box."""
    canvas = Canvas(fw)
    theme(fw, MODERN)
    toast = Ui(fw).window('msginfo_dialog', kind='dialog')
    paint_bg(fw, toast, canvas)
    assert '_toast' not in toast.props and not canvas.boxes


@pytest.mark.parametrize('text', ['Done', 'x' * 40])
def test_tethers_toast_takes_the_bars_place_a_capsule_inside_the_glass(fw, ui, st, recs, mcl, text):
    """dialog.toast.y, .px, .w and .pill: the bar's strip cleared to the page, which hides the crown; the box 4 px down,
    a line's capsule 24 px high, round at its ends and 14 px wider than its text each side, at most 236 px and centred,
    in a 1 px ring; its line 4 px under its top, as wide as the wrapped lines (16 px in from the widest box's sides);
    the window clear."""
    canvas = Canvas(fw)
    theme(fw, 4)
    t = Ui(fw)
    toast = t.window('msginfo_dialog', kind='dialog')
    label = t.add('hscroll_label', toast, (0, 140, 375, 30))
    t.set_text(label, text)
    paint_bg(fw, toast, canvas)
    (bar, _, _), ((x, y, w, h), _, r), (inner, _, ri) = canvas.boxes
    assert bar[:3] == (0, 0, 375) and (y, h, r) == (4, 24, 12) and inner == (x + 1, 5, w - 2, 22) and ri == 11
    assert w == min(10 * len(text) + 28, 236) and abs(2 * x + w - 375) <= 1
    assert label.box[:3] == ((375 - 204) // 2, 4 + 4, 204) and toast.props['style:normal:bg_color'] == 0


def classic_modern_hold(fw, ui, st, recs, mcl, light=0):
    """Now Playing's hold menu under Classic Modern, on Classic's set, as modern_hold's."""
    theme(fw, 3, LIGHT=str(light).encode())
    hold_.use_set(st, hold_.CLASSIC)
    st('theme').value = 3
    hold = hold_.Hold(fw, ui, st, recs, mcl).now_playing([hold_.song(recs, i) for i in range(3)])
    hold.hold()
    hold.menu()
    canvas = Canvas(fw)
    for paint in ('ringnav_paint_bg', 'ringnav_paint'):
        fw.fn(paint, C.c_int, C.c_void_p, C.c_void_p)(hold.dialog, canvas.addr)
    box = lambda name: ui.nodes[ui.lookup(hold.dialog, name, 1)].rect()
    return hold, box('view_navbar'), box('list_view'), canvas


def test_classic_modern_s_hold_menu_is_the_card_on_classic_s_32_px_rows(fw, ui, st, recs, mcl):
    """The card, header, foot and ring as Modern's, on Classic's rows: six of 32 px fit where Modern's four of 48 do."""
    hold, nav, lst, canvas = classic_modern_hold(fw, ui, st, recs, mcl)
    rows = [ui.nodes[item].rect() for item in ui.kids(hold.view())]
    assert len(rows) == len(hold_.PLAYING_ROWS) and all((x, w, h) == (0, 294, 32) for x, _, w, h in rows)
    assert nav[0::2] == (40, 294) and nav[3] == 44 and lst == (40, nav[1] + 44, 294, min(6, len(rows)) * 32)
    assert lst[1] + lst[3] + 10 <= 308  # HOLD_FOOT clear of the glass's corner, as Modern's


@pytest.mark.parametrize('flat', ['Modern', 'Classic Modern'])
@pytest.mark.parametrize('light', [0, 1])
def test_the_flat_hold_card_s_title_reads_on_its_paper(fw, ui, st, recs, mcl, flat, light):
    """The title's white is stock's raw colour, which the style hook flips at each paint: the half's dark ink on the
    light paper, white on the dark."""
    hold = (modern_hold if flat == 'Modern' else classic_modern_hold)(fw, ui, st, recs, mcl, light)[0]
    title = ui.lookup(hold.dialog, 'scrlabel_title', 1)
    stored = ui.nodes[title].props['style:normal:text_color'] & 0xffffffff
    st('paint_w', C.c_void_p).value = title
    fw.mock('tk_str_end_with', lambda s, end, *_: C.string_at(s).endswith(C.string_at(end)))
    c = C.c_uint(stored)
    fw.fn('ringnav_style_color', C.c_void_p, C.c_void_p, C.c_void_p, C.c_char_p, C.c_uint)(C.byref(c), None, b'text_color', 0)
    drawn = c.value & 0xffffff
    assert (max(drawn >> s & 255 for s in (0, 8, 16)) <= 0x20) if light else drawn == 0xffffff, hex(drawn)
