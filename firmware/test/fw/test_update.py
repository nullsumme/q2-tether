"""Software Update (src/ui/system/update.c): System Update's Version, Channel and Check for Updates rows, the
channel's manifest checked on a worker thread, the offer's update.tar downloaded to the card and checked, then
installed through System Update's TF card update."""
import ctypes as C
import hashlib
import json

import host
from conftest import Files
from test_nav_painters import click, g, label_of, system_update
from test_onlinematch import Net

BASE = 'https://github.com/nullsumme/q2-tether/releases/download/updates/'
TAR_URL = 'https://github.com/nullsumme/q2-tether/releases/download/fw-v0.2.0/update.tar'
MB = 1 << 20


def tar(code='V020t', size=2 * MB):
    """An update.tar's start as tools/build.py writes it: firmware_v20.info first, the model and identity, padded."""
    head = b'firmware_v20.info'.ljust(512, b'\0') + f'Shanling Q2\n{code}\n'.encode().ljust(512, b'\0')
    return head + bytes(size - len(head))


def manifest(data=None, **change):
    data = tar() if data is None else data
    m = dict(channel='stable', version='0.2.0', code='V020t', build='3800', url=TAR_URL, size=str(len(data)),
             sha256=hashlib.sha256(data).hexdigest(), tether='1')
    return json.dumps({**m, **change}).encode()


class Q2:
    """The page and everything around it: the network (Net), the card (Files, statfs), the worker thread, which runs
    when the test says or at pthread_join, the row's timer, and the dialogs (toasts, confirms answered by answer)."""
    def __init__(self, fw, replies=(), card=True, free=4096 * MB, starts=True, answer=10, wifi=3, **config):
        self.fw, self.toasts, self.asked, self.timers, self.start, self.answer = fw, [], [], [], None, answer
        self.ui, self.view, self.settings = system_update(fw, **config)
        self.version, self.channel, self.check = self.view.children[:3]
        self.net = Net(fw, replies)
        self.files = Files(fw)
        g(fw, 'g_backlight_status', 1)
        fw.mock('fw_curl_easy_getinfo', self.getinfo)
        fw.mock('get_wifisignal', lambda *_: wifi)
        fw.mock('fw_pthread_create', self.create if starts else lambda *_: 11)
        fw.mock('fw_pthread_join', lambda *_: self.run())
        fw.mock('timer_add', lambda fn, ctx, ms, *_: self.timers.append(fn) or 7)
        fw.mock('navigator_to_with_context', self.navigate)
        fw.mock('navigator_window_is_exist', lambda *_: 0)
        fw.mock('reset_poweroptions_timer', lambda *_: 0)
        fw.mock('fw_access', lambda path, *_: 0 if (C.string_at(path) == b'/tmp/mmc_add' and card) or
                C.string_at(path).decode() in self.files.files else -1)
        fw.mock('fw_statfs', lambda path, out, *_: self.statfs(out, free))
        fw.mock('fw_fflush', lambda *_: 0)
        fw.mock('fw_fsync', lambda *_: 0)
        fw.mock('fw_fileno', lambda f, *_: f)
        self.navigated: list = []
        fw.mock('navigator_to', lambda page, *_: self.navigated.append(C.string_at(page).decode()))
        fw.mock('fwupdate_tf', lambda *_: 0)

    @staticmethod
    def statfs(out, free):
        words = (C.c_uint * 32).from_address(out)
        words[1], words[7] = 4096, free // 4096
        return 0

    def getinfo(self, c, what, out, *_):
        C.cast(out, C.POINTER(C.c_long))[0] = 200
        return 0

    def create(self, thread, attr, start, arg, *_):
        C.c_ulong.from_address(thread).value = 1
        self.start = start
        return 0

    def run(self):
        start, self.start = self.start, None
        if start:
            C.CFUNCTYPE(C.c_void_p, C.c_void_p)(start)(None)

    def navigate(self, name, info, *_):
        text = C.string_at(info + 8).decode()
        if C.string_at(name) == b'dialog/msginfo_dialog':
            self.toasts.append(text)
            return 0
        self.asked.append(text)
        return self.answer

    def tick(self):
        return C.CFUNCTYPE(C.c_int, C.c_void_p)(self.timers[-1])(None)

    def text(self, row):
        return self.ui.text(label_of(row))

    def press(self, row=None):
        click(self.ui, row or self.check)

    def finish(self):
        """The worker runs, then the row's timer sees it end."""
        self.run()
        return self.tick()


def test_the_rows_show_the_installed_version_and_the_build_on_a_tap(fw):
    q2 = Q2(fw)
    assert q2.text(q2.version) == f'Version: {host.tools_build.VERSION}'
    q2.press(q2.version)
    assert q2.toasts == [f'Stable release · {host.tools_build.TAG}']


def test_the_installed_build_is_the_newest(fw):
    q2 = Q2(fw, {BASE: manifest(code=host.tools_build.TAG, version=host.tools_build.VERSION)})
    q2.press()
    assert q2.text(q2.check) == 'Checking…' and q2.tick() == 8  # RET_REPEAT while it runs
    assert q2.finish() == 0
    assert q2.net.urls == [BASE + 'firmware-stable.json']
    assert q2.text(q2.check) == 'Up to Date' and q2.toasts == ['Tether is up to date']


def test_an_older_build_of_the_same_channel_is_not_offered(fw):
    q2 = Q2(fw, {BASE: manifest(code='V00Zt', build='0')})  # the host build's number is 0
    q2.press()
    q2.finish()
    assert q2.text(q2.check) == 'Up to Date'


def test_the_development_channel_is_asked_for_its_own_manifest(fw):
    q2 = Q2(fw, {BASE: manifest(channel='dev', version='0.1.0 dev 3800', code='V2XKd')}, UPDATECHANNEL=b'dev')
    q2.press()
    q2.finish()
    assert q2.net.urls == [BASE + 'firmware-dev.json'] and q2.text(q2.check) == 'Install 0.1.0 dev 3800'


def test_no_answer_or_a_bad_manifest_says_so(fw):
    for reply in (None, b'not json', manifest(sha256='x' * 64), manifest(code='V20'), manifest(url='http://x/'),
                  manifest(size='12')):
        q2 = Q2(fw, {BASE: reply} if reply else {})
        q2.press()
        q2.finish()
        assert q2.text(q2.check) == "Can't reach the update server", reply


def test_without_wi_fi_nothing_is_asked(fw):
    q2 = Q2(fw, wifi=0)
    q2.press()
    assert q2.toasts == ['Connect to Wi-Fi first'] and not q2.timers


def test_a_worker_that_cannot_start(fw):
    q2 = Q2(fw, starts=False)
    q2.press()
    assert q2.text(q2.check) == "Can't start the download"


def offered(fw, data=None, **q2):
    data = tar() if data is None else data
    q2 = Q2(fw, {BASE: manifest(data), TAR_URL: data}, **q2)
    q2.press()
    q2.finish()
    assert q2.text(q2.check) == 'Install 0.2.0'
    return q2


def test_an_offer_downloads_checks_and_installs(fw):
    data = tar()
    q2 = offered(fw, data)
    q2.press()
    assert q2.asked == ['Install Tether 0.2.0?']  # the confirm's first line; its second follows
    assert q2.text(q2.check) == 'Downloading 0%'
    assert q2.finish() == 0  # the worker done; the install starts on this pass: the page is on top
    assert q2.files.files == {'/mnt/mmc/update.tar': data}
    assert fw.calls('fwupdate_tf') and not q2.navigated
    assert q2.text(q2.check) == 'Install 0.2.0'
    q2.press()  # Cancel on stock's confirm: Install again asks stock again, no download
    assert q2.tick() == 0 and len(fw.calls('fwupdate_tf')) == 2 and len(q2.net.urls) == 2


def test_an_install_opens_system_update_when_the_user_left_it(fw):
    q2 = offered(fw)
    q2.press()
    q2.ui.top = q2.ui.window('home_page')
    q2.run()
    assert q2.tick() == 8 and q2.navigated == ['systemset/fwupdate_page'] and not fw.calls('fwupdate_tf')
    assert q2.tick() == 0 and not fw.calls('fwupdate_tf')  # left again before it came: no install


def test_a_damaged_download_is_dropped(fw):
    q2 = offered(fw, tar())
    q2.net.replies[TAR_URL] = tar(code='V030t')  # not what the manifest hashed
    q2.press()
    q2.finish()
    assert q2.text(q2.check) == 'The download is damaged' and q2.files.files == {}
    assert not fw.calls('fwupdate_tf')


def test_a_failed_download_is_dropped(fw):
    q2 = offered(fw)
    del q2.net.replies[TAR_URL]
    q2.press()
    q2.finish()
    assert q2.text(q2.check) == 'The download failed' and q2.files.files == {}


def test_a_download_can_be_stopped(fw):
    q2 = offered(fw)
    q2.press()
    q2.press()  # while it runs: Stop the download?
    assert q2.asked[-1] == 'Stop the download?' and q2.text(q2.check) == 'Stopping…'
    q2.finish()
    assert q2.text(q2.check) == 'Download stopped' and q2.files.files == {}


def test_a_declined_offer_downloads_nothing(fw):
    q2 = offered(fw, answer=0)
    q2.press()
    assert q2.asked and len(q2.net.urls) == 1 and q2.text(q2.check) == 'Install 0.2.0'


def test_an_offer_needs_the_card(fw):
    q2 = offered(fw, card=False)
    q2.press()
    assert q2.toasts == ['Put a card in the Q2 first'] and not q2.asked


def test_an_offer_needs_room_for_it_twice_and_more(fw):
    q2 = offered(fw, free=60 * MB)
    q2.press()
    assert q2.toasts == ['The card needs 68 MB free'] and not q2.asked


def test_the_channel_cannot_change_while_the_worker_runs(fw):
    q2 = Q2(fw, {BASE: manifest()})
    q2.press()
    q2.press(q2.channel)
    assert q2.toasts == ['Wait for the update to finish'] and q2.text(q2.channel) == 'Channel: Stable'


def test_usb_storage_stops_a_download(fw):
    q2 = offered(fw)
    q2.press()
    fw.fn('update_stop', None)()
    assert q2.files.files == {} and not q2.start
    fw.fn('update_stop', None)()  # none running: nothing
