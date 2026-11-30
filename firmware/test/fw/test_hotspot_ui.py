"""hotspot_ui.c (docs/internals.md#wi-fi-setup-from-a-phone): the Wi-Fi page's Set Up from Phone row after the switch
and Scanning, with Wi-Fi on; its press starting q2hotspot and opening the QR page over its state; the page's close
stopping it; and hotspot_poll closing the page with a toast once a network is saved or the hotspot's time is up."""
import ctypes as C

from conftest import Config
from test_qr_page import Qp, World
from test_nav_display_library import Ui, button_of, titles

STATE, PID, SIGTERM = b'/tmp/q2hotspot.state', 4242, 15
ROW = 'Set Up from Phone'


class Wifi:
    """The Wi-Fi page as stock's wifimenu_rows_build leaves it (rows), then ringnav_wifirows; a press of the row starts
    the hotspot (fork answers pid) and opens the QR page as a window over it."""
    def __init__(self, fw, on=1, rows=('switch', 'scanning', 'select', 'network'), pid=PID):
        self.fw, self.ui, self.world, self.toasts = fw, Ui(fw), World(fw), []
        Config(fw)
        fw.var('g_wififlag', C.c_ubyte).value = on
        fw.mock('fw_fork', lambda *_: pid)
        fw.mock('window_create', lambda *_: self.ui.window('').addr)
        fw.mock('widget_factory_create_widget', lambda f, kind, parent, x, y, w, *_:
                self.ui.new(C.string_at(kind).decode(), parent, x, y, w, 0))
        fw.mock('navigator_to_with_context', lambda name, info, *_: self.toasts.append(C.string_at(info + 8).decode()))
        fw.mock('navigator_back', lambda *_: self.ui.wm.children.pop() and 0)
        self.page = self.ui.window('wifi_page')
        self.view = self.ui.add('scroll_view', self.page, name='scroll_view_wifi')
        for name in rows:
            self.ui.add('list_item', self.view, name=name)
        self.rows = fw.fn('ringnav_wifirows', C.c_int, C.c_void_p, C.c_void_p)
        assert self.rows(self.page.addr, None) == 0
        self.qp = fw.var('qr_page__qp', Qp)

    def press(self):
        self.ui.click(button_of(self.view, ROW))

    def ended(self, code, state=b''):
        """q2hotspot exits with code, its state file then state; hotspot_poll's next look"""
        self.world.files[STATE] = state
        def waitpid(pid, status, *_):
            assert pid == PID
            C.c_int.from_address(status).value = code << 8
            return pid
        self.fw.mock('fw_waitpid', waitpid)
        self.world.ms += 1000  # past HOTSPOT_POLL_MS
        self.fw.fn('hotspot_poll', None)()

    @property
    def running(self):
        return self.fw.fn('hotspot_running', C.c_int)()


def test_with_wifi_on_the_row_follows_the_switch_and_scanning(fw):
    w = Wifi(fw)
    assert titles(w.view) == ['switch', 'scanning', ROW, 'select', 'network']
    # a row that opens a page: the chevron
    assert any(c.props.get('image') == b'list_into' for c in w.view.children[2].children[0].children)


def test_each_rebuild_gets_one_row(fw):
    w = Wifi(fw)
    w.view.children.clear()  # stock's rebuild: its rows again, then ours
    for name in ('switch', 'scanning', 'select'):
        w.ui.add('list_item', w.view, name=name)
    w.rows(w.page.addr, None)
    assert titles(w.view) == ['switch', 'scanning', ROW, 'select']


def test_with_wifi_off_there_is_no_row(fw):
    assert titles(Wifi(fw, on=0, rows=('switch',)).view) == ['switch']


def test_a_short_list_has_the_row_last(fw):
    assert titles(Wifi(fw, rows=('switch', 'scanning')).view) == ['switch', 'scanning', ROW]


def test_no_page_no_row(fw):
    w = Wifi(fw)
    assert w.rows(None, None) == 0 and titles(w.view).count(ROW) == 1


def test_the_row_starts_the_hotspot_and_opens_its_code(fw):
    w = Wifi(fw)
    w.press()
    assert w.running and len(fw.calls('fw_fork')) == 1
    assert w.world.files[STATE] == b'phase=starting\nsay=Starting the hotspot\nsub=Wait a moment\n'
    assert w.qp.page and C.string_at(w.qp.state) == STATE
    assert w.ui.wm.children[-1].name == 'qrcode_page'
    w.press()  # once more, the page aside: nothing more starts
    assert len(fw.calls('fw_fork')) == 1


def test_a_hotspot_that_cant_start_says_so(fw):
    w = Wifi(fw, pid=-1)
    w.press()
    assert not w.running and not w.qp.page and w.toasts == ["Can't start the hotspot"]


def test_closing_the_page_stops_the_hotspot(fw):
    w = Wifi(fw)
    w.press()
    fw.fn('qr_page__qr_closed', C.c_int, C.c_void_p, C.c_void_p)(None, None)
    assert ('chapter_kill', PID, SIGTERM) in w.world.log
    w.ended(3)  # its SIGTERM end: no toast, nothing closed
    assert not w.running and w.toasts == []


def test_a_saved_network_closes_the_page_with_its_name(fw):
    w = Wifi(fw)
    w.press()
    w.ended(0, b'phase=saved\naddr=Q2-setup-070E\nsaved=FRITZ!Box 7590 HN\n')
    assert not w.running and w.ui.wm.children[-1].name == 'wifi_page'
    assert w.toasts == ['Saved: the Q2 joins FRITZ!Box 7590 HN']
    # the page's close after the end kills nothing
    assert not [e for e in w.world.log if e[0] == 'chapter_kill']


def test_the_hotspots_time_up_closes_the_page(fw):
    w = Wifi(fw)
    w.press()
    w.ended(2, b'phase=ended\n')
    assert w.toasts == ['Wi-Fi setup ended'] and w.ui.wm.children[-1].name == 'wifi_page'


def test_a_failed_start_leaves_the_page_saying_so(fw):
    w = Wifi(fw)
    w.press()
    w.ended(1, b'phase=failed\nsay=Cannot\n')
    assert not w.running and w.toasts == [] and w.ui.wm.children[-1].name == 'qrcode_page'


def test_an_end_with_the_page_already_gone_only_toasts(fw):
    w = Wifi(fw)
    w.press()
    w.ui.wm.children.pop()  # another window on top instead
    w.ui.window('home_page')
    w.ended(0, b'saved=Home\n')
    assert w.toasts == ['Saved: the Q2 joins Home'] and w.ui.wm.children[-1].name == 'home_page'


def test_poll_looks_every_half_second_and_waits_while_it_runs(fw):
    w = Wifi(fw)
    w.press()
    looks = []
    fw.mock('fw_waitpid', lambda *a: looks.append(a[0]) or 0)
    poll = fw.fn('hotspot_poll', None)
    poll()
    poll()  # the same moment: no second look
    w.world.ms += 500
    poll()
    assert looks == [PID, PID] and w.running


def test_poll_without_a_hotspot_does_nothing(fw):
    World(fw)
    fw.fn('hotspot_poll', None)()
    assert not fw.calls('fw_waitpid')


def test_smart_wifi_keeps_the_radio_while_the_hotspot_runs(fw):
    w = Wifi(fw)
    w.press()
    w.ui.wm.children.clear()  # no page that needs the network: the hotspot alone
    needed = fw.fn('smart_wifi__smart_needed', C.c_int)
    assert needed() == 1
    w.ended(3)
    assert needed() == 0
