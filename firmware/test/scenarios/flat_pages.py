"""The flat look's own pages, under the theme (Tether): the slider pages, Default Volume, Set Date and Set Time, a
confirm and the volume, in its one dark scheme and its one accent."""
from q2emu import *


def place(m, w, *g):
    for k, v in zip(('W_X', 'W_Y', 'W_W', 'W_H'), g): m.word(w + O[k], v)
def bare(m): m.bands = []; m.letters = []; m.rounded = []; m.image_draws = []; m.image_loads = []; m.calls = []
def bg(m, w): m.call(address=HOOKS['widget_on_paint_background'][0], args=(w, m.canvas, 0, 0), gap=0)


def on_of():
    """What is on, final: the accent's selection bar's middle row (flat.c flat_on)."""
    a = ACCENTS[ACCENT]
    return sum(((a[0] >> k & 255) + (a[1] >> k & 255)) // 2 << k for k in (0, 8, 16))


# The slider pages (navigation.c slider_open, flat_pages.c slider_paint and slider_scrub): the black paper, flat_bar's
# 36 px bar on the slider's rows 17 to 52, the caption, the number with L and R, Default Volume's pill.
FLAT_REST, FLAT_INK = 0x2c2c2e, 0xffffff  # theme.h FLAT_REST, FLAT_INK


def slider_flat(name, slider, view, label, ends, config={}, **kw):
    """test/patch.py's slider_win: stock's page as it loads, before its init."""
    m = LoadPlain(); m.config.update(config)
    s = m.node('slider', slider, **kw); lab = m.node('label', label, text='5'); l, r = (m.node('image', n) for n in ends)
    dec, add = m.node('image', 'img_dec'), m.node('image', 'img_add')
    v = m.node('view', view, [lab, s, l, r, dec, add]); nav = m.node('view', 'view_navbar', visible=0)
    win = m.node('window', name, [nav, v]); parents(m, win); m.word(win + O['W_PARENT'], m.wm)
    place(m, win, 0, 26, 375, 294); place(m, v, 0, 0, 375, 240); place(m, s, 31, 60, 313, 70); place(m, lab, 100, 15, 175, 32)
    m.top = win; m.nodes[m.wm] = {'children': [win]}; ui_loaded(m, name, win)
    m.win, m.slider, m.view, m.label = win, s, v, lab
    return m


def scrub_bands(m):
    bare(m); m.call(address=HOOKS['widget_on_paint_border'][0], args=(m.slider, m.canvas, 0, 0), gap=0); return m.bands


# Brightness: the paper alone under the children; the slider's box, the caption's; the bar under its fill, 4 of 1..10, a
# sun at each end.
m = slider_flat('backlight_page', 'slider_backlight', 'view_backlight', 'label_backlight', ('img_left', 'img_right'),
                min=1, max=10, value=4)
bare(m); bg(m, m.win)
assert m.bands == [(0, 0, 375, 294, color_t(0), *m.bands[0][5:])] and not m.image_draws and not m.letters
assert wbox(m, m.slider) == (33, 115, 309, 70) and wbox(m, m.view) == (0, 0, 375, 294)
cap = named(m, m.win, 'caption'); assert wbox(m, cap) == (16, 196, 343, 22) and m.nodes[cap]['text'] == 'Press Centre When Finished'
assert (m.nodes[cap]['style:normal:font_name'], m.nodes[cap]['style:normal:font_size']) == ('default', 17)
under, rest = round_box(scrub_bands(m), 0, 17, 309, 36, 18); lit, rest = round_box(rest, 0, 17, 36 + 273 * 3 // 9, 36, 18)
assert set(under) == {color_t(FLAT_REST)} and set(lit) == {color_t(on_of())} and not rest
assert [n for n, _ in qs_arts(m)] == ['flat_drop_dim', 'flat_drop_bright_qd'] and m.lcd_colors() == LCD_COLORS; passed()
# Max Volume: the speakers, the number over the bar, no triangle and no band's repaint on a step.
m = slider_flat('maxvol_page', 'slider_maxvol', 'view_maxvol', 'label_vol', ('img_volleft', 'img_volright'), max=100, value=50)
assert wbox(m, m.label) == (0, 85, 375, 34) and m.nodes[m.label]['visible'] == 1
assert wbox(m, m.slider) == (33, 115, 309, 70) and not [h for h in m.nodes[m.slider].get('handlers', []) if h[0] == O['EVT_VALUE_CHANGING']]
scrub_bands(m); assert [n for n, _ in qs_arts(m)] == ['flat_spk_quiet', 'flat_spk_loud_qd']; passed()
# Balance: the number over the bar, L and R at its ends in the bold face, quiet; no marks in the bar.
m = slider_flat('balance_page', 'slider_balance', 'view_balance', 'label_balance', ('img_left', 'img_right'), min=-10, max=10, value=0)
L, R = [next(c for c in m.nodes[m.win]['children'] if m.nodes[c].get('text') == t) for t in 'LR']
assert wbox(m, m.label) == (0, 85, 375, 34) and m.nodes[m.label]['visible'] == 1 and wbox(m, L) == (37, 89, 20, 26) and wbox(m, R) == (318, 89, 20, 26)
assert {(m.nodes[w]['style:normal:font_name'], m.nodes[w]['style:normal:font_size']) for w in (L, R)} == {('bold', 21)}
scrub_bands(m); assert not m.image_draws; passed()


def boot_flat(on=1, **config):
    """test/patch.py's boot_page."""
    SETUP[:] = [lambda k: (k.config.update(config), k)]
    try: q = LoadQueue(queue=1)
    finally: SETUP.clear()
    win = q.ready = QueueMachine.bootvol(q); parents(q, win); q.word(win + O['W_PARENT'], q.wm); place(q, win, 0, 26, 375, 294)
    q.bar_title = q.node('hscroll_label', 'label_title'); q.word(syms['system_bar'], q.node('window', 'system_bar', [q.bar_title]))
    q.view = named(q, win, 'view_bootvol'); q.nav = named(q, win, 'view_navbar'); place(q, q.view, 0, 50, 375, 240); place(q, q.slider, 31, 60, 313, 70)
    q.nodes[q.title]['text'] = 'Default Volume'; q.nodes[q.switch]['image'] = 'switch_on' if on else 'switch_off'; q.nodes[q.view]['visible'] = on
    q.below = q.top; q.stack = [q.top]; q.nodes[q.wm] = dict(type='window_manager', name='', children=[q.top, win], visible=1)
    kids = q.nodes[q.nav]['children']; q.nodes[q.nav]['children'] = []; ui_loaded(q, 'playset/bootvol_page', win); q.nodes[q.nav]['children'] = kids
    q.win = q.top = win; q.stack.append(win); return q


# Default Volume, On and Off: the pill at rest, the half that holds in what is on, both words white in the bold face; the
# hit box round the pill.
for on in (1, 0):
    q = boot_flat(on); bare(q); bg(q, q.win); letters = q.letters
    assert q.bands[0][:5] == (0, 0, 375, 294, color_t(0))
    track, rest = round_box(q.bands[1:], 128, 32, 120, 36, 18); cell, rest = round_box(rest, 188 if on else 128, 32, 60, 36, 18)
    assert set(track) == {color_t(FLAT_REST)} and set(cell) == {color_t(on_of())} and not rest
    ink = color_t(FLAT_INK) | 0xff000000
    assert [(t['text'], t['rect'], t['font']) for t in letters] == [('Off', (128, 32, 60, 36), ('bold', 19)), ('On', (188, 32, 60, 36), ('bold', 19))]
    assert [t['color'] for t in letters] == ([ink, 0xffffffff] if on else [0xffffffff, ink])
    assert wbox(q, named(q, q.win, 'switch_hit')) == (125, 28, 125, 44) and wbox(q, q.slider) == (33, 115, 309, 70); passed()


def time_flat(flag=1, vals=(4, 10, 4, 16, 42), **config):
    """test/patch.py's time_form: stock's Set Time page as it loads, through stock's init."""
    m = LoadPlain(); m.config.update(config); m.u.mem_write(syms['g_time24h_flag'], bytes([flag]))
    names = ('tselector_year', 'tselector_month', 'tselector_day', 'tselector_hour', 'tselector_min')
    sels = [m.node('text_selector', n, options=o) for n, o in zip(names, (31, 12, 31, 24, 60))]
    for s, v in zip(sels, vals): m.word(s + O['SELECTOR_INDEX'], v); m.byte(s + 0x34, 255)
    backs = [m.node('view', 'view_back') for _ in '12']; dot = m.node('image', 'img_dot')
    pd = m.node('view', 'view', [backs[0], *sels[:3]]); pt = m.node('view', 'view', [backs[1], *sels[3:], dot])
    slide = m.node('slide_view', 'slide_view', [m.node('view', 'view_date', [pd]), m.node('view', 'view_time', [pt])], value=0)
    ind, ok = m.node('slide_indicator', 'slide_indicator'), m.node('button', 'btn_enter', text='OK'); m.byte(ok + 0x34, 255)
    nav = m.node('view', 'view_navbar', [m.node('label', 'title', text='Manual')], visible=0)
    body = m.node('view', 'slide_view_view', [slide, ind, ok]); win = m.node('window', 'manualtime_page', [nav, body])
    parents(m, win); m.word(win + O['W_PARENT'], m.wm); place(m, win, 0, 26, 375, 294); place(m, body, 0, 0, 375, 240)
    place(m, slide, 0, 0, 375, 240); place(m, ok, 44, 181, 287, 40)
    for s, g in zip(sels, ((44, 0, 80, 170), (182, 0, 55, 170), (274, 0, 55, 170), (61, 0, 100, 170), (224, 0, 100, 170))): place(m, s, *g)
    m.top = win; m.nodes[m.wm] = {'children': [win]}; ui_loaded(m, 'systemset/manualtime_page', win)
    m.handlers[int(manifest['patch_symbols']['stock_manualtime_trampoline'], 16)] = 'stock_manualtime'
    assert m.call(address=HOOKS['systemset_manualtime_page_init'][0], args=(win, 0, 0, 0), gap=0) == 0
    m.win, m.sels, m.slide, m.ok = win, sels, slide, ok
    return m


# Set Date and Set Time (clock.c time_paint_flat): the paper, the cells, the field being set in what is on, the rest
# grey; Save a pill on the prompts' row, its touch the pill; the clock's face flat_.
m = time_flat(); bare(m); bg(m, m.win)
assert m.bands[0][:5] == (0, 0, 375, 294, color_t(0)) and wbox(m, m.ok) == (127, 224, 121, 36) and m.nodes[m.ok]['text'] == 'Save'
texts = {t['text']: t for t in m.letters}; assert {'Nov', '05', 'Save'} <= set(texts) and not qs_arts(m)
m.nodes[m.slide]['value'] = 1; bare(m); bg(m, m.win); texts = {t['text']: t for t in m.letters}
assert {'16', '42', ':', 'Save'} <= set(texts) and [n for n, _ in qs_arts(m)] == ['flat_clock_face_d']
assert m.lcd_colors() == LCD_COLORS; passed()


def confirm_flat(boot=lambda m: None, **config):
    """Shut Down?: stock's confirminfo_dialog as its asset leaves it; boot(m) after the config (boot_set: the theme on
    its own set)."""
    m = Machine(); m.config.update(config); boot(m)
    d = m.node('dialog', 'confirminfo_dialog'); m.word(d + O['W_PARENT'], m.wm); place(m, d, 0, 0, 375, 320); m.top = d; m.clip = (0, 0, 375, 320)
    m.char_px = 52.6 / 6; m.image_size = (315, 68)
    cells = [m.entry(d, O['CONFIRM_TOP'] + i * 48) for i in range(2)]
    for b, name, text in zip(cells, ('img_cancel', 'img_enter'), ('Cancel', 'OK')):
        m.nodes[b].update(type='button', name=name, text=text); place(m, b, 0, m.get(b + O['W_Y']), 375, 48)
    prompt = m.node('hscroll_label', '', text='Shut Down?'); place(m, prompt, 10, 79, 355, 24)
    m.nodes[d]['children'] = [*cells, prompt]; parents(m, d)
    return m, d, cells


# A confirm (navigation.c confirm_dress, flat.c confirm_track_flat, confirm_lit, confirm_labels_flat): two 36 px pills 8
# apart on the page form's row, Cancel holding in what is on, OK grey; the words with no shadow; no image.
m, d, cells = confirm_flat(); m.paint(d)
(x0, y0, w0, h0), (x1, y1, w1, h1) = wbox(m, cells[0]), wbox(m, cells[1])
assert (y0, h0) == (y1, h1) == (250, 36) and x1 == x0 + w0 + 8 and abs(x0 + x1 + w1 - 375) <= 1 and not m.image_draws
inside = lambda x, w: {b[4] for b in m.bands if b[2] > 1 and x <= b[0] and b[0] + b[2] <= x + w and y0 <= b[1] < y0 + h0}
held, other = inside(x0, w0), inside(x1, w1)
on = color_t(on_of()); assert on in held and other == {color_t(FLAT_REST)}; passed()  # both at rest, then the held one lit
# ... with stock's delete checkbox: not a cell (the wheel stops on Delete, nothing lit behind it), its box where stock put
# it, nothing of the payload's drawn on it: stock's check_button paints itself on the paper.
m, d, cells = confirm_flat()
box = m.node('check_button', 'msg_delcheckbutton', text='Also delete source file'); place(m, box, 10, 124, 355, 24)
m.nodes[d]['children'].append(box); parents(m, d)
for _ in range(3): bare(m); m.paint(d); m.call(O['KEY_NEXT'])
bare(m); m.paint(d); on = color_t(on_of()); x1, y1, w1, h1 = wbox(m, cells[1])
assert m.selected(d) == 1 and all(x1 <= b[0] < x1 + w1 and y1 <= b[1] < y1 + h1 for b in m.bands if b[4] == on)
assert wbox(m, box) == (10, 124, 355, 24) and [l['text'] for l in m.letters] == ['Cancel', 'Delete'] and not m.image_draws; passed()


# The volume over the other windows (volume.c vol_paint): the toast's box, a thin white bar on grey between the white
# speakers, no number; the slider moved onto it.
m = Machine(); m.image_size = (12, 14)
home = m.node('window', 'home_page'); m.word(home + O['W_PARENT'], m.wm)
sv, lv = m.node('slider', 'slider_vol', max=100, value=50), m.node('label', 'label_vol')
dlg = m.node('dialog', 'volume_dialog', [sv, lv]); m.word(dlg + O['W_PARENT'], m.wm); place(m, dlg, 0, 0, 375, 320)
m.word(syms['system_bar'], m.node('window', 'system_bar')); m.nodes[m.wm] = {'children': [home, dlg]}; m.top = dlg; bare(m); bg(m, dlg)
panel = (28, O['VOL_PANEL_Y'], 319, O['VOL_PANEL_H']); y = panel[1] + panel[3] // 2 - 2
assert [(r['rect'], r['radius'], r['color']) for r in m.rounded] == [(panel, 12, 0xee2b2b2b)] and wbox(m, sv) == panel
track = {(b[0], b[2], b[4]) for b in m.bands if b[1] == y + 1 and b[2] > 1}  # a middle row: its round ends a pixel in
assert track == {(69, 225, color_t(0x6b6b6b)), (69, 111, color_t(0xffffff))}, track  # half of 227, over the rest
assert art_at(m) == [('flat_spk_quiet', (44, 273)), ('flat_spk_loud', (309, 273))] and not m.letters; passed()
