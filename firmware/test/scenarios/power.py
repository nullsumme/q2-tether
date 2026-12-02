"""Power: idle sleep by screen and playback state, the dark wheel, the watchdog record and the Wi-Fi signal."""
from q2emu import *

# The screen-off pass idles SCREEN_OFF_SLEEP_MS, and a screen-on pass with no input or animation for
# IDLE_MS idles IDLE_SLEEP_MS. No file is touched.
inp_hook=HOOKS['window_manager_dispatch_input_event'][0]
m=PowerMachine()
m.byte(syms['g_backlight_status'],0); assert m.pass_(1)[1]==[O['SCREEN_OFF_SLEEP_MS']] and not m.writes and not m.opens; passed()
# An update from a build with Low Power on: LOWPOWER=1 left in config.ini and its marker on flash do nothing.
m=PowerMachine({'LOWPOWER':'1'},files={'/mnt/data/q2pod-cpu1':b''}); m.byte(syms['g_backlight_status'],0)
assert m.pass_(1)[1]==[O['SCREEN_OFF_SLEEP_MS']] and not m.writes and not m.opens and '/mnt/data/q2pod-cpu1' in m.files; passed()
# Dark with nothing playing and the DAC off (check_dacoff_state's -1), a pass idles DARK_IDLE_SLEEP_MS;
# playing, a DAC still counting, or a Wake press that may get its second, SCREEN_OFF_SLEEP_MS.
m=PowerMachine(); m.handlers.pop(syms['mclGetPlayStatus'],None); m.byte(syms['g_backlight_status'],0)
off=O['SCREEN_OFF_SLEEP_MS']
for play,dac,want in ((3,-1,O['DARK_IDLE_SLEEP_MS']),(2,-1,off),(3,5,off),(1,-1,O['DARK_IDLE_SLEEP_MS'])):
    m.word(0xa50084,play); m.word(syms['g_dacoff_time'],dac&0xffffffff)
    assert m.pass_(1)[1]==[want],(play,dac); passed()
m=PowerMachine({'WAKEDOUBLE':'1'}); m.handlers.pop(syms['mclGetPlayStatus'],None); m.word(0xa50084,3)
m.byte(syms['g_backlight_status'],0); m.word(syms['g_dacoff_time'],0xffffffff); m.handlers[inp_hook+12]='stock_input'
assert m.pass_(1)[1]==[O['DARK_IDLE_SLEEP_MS']]  # reads Wake
m.call(O['KEY_CENTER'],address=inp_hook,args=(m.wm,m.event,0,0),event_type=O['EVT_KEY_DOWN'],gap=0,clear=False)
assert m.pass_(1)[1]==[O['SCREEN_OFF_SLEEP_MS']] and m.pass_(O['WAKE_MS'])[1]==[O['DARK_IDLE_SLEEP_MS']]; passed()
m=PowerMachine(); m.animating=1; m.pass_(1)  # idle pacing
assert m.pass_(O['IDLE_MS'])[1]==[]; m.animating=0
assert m.pass_(1)[1]==[O['IDLE_SLEEP_MS']] and not m.writes; passed()
inp=HOOKS['window_manager_dispatch_input_event'][0]; m.handlers[inp+12]='stock_input'
m.call(address=inp,args=(m.wm,m.event,0,0),gap=0); assert m.pass_(1)[1]==[]; passed()  # input: full speed again
# A wheel press tick_gate drops is no input to the idle clock; one with a frame behind it is.
m=PowerMachine(); m.handlers[inp+12]='stock_input'; m.animating=1; m.pass_(1); m.pass_(O['IDLE_MS']); m.animating=0; assert m.pass_(1)[1]==[O['IDLE_SLEEP_MS']]
m.call(address=inp,args=(m.wm,m.event,0,0),event_type=O['EVT_KEY_DOWN'],gap=0); assert m.pass_(1)[1]==[O['IDLE_SLEEP_MS']]
m.word(payload_syms['wheel_frame_at'],m.now); m.call(address=inp,args=(m.wm,m.event,0,0),event_type=O['EVT_KEY_DOWN'],gap=0); assert m.pass_(1)[1]==[]; passed()
# A dark wheel turn keeps stock's pace: no idle for DARK_TURN_MS after a tick tick_gate passes, the same
# millisecond included; a tick it drops (no ring frame) leaves the dark idle.
m=PowerMachine(); m.handlers[inp+12]='stock_input'; m.byte(syms['g_backlight_status'],0); assert m.pass_(1)[1]==[O['SCREEN_OFF_SLEEP_MS']]
m.word(payload_syms['wheel_frame_at'],(m.now-O['WHEEL_FRESH_MS'])&0xffffffff)  # no finger behind this one
m.call(address=inp,args=(m.wm,m.event,0,0),event_type=O['EVT_KEY_DOWN'],gap=0,clear=False); assert m.pass_(1)[1]==[O['SCREEN_OFF_SLEEP_MS']]
m.word(payload_syms['wheel_frame_at'],m.now); m.call(address=inp,args=(m.wm,m.event,0,0),event_type=O['EVT_KEY_DOWN'],gap=0,clear=False)
assert m.pass_(0)[1]==[] and m.pass_(O['DARK_TURN_MS']-1)[1]==[] and m.pass_(1)[1]==[O['SCREEN_OFF_SLEEP_MS']]; passed()
# Now Playing keeps stock's pace only while its visualizer repaints; idle, it idles like any page.

m=Live(); m.handlers[payload_syms['visualizer_live']]='v:live'; m.live=1
m.top=m.node('window','playing_page'); m.pass_(1)
assert m.pass_(O['IDLE_MS'])[1]==[]; m.live=0; assert m.pass_(1)[1]==[O['IDLE_SLEEP_MS']]; passed()
# Standby limit (docs/internals.md#standby-limit): with a limit, toolsIntoStandby's suspend runs
# between the RTC wake alarm's set (the limit past since_epoch) and its clear. A resume at or past the
# alarm powers off on the next pass (poweroff_page), once, unless a cable is in or the music plays; a
# key's resume before it, an unreadable RTC or a refused alarm leave it on. Off, no file is touched.

start=1792363806
m=StandbyMachine(key=600); assert m.standby()==['suspend'] and not m.opens and not m.off(); passed()
for i in (1,2,3):
    alarm=start+O[f'STANDBY_LIMIT_{i}']*3600; m=StandbyMachine({'STANDBYLIMIT':str(i)})
    assert m.standby()==[('alarm',0),('alarm',alarm),'suspend',('alarm',0)] and m.rtc==alarm
    assert m.off() and not m.off(); passed()
limit=O['STANDBY_LIMIT_2']*3600; m=StandbyMachine({'STANDBYLIMIT':'2'},key=600)
assert m.standby()==[('alarm',0),('alarm',start+limit),'suspend',('alarm',0)] and not m.alarm and not m.off()
m.key=None; assert m.standby()[1]==('alarm',start+600+limit) and m.off(); passed()  # the next one counts from zero
m=StandbyMachine({'STANDBYLIMIT':'1'}); m.alarm=start+60; assert m.standby()[:2]==[('alarm',0),('alarm',start+3600)]; passed()
m=StandbyMachine({'STANDBYLIMIT':'1'},key=7200,readable=False); assert m.standby()==['suspend'] and not m.off(); passed()
m=StandbyMachine({'STANDBYLIMIT':'1'},key=7200,refuse=True); assert m.standby()==[('alarm',0),'suspend'] and not m.off(); passed()
for usb,play in ((1,3),(0,2)):  # a cable in, or playing: it stays on, and no later pass powers off
    m=StandbyMachine({'STANDBYLIMIT':'1'}); m.standby(); m.byte(syms['g_usbdet_value'],usb); m.word(0xa50084,play)
    assert not m.off() and not m.off(); passed()
# Hardware watchdog and the state record (docs/internals.md#watchdog). The first pass opens
# /dev/jz_watchdog and starts it at WDT_MS, every pass feeds it, Standby stops it around the suspend
# and starts it again, and a clean end stops it and removes the record; nothing is fed or written
# after. No device, or a refused start: tried once, and the record is kept all the same. The record
# is rewritten only when it changes, and as suspending just before Standby's suspend.

m=WatchdogMachine(key=600); m.pass_(1)
assert m.wdt_opens==1 and m.ioctls==[(3,WDT_START,O['WDT_MS'])],(m.ioctls)
assert m.record()==b'screen:on power:running cable:out battery:0 play:paused out:jack\n',m.record()
m.pass_(1); m.pass_(1); assert m.ioctls[1:]==[(3,WDT_FEED)]*2 and m.wdt_opens==1 and len(m.records)==1; passed()
level(m,57,0); m.pass_(1); assert m.records[-1]==(RECORD,b'screen:on power:running cable:out battery:57 play:paused out:jack\n')
n=len(m.records); m.pass_(1); assert len(m.records)==n  # unchanged: not rewritten
m.byte(syms['g_backlight_status'],0); m.byte(syms['g_usbdet_value'],1); m.pass_(1)
assert m.records[-1][1]==b'screen:off power:running cable:in battery:57 play:paused out:jack\n'; passed()
m.ioctls=[]; assert m.standby()==[('wdt',WDT_STOP),'suspend',('wdt',WDT_START)],m.events
assert m.records[-1][1]==b'screen:off power:suspending cable:in battery:57 play:paused out:jack\n'
m.pass_(1); assert m.records[-1][1].startswith(b'screen:off power:running') and m.ioctls[-1]==(3,WDT_FEED); passed()
m=WatchdogMachine({'STANDBYLIMIT':'1'}); m.pass_(1)
assert m.standby()==[('alarm',0),('alarm',start+3600),('wdt',WDT_STOP),'suspend',('wdt',WDT_START),('alarm',0)],m.events; passed()
# a known long pass (an import, a folder add) counts WDT_LONG_MS; the next pass, after it, WDT_MS again
m=WatchdogMachine(key=600); m.pass_(1); m.ioctls=[]
for _ in range(2): m.call(address=payload_syms['ringnav_wdt_long'],args=(0,0,0,0),gap=0)  # once while it runs
assert m.ioctls==[(3,WDT_STOP),(3,WDT_START,O['WDT_LONG_MS'])],m.ioctls; m.ioctls=[]
m.pass_(1); assert m.ioctls==[(3,WDT_STOP),(3,WDT_START,O['WDT_MS'])],m.ioctls; m.ioctls=[]
m.pass_(1); assert m.ioctls==[(3,WDT_FEED)] and O['WDT_LONG_MS']>O['WDT_MS']==60000; passed()
# a clean end: the watchdog stops, the record goes, and nothing is fed or written after it
m=WatchdogMachine(key=600); m.pass_(1); m.ioctls=[]
m.call(address=payload_syms['ringnav_clean_end'],args=(0,0,0,0),gap=0)
assert m.ioctls==[(3,WDT_STOP)] and RECORD not in m.files; n=len(m.records); m.ioctls=[]
level(m,5,0); m.pass_(1); assert not m.ioctls and len(m.records)==n and RECORD not in m.files; passed()
m=WatchdogMachine(key=600,fd=-1); m.pass_(1); m.pass_(1)
assert m.wdt_opens==1 and not m.ioctls and m.record() and m.standby()==['suspend']; passed()
m=WatchdogMachine(key=600,refuse_start=True); m.pass_(1); m.pass_(1)
assert m.ioctls==[(3,WDT_START,O['WDT_MS'])] and m.record() and m.standby()==['suspend']; passed()

# The Wi-Fi signal (system.c ringnav_wifi_signal): networkGetWifiSignal, which the status bar and
# the network monitor thread each call about once a second, reads the driver's rx_signal and never
# sends stock's SIOCGIWSTATS, whose TX report takes the radio out of power save. It answers stock's
# dBm (the ioctl's unsigned level less 256, get_station's signal_strength less 100), except that
# 100% is 0 dBm, where stock wraps to -256; a missing file is 0, as stock's failed ioctl. The file
# is read again only after WIFI_SIGNAL_MS.

for pct in (0,20,35,64,99,100):
    stock,m=WifiMachine(pct,patched=False),WifiMachine(pct)
    assert stock.signal()==(pct-100 if pct<100 else -256) and stock.used()==['socket','ioctl','close']
    assert m.signal()==pct-100 and m.used()==['open','read','close']
    assert [m.text(c[1]) for c in m.calls if c[0]=='open']==[RX_SIGNAL]; passed()
m=WifiMachine(None); assert m.signal()==0 and m.used()==['open']; passed()  # no driver: as a failed ioctl
m=WifiMachine(60); assert m.signal()==-40; m.pct=30; m.calls=[]
m.now+=O['WIFI_SIGNAL_MS']-1; assert m.signal()==-40 and m.used()==[]
m.now+=1; assert m.signal()==-70 and m.used()==['open','read','close']; passed()
