#!/usr/bin/env python3
"""Execute the actual patched MIPS callback with stock filter and mocked UI services.
Requires unicorn==2.1.4. Does not emulate the entire device or flash hardware.
"""
import q2emu
from q2emu import *  # Machine, the mocks and the helpers

# The failed-exec path exits through the kernel, without libc's copied buffers or handlers.
m=Machine(); exited=[]
def child_syscall(u,number,unused):
    exited.append((u.reg_read(UC_MIPS_REG_V0),u.reg_read(UC_MIPS_REG_A0)))
    u.reg_write(UC_MIPS_REG_PC,0x1000000)
m.u.hook_add(UC_HOOK_INTR,child_syscall)
m.call(address=payload_syms['child_exit'],args=(127,0,0,0),gap=0)
assert exited==[(4001,127)];passed()

# Speed's 42x61 image hit targets highlight only the visible 42x24 buttons (#135).
m=Machine(); w=m.page('playermore_page'); row=m.node('button',style='s_btn_forwardspeed')
m.word(row+O['W_PARENT'],w); m.nodes[w]['children']=[row]
buttons=[]
for x in (120,177,231,283):
    e=m.entry(row,9); m.nodes[e]['type']='image'
    m.word(e+O['W_X'],x); m.word(e+O['W_W'],42); m.word(e+O['W_H'],61); buttons.append(e)
m.nodes[row]['children']=buttons; m.word(w+O['W_W'],375)
m.paint(w)
for i in range(4):
    if i: assert m.call()==11
    m.paint(w)
    inset=2
    assert m.selected(w)==i and m.rounded[0]['rect']==((120,177,231,283)[i]+inset,9+inset,42-2*inset,24-2*inset)
assert m.confirm()==11 and m.dispatched()[0][1]==buttons[-1]; passed()

# Execute the stock offset setter after cancelling an animator headed to either boundary.
# Cover selected rows and the pixel-scroll fallback.
for populated in (False,True):
    for endpoint,key,selected,want in ((0,O['KEY_NEXT'],4,204),
                                      (864,O['KEY_PREV'],5,180)):
        m=Machine(); w,es=m.page_list(20 if populated else 0)
        m.word(w+0x74,syms['g_scroll_view_vtable'])
        m.paint(w)
        m.nodes[w]['_ringnav_index']=selected if populated else -1
        top=120 if endpoint==0 else 240
        m.word(w+O['SCROLL_Y'],top)
        animator=m.alloc(0x80); m.word(animator+0x64,endpoint)
        m.word(w+O['VIEW_ANIMATOR'],animator)
        del m.handlers[syms['scroll_view_set_offset']]
        m.mock('widget_animator_scroll_create','widget_animator_on',
               'widget_animator_start','widget_dispatch_simple_event')
        assert m.call(key)==11
        active=m.get(w+O['VIEW_ANIMATOR'])
        expected=want if populated else top+(48 if endpoint==0 else -48)
        assert active==0 and m.get(w+O['SCROLL_Y'])==expected
        assert any(c[0]=='widget_animator_destroy' and c[1]==animator for c in m.calls)
        passed()

for t,off in [('scroll_view',O['SCROLL_Y']),('table_client',O['TABLE_TOP'])]:
    m=Machine(); w=m.page(t=t)
    for _ in range(20): assert m.call()==11
    assert m.get(w+off)==min(20*manifest['ring_step_pixels'],720 if t=='scroll_view' else 4560)
    assert m.call(O['KEY_PREV'])==11 and m.moved()
    for _ in range(120): m.call(O['KEY_PREV'])
    assert m.get(w+off)==0
    # Empty/short lists consume input without turning into volume changes.
    m.word(w+(O['VIEW_CONTENT_H'] if t=='scroll_view' else O['TABLE_ROWS']),0)
    assert m.call()==11 and m.get(w+off)==0
    passed()

for name in ['playing_page','volume_dialog','saverscreen_page','usbmode_page','unknown_page']:
    m=Machine(); m.page(name); assert m.call()==0 and not m.moved(); passed()
# A volume dialog in front that is not yet the window manager's key target (its open event comes on the pass's idle): the
# tick would pass it and open another dialog over it (#303). The filter steps the volume and the dialog's slider and stops
# the key, at the limit too; dark as lit.
for lit in (1,0):
    m=Machine(); m.mock('device_set_volume','write_int_config'); slider=m.node('slider','slider_vol')
    m.top=m.node('dialog','volume_dialog',[slider])
    for name,v in (('g_backlight_status',lit),('g_volume',30),('g_maxvolume',31)): m.byte(syms[name],v)
    assert [m.call(O['KEY_NEXT']) for _ in range(3)]==[11]*3 and m.u.mem_read(syms['g_volume'],1)[0]==31 and m.nodes[slider]['value']==31
    assert m.call(O['KEY_PREV'])==11 and m.u.mem_read(syms['g_volume'],1)[0]==30 and m.nodes[slider]['value']==30; passed()
for flag,value in GATES:
    m=Machine(); m.page(); m.byte(syms[flag],value); assert m.call()==0 and not m.moved(); passed()
# The Bluetooth receiver's gear opens Audio settings: its wheel navigates, while the player
# and its volume dialog still pass wheel input to stock volume handling.
for flag in (1,2):
    m=Machine(); m.page('audiosetting_page'); m.byte(syms['bt__recv_pageflag'],flag)
    assert m.call()==11 and m.moved()
    assert m.call(O['KEY_PREV'])==11 and m.moved(); passed()
    for name in ('bluetoothrecv_page','volume_dialog'):
        m=Machine(); m.page(name); m.byte(syms['bt__recv_pageflag'],flag)
        assert m.call()==0 and not m.moved(); passed()
for field in ['animating','pressed']:
    m=Machine(); m.page(); setattr(m,field,1); assert m.call()==11 and not m.moved(); passed()

m=Machine(); w=m.page('home_page','slide_menu')
assert m.call()==11 and m.get(m.get(w+O['SLIDE_ANIMATOR'])+O['ANIM_X_TO'])==(-240&0xffffffff)
assert m.call(O['KEY_PREV'])==11 and len(m.slides)==1; passed()
m=Machine(); hidden=m.node(visible=0); shown=m.node(); pages=m.node('pages',children=[hidden,shown],active=1)
m.top=m.node('window','artistinfo_page',[pages]); assert m.call()==11 and m.moved()[0][1]==shown; passed()
m.nodes[hidden]['visible']=1
assert m.call()==11 and m.moved()[0][1]==shown; passed()
m.top=m.node('window','sysset_page',[hidden,shown]); assert m.call()==11 and m.moved()[-1][1]==hidden; passed()
# Run the stock setters so incorrect shared offsets cannot make the mocks agree with a bug.
for setter,field in (('scroll_view_set_xslidable','VIEW_HORIZONTAL'),
                     ('scroll_view_set_yslidable','VIEW_VERTICAL'),
                     ('scroll_view_set_snap_to_page','VIEW_SNAP')):
    m=Machine(); vert=m.node(); excluded=m.node()
    m.word(excluded+0x74,syms['g_scroll_view_vtable'])
    value=0 if field=='VIEW_VERTICAL' else 1
    assert m.call(address=syms[setter],args=(excluded,value,0,0))==0
    assert m.u.mem_read(excluded+O[field],1)==bytes([value])
    m.top=m.node('window','sysset_page',[excluded,vert])
    assert m.call()==11 and m.moved()[0][1]==vert
    passed()
# Two navigable panes: only the pane that already holds the selection is used.
m=Machine(); a,b,_,_=m.panes(96)
m.nodes[a]['_ringnav_index']=0
assert m.call()==11 and m.call()==11
assert m.moved()[-1][1]==a
m.nodes[b]['_ringnav_index']=0
assert m.call()==11 and not m.moved(); passed()
for attribute in ['visible','enable']:
    m=Machine(); w=m.page(); m.nodes[w][attribute]=0; assert m.call()==11 and not m.moved(); passed()
# Wheel scrolling sets the offset immediately from the current viewport.
m=Machine(); w=m.page(); m.word(w+O['SCROLL_Y'],100)
assert m.call()==11 and m.moved()[0][0]=='scroll_view_set_offset' and m.moved()[0][3]==148
assert m.get(w+O['SCROLL_Y'])==148 and m.get(w+O['VIEW_ANIMATOR'])==0; passed()

# Painting establishes selection without a sacrificial button press or native focus.
m=Machine(); w,entries=m.page_list(5,extent=1000)
assert m.paint(w)==0 and m.selected(w)==0
# The bar is painted behind the rows: every band precedes the border hook, which draws nothing.
names=[c[0] for c in m.calls]
bg,border=names.index('stock_paint_bg'),names.index('stock_paint')
assert all(bg<i<border for i,n in enumerate(names) if n=='canvas_fill_rounded_rect')
assert not m.bands and not m.strokes and m.global_alpha==0
inset=O['SEL_INSET']
assert m.clip==(0,0,240,240) and m.lcd_colors()==LCD_COLORS
assert not any(m.get(e+O['W_FOCUS'])&0x80 for e in entries); passed()
# The card is inset SEL_INSET from each side, a pill.
k=Machine(); kw,_=k.page_list(5,extent=1000); k.paint(kw)
assert [(c['rect'],c['radius']) for c in k.rounded]==[((inset,0,240-2*inset,48),24)]
# A left image the round end would cut shrinks it; hidden (Folder's multi-select check) it doesn't.
for visible,radius in ((1,2),(0,24)):
    k=Machine(); kw,es=k.page_list(5,extent=1000)
    check=k.node('image','img_choice',visible=visible); k.nodes[es[0]]['children']=[check]
    for o,v in zip(('W_X','W_Y','W_W','W_H'),(8,0,50,48)): k.word(check+O[o],v)
    k.paint(kw); assert [c['radius'] for c in k.rounded]==[radius],(visible,k.rounded)
# Cards stay two pixels inside all three columns, including scrolled first/last rows.
for offset in (0, 24):
    for selected in range(6):
        g=Machine(); gw=g.page('album_page'); tiles=[g.entry(gw,(i//3)*48) for i in range(6)]
        g.nodes[gw]['children']=tiles
        for i,t in enumerate(tiles): g.word(t+O['W_X'],80*(i%3)); g.word(t+O['W_W'],80)
        g.word(gw+O['W_H'],96); g.word(gw+O['SCROLL_Y'],offset)
        g.paint(gw)
        g.nodes[gw]['_ringnav_index']=selected
        g.paint(gw)
        x,y,width,height=g.rounded[-1]['rect']
        assert g.selected(gw)==selected, (offset,selected,g.selected(gw),g.rounded)
        assert (x,width,height)==(80*(selected%3)+2,76,44)
        assert y==48*(selected//3)-g.get(gw+O['SCROLL_Y'])+2; passed()
# Touch mode draws nothing; the wheel brings the bar back.
c=Machine(); cw,_=c.page_list(5,extent=1000); c.paint(cw)
c.touch(); c.paint(cw); assert not c.drawn() and c.clip==(0,0,240,240)
c.call(); c.paint(cw); assert c.selected(cw)==1 and c.sel()==(0,36,240,48); passed()
# Status bar: a solid darker fill on the bar widget alone, no highlight, LCD fill restored.
s=Machine(); s.clock_minutes=True; title=s.node('hscroll_label','label_clock')
def top_level(t,name,children=()):
    w=s.node(t,name,children); s.word(w+O['W_PARENT'],s.wm); return w
bar=top_level('system_bar','system_bar',[title]); s.word(bar+O['W_W'],375); s.word(bar+O['W_H'],30)
s.word(syms['system_bar'],bar)
def bg(w): return s.call(address=HOOKS['widget_on_paint_background'][0],args=(w,s.canvas,0,0),gap=0)
assert bg(bar)==0 and [b[:5] for b in s.bands]==[(0,0,375,30,color_t(O['BAR_COLOR']))]
assert s.lcd_colors()==LCD_COLORS; passed()
# A pressed grid tile (the album grid's three 110 px buttons in a table_row) greys its selection
# card inside the tile, rounded; the row draws nothing, the tile no stock box.
for rounded in ('1',):
    t=Machine()
    tiles=[t.node('button','button1',style='s_btn_listitem') for _ in range(3)]
    row=t.node('table_row','table_row',tiles,style='s_tablerow_black'); t.word(row+O['W_W'],365); t.word(row+O['W_H'],160)
    for x,b in zip((14,132,250),tiles):
        t.word(b+O['W_PARENT'],row); t.word(b+O['W_X'],x); t.word(b+O['W_W'],110); t.word(b+O['W_H'],160)
    def stock(w):  # paints w's background; whether stock's box was drawn
        t.call(address=HOOKS['widget_on_paint_background'][0],args=(w,t.canvas,0,0),gap=0)
        return any(c[0]=='stock_paint_bg' for c in t.calls)
    card=(O['TILE_INSET'],)*2+(110-2*O['TILE_INSET'],160-2*O['TILE_INSET'])
    for b in tiles:
        t.nodes[b]['state_for_style']='pressed'
        assert stock(row) and not t.rounded
        assert not stock(b) and [(r['rect'],r['radius'],r['color']) for r in t.rounded]==[(card,O['SEL_RADIUS']*int(rounded),O['PH_GREY'])]
        t.nodes[b]['state_for_style']=''
    passed()
# The clock: local time as 12-hour h:mm AM/PM, written only when the minute shown changes, from a
# timer due at the next minute (clock_show). A paint reads no time; the bar's first paint and a new
# 24-hour setting run the clock on the next pass. The mock's localtime is always at :59, so the
# next minute is a second away.
def clock(): return s.nodes[title].get('text')
def writes(): return [c for c in s.calls if c[0]=='widget_set_text_utf8']
def reads(): return [c for c in s.calls if c[0] in ('time@GLIBC_2.0','localtime_r')]
def minute(ms=1000): s.advance(ms)
s.advance(0); assert clock()=='6:14 PM'; passed()  # the gradient check's paint above started it
t,label,show,page=title_machine(); assert show(page('Albums'))=='6:14 PM'; passed()  # the clock: Time in Title
for h,mi,want in ((0,0,'12:00 AM'),(0,5,'12:05 AM'),(9,7,'9:07 AM'),(11,59,'11:59 AM'),(12,0,'12:00 PM'),
                  (12,59,'12:59 PM'),(13,0,'1:00 PM'),(23,59,'11:59 PM')):
    s.clock=(h,mi); minute(); assert clock()==want,(h,mi,clock())
passed()
# Repaints read no time and leave the label alone; the next minute rewrites it.
bg(bar); assert not reads() and not writes(); passed()
s.clock=(0,0); minute(); assert clock()=='12:00 AM' and len(writes())==1; passed()
# Stock's 24-hour toggle updates on the pass after the next paint, including leading zeroes.
s.u.mem_write(syms['g_time24h_flag'], b'\x01')
bg(bar); s.advance(0); assert clock()=='00:00' and len(writes())==1
bg(bar); s.advance(0); assert not writes()
for h,mi,want in ((0,5,'00:05'),(9,7,'09:07'),(12,0,'12:00'),(18,14,'18:14'),(23,59,'23:59')):
    s.clock=(h,mi); minute(); assert clock()==want,(h,mi,clock())
s.u.mem_write(syms['g_time24h_flag'], b'\x00')
bg(bar); s.advance(0); assert clock()=='11:59 PM' and len(writes())==1
bg(bar); s.advance(0); assert not writes(); passed()
# A failed time or localtime shows --:-- once and tries again a minute later.
for fail in ('time','localtime'):
    s.clock=fail; minute(); assert clock()=='--:--' and len(writes())==1
    minute(); assert not writes()
    s.clock=(7,30); minute(60000); assert clock()=='7:30 AM'
passed()
# Past 2038 time() wraps; read unsigned and taken 28 years back, localtime keeps the 32-bit range.
s.wall=(86400+3*883612800,86400+2*883612800); s.clock=(7,31); minute(); assert clock()=='7:31 AM'
s.wall=(86400,86400); s.clock=(7,30); minute(); assert clock()=='7:30 AM'; passed()
# Pages, a dialog on top and pages with their own navbar all keep the clock; their paints read no
# time and write nothing.
heading=s.node('hscroll_label',text='System Setting')
nav=s.node('view','view_navbar',[s.node('image','img_return'),heading],visible=0)
pages=[top_level('window',n,[nav] if n=='sysset_page' else []) for n in
       ('sysset_page','home_page','playing_page','coverflow_page','tidal_main_page')]+[top_level('dialog','sortselect_dialog')]
for pg in pages:
    s.top=pg; bg(pg)
    assert clock()=='7:30 AM' and not writes() and not reads()
passed()
s.clock=(19,31); s.top=pages[-1]; minute(); assert clock()=='7:31 PM' and len(writes())==1; passed()
# The codec badge and the battery (bar_sync, on each bar paint): stock sets img_bt's image
# each second; a new badge shows CODEC_MS, fades out and BT_GLYPH fades in over CODEC_STEPS steps
# each way, and BT_GLYPH then replaces the badge stock sets again. The battery shows the percentage
# and the icon in view_battery, and the icon alone while the group's ink would reach past BATT_ROOM.
# The percentage is sized to its digits once the first paint measured them (10 px each here).
def battery_checks():
    def battery_bar(**config):
        b=Machine(); b.config=dict(config)
        level=b.node('progress_bar','progress_battery',value=50)
        w={n:b.node(t,n,list(c),visible=v,**kw) for n,t,c,v,kw in (
            ('img_bt','image',(),1,dict(image='bar_ldac')),('img_wifi','image',(),1,{}),
            ('label_battery','label',(),0,{}),('view_battery','view',(),0,{}),
            ('img_battery','image',(level,),1,dict(image='bar_battery')))}
        b.word(w['img_wifi']+O['W_W'],14); b.word(w['view_battery']+O['W_H'],30)
        row=b.node('view','view_right',list(w.values())); b.word(row+O['W_H'],30); b.word(w['view_battery']+O['W_PARENT'],row)
        bar=b.node('system_bar','system_bar',[row])
        w['progress_battery']=level
        b.word(bar+O['W_PARENT'],b.wm); b.word(syms['system_bar'],bar)
        def paint(x=bar):  # a frame, then the bar_repaint it may arm (timer 0: right after the frame)
            b.call(address=HOOKS['widget_on_paint_background'][0],args=(x,b.canvas,0,0),gap=0)
            b.advance(0,clear=False)
        return b,bar,w,paint
    def shown(b,w): return [n for n in ('img_battery','label_battery','view_battery') if b.nodes[w[n]]['visible']]
    def alpha(b,w): return b.get(w['img_bt']+0x34)&255
    b,bar,w,paint=battery_bar(); paint()
    # LDAC's badge (36px of ink) and Wi-Fi leave no room for the percentage: the icon, until it fades.
    assert b.nodes[w['img_bt']]['image']=='bar_ldac' and alpha(b,w)==255 and shown(b,w)==['view_battery'] and len(b.timers)==1
    b.advance(O['CODEC_MS']-1); paint(); assert b.nodes[w['img_bt']]['image']=='bar_ldac' and alpha(b,w)==255
    steps=[]
    for _ in range(2*O['CODEC_STEPS']):
        b.advance(O['CODEC_STEP_MS'] if steps else 1); steps.append((alpha(b,w),b.nodes[w['img_bt']]['image']))
    n=O['CODEC_STEPS']
    assert steps==[(255*abs(n-k)//n,'bar_ldac' if k<n else O_GLYPH) for k in range(1,2*n+1)] and not b.timers, steps
    paint(); assert shown(b,w)==['view_battery']; passed()
    # Stock's next tick sets the badge again: the glyph goes straight back, with no new fade.
    b.nodes[w['img_bt']]['image']='bar_ldac'; paint()
    assert b.nodes[w['img_bt']]['image']==O_GLYPH and not b.timers and shown(b,w)==['view_battery']; passed()
    # A new codec flashes again; AAC's narrow badge leaves room, so the percentage stays.
    b.nodes[w['img_bt']]['image']='bar_aac'; paint()
    assert b.nodes[w['img_bt']]['image']=='bar_aac' and len(b.timers)==1 and shown(b,w)==['view_battery']; passed()
    # Bluetooth off ends the flash; a reconnect with the same codec flashes again.
    b.nodes[w['img_bt']]['visible']=0; paint(); assert not b.timers and alpha(b,w)==255
    b.nodes[w['img_bt']]['visible']=1; paint(); assert len(b.timers)==1; passed()
    # The outline, nub and level in one colour, canvas state restored; charging is a full
    # BATT_CHARGE_RGB icon, low the accent's red tone; the slot repaints only when one of them
    # changes (bar_repaint).
    b,bar,w,paint=battery_bar(); b.nodes[w['img_bt']]['visible']=0
    lcd=lambda: (b.lcd_colors(),b.get(b.lcd+O['LCD_TEXT_COLOR']),b.get(b.canvas+O['CANVAS_ALIGN_V']),b.get(b.canvas+O['CANVAS_ALIGN_H']))
    b.nodes[w['label_battery']]['text']='50%'
    paint(); assert shown(b,w)==['view_battery']; before=lcd()
    def slot(): b.bands=[]; b.letters=[]; paint(w['view_battery']); assert lcd()==before; return b.bands,b.letters
    bw,bh,y=O['BATT_BODY_W'],O['BATT_BODY_H'],(30+1-O['BATT_BODY_H'])//2-O['BATT_PCT_DY']
    measured=False
    for image,value,rgb,text in (('bar_battery',0,0xffffff,'0'),('bar_battery',1,0xffffff,'1'),('bar_battery',50,0xffffff,'50'),('bar_battery',100,0xffffff,'100'),('bar_battery',88,0xffffff,'88'),('bar_charge',63,O['BATT_CHARGE_RGB'],'63'),('bar_charge',100,O['BATT_CHARGE_RGB'],'100'),
                                 ('bar_lowcharge',5,O['BATT_LOW_RGB'],'5')):
        # the level is label_battery's text: stock zeroes progress_battery while charging
        b.nodes[w['img_battery']]['image']=image; b.nodes[w['label_battery']]['text']=f'{value}%'
        b.nodes[w['progress_battery']]['value']=0 if image=='bar_charge' else value
        b.calls=[]; paint(); assert ('widget_invalidate_force',bar) in [c[:2] for c in b.calls]  # the whole bar, after the frame
        b.calls=[]; paint(); assert ('widget_invalidate_force',bar) not in [c[:2] for c in b.calls]
        pct=10*len(text)+10 if measured else O['BATT_PCT_W']
        assert b.get(w['view_battery']+O['W_W'])==bw+O['BATT_NUB_W']+O['BATT_GAP']+pct
        bands,letters=slot(); measured=True
        fill=bw-4 if image=='bar_charge' else (bw-4)*value//100
        expected=[(1,y,bw-2,1,color_t(rgb)),(1,y+bh-1,bw-2,1,color_t(rgb)),(0,y+1,1,bh-2,color_t(rgb)),
                  (bw-1,y+1,1,bh-2,color_t(rgb)),(bw,y+(bh-O['BATT_NUB_H'])//2,O['BATT_NUB_W'],O['BATT_NUB_H'],color_t(rgb)),
                  (2,y+2,fill,bh-4,color_t(rgb))]
        assert [x[:5] for x in bands]==expected
        assert [(l['text'],l['rect'],l['color'],l['font'],l['align']) for l in letters]==[(text+'%',(bw+O['BATT_NUB_W']+O['BATT_GAP'],0,pct,30),color_t(rgb),('default',O['BATT_PX']),(1,1))]
    passed()
    # A crowded codec temporarily uses the small icon and recovers without a level change.
    b,bar,w,paint=battery_bar(); b.nodes[w['label_battery']]['text']='100%'
    b.nodes[w['img_bt']]['image']='bar_aptxhd'
    paint(); assert b.get(w['view_battery']+O['W_W'])==O['BATT_BODY_W']+O['BATT_NUB_W']
    b.advance(O['CODEC_MS'])
    for _ in range(O['CODEC_STEPS']): b.advance(O['CODEC_STEP_MS'])
    b.calls=[]; paint()
    assert b.get(w['view_battery']+O['W_W'])>O['BATT_BODY_W']+O['BATT_NUB_W']+O['BATT_GAP']
    assert ('widget_invalidate_force',bar) in [c[:2] for c in b.calls]
    for bt in (0,1):
        for wifi in (0,1):
            b,bar,w,paint=battery_bar()
            b.nodes[w['img_bt']].update(visible=bt,image=O_GLYPH)
            b.nodes[w['img_wifi']]['visible']=wifi
            b.nodes[w['label_battery']]['text']='100%'
            paint()
            assert shown(b,w)==['view_battery']
            assert b.get(w['view_battery']+O['W_W'])==O['BATT_BODY_W']+O['BATT_NUB_W']+O['BATT_GAP']+O['BATT_PCT_W']
    passed()
    # The slot takes its row's height, which the icons centre on, not the bar's: 22, then 30 again.
    b,bar,w,paint=battery_bar(); row=b.get(w['view_battery']+O['W_PARENT'])
    for row_h in (22,30):
        b.word(row+O['W_H'],row_h); b.word(w['view_battery']+O['W_H'],0); paint()
        assert b.get(w['view_battery']+O['W_H'])==row_h
    passed()
battery_checks()
assert m.confirm()==11 and m.dispatched()[0][1]==entries[0]; passed()
assert m.call()==11 and m.selected(w)==1 and m.get(w+O['SCROLL_Y'])==12
assert m.call()==11 and m.selected(w)==2 and m.get(w+O['SCROLL_Y'])==60
assert m.confirm()==11 and m.dispatched()[0][1]==entries[2]; passed()
# The separate Play/Pause key remains native even with an active selection.
assert m.call(O['KEY_PLAY'])==0 and not m.dispatched(); passed()
# Touching a different row selects it before the native callback runs; no extra click.
assert m.touch()==0
m.on_click=lambda a,b: (None if m.selected(w)==1 else (_ for _ in ()).throw(AssertionError('late selection')))
assert m.click(entries[1])==0 and len(m.dispatched())==1 and m.selected(w)==1
m.on_click=None
assert m.confirm()==11 and m.dispatched()[0][1]==entries[1]; passed()
# Native touch focus may move anywhere without altering the logical selection.
m.word(entries[4]+O['W_FOCUS'],0x80)
assert m.confirm()==11 and m.dispatched()[0][1]==entries[1]; passed()
# Swipe preserves selection during momentum; settle adopts the visible row nearest the centre.
m.touch(); m.word(w+O['SCROLL_Y'],110); m.word(w+O['VIEW_ANIMATOR'],0x1234)
m.paint(w); assert m.selected(w)==1
m.word(w+O['VIEW_ANIMATOR'],0); m.paint(w); assert m.selected(w)==3
assert m.confirm()==11 and m.dispatched()[0][1]==entries[3]; passed()
# Wheel interrupts touch momentum, and centre while a finger is down is consumed without a click.
m.touch(); m.word(w+O['VIEW_ANIMATOR'],0x1234)
assert m.call(O['KEY_PREV'])==11 and m.get(w+O['VIEW_ANIMATOR'])==0 and m.selected(w)==2
m.pressed=1
assert m.confirm()==11 and not m.dispatched()
assert m.call()==11 and m.selected(w)==2
m.pressed=0; passed()
# A press with no pointer event for STALE_TOUCH_MS is healed once per pass of ringnav_sleep: an abort to the
# top window's targets, so a row can't click, then the release stock never got, at the touch's last place. Only
# events that reach the window manager count, pointer events only: a key is no finger, and a move is. A --dev
# build also notes it in q2-wheel.log; a release build opens no file.
m.handlers[payload_syms['stock_input_trampoline']]='stock_input'
m.handlers[HOOKS['main_loop_sleep_default'][0]+12]='stock_sleep'
m.mock('widget_dispatch_event_to_target_recursive')
def wm_event(kind): return m.call(address=HOOKS['window_manager_dispatch_input_event'][0],args=(m.wm,m.event,0,0),event_type=kind,gap=0)
def heal():
    m.calls=[]; m.call(address=HOOKS['main_loop_sleep_default'][0],args=(0x1234,0,0,0),gap=0)
    return [c for c in m.calls if c[0] in ('widget_dispatch_event_to_target_recursive','stock_input')]
def opens(): return [c for c in m.calls if c[0]=='fopen@GLIBC_2.2' and m.text(c[1])=='/mnt/data/q2-wheel.log']
m.word(m.event+O['EVENT_Y'],44); m.call(33,address=HOOKS['window_manager_dispatch_input_event'][0],args=(m.wm,m.event,0,0),event_type=O['EVT_POINTER_FIRST'],gap=0); m.pressed=1  # the event's x is its key's word
assert not heal(); m.now+=O['STALE_TOUCH_MS']-1; assert not heal() and not opens()
m.now+=1; steps=heal()
assert [c[0] for c in steps]==['widget_dispatch_event_to_target_recursive','stock_input']
assert steps[0][1]==m.top and m.get(steps[0][2])==O['EVT_POINTER_ABORT']
assert steps[1][1]==m.wm and m.get(steps[1][2])==O['EVT_POINTER_UP_BEFORE']-1 and (m.get(steps[1][2]+O['EVENT_X']),m.get(steps[1][2]+O['EVENT_Y']))==(33,44)
assert len(opens())==(1 if manifest['dev'] else 0)
if manifest['dev']: assert m.text(opens()[0][2])=='ab'
assert not heal()  # still pressed (stock's flag not what it reads): one try per STALE_TOUCH_MS, not every pass
m.now+=O['STALE_TOUCH_MS']; assert len(heal())==2
m.pressed=0; m.now+=O['STALE_TOUCH_MS']; assert not heal()  # nothing pressed: nothing to do
assert m.call()==11 and m.selected(w)==3; m.paint(w); assert m.drawn()
wm_event(O['EVT_POINTER_FIRST']); m.pressed=1; m.now+=O['STALE_TOUCH_MS']-1; wm_event(O['EVT_POINTER_FIRST']+2); m.now+=1; assert not heal()  # a move
wm_event(O['EVT_KEY_DOWN']); m.now+=O['STALE_TOUCH_MS']; assert len(heal())==2  # a key is no finger
m.pressed=0; passed()
import scenarios.nav_rows

# A recreated page recalls the last selected row and reveals it without a sacrificial press.
def walk(n,steps,texts=(),extent=1000,**kw):
    """Paint a fresh labelled list of n entries, then wheel down steps rows."""
    m=Machine(); w,es=m.page_list(n,extent=extent,**kw); m.label(es,texts); m.paint(w)
    for _ in range(steps): assert m.call()==11
    assert m.selected(w)==steps
    return m,w,es
m,w,es=walk(10,5,name='allmusic_page'); assert m.get(w+O['SCROLL_Y'])==204
w2,es2=m.page_list(10,extent=1000,name='allmusic_page')
assert m.paint(w2)==0 and m.selected(w2)==5 and m.get(w2+O['SCROLL_Y'])==204
assert m.sel()==(0,36,240,48)
assert m.confirm()==11 and m.dispatched()[0][1]==es2[5]; passed()
# The theme's recall: the remembered row glides in.
for ms in (300,):
    rm,_,_=walk(10,5,name='allmusic_page')
    rw,_=rm.page_list(10,extent=1000,name='allmusic_page'); rm.calls=[]
    assert rm.paint(rw)==0 and rm.selected(rw)==5 and rm.get(rw+O['SCROLL_Y'])==204
    assert rm.moved()[0][0]==('scroll_view_scroll_delta_to' if ms else 'scroll_view_set_offset') and rm.nodes[rw].get('glide_ms',0)==ms
passed()

# Memory is per audited context: visiting another page leaves it alone.
w3,es3=m.page_list(10,extent=1000,name='display_page')
assert m.paint(w3)==0 and m.selected(w3)==0
w4,es4=m.page_list(10,extent=1000,name='allmusic_page')
assert m.paint(w4)==0 and m.selected(w4)==5; passed()
# A fixed menu opened forward starts at its top, the iPod's rule; a picker opens on its checked option, and a Return
# shows the page under it on the row it was left on.
fm,f0,_=walk(10,5); under=fm.top
f1,_=fm.page_list(10,extent=1000)
assert fm.paint(f1)==0 and fm.selected(f1)==0
pw,pes=fm.page_list(6,extent=1000,name='playmode_page'); fm.nodes[pes[2]]['children']=[fm.node('image',image='select')]
assert fm.paint(pw)==0 and fm.selected(pw)==2
fm.top=under; fm.word(fm.wm+O['W_KEY_TARGET'],under)
assert fm.paint(f0)==0 and fm.selected(f0)==5; passed()

# A stale remembered row is ignored when the new list is shorter.
w5,es5=m.page_list(2,extent=300,name='allmusic_page')
assert m.paint(w5)==0 and m.selected(w5)==0
assert m.confirm()==11 and m.dispatched()[0][1]==es5[0]; passed()

# A settled swipe stores the row the user sees, not the pre-swipe selection.
m=Machine(); w,es=m.page_list(10,extent=1000,name='allmusic_page')
m.paint(w); m.touch(); m.word(w+O['SCROLL_Y'],240); m.word(w+O['VIEW_ANIMATOR'],0x1234)
m.paint(w); assert m.selected(w)==0
m.word(w+O['VIEW_ANIMATOR'],0); m.paint(w); assert m.selected(w)==5
w2,es2=m.page_list(10,extent=1000,name='allmusic_page')
assert m.paint(w2)==0 and m.selected(w2)==5 and m.get(w2+O['SCROLL_Y'])==204; passed()

# Position memory follows row text across a recreation, not just the index.
m,w,es=walk(6,4,[f'track {i}' for i in range(6)],name='allmusic_page')
w2,es2=m.page_list(6,extent=1000,name='allmusic_page'); m.label(es2,[f'track {i}' for i in (4,0,1,2,3,5)])
assert m.paint(w2)==0 and m.selected(w2)==0
assert m.confirm()==11 and m.dispatched()[0][1]==es2[0]; passed()
# The same recall with (rows, detents, texts before, texts after recreation, recalled row).
for n,steps,before,after,want in (
        (6,3,[],[],3),  # rows without text fall back to the remembered index
        # Duplicate row text restores the occurrence the user left, not the first duplicate.
        (6,4,['Intro']*6,['Intro']*6,4),
        # After a re-sort, equal-text rows resolve to the occurrence nearest the old position.
        (6,4,[None]*4+['dup'],[None,'dup',None,None,None,'dup'],5),
        (6,3,[None]*3+['dup'],[None,None,'dup',None,'dup'],2),  # equal distance keeps the earlier
        # Two rows share a title; the second text decides before proximity does.
        (4,1,[('Intro','Artist A'),('Intro','Artist B'),'Intro','Intro'],
             ['Intro','Intro',('Intro','Artist A'),('Intro','Artist B')],3),
        # A subtitle missing from the recreated rows never blocks the primary match.
        (4,1,['Intro',('Intro','Artist B'),'Intro','Intro'],['Intro',None,None,'Intro'],0)):
    m,w,es=walk(n,steps,before,name='allmusic_page')
    w2,es2=m.page_list(n,extent=1000,name='allmusic_page'); m.label(es2,after)
    assert m.paint(w2)==0 and m.selected(w2)==want
    passed()

import scenarios.nav_recall

# An interrupted recall glide keeps the remembered row instead of adopting a visible one.
m,w,es=walk(10,5,name='allmusic_page'); w2,es2=m.page_list(10,extent=1000,name='allmusic_page'); m.glide=False
assert m.touch()==0
m.paint(w2); assert m.selected(w2)==5
w3,es3=m.page_list(10,extent=1000,name='allmusic_page')
assert m.paint(w3)==0 and m.selected(w3)==5; passed()
# A wheel detent after recreation interrupts recall and sets the offset immediately.
m,w,es=walk(10,5,name='allmusic_page'); w2,es2=m.page_list(10,extent=1000,name='allmusic_page'); m.glide=False
assert m.call()==11 and m.selected(w2)==6
assert m.moved()[-1][0]=='scroll_view_set_offset' and m.moved()[-1][3]==252; passed()

# A live list whose row count changes resets the selection without re-reading the table.
m,w,es=walk(10,5)
m.nodes[w]['children']=es[:6]; m.word(w+O['VIEW_CONTENT_H'],6*48); m.word(w+O['SCROLL_Y'],0)
m.paint(w); assert m.selected(w)==0; passed()

import scenarios.nav_confirm

# Execute native parameter writes and stock completion; only the scheduler is
# deterministic. Check live origin, destination, duration, focus and one active animator.
def slide(m,w):
    a=m.get(w+O['SLIDE_ANIMATOR'])
    assert a and list(m.slides)==[a]
    return a,signed(m.get(a+0x68)),signed(m.get(a+O['ANIM_X_TO'])),m.get(a+O['ANIM_DURATION'])

for start in (0,0xfffffff0):
    for key,direction in ((O['KEY_NEXT'],1),(O['KEY_PREV'],-1)):
        for count in (3,4,5):
            m=Machine(); m.now=start; w=m.page('home_page','slide_menu')
            assert m.call(key,gap=0)==11
            a,origin,goal,duration=slide(m,w)
            assert (origin,goal,duration)==(0,-direction*240,200)
            for i in range(1,count):
                m.advance(30); live=signed(m.get(w+O['SLIDE_OFFSET']))
                assert m.call(key,gap=0)==11
                assert slide(m,w)==(a,live,-direction*240*(i+1),120)
            m.advance(120)
            assert not m.slides and m.get(w+O['SLIDE_ANIMATOR'])==0
            assert m.get(w+O['SLIDE_OFFSET'])==0
            assert m.get(w+O['SLIDE_INDEX'])==(direction*count)%7
            assert m.nodes[m.nodes[w]['children'][(direction*count)%7]]['focused']==1
            m.advance(126); m.call(key,gap=0)
            assert slide(m,w)[3]==200
            m.advance(200); settled=m.get(w+O['SLIDE_INDEX']); m.advance(500)
            assert m.get(w+O['SLIDE_INDEX'])==settled and not m.slides
            passed()
# The theme's carousel and Photos viewer steps: a glide takes its kind's ms and easing, fast ticks too.
def step_ticks(m,w,*ticks):
    for gap,ms,e in ticks:
        m.slide_easing=e; assert m.call(gap=gap)==11 and slide(m,w)[3]==ms
        assert m.get(m.get(w+O['SLIDE_ANIMATOR'])+O['ANIM_EASING'])==m.call(address=syms['easing_get'],args=(e,0,0,0),gap=0)
m=Machine(); w=m.page('home_page','slide_menu'); set_motion(m,'step',250,2); set_motion(m,'step_fast',170,4)
step_ticks(m,w,(0,250,2),(50,170,4)); passed()
# A step's ms of 0 is an immediate move: no animator, a running one gone, the index there at once.
m=Machine(); w=m.page('home_page','slide_menu'); set_motion(m,'step',0,0); m.calls=[]
assert m.call(gap=500)==11 and not m.slides and m.get(w+O['SLIDE_ANIMATOR'])==0 and m.get(w+O['SLIDE_INDEX'])==1 and m.get(w+O['SLIDE_OFFSET'])==0
assert 'widget_animator_scroll_create' not in [c[0] for c in m.calls]
set_motion(m,'step',250,8); assert m.call(gap=500)==11 and slide(m,w)[3]==250
set_motion(m,'step_fast',0,0); assert m.call(gap=50)==11 and m.get(w+O['SLIDE_ANIMATOR'])==0 and m.get(w+O['SLIDE_OFFSET'])==0; passed()
# Reversal at either speed starts at the live position and actually travels backward,
# even when multiple intended destinations have accumulated.
for fast in (False,True):
    for key,reverse,sign in ((O['KEY_NEXT'],O['KEY_PREV'],1),(O['KEY_PREV'],O['KEY_NEXT'],-1)):
        m=Machine(); w=m.page('home_page','slide_menu'); m.call(key,gap=0)
        if fast:
            for _ in range(3): m.call(key,gap=20)
        m.advance(30); live=signed(m.get(w+O['SLIDE_OFFSET']))
        a=m.get(w+O['SLIDE_ANIMATOR']); m.call(reverse,gap=0)
        active,origin,goal,duration=slide(m,w)
        assert active==a and origin==live and duration==200 and (goal-live)*sign>0
        m.advance(200)
        assert m.get(w+O['SLIDE_INDEX'])==(-goal//240)%7 and not m.slides
        assert m.nodes[m.nodes[w]['children'][(-goal//240)%7]]['focused']==1
        passed()
# Exact fast-window boundary, stock rejection, and interaction resets.
for gap,want in ((200,120),(201,200)):
    m=Machine(); w=m.page('home_page','slide_menu'); m.call(gap=0); m.call(gap=gap)
    assert slide(m,w)[3]==want; passed()
for action in ('touch','center','click','leave','animating','pressed','unusable','missing'):
    m=Machine(); w=m.page('home_page','slide_menu'); home=m.top; m.call(gap=0)
    if action=='touch': m.call(address=HOOKS['on_wm_tsdown_before_fun'][0],gap=20)
    elif action=='center': m.release(20)
    elif action=='click': m.click(m.nodes[w]['children'][0],gap=20)
    elif action=='leave': m.page('playing_page'); m.call(gap=20); m.top=home
    elif action=='unusable':
        m.byte(syms['g_backlight_status'],0); m.call(gap=20); m.byte(syms['g_backlight_status'],1)
    elif action=='missing': m.call(args=(m.wm,0,0,0),gap=20)
    else: setattr(m,action,1); m.call(gap=20); setattr(m,action,0)
    assert m.call(gap=1)==11 and slide(m,w)[3]==200; passed()
# Stock's wheel lockout after Centre guards only its first LOCKOUT_KEEP x 100 ms, then clears.
m=Machine(); w=m.page('home_page','slide_menu'); m.call(gap=0)
m.byte(0xa4bbf8,8); assert m.call(O['KEY_PREV'],gap=20,debounce=True)==11
assert not m.moved(); m.byte(0xa4bbf8,0); m.call(gap=20); assert slide(m,w)[3]==120; passed()
m=Machine(); w=m.page('home_page','slide_menu'); m.call(gap=0)
m.byte(0xa4bbf8,8-O['LOCKOUT_KEEP']); m.call(gap=20)
assert m.u.mem_read(O['KEY_LOCKOUT'],1)==b'\0' and slide(m,w)[3]==120; passed()
# Animator and callback allocation failures settle through stock selection.
for failure in ('slide_fail','slide_on_fail'):
    m=Machine(); w=m.page('home_page','slide_menu'); setattr(m,failure,True)
    m.call(gap=0)
    assert m.get(w+O['SLIDE_INDEX'])==1 and not m.get(w+O['SLIDE_ANIMATOR'])
    assert not m.slides and not m.slide_callbacks
    assert m.nodes[m.nodes[w]['children'][1]]['focused']==1
    setattr(m,failure,False); m.call(gap=20); assert slide(m,w)[3]==200; passed()
import scenarios.nav_wheel

# A native activation also ends the prior wheel gesture when no pointer-down was delivered.
for home in (False,True):
    m=Machine(); w,es=m.page_list(40,extent=1920)
    if home:
        m.nodes[m.top]['name']='home_page'; m.nodes[w]['type']='slide_menu'
        m.word(w+O['SLIDE_INDEX'],0)
    m.call(gap=0)
    if not home: m.call(gap=50)
    m.click(es[0 if home else 2],gap=50)
    assert m.call(gap=50)==11
    if home: assert slide(m,w)[3]==200
    else: assert m.selected(w)==3
    passed()

# Centre consumes a touch interruption once; its second release must not stop the recall
# glide again and replace the armed row with a different visible row.
m=Machine(); w,es=m.page_list(10,name='allmusic_page'); m.paint(w)
for _ in range(5): m.call()
w,es=m.page_list(10,name='allmusic_page'); m.touch(); m.glide=False
assert m.release()==11 and m.selected(w)==5
assert m.release(100)==0 and m.screens==[0]
m.advance(300)
assert not m.clicks and not m.timers
passed()

# Rejecting an expired confirmation must not restore or consume the new scope's recall.
for virtual in (False,True):
    m=Machine()
    if virtual: w,rs,es=m.table_page(n=20)
    else: w,es=m.page_list(20,name='allmusic_page')
    off=O['TABLE_TOP'] if virtual else O['SCROLL_Y']
    m.paint(w)
    for _ in range(12): m.call()
    m.word(syms['g_class_type'],2); m.word(w+off,0); m.paint(w); m.release()
    before=dict(m.nodes[w])
    m.word(syms['g_class_type'],0xf001); m.advance(300)
    assert not m.clicks and not m.moved() and m.get(w+off)==0
    assert m.nodes[w]==before, 'rejected confirmation changed live selection properties'
    m.paint(w)
    assert m.selected(w)==12 and m.get(w+off)==540
    passed()

# Touch mode survives settling, unsupported pages, recreation and native clicks anywhere.
for virtual in (False,True):
    for click_only in (False,True):
        m=Machine()
        w,rs=m.list_surface(virtual)
        m.paint(w); assert m.drawn()
        if click_only: m.click(m.node('button'))
        else: m.touch()
        assert any(c[0]=='widget_invalidate_force' and c[1]==m.top for c in m.calls)
        off=O['TABLE_TOP'] if virtual else O['SCROLL_Y']
        anim=O['TABLE_ANIMATOR'] if virtual else O['VIEW_ANIMATOR']
        m.word(w+off,110)
        if virtual: m.bind(rs,110)
        m.word(w+anim,0x1234)
        m.paint(w); assert not m.drawn()
        m.word(w+anim,0); m.paint(w)
        assert m.selected(w)==3 and not m.drawn()
        old=m.top; m.page('playing_page'); m.touch(); m.call()
        m.top=old; m.paint(w); assert not m.drawn()
        # Returning to a recreated list preserves remembered selection, still without drawing.
        w,rs=m.list_surface(virtual)
        m.paint(w); assert m.selected(w)==3 and not m.drawn()
        m.confirm(); m.paint(w); assert m.drawn()  # centre-generated click stays visible
        m.touch(); m.pressed=1; m.call(); m.paint(w)
        assert not m.drawn()  # rejected wheel does not restore drawing
        m.pressed=0; m.call(); m.paint(w); assert m.drawn()
        passed()
# Boundary wheel turns restore drawing and cancel momentum even without selection movement.
for virtual in (False,True):
    m=Machine()
    w,rs=m.list_surface(virtual,rebind=False)
    m.paint(w); m.touch()
    anim=O['TABLE_ANIMATOR'] if virtual else O['VIEW_ANIMATOR']
    m.word(w+anim,0x1234)
    assert m.call(O['KEY_PREV'])==11 and m.selected(w)==0 and m.get(w+anim)==0
    m.paint(w); assert m.drawn()
    passed()
# Touch on a page without a supported pane also hides the next page's outline.
m=Machine(); m.page('playing_page'); m.touch(); w,es=m.page_list(3)
m.paint(w); assert not m.drawn()
m.call(O['KEY_PLAY']); m.paint(w); assert not m.drawn()
m.call(); m.paint(w); assert m.drawn(); passed()

# Immediate table rebinding replaces widgets, not just their indices. Centre resolves new rows.
m=Machine(); w,rs,es=m.table_page(); m.glide=False
old=list(es)
def replace_pool(a,offset):
    global rs,es
    rs=[m.node('table_row') for _ in range(4)]
    es=[m.entry(r) for r in rs]
    m.nodes[a]['children']=rs
    for r,e in zip(rs,es):
        m.nodes[r]['children']=[e]; m.word(r+O['W_PARENT'],a)
    m.bind(rs,offset)
    for e in old: m.nodes.pop(e,None)
m.rebind=replace_pool
m.word(w+O['TABLE_ANIMATOR'],0x1234)
m.call(); m.call()
assert m.selected(w)==2 and m.get(w+O['TABLE_TOP'])==60
assert m.get(w+O['TABLE_ANIMATOR'])==0
m.confirm(); assert m.clicks==[es[1]] and m.clicks[0] not in old
passed()

# The theme's end bump: the wheel at the end nudges the selection.
for px in (6,):
    m,w,es=walk(6,5,height=96,extent=288,name='playlist_page')
    assert m.call(gap=100)==11 and m.selected(w)==5
    m.paint(w,gap=0); assert m.sel()[1]==48-px
passed()
# Ring lists bump at both ends and hard-stop while the wheel keeps turning; the first
# same-direction detent after a pause wraps to the other end.
m,w,es=walk(6,5,height=96,extent=288,name='playlist_page'); assert m.get(w+O['SCROLL_Y'])==192
assert m.call(gap=100)==11 and m.selected(w)==5 and m.get(w+O['SCROLL_Y'])==192
m.paint(w,gap=0)
assert m.sel()==(0,42,240,48)   # bumped up against the end
for _ in range(3): assert m.call(gap=100)==11 and m.selected(w)==5   # still spinning: hard stop
assert m.call(gap=O['EDGE_PAUSE_MS'])==11 and m.selected(w)==0 and m.get(w+O['SCROLL_Y'])==0
m.paint(w,gap=0); assert m.sel()==(0,0,240,48)
assert m.call(O['KEY_PREV'],gap=100)==11 and m.selected(w)==0
m.paint(w,gap=0); assert m.sel()==(0,6,240,48)   # bumped down at the top
assert m.call(O['KEY_PREV'],gap=100)==11 and m.selected(w)==0
assert m.call(O['KEY_PREV'],gap=O['EDGE_PAUSE_MS'])==11 and m.selected(w)==5 and m.get(w+O['SCROLL_Y'])==192
m.paint(w,gap=0); assert m.sel()==(0,48,240,48)
passed()

# The pause is measured from the last stopped detent, to the millisecond.
m=Machine(); w,es=m.page_list(6,height=96,extent=288,name='folder_page')
m.folder('/sd/albums')
m.paint(w)
for _ in range(5): assert m.call()==11
assert m.call(gap=100)==11 and m.selected(w)==5
assert m.call(gap=O['EDGE_PAUSE_MS']-1)==11 and m.selected(w)==5
m.paint(w,gap=0); assert m.sel()==(0,42,240,48)
assert m.call(gap=O['EDGE_PAUSE_MS']-1)==11 and m.selected(w)==5   # re-armed, not wrapped
assert m.call(gap=O['EDGE_PAUSE_MS'])==11 and m.selected(w)==0
passed()

# Virtual music tables carry over too; the wrap lands on the first logical row.
m=Machine(); w,rs,es=m.table_page(n=4,rebind=True)
m.word(w+O['W_H'],96); m.word(w+O['TABLE_ROWS'],20)
m.paint(w)
for _ in range(19): assert m.call()==11
assert m.selected(w)==19 and m.get(w+O['TABLE_TOP'])==864
assert m.call(gap=100)==11 and m.selected(w)==19
assert m.call(gap=O['EDGE_PAUSE_MS'])==11 and m.selected(w)==0 and m.get(w+O['TABLE_TOP'])==0
assert any(c[0]=='table_client_set_yoffset' for c in m.calls)
passed()

# The Library's Albums grid (album_page, 0xf003) carries over at its ends as Artists do, and so do an album's
# songs (0xff10) on the same page. The class is set before the list loads, as the
# Library sets it: changing it under a live list reloads the list and drops the bump.
for cls in (0xf003,0xff10):
    m=Machine(); m.word(syms['g_class_type'],cls)
    w,es=m.page_list(6,height=96,extent=288,name='album_page'); m.paint(w)
    for _ in range(5): assert m.call()==11
    assert m.call(gap=100)==11 and m.selected(w)==5
    m.paint(w,gap=0)
    assert m.call(gap=O['EDGE_PAUSE_MS'])==11 and m.selected(w)==0,(cls,m.selected(w))
    passed()
# Library -> Albums as a grid (album_page, album_modetype 1, stock's PLAYSET ALBUMTYPE): stock's table rows hold three
# album tiles, album row*3+cell of the showlist, and on_load_data (0x4a5658) hides a last row's missing ones. The wheel
# steps album by album, left to right and on to the next row, which it scrolls in, both ways; Centre opens the tile
# selected and the card is on it; a tap selects its tile; the album comes back with a recreated page. Pools of four
# 48 px rows, rebound as they scroll.
ti=O['TILE_INSET']
for _ in range(1):
    m,w,rs=album_grid(10); m.paint(w); assert m.selected(w)==0
    def ticks(key,n): return [(m.call(key),m.selected(w),m.get(w+O['TABLE_TOP']))[1:] for _ in range(n)]
    assert ticks(O['KEY_NEXT'],4)==[(1,0),(2,0),(3,12),(4,12)]
    m.paint(w); assert m.rounded[-1]['rect']==(14+118+ti,48-12+ti,110-2*ti,48-2*ti),m.rounded[-1]
    assert m.confirm()==11 and m.dispatched()[-1][1]==album_tile(m,rs,4)
    assert ticks(O['KEY_NEXT'],5)==[(5,12),(6,60),(7,60),(8,60),(9,96)]
    assert m.confirm()==11 and m.dispatched()[-1][1]==album_tile(m,rs,9)
    assert ticks(O['KEY_PREV'],9)==[(8,84),(7,84),(6,84),(5,36),(4,36),(3,36),(2,0),(1,0),(0,0)]
    m.click(album_tile(m,rs,2)); assert m.selected(w)==2
    assert ticks(O['KEY_NEXT'],5)==[(3,12),(4,12),(5,12),(6,60),(7,60)]
    m,w,rs=album_grid(10,m=m); m.paint(w); assert m.selected(w)==7 and m.get(w+O['TABLE_TOP'])==60,(m.selected(w),m.get(w+O['TABLE_TOP']))
    passed()
# Seven albums: the last row's one album ends the list, no empty cell is ever selected, and the ends carry over album to
# album as Albums' list does.
m,w,rs=album_grid(7); m.paint(w)
assert [(m.call(),m.selected(w))[1] for _ in range(6)]==[1,2,3,4,5,6] and m.nodes[album_tile(m,rs,6)]['visible']
assert m.call(gap=100)==11 and m.selected(w)==6
assert m.call(gap=O['EDGE_PAUSE_MS'])==11 and m.selected(w)==0 and m.get(w+O['TABLE_TOP'])==0
assert m.call(O['KEY_PREV'],gap=100)==11 and m.selected(w)==0
assert m.call(O['KEY_PREV'],gap=O['EDGE_PAUSE_MS'])==11 and m.selected(w)==6 and m.get(w+O['TABLE_TOP'])==48
passed()
# The speed ramp and SHORT_LIST_MAX count albums, the grid's entries, as every list counts its rows: 16 albums step one
# a tick however fast, and a fast run over 60 albums takes the steps Songs' 60 rows take and stops on the last album.
m,w,rs=album_grid(16); m.paint(w); assert [(m.call(gap=60),m.selected(w))[1] for _ in range(15)]==list(range(1,16)); passed()
m,w,rs=album_grid(60); m.paint(w); fast=[(m.call(gap=60),m.selected(w))[1] for _ in range(40)]
sm=Machine(); smw,_,_=sm.table_page(rebind=True); sm.word(smw+O['TABLE_ROWS'],60); sm.paint(smw)
assert fast==[(sm.call(gap=60),sm.selected(smw))[1] for _ in range(40)] and fast[-1]==59 and m.get(w+O['TABLE_TOP'])==20*48-96,fast
passed()
# A rescan that shrinks the list under the page: albums past its end are no longer selectable, and once stock reloads
# the table the wheel goes on from a shown album.
m,w,rs=album_grid(10); m.paint(w)
for _ in range(9): m.call()
assert m.selected(w)==9
m.albums=4; m.paint(w); assert m.selected(w)<4
m.word(w+O['TABLE_ROWS'],2); m.word(w+O['TABLE_TOP'],0); m.rebind(w,0); m.paint(w); m.call()
assert 0<=m.selected(w)<4 and m.nodes[album_tile(m,rs,m.selected(w))]['visible'],m.selected(w); passed()
# Albums' list form keeps one entry a row.
m,w,rs=album_grid(10,grid=0); m.paint(w)
assert [(m.call(),m.selected(w))[1] for _ in range(4)]==[1,2,3,4] and m.confirm()==11 and m.dispatched()[-1][1]==album_tile(m,rs,4,1)
passed()
# Under the page sliding in over it, an album's songs, which take the showlist (12 here), the grid keeps the count it had:
# its card stays on the album opened, the 21st, past the songs' count.
m,w,rs=album_grid(30); m.paint(w)
for _ in range(20): m.call()
assert m.selected(w)==20
m.page_list(3,name='albuminfo_page'); m.nodes[m.top]['anim_hint']='htranslate'; m.albums=12; cards=len(m.rounded); m.paint(w,gap=0)
assert m.selected(w)==20 and len(m.rounded)>cards and m.rounded[-1]['rect'][0]==14+118*2+ti,m.rounded[cards:]; passed()
# A list that loads more at its end (stock's Tidal lists whose scroll-end handler fetches the next page) keeps hard ends;
# one-row lists never wrap.
for name in ('tidal_viewall_page','tidal_search_dialog'):
    m,w,es=walk(6,5,height=96,extent=288,name=name)
    assert m.call(gap=100)==11 and m.selected(w)==5
    m.paint(w,gap=0); assert m.sel()==(0,48,240,48)
    assert m.call(gap=100)==11 and m.selected(w)==5
    passed()
# Every other list carries over as Library lists do: the hold menu, Now Playing's More page, settings, View Queue.
for name in ('playermore_page','sortselect_dialog','playset_page','sysset_page','display_page','playerqueue_page'):
    m,w,es=walk(6,5,height=96,extent=288,name=name)
    assert m.call(gap=100)==11 and m.selected(w)==5
    assert m.call(gap=O['EDGE_PAUSE_MS'])==11 and m.selected(w)==0,(name,m.selected(w))
    passed()
m=Machine(); w,es=m.page_list(1,height=96,extent=96,name='playlist_page')
m.paint(w)
for _ in range(3): assert m.call(gap=100)==11 and m.selected(w)==0
m.paint(w,gap=0); assert m.sel()==(0,0,240,48)
passed()

import scenarios.nav_lists

sel=lambda m:[c[:2] for c in m.calls if c[0].startswith('batch_')]

for callback,button,pages in (
    (0x4af498,'track', ['artistinfo_page']),
    (0x4a7b28,'albuminfo', ['artistinfo_page','albuminfo_page']),
    (0x537cc0,'', ['playerjumpinfo_page']),
):
    for lookup in (False,True):
        for selected in (0,2):
            m=LookupMachine(['home_page','playing_page']+pages,selected,lookup)
            w=m.node('button',f'{button}_{selected}'); m.word(w+0x10,m.string(f'{button}_{selected}'))
            m.word(w+0x78,selected); m.word(m.event+0x10,w)
            assert m.call(address=callback,args=(w,m.event,0,0),gap=0)==0
            assert m.opened[-1]==('playing_page',['Row 0','Row 1','Row 2'],selected,0xf001,2)
            unwind=lookup or callback==0x537cc0
            assert [m.nodes[w]['name'] for w in m.stack]==(['home_page'] if unwind else ['home_page','playing_page']+pages)
            assert m.backs==0
            assert m.closed==(list(reversed(pages))+['playing_page'] if unwind else [])
            passed()

# Now Playing More's Artist info (stock's 0x5398fc, build.py MORE_ARTIST_CLOSE, #303) closes the artist page and the
# album page the song was played from before it opens the artist's: stock asked for both by name and closed them by
# their asset paths, which no window is named, so a second artist page shared the first's record and each close freed it.
m=LookupMachine(['home_page','localclass_page','artistinfo_page','albuminfo_page','playing_page','playermore_page'],lookup=False)
m.byte(syms['g_play_id3_info']+0x504,1); m.word(O['MCL_POS'],1)  # the playing track names an artist
assert m.call(address=0x5398fc,args=(m.top,m.event,0,0),gap=0)==0
assert m.closed==['playermore_page','artistinfo_page','albuminfo_page'] and m.backs==0
assert m.opened==[('localmusic/artistinfo_page',0xf001,m.items(m.get(syms['mcl_pdeqplaylist']))[1])]
assert m.u.mem_read(syms['g_songerinfo_flag'],1)==b'\1'; passed()

# Now Playing targets the queue even when the last browsed list has unrelated rows.
for state in (3,2):  # paused and playing both expose the same actions
    m=playing_menu(); m.handlers.pop(syms['mclGetPlayStatus'],None); m.word(0xa50084,state)
    m.press(5000); assert m.release()==1
    m.press(6000); assert m.hold()==11 and m.labels()==SONG_MENU[:2]+['View Queue']+SONG_MENU[2:]+["Shuffle","Repeat","Group by: Album"]
    assert m.nodes[m.title]['text']=='B' and m.release()==0
    m.press(7000); assert m.release()==1 and m.get(0xa50084)==state; passed()
# A tagged song's menu is titled by its tag, not its file name.
m=playing_menu(); m.word(m.items(m.get(syms['mcl_pdeqplaylist']))[1]+O['REC_TITLE'],m.string('Bee'))
m.press(6000); assert m.hold()==11 and m.nodes[m.title]['text']=='Bee'; passed()
# A folder play's untagged record: the player's parsed title once it has parsed that file.
m=playing_menu(); id3=syms['g_play_id3_info']; m.u.mem_write(id3,b'/p/B\0'); m.u.mem_write(id3+O['ID3_TITLE'],b'Parsed\0')
m.press(6000); assert m.hold()==11 and m.nodes[m.title]['text']=='Parsed'; passed()
m=playing_menu(); assert m.run(2) is None and m.opened[-1][0]=='playerqueue_page' and m.names()==['A','B','C'] and not m.playback(); passed()
for action,expected,said in ((0,['A','B','B','C'],None),(1,['A','B','C','B'],None)):
    m=playing_menu(); assert m.run(action)==said and m.names()==expected and not m.playback(); passed()
m=playing_menu(); assert m.run(3) is None
assert [c[2:] for c in m.calls if c[0]=='batch_add_file']==[(0xf00a,m.get(syms['mcl_pdeqplaylist']))]
assert sel(m)[:2]==[('batch_init_selectrecord',3),('batch_set_selectitem',1)]; passed()
m=playing_menu(); m.favs.add('B'); assert m.run(3) is None
assert [c[1] for c in m.calls if c[0]=='deleteMusicFromFav']==[m.items(m.get(syms['mcl_pdeqplaylist']))[1]]; passed()
m=playing_menu(); m.run(4)
assert m.opened[-1]==('localmusic/playlist_page',0x2f001)
assert sel(m)==[('batch_init_selectrecord',3),('batch_set_selectitem',1)]; passed()
for action,page in ((5,'playerjumpinfo_page'),(6,'localmusic/artistinfo_page')):
    m=playing_menu(); m.config['ARTISTCF']='0'; m.run(action); assert m.opened[-1][0]==page
    if action==6: assert m.opened[-1][2]==m.items(m.get(syms['mcl_pdeqplaylist']))[1]
    passed()
for stage in ('open','action'):
    for change in ('advance','replace','resize','other','song','cue','stream'):
        m=playing_menu(); m.press(100)
        if stage=='action': assert m.hold()==11; m.release(); m.pick(0)
        else: assert m.call(O['KEY_PLAY'],address=syms['on_wm_keylong_fun'],event_type=O['EVT_KEY_LONG'],gap=0)==11
        q=m.get(syms['mcl_pdeqplaylist'])
        if change=='advance': m.word(O['MCL_POS'],2)
        elif change=='replace': m.word(syms['mcl_pdeqplaylist'],m.deque([m.song(c) for c in 'ABC']))
        elif change=='resize': m.items(q).append(m.song('D'))
        elif change=='other': m.word(m.items(q)[0]+O['REC_PATH'],m.string('/different'))
        elif change=='song': m.word(m.items(q)[1]+O['REC_PATH'],m.string('/different'))
        elif change=='cue': m.word(m.items(q)[1]+O['REC_CUE_START'],123)
        else: m.word(O['MCL_TYPE'],5)
        m.advance(0)
        if stage=='open': assert m.nodes[m.top]['name']=='playing_page'
        else: assert m.names(q)==(['A','B','C','D'] if change=='resize' else ['A','B','C'])
        assert not m.playback(); passed()
for kw in ({'queue':0},{'queue':1},{'queue':3}):
    m=playing_menu(**kw)
    if kw['queue']==3: m.word(O['MCL_TYPE'],5)
    m.press(100); assert m.hold()==0 and m.nodes[m.top]['name']=='playing_page'; passed()
m=playing_menu(); m.airplay=2; m.press(100); assert m.hold()==0; passed()

# The existing non-pooled playlist rows are guarded at their final click dispatch.
for stale in (False,True):
    m=PlayingPlaylistMachine(); m.run(4)
    assert m.nodes[m.top]['name']=='playlist_page'
    for row in m.playlist_rows:
        f,ctx=m.handler(row,O['EVT_CLICK']); assert f!=m.STOCK_PICK and ctx==row
    if stale: m.word(O['MCL_POS'],2)
    f,ctx=m.handler(m.playlist_rows[2],O['EVT_CLICK'])
    assert m.call(address=f,args=(ctx,m.event,0,0),gap=0)==0  # a STOP would leave the scroll_view its grab
    assert m.added==([] if stale else ['B'])
    if not stale: assert sel(m)==[('batch_init_selectrecord',3),('batch_set_selectitem',1)]
    f,ctx=m.handler(m.top,O['EVT_DESTROY']); m.call(address=f,args=(ctx,m.event,0,0),gap=0)
    m.top=m.stack[0]; m.press(200); assert m.hold()==11; passed()

for count in (0,3):
    for mode in (0,1,2):
        m=PlaylistMachine(count,mode); kids=m.rebuild()
        assert len(kids)==count+(0 if mode else 1)
        previous=len(kids); kids=m.rebuild(); assert len(kids)==previous
        # Restacking leaves stock's numeric button names/context unchanged.
        if count:
            row=kids[0 if mode else 1]
            button=m.nodes[row]['children'][0]
            assert m.nodes[button]['name']=='0'
            assert m.handler(button,O['EVT_CLICK'])==(m.STOCK_PICK,button)
        passed()

for stale in (False,True):
    m=PlaylistMachine(3,2)
    # Open through Now Playing so the picker is tracked, then rebuild as creation does.
    m.top=m.stack[0]; m.run(4); page=m.top
    m.view=m.nodes[page]['children'][0]; m.nodes[m.view]['name']='scroll_view'
    m.word(syms['p_deque_playlist'],m.deque([m.song('Created')]))
    kids=m.rebuild(); button=m.nodes[kids[0]]['children'][0]
    f,ctx=m.handler(button,O['EVT_CLICK']); assert f!=m.STOCK_PICK
    if stale: m.word(O['MCL_POS'],2)
    assert m.call(address=f,args=(ctx,m.event,0,0),gap=0)==0
    assert m.added==([] if stale else ['B']); passed()


# Playlists' rows keep 1.7.6's: stock's placeholder, no row art asked, read or stopped; and the Add to Playlist
# picker shares the page and stays as it is.
PL_ART=lambda cd: f'file:///mnt/mmc/.coverflow/pl_{cd}_0000abcd_s.jpg'
for mode in (0,1,2):
    m=PlaylistMachine(0,mode); pl_art_lists(m,3); m.art={11:PL_ART(11)}; kids=m.rebuild()
    assert [m.nodes[pl_art_of(m,m.nodes[r]['children'][0])]['image'] for r in kids[-3:]]==['playlist_default']*3
    assert not m.asks and not m.refreshes and not [h for h in m.nodes[m.top].get('handlers',()) if h[0]==O['EVT_DESTROY']]; passed()

# Stock's add mode is one global, left by a picker however it closes: a page coming back rebuilds as what it opened as.
for cls in (PlaylistMachine,):
    m=cls(3,0); kids=m.rebuild(); home=m.top; shown=len(kids)
    picker=m.node('window','playlist_page',[m.node('scroll_view','scroll_view')]); m.word(m.nodes[picker]['children'][0]+O['W_PARENT'],picker)
    m.word(m.mode,1); m.top,m.view=picker,m.nodes[picker]['children'][0]
    kids=m.rebuild(); assert m.get(m.mode)==1 and len(kids)==3
    m.top,m.view=home,m.nodes[home]['children'][-1]
    kids=m.rebuild(); assert m.get(m.mode)==0 and len(kids)==shown; passed()

# Playlist View: Cover Flow (Display, PLAYLISTCF): the page opens unseen (opacity 0, no slide) and its playlists go to
# Cover Flow on the next pass (coverflow_playlists, test/coverflow.py), the page shown under them for their Return; once
# per page, so coming back to it shows the list. Library's row, Home's list and shortcut 7 all open it through this
# rebuild. Off, the Add to Playlist picker, no playlists, or the page gone or covered first: the list, as before. Every
# time: the covers are the playlists' art.
pl_veiled=lambda m: m.u.mem_read(m.top+0x34,1)[0]==0 and m.nodes[m.top]['anim_hint']==''
pl_shown=lambda m: m.u.mem_read(m.top+0x34,1)[0]==0xff and m.nodes[m.top]['anim_hint']==PL_HINT
for base in (PlaylistMachine,):
    m=pl_cf(base); m.rebuild()
    assert pl_veiled(m) and not m.handed and m.refreshes==1; m.advance(0,clear=False)  # one read of the songs, rows and covers
    assert not m.asks,(base,m.asks)  # no row art
    assert m.handed==[['List 0','List 1']] and pl_shown(m),base
    m.rebuild(); m.advance(0,clear=False); assert len(m.handed)==1 and pl_shown(m); passed()  # back on the page: the list
for base in (PlaylistMachine,):
    for count,mode,on in ((2,0,'0'),(2,1,'1'),(2,2,'1'),(0,0,'1')):
        m=pl_cf(base,count,mode,on); m.rebuild(); m.advance(0,clear=False)
        assert not m.handed and pl_shown(m),(base,count,mode,on); passed()
m=pl_cf(PlaylistMachine); m.rebuild()
f,ctx=m.handler(m.top,O['EVT_DESTROY']); m.call(address=f,args=(ctx,0,0,0),gap=0,clear=False)
m.advance(0,clear=False); assert not m.handed and m.stops==1; passed()  # the covers' builds stop too
# ... or another window over it by the next pass: no covers, the page shown under it.
m=pl_cf(PlaylistMachine); m.rebuild(); page=m.top; m.top=m.node('window','other_page'); m.stack.append(m.top)
m.advance(0,clear=False); m.top=page; assert not m.handed and pl_shown(m); passed()
# Centre on a playlist (coverflow.c): a click at x 0 on its row on the Playlists page under
# the covers, which stay; its list opens over them, so Return comes back to them, as from an album. The row is found
# by the playlist's cd_num: the list may have been read again, reordered, since the covers copied it.
for base in (PlaylistMachine,):
    m=pl_cf(base,count=3,on='0'); m.rebuild(); page=pl_under(m); m.clicks=[]; xs=[]
    m.on_click=lambda w,e,f=m.on_click: (xs.append(m.get(e+O['EVENT_X'])),f and f(w,e))
    m.call(address=payload_syms['playlist_open'],args=(page,10,0,0),gap=0,clear=False)  # List 0, now the third row
    assert [m.nodes[c]['name'] for c in m.clicks]==['2'] and xs==[0],(base,m.clicks); passed()

# Back from an opened playlist keeps its row: opening one writes the browsing state the other lists' memory hashes.
for cls in (PlaylistMachine,):
    m=cls(3,0); kids=m.rebuild(); m.paint(m.view)
    for _ in range(2): m.call(O['KEY_NEXT'])
    m.paint(m.view); row=m.selected(m.view); assert row==2
    m.u.mem_write(syms['g_local_classinfo_save']+4,b'\x07\0\0\0'); m.word(syms['g_class_type'],0xff13)
    kids=m.rebuild(); m.paint(m.view); assert m.selected(m.view)==row; passed()


# Short press toggles once; a hold opens one menu titled by its row, its release is swallowed and
# the next short press toggles again. A repeated long event of the same press opens nothing.
m=QueueMachine(); page=m.top
m.press(5000); assert m.release()==1
m.press(6000); assert m.hold()==11 and m.nodes[m.top]['name']=='sortselect_dialog'
assert {c[1:] for c in m.calls if c[0]=='widget_off_by_func'}=={(m.top,O['EVT_KEY_UP'],O['SORTSELECT_KEYUP']),(m.back,O['EVT_CLICK'],O['SORTSELECT_CLOSE'])}
assert m.nodes[m.title]['text']=='Row 0' and m.labels()==SONG_MENU
assert m.hold()==0 and not any(c[0]=='navigator_to' for c in m.calls) and len(m.stack)==2
assert m.release()==0
m.press(6500); assert m.release()==1; passed()
# Return (the replaced dialog key-up) dismisses without the stock sort flag; other keys pass.
f,ctx=m.handler(m.top,O['EVT_KEY_UP']); ev=m.alloc(0x40); m.word(ev,O['EVT_KEY_UP']); m.word(ev+O['EVENT_KEY'],O['KEY_NEXT'])
assert m.call(address=f,args=(ctx,ev,0,0),gap=0)==0 and m.top!=page
m.word(ev+O['EVENT_KEY'],O['KEY_RETURN']); assert m.call(address=f,args=(ctx,ev,0,0),gap=0)==11
assert m.top==page and not m.toasts and m.names()==['A','B','C'] and m.u.mem_read(syms['g_sort_changeflag'],1)==b'\0'
passed()
# A dropped release (AWTK aborts keys when windows change) leaves a latch that must not eat a later
# press: the press time differs.
m=QueueMachine(); m.press(1); assert m.hold()==11
m.u.mem_write(m.status+O['INPUT_KEYS'],bytes(O['INPUT_KEY_SIZE'])); m.press(2); assert m.release()==1; passed()
# The hold cancels a pending centre click. Wheel and centre then act on the menu only and the list
# keeps its selection. Touch and centre arrive as the same click and run once.
m=QueueMachine(); m.call(); m.call(); assert m.selected(m.surface)==2
m.call(O['KEY_CENTER']); m.press(100); m.hold(); m.release(); m.advance(300); assert not m.dispatched()
m.paint(m.view); assert m.call()==11 and m.selected(m.view)==1 and m.selected(m.surface)==2
assert m.confirm()==11 and m.dispatched()[0][1]==m.nodes[m.view]['children'][1]
m.pick(1); m.pick(1); m.advance(0); blink_out(m)
assert m.names()==['A','B','C','Row 2'] and not m.toasts
assert m.top==page and m.selected(m.surface)==2 and not m.playback(); passed()
# Play next lands after the playing track, on the logical row of a recycled table. Later tracks,
# the shuffle pool and the previous index shift; duplicates stay; playback is never touched.
m=QueueMachine(); m.word(O['MCL_LASTPOS'],2)
assert m.run(0,steps=4) is None and m.names()==['A','Row 4','B','C']
assert m.pool()==[0,2,3,1] and m.mcl('MCL_LASTPOS')==3 and m.mcl('MCL_POS')==0
m.run(0); assert m.names()==['A','Row 4','Row 4','B','C'] and not m.playback(); passed()
# An artist's albums use the stock detail queries (Albums, below Coverflow's); a folder row loads
# like folder_enter, then its subfolders in listing order, dot folders skipped. Only songs join, in
# order, and the staging deque is restored.
for cls,artist_type,page,query in ((0xff01,1,'album_page',('getMusicByAlbumAndAlbumSonger','Album','Artist')),
        (0xff01,0,'localclass_page',('getMusicByAlbumAndSonger','Album','Artist')),
        (0xf001,0,'folder_page',('toolsLoadDirectory','/mnt/sd/Music/Row 0/dir',None))):
    m=QueueMachine(page=page,cls=cls,pos=2); m.word(syms['g_artist_type'],artist_type)
    if page=='folder_page':
        m.word(m.row(0)+O['REC_TYPE'],4); m.listings['/mnt/sd/Music/Row 0/dir']=[m.song('T3'),m.song('.hidden',4)]
    want=['A','B','C','T1','T3','T2'] if page=='folder_page' else ['A','B','C','T1','T2']
    assert m.run(1) is None and m.names()==want and m.query[:3]==query, m.query
    assert page!='folder_page' or [m.text(c[1]) for c in m.calls if c[0]=='toolsLoadDirectory']==['/mnt/sd/Music/Row 0','/mnt/sd/Music/Row 0/dir']
    assert m.names(m.get(syms['tools_pdeq_directory']))==['staged'] and m.pool()==list(range(len(want)))
    passed()
# Artist, composer and genre rows, and their album lists, use batch_add_file's per-class queries.
for cls,artist_type,query in ((0xf004,0,('getMusicBySonger','Artist',None)),(0xf004,1,('getMusicByAlbumArtist','Artist',None)),
        (0xf005,0,('getMusicByComposer','Comp',None)),(0xf006,0,('getMusicByGenre','Pop',None)),
        (0xff02,0,('getMusicByAlbumAndComposer','Album','Comp')),(0xff03,0,('getMusicByAlbumAndGenre','Album','Pop'))):
    m=QueueMachine(page='localclass_page',cls=cls,pos=2); m.word(syms['g_artist_type'],artist_type)
    m.word(m.row(0)+0x20,m.string('Comp')); m.word(m.row(0)+0x1c,m.string('Pop'))
    assert m.run(1) is None and m.names()==['A','B','C','T1','T2'] and m.query[:3]==query, m.query
    assert m.query[3]==0 or cls<0xff00; passed()
# Queue category expansion uses music scope; folder expansion still includes spoken tracks.
for cls in (0xf004,0xf005,0xf006,0xff01,0xff02,0xff03,1):
    for action in (0,1):
        m=ScopedQueueMachine(page='folder_page' if cls==1 else 'localclass_page',cls=cls)
        m.found=[m.song('Music'),m.song('Episode'),m.song('Book')]
        for r,path in zip(m.found,('/mnt/mmc/Music/song.flac','/mnt/mmc/pOdCaStS/episode.mp3','/mnt/mmc/elsewhere/BOOK.M4B')):
            m.word(r+O['REC_PATH'],m.string(path))
        m.word(m.row(0)+0x20,m.string('Comp')); m.word(m.row(0)+0x1c,m.string('Pop'))
        if cls==1: m.word(m.row(0)+O['REC_TYPE'],4)
        assert m.run(action) is None
        added=['Music','Episode','Book'] if cls==1 else ['Music']
        assert m.names()==(['A']+added+['B','C'] if action==0 else ['A','B','C']+added)
        assert m.get(payload_syms['library_music'])==0
        assert m.names(m.get(syms['tools_pdeq_directory']))==['staged']
passed()
# An Unknown row (id -1) queries the empty name; an artist's All songs row (-2) sets the flag.
m=QueueMachine(page='localclass_page',cls=0xf004); m.word(m.row(0)+O['REC_ID'],-1); m.run(1)
assert m.query[:2]==('getMusicBySonger',None); passed()
m=QueueMachine(page='localclass_page',cls=0xff01); m.word(m.row(0)+O['REC_ID'],-2); m.run(1)
assert m.query==('getMusicByAlbumAndSonger','Album','Artist',1); passed()
# Each row gets the menu that fits it. Songs: favourite as stock's heart, add to a playlist and go
# to album and artist; collections shuffle instead; folders have no favourite; Coverflow (below)
# has no playlist. Go to is left out where it would land on the page itself or a second instance.
def menu(m,setup=None):
    if setup: setup(m)
    m.press(5); assert m.hold()==11; t=m.nodes[m.title]['text']; got=m.labels(); m.release(); return t,got
GROUP=['Play Next','Add to Queue','Shuffle','Add to Playlist']
for kw,setup,want in (({},None,('Row 0',SONG_MENU)),
        ({},lambda m:m.favs.add('Row 0'),('Row 0',[*SONG_MENU[:2],'Remove from Favourites',*SONG_MENU[3:]])),
        ({},lambda m:m.open_pages.update({'artistinfo_page','playerjumpinfo_page'}),('Row 0',SONG_MENU[:4])),
        ({'cls':0xff10,'page':'album_page'},None,('Row 0',[*SONG_MENU[:4],'Go to Artist'])),
        ({},lambda m:m.word(m.row(0)+O['REC_ALBUM'],0),('Row 0',[*SONG_MENU[:4],'Go to Artist'])),
        ({'cls':0xf003,'page':'album_page'},None,('Album',[*GROUP[:3],'Add to Favourites','Rate Album',GROUP[3],'Go to Artist'])),
        ({'cls':0xff01,'page':'album_page'},None,('Album',GROUP)),
        # An artist's tabs set classinfo +0, not g_class_type: Albums first, then Songs after an album.
        ({'cls':0xff07,'page':'artistinfo_page'},lambda m:m.word(syms['g_local_classinfo_save'],0xff01),('Album',GROUP)),
        ({'cls':0xff01,'page':'artistinfo_page'},lambda m:(m.word(syms['g_local_classinfo_save'],0xff07),m.open_pages.add('artistinfo_page')),('Row 0',SONG_MENU[:5])),
        ({'cls':0xf004,'page':'localclass_page'},None,('Artist',GROUP)),
        ({'cls':0xf006,'page':'localclass_page'},lambda m:m.word(m.row(0)+0x1c,m.string('Pop')),('Pop',GROUP)),
        ({'page':'folder_page','cls':1},lambda m:m.word(m.row(0)+O['REC_TYPE'],4),('Row 0',GROUP))):
    assert menu(QueueMachine(**kw),setup)==want, (kw,want); passed()
# Favourites: Add runs batch-select's Add to My Fav for the row alone, which tags a folder file;
# Remove deletes it, and on My Fav itself flags the list to reload as Now Playing's heart does.
m=QueueMachine(); assert m.run(2,steps=3) is None and m.names()==['A','B','C']
assert sel(m)==[('batch_init_selectrecord',20),('batch_set_selectitem',3),('batch_add_file',0xf001)]
assert [c[2:] for c in m.calls if c[0]=='batch_add_file']==[(0xf00a,m.get(syms['p_deque_showlist']))]; passed()
for cls,flag in ((0xf001,0),(0xf00a,1)):
    m=QueueMachine(cls=cls); m.favs.add('Row 0'); assert m.run(2) is None
    assert [c[1] for c in m.calls if c[0]=='deleteMusicFromFav']==[m.row(0)] and m.u.mem_read(syms['g_delete_flag'],1)[0]==flag
    passed()
# Add to playlist opens the stock playlist page in its add mode (context: 1 << 16 | class). A song's
# row is selected first, as the batch Add to playlist does, and the page adds it itself; an album's
# row selects nothing: its own songs are added at the pick (playlists.c pl_add_songs).
for kw,row,chosen in (({},3,[('batch_init_selectrecord',20),('batch_set_selectitem',1)]),({'cls':0xf003,'page':'album_page'},5,[])):
    m=QueueMachine(**kw); assert m.run(row,steps=1) is None
    assert m.opened[-1]==('localmusic/playlist_page',0x10000|m.get(syms['g_class_type']))
    assert sel(m)==chosen and m.names()==['A','B','C']; passed()
# Shuffle plays the collection's songs from a random one with shuffle saved, as Shuffle Songs.
# Then the payload's Shuffle Songs takes the queue over (test/playback.py), so Up Next has an order.
m=QueueMachine(cls=0xf004,page='localclass_page'); m.handlers[payload_syms['playback_shuffle']]='stock_playback_shuffle'  # a payload call: no t9
assert m.run(2) is None
assert m.opened[-1][:2]==('playing_page',['T1','T2']) and m.opened[-1][2] in (0,1) and m.opened[-1][3:]==(0xf001,2) and [c[1:3] for c in m.calls if c[0]=='config_playmode']==[(2,1)]
assert [c[0] for c in m.calls].count('stock_playback_shuffle')==1; passed()
m=QueueMachine(cls=0xf004,page='localclass_page'); m.found=[]; assert m.run(2)=='Queue unchanged' and m.opened[-1][0]!='playing_page'; passed()
# The Queue menu's Shuffle drawing a long track that's playing isn't a pick of it: another song, the queue replaced as for
# any draw. Alone in the list it opens Now Playing, with no mode change, no load and no "Queue unchanged".
m=KeepsMachine(cls=0xf004,page='localclass_page'); assert m.run(2) is None and m.opened[-1][0]=='playing_page' and m.opened[-1][2]!=m.drawn[0] and not m.nps
assert [c[1:3] for c in m.calls if c[0]=='config_playmode']==[(2,1)]; passed()
m=KeepsMachine(cls=0xf004,page='localclass_page'); m.found=m.found[:1]; assert m.run(2) is None and m.nps==1 and not [c for c in m.calls if c[0]=='config_playmode'] and m.opened[-1][0]!='playing_page'; passed()
# Go to album fills the album query as Now Playing's Album info and opens playerjumpinfo_page; Go to
# artist opens artistinfo_page with {class, record}. Closing either puts the browsing state back.
info=syms['g_local_classinfo_save']
for row,want in ((4,'playerjumpinfo_page'),(5,'localmusic/artistinfo_page')):
    m=QueueMachine(); m.config['ARTISTCF']='0'; m.u.mem_write(info,bytes(range(256))*3+bytes(144)); before=bytes(m.u.mem_read(info,912))
    page=m.top; assert m.run(row,steps=2) is None and m.opened[-1][0]==want and m.top!=page
    if row==4:
        assert m.get(info)==0xff10 and m.u.mem_read(info+9,1)==b'\0' and m.text(info+0xd)=='Album' and m.text(info+0x10d)=='Artist'
    else: assert m.opened[-1][1:]==(0xf001,m.row(2))
    f,ctx=m.handler(m.top,O['EVT_WINDOW_CLOSE']); m.call(address=f,args=(ctx,m.event,0,0),gap=0)
    assert bytes(m.u.mem_read(info,912))==before and m.names()==['A','B','C']; passed()
# An empty queue is filled by the stock loader without starting playback.
m=QueueMachine(queue=0); assert m.run(0) is None and m.names()==['Row 0'] and m.mcl('MCL_POS')==0
assert m.mcl('MCL_TYPE')==0xf001 and m.pool()==[0] and not m.playback(); passed()
# Gapless: a preload of pos+1 is closed exactly when the new tracks land there.
for row,pos,closed in ((0,0,True),(1,0,False),(1,2,True)):
    m=QueueMachine(pos=pos); m.word(O['MCL_PRELOAD'],1); m.word(O['MCL_FD'],9); m.run(row)
    assert (m.sent==[(9,b'{mcl-closegapless\\null}',23,0)] and m.mcl('MCL_PRELOAD')==-1) if closed else (not m.sent and m.mcl('MCL_PRELOAD')==1)
    passed()
# Shuffle: the patched mclNextSong call runs the stock pick, then plays the Play next track once.
assert struct.unpack_from('<I',demo,fileoff(demo,SHUFFLE_CALL[0]))[0]==jal(payload_syms['ringnav_shuffle'])
m=QueueMachine(mode=2); m.run(0,steps=5); assert m.names()==['A','Row 5','B','C']
import scenarios.bluetooth
# Screen off, the window manager does not paint: stock blanks the framebuffer but paints on. A window
# animation still paints.
for light,animating in ((1,0),(0,0),(0,1)):
    s=Machine(); s.handlers[sleep_hook+12]='stock_sleep'
    vt=s.alloc(16); s.word(s.wm+0x94,vt); s.word(vt+0xc,0x400100); s.handlers[0x400100]='wm_vt_paint'
    s.byte(syms['g_backlight_status'],light); s.animating=animating
    s.call(address=sleep_hook,args=(0x1234,0,0,0),gap=0)  # the pass that sees the screen go off
    s.calls=[]; s.call(address=WM_PAINT_LEAF[1],args=(s.wm,0,0,0),gap=0,clear=False)
    assert ('wm_vt_paint' in [c[0] for c in s.calls])==bool(light or animating), (light,animating)
passed()
for want in (1,3):
    m.call(address=syms['mclNextSong'],args=(0,0,0,0),gap=0)
    assert m.picks[-1]==1 and m.mcl('MCL_POS')==want and any(c[0]=='mclStartPlayer' for c in m.calls)
passed()
# Previous then Next in stock Shuffle returns to the track Previous left, not a new random pick.
m=QueueMachine(mode=2); m.mock('pthread_mutex_lock@GLIBC_2.0','pthread_mutex_unlock@GLIBC_2.0')
m.call(address=syms['mclNextSong'],args=(0,0,0,0),gap=0); m.word(O['MCL_POS'],1)
m.call(address=syms['mclPrevSong'],args=(0,0,0,0),gap=0); assert m.picks[-1]==0 and m.mcl('MCL_POS')==0
for want in (1,2):
    m.call(address=syms['mclNextSong'],args=(0,0,0,0),gap=0); assert m.mcl('MCL_POS')==want
passed()
# Scan Folders' row click (#254): a tap past stock's tick column on a folder with no folders inside moves to x 0, which
# ticks; one holding folders opens as it was, and a tap already in the column, or off any row, is never listed.
for index,x,want,listed in ((0,200,200,['/m/0']),(1,200,0,['/m/1']),(2,81,0,['/m/2']),(1,80,80,[])):
    m=SpecFolderMachine(); assert m.tap(index,x)==(listed,(0x77,want)),(index,x,m.listed,m.seen)
m=SpecFolderMachine(); assert m.tap(1,200,on_row=False)==([],(0x77,200)); passed()
# ... and its ticks last from folder to folder. Stock's are the listed folder's alone, cleared by every folder opened and
# every Return, so albums ticked under two artists never reached one scan and Scan in a folder with none ticked said
# "Folder not specified". Each folder shows its ticks again, with stock's select-all flag when they are all its rows.
m=SpecFolderMachine(); assert m.enter()==1 and m.scan()=='stock'  # nothing ticked: stock's click, its message
assert m.enter(0)==1; m.tick(0); assert m.back()==1 and m.ticks==[0,0] and not m.all()  # A/1 ticked, back at the card
assert m.enter(1)==1 and m.ticks==[0]; m.tick(0); assert m.back()==1 and m.ticks==[0,0]  # B/1 too
assert m.enter(0)==1 and m.ticks==[1,0] and not m.all() and m.back()==1  # A lists its tick again
assert m.enter(1)==1 and m.ticks==[1] and m.all()==1 and m.back()==1  # B's is its every row
assert m.scan()==['/mnt/mmc/A/1','/mnt/mmc/B/1'] and m.enter()==1 and m.scan()=='stock'  # one scan takes both, and forgets them
# A tick taken off again leaves; the listed folder's ticks count without leaving it; a refused folder keeps them.
m=SpecFolderMachine(); m.enter(); m.enter(0); m.tick(0); m.tick(1); m.back(); m.enter(0); m.tick(0); assert m.enter(0)==-1 and m.ticks==[0,1]
m.back(); m.tick(1); assert m.scan()==['/mnt/mmc/A/2','/mnt/mmc/B']
# Cancel unticks every folder, the ones not listed too; Return from the card's list, which leaves the page, forgets them.
m=SpecFolderMachine(); m.enter(); m.enter(0); m.tick(0); m.back(); m.tick(1); m.cancel(); assert m.ticks==[0,0] and m.order==['stock_cancel']
assert m.enter(0)==1 and m.ticks==[0,0] and m.scan()=='stock'
m=SpecFolderMachine(); m.enter(); m.enter(0); m.tick(0); m.back(); assert m.back()==0 and m.enter()==1 and m.enter(0)==1 and m.ticks==[0,0]
# Seventeen ticks outgrow the list's first block of sixteen and all reach the scan.
m=SpecFolderMachine(); m.TREE={'/mnt/mmc':tuple(f'/mnt/mmc/{i}' for i in range(17))}; m.enter(); m.ticks=[1]*17
assert m.scan()==sorted(m.TREE['/mnt/mmc']) and len(m.resized)==1; passed()
# Update Library: the stock scanner, nested folders and all, has no song limit: stock's 20,000 went with V1.36, and
# Q2 Pod's own 65,000 with it. Only the folder listing, paths and database insert are mocked.
SONGS,STOP,LISTING=0xa50524,0xa50528,0xa50118  # toolsGetMusicNum's count, toolsStopUpdateMusic's flag, the listing deque
class ScanMachine(Machine):
    def __init__(self,tree,songs,patched=True,stop_at=None):
        super().__init__(patched); self.tree=tree; self.added=[]; self.stop_at=stop_at
        for n in ('toolsSetScanFolderPath','toolsCheckItemExist','deque_size','deque_at','sprintf@GLIBC_2.0'): self.handlers[syms[n]]='scan:'+n
        self.handlers[0x5d6520]='scan:list'; self.handlers[0x5da07c]='scan:insert'  # private: lists a folder, adds a song
        self.word(SONGS,songs); self.word(LISTING,self.alloc(0x20))
    def hook(self,u,address,size,unused):
        name=self.handlers.get(address,'')
        if not name.startswith('scan:'): return super().hook(u,address,size,unused)
        assert u.reg_read(UC_MIPS_REG_T9)==address
        name=name[5:].split('@')[0]; a,b,c,d=[u.reg_read(r) for r in REGS]; ret=0
        if name=='list':
            self.path=self.text(a); self.listing=[]
            for n in self.tree[self.path]:
                r=self.alloc(0x60); self.word(r+O['REC_NAME'],self.string(n))
                self.word(r+O['REC_TYPE'],4 if f'{self.path}/{n}' in self.tree else 8); self.listing.append(r)
        elif name=='deque_size': assert a==self.get(LISTING); ret=len(self.listing)
        elif name=='deque_at': ret=self.listing[b]
        elif name=='sprintf': assert self.text(b)=='%s/%s'; u.mem_write(a,f'{self.text(c)}/{self.text(d)}'.encode()+b'\0')
        elif name=='insert':
            self.added.append(f'{self.path}/{self.text(self.get(a+O["REC_NAME"]))}'); self.word(SONGS,self.get(SONGS)+1)
            if len(self.added)==self.stop_at: self.byte(STOP,1)  # Back on the Update Library dialog
        self.returns(ret)
def scan(songs,tree={'/m':['a']},**kw):
    """(return, songs added, stop flag, count): 1 finished, 0 stopped."""
    m=ScanMachine(tree,songs,**kw)
    return m.call(address=syms['toolsLoadAllFile'],args=(m.string('/m'),0,0,0),gap=0),m.added,m.u.mem_read(STOP,1)[0],m.get(SONGS)
for patched in (True,False):
    for songs in (19999,20000,32767,32768,64999,65000,65001):
        assert scan(songs,patched=patched)==(1,['/m/a'],0,songs+1),(patched,songs); passed()
nested={'/m':['a','sub','b'],'/m/sub':['c','d']}
assert scan(0,nested)==(1,['/m/a','/m/sub/c','/m/sub/d','/m/b'],0,4); passed()
assert scan(64998,nested)==(1,['/m/a','/m/sub/c','/m/sub/d','/m/b'],0,65002); passed()  # past 65,000 inside a subfolder
assert scan(0,nested,stop_at=2)==(0,['/m/a','/m/sub/c'],1,2); passed()  # stock's look at the stop flag before each entry
assert scan(0,{'/m':['a','b','c']},stop_at=1)==(0,['/m/a'],1,1); passed()
# A folder rescan refreshes existing tags in place, including quoted paths/tags and CUE rows.
# Run the actual recursive scanner and refresh wrapper against SQLite; full scans still add songs.
from build import SCAN_REFRESH
assert struct.unpack_from('<I',demo,fileoff(demo,SCAN_REFRESH[0]))[0]==jal(payload_syms['ringnav_scan_refresh'])
class FolderTagsMachine(ScanMachine):
    def __init__(self,patched=True,cue=False,valid=True,songs=1,title="New artist's tags"):
        super().__init__({'/m':["it's.flac"]},songs,patched=patched)
        self.valid=valid; self.cue=cue; self.title=title; self.reads=0; self.updates=[]
        self.db=sqlite3.connect(':memory:')
        self.db.execute('create table songtable(id primary key,filename,fileurl,album,songer,style,name,composer,albumsonger,year,track,cd_num,time,time_end,time_create,Initial)')
        self.old=(7,"it's.flac","/m/it's.flac",'Old album','Old artist','Old genre','Old title','Old composer','Old album artist',1990,1,1,10 if cue else 0,20 if cue else 0,123,ord('O'))
        self.db.execute('insert into songtable values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',self.old)
        # Another CUE segment in the same file must keep its own tags.
        self.db.execute('insert into songtable values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(8,*self.old[1:12],30,40,456,ord('O')))
        for n in ('taglib_file_new','taglib_file_tag','taglib_file_free','toolsGetMusicInfo','toolsUpdateDbTable','toolsTrimLeft','toolsTrimRight','toolsHanziToPinyin'):
            self.handlers[syms[n]]='refresh:'+n
    def hook(self,u,address,size,unused):
        name=self.handlers.get(address,'')
        a,b,c,d=[u.reg_read(r) for r in REGS]
        if name=='scan:toolsCheckItemExist':
            # The real folder listing includes the path and any parsed CUE tags.
            self.word(a+O['REC_PATH'],self.string("/m/it's.flac"))
            if self.cue:
                for off,v in ((0x48,10),(0x4c,20),(0x30,2026),(0x3c,3),(0x40,2)): self.word(a+off,v)
                for off in (0x14,0x18,0x1c,0x10,0x20,0x24): self.word(a+off,self.string("CUE's tags"))
            ret=self.text(self.get(a+O['REC_NAME']))!="new.flac"
        elif name.startswith('refresh:'):
            name=name[8:]; ret=0
            if name=='taglib_file_new':
                assert b==0  # TagLib's vendor ABI: tags only, no audio-properties scan.
                ret=123 if self.valid else 0
            elif name=='taglib_file_tag': assert a==123; ret=456
            elif name in ('toolsTrimLeft','toolsTrimRight'): u.mem_write(a,self.text(a).strip().encode()+b'\0')
            elif name=='toolsHanziToPinyin': u.mem_write(b,self.text(a).encode()+b'\0')
            elif name=='toolsGetMusicInfo':
                self.reads+=1; assert (a,self.text(c))==(0,"/m/it's.flac"); ret=1
                for off in (0,0x100,0x200,0x280,0x480,0x580): u.mem_write(b+off,(self.title if off==0x280 else "New artist's tags").encode()+b'\0')
                for off,v in ((0x680,2026),(0x684,2),(0x688,3)): self.word(b+off,v)  # year, disc, track
            elif name=='toolsUpdateDbTable':
                assert self.text(a)=='/mnt/data/database.db'; self.updates.append(self.text(b)); self.db.execute(self.text(b)); ret=1
        else: return super().hook(u,address,size,unused)
        self.returns(ret)
    def rescan(self):
        return self.call(address=syms['toolsLoadAllFile'],args=(self.string('/m'),self.string('songtable'),1,0),gap=0)
for patched in (False,True):
    for cue in (False,True):
        for valid in (False,True):
            m=FolderTagsMachine(patched,cue,valid); assert m.rescan()==1 and not m.added and m.get(SONGS)==1
            row=m.db.execute('select * from songtable where id=7').fetchone()
            changed=patched and (cue or valid)
            assert row==((7,*m.old[1:3],*(["CUE's tags" if cue else "New artist's tags"]*6),2026,3,2,*m.old[12:15],ord('C' if cue else 'N')) if changed else m.old)
            assert m.db.execute('select * from songtable where id=8').fetchone()==(8,*m.old[1:12],30,40,456,ord('O'))
            assert len(m.updates)==changed and m.reads==(patched and not cue and valid); passed()
for title,letter in (("  lower title  ",'L'),('7 songs','*'),('!song','#'),('','I'),('(null)','I')):
    m=FolderTagsMachine(title=title); assert m.rescan()==1
    assert m.db.execute('select Initial from songtable where id=7').fetchone()==(ord(letter),); passed()
m=FolderTagsMachine(songs=65000)  # a folder scan adds a new file at any count, and refreshes the old one beside it
m.tree['/m']=['new.flac',"it's.flac"]
assert m.rescan()==1 and m.added==['/m/new.flac'] and m.get(SONGS)==65001 and not m.u.mem_read(STOP,1)[0]
assert m.db.execute('select albumsonger from songtable where id=7').fetchone()==("New artist's tags",)
passed()
import scenarios.library
# Saved Favourites and playlist entries stay stored, in order, including spoken-only lists.
paths=['/mnt/mmc/pOdCaStS/Show/episode.mp3','/mnt/mmc/Music/song.flac',
       '/mnt/mmc/AUDIOBOOKS/chapter.mp3','/mnt/mmc/elsewhere/BOOK.M4B',
       '/mnt/mmc/Podcasts Extra/song.mp3','/mnt/mmc/Music/Podcasts/song.mp3']
for cls in (0xf00a,0xff20):
    for selected in (paths,[paths[0],paths[2],paths[3]]):
        m=ClassMachine(rows=len(selected))
        for i,path in enumerate(selected):
            m.word(m.row(i)+O['REC_PATH'],m.string(path))
            m.word(m.row(i)+O['REC_TITLE'],m.string('Tagged'))
        stored=m.deque(m.items(m.get(syms['p_deque_showlist'])))
        before=[bytes(m.u.mem_read(r,0x60)) for r in m.items(stored)]
        n=m.call(address=HOOKS['load_localclass_list'][0],args=(cls,0,0,0),gap=0)
        want=[f'Row {i}' for i,path in enumerate(selected) if cls==0xf00a or path in paths[1:2]+paths[4:]]
        assert m.names(m.get(syms['p_deque_showlist']))==want and n==len(want)
        assert [bytes(m.u.mem_read(r,0x60)) for r in m.items(stored)]==before
# Discovery stays playable in explicit playlists but is hidden from stored library views.
discovery_paths=['/mnt/mmc/Discovery/weekly/song.flac', '/mnt/mmc/dIsCoVeRy/track.flac',
                 '/mnt/mmc/Discovery Extra/song.flac', '/mnt/mmc/Music/Discovery/song.flac',
                 '/mnt/mmc/Discovery.flac', '/mnt/mmc/Music/keeper.flac']
for cls in (0xf00a,0xf008,0xf007,0xff20):
    for selected in (discovery_paths,discovery_paths[:2]):
        m=ClassMachine(rows=len(selected))
        m.scope_tree={'/mnt/mmc':[('Discovery',4)],'/mnt/mmc/Discovery':[]}
        m.scope_markers={'/mnt/mmc/Discovery/database.ignore'}; m.scope_scan()
        for i,path in enumerate(selected):
            m.word(m.row(i)+O['REC_PATH'],m.string(path))
            m.word(m.row(i)+O['REC_TITLE'],m.string('Tagged'))
        stored=m.deque(m.items(m.get(syms['p_deque_showlist'])))
        before=[bytes(m.u.mem_read(r,0x60)) for r in m.items(stored)]
        n=m.call(address=HOOKS['load_localclass_list'][0],args=(cls,0,0,0),gap=0)
        want=[f'Row {i}' for i in range(len(selected)) if cls==0xff20 or i>=2]
        assert n==len(want) and m.names(m.get(syms['p_deque_showlist']))==want
        assert [bytes(m.u.mem_read(r,0x60)) for r in m.items(stored)]==before
        assert m.get(payload_syms['library_music'])==0
passed()
# A playlist container remains even when its name/path looks like spoken audio.
m=ClassMachine(rows=1); m.word(m.row(0)+O['REC_TYPE'],4)
m.word(m.row(0)+O['REC_PATH'],m.string(paths[0]))
assert m.call(address=HOOKS['load_localclass_list'][0],args=(0xf00b,0,0,0),gap=0)==1
passed()
# Playlists' rows go to p_deque_playlist, so stock's count can outrun the showlist (empty after boot):
# the untitled-row pass reads the showlist's own rows only (also library_poll's import, which loads it).
for rows in (0,2):
    m=PlaylistsMachine(rows=rows)
    if rows: m.word(m.row(0)+O['REC_NAME'],m.string('a.flac')); m.word(m.row(0)+O['REC_PATH'],m.string('/p/a.flac'))
    assert m.call(address=HOOKS['load_localclass_list'][0],args=(0xf00b,0,0,0),gap=0)==18
    if rows: assert m.text(m.get(m.row(0)+O['REC_TITLE']))=='a'
passed()
# iPod song rows: an untagged song's title is its file name without the extension; a tag stays.
m=SongsMachine(page='localclass_page',cls=0xf001,rows=2); m.found=[m.song('a.flac'),m.song('Row 1')]
m.word(m.found[1]+O['REC_TITLE'],m.string('Tagged')); m.word(m.found[0]+O['REC_PATH'],m.string('/p/a.flac'))
m.call(address=HOOKS['load_localclass_list'][0],args=(0xf001,0,0,0),gap=0)
assert [m.text(m.get(m.row(i)+O['REC_TITLE'])) for i in (0,1)]==['a','Tagged']; passed()
# My Fav, Frequent and Recent: a row stock copied without its title takes the library's, by path, not
# its file name. Only the untitled rows' songs are read from the library, not the library.
for cls in (0xf00a,0xf008,0xf007):
    m=ClassMachine(page='localclass_page',cls=0xf001,rows=2)
    m.word(m.row(0)+O['REC_NAME'],m.string('05-song.flac')); m.word(m.row(0)+O['REC_PATH'],m.string('/p/05-song.flac'))
    m.handlers.pop(syms['getAllMusic']); m.split=[m.song('Row 0'),m.song('05-song.flac'),m.song('other')]; m.word(m.split[1]+O['REC_TITLE'],m.string('Song'))
    m.word(m.split[0]+O['REC_PATH'],m.string('/p/05-song.flac')); m.word(m.split[0]+O['REC_CUE_START'],1)  # a CUE image's other track
    m.call(address=HOOKS['load_localclass_list'][0],args=(cls,0,0,0),gap=0)
    t=m.get(m.row(1)+O['REC_TITLE'])  # no library title: as before
    assert m.text(m.get(m.row(0)+O['REC_TITLE']))=='Song' and m.text(t)=='Row 1', hex(cls)
    assert m.fetched==2, m.fetched  # the two of /p/05-song.flac; Row 1's path has none
passed()
# An empty category list says so once its page is up, instead of a black page.
m=ClassMachine(page='localclass_page',cls=0xf001,rows=0)
assert m.call(address=HOOKS['load_localclass_list'][0],args=(0xf006,0,0,0),gap=0)==0 and not m.toasts
m.advance(0); assert [t[3] for t in m.toasts]==['Update Library first']; passed()
# Albums: each stock row (a name) becomes that name's albums, told apart by album artist, else folder.
m=ClassMachine(page='localclass_page',cls=0xf001,rows=2); m.word(m.row(1)+O['REC_ALBUM'],m.string('Other'))
m.split=[m.song('Baroness'),m.song('STP')]; m.word(m.split[1]+O['REC_PATH'],m.string('/q/STP'))
assert m.call(address=HOOKS['load_localclass_list'][0],args=(0xf003,0,0,0),gap=0)==3
assert m.names(m.get(syms['p_deque_showlist']))==['Baroness','STP','Row 1']; passed()
# ...and comes back unread (library_lists.c albums_again): a load with the list still on show, and the Return from an
# album's songs (0xff10), which take a deque of their own while the Albums one waits for its page, run no query and
# copy no row, and the page's title is set again; the songs' deque goes. A library write reads it again, and the page
# closing (its EVT_DESTROY, handled once a page) frees a list waiting aside. Machines of its own: m stays the split's.
def albums_kept():
    def load(q,cls=0xf003): return q.call(address=HOOKS['load_localclass_list'][0],args=(cls,0,0,0),gap=0)
    def read(q): return [c[0] for c in q.calls if c[0] in ('stock_localclass','deque_init_copy','deque_assign','_deque_push_back')]
    def split_machine():
        q=ClassMachine(page='localclass_page',cls=0xf001,rows=2); q.word(q.row(1)+O['REC_ALBUM'],q.string('Other'))
        q.split=[q.song('Baroness'),q.song('STP')]; q.word(q.split[1]+O['REC_PATH'],q.string('/q/STP')); return q
    q=split_machine(); assert load(q)==3
    page=q.node('window','album_page'); q.nodes[q.wm]={'children':[page]}
    shown=q.get(syms['p_deque_showlist']); rows=list(q.items(shown)); q.fetched=0
    assert load(q)==3 and q.get(syms['p_deque_showlist'])==shown and q.items(shown)==rows and q.fetched==0
    assert not read(q) and [c[1] for c in q.calls if c[0]=='music_nagvation_title']==[0xf003]
    assert load(q,0xff10)==0  # stock's load: no songs here
    aside=q.get(syms['p_deque_showlist']); assert aside!=shown and q.items(shown)==rows  # the Albums list, whole, waits
    assert load(q)==3 and q.get(syms['p_deque_showlist'])==shown and q.items(shown)==rows and q.fetched==0
    assert not read(q) and aside not in q.deqs
    q.word(payload_syms['library_gen'],q.get(payload_syms['library_gen'])+2)  # a scan or a delete
    load(q); assert 'stock_localclass' in read(q) and q.fetched==2  # stock's query and ALBUM_SQL's again
    assert load(q,0xff10)==0 and q.get(syms['p_deque_showlist'])!=shown and shown in q.deqs  # aside again, same page
    gone=[h for h in q.nodes[page]['handlers'] if h[0]==O['EVT_DESTROY']]; assert len(gone)==1
    q.nested(gone[0][1],gone[0][2],q.event); assert shown not in q.deqs; passed()  # the page closed: nothing wants it
    # With no Albums page open (Now Playing's Go to Album), an album's songs free the list as stock's load does.
    q=split_machine(); shown=q.get(syms['p_deque_showlist']); load(q); load(q,0xff10)  # its window manager holds none
    assert q.get(syms['p_deque_showlist'])==shown and not [c for c in q.calls if c[0]=='widget_on']; passed()
    # A scan rereads the card's folder markers before its writer moves library_gen: while stock's scan thread runs,
    # the generation still the kept list's, an album's songs set nothing aside and an Albums load reads again.
    q=split_machine(); assert load(q)==3; page=q.node('window','album_page'); q.nodes[q.wm]={'children':[page]}
    shown=q.get(syms['p_deque_showlist']); q.word(O['SCAN_THREAD'],1); q.word(O['SCAN_DONE'],0)
    load(q,0xff10); assert q.get(syms['p_deque_showlist'])==shown  # nothing set aside: the songs had the shared deque
    load(q); assert 'stock_localclass' in read(q); passed()
    # library_query counts the reads a list must not be kept over: a query that failed.
    class FailingQueryMachine(LibraryQueryMachine):
        answer=None
        def hook(self,u,address,size,unused):
            if address in self.tramps and self.answer is not None: return self.returns(self.answer)
            return super().hook(u,address,size,unused)
    lq=FailingQueryMachine(); lq.word(payload_syms['library_music'],1)
    sql=lq.string('select id,album,songer,fileurl from songtable group by album COLLATE NOCASE')
    def ask(): return lq.call(address=HOOKS['toolsQueryDbTable'][0],args=(lq.string('/mnt/data/database.db'),sql,123,1),gap=0)
    def failed(): return lq.get(payload_syms['library_failed'])
    k=failed(); ask(); assert failed()==k  # answered
    lq.answer=-1; ask(); assert failed()==k+1; passed()  # failed
    # What a kept return costs the payload: its rows checked, a hash of each row's bytes (stock's deque_at, the mock's
    # here, adds its own a row on the Q2), and no query or copy.
    q=ClassMachine(page='localclass_page',cls=0xf001,rows=500); q.budget=5_000_000; assert load(q)==500
    count=[0]; counter=q.u.hook_add(UC_HOOK_CODE,lambda *a: count.__setitem__(0,count[0]+1))
    assert load(q)==500 and not read(q); q.u.hook_del(counter)
    cost_line('albums return 500 kept',count[0]); passed()
albums_kept()
# Run the actual Library query wrapper against SQLite, with mixed music/book/podcast tags and Unknowns.
# The flag is scoped by ringnav_localclass above; outside it (Coverflow, folders, Podcasts) SQL stays intact.
lm=LibraryQueryMachine(); AA="ifnull(nullif(albumsonger,''),songer)"
for query in ('select id,songer from songtable group by songer COLLATE NOCASE',
              'select id,albumsonger from songtable group by albumsonger COLLATE NOCASE',
              'select id,album,songer,fileurl from songtable group by album COLLATE NOCASE',
              "select id,album,songer,fileurl,albumsonger from songtable group by album COLLATE NOCASE,ifnull(albumsonger,'') COLLATE NOCASE,case ifnull(albumsonger,'') when '' then rtrim(fileurl,replace(fileurl,'/','')) end",
              "select * from songtable where ifnull(songer,'')='' order by id"):
    for scoped in (0,1,0):
        lm.word(payload_syms['library_music'],scoped)
        lm.call(address=HOOKS['toolsQueryDbTable'][0],args=(lm.string('/mnt/data/database.db'),lm.string(query),123,1),gap=0)
        assert (lm.sql==(query.replace('albumsonger',AA) if 'by albumsonger' in query else query)) == (not scoped)
        assert {r[0] for r in lm.results} == ({2} if scoped and 'group by' in query else set() if scoped else
                                             {1,3,4,5,6} if 'group by' in query else {6}),lm.results
# The stock Songs title sorter uses the separate AndSort helper.
lm.word(payload_syms['library_music'],1)
lm.call(address=syms['sort_first_alphabet'],args=(0,0,0,0),gap=0)
assert [r[0] for r in lm.results]==[2] and 'where '+ 'fileurl' in lm.sql
passed()
# Podcast paths are case insensitive and bounded by the top-level folder. Shared tags must use
# the music row for artwork, and untagged episodes must not create Unknown Artist/Album rows.
lm.db.executemany('insert into songtable(id,album,songer,albumsonger,fileurl) values(?,?,?,?,?)',[
    (10,'Shared','Shared','Shared','/mnt/mmc/pOdCaStS/Show/episode.mp3'),
    (11,'','','','/mnt/mmc/PODCASTS/untagged.mp3'),
    (12,'Music','Singer','Singer','/mnt/mmc/Podcasts Extra/song.mp3'),
    (13,'Nested','Singer','Singer','/mnt/mmc/Music/Podcasts/song.mp3'),
])
for scoped in (1,0):
    lm.word(payload_syms['library_music'],scoped)
    for column in ('album','songer','albumsonger'):
        query=f'select id,{column},fileurl from songtable group by {column} COLLATE NOCASE'
        lm.call(address=HOOKS['toolsQueryDbTable'][0],args=(lm.string('/mnt/data/database.db'),lm.string(query),123,1),gap=0)
        if scoped:
            assert {r[0] for r in lm.results} == ({2,12,13} if column=='album' else {2,12}),lm.results
        else:
            assert any(r[0]==5 for r in lm.results) and any(not r[1] for r in lm.results)
# Genre/composer lists, their albums and song detail queries use the same pre-group scope.
for column in ('genre','composer'):
    lm.db.execute(f'alter table songtable add column {column}')
    lm.db.execute(f"update songtable set {column}=case when id in (6,11) then '' else album end")
    for query,want in ((f'select id,{column},fileurl from songtable group by {column} COLLATE NOCASE',{2,12,13}),
                       (f"select id,album,fileurl from songtable where {column}='Shared' group by album COLLATE NOCASE",{2}),
                       (f"select id,fileurl from songtable where {column}='Shared' and album='Shared'",{2}),
                       (f"select id,fileurl from songtable where ifnull({column},'')=''",set())):
        lm.word(payload_syms['library_music'],1)
        lm.call(address=HOOKS['toolsQueryDbTable'][0],args=(lm.string('/mnt/data/database.db'),lm.string(query),123,1),gap=0)
        assert {r[0] for r in lm.results}==want,(query,lm.results)
# Direct song/history/Hi-Res loads retain only the music rows, in the requested order.
for order in ('id','id desc'):
    query=f'select id,fileurl from songtable order by {order}'
    lm.call(address=HOOKS['toolsQueryDbTable'][0],args=(lm.string('/mnt/data/database.db'),lm.string(query),123,1),gap=0)
    assert [r[0] for r in lm.results]==sorted([2,12,13],reverse=order.endswith('desc'))
for column in ('genre','composer'): lm.db.execute(f'alter table songtable drop column {column}')
lm.db.execute('delete from songtable where id >= 10')
# Music staging applies the scope for stock queries and restores either caller state.
for scoped in (0,1):
    ms=MusicStageMachine(); ms.word(payload_syms['library_music'],scoped)
    rows=ms.call(address=payload_syms['staged_music'],args=(syms['getMusicByAlbum'],ms.string('Album'),ms.alloc(4),0),gap=0)
    assert ms.get(payload_syms['library_music'])==scoped and ms.query[:2]==('getMusicByAlbum','Album')
for loader,args in (('all_songs',(1,)),('songs_unsorted',(1,))):
    for scoped in (0,1):
        for result in (-1,0,2):
            ms=MusicLoadMachine(); ms.result=result; ms.word(payload_syms['library_music'],scoped)
            assert ms.call(address=payload_syms[loader],args=args,gap=0)==result
            assert ms.get(payload_syms['library_music'])==scoped
passed()
# Album Artist: an album without the tag lists under its artist (stock's albumsonger queries), a
# tagged one under its album artist; Coverflow's own grouping keeps the tag as it is.
lm.db.executemany('insert into songtable(id,album,songer,albumsonger,fileurl) values(?,?,?,?,?)',[(7,'Disintegration','The Cure','','/mnt/mmc/Music/D/CD1/1.flac'),
                  (8,'Wish','The Cure','The Cure','/mnt/mmc/Music/W/1.flac'),(9,'Guest','The Cure','Other','/mnt/mmc/Music/G/1.flac')])
lm.word(payload_syms['library_music'],0)
for query,want in (("select id,album,songer,fileurl,albumsonger from songtable where albumsonger like 'the cure' group by album COLLATE NOCASE",{7,8}),
                   ("select * from songtable where album like 'Disintegration' and albumsonger like 'The Cure'",{7}),
                   ('select * from songtable where albumsonger=""',{6}),
                   ("select id,album,songer,fileurl,albumsonger from songtable group by album COLLATE NOCASE,ifnull(albumsonger,'') COLLATE NOCASE,case ifnull(albumsonger,'') when '' then rtrim(fileurl,replace(fileurl,'/','')) end having album like 'Disintegration'",{7})):
    lm.call(address=HOOKS['toolsQueryDbTable'][0],args=(lm.string('/mnt/data/database.db'),lm.string(query),123,1),gap=0)
    assert {r[0] for r in lm.results}==want and (lm.sql==query)==('ifnull(albumsonger' in query),(query,lm.sql,lm.results)
lm.call(address=HOOKS['toolsQueryDbTable'][0],args=(lm.string('/mnt/data/database.db'),lm.string('select id,albumsonger from songtable group by albumsonger COLLATE NOCASE'),123,1),gap=0)
assert sorted(r[1] for r in lm.results)==['','Author','Host','Other','Shared','The Cure','Writer'],lm.results
# An artist's albums tab: getAlbumByAlbumArtist runs its two queries through toolsQueryContentDbTable,
# rewritten and scoped the same way: Unknown Artist's albums are its songs' (neither tag).
for scoped,artist,want in ((0,'The Cure',{7,8}),(0,'',{6}),(1,'The Cure',{7,8}),(1,'',set())):
    lm.word(payload_syms['library_music'],scoped)
    try: lm.call(address=syms['getAlbumByAlbumArtist'],args=(lm.string(artist),),gap=0)
    except QueryDone: pass
    assert lm.content[1:]==(artist,1) and AA in lm.sql and {r[0] for r in lm.results}==want,(artist,lm.sql,lm.results)
lm.word(payload_syms['library_music'],1); lm.sql=None
assert lm.call(address=HOOKS['toolsQueryDbTable'][0],args=(lm.string('/mnt/data/database.db'),lm.string('select * from songtable'+' '*2048),123,1),gap=0)==-1
assert lm.sql is None
# Discovery is filtered before grouping, even when its tags collide with a main-library album.
# The unscoped path retains every row for explicit folder/playlist use; moving a keeper back
# into Music makes it visible on the next query, without deleting or retagging a database row.
lm.scope_tree={'/mnt/mmc':[('Discovery',4)],'/mnt/mmc/Discovery':[]}
lm.scope_markers={'/mnt/mmc/Discovery/database.ignore'}
lm.scope_scan()
lm.db.execute('delete from songtable')
for i,path in enumerate(discovery_paths):
    lm.db.execute('insert into songtable(id,album,songer,albumsonger,fileurl) values(?,?,?,?,?)',
                  (i,'Shared' if i in (0,5) else f'Album {i}','Artist','Artist',path))
queries=['select id,fileurl from songtable order by id',
         'select id,album,fileurl from songtable group by album COLLATE NOCASE',
         "select id,fileurl from songtable where songer='Artist' order by id"]
for scoped in (1,0,1):
    lm.word(payload_syms['library_music'],scoped)
    for query in queries:
        lm.call(address=HOOKS['toolsQueryDbTable'][0],args=(lm.string('/mnt/data/database.db'),lm.string(query),123,1),gap=0)
        ids={r[0] for r in lm.results}
        assert ids==({2,3,4,5} if scoped else {0,1,2,3,4} if 'group by' in query else set(range(6))),lm.results
lm.db.execute("update songtable set fileurl='/mnt/mmc/Music/new-keeper.flac' where id=1")
lm.call(address=HOOKS['toolsQueryDbTable'][0],args=(lm.string('/mnt/data/database.db'),lm.string(queries[0]),123,1),gap=0)
assert {r[0] for r in lm.results}=={1,2,3,4,5}
assert lm.db.execute('select count(*) from songtable').fetchone()[0]==6
lm.db.close(); passed()
# The compiled marker walker and SQL wrapper share nearest-marker rules; filenames are literal
# prefixes (quotes, SQL wildcard characters and UTF-8), and scoped Coverflow SQL expands even
# outside a normal-library call. A library update refreshes both SQL and stored-list snapshots.
qm=LibraryQueryMachine()
qm.db.execute('delete from songtable')
marker_paths=['Music/a.flac','Singles/a.flac','Singles/Keep/a.flac','Singles Extra/a.flac',
              'Needledrop/a.flac',"Odd ' %_/a.flac",'日本語/a.flac','Discovery/a.flac']
qm.db.executemany('insert into songtable(id,album,songer,albumsonger,fileurl) values(?,?,?,?,?)',
    [(i,'Shared' if i in (0,1) else str(i),'Artist','Artist','/mnt/mmc/'+p) for i,p in enumerate(marker_paths)])
qm.scope_tree={'/mnt/mmc':[('Singles',4),('Needledrop',4),("Odd ' %_",4),('日本語',4)],
    '/mnt/mmc/Singles':[('Keep',4)],'/mnt/mmc/Singles/Keep':[],
    '/mnt/mmc/Needledrop':[],"/mnt/mmc/Odd ' %_":[],'/mnt/mmc/日本語':[]}
qm.scope_markers={p+'/database.ignore' for p in ('/mnt/mmc/Singles','/mnt/mmc/Needledrop',"/mnt/mmc/Odd ' %_",'/mnt/mmc/日本語')}
qm.scope_markers.add('/mnt/mmc/Singles/Keep/database.unignore'); qm.scope_scan()
assert sorted(qm.scope_files[SCOPE_RULES].decode().splitlines())==["0/mnt/mmc/Needledrop","0/mnt/mmc/Odd ' %_",
    '0/mnt/mmc/Singles','0/mnt/mmc/日本語','1/mnt/mmc/Singles/Keep'] and SCOPE_RULES+'.tmp' not in qm.scope_files
def marker_query(sql,scoped=1):
    qm.word(payload_syms['library_music'],scoped)
    qm.call(address=HOOKS['toolsQueryDbTable'][0],args=(qm.string('/mnt/data/database.db'),qm.string(sql),123,1),gap=0)
    return {r[0] for r in qm.results}
assert marker_query('select id,fileurl from songtable order by id')=={0,2,3,7}
assert marker_query('select id,fileurl from songtable order by id',0)==set(range(8))
assert marker_query('select id,fileurl from songtable where /*q2-library-scope*/1 order by id',0)=={0,2,3,7}
assert marker_query('select id,album from songtable group by album')=={0,2,3,7}
qm.scope_markers.remove('/mnt/mmc/Singles/database.ignore')
assert marker_query('select id,fileurl from songtable')=={0,2,3,7}
qm.scope_scan()
assert marker_query('select id,fileurl from songtable')=={0,1,2,3,7}
assert qm.db.execute('select count(*) from songtable').fetchone()[0]==8
qm.db.close(); passed()
for cls in (0xf00a,0xf008,0xf007,0xff20):
    q=ClassMachine(rows=3)
    q.scope_tree={'/mnt/mmc':[('Singles',4)],'/mnt/mmc/Singles':[('Keep',4)],'/mnt/mmc/Singles/Keep':[]}
    q.scope_markers={'/mnt/mmc/Singles/database.ignore','/mnt/mmc/Singles/Keep/database.unignore'}; q.scope_scan()
    for i,path in enumerate(('Singles/a.flac','Singles/Keep/a.flac','Music/a.flac')):
        q.word(q.row(i)+O['REC_PATH'],q.string('/mnt/mmc/'+path))
        q.word(q.row(i)+O['REC_TITLE'],q.string('Tagged'))
    q.call(address=HOOKS['load_localclass_list'][0],args=(cls,0,0,0),gap=0)
    assert q.names(q.get(syms['p_deque_showlist']))==(['Row 0','Row 1','Row 2'] if cls==0xff20 else ['Row 1','Row 2'])
    passed()
# Their stock art cache names (/mnt/mmc/.sldp/<md5>0.jpg): a shared name adds the album artist,
# a name alone stays; the album page's big cover follows its row's cover task name.
for e in m.items(m.get(syms['p_deque_showlist']))[:2]: m.word(e+O['REC_ALBUM_ARTIST'],m.get(e+O['REC_NAME']))
art=payload_syms; buf=m.alloc(0x100)
keys=['Album\x1fBaroness','Album\x1fSTP','Other']
for i,want in enumerate(keys):
    m.call(address=art['ringnav_art_name'],args=(buf,0x100,i,0),gap=0); assert m.text(buf)==want
covers=[m.alloc(12) for _ in keys]
for c,k in zip(covers,keys): m.word(c+4,m.string(k))
m.word(syms['pdeq_albumcoverlist'],m.deque(covers))
for row,want in ((1,'Album\x1fSTP'),(2,'Album'),(9,'Album')):
    m.word(O['ALBUMINFO_ROW'],row); m.call(address=art['ringnav_art_header'],args=(buf,0x100,m.string('%s'),m.string('Album')),gap=0)
    assert m.text(buf)==want, row
passed()
# An artist's albums tab has one row of a shared name: it takes its album's key in the split
# order, by folder, else by album artist; a name alone, and the songs tab, stay stock's.
for path,artist,want in (('/p/x','Artist','Album\x1fBaroness'),('/z/x','STP','Album\x1fSTP'),('/z/x','Artist','Album')):
    m=ArtistMachine(page='localclass_page',cls=0xff01,rows=2); m.word(m.row(1)+O['REC_ALBUM'],m.string('Other'))
    m.word(m.row(0)+O['REC_PATH'],m.string(path)); m.word(m.row(0)+O['REC_ARTIST'],m.string(artist))
    m.split=[m.song('Baroness'),m.song('STP')]; m.word(m.split[1]+O['REC_PATH'],m.string('/q/STP'))
    for e in m.split: m.word(e+O['REC_ALBUM_ARTIST'],m.get(e+O['REC_NAME']))
    assert m.call(address=HOOKS['load_localartist_list'][0],args=(1,0,0,0),gap=0)==2
    # Run the stock Album-tab and page-return call sites, not just the key helper: 9.8
    # left these unhooked, so the worker wrote the old cache name the renderer never read.
    m.mock('pthread_mutex_lock@GLIBC_2.0','pthread_mutex_unlock@GLIBC_2.0')
    m.cover_flags=0x101  # an old job completes between stock init and key renaming
    for site in (0x4aeb70,0x4b07f0,0x4b12ac):
        m.u.reg_write(UC_MIPS_REG_SP,0x7000f000)
        m.u.reg_write(UC_MIPS_REG_V0,syms['p_deque_showlist'])
        m.u.reg_write(UC_MIPS_REG_T9,syms['albumcoverinfo_init'])
        m.u.emu_start(site,site+8,count=m.budget)
        assert m.u.reg_read(UC_MIPS_REG_PC)==site+8
        covers=m.items(m.get(syms['pdeq_albumcoverlist']))
        assert [m.text(m.get(c+4)) for c in covers]==[want,'Other'], hex(site)
        assert [m.get(c)&0xffff for c in covers]==[0 if want!='Album' else 0x101,0x101]
        assert [m.text(m.get(c+8)) for c in covers]==[path,'/p/Row 1']
    for i,k in enumerate((want,'Other')):
        m.u.reg_write(UC_MIPS_REG_GP,0xa3aae0)
        m.u.reg_write(UC_MIPS_REG_S1,buf); m.u.reg_write(UC_MIPS_REG_S2,i)
        m.u.reg_write(UC_MIPS_REG_V0,m.row(i)); m.u.reg_write(UC_MIPS_REG_A1,0x100)
        m.u.emu_start(0x4adb3c,0x4adb54,count=m.budget)
        assert m.u.reg_read(UC_MIPS_REG_PC)==0x4adb54
        assert m.text(buf)==k, (path,artist,i,m.text(buf))
    m.call(address=HOOKS['load_localartist_list'][0],args=(0,0,0,0),gap=0)
    m.call(address=art['ringnav_artist_art_name'],args=(buf,0x100,0,m.string('Album')),gap=0); assert m.text(buf)=='Album'
passed()
# Artist albums: Coverflow (Display settings): the albums tab's split albums go to Coverflow once the artist page is
# up, once per page, so coming back from it shows the grid; Grid, the songs tab or another page leave it stock. Until
# then the artist page is unseen (opacity 0) and has no slide, so the Artists list cuts straight to the covers; once
# they are up it is shown under them with its slide back.
for on,tab,page,want in ((1,1,'artistinfo_page',[1]),(2,1,'artistinfo_page',[1]),(0,1,'artistinfo_page',[]),(1,0,'artistinfo_page',[]),(1,1,'localclass_page',[])):
    m=ArtistCoverflow(page='localclass_page',cls=0xff01,rows=2); m.handed=[]
    m.word(m.row(1)+O['REC_ALBUM'],m.string('Other album'))
    m.config['ARTISTCF']=str(on)
    m.split=[m.song('Baroness'),m.song('STP')]
    for r in m.split: m.word(r+O['REC_ALBUM_ARTIST'],m.get(r+O['REC_NAME']))
    m.found=[m.split[0]]; m.artist_page(page)
    m.call(address=HOOKS['load_localartist_list'][0],args=(tab,0,0,0),gap=0)
    assert m.veiled()==bool(want); m.advance(0)
    assert m.handed==want and m.shown(),(on,tab,page,m.handed)
    if want:  # back from Coverflow, the tab loads again on the same page: the grid stays, seen
        m.call(address=HOOKS['load_localartist_list'][0],args=(tab,0,0,0),gap=0); assert m.shown(); m.advance(0); assert len(m.handed)==1
        # The page gone, another at the same address gets Coverflow again.
        f,ctx=m.handler(m.top,O['EVT_DESTROY']); m.call(address=f,args=(ctx,m.event,0,0),gap=0)
        m.call(address=HOOKS['load_localartist_list'][0],args=(tab,0,0,0),gap=0); m.advance(0); assert len(m.handed)==2
    passed()
import scenarios.artist_albums
# A sliding page's first paint is its snapshot, so a recalled row is revealed at once, not by a glide.
m,w,es=walk(10,5,name='allmusic_page'); w2,es2=m.page_list(10,extent=1000,name='allmusic_page'); m.nodes[m.top]['anim_hint']=HINT
assert m.paint(w2)==0 and m.selected(w2)==5 and m.get(w2+O['SCROLL_Y'])==204
assert [c[0] for c in m.moved()]==['scroll_view_set_offset']; passed()

# Home is an ordinary list: the wheel walks the seven rows one by one, bumps at both ends and
# wraps after a pause, Return selects Now Playing, the bar spans the list's width and centre
# clicks the image.
m=Machine(); view,imgs=home_list(m); click_target(m,imgs[2])
m.paint(view)
assert m.selected(view)==0
for i in range(1,7): assert m.call()==11 and m.selected(view)==i and m.get(view+O['SCROLL_Y'])==0
m.paint(view); assert m.rounded[0]['rect']==(25,6*SET0.home_row+SET0.home_row//2-3,6,6)
assert m.call(gap=50)==11 and m.selected(view)==6   # bumped
assert m.call(gap=O['EDGE_PAUSE_MS'])==11 and m.selected(view)==0
assert m.call(O['KEY_PREV'],gap=50)==11 and m.selected(view)==0   # bumped
assert m.call(O['KEY_PREV'],gap=O['EDGE_PAUSE_MS'])==11 and m.selected(view)==6
for i in range(5,2,-1): assert m.call(O['KEY_PREV'])==11 and m.selected(view)==i
assert m.call(O['KEY_RETURN'])==11 and m.selected(view)==0 and not destinations(m)
for i in (1,2): assert m.call(gap=1000)==11 and m.selected(view)==i
assert not m.slides and m.confirm()==11 and m.dispatched()[0][1]==imgs[2]; passed()

# Boot: if Home's first paint comes before the screen is usable, no row is chosen or drawn. The
# status bar's next paint repaints the list, once, and Now Playing gets the bar.
m=Machine(); view,imgs=home_list(m); bar=m.node('window','system_bar'); m.word(syms['system_bar'],bar); m.word(bar+O['W_PARENT'],m.wm)
paint_bar=lambda: m.call(address=HOOKS['widget_on_paint_background'][0],args=(bar,m.canvas,0,0))
m.byte(syms['g_backlight_status'],0); m.paint(view); assert m.selected(view)==-1 and not m.drawn()
paint_bar(); assert ('widget_invalidate_force',view) not in [c[:2] for c in m.calls]
m.touch(); m.byte(syms['g_backlight_status'],1)
paint_bar(); assert ('widget_invalidate_force',view) in [c[:2] for c in m.calls]
m.paint(view); assert m.selected(view)==0 and m.rounded[0]['rect']==(25,SET0.home_row//2-3,6,6)
paint_bar(); assert ('widget_invalidate_force',view) not in [c[:2] for c in m.calls]; passed()

# Chevrons: the stock list_into, where stock rows put img_into, on each visible row of a
# drill window (contexts.inc), clipped to the surface; Home's only on its selection bar.
# Stock draws its own on folder, category, album-list and Local Music rows, so those windows,
# song lists and grids get none from here.
def loaded(m): return [m.text(c[2]) for c in m.calls if c[0]=='widget_load_image']
m=Machine(); view,imgs=home_list(m); click_target(m,imgs[2]); m.clip=(0,0,375,320)
m.paint(view)
half=O['CHEVRON_W']-25  # centre of the 50px image, as stock img_into
bar=lambda: []
assert m.rounded[0]['rect']==(25,SET0.home_row//2-3,6,6) and m.icons==bar()
assert loaded(m)==[] and m.clip==(0,0,375,320); passed()
m.call(); m.paint(view); assert m.selected(view)==1 and m.rounded[0]['rect'][1]>0 and m.icons==bar(); passed()  # follows the bar
# Drawn in touch mode too, with Home's bar, which touch never hides; none while stock
# multi-select hides its own.
m.touch(); m.paint(view); assert m.icons==bar() and m.selected(view)==1; passed()
m.byte(syms['g_navbar_status'],1); m.paint(view); assert not m.icons and not loaded(m); passed()
# Playlists: every row follows the scroll, clipped to the viewport; the half-width
# Import/Export tiles get none.
m=Machine(); w,es=m.page_list(10,height=96,extent=480,name='playlist_page'); window(m,'playlist_page',w)
tile=m.entry(w,0); m.word(tile+O['W_W'],100); m.nodes[w]['children'].insert(0,tile)
for top in (0,24):
    m.word(w+O['SCROLL_Y'],top); m.paint(w)
    assert m.icons==[(240-half,48*i+24-top,(0,0,240,96)) for i in range(10)]; passed()
# Leaf lists, grids and windows whose rows stock already marks draw none.
for name in ('allmusic_page','albuminfo_page','artistinfo_page','album_page','folder_page',
             'localclass_page','localmusic_page','sysset_page'):
    m=Machine(); w,_=m.page_list(5,extent=240,name=name); window(m,name,w); m.paint(w)
    assert not m.icons and not loaded(m), name; passed()

# The status bar as built (ui/system_bar.bin), laid out by the stock row layouter
# (children_layouter_default, 0x63bda8) with every icon shown: the icons, 16px high and drawn
# centred in their 30px cells, and the title clear the glass's rounded top corners.
m=Machine(); m.mock('strtol@GLIBC_2.0','strstr@GLIBC_2.0'); m.mock('tk_calloc','tk_free',prefix='alloc:')
bar=asset_tree(m,STATUS_BAR); m.word(bar+O['W_W'],375)
views=[named(m,bar,n) for n in ('view_left','view_right')]
for v in views:
    layout=m.call(address=syms['children_layouter_default_create'],args=(0,0,0,0),gap=0)
    for param in re.fullmatch(r'default\((.*)\)',m.nodes[v]['asset']['children_layout'])[1].split(','):
        assert m.call(address=syms['children_layouter_set_param_str'],args=(layout,*map(m.string,param.split('=')),0),gap=0)==0
    m.word(v+O['W_CHILDREN_LAYOUT'],layout)
def laid_out():
    for v in views: native_row_layout(m,v)
    return [(signed(m.get(v+O['W_X']))+signed(m.get(c+O['W_X'])),m.get(c+O['W_W']),m.get(c+O['W_H'])) for v in views
            for c in m.nodes[v]['children'] if m.nodes[c]['visible']]
cells=laid_out()
inset=corner_inset((30-16)//2)
assert all(h==30 and inset<=x and x+w<=375-inset for x,w,h in cells), (inset,cells)
assert not any(m.get(c+O['W_Y']) for v in views for c in m.nodes[v]['children'] if m.nodes[c]['visible'])  # at y 0, which a look's rows (bar.icons) count from
title=named(m,bar,'label_clock'); x,w=m.get(title+O['W_X']),m.get(title+O['W_W'])
left,right=(cells[len(m.nodes[views[0]]['children'])-1],cells[len(m.nodes[views[0]]['children'])])
assert left[0]+left[1]<=x and x+w<=right[0] and x+w/2==375/2, (left,right,x,w); passed()
# The battery (bar_sync shows view_battery, the percentage and the icon): the layout skips the
# hidden two, the battery ends at the icons' margin, and with the plain Bluetooth glyph and Wi-Fi
# the group's ink stays CLOCK_GAP clear of the widest clock.
batt=[named(m,bar,n) for n in ('img_battery','label_battery','view_battery')]
for mode,want in ((2,O['BATT_BODY_W']+O['BATT_NUB_W']+O['BATT_GAP']+O['BATT_PCT_W']),):
    for i,b in enumerate(batt): m.nodes[b]['visible']=int(i==mode)
    cells=laid_out(); bt=cells[len(m.nodes[views[0]]['children'])]
    assert cells[-1][0]+cells[-1][1]==375-STATUS_MARGIN and cells[-1][1]==want, (mode,cells)
    ink=bt[0]+bt[1]-O['BT_REACH']
    assert ink>=375/2+CLOCK_TEXT/2+CLOCK_GAP and 375-STATUS_MARGIN-ink<=O['BATT_ROOM'], (mode,cells)
passed()

# The live bar with the actual parent row layouter.
m.word(bar+O['W_PARENT'],m.wm); m.word(syms['system_bar'],bar)
m.nodes[named(m,bar,'img_bt')]['visible']=0
m.nodes[named(m,bar,'img_wifi')]['visible']=0
m.nodes[named(m,bar,'label_battery')]['text']='50%'
def paint_live_bar():
    m.call(address=HOOKS['widget_on_paint_background'][0],args=(bar,m.canvas,0,0),gap=0)
paint_live_bar()
idle=named(m,bar,'label_idle'); state=named(m,bar,'img_state'); eq=named(m,bar,'label_eq')
assert m.get(eq+O['W_W'])==28
assert all(m.nodes[eq]['asset'][f'style:{s}:font_size']=='16' for s in ('normal','disable','focused'))
clock_box=tuple(m.get(title+O[k]) for k in ('W_X','W_Y','W_W','W_H'))
# bar_sync shows the play state (here local's, mclGetPlayStatus: 2 playing, 3 paused) itself.
m.handlers.pop(syms['mclGetPlayStatus'],None)
m.advance(0); shown=(m.nodes[state]['visible'],m.nodes[state].get('image'))
for status,equalizer,icon in ((0,0,''),(2,0,'bar_play'),(3,0,'bar_pause'),(3,0,'bar_pause'),(0,1,''),(2,1,'bar_play'),(0,0,'')):
    m.word(0xa50084,status); m.nodes[eq]['visible']=equalizer
    paint_live_bar(); playing=int(bool(icon))
    # #116: a change made mid-paint repaints the whole bar once, after the frame.
    m.advance(0)
    now=(playing,m.nodes[state].get('image'))
    changed=shown[0]!=playing or (playing and shown[1]!=now[1])
    assert (('widget_invalidate_force',bar) in [c[:2] for c in m.calls])==changed, (status,icon)
    shown=now
    assert m.nodes[state]['visible']==playing and (not playing or m.nodes[state]['image']==icon)
    assert m.nodes[idle]['visible']==int(not playing and not equalizer)
    assert tuple(m.get(title+O[k]) for k in ('W_X','W_Y','W_W','W_H'))==clock_box
passed()
# Stock's 1 s tick (systembar_showface) hides img_state while its own player is stopped; the hook
# shows the payload's state again before any paint.
m.handlers[payload_syms['stock_showface_trampoline']]='stock_showface'
m.word(0xa50084,2); m.nodes[eq]['visible']=1; m.nodes[state]['visible']=0
assert m.call(address=HOOKS['systembar_showface'][0],args=(bar,0,0,0),gap=0)==0
assert ('stock_showface',bar) in [c[:2] for c in m.calls] and m.nodes[state]['visible']==1 and m.nodes[state]['image']=='bar_play'
passed()

# Fast-scroll letter (iPod): once the wheel ramp moves more than one row per detent on a long list,
# the selected row's first character (a-z upper-cased, leading spaces skipped) is drawn centred over
# the list on a translucent dark rounded square, LETTER_MS after the last detent a timer repaints it
# away, and every canvas text/fill/clip state it touched is restored. Stock draws none.
box=(120-O['LETTER_BOX']//2,48-O['LETTER_BOX']//2,O['LETTER_BOX'],O['LETTER_BOX'])
for virtual in (False,True):
    m,w,rs,es=letter_machine(virtual); before=canvas_state(m)
    slow=3  # one-row ticks 100ms apart before the ramp's second row
    for _ in range(slow): assert m.call(gap=100)==11; m.paint(w,gap=0); assert not m.letters   # step 1
    assert m.call(gap=100)==11 and m.selected(w)==slow+2; m.paint(w,gap=0)     # step 2
    assert m.letters==[dict(text='R',rect=box,color=0xffffffff,font=('default',O['LETTER_PX']),align=(1,1),
                            clip=(0,0,240,96))]
    fills=[r for r in m.rounded if r['kind']=='fill' and r['rect']==box]  # not the selection card
    assert fills==[dict(kind='fill',rect=box,bg=0,color=O['LETTER_ALPHA']<<24|O['FILL_RGB'],
                        radius=O['LETTER_RADIUS'],width=None,clip=(0,0,240,96))]
    assert canvas_state(m)==before; passed()
    # A library list shows the letter its row sorts under: a leading article is skipped (ringnav_sort_key).
    for text,glyph in (('zeta','Z'),('  apple','A'),('Émile','Émile'[0]),('東京','東'),('9 lives','9'),('The Cure','C'),
                       ('Them Crooked Vultures','T'),('a Tribe','T'),('An Émile','Émile'[0]),('Anthrax','A'),('The','T')):
        m.nodes[selected_entry(m,w,rs,es)]['text']=text; m.paint(w,gap=0)
        assert [l['text'] for l in m.letters]==[glyph],text; passed()
    m.nodes[selected_entry(m,w,rs,es)]['text']='   '; m.paint(w,gap=0)
    assert not m.letters and canvas_state(m)==before; passed()
    m.nodes[selected_entry(m,w,rs,es)]['text']='row'
    # A further fast detent re-arms; the letter clears LETTER_MS after the last one.
    assert m.call(gap=100)==11; m.advance(O['LETTER_MS']-1); m.paint(w,gap=0); assert m.letters
    m.advance(1); assert any(c[:2]==('widget_invalidate_force',w) for c in m.calls)
    m.paint(w,gap=0); assert not m.letters and canvas_state(m)==before; passed()
import scenarios.labels_edit
# Native delivery is consumed too; closing during a press consumes its remaining release.
m=PlaylistEditMachine(); m.open_editor(); key=O['KEY_FWD_BTN']
assert m.call(key,address=HOOKS['widget_dispatch'][0],args=(m.view,m.event,0,0),event_type=O['EVT_KEY_LONG'],gap=0)==11
assert m.call(key,address=HOOKS['on_wm_keydown_before_fun'][0],event_type=O['EVT_KEY_DOWN_BEFORE'],gap=0)==11
m.close(); assert m.call(key,gap=0)==11
assert m.call(address=payload_syms['ple_key'],args=(key,3,0,0),gap=0)==0
assert not m.playback(); passed()
# Reopen an on-disk database, independently of the editor's record cache.
import tempfile
with tempfile.TemporaryDirectory() as directory:
    path=str(pathlib.Path(directory)/'database.db'); disk=sqlite3.connect(path)
    m.db.backup(disk); disk.close(); disk=sqlite3.connect(path)
    assert [r[0] for r in disk.execute('select filename from playlist where cd_num=0 and id>100 order by id')]==['B','A','C']
    disk.close()
passed()
# A success/error toast covering the editor also consumes media keys, without moving songs.
m=PlaylistEditMachine(); m.open_editor(); page=m.top; m.top=m.node('dialog','msginfo_dialog')
m.move(); assert m.order()==list('ABC') and not m.playback()
m.top=page; m.move(); assert m.order()==['B','A','C']; passed()
# A subsequent stock playback load takes the saved order; editing itself left the queue alone.
m=PlaylistEditMachine(); assert m.mutate()==1; m.open_editor()
assert m.names()==m.before_queue
songs=m.get(payload_syms['ple']+8); loads=m.get(payload_syms['playback_loads'])
m.call(address=syms['mclLoadPlayList'],args=(songs,0,0xff13,0),gap=0)
assert m.names()==['B','A','C'] and m.get(payload_syms['playback_loads'])==loads+1; passed()  # any load counts
# Explicit stock loading order also reaches export and later playback loads through the shared query hook.
m=LibraryQueryMachine(); m.db.execute('create table playlist(id,cd_num)')
m.db.executemany('insert into playlist values(?,?)',[(103,0),(101,0),(102,0),(100,0),(104,1)])
m.call(address=HOOKS['toolsQueryDbTable'][0],args=(m.string('/mnt/data/database.db'),m.string('select * from playlist where id > 100 and cd_num=0'),123,1),gap=0)
assert m.sql.endswith('order by id asc') and m.results==[(101,0),(102,0),(103,0)]; passed()

# Home: the art itself follows the playing track, when Home or the status bar paints, in
# the right panel beside the Split list: the Coverflow thumbnail until the player has parsed this
# track, then the player's cover. Nothing loads or draws for Now Playing.
m=CoverflowMachine(); m.open(); m.top=m.home
bar=m.node('window','system_bar'); m.word(syms['system_bar'],bar)
for w in (bar,m.home): m.word(w+O['W_PARENT'],m.wm)
SPLIT=O['HOME_SPLIT_W']; PW=375-SPLIT
def art_image(w):  # no time passes, so the cover's pan (DRIFT_*) holds its phase until advanced
    m.call(address=HOOKS['widget_on_paint_background'][0],args=(w,m.canvas,0,0),gap=0)
    return m.nodes[m.art].get('image')
m.byte(syms['g_playcover_type'],1)
assert art_image(m.home).startswith('file:///mnt/mmc/.coverflow/') and m.get(m.list+O['W_W'])==SPLIT
m.u.mem_write(syms['g_lastcover_url'],b'/p/A\0'); assert art_image(bar)=='file:///tmp/coverpic.jpg'
m.nodes[m.art]['image']='unchanged'; assert art_image(m.home)=='unchanged'  # same track and cover
np=m.node('window','playing_page'); m.word(np+O['W_PARENT'],m.wm); m.top=np
m.u.mem_write(syms['g_lastcover_url'],b'/p/B\0'); art_image(np); art_image(bar)
assert not [c for c in m.calls if c[0] in ('widget_load_image','canvas_draw_image')]; m.top=m.home
m.u.mem_write(syms['g_lastcover_url'],b'/p/A\0')
m.byte(syms['g_playcover_type'],3); assert art_image(m.home).startswith('file:///mnt/mmc/.coverflow/'); passed()
# A cover with no pixels to pan (here none decode; on the device a 16-bit decode or one too long
# for DRIFT_TEXELS) stays still: sized to its proportions, just covering the panel (native fill
# then draws it whole), centred, and clipped to the panel from the background hook to the
# border hook, so it crops evenly and never stretches.
assert m.nodes[m.art].get('sensitive')==0
def geometry(): return [signed(m.get(m.art+O[k])) for k in ('W_X','W_Y','W_W','W_H')]
def cover(w,h):
    m.image_size=(w,h)
    m.u.mem_write(syms['g_lastcover_url'],b'/p/other\0'); art_image(m.home)
    m.u.mem_write(syms['g_lastcover_url'],b'/p/A\0'); art_image(m.home)
    return geometry()
def fit(w=290,h=290): return [SPLIT+int((PW-w)/2),int((290-h)/2),w,h]
for (w,h),want in (((300,300),fit()),((2*PW,580),fit(PW)),((600,400),fit(435)),((100,400),fit(PW,4*PW))):
    assert cover(w,h)==want,((w,h),geometry(),want)
passed()
m.clip=(0,0,375,320); m.word(m.canvas+O['CANVAS_X'],want[0]); m.word(m.canvas+O['CANVAS_Y'],30+want[1])
m.call(address=HOOKS['widget_on_paint_background'][0],args=(m.art,m.canvas,0,0),gap=0)
assert m.clip==(SPLIT,30,PW,290),m.clip
m.call(address=HOOKS['widget_on_paint_border'][0],args=(m.art,m.canvas,0,0),gap=0); assert m.clip==(0,0,375,320)
# The list paints only left of the panel; the placeholder (no size) fills the panel.
m.word(m.canvas+O['CANVAS_X'],0); m.word(m.canvas+O['CANVAS_Y'],30+HOME_TOP)
m.call(address=HOOKS['widget_on_paint_background'][0],args=(m.list,m.canvas,0,0),gap=0)
assert m.clip==(0,30+HOME_TOP,SPLIT,7*SET0.home_row),m.clip
m.call(address=HOOKS['widget_on_paint_border'][0],args=(m.list,m.canvas,0,0),gap=0); assert m.clip==(0,0,375,320)
m.image_size=None
m.u.mem_write(syms['g_lastcover_url'],b'/p/none\0')
art_image(m.home); assert m.nodes[m.art]['image']=='default_album_home' and geometry()==[SPLIT,0,PW,290]; passed()
# Neither a still cover nor the placeholder pans (the pan itself: after DepthMachine).
def drifts(): return [t for t in m.timers.values() if t[1]==payload_syms['home_drift']]
m.advance(O['DRIFT_TICK_MS']); art_image(m.home); assert not drifts()
assert cover(300,300)==fit(); art_image(m.home); m.advance(O['DRIFT_TICK_MS']); assert not drifts() and cover(300,300)==fit()
passed()

# Now Playing: stock init runs first, then "n of m", the album and "-remaining" (slider max less
# value, in seconds) fill in; later paints rewrite a label only when its source changed.
playing=HOOKS['playing_page_init'][0]
assert struct.unpack_from('<I',demo,fileoff(demo,playing))[0]==j(payload_syms['ringnav_playing'])
m=QueueMachine(queue=3,pos=1); m.handlers[playing+12]='stock_playing'
for i,r in enumerate(m.items(m.get(syms['mcl_pdeqplaylist']))): m.word(r+O['REC_ALBUM'],m.string(f'Album {i}'))
bar=m.node('window','system_bar'); m.word(syms['system_bar'],bar)
pos,album,remain=(m.node('label',n) for n in ('label_ipod_pos','label_ipod_album','label_ipod_remain'))
slider=m.node('slider','slider_play',max=225,value=100)
win=m.node('window','playing_page',[m.node('view','view_buttons',[pos]),album,slider,remain])
for w in (bar,win): m.word(w+O['W_PARENT'],m.wm)
m.top=win
def shown(): return [m.nodes[w].get('text') for w in (pos,album,remain)]
def written(): return [m.nodes[c[1]]['name'] for c in m.calls if c[0]=='widget_set_text_utf8']
def repaint(w=win): m.call(address=HOOKS['widget_on_paint_background'][0],args=(w,m.canvas,0,0)); return written()
assert m.call(address=playing,args=(win,7,0,0),gap=0)==0 and [c[:3] for c in m.calls if not c[0].startswith('deque_')][0]==('stock_playing',win,7)  # after queue_loaded's look
assert shown()==['2 of 3','Album 1','-2:05']; passed()
assert repaint()==[] and repaint(bar)==[]; passed()
m.nodes[slider]['value']=101; assert repaint()==['label_ipod_remain'] and shown()[2]=='-2:04'; passed()
m.word(O['MCL_POS'],2); assert repaint(bar)==['label_ipod_pos','label_ipod_album'] and shown()[:2]==['3 of 3','Album 2']; passed()
# A rebuilt queue can reuse the same string address with new text; the text itself is hashed.
m.u.mem_write(m.get(m.items(m.get(syms['mcl_pdeqplaylist']))[2]+O['REC_ALBUM']),b'Other\0')
assert 'label_ipod_album' in repaint() and shown()[1]=='Other'; passed()
# Issue #7: once the player has parsed the playing file (g_play_id3_info starts with its path)
# the label shows the album it parsed, which a next folder's untagged records lack.
id3=syms['g_play_id3_info']; m.u.mem_write(id3+O['ID3_ALBUM'],b'Parsed\0')
m.u.mem_write(id3,b'/p/other\0'); assert repaint()==[] and shown()[1]=='Other'
m.u.mem_write(id3,b'/p/C\0'); assert repaint()==['label_ipod_pos','label_ipod_album'] and shown()[1]=='Parsed'
m.u.mem_write(id3,b'\0'); assert repaint()==['label_ipod_pos','label_ipod_album'] and shown()[1]=='Other'; passed()
for mx,v,want in ((3725,0,'-1:02:05'),(3600,0,'-1:00:00'),(3599,0,'-59:59'),(90,90,'-0:00'),(90,95,'-0:00')):
    m.nodes[slider].update(max=mx,value=v); repaint(); assert shown()[2]==want,(mx,v)
passed()
queue=m.deqs[m.get(syms['mcl_pdeqplaylist'])][1]
del queue[1:]; m.word(O['MCL_POS'],0); repaint(); assert shown()[:2]==['1 of 1','Album 0']
queue.clear(); repaint(); assert shown()[:2]==['','']; passed()
# Another top window, or the page once destroyed, leaves the labels alone.
queue.append(m.copy('stSongInfo',m.song('X'))); m.top=m.node('window','home_page'); m.word(m.top+O['W_PARENT'],m.wm)
assert repaint(m.top)==[] and repaint(bar)==[]; m.top=win
f,ctx=m.handler(win,O['EVT_DESTROY']); m.call(address=f,args=(ctx,m.event,0,0),gap=0)
assert repaint()==[] and shown()[0]==''; passed()
# Now Playing's art follows the player's cover each lit pass (np_art_poll), whatever stock's
# one-shot flags did: the playing track's file once g_lastcover_url is its path, its cached
# bitmap dropped first, or stock's placeholder for a track with none; nothing for the same one
# again, one not yet this track's, or the screen off. The page's opening loads this track's itself,
# whatever stock's init showed (here, still the placeholder).
m=QueueMachine(queue=3,pos=1); m.handlers[playing+12]='stock_playing'; m.handlers[sleep_hook+12]='stock_sleep'
cover=m.node('image','img_cover',image='play_defaultcover'); win=m.node('window','playing_page',[cover])
m.word(win+O['W_PARENT'],m.wm); m.top=win
def cover_is(path,kind): m.u.mem_write(syms['g_lastcover_url'],path+b'\0'); m.byte(syms['g_playcover_type'],kind)
def art_pass():
    m.call(address=sleep_hook,args=(0x1234,0,0,0),gap=0)
    return [c[0] for c in m.calls if c[0] in ('image_manager_unload_bitmap_by_name','image_base_set_image')],m.nodes[cover].get('image')
reload=['image_manager_unload_bitmap_by_name','image_base_set_image']
cover_is(b'/p/B',1); m.call(address=playing,args=(win,7,0,0),gap=0)
assert [c[0] for c in m.calls if c[0] in reload]==reload and art_pass()==([],'file:///tmp/coverpic.jpg')
m.word(O['MCL_POS'],2); cover_is(b'/p/B',0); assert art_pass()==([],'file:///tmp/coverpic.jpg')
cover_is(b'/p/C',2); assert art_pass()==(reload,'file:///tmp/externpic.jpg') and art_pass()[0]==[]
m.word(O['MCL_POS'],1); cover_is(b'/p/B',1); assert art_pass()==(reload,'file:///tmp/coverpic.jpg')
m.word(O['MCL_POS'],2); cover_is(b'/p/C',3); assert art_pass()==(reload,'play_defaultcover')
cover_is(b'/p/C',4); m.byte(syms['g_backlight_status'],0); assert art_pass()[0]==[]
m.byte(syms['g_backlight_status'],1); assert art_pass()==(reload,'file:///tmp/externpic.jpg'); passed()

# The visualizer page: a paint while not settled (a window still over Now Playing, closing) looks
# again VIS_RETRY_MS later and repaints the page once settled; at rest (nothing heard for 1.5 s, not
# playing) the track's title and artist show at the bottom.
m=QueueMachine(queue=3,pos=1); m.handlers[playing+12]='stock_playing'
title,artist=m.node('hscroll_label','scrlabel_title',text='Charge'),m.node('hscroll_label','scrlabel_artist',text='Elbow')
vslide=m.node('slide_view','slide_view',value=0); m.word(vslide+O['W_H'],186); m.word(vslide+O['W_W'],375)
box=m.node('view','slide_view_view',[vslide]); m.word(box+O['W_Y'],40)
win=m.node('window','playing_page',[box,title,artist])
for w,parent in ((vslide,box),(box,win),(title,win),(artist,win),(win,m.wm)): m.word(w+O['W_PARENT'],parent)
m.top=win; m.call(address=playing,args=(win,7,0,0),gap=0); vis=m.nodes[vslide]['children'][-1]
def vis_paint(): m.letters=[]; [m.call(address=HOOKS['widget_on_paint_border'][0],args=(w,m.canvas,0,0),gap=0) for w in (vis,win)]; return [l['text'] for l in m.letters]
m.timers.clear(); m.top=m.node('window','saverscreen_page'); vis_paint(); assert len(m.timers)==1
m.advance(O['VIS_RETRY_MS']); assert len(m.timers)==1
m.top=win; m.advance(O['VIS_RETRY_MS']-1); assert ('widget_invalidate_force',vslide) not in [c[:2] for c in m.calls]
m.advance(1,clear=False); assert ('widget_invalidate_force',vslide) in [c[:2] for c in m.calls] and not m.timers; passed()
# The tick (-mfp64 doubles: not emulated) sets vz.quiet, the struct's last word, at rest.
from build import run
quiet=[int(l.split()[1],16)+int(l.split()[2])-4 for l in run('readelf','-Ws',str(B/'patch.elf')).splitlines() if l.split()[-1:]==['vz']][0]
m.now+=1000; assert vis_paint()==[] and len(m.timers)==1
m.word(quiet,1); assert vis_paint()==['Charge \xb7 Elbow']; passed()
# VIS_W (343 px; 10 px a letter mocked): too long, the artist goes, then the title ends in an ellipsis.
m.nodes[title]['text']='T'*30; assert vis_paint()==['T'*30]
m.nodes[title]['text']='T'*40; assert vis_paint()==['T'*33+'\u2026']; passed()

# The full-screen art: stock init runs first; the song name and its shade show BC_MS, then fade
# out together over BC_STEPS steps. Closing it mid-fade stops the fade.
big=HOOKS['bigcover_page_init'][0]
assert struct.unpack_from('<I',demo,fileoff(demo,big))[0]==j(payload_syms['ringnav_bigcover'])
def bigcover():
    b=QueueMachine(queue=3,pos=1); b.handlers[big+12]='stock_bigcover'
    title,shade=b.node('hscroll_label','scrlabel_title'),b.node('view','view_shade')
    bw=b.node('window','bigcover_page',[shade,title])
    for w in (title,shade): b.byte(w+0x34,255) # the asset's opacity
    assert b.call(address=big,args=(bw,7,0,0),gap=0)==0 and b.calls[0][:3]==('stock_bigcover',bw,7)
    return b,bw,lambda: [b.get(w+0x34)&255 for w in (title,shade)]
b,bw,alpha=bigcover()
b.advance(O['BC_MS']-1); assert alpha()==[255,255] and len(b.timers)==1
steps=[]
for _ in range(O['BC_STEPS']):
    b.advance(O['BC_STEP_MS'] if steps else 1); steps.append(alpha()[0]); assert alpha()[0]==alpha()[1]
n=O['BC_STEPS']; assert steps==[255*(n-k)//n for k in range(1,n+1)] and not b.timers,steps; passed()
# A new song while it is open shows its name again and restarts the fade; the same song does not.
b.handlers[HOOKS['main_loop_sleep_default'][0]+12]='stock_sleep'
tick=lambda: b.call(address=HOOKS['main_loop_sleep_default'][0],args=(0x1234,0,0,0),gap=0,clear=False)
tick(); assert alpha()==[0,0] and not b.timers
b.word(O['MCL_POS'],2); tick(); assert alpha()==[255,255] and len(b.timers)==1
b.advance(O['BC_MS']-1); tick(); assert alpha()==[255,255] and len(b.timers)==1; passed()
b,bw,alpha=bigcover(); b.advance(O['BC_MS']+O['BC_STEP_MS'])
f,ctx=b.handler(bw,O['EVT_DESTROY']); b.call(address=f,args=(ctx,b.event,0,0),gap=0)
assert not b.timers; passed()
# bc_fit: a 16:9 cover takes the widest box clear of the glass, the name and shade on its foot.
# A player file counts once it is its type's and this track's, decoded past the image manager's
# cached copy; until then the art keeps the shape of g_lastcover_url's cover (a skip), or the
# square once that is another's (as Tidal, whose URL is never a queue path). Stock's placeholder
# is the square. An unchanged paint decodes and bc_mv nothing; a layout back to the square
# refits without a decode.
b,bw,alpha=bigcover(); shade,title=b.nodes[bw]['children']; b.word(bw+O['W_PARENT'],b.wm)
img=b.node('image','img_bigcover'); b.nodes[bw]['children'].append(img); b.word(img+O['W_PARENT'],bw)
def put(w,*g):
    for k,v in zip(('W_X','W_Y','W_W','W_H'),g): b.word(w+O[k],v)
def geo(w): return [signed(b.get(w+O[k])) for k in ('W_X','W_Y','W_W','W_H')]
def bc_track(i): return b.text(b.get(b.items(b.get(syms['mcl_pdeqplaylist']))[i]+O['REC_PATH'])).encode()+b'\0'
sq=[(375-BC_ART)//2,(320-BC_ART)//2,BC_ART,BC_ART]
put(img,*sq); put(shade,sq[0],sq[1]+BC_ART-60,BC_ART,60); put(title,sq[0]+12,sq[1]+BC_ART-45,BC_ART-24,30)
b.nodes[img]['image']='file:///tmp/coverpic.jpg'; b.image_size=(1600,900)
bc_dec=['image_manager_unload_bitmap_by_name','widget_load_image']; bc_mv=['widget_move_resize']*3
def fit():
    b.call(address=HOOKS['widget_on_paint_background'][0],args=(bw,b.canvas,0,0),gap=0)
    return [c[0] for c in b.calls if c[0] in bc_dec+bc_mv]
b.byte(syms['g_playcover_type'],1); b.u.mem_write(syms['g_lastcover_url'],b'/p/other\0')
assert fit()==[] and geo(img)==sq  # the last track's cover file
b.u.mem_write(syms['g_lastcover_url'],bc_track(1)); assert fit()==bc_dec+bc_mv
x,y,w,h=geo(img); assert w>BC_ART and h==w*900//1600 and x==(375-w)//2 and y==(320-h)//2,geo(img)
assert geo(shade)==[x,y+h-60,w,60] and geo(title)==[x+12,y+h-45,w-24,30] and len(b.timers)==2
assert fit()==[]
put(img,*sq); assert fit()==bc_mv and geo(img)==[x,y,w,h]
b.word(O['MCL_POS'],2); assert fit()==[] and geo(img)==[x,y,w,h]  # a skip: still the last cover
b.byte(syms['g_playcover_type'],1); b.nodes[img]['image']='file:///tmp/externpic.jpg'
b.u.mem_write(syms['g_lastcover_url'],bc_track(2)); assert fit()==bc_mv and geo(img)==sq  # not type 1's file
b.image_size=(900,1600); b.byte(syms['g_playcover_type'],2); assert fit()==bc_dec+bc_mv
x,y,w,h=geo(img); assert h>BC_ART and w==h*900//1600 and x==(375-w)//2,geo(img)
b.nodes[img]['image']='file:///tmp/album_tidal.jpg'; b.u.mem_write(syms['g_lastcover_url'],b'\0')
assert fit()==bc_mv and geo(img)==sq  # Tidal
b.u.mem_write(syms['g_lastcover_url'],bc_track(2)); b.nodes[img]['image']='file:///tmp/externpic.jpg'; fit()
b.nodes[img]['image']='default_bigcover'; assert fit()==bc_mv and geo(img)==sq; passed()
# Volume: with the stock volume dialog directly over Now Playing, the dialog's own paint draws
# the band from the progress bar to the times: black, the track, a white fill to the volume and
# "Volume N". Its slider and label hide, the slider moved onto the band so stock's invalidation
# repaints it. Over any other window it draws a compact panel.
m=QueueMachine(queue=3,pos=1); m.handlers[playing+12]='stock_playing'
slider,elapsed,remain=m.node('slider','slider_play',max=225,value=100,bar_size=4),m.node('label','label_playtime'),m.node('label','label_ipod_remain')
win=m.node('window','playing_page',[slider,elapsed,remain]); m.word(win+O['W_PARENT'],m.wm); m.top=win
def put(w,*g):
    for k,v in zip(('W_X','W_Y','W_W','W_H'),g): m.word(w+O[k],v)
put(win,0,30,375,290); put(slider,24,240,327,30); put(elapsed,16,265,80,16)
m.word(syms['system_bar'],m.node('window','system_bar'))
assert m.call(address=playing,args=(win,7,0,0),gap=0)==0
sv,lv=m.node('slider','slider_vol',max=100,value=40),m.node('label','label_vol')
for w in (sv,lv): m.nodes[w]['visible']=0  # hidden by the asset before any paint
dlg=m.node('dialog','volume_dialog',[sv,lv]); m.word(dlg+O['W_PARENT'],m.wm); put(dlg,0,0,375,320)
def paint(w): m.call(address=HOOKS['widget_on_paint_background'][0],args=(w,m.canvas,0,0))
def did(n): return [c[1:] for c in m.calls if c[0]==n]
band=(0,270,375,30+265+16-270)
m.nodes[m.wm]={'children':[win,dlg]}; m.top=dlg; paint(dlg)
assert [m.nodes[w]['visible'] for w in (sv,lv,slider,elapsed)]==[0,0,1,1]
assert [signed(m.get(sv+O[k])) for k in ('W_X','W_Y','W_W','W_H')]==list(band)
assert [b[:5] for b in m.bands][:1]==[(*band,color_t(0))]
assert [(t['text'],t['rect'],t['font'][1]) for t in m.letters]==[('Volume 40',(0,295,375,16),O['NP_TIMES_PX'])]; passed()
assert len(m.timers)==1; poll=next(iter(m.timers))
m.advance(O['VOL_POLL_MS']); assert not did('widget_invalidate_force') and poll in m.timers  # unchanged: nothing
m.nodes[sv]['value']=41; m.advance(O['VOL_POLL_MS'])  # changed: the whole dialog repaints
assert [c[0] for c in did('widget_invalidate_force')]==[dlg]; passed()
m.nodes[sv]['value']=100; paint(dlg)
assert m.rounded[-1]['rect'][2]==327 and m.letters[0]['text']=='Volume 100' and len(m.timers)==1; passed()

m.nodes[m.wm]['children']=[win]; m.top=win; m.advance(O['VOL_POLL_MS']); assert not m.timers; passed()  # closed: it stops
# Over any other window (Quick Settings included) a rounded panel in the fast-scroll letter's
# style holds a pill bar on a grey track and the number, clear of the glass corners.
other=m.node('window','home_page'); m.word(other+O['W_PARENT'],m.wm); sv2,lv2=m.node('slider','slider_vol',max=100,value=7),m.node('label','label_vol')
dlg2=m.node('dialog','volume_dialog',[sv2,lv2]); m.word(dlg2+O['W_PARENT'],m.wm); put(dlg2,0,0,375,320)
m.nodes[m.wm]['children']=[win,other,dlg2]; m.top=dlg2; paint(dlg2)
X,Y,H,P,T=(O['VOL_PANEL_'+k] for k in ('X','Y','H','PAD','TEXT')); panel=(X,Y,375-2*X,H); bw=panel[2]-2*P-T
assert [m.nodes[w]['visible'] for w in (sv2,lv2)]==[0,0] and [signed(m.get(sv2+O[k])) for k in ('W_X','W_Y','W_W','W_H')]==list(panel)
BH=O['VOL_PANEL_BAR']; bar=(X+P,Y+(H-BH)//2,bw,BH)
assert [(r['rect'],r['radius'],r['color']) for r in m.rounded]==[(panel,O['LETTER_RADIUS'],(O['LETTER_ALPHA']<<24)|O['FILL_RGB']),
    (bar,BH//2,color_t(O['VOL_PANEL_TRACK'])),((*bar[:2],bw*7//100,BH),BH//2,color_t(0xffffff))],m.rounded
assert not m.bands and [(t['text'],t['rect'],t['font'][1]) for t in m.letters]==[('7',(X+P+bw,Y,T,H),O['VOL_PANEL_PX'])]; passed()
m.nodes[sv2]['value']=1; paint(dlg2)  # a sliver is still a round dot
assert m.rounded[2]['rect']==(*bar[:2],BH,BH),m.rounded; passed()
R=O['LETTER_RADIUS']; assert math.hypot(80-(X+R),Y+H-R-240)+R<=80  # its rounded corner clears the glass's
from build import AB_X_CALLS  # the placement's three calls of the x go through ringnav_ab_x
assert [struct.unpack_from('<I',demo,fileoff(demo,a))[0] for a in AB_X_CALLS]==[jal(payload_syms['ringnav_ab_x'])]*3; passed()

# Windows as stock's loader hands them over.
def place(m,w,*g):
    for k,v in zip(('W_X','W_Y','W_W','W_H'),g): m.word(w+O[k],v)
def bg(m,w): m.call(address=HOOKS['widget_on_paint_background'][0],args=(w,m.canvas,0,0),gap=0)
def bare(m): m.bands=[]; m.letters=[]; m.rounded=[]; m.image_draws=[]; m.image_loads=[]; m.calls=[]
def vol_np(remain=1,**config):
    SETUP[:]=[lambda k:(k.config.update(**config),k)]
    try: q=LoadQueue(queue=3,pos=1)
    finally: SETUP.clear()
    q.handlers[playing+12]='stock_playing'
    q.slider=q.node('slider','slider_play',max=300,value=100); q.elapsed,q.remain=q.node('label','label_playtime'),q.node('label','label_ipod_remain')
    q.win=q.top=q.node('window','playing_page',[q.slider,q.elapsed,q.remain]); q.word(q.win+O['W_PARENT'],q.wm); parents(q,q.win)
    place(q,q.win,0,26,375,294); place(q,q.slider,63,213,248,43); place(q,q.elapsed,18,240,42,16)
    q.word(syms['system_bar'],q.node('window','system_bar')); assert q.call(address=playing,args=(q.win,7,0,0),gap=0)==0
    q.nodes[q.remain]['visible']=remain
    q.sv,q.lv=q.node('slider','slider_vol',max=100,value=40,visible=0),q.node('label','label_vol',visible=0)
    q.dlg=q.node('dialog','volume_dialog',[q.sv,q.lv]); q.word(q.dlg+O['W_PARENT'],q.wm); place(q,q.dlg,0,0,375,320)
    q.nodes[q.wm]={'children':[q.win,q.dlg]}; q.top=q.dlg; q.mock('window_close')
    ui_loaded(q,'dialog/volume_dialog',q.dlg)
    return q
# The message screens: stock's Update Library dialog and USB mode, as the loader hands them over.
def msg_win(m,text):
    anim,msg,scan,btn=m.node('image_animation','img_animation'),m.node('label','label_msg',text=text),m.node('label','label_scanfolder'),m.node('button','btn_no',text='Cancel')
    win=m.node('dialog','updatemusic_dialog',[anim,msg,scan,btn]); parents(m,win); m.word(win+O['W_PARENT'],m.wm)
    place(m,win,0,0,375,320); place(m,btn,44,266,287,40); m.top=win; m.nodes[m.wm]={'children':[win]}; ui_loaded(m,'dialog/updatemusic_dialog',win)
    return win,anim,msg,scan,btn
def msg_dialog(songs=704,whole=1,text='Updating No.0',counted=True):
    m=MsgMachine(); m.songs=songs; m.byte(O['SCAN_WHOLE'],whole)
    win,anim,msg,scan,btn=msg_win(m,text)
    if counted: m.counted()
    return m,win,anim,msg,scan,btn
def usb_page(mode,y=26,machine=None):
    m=(machine or MsgMachine)(); m.byte(syms['g_usbmode'],mode)
    ret,img,info,charge,dacset=m.node('image','img_return'),m.node('image','img_usbmode'),m.node('hscroll_label','scrlabel_info'),m.node('image','img_daccharge'),m.node('image','img_dacset')
    win=m.node('window','usbmode_page',[ret,img,info,charge,dacset]); parents(m,win); m.word(win+O['W_PARENT'],m.wm)
    place(m,win,0,y,375,320-y); place(m,ret,20,0,80,60); place(m,charge,247,0,50,50); place(m,dacset,305,0,50,50); m.top=win; m.nodes[m.wm]={'children':[win]}; ui_loaded(m,'usbmode_page',win)
    return m,win,ret,img,info,charge,dacset
# The art's corners: after the image (the border hook), each of the NP_ART_RADIUS rows of a
# corner is black outside the arc, then one edge pixel at the alpha it leaves uncovered.
m=QueueMachine(queue=3,pos=1); m.handlers[playing+12]='stock_playing'
cover=m.node('image','img_cover'); win=m.node('window','playing_page',[cover]); m.word(win+O['W_PARENT'],m.wm); m.top=win
put(cover,16,10,166,166); m.call(address=playing,args=(win,7,0,0),gap=0)
m.word(m.lcd+O['LCD_FILL_COLOR'],0x12345678)
m.bands.clear(); m.call(address=HOOKS['widget_on_paint_border'][0],args=(cover,m.canvas,0,0))
R=O['NP_ART_RADIUS']; want=[]
for i in range(R):
    out=16*R-math.isqrt((4*R*R-(2*(R-i)-1)**2)*64); n=out>>4
    for c in range(4):
        y=166-1-i if c&1 else i; left=not c&2
        want+=[(0 if left else 166-n,y,n,1,color_t(0)),(n if left else 166-n-1,y,1,1,(out&15)*17<<24)]
assert [b[:5] for b in m.bands]==want and want[0][2]==8 and want[-2][2]==0,want[:2]
assert m.get(m.lcd+O['LCD_FILL_COLOR'])==0x12345678; passed()  # restored
m.bands.clear(); m.call(address=HOOKS['widget_on_paint_border'][0],args=(win,m.canvas,0,0)); assert not m.bands; passed()

# Full-screen corners use destination pixels, independent of source-image scaling.
bigart=m.node('image','img_bigcover')
bx,by=(375-BC_ART)//2,(320-BC_ART)//2
put(bigart,bx,by,BC_ART,BC_ART)
bigwin=m.node('window','bigcover_page',[bigart]); m.handlers[big+12]='stock_bigcover'
m.call(address=big,args=(bigwin,7,0,0),gap=0)  # ringnav_bigcover keeps the window
m.bands.clear(); m.call(address=HOOKS['widget_on_paint_border'][0],args=(bigart,m.canvas,0,0))
assert not m.bands  # rounded after all children, including the title's shade
m.call(address=HOOKS['widget_on_paint_border'][0],args=(bigwin,m.canvas,0,0))
pixels={}
for x,y,w,h,color,*_ in m.bands:
    for xx in range(x,x+w): pixels[xx-bx,y-by]=color>>24
assert any(0<a<255 for a in pixels.values())
for (x,y),alpha in pixels.items():
    assert pixels.get((BC_ART-1-x,y))==alpha
    assert pixels.get((x,BC_ART-1-y))==alpha
assert m.get(m.lcd+O['LCD_FILL_COLOR'])==0x12345678; passed()


# Scrub: a double centre press toggles it; the wheel then moves a target of SCRUB_STEP
# seconds times the ramp, previewed on the slider and both labels however far apart the ticks,
# and committed once through player_seek_time (track seconds) when the scrub ends. Stock's page
# timer stops meanwhile.
FILL_HI=signed(color_t(O['MINIMAL_FILL'])); FG='style:normal:fg_color'
def scrub_page(value=100,mx=225,m=None):  # m: Now Playing opened again on that machine
    if not m: m=QueueMachine(queue=3,pos=1); m.handlers[playing+12]='stock_playing'
    m.slider=m.node('slider','slider_play',max=mx,value=value)
    m.elapsed,m.remain=m.node('label','label_playtime'),m.node('label','label_ipod_remain')
    m.win=m.top=m.node('window','playing_page',[m.slider,m.elapsed,m.remain])
    m.word(m.win+O['W_PARENT'],m.wm)
    assert m.call(address=playing,args=(m.win,7,0,0),gap=0)==0
    return m
def did(m,name): return [c[1] for c in m.calls if c[0]==name]
def keep(m):
    m.seeks=getattr(m,'seeks',[])+did(m,'player_seek_time'); m.starts=getattr(m,'starts',[])+did(m,'playing_timer_start')
def step(m,*a,**k):  # one input or timer step, keeping every seek and timer restart it makes
    r=(m.advance if k.pop('wait',False) else m.call)(*a,**k); keep(m); return r
def centre(m,gap=1000):  # a double press
    assert m.call(O['KEY_CENTER'],gap=gap)==11 and not did(m,'playing_timer_clear')
    assert m.call(O['KEY_CENTER'],gap=100,clear=False)==11
    m.advance(DC,clear=False); keep(m); assert not m.screens  # no single press left behind
def ended(m,seeks,label=''):  # the scrub is over: fill, stock timer and the wheel's volume are back
    assert m.seeks==seeks and m.starts==[m.win], (label,m.seeks,m.starts)
    assert m.nodes[m.slider][FG]==FILL_HI and not m.timers and m.call()==0 and not did(m,'player_seek_time'), label
m=scrub_page(); centre(m)
assert did(m,'playing_timer_clear')==[m.win] and m.nodes[m.slider][FG]==-1 and not m.screens; passed()
# Ticks a second apart, far past the old 150 ms seek, each preview at once and none seeks.
assert step(m)==11 and m.nodes[m.slider]['value']==105 and m.nodes[m.elapsed]['text']=='1:45'
assert m.nodes[m.remain]['text']=='-2:00'
assert step(m,gap=1500)==11 and m.nodes[m.slider]['value']==110 and m.nodes[m.elapsed]['text']=='1:50'
assert m.nodes[m.remain]['text']=='-1:55'
step(m,O['SCRUB_MS']-100,wait=True); assert m.seeks==[] and m.nodes[m.slider]['value']==110; passed()
# A spin ramps the step as in a long list and still only previews.
for _ in range(12): assert step(m,gap=20)==11
assert m.nodes[m.slider]['value']-110>12*O['SCRUB_STEP'] and m.seeks==[]; passed()
# The target stops at both ends while the wheel keeps turning; it reverses at once.
for key,end in ((O['KEY_NEXT'],225),(O['KEY_PREV'],0)):
    for _ in range(40): step(m,key,gap=20)
    assert m.nodes[m.slider]['value']==end and m.seeks==[]
assert step(m,gap=300)==11 and m.nodes[m.slider]['value']==5 and m.seeks==[]; passed()
# Centre commits the target once; nothing seeks afterwards.
centre(m,50); step(m,O['SCRUB_MS'],wait=True); ended(m,[5]); passed()
# Paused (mclGetPlayStatus 3), the seek alone, in file seconds (a CUE track's start added), not
# player_seek_time, which resumes the track: the player's second stands still until Play, the bar
# keeps the target and stock's timer stays off until it plays; playing, SETTLE_PLAY_MS without
# reaching it gives the bar back to stock's timer.
PLAY_STATUS=0xa50084
m=scrub_page(); m.handlers.pop(syms['mclGetPlayStatus']); m.word(PLAY_STATUS,3); centre(m); step(m)
m.word(m.items(m.get(syms['mcl_pdeqplaylist']))[1]+O['REC_CUE_START'],30); centre(m,50)
assert did(m,'mclSetSeek')==[135] and not m.seeks and not did(m,'mclSetResume') and not did(m,'stock_press_stamp')  # Play waits, in dac_resume
step(m,O['SCRUB_MS']+5000,wait=True); assert not m.seeks and not m.starts and m.nodes[m.slider]['value']==105
m.word(m.event+O['EVENT_Y'],0)  # call's key is EVENT_X: a touch right of the slider
m.call(374,address=HOOKS['on_wm_tsdown_before_fun'][0],event_type=O['EVT_POINTER_DOWN'])
assert not m.starts and m.nodes[m.slider]['value']==105 and m.timers
m.word(PLAY_STATUS,2); step(m,1000,wait=True); assert not m.starts
step(m,1500,wait=True); assert m.starts==[m.win] and not m.timers; passed()
# Leaving and reopening Now Playing, still paused on that track and second, puts the bar back on
# the paused seek's target and waits for it again, so a new scrub starts from it; resumed (the
# second moved), the bar is stock's.
def reopen(m):
    f,ctx=m.handler(m.win,O['EVT_DESTROY']); step(m,address=f,args=(ctx,m.event,0,0),gap=0)
    m.starts=[]; m.calls.clear(); scrub_page(m=m); keep(m)
m=scrub_page(); m.handlers.pop(syms['mclGetPlayStatus']); m.word(PLAY_STATUS,3); m.playtime=100
centre(m); step(m); centre(m,50); assert did(m,'mclSetSeek')==[105]
reopen(m); assert m.nodes[m.slider]['value']==105 and m.nodes[m.elapsed]['text']=='1:45'
assert did(m,'playing_timer_clear')==[m.win]; step(m,5000,wait=True); assert not m.starts
centre(m); step(m); assert m.nodes[m.slider]['value']==110; passed()
centre(m,50); m.playtime=111; reopen(m); assert m.nodes[m.slider]['value']==111 and m.starts==[]
m.playtime=100; reopen(m); assert m.nodes[m.slider]['value']==100; passed()
# SCRUB_MS without input commits once and gives the wheel back to the volume, not a tick sooner.
m=scrub_page(); centre(m); step(m)
step(m,O['SCRUB_MS']-1,wait=True); assert m.seeks==[] and not m.starts
step(m,1,wait=True); assert m.seeks==[105] and not m.starts  # settle_poll restarts it
step(m,O['SCRUB_MS'],wait=True); ended(m,[105]); assert m.nodes[m.slider]['value']==105; passed()
# Reversal: the target is where the wheel left it, committed once.
m=scrub_page(); centre(m); step(m); step(m); step(m,O['KEY_PREV'])
assert m.nodes[m.slider]['value']==105; centre(m,50); step(m,O['SCRUB_MS'],wait=True); ended(m,[105]); passed()
# No movement, including turning against an end, seeks nothing on any exit.
for end in ('centre','timeout','bound'):
    m=scrub_page(value=225 if end=='bound' else 100); centre(m)
    if end=='bound': assert step(m)==11 and m.nodes[m.slider]['value']==225
    if end=='timeout': step(m,O['SCRUB_MS'],wait=True)
    else: centre(m,50)
    ended(m,[],end); passed()
# Another double press, Return (swallowed) and touch each end it, committing the target once.
for end in ('centre','return','touch'):
    m=scrub_page(); centre(m); step(m)
    if end=='centre': centre(m,50)
    elif end=='return': assert step(m,O['KEY_RETURN'],gap=50)==11
    else: step(m,address=HOOKS['on_wm_tsdown_before_fun'][0],event_type=O['EVT_POINTER_DOWN'],gap=50)
    step(m,O['SCRUB_MS'],wait=True); ended(m,[105],end); passed()
# A single press turns the screen off DOUBLE_CLICK_MS later, not a millisecond sooner, and
# leaves no toggle behind.
m=scrub_page()
assert Machine.release(m)==11; m.advance(DC-1,clear=False); assert not m.screens
m.advance(1,clear=False); assert m.screens==[0] and not m.u.mem_read(syms['g_backlight_status'],1)[0]
keep(m); m.byte(syms['g_backlight_status'],1); step(m,1000+O['SCRUB_MS'],wait=True)
assert m.seeks==[] and not did(m,'playing_timer_clear') and not m.timers and m.call()==0; passed()
# Scrubbing, a single press commits at once and the screen stays on; a second as quick (a
# double press) is swallowed too.
for presses in (1,2):
    m=scrub_page(); centre(m); step(m)
    assert step(m,O['KEY_CENTER'])==11 and m.seeks==[105] and not m.starts  # settle_poll restarts it
    if presses==2: assert step(m,O['KEY_CENTER'],gap=100)==11
    step(m,DC+O['SCRUB_MS'],wait=True); assert not m.screens and m.u.mem_read(syms['g_backlight_status'],1)[0]
    ended(m,[105],presses); passed()
# Single Press Scrub (IPOD SCRUBSINGLE=1) swaps them: a single press starts the scrub DOUBLE_CLICK_MS
# later, a double press turns the screen off as on the lists. One press still ends a scrub, and a press
# after an overdue first ends the scrub that first one started instead of reaching stock.
CONFIG['SCRUBSINGLE']='1'
m=scrub_page()
assert m.call(O['KEY_CENTER'])==11; m.advance(DC-1,clear=False); assert not did(m,'playing_timer_clear')
m.advance(1,clear=False); assert did(m,'playing_timer_clear')==[m.win] and m.nodes[m.slider][FG]==-1 and not m.screens
keep(m); assert step(m)==11 and m.nodes[m.slider]['value']==105
assert step(m,O['KEY_CENTER'])==11 and m.seeks==[105]
step(m,DC+O['SCRUB_MS'],wait=True); assert not m.screens; ended(m,[105]); passed()
m=scrub_page()
assert m.call(O['KEY_CENTER'])==11 and m.call(O['KEY_CENTER'],gap=100,clear=False)==11 and m.screens==[0]
m.advance(DC,clear=False); assert m.screens==[0] and not did(m,'playing_timer_clear') and not m.timers; passed()
m=scrub_page(); assert m.call(O['KEY_CENTER'])==11; m.now+=DC+1
assert m.call(O['KEY_CENTER'],gap=0,clear=False)==11 and did(m,'playing_timer_clear')==[m.win] and not m.screens
keep(m); ended(m,[]); passed()
del CONFIG['SCRUBSINGLE']
# Centre over the volume's band on Now Playing is Now Playing's either way: starting the scrub closes
# the dialog, so the wheel scrubs; without Single Press Scrub a single press still turns the screen off.
for one in (1,0):
    if one: CONFIG['SCRUBSINGLE']='1'
    m=scrub_page(); vol_up(m)
    if one: assert m.call(O['KEY_CENTER'])==11 and not m.screens; m.advance(DC,clear=False)
    else: centre(m)
    assert did(m,'window_close')==[m.dlg] and m.top==m.win and did(m,'playing_timer_clear')==[m.win] and not m.screens
    keep(m); assert step(m)==11 and m.nodes[m.slider]['value']==105 and step(m,O['KEY_CENTER'])==11
    step(m,DC+O['SCRUB_MS'],wait=True); assert not m.screens; ended(m,[105],one); passed()
    CONFIG.pop('SCRUBSINGLE',None)
m=scrub_page(); vol_up(m); assert m.call(O['KEY_CENTER'])==11 and not m.screens
m.advance(DC,clear=False); assert m.screens==[0] and not did(m,'window_close'); passed()
# A tick between the press and its DOUBLE_CLICK_MS stays the volume's and keeps the press, as on the
# bare page: the scrub still starts (closing the dialog) or the screen still turns off.
for one in (1,0):
    if one: CONFIG['SCRUBSINGLE']='1'
    m=scrub_page(); vol_up(m); assert m.call(O['KEY_CENTER'])==11 and m.call(gap=100,clear=False)==0
    m.advance(DC,clear=False)
    if one: assert did(m,'window_close')==[m.dlg] and did(m,'playing_timer_clear')==[m.win] and not m.screens
    else: assert m.screens==[0] and not did(m,'window_close')
    passed(); CONFIG.pop('SCRUBSINGLE',None)
# With Single Press Scrub a double press over the band turns the screen off and leaves the dialog.
CONFIG['SCRUBSINGLE']='1'
m=scrub_page(); vol_up(m)
assert m.call(O['KEY_CENTER'])==11 and m.call(O['KEY_CENTER'],gap=100,clear=False)==11 and m.screens==[0]
m.advance(DC,clear=False); assert m.screens==[0] and not did(m,'window_close') and not did(m,'playing_timer_clear'); passed()
del CONFIG['SCRUBSINGLE']
# Not directly over Now Playing (the panel), Centre is stock's at once and nothing closes.
m=scrub_page(); vol_up(m); other=m.node('window','home_page'); m.word(other+O['W_PARENT'],m.wm)
m.nodes[m.wm]['children']=[m.win,other,m.dlg]; assert m.call(O['KEY_CENTER'])==0
m.advance(DC,clear=False); assert not did(m,'window_close') and not did(m,'playing_timer_clear') and not m.screens; passed()
# Another window on top ends it with the one commit; the page's destruction drops the target and
# keeps the timer off.
m=scrub_page(); centre(m); step(m)
m.top=m.node('window','home_page'); step(m); assert m.seeks==[105] and not m.starts
step(m,O['SCRUB_MS'],wait=True); assert m.seeks==[105] and m.starts==[m.win] and not m.timers; passed()
m=scrub_page(); centre(m); step(m)
f,ctx=m.handler(m.win,O['EVT_DESTROY']); step(m,address=f,args=(ctx,m.event,0,0),gap=0)
assert m.seeks==[] and not m.starts and not m.timers; passed()
# A track change since the scrub began drops the target: the next tick (without moving it), the
# timeout or an exit each end the scrub without seeking.
for end in ('tick','timeout','return'):
    m=scrub_page(); centre(m); step(m); m.word(O['MCL_POS'],2)
    if end=='tick': assert step(m)==11 and m.nodes[m.slider]['value']==105
    elif end=='timeout': step(m,O['SCRUB_MS'],wait=True)
    else: assert step(m,O['KEY_RETURN'],gap=50)==11
    ended(m,[],end); passed()
# The lyrics page (slide value 1) with lyrics, on stock's rows, which the page keeps when it has no
# memory for its table (lyrics.c; its own rows below). Each UI loop pass (ringnav_sleep) takes the wheel
# raw (wheel_raw: nothing ticks) and glides scroll_lrc by its travel, a pixel at a time: a tick's
# 28 units at 50% are a 20 px row, eased in over the passes, within the content padded to a row
# top. Stock's timer keeps the bar going, but its follow leaves lyrics the wheel moved where they
# are until the slide_view leaves the lyrics page or another song starts, at the top. Let go, the
# wheel snaps them to the nearest row top; until then a finger stays on it (wheel_held). Another
# page, no lyrics, another window, the screen off or a finger on the screen gives the wheel back
# to its ticks and the volume.
ROWS=(20,50,20,20,25)+(20,)*7  # tops 0 20 70 90 110 ...; 275 px of content, at most 97 down
def lyric_page(page=1,size=9,lines=len(ROWS),config=None):  # stock's rows: no memory for the page's table
    m=scrub_page(); m.mock('calloc@GLIBC_2.0','pthread_mutex_lock@GLIBC_2.0','pthread_mutex_unlock@GLIBC_2.0')
    m.fail_calloc=True  # preserve this fixture's allocation-failure path with scope's allocator mock
    m.word(0xa3a270,0x1000010); m.handlers[0x1000010]='free'  # free's GOT slot, as Coverflow's
    m.lyric_size=size; m.handlers[sleep_hook+12]='stock_sleep'; m.config.update(config or {})
    rows=[m.node('label') for _ in range(lines)]
    for i,r in enumerate(rows): m.word(r+O['W_Y'],sum(ROWS[:i])); m.word(r+O['W_H'],ROWS[i])
    m.lrc=m.node('scroll_view','scroll_lrc',rows)
    m.word(m.lrc+O['W_H'],178); m.word(m.lrc+O['VIEW_CONTENT_H'],sum(ROWS))
    m.slide=m.node('slide_view','slide_view',[m.lrc],value=page)
    m.nodes[m.win]['children'].append(m.slide)
    assert m.call(address=playing,args=(m.win,7,0,0),gap=0)==0; m.calls=[]
    m.word(payload_syms['wheel_held'],1)
    return m
def y(m): return m.get(m.lrc+O['SCROLL_Y'])
def raw(m): return m.get(payload_syms['wheel_raw'])
def loop(m,travel=None,ms=8):  # a UI loop pass ms on, the wheel turned travel raw units since the last
    if travel is not None: m.word(payload_syms['wheel_travel'],travel&0xffffffff)
    n=len(m.calls); m.advance(ms,clear=False); m.call(address=sleep_hook,args=(0x1234,0,0,0),gap=0,clear=False)
    for name,seen in (('player_seek_time','seeks'),('playing_timer_start','starts')):
        setattr(m,seen,getattr(m,seen,[])+[c[1] for c in m.calls[n:] if c[0]==name])
    return y(m)
def settle(m,n=60): return [loop(m) for _ in range(n)]
def follow(m,to): m.call(address=payload_syms['ringnav_lyric_follow'],args=(m.lrc,0,to,10),gap=0,clear=False); return y(m)
def hold(m): loop(m,-56); loop(m,56); settle(m)  # LYRIC_PUSH_DETENTS turned there and back: held at the top
for kw in ({'page':0},{'size':0},{'lines':0}):
    m=lyric_page(**kw); loop(m); assert raw(m)==0 and m.get(payload_syms['wheel_travel'])==0
    assert m.call()==0 and not did(m,'playing_timer_clear'),kw; passed()
# Enlarged Album Art (#153): off the art page each pass holds stock's countdown full, so the art never
# opens there; on the art page it runs.
for page,left in ((1,O['BC_IDLE_FULL']),(0,3)):
    m=lyric_page(page=page); m.byte(O['BC_IDLE'],3); loop(m); assert m.u.mem_read(O['BC_IDLE'],1)[0]==left,page
passed()
# Smart Awake (#57), a song playing, holds the screen on the lyrics page and over the full-screen
# art; the art page, or paused, times out as usual.
def awake(page,art=False,status=2):
    CONFIG['KEEPLIT']='1'; m=lyric_page(page=page); del CONFIG['KEEPLIT']; m.handlers.pop(syms['mclGetPlayStatus'],None); m.word(PLAY_STATUS,status)
    if art:
        bw=m.node('window','bigcover_page'); m.handlers[HOOKS['bigcover_page_init'][0]+12]='stock_bigcover'
        m.call(address=HOOKS['bigcover_page_init'][0],args=(bw,7,0,0),gap=0); m.top=bw
    m.advance(1000); m.calls=[]; loop(m); return ('reset_poweroptions_timer',1,1,1) in [c[:4] for c in m.calls]
assert awake(1) and awake(0,art=True) and not awake(0) and not awake(0,art=True,status=3); passed()
# Following, a lone tick meets a list end's resistance: it nudges them BUMP_PX while the finger
# stays, and they spring back on release, still following; slower ticks only nudge again.
m=lyric_page(); assert loop(m)==0 and raw(m)==1; m.calls=[]
loop(m,-28); assert settle(m)[-1]==O['BUMP_PX'] and follow(m,0)==O['BUMP_PX']
assert ('reset_poweroptions_timer',1,1,1) in [c[:4] for c in m.calls]  # the screen stays on
m.word(payload_syms['wheel_held'],0); assert settle(m)[-1]==0; m.word(payload_syms['wheel_held'],1)
follow(m,20); assert settle(m)[-1]==20; m.advance(O['LYRIC_PUSH_MS'])
loop(m,28); assert settle(m)[-1]==20-O['BUMP_PX'] and follow(m,20)==20-O['BUMP_PX']; passed()
# A second tick within LYRIC_PUSH_MS takes over, from the nudge; let go, it snaps and stays.
m=lyric_page(); loop(m); loop(m,-28); m.advance(500); loop(m,-28)
assert settle(m)[-1]==26; m.word(payload_syms['wheel_held'],0); assert settle(m)[-1]==20 and follow(m,0)==20; passed()
# Clockwise (x falling) scrolls down: a tick's travel glides one row, never a jump, slowing in.
m=lyric_page(); assert loop(m)==0 and raw(m)==1; hold(m); m.calls=[]
ys=[loop(m,-28)]+settle(m); steps=[b-a for a,b in zip([0]+ys,ys)]
assert ys[-1]==20 and 0<ys[0]<5 and all(0<=s<=4 for s in steps) and steps[-1]==0,ys
assert ('reset_poweroptions_timer',1,1,1) in [c[:4] for c in m.calls]  # the screen stays on
assert not did(m,'playing_timer_clear') and not did(m,'sleep_ms'); passed()  # nor does the loop idle
# A pixel's worth moves a pixel, fractions carried: three single units are 34/16 px.
for _ in range(3): loop(m,-1)
settle(m); assert y(m)==22; passed()
# A spin keeps gliding and stops at the padded end, a row top: 110 + 178, not 275 - 178 = 97.
for _ in range(60): loop(m,-12)
assert settle(m)[-1]==110 and m.get(m.lrc+O['VIEW_CONTENT_H'])==288; passed()
# Anticlockwise back up, to the top.
for _ in range(60): loop(m,12)
assert settle(m)[-1]==0; passed()
# Wheel Sensitivity sets the travel per row as per tick: 14 units at 100%.
m=lyric_page(config={'WHEELSENSITIVITY':'100'}); loop(m); hold(m); loop(m,-14); assert settle(m)[-1]==20; passed()
# Held: stock's follow leaves them, also after SCRUB_MS, while the bar keeps going.
m=lyric_page(); loop(m); loop(m,-56); settle(m); assert y(m)==40
assert follow(m,0)==40; m.advance(O['SCRUB_MS']+1000); assert settle(m)[-1]==40 and follow(m,0)==40
assert not did(m,'playing_timer_clear') and not m.starts; passed()
# Swiped away and back, the hold stays: the follow leaves them, hidden or shown.
m.nodes[m.slide]['value']=0; loop(m); assert raw(m)==0 and follow(m,70)==40
m.nodes[m.slide]['value']=1; loop(m); assert raw(m)==1 and follow(m,90)==40 and settle(m)[-1]==40; passed()
# Now Playing gone and opened again, the hold is gone: the follow moves them.
f,ctx=m.handler(m.win,O['EVT_DESTROY']); step(m,address=f,args=(ctx,m.event,0,0),gap=0)
scrub_page(m=m); m.nodes[m.win]['children'].append(m.slide); loop(m); follow(m,90); assert settle(m)[-1]==90; passed()
# Another Now Playing opened before this one goes (np_gone leaves a page it replaces alone): the hold is gone too.
m=lyric_page(); loop(m); loop(m,-56); settle(m); assert follow(m,0)==40
scrub_page(m=m); m.nodes[m.win]['children'].append(m.slide); loop(m); follow(m,90); assert settle(m)[-1]==90; passed()
# Another song starts at the top, on the page or off it, the hold gone: its follow glides to its line.
for off in (0,1):
    m=lyric_page(); loop(m); loop(m,-56); settle(m); assert follow(m,0)==40
    if off: m.top=m.node('window','home_page')
    m.word(O['MCL_POS'],2); assert loop(m)==0; m.top=m.win; loop(m)
    follow(m,20); assert settle(m)[-1]==20; passed()
# The same song (its queue place and file) leaves them where they are.
m=lyric_page(); loop(m); loop(m,-56); settle(m); m.word(O['MCL_POS'],1); assert loop(m)==40 and follow(m,0)==40; passed()
# The page's row rebuild (LYRIC_ROWS, stock's mocked) keeps the same song's place; another song's
# rows start at the top whatever moved the view since, and drop the hold.
def rows(m): m.call(address=payload_syms['ringnav_lyric_rows'],args=(m.win,0,0,0),gap=0,clear=False); return y(m)
m=lyric_page(); m.handlers[0x53b67c]='stock_lyric_rows'; loop(m); loop(m,-56); settle(m)
assert rows(m)==40 and follow(m,0)==40; passed()
m.word(O['MCL_POS'],2); m.word(m.lrc+O['SCROLL_Y'],60); assert rows(m)==0 and loop(m)==0
follow(m,20); assert settle(m)[-1]==20; passed()  # the follow is back
# A swipe that brings the lyrics in holds nothing, even while something else moves them (stock's
# scroll animation, ending after the screen comes on); a finger that lands on them stops that.
m=lyric_page(page=0); loop(m); m.pressed=1; loop(m); m.nodes[m.slide]['value']=1; loop(m)
m.word(m.lrc+O['SCROLL_Y'],60); loop(m); m.pressed=0; loop(m); follow(m,0); assert settle(m)[-1]==0; passed()
m=lyric_page(); loop(m); a=m.alloc(0x80); m.word(m.lrc+O['VIEW_ANIMATOR'],a); m.pressed=1; loop(m)
assert m.get(m.lrc+O['VIEW_ANIMATOR'])==0 and ('widget_animator_destroy',a) in [c[:2] for c in m.calls]; passed()
# The report: scroll, swipe away, screen off, next song, screen on, swipe back: the new song's top.
m=lyric_page(); m.handlers[0x53b67c]='stock_lyric_rows'; loop(m); loop(m,-56); settle(m)
m.nodes[m.slide]['value']=0; loop(m); assert follow(m,20)==40  # off the page, still held
m.byte(syms['g_backlight_status'],0); loop(m); m.word(O['MCL_POS'],2); assert loop(m)==0
m.word(m.lrc+O['SCROLL_Y'],60); assert rows(m)==0  # a stale follow, then the new song's rows
m.byte(syms['g_backlight_status'],1); loop(m); m.pressed=1; loop(m); m.nodes[m.slide]['value']=1; loop(m)
m.word(m.lrc+O['SCROLL_Y'],20); loop(m); m.pressed=0; loop(m)
follow(m,0); assert settle(m)[-1]==0; passed()
# Let go, the wheel snaps them to the nearest row top, down or up, gliding; held, they stay.
m=lyric_page(); loop(m); hold(m); loop(m,-36); assert settle(m,200)[-1]==26  # tops 0 20 70: 26 is nearer 20
m.word(payload_syms['wheel_held'],0); ys=settle(m); assert ys[-1]==20 and ys[0]>20,ys
m.word(payload_syms['wheel_held'],1); loop(m,-50); assert settle(m)[-1]==56  # nearer 70
m.word(payload_syms['wheel_held'],0); assert settle(m)[-1]==70 and follow(m,0)==70; passed()  # still held
# Let go during the glide, it snaps from the glide's target; a still finger let go moves nothing.
m=lyric_page(); loop(m); hold(m); loop(m,-36); m.word(payload_syms['wheel_held'],0); assert settle(m)[-1]==20
m.word(payload_syms['wheel_held'],1); m.word(m.lrc+O['SCROLL_Y'],30); loop(m); m.word(payload_syms['wheel_held'],0)
assert settle(m)[-1]==30; passed()  # not the wheel's doing: no snap
# Another window, the screen off, a finger down or no lyrics hand the wheel back to the ticks,
# dropping travel from before; on the page again the wheel is the lyrics' once more.
def other(m): m.top=m.node('window','home_page')
def back(m): m.top=m.win
def dark(m,on=0): m.byte(syms['g_backlight_status'],on)
def touch(m,on=1): m.pressed=on
def no_lyrics(m,on=0): m.lyric_size=9 if on else 0
for off,on in ((other,back),(dark,lambda m: dark(m,1)),(touch,lambda m: touch(m,0)),(no_lyrics,lambda m: no_lyrics(m,1))):
    m=lyric_page(); loop(m); assert raw(m)==1
    off(m); loop(m,-28); settle(m); assert raw(m)==0 and y(m)==0,off
    m.word(payload_syms['wheel_travel'],-99&0xffffffff); on(m); loop(m); assert raw(m)==1 and settle(m)[-1]==0,off
    hold(m); loop(m,-28); assert settle(m)[-1]==20,off; passed()
# A finger that drags them holds them as the wheel does; the follow waits while it is down. A tap
# that moves nothing holds nothing.
m=lyric_page(); loop(m); m.pressed=1; loop(m); m.word(m.lrc+O['SCROLL_Y'],40)
assert follow(m,0)==40; m.pressed=0; loop(m); assert follow(m,0)==40 and settle(m)[-1]==40; passed()
m=lyric_page(); loop(m); m.pressed=1; loop(m); m.pressed=0; loop(m); follow(m,20); assert settle(m)[-1]==20; passed()
m=lyric_page(); loop(m); m.top=m.node('window','home_page'); m.pressed=1; loop(m); m.word(m.lrc+O['SCROLL_Y'],40)
m.pressed=0; loop(m); m.top=m.win; loop(m); follow(m,0); assert settle(m)[-1]==0; passed()  # another window's touch
# A tick (before a pass took the wheel raw) glides to the next or previous row's top, quick ticks
# adding up from the glide's target, ahead of scrub and the volume.
m=lyric_page()
assert step(m)==11 and y(m)==0 and settle(m)[-1]==20
ys=[]
for _ in range(5): assert step(m,gap=200)==11; ys.append(settle(m)[-1])
assert ys==[70,90,110,110,110],ys
for _ in range(3): assert step(m,O['KEY_PREV'],gap=200)==11
assert settle(m)[-1]==20 and not did(m,'playing_timer_clear') and not m.starts and follow(m,0)==20; passed()
# A scrub on the lyrics page has the wheel: the next pass gives it up, a tick moves the target and
# leaves the lyrics, and the end commits once; then the lyrics have the wheel again.
m=lyric_page(); centre(m); m.nodes[m.slide]['value']=0; step(m); m.nodes[m.slide]['value']=1
loop(m); assert raw(m)==0
assert step(m)==11 and not m.seeks and y(m)==0,m.seeks
step(m,O['SCRUB_MS'],wait=True); assert m.seeks==[110],m.seeks
loop(m); assert raw(m)==1; passed()
# The scrub's own touch end (np_cancel) keeps the hold; the page's destruction drops it and the
# wheel's raw travel.
m=lyric_page(); loop(m); hold(m); loop(m,-28); settle(m)
step(m,address=HOOKS['on_wm_tsdown_before_fun'][0],event_type=O['EVT_POINTER_DOWN'],gap=50)
assert follow(m,0)==20 and not m.starts and not m.timers; passed()
f,ctx=m.handler(m.win,O['EVT_DESTROY']); step(m,address=f,args=(ctx,m.event,0,0),gap=0)
loop(m); assert raw(m)==0 and not m.starts and not m.timers; passed()

# Lyrics from tags (lyrics.c ringnav_lyric): stock's loader (mocked) runs first; only when it left no
# lines for a local song does TagLib open the file, LYRICS then UNSYNCEDLYRICS, a line each into stock's
# list at a time no track reaches. Online queues, other rows and an unbound GOT entry ask nothing.
import subprocess
got=next(int(l.split()[0],16) for l in subprocess.run(['readelf','-AW',B/'stock-demo'],capture_output=True,text=True).stdout.splitlines() if l.endswith(' taglib_file_new'))
lib=symbols(B/'libtag_c.so.2.0.1')
assert got==O['TAGLIB_NEW_GOT'] and [lib[n] for n in ('taglib_file_new','taglib_property_get','taglib_property_free')]==[O['TAGLIB_FILE_NEW'],O['TAGLIB_PROPERTY_GET'],O['TAGLIB_PROPERTY_FREE']]
m=Machine(); assert m.get(GP-0x7f44)==0xa50000 and m.get(0x5bd354)==0x8c44ff84 and m.get(0x5bd340)==0x2624ff90; passed()  # -0x68c, -0x680
m=LyricMachine({'LYRICS':'x'},lrc=['[00:01.00]a']); assert m.load()==1 and m.tag_calls==['stock'] and m.lines==['[00:01.00]a']; passed()
m=LyricMachine({'LYRICS':'First\r\n\nThird\n'}); assert m.load()==1 and m.asked==['LYRICS']
assert m.lines==[(FAR,'First'),(FAR,'Third')] and m.tag_calls==['stock',('new','/p/A'),'pfree','free'],m.tag_calls; passed()
m=LyricMachine({'UNSYNCEDLYRICS':'Only\rline'}); assert m.load()==1 and m.asked==['LYRICS','UNSYNCEDLYRICS'] and m.lines==[(FAR,'Only'),(FAR,'line')]; passed()
for empty in ('',None):
    m=LyricMachine({'LYRICS':empty,'UNSYNCEDLYRICS':'Fallback'}); assert m.load()==1 and m.asked==['LYRICS','UNSYNCEDLYRICS'] and m.lines==[(FAR,'Fallback')]
    assert m.tag_calls==['stock',('new','/p/A'),'pfree','pfree','free']; passed()  # each property list freed once
m=LyricMachine({}); assert m.load()==-1 and m.asked==['LYRICS','UNSYNCEDLYRICS'] and not m.lines and m.tag_calls==['stock',('new','/p/A'),'free']; passed()
for kw in ({'cls':0xf1},{'cls':0xf2},{'kind':4}):
    m=LyricMachine({'LYRICS':'x'},**kw); assert m.load()==-1 and m.tag_calls==['stock'] and not m.lines,kw; passed()
m=LyricMachine({'LYRICS':'x'},bound=False); assert m.load()==-1 and not m.asked and not m.lines and m.tag_calls[-1]=='free'; passed()
m=LyricMachine({'LYRICS':('a'*99+'\n')*700}); assert m.load()==1 and len(m.lines)==655 and m.lines[-1]==(FAR,'a'*99); passed()  # 64 KB
# A tag in LRC form (q2-deezer's synced lyrics): each stamped line at its stamp's whole seconds, as stock's
# .lrc parser keeps them, in time order, a line with two stamps twice; "[ar:...]" and the lines before the
# first stamp, and the unstamped ones after it, left out, and so is a stamp alone.
m=LyricMachine({'LYRICS':'[ar:Someone]\nIntro\n[00:12.50]Two\r\n[00:03]One\n[01:02.00][00:20.10]Both\nloose\n[00:30.00]\n'})
assert m.load()==1 and m.lines==[(3,'One'),(12,'Two'),(20,'Both'),(62,'Both')],m.lines; passed()
# Bracketed text that is no stamp leaves the lyrics plain.
m=LyricMachine({'LYRICS':'[Chorus]\nLa la\n[1:2]\n[00:61]x'}); assert m.load()==1
assert m.lines==[(FAR,'[Chorus]'),(FAR,'La la'),(FAR,'[1:2]'),(FAR,'[00:61]x')],m.lines; passed()

# Millisecond stamps and A2 word stamps ("<mm:ss.xx>" before a word): stock's list keeps whole seconds and
# the text without the word stamps, in millisecond order.
m=LyricMachine({'LYRICS':'[00:12.50]<00:12.50>Hel<00:12.90>lo <00:13.40>world<00:14.00>\n[00:15.05][00:40.00]<00:15.10>Twice\n[00:16]<00:16.00>\n'})
assert m.load()==1 and m.lines==[(12,'Hello world'),(15,'Twice'),(40,'Twice')],m.lines; passed()
m=LyricMachine({'LYRICS':'[00:01.999]a\n[00:01.5]b\n[00:01:25]c\n[00:01.012345]d\n'})
assert m.load()==1 and m.lines==[(1,'d'),(1,'c'),(1,'b'),(1,'a')],m.lines; passed()
m=LyricMachine({'LYRICS':'a<b>c <1:2> <00:61.00>x <00:01.00\n'}); assert m.load()==1 and m.lines==[(FAR,'a<b>c <1:2> <00:61.00>x <00:01.00')]; passed()
# Even spacing: no line keeps the spaces at its ends (ASCII's, no-break, ideographic, zero-width, a byte-order
# mark), and a blank one goes, an empty line between verses, a line of spaces, a stamp alone or CR CR LF's;
# lyrics that are all blank leave stock's result.
m=LyricMachine({'LYRICS':'One\r\r\nTwo\r\r\n\r\r\n\n\nThree\r\r\n'}); assert m.load()==1 and m.lines==[(FAR,'One'),(FAR,'Two'),(FAR,'Three')],m.lines; passed()
m=LyricMachine({'LYRICS':'  \t\n\u3000\n\u00a0x\u00a0 \n\u200b\n\ufeff  y  \v\n'}); assert m.load()==1 and m.lines==[(FAR,'x'),(FAR,'y')],m.lines; passed()
m=LyricMachine({'LYRICS':'[00:01.00]A\n[00:02.00]\n[00:03.00]  \u3000\n\n[00:04.00]  B  \n'}); assert m.load()==1 and m.lines==[(1,'A'),(4,'B')],m.lines; passed()
m=LyricMachine({'LYRICS':'[00:01.00] <00:01.00>Hi <00:01.50>there <00:02.00>\n'}); assert m.load()==1 and m.lines==[(1,'Hi there')]; passed()
m=LyricMachine({'LYRICS':' \n\r\n[00:02.00]\n'}); assert m.load()==-1 and not m.lines and m.tag_calls==['stock',('new','/p/A'),'pfree','free']; passed()

# A .lrc (stock's loader mocked: its fopen comes here, LYRIC_OPEN, then its parse) is read again, as a tag:
# its synced lines replace stock's whole seconds, word stamps cut out, blank lines gone, a UTF-8 mark at its
# start skipped; unsynced, stock's stay.
from build import LYRIC_OPEN
assert struct.unpack_from('<I',demo,fileoff(demo,LYRIC_OPEN[0]))[0]==jal(payload_syms['ringnav_lrc_open'])
lrc='\ufeff[ar:x]\n[00:01.20]<00:01.20>A<00:01.70>b\n[00:01.90]\n\n[00:00.50]  Zero\r\r\n'.encode()
m=LrcMachine(path='/mnt/mmc/a.lrc',files={'/mnt/mmc/a.lrc':lrc},lrc=[(1,'<00:01.20>A<00:01.70>b'),(1,' '),(0,'  Zero')])
assert m.load()==1 and m.lines==[(0,'Zero'),(1,'Ab')],m.lines; passed()
m=LrcMachine(path='/mnt/mmc/a.lrc',files={'/mnt/mmc/a.lrc':b'plain\nwords'},lrc=[(FAR,'plain'),(FAR,'words')])
assert m.load()==1 and m.lines==[(FAR,'plain'),(FAR,'words')]; passed()
# Stock's test of whether a .lrc is UTF-8 before it converts it from GB18030 (mclIsUtf8WithoutBOM) is
# ringnav_lrc_utf8's, over the file: stock's read 6 bytes from the first non-ASCII one and no 4-byte
# character, so an emoji, or a character starting 4 or 5 bytes on (Korean's one-syllable words), failed it.
m=LrcMachine(files={'/e':'[00:01.00]Hi 🎵\n'.encode(),'/q':'[00:01.00]Café da’s\n'.encode(),
                    '/k':'[00:01.00]나 는\n'.encode(),'/a':b'[00:01.00]plain\n',
                    '/g':'[00:01.00]你好\n'.encode('gb18030'),'/l':'[00:01.00]Café\n'.encode('latin-1')})
def is_utf8(path): return m.call(address=HOOKS['mclIsUtf8WithoutBOM'][0],args=(m.string(path),0,0,0),gap=0)
assert [is_utf8(p) for p in ('/e','/q','/k','/a','/g','/l','/none')]==[1,1,1,1,0,0,0]; passed()

# The lyrics page (lyrics.c, iPod). Each load sends its lines, milliseconds
# and word stamps, to the page; stock's rows (its builder mocked: a label a line, its text and lrc_time
# seconds, offset 0; its page init builds them too) become blank rows as high as their lines, LYRIC_SLOT for
# one row, which the list layout (mocked) stacks after a blank LYRIC_SLOT, each painted with its line; the
# page centres its playing line by its own clock, the player's whole seconds and time_now_ms. The canvas
# measures a character as half its font's pixels here.
SLOT=O['LYRIC_SLOT']; DIM,REST,LIT=(color_t(O[k]) for k in ('LYRIC_DIM','LYRIC_REST','LYRIC_LIT'))
class KaraokeMachine(LrcMachine):
    def __init__(self,tags={}):
        super().__init__(tags)
        self.k_inks=[]  # self.lrc: the page's scroll_lrc
        self.handlers[playing+12]='stock_playing'; self.handlers[0x53b67c]='k:rows'
        for n in ('widget_layout_children','widget_get_canvas','canvas_draw_text','canvas_measure_text'):
            self.handlers[syms[n]]='k:'+n
        self.handlers.pop(syms['mclGetPlayStatus']); self.word(PLAY_STATUS,2)
    def hook(self,u,address,size,unused):
        name=self.handlers.get(address,'')
        a,b,c,d=[u.reg_read(r) for r in REGS[:4]]; ret=0
        if name not in ('k:rows','k:widget_layout_children','k:widget_get_canvas','k:canvas_draw_text','k:canvas_measure_text'):
            return super().hook(u,address,size,unused)
        name=name[2:]
        if name=='rows': self.build()
        elif name=='widget_layout_children':  # list_view(x=X,y=Y,s=0): stacked from Y
            at=int(re.search(r'y=(\d+)',self.nodes[a]['children_layout'])[1])
            for k in self.nodes[a]['children']: self.word(k+O['W_Y'],at); at+=self.get(k+O['W_H'])
        elif name=='widget_get_canvas': ret=self.canvas
        elif name=='canvas_measure_text': u.reg_write(UC_MIPS_REG_F0,struct.unpack('<I',struct.pack('<f',c*self.font[1]/2))[0])
        elif name=='canvas_draw_text':
            self.k_inks.append((''.join(chr(self.get(b+4*j)) for j in range(c)),signed(d),signed(self.get(u.reg_read(UC_MIPS_REG_SP)+16)),
                              self.get(self.lcd+O['LCD_TEXT_COLOR']),self.font[1],self.clip,self.font[0]))
        self.returns(ret,clobber=True)
    def build(self):  # stock's rows: a 225 px label a line, 20 px high
        kids=[self.node('label',text=t,lrc_time=sec) for sec,t in self.lines]
        for k in kids: self.word(k+O['W_PARENT'],self.lrc); self.word(k+O['W_W'],225); self.word(k+O['W_H'],20)
        self.nodes[self.lrc]['children']=kids; self.word(self.lrc+O['SCROLL_Y'],0)
    def show(self,playtime=0,lrc=None,bar=False):  # Now Playing opened: stock's init builds the rows, then ringnav_playing
        self.playtime=playtime; self.lrc=lrc or self.node('scroll_view','scroll_lrc')  # lrc: AWTK reusing its memory
        self.word(self.lrc+O['W_W'],375); self.word(self.lrc+O['W_H'],178); self.build()
        self.slide=self.node('slide_view','slide_view',[self.lrc],value=1)
        self.slider=bar and self.node('slider','slider_play',max=225,value=playtime)  # bar: the progress bar
        kids=[self.slide]+[self.slider]*bool(bar)
        self.win=self.top=self.node('window','playing_page',kids); self.word(self.win+O['W_PARENT'],self.wm)
        assert self.call(address=playing,args=(self.win,7,0,0),gap=0)==0
        self.handlers[sleep_hook+12]='stock_sleep'; self.word(payload_syms['wheel_held'],1)
        return y(self)
    def rows(self): self.call(address=payload_syms['ringnav_lyric_rows'],args=(self.win,0,0,0),gap=0,clear=False); return y(self)
    def lyric_row(self,i): return self.nodes[self.lrc]['children'][i]
    def at_ms(self,ms=0): self.advance(ms,clear=False); return self.call(address=payload_syms['lyrics_now'],args=(0,0,0,0),gap=0,clear=False)
    def ink(self,i):  # each row's draws but the bold's (LYRIC_BOLD) a pixel right
        self.k_inks=[]; self.clip=(0,0,375,SLOT); self.paint(self.lyric_row(i),gap=0); return [x for x in self.k_inks if x[1]==16]
    def dirty(self): return [c[1] for c in self.calls if c[0]=='widget_invalidate_force' and c[1] in self.nodes[self.lrc]['children']]
def karaoke(lines=((5,'One'),(9,'Two two'),(12,'Three'),(20,'Four'),(30,'Five')),**kw):
    m=KaraokeMachine(**kw); m.lines=list(lines); return m
# The rows stock's init built turn blank rows the page's width, LYRIC_SLOT for a line of one row, line i's
# top (i + 1) slots down; with no load's table, the labels' (whole seconds, no word stamps). Before the
# first line the first sits in the middle, unlit, all LYRIC_REST; the playing line glides there on the page.
m=karaoke(); assert m.show(4)==0 and m.nodes[m.lrc]['children_layout']==f'list_view(x=0,y={SLOT},s=0)'
assert [(m.nodes[r]['text'],m.get(r+O['W_H']),m.get(r+O['W_W']),m.get(r+O['W_Y'])) for r in m.nodes[m.lrc]['children']]==[('',SLOT,375,(i+1)*SLOT) for i in range(5)]
assert [(x[0],x[3],x[6]) for x in m.ink(0)]==[('One',REST,'default')]; passed()  # the system font
assert settle(m)[-1]==0 and m.get(m.lrc+O['VIEW_CONTENT_H'])==4*SLOT+178; passed()  # the last line can reach the middle
m.playtime=5; assert settle(m)[-1]==0; m.playtime=9; ys=settle(m); assert ys[-1]==SLOT and 0<ys[0]<SLOT,ys; passed()
# Off the page it jumps, at stock's timer's pace (LYRIC_FOLLOW_MS); the wheel moves them a line a tick's
# worth (past a lone tick's nudge) and holds them, off the follow, until the page swipes away and back.
m.nodes[m.slide]['value']=0; m.playtime=12; assert loop(m)==SLOT and loop(m,ms=250)==2*SLOT
m.nodes[m.slide]['value']=1; loop(m)
loop(m,-28); loop(m,-28); m.word(payload_syms['wheel_held'],0); assert settle(m)[-1]==3*SLOT  # two ticks take over
m.word(payload_syms['wheel_held'],1); m.playtime=30; assert settle(m)[-1]==3*SLOT; passed()
m.nodes[m.slide]['value']=0; assert loop(m,ms=250)==3*SLOT; m.nodes[m.slide]['value']=1; assert settle(m)[-1]==3*SLOT; passed()
# Now Playing gone and opened again, they follow: the playing line.
f,ctx=m.handler(m.win,O['EVT_DESTROY']); m.call(address=f,args=(ctx,m.event,0,0),gap=0); m.show(30); assert settle(m)[-1]==4*SLOT; passed()
# Dark, the page in front follows at that pace too, by the whole second, reading no clock between.
m.byte(syms['g_backlight_status'],0); m.playtime=20; assert loop(m)==4*SLOT and loop(m,ms=250)==3*SLOT
m.byte(syms['g_backlight_status'],1); m.playtime=30; assert settle(m)[-1]==4*SLOT; passed()
# Another song starts at the top, and its first rows too; a refresh's rows for the same song keep the table
# and the place; a finger on the screen keeps them where they are.
m.word(O['MCL_POS'],2); m.playtime=0; assert loop(m)==0 and settle(m)[-1]==0 and m.rows()==0; passed()
m.playtime=12; assert settle(m)[-1]==2*SLOT and m.rows()==2*SLOT and settle(m)[-1]==2*SLOT; passed()
m.touch(); m.pressed=1; m.playtime=20; assert settle(m)[-1]==2*SLOT; m.pressed=0; assert settle(m)[-1]==3*SLOT; passed()  # a touch, then its press
# The clock: the first second seen puts it anywhere in that second (its middle, with a poll's slack);
# the next second narrows it to within a poll after that change; it never runs a poll past its second;
# paused it stays, and on Play goes on from there until the next second; a seek starts it again.
m=karaoke(); m.show(); POLL=250
m.playtime=8; assert m.at_ms()==8000+(999+POLL)//2 and m.at_ms(1000)==8999+POLL
m.playtime=9; assert m.at_ms()==9000+POLL//2 and m.at_ms(275)==9400
m.word(PLAY_STATUS,3); assert m.at_ms(500)==9400; m.word(PLAY_STATUS,2); assert m.at_ms()==9400 and m.at_ms(100)==9500
m.playtime=10; assert m.at_ms(10)==10000+POLL//2; m.playtime=60; assert m.at_ms(10)==60000+(999+POLL)//2; passed()
# The playing line, timed by the line alone (these lyrics have no word stamps), lit LYRIC_LIT whole as it
# starts, in the system font drawn three times a pixel apart: "Two two" one 34 px row (pitch 38) from x 16,
# centred in its slot. The other lines are LYRIC_REST; the clip comes back.
m=karaoke(); m.show(8); m.at_ms(); m.at_ms(1000); m.playtime=9; m.at_ms(); m.at_ms(275); loop(m,ms=0)  # 9400
assert m.ink(1)==[('Two two',16,12,LIT,34,(0,0,375,SLOT),'default')] and [x[1] for x in m.k_inks]==[16,17,18],m.k_inks
assert {x[3] for x in m.ink(0)+m.ink(2)}=={REST} and m.clip==(0,0,375,SLOT); passed()
m.advance(600,clear=False); loop(m,ms=0); assert [(x[3],x[5]) for x in m.ink(1)]==[(LIT,(0,0,375,SLOT))]; passed()
# Its rows repaint as the lit width moves, and the last line's as the next one starts.
m.calls=[]; loop(m); assert not m.dirty(); m.playtime=12; m.calls=[]; loop(m); assert m.dirty()[:2]==[m.lyric_row(1),m.lyric_row(2)]; passed()
# A line too wide for a row wraps at its last space, at the same 34 px (20 characters a row here, pitch 38),
# its row on the page as high as its rows plus the gap between lines (LYRIC_SLOT less a pitch), its text
# centred in it, two pixels less room for the bold; CJK breaks anywhere;
# past LYRIC_ROWS (4) rows the rest is cut.
m=karaoke([(10,'abcdefghi '*3+'abcdefghi'),(20,'字'*40),(30,'x'*60),(40,'One'),(50,'y'*150)]); m.show()
gap=SLOT-38; hs=[2*38+gap,2*38+gap,3*38+gap,SLOT,4*38+gap]
assert [m.get(m.lyric_row(i)+O['W_H']) for i in range(5)]==hs
assert [m.get(m.lyric_row(i)+O['W_Y']) for i in range(5)]==[SLOT+sum(hs[:i]) for i in range(5)]
def whole(i):  # its row at the top; each row's first draw
    m.word(m.lrc+O['SCROLL_Y'],m.get(m.lyric_row(i)+O['W_Y'])); return [x for x in m.ink(i) if x[1]==16]
assert [(x[0],x[2],x[4],x[6]) for x in whole(0)]==[('abcdefghi abcdefghi',12,34,'default'),('abcdefghi abcdefghi',50,34,'default')]
assert [(x[0],x[4],x[6]) for x in whole(1)]==[('字'*20,34,'default'),('字'*20,34,'default')] and [x[1] for x in m.k_inks]==[16,17,18]*2
assert [(len(x[0]),x[2]) for x in whole(2)]==[(20,12),(20,50),(20,88)] and [x[2] for x in whole(3)]==[12]
assert [len(x[0]) for x in whole(4)]==[20]*4; m.word(m.lrc+O['SCROLL_Y'],0); passed()
# The playing line is centred, however many rows it has: line 2's 135 px centre on the page's.
m.playtime=30; settle(m); off=SLOT+hs[0]+hs[1]-(178-hs[2])//2; assert y(m)==off; passed()  # C's division
# A row the page's edge cuts fades with the square of its share in view; out of view, or nearly, nothing.
def seen(i): top=SLOT+sum(hs[:i])-off; return max(0,min(top+hs[i],178)-max(top,0))
assert [seen(i) for i in range(5)]==[0,21,135,22,0]
assert [{x[3]>>24 for x in m.ink(i)} for i in range(5)]==[set(),{255*21*21//(97*97)},{255},{255*22*22//(SLOT*SLOT)},set()]; passed()
# Let go, the wheel leaves a row at the top, its lines all LYRIC_REST; Play/Pause held there moves nothing and opens
# the song menu, as anywhere on Now Playing.
SEEK='[00:05.00]One\n[00:09.70]'+'abcdefghi '*3+'abcdefghi\n[00:12.00]Three\n[00:20.00]Four\n'
def seek_page(status=2,tag=SEEK):
    m=karaoke([],tags={'LYRICS':tag}); m.load(); m.show(5,bar=True); m.word(PLAY_STATUS,status); settle(m); return m
def tone(m,i): return {x[3]&0xffffff for x in m.ink(i)}
m=seek_page(); assert y(m)==0 and tone(m,1)=={REST&0xffffff}
m.calls=[]; loop(m,-28); loop(m,-28); m.word(payload_syms['wheel_held'],0); ys=settle(m)
assert ys[-1] in [0]+[m.get(m.lyric_row(i)+O['W_Y']) for i in range(4)] and tone(m,1)=={REST&0xffffff},ys
assert long_play(m)==(True,0,[]) and song_menu(m); passed()
# Unsynced lyrics, or the art page, keep the song menu.
m=seek_page(tag='plain\nwords\n'); assert long_play(m)==(True,0,[]) and song_menu(m); passed()
m=seek_page(); m.nodes[m.slide]['value']=0; loop(m); assert long_play(m)==(True,0,[]) and song_menu(m); passed()
# With no memory for its table the page keeps stock's rows, their text and layout, and paints nothing over them.
m=karaoke(); m.mock('calloc@GLIBC_2.0'); m.fail_calloc=True; m.show(9)
assert [m.nodes[r]['text'] for r in m.nodes[m.lrc]['children']]==['One','Two two','Three','Four','Five']
assert 'children_layout' not in m.nodes[m.lrc]
assert m.ink(1)==[] and loop(m)==0 and m.ink(1)==[]; passed()
# Now Playing opened again in the last page's scroll view (AWTK's memory reused): its rows become the
# page's the same way, no stock text left.
m=karaoke(); m.show(9); f,ctx=m.handler(m.win,O['EVT_DESTROY']); m.call(address=f,args=(ctx,m.event,0,0),gap=0)
m.show(9,lrc=m.lrc)
assert {m.nodes[r]['text'] for r in m.nodes[m.lrc]['children']}=={''} and [x[3] for x in m.ink(1)]; passed()
# A load's table: its milliseconds and word stamps light each word as it is sung, stamp to stamp ("Hello
# world" 187 px, "Hel" 51, "Hello " 102), the last word at the sung pace (LYRIC_UNIT_MS a letter,
# LYRIC_MIN_MS at least); a line without word stamps lights whole; the page takes the table for the rows
# built from those lines, before them or after, and never for others: those get the labels' table.
tag='[00:12.50]<00:12.50>Hel<00:12.90>lo <00:13.40>world\n[00:15.00]Next\n'
def lit(m): return m.ink(0)[-1][5][2]-16
def at13125(m): m.at_ms(); m.at_ms(275); m.playtime=13; m.at_ms(); loop(m,ms=0)
m=karaoke([],tags={'LYRICS':tag}); m.load(); m.show(12); at13125(m); assert lit(m)==51+51*225//500
m.advance(675,clear=False); loop(m,ms=0); assert lit(m)==102+85*400//800; passed()  # 800 ms: "world" is 450
# Its row repaints as the lit width moves, at most every LYRIC_PAINT_MS (66 ms): 33 passes 8 ms apart, at
# the first pass past each, 3 times (it moved on most).
m.calls=[]; [loop(m) for _ in range(33)]; assert m.dirty().count(m.lyric_row(0))==3,m.dirty(); passed()
m.playtime=15; loop(m,ms=0); assert [(x[0],x[3],x[5]) for x in m.ink(1)]==[('Next',LIT,(0,0,375,SLOT))]; passed()
m=karaoke([(12,'Hello world'),(15,'Next')],tags={'LYRICS':tag}); m.show(12); m.load(); at13125(m); assert lit(m)==51+51*225//500; passed()
m=karaoke([],tags={'LYRICS':tag}); m.load(); m.lines=[(12,'Hello world'),(15,'Nest')]; m.show(12); at13125(m)
assert [x[3] for x in m.ink(0)]==[LIT]; passed()  # from 12 s, 900 ms: all sung
# Spaces trimmed from a line's ends take its word stamps with them: "Hi " is 51 px, "Hi there" 136, its last
# stamp at its end.
m=karaoke([],tags={'LYRICS':'[00:13.00] <00:13.00>Hi <00:13.50>there <00:14.00>\n[00:15.00]Next\n'}); m.load(); m.show(12)
at13125(m); assert lit(m)==51*125//500; m.advance(625,clear=False); loop(m,ms=0); assert lit(m)==51+85*250//500; passed()
# Now Playing's lyrics page in stock's centred column: a tap on it, a touch that lifts within TAP_PX (10) of where
# it came down, puts the lyrics full screen: stock's column (slide_view_view, 80 in, 225 wide) goes over the
# page's other widgets, black and the window's width, its slide_view down to the page dots, and the lines wrap
# at the new width (lyrics_fit: 20 characters a row here, 11 in the column), back on the playing line, centred
# in the taller view. A tap, Return, the slide_view taking a swipe (its abort), another page or another window
# once it is open bring the column back, in its place before the progress bar; not the full-screen art
# Enlarged Album Art opened, closing this pass. A swipe or a drag is no tap, no lyrics nothing to show.
class CentredMachine(KaraokeMachine):
    def __init__(self):
        super().__init__(); self.restack=True
        for n in ('widget_layout','widget_index_of'): self.handlers[syms[n]]='c:'+n
    def hook(self,u,address,size,unused):
        name=self.handlers.get(address,'')
        if not name.startswith('c:'): return super().hook(u,address,size,unused)
        a=u.reg_read(REGS[0]); ret=0
        if name=='c:widget_layout':  # the column's: the lyrics take its slide's size, 20 px short (tools/ipod.py),
            assert a==self.col       # and the scroll view's relayout clamps their offset (to the top here)
            self.word(self.lrc+O['W_W'],self.get(self.slide+O['W_W'])); self.word(self.lrc+O['W_H'],self.get(self.slide+O['W_H'])-20)
            self.word(self.lrc+O['SCROLL_Y'],0)
        else: ret=self.nodes[self.win]['children'].index(a)
        self.returns(ret,clobber=True)
    def show(self,playtime=0,lrc=None,slide='slide_view'):  # slide: the slide_view's name (another: a page without one); stock's page: the title, the column (its slide_view and dots), the bar
        self.playtime=playtime; self.lrc=self.node('scroll_view','scroll_lrc'); self.build()
        self.lyric=self.node('view','view_lyric',[self.node('list_view','view_lrc',[self.lrc])]); self.word(self.lrc+O['W_PARENT'],self.nodes[self.lyric]['children'][0])
        self.slide=self.node('slide_view',slide,[self.lyric],value=1)
        self.dots=self.node('slide_indicator','slide_indicator1'); self.word(self.dots+O['W_Y'],270)
        self.col=self.node('view','slide_view_view',[self.slide,self.dots]); self.word(self.slide+O['W_PARENT'],self.col)
        self.bar=self.node('slider','slider_play')
        self.win=self.top=self.node('window','playing_page',[self.node('hscroll_label','scrlabel_title'),self.col,self.bar])
        for w,box in ((self.win,(0,30,375,290)),(self.col,(80,0,225,290)),(self.slide,(0,0,225,198)),(self.lrc,(0,0,225,178))):
            for k,v in zip(('W_X','W_Y','W_W','W_H'),box): self.word(w+O[k],v)
        self.word(self.win+O['W_PARENT'],self.wm); self.stack=[self.win]
        assert self.call(address=playing,args=(self.win,7,0,0),gap=0)==0
        self.handlers[sleep_hook+12]='stock_sleep'; self.word(payload_syms['wheel_held'],1)
    def touch(self,kind,x=150,y=100):  # a pointer event on the lyrics page: its handler's answer
        f,ctx=self.handler(self.lyric,O[kind]); ev=self.alloc(0x20)
        for k,v in (('EVENT_TYPE',O[kind]),('EVENT_X',x),('EVENT_Y',y)): self.word(ev+O[k],v)
        r=self.call(address=f,args=(ctx,ev,0,0),gap=0,clear=False)
        assert r==0,(kind,r)  # never STOP: the slide_view's grab, and its swipe from the first move
        return r
    def tap(self,x=150,y=100,dx=0,dy=0):  # a finger down and up, a UI loop pass with each: no drag of the lines
        self.touch('EVT_POINTER_DOWN',x,y); self.pressed=1; loop(self)
        self.touch('EVT_POINTER_UP_BEFORE',x+dx,y+dy); self.pressed=0; loop(self)
    def full(self):  # the column's place, x and width, its slide_view's size and background, the rows' width
        return (self.nodes[self.win]['children'].index(self.col),self.get(self.col+O['W_X']),self.get(self.col+O['W_W']),
                self.get(self.slide+O['W_W']),self.get(self.slide+O['W_H']),self.nodes[self.col].get('style:normal:bg_color'),
                {self.get(r+O['W_W']) for r in self.nodes[self.lrc]['children']})
COLUMN,FULL=(1,80,225,225,198,'#00000000',{225}),(3,0,375,375,270,'#000000',{375})  # last: past the visualizer's Halo art too
def centred(lines=((5,'x'*15),(9,'Two two'),(12,'Three')),playtime=9,**kw):
    m=CentredMachine(**kw); m.lines=list(lines); m.show(playtime); return m
m=centred(); assert m.full()[1:3]==(80,225) and m.get(m.lyric_row(0)+O['W_H'])==2*38+SLOT-38  # two rows in the column
assert settle(m)[-1]==centre_of(m,1,178); loop(m,-56); m.word(payload_syms['wheel_held'],0); held=settle(m)[-1]  # the wheel holds them
m.tap(dx=8,dy=-8); assert m.full()==FULL,m.full()
assert m.get(m.lyric_row(0)+O['W_H'])==SLOT and settle(m)[-1]==centre_of(m,1,250)!=held; passed()  # one row; the playing line
m.tap(); assert m.full()==COLUMN and settle(m)[-1]==centre_of(m,1,178); passed()  # another tap: back
for end in ('return','abort','page'):
    m=centred(); m.tap(); assert m.full()==FULL,end
    if end=='return': assert m.call(O['KEY_RETURN'],gap=50)==11  # Return stays on the page
    elif end=='abort': m.touch('EVT_POINTER_DOWN'); m.pressed=1; m.touch('EVT_POINTER_ABORT',175,100); m.pressed=0  # the slide_view's, past the box
    else: m.nodes[m.slide]['value']=2; loop(m)
    assert m.full()==COLUMN,end; passed()
# Another window over the page leaves them full screen; a swipe the slide_view took (its abort)
# that comes back to where it began is no tap at the lift.
m=centred(); m.tap(); m.top=m.node('window','home_page'); loop(m); m.top=m.win; loop(m); assert m.full()==FULL
m.touch('EVT_POINTER_DOWN'); m.pressed=1; m.touch('EVT_POINTER_ABORT',220,100)
m.touch('EVT_POINTER_UP_BEFORE'); m.pressed=0; assert m.full()==COLUMN; passed()
for dx,dy in ((70,0),(0,40),(41,0),(0,11)):  # a swipe, a drag of the lines, past TAP_PX: the column untouched
    m=centred(); m.tap(dx=dx,dy=dy); assert m.full()[:6]==COLUMN[:5]+(None,),(dx,dy,m.full()); passed()
m=centred(lines=()); m.tap(); assert m.full()[:6]==COLUMN[:5]+(None,),m.full(); passed()  # no lyrics
# Both layouts' lyrics take np_lyric_touch.
for on in ('1',):
    m=centred(); want=[(O[k],payload_syms['np_lyric_touch'],0) for k in ('EVT_POINTER_DOWN','EVT_POINTER_UP_BEFORE','EVT_POINTER_ABORT')]
    assert m.nodes[m.lyric].get('handlers',[])==want,(on,m.nodes[m.lyric].get('handlers')); passed()
# The iPod page: its column, under the 40 px top row and over the bar, takes the whole window, the
# dots NP_FULL_FOOT above its foot and view_lrc from the top to 20 px above them, both by their self_layout; a tap,
# or Return, puts it all back.
def ipod_full():
    m=centred(); view=m.nodes[m.lyric]['children'][0]
    for w,box in ((m.col,(0,40,375,192)),(m.slide,(0,0,375,186)),(view,(0,0,375,178))):
        for k,v in zip(('W_X','W_Y','W_W','W_H'),box): m.word(w+O[k],v)
    m.word(m.dots+O['W_Y'],182); return m,view
for end in ('tap','return'):
    m,view=ipod_full(); m.tap()
    assert where(m,view)==((3,0,375,375,270,'#000000'),[0,290],('0','270','100%','10'),('0','0','100%','-20')),where(m,view)
    if end=='tap': m.tap()
    else: assert m.call(O['KEY_RETURN'],gap=50)==11
    assert where(m,view)==((1,0,375,375,186,'#00000000'),[40,192],('0','182','100%','10'),('0','0','100%','178')),where(m,view); passed()
# A tap goes full screen however long the finger stayed down, and another, wherever it lands, brings the column back
# with the song where it was. A touch the slide_view or scroll_lrc took (its abort) or a lift out of the box is no
# tap, and one they took in full screen ends it.
def tap_line(m,y=160,dy=0,abort=False,ms=0,dx=0):
    m.calls=[]; m.touch('EVT_POINTER_DOWN',150,y); m.pressed=1; loop(m)
    if abort: m.touch('EVT_POINTER_ABORT',150+dx,y+dy)  # where the finger is
    if ms: m.advance(ms,clear=False)
    m.touch('EVT_POINTER_UP_BEFORE',150+dx,y+dy); m.pressed=0; loop(m); return moves(m)
for on in ('1',):
    m=centred(); settle(m)
    for kw in ({'dx':11,'abort':True},{'dy':10,'abort':True},{'dy':40},{'dx':-25}):
        assert tap_line(m,**kw)==[] and not full_on(m),kw
    assert tap_line(m,ms=O['RATE_HOLD_MS'])==[] and full_on(m); settle(m); passed()  # a long press is a tap
    assert tap_line(m)==[] and not full_on(m); passed()  # on a line: the column back, no seek
    m.tap(); settle(m); assert full_on(m)
    assert tap_line(m,dy=10,abort=True)==[] and not full_on(m); passed()  # the lines' drag ends it
    m.tap(); settle(m); assert full_on(m)
    assert tap_line(m,dx=11,abort=True)==[] and not full_on(m); passed()  # the slide_view's swipe ends it
# Unsynced lines: full screen and back as any lyrics.
m=centred(lines=((FAR,'x'*15),(FAR,'Two two'),(FAR,'Three'))); settle(m); m.tap(); settle(m); assert full_on(m)
assert tap_line(m)==[] and not full_on(m); passed()
# A page without stock's slide_view (a layout of its own) has no column: a tap on its lyrics leaves
# everything as it was, where np_full read the column off a NULL slide_view (W_PARENT at 0x48).
m=CentredMachine(); m.lines=[(5,'x'*15),(9,'Two two'),(12,'Three')]; m.show(9,slide='pages')
m.tap(); assert m.full()[:6]==COLUMN[:5]+(None,),m.full()
m.tap(); assert m.full()[:6]==COLUMN[:5]+(None,),m.full(); passed()
# Download Album Lyrics (onlinematch.c ringnav_playermore): after stock's 8 ⋯ rows (its init mocked), one
# more in stock's row widgets and 20 px label, under Download Cover & Lyrics (PLAYMORE_ROWS' kind 4), its
# button unnamed so stock's row click (an atoi of the name) never sees it; only for a playing song on the
# card with an album. A press asks for Wi-Fi first, copies the album's tracks off stock's records (a CUE
# track left out) and starts the worker; the row shows its progress, a press while it runs cancels, the
# page's end leaves it running, and the timer joins it and toasts the summary. USB storage stops it quietly.
# The job's own steps are test/peq.py's album_check.
assert [m.get(O['PLAYMORE_ROWS']+4*i) for i in range(O['PLAYMORE_COUNT'])]==[2,3,4,5,6,7,0,1]  # Download Cover & Lyrics third
m=AlbumLyricsMachine(); kids=m.more(); row=kids[3]
assert len(kids)==9 and [k for k in kids if k!=row]==m.stock and m.nodes[row]['style']=='s_listitem_black'
button=m.nodes[row]['children'][0]; icon,label=m.nodes[button]['children']
assert m.nodes[button]['style']=='s_btn_listitem' and not m.nodes[button].get('name')
assert [m.get(button+O[k]) for k in ('W_X','W_Y','W_W','W_H')]==[20,0,335,70]
assert m.nodes[icon]['image']=='player_onlinesearch' and [m.get(icon+O[k]) for k in ('W_X','W_W','W_H')]==[10,52,70]
assert m.nodes[label]['style']=='s_scrlabel_white24l' and m.nodes[label]['text']=='Download Album Lyrics'
assert [m.get(label+O[k]) for k in ('W_X','W_W','W_H')]==[72,253,70]; passed()
m=AlbumLyricsMachine(cls=0xf1); assert len(m.more())==8; passed()  # an online queue: stock's rows alone
for off,v in (('REC_TYPE',4),('REC_ALBUM',0),('REC_PATH',0)):  # a folder, no album tag, no path
    m=AlbumLyricsMachine(); m.word(m.playing()+O[off],v); assert len(m.more())==8,off; passed()
m=AlbumLyricsMachine(); m.word(m.playing()+O['REC_PATH'],m.string('http://x/y')); assert len(m.more())==9; passed()
m=AlbumLyricsMachine(); assert len(m.more(7))==7; passed()  # not stock's rows: left as they are
m,label,press=album_lyrics_page()
m.wifi=-1; press(); assert m.toasts[-1][3]=='Connect to Wi-Fi first' and not m.threads; m.wifi=3
press(); assert len(m.threads)==1 and m.nodes[label]['text']=='Downloading 1 of 2'
worker,arg=m.threads[-1]; press(); assert len(m.threads)==1  # a second press: cancelling, no second job
assert m.nodes[label]['text']=='Cancelling…'; passed()
m,label,press=album_lyrics_page(); press(); worker,arg=m.threads[-1]
m.advance(500,clear=False); assert ('reset_poweroptions_timer',1,1,0) in [c[:4] for c in m.calls] and m.nodes[label]['text']=='Downloading 1 of 2'
f,ctx=m.handler(label,O['EVT_DESTROY']); m.call(address=f,args=(ctx,m.event,0,0),gap=0)  # the page closes: the job goes on
m.missing=False; assert m.call(address=worker,args=(arg,0,0,0),gap=0,count=5_000_000)==0
assert m.accessed==['/p/T1','/p/T1.lrc','/p/T2','/p/T2.lrc'],m.accessed  # each song's own .lrc found: none fetched
n=len(m.toasts); m.advance(500,clear=False)
assert len(m.toasts)==n+1 and m.toasts[-1][3]=='Album lyrics: 2 already had lyrics' and m.joins==[77]; passed()
press_count=len(m.threads); m.advance(1000); assert len(m.threads)==press_count and len(m.toasts)==n+1; passed()  # the timer has ended
m,label,press=album_lyrics_page(); press(); worker,arg=m.threads[-1]; press()  # cancelled before its first song
assert m.call(address=worker,args=(arg,0,0,0),gap=0,count=5_000_000)==0 and not m.accessed
m.advance(500,clear=False); assert m.toasts[-1][3]=='Cancelled' and m.nodes[label]['text']=='Download Album Lyrics'; passed()
m,label,press=album_lyrics_page(); press(); worker,arg=m.threads[-1]; n=len(m.toasts)
assert m.call(address=payload_syms['album_lyrics_stop'],args=(0,0,0,0),gap=0)==0 and m.joins==[77]  # USB storage: joined first
m.advance(500,clear=False); assert len(m.toasts)==n and m.nodes[label]['text']=='Download Album Lyrics'; passed()
m.found=[]; press(); assert m.toasts[-1][3]=='No album songs on the card' and len(m.threads)==1; passed()

# Sparse populated initials: one destination per sustained tick, both directions, utilities
# and wrap edges. Album and Artist share article handling; nonalphabetical sorts stay single-step.
m=CoverflowMachine(albums=8)
for r,name in zip(m.albums,['Apple One','The Apple','Dawn','Dusk','Zulu','9 Lives','-Noise','Été']):
    m.word(r+O['REC_ALBUM'],m.string(name))
m.open()
assert cf_jump(m,0,1)==(2,ord('D')) and cf_jump(m,3,-1)==(3,ord('A'))
assert cf_jump(m,2,-1)==(2,ord('A')) and cf_jump(m,4,1)==(1,ord('#'))
assert cf_jump(m,5,1)==(2,ord('É')) and cf_jump(m,7,1)==(1,0)
assert cf_jump(m,0,-1)==(1,0) and cf_jump(m,1,-1)==(2,0)
assert cf_jump(m,8,1)==(1,0) and cf_jump(m,9,1)==(1,0); passed()
# Unicode punctuation/numbers and missing names share #; letters retain their codepoints.
for name,want in (('١ Song',ord('#')),('० Song',ord('#')),('-Song',ord('#')),('',ord('#')),
                  ('Жизнь',ord('Ж')),('東京',ord('東')),('Ａ Song',ord('Ａ')),('Ｂ Song',ord('Ｂ')),
                  ('Ⰰ Song',ord('Ⰰ'))):
    m=CoverflowMachine(albums=2)
    m.word(m.albums[1]+O['REC_ALBUM'],m.string(name)); m.open()
    assert cf_jump(m,0,1)==(1,want); passed()
m=CoverflowMachine(albums=2); m.word(m.albums[1]+O['REC_ALBUM'],m.string('Unknown Album'))
m.word(m.albums[1]+O['REC_ID'],0xffffffff); m.open(); assert cf_jump(m,0,1)==(1,ord('#')); passed()
# Cover Flow's wheel step is its own kind, as the carousel's.
m=CoverflowMachine(albums=3); m.open(); step_ticks(m,m.slide,(0,200,8),(50,120,8))
set_motion(m,'coverflow_step',250,2); set_motion(m,'coverflow_step_fast',170,4); set_motion(m,'step',90,1)
step_ticks(m,m.slide,(500,250,2),(50,170,4)); passed()
# Coverflow owns both halves of a wheel tick: the stock press filter runs, then stops before
# native focus navigation can move the Artists list underneath; release still moves the covers.
m=CoverflowMachine(albums=3)
for page,want in (('localclass_page',0),('coverflow_page',11)):
    if page=='coverflow_page': m.open()
    else: m.top=m.node('window',page)
    for key in (O['KEY_PREV'],O['KEY_NEXT'],O['KEY_CENTER']):
        ret=m.call(key,address=HOOKS['on_wm_keydown_before_fun'][0],
                   event_type=O['EVT_KEY_DOWN_BEFORE'],gap=0)
        assert ret==(want if key!=O['KEY_CENTER'] else 0)
        assert any(c[0]=='reset_poweroptions_timer' for c in m.calls)
assert m.call()==11; m.advance(300); assert m.get(m.slide+O['SLIDE_INDEX'])==1; passed()

# Native delivery also reaches the old focused widget after the before-filter. Stop every
# wheel-key phase at the covered page/child, before its handler or native vtable can navigate.
m=CoverflowMachine(); under=m.node('window','artistinfo_page'); row=m.node('list_item')
m.word(row+O['W_PARENT'],under); m.word(under+O['W_PARENT'],m.wm); m.open()
m.word(m.page+O['W_PARENT'],m.wm)
for typ in (O['EVT_KEY_DOWN'],0x111,O['EVT_KEY_DOWN_BEFORE'],O['EVT_KEY_UP'],O['EVT_KEY_UP_BEFORE']):
    for target in (under,row):
        for key in (O['KEY_PREV'],O['KEY_NEXT']):
            assert m.call(key,address=HOOKS['widget_dispatch'][0],args=(target,m.event,0,0),event_type=typ,gap=0)==11
            assert not m.dispatched()
for target in (m.page,m.slide,m.wm):
    assert m.call(address=HOOKS['widget_dispatch'][0],args=(target,m.event,0,0),event_type=O['EVT_KEY_DOWN'],gap=0)==0
    assert m.dispatched()
for key in (O['KEY_CENTER'],O['KEY_RETURN']):
    assert m.call(key,address=HOOKS['widget_dispatch'][0],args=(row,m.event,0,0),event_type=O['EVT_KEY_UP'],gap=0)==0
    assert m.dispatched()
# Execute stock's dispatch-then-vtable keydown helper (0x672bf8), with the native navigation
# callback replaced by a recorded service; STOP must prevent it from running at all.
m.handlers[0x67af24]='reset_poweroptions_timer'
assert m.call(address=0x672bf8,args=(row,m.event,0,0),event_type=O['EVT_KEY_DOWN'],gap=0)==11
assert not m.dispatched() and not any(c[0]=='reset_poweroptions_timer' for c in m.calls)
m.top=under
assert m.call(address=0x672bf8,args=(row,m.event,0,0),event_type=O['EVT_KEY_DOWN'],gap=0)==0
assert m.dispatched() and any(c[0]=='reset_poweroptions_timer' for c in m.calls)
# The artist page on top: the Artists list under it gets no wheel key either.
artists=m.node('window','localclass_page'); m.word(artists+O['W_PARENT'],m.wm)
low=m.node('list_item'); m.word(low+O['W_PARENT'],artists)
for key in (O['KEY_PREV'],O['KEY_NEXT']):
    assert m.call(key,address=HOOKS['widget_dispatch'][0],args=(low,m.event,0,0),event_type=O['EVT_KEY_DOWN'],gap=0)==11
    assert not m.dispatched()
passed()

# Ticks (the covers' wheel when the thumb isn't on): slow steps stay precise. Continuous 50ms ticks cross Coverflow's 700ms threshold and jump groups.
m=CoverflowMachine(albums=19)
for r,name in zip(m.albums,['A1','A2','A3','D1','D2','D3']+[f'G{i}' for i in range(1,12)]+['Z1','Z2']): m.word(r+O['REC_ALBUM'],m.string(name))
m.open()
stride=m.call(address=syms['slide_menu_item_width'],args=(m.slide,0,0,0),gap=0)+m.get(m.slide+O['SLIDE_SPACER'])
for _ in range(14): assert m.call(gap=50)==11
assert m.get(m.slide+O['SLIDE_INDEX'])==0 and slide(m,m.slide)[2]==-14*stride
assert m.call(gap=50)==11
assert slide(m,m.slide)[2]==-17*stride  # intended index 14 jumps to Z at 17
m.paint(m.slide,gap=0); assert any(t['text']=='Z' for t in m.letters)
a=slide(m,m.slide)[0]
m.advance(400); assert m.get(m.slide+O['SLIDE_INDEX'])==17
m.paint(m.slide,gap=0); assert not any(t['text']=='Z' for t in m.letters)
assert m.call(O['KEY_PREV'],gap=50)==11  # reversal resets sustained scrolling
m.advance(200); assert m.get(m.slide+O['SLIDE_INDEX'])==16; passed()
# A reversal while moving reuses the animator and returns to the adjacent live cover.
m=CoverflowMachine(albums=10); m.open(); m.call(gap=0); m.call(gap=20)
a=slide(m,m.slide)[0]; assert m.call(O['KEY_PREV'],gap=20)==11 and slide(m,m.slide)[0]==a
m.advance(300); assert m.get(m.slide+O['SLIDE_INDEX'])==0; passed()
# Single stops through the wrap and back, even with a sustained run: the library has no cards after
# its albums (its Sort and Refresh are Display settings' rows).
m=CoverflowMachine(albums=3); m.open()
for expected in (1,2,0):
    assert m.call(gap=50)==11; m.advance(200)
    assert m.get(m.slide+O['SLIDE_INDEX'])==expected
for expected in (2,1,0):
    assert m.call(O['KEY_PREV'],gap=50)==11; m.advance(200)
    assert m.get(m.slide+O['SLIDE_INDEX'])==expected
passed()

# The Home card is index 2 of seven; its click opens coverflow_page with every album as a cover
# and nothing after them, the wheel steps the stock slide_menu and centre confirms the cover.
m=CoverflowMachine(); page=m.open()
assert m.nodes[page]['name']=='coverflow_page' and m.slide and not m.threads
covers=m.nodes[m.slide]['children']; assert len(covers)==3
assert all(m.nodes[c]['image'].startswith('file:///mnt/mmc/.coverflow/') for c in covers)
assert 'Album 0' in m.texts(); passed()
m.press(3); assert m.hold()==11 and m.nodes[m.title]['text']=='Album 0'
f,ctx=m.handler(m.back,O['EVT_CLICK']); m.call(O['KEY_RETURN'],address=f,args=(ctx,m.event,0,0),gap=0)
assert m.top==page and m.release()==0; passed()
# Covers step like Home: fast ticks retarget one animator, never stock next/previous, whose
# scroll_to orphans the running animator.
assert m.call(gap=0)==11; a,_,to,dur=slide(m,m.slide); assert to<0 and dur==200
assert m.call(gap=20)==11 and slide(m,m.slide)[0]==a and slide(m,m.slide)[2:]==(2*to,120)
m.advance(300); assert m.get(m.slide+O['SLIDE_INDEX'])==2 and not m.slides and not m.get(m.slide+O['SLIDE_OFFSET'])
assert m.call(O['KEY_PREV'],gap=20)==11 and slide(m,m.slide)[2]==-to; m.advance(300)
assert m.get(m.slide+O['SLIDE_INDEX'])==1 and not m.slides
assert not any(c[0].startswith('slide_menu_scroll_to_') for c in m.calls)
m.clicks=[]; m.word(m.slide+O['SLIDE_INDEX'],1); assert m.confirm()==11 and m.clicks==[covers[1]]; passed()
m.clicks=[]; assert Machine.release(m)==11 and Machine.release(m,100)==0 and m.screens==[0] and not m.clicks; passed()
# The cover's click queries its tracks (staging restored) and lists them; a track hands playing_page
# our deque with its index as an album queue (class 0xff10, mode 2) and the album for stock resume;
# a missing file refuses.
m.byte(syms['g_backlight_status'],1); f,ctx=m.handler(covers[1],O['EVT_CLICK'])
assert m.call(address=f,args=(ctx,m.event,0,0),gap=0)==0; m.advance(0)
assert m.query[:2]==('getMusicByAlbum','Album 1') and m.names(m.get(syms['tools_pdeq_directory']))==['staged']
rows=[w for w in m.nodes if m.nodes[w]['type']=='list_item' and m.alive(w)]; assert len(rows)==2
assert not m.nodes[m.get(m.slide+O['W_PARENT'])]['visible']
f,ctx=m.handler(rows[1],O['EVT_CLICK']); m.call(address=f,args=(ctx,m.event,0,0),gap=0)
assert len(m.plays)==1 and m.plays[0][0]=='playing_page' and m.plays[0][2:]==(1,0xff10,2)
assert m.text(syms['g_memory_info']+0x611)=='Album 1' and m.u.mem_read(syms['g_memory_info']+0x60d,1)==b'\0'
dq=m.plays[-1][1]&0xffffffff; assert m.names(dq)==['T1','T2']; passed()
m.missing=True; m.call(address=f,args=(ctx,m.event,0,0),gap=0); assert len(m.plays)==1 and 'Storage unavailable' in m.texts(); passed()
# Return: tracks -> covers on the same album, covers -> Home.
assert m.key()==11 and m.nodes[m.get(m.slide+O['W_PARENT'])]['visible'] and m.get(m.slide+O['SLIDE_INDEX'])==1 and not m.homes
assert m.key(O['KEY_NEXT'])==0 and m.key()==11 and m.homes==1; passed()
# The album list outlives the page: a reopen queries nothing until one of the songtable writers runs.
m=CoverflowMachine(); m.open(); m.close(); m.calls=[]
m.open(); assert not m.queried() and len(m.nodes[m.slide]['children'])==3; m.close(); passed()
for writer in WRITERS:
    m.rescan(writer); m.calls=[]; m.open(); assert m.queried()==1; m.close()
    m.calls=[]; m.open(); assert not m.queried(); m.close(); passed()
# Update Library while the dialog's count reads songtable on its own connection: stock's
# scanAllMusicFile and toolsInitDatabase run on a real SQLite file. The scan's thread waits for the
# count, so the drop commits and the scan runs. Back ends the wait and the scan: no drop is tried.
with tempfile.TemporaryDirectory() as directory:
    path=str(pathlib.Path(directory)/'database.db'); disk=sqlite3.connect(path)
    disk.execute('create table songtable(id INTEGER PRIMARY KEY AUTOINCREMENT,filename)')
    disk.executemany('insert into songtable(filename) values(?)',[(f'{i}.flac',) for i in range(1000)]); disk.commit(); disk.close()
    for back in (1,0):
        m=ScanLockMachine(path=path); msg_win(m,'Updating No.0'); assert len(m.threads)==1  # the message screen's msg_count, its thread not yet run
        m.reading=sqlite3.connect(path,timeout=0).execute('select id from songtable'); m.reading.fetchone()  # its read lock
        m.byte(STOP,back)  # toolsStopUpdateMusic's flag
        m.call(address=HOOKS['scanAllMusicFile'][0],args=(m.string('/mnt/mmc'),1,0,0),gap=0); m.reading.close()
        ran=[c[0] for c in m.calls if c[0].startswith('tools') or c[0]=='usleep']
        assert ran==([] if back else ['usleep','toolsClearDbCount','toolsLoadAllFile','toolsUpdateDbTable']),(ran,m.sqls)
        assert m.sqls if not back else not m.sqls,m.sqls
        assert m.db.execute('select count(*) from songtable').fetchone()[0]==(1000 if back else 0); m.db.close()  # kept, or made again
passed()
# Albums without art start the thread behind a progress screen; destroy joins it and drops the poll.
m=CoverflowMachine(cached=False); page=m.open()
assert len(m.threads)==1 and m.timers and any((t or '').startswith('Preparing artwork') for t in m.texts()) and 'Cancel' in m.texts()
f,ctx=m.handler(page,O['EVT_DESTROY']); m.freed=0; assert m.call(address=f,args=(ctx,m.event,0,0),gap=0)==0
assert m.joins==[77] and not m.timers and m.freed==4; passed()  # three job paths and the job array
# An open lists the cover folder once and asks for no album's file: with the dentry cache cold, exFAT
# scans the folder for each name looked up. An album is built when its "<key>.jpg" (a cover or a
# "no art" marker) isn't listed: a .tmp, the folder's own files and a gone album's cover don't
# count, nor does a name spelt in upper case or an album's .half; the folder is made before it is
# listed, so a fresh one lists empty; the list is freed. Also once the list has grown; with no memory
# for the list, or no folder to read, nothing is built and the page opens.
unbuilt=[f'/mnt/mmc/a{i}.flac' for i in (1,3,4)]
m,built=cover_open(lambda n:['.','..',n[0],'album',n[2],n[3]+'.tmp','building','0badf00d.jpg',n[1]+'.half',n[4][:8].upper()+'.jpg'])
assert m.cover_names[4][:8]!=m.cover_names[4][:8].upper()  # a4's key has a hex letter, so its upper-case name differs
assert built==unbuilt and len(m.threads)==1 and not [c for c in m.calls if c[0]=='access']
assert [m.text(c[1]) for c in m.calls if c[0]=='opendir@GLIBC_2.0']==['/mnt/mmc/.coverflow']
k=[(c[0],m.text(c[1])) for c in m.calls if c[0] in ('mkdir','opendir@GLIBC_2.0')]
assert k.index(('mkdir','/mnt/mmc/.coverflow'))<k.index(('opendir@GLIBC_2.0','/mnt/mmc/.coverflow'))
assert ('calloc',1024,4) in [c[:3] for c in m.calls] and 4096 not in m.live.values(); passed()  # the keys, freed
m,built=cover_open(None); assert not built and not m.threads and m.nodes[m.page]['name']=='coverflow_page'; passed()
gone=[f'{k:08x}.jpg' for k in range(1,1100)]  # enough that the list grows
m,built=cover_open(lambda n:gone+[n[0],n[2]],budget=5_000_000); assert built==unbuilt and m.resized; passed()
m,built=cover_open(lambda n:gone+[n[0],n[2]],budget=5_000_000,fail_realloc=True)
assert not built and not m.threads and m.nodes[m.page]['name']=='coverflow_page'; passed()
# Tracks list and play in album order (disc, track, then path, then CUE start), named without
# their file's extension; a CUE title keeps its dot.
def track(m,name,path,disc=0,no=0,cue=0):
    r=m.song(name); m.word(r+O['REC_PATH'],m.string(path))
    for k,v in (('REC_DISC',disc),('REC_TRACK',no),('REC_CUE_START',cue)): m.word(r+O[k],v)
    return r
for found,want in (((('b.mp3','/p/b.mp3',2,1),('a.mp3','/p/a.mp3',1,2),('c.mp3','/p/c.mp3',1,1)),['c','a','b']),
                   ((('Mr. Blue','/p/img.flac',0,0,300),('Intro','/p/img.flac'),('01 x.flac','/p/01 x.flac')),['01 x','Intro','Mr. Blue'])):
    m=CoverflowMachine(); m.found=[track(m,*t) for t in found]; m.open(); view=m.tracks()
    assert [m.nodes[m.nodes[i]['children'][0]].get('text') for i in m.nodes[view]['children']]==want
    assert all(m.nodes[m.nodes[i]['children'][0]]['style']=='s_scrlabel_white20c' for i in m.nodes[view]['children'])
    body=next(n for n in m.nodes.values() if m.find('list_view') in n.get('children',())); assert m.nodes[body['children'][0]]['style:normal:font_size']==O['CF_NAME_PX']
    f,ctx=m.handler(m.nodes[view]['children'][0],O['EVT_CLICK']); m.call(address=f,args=(ctx,m.event,0,0),gap=0)
    assert [n.rsplit('.',1)[0] if n.endswith(('.mp3','.flac')) else n for n in m.names(m.plays[-1][1]&0xffffffff)]==want; passed()

# Album holds use the live carousel before tracks have ever been opened, and the same ordering.
for action,want in ((0,['A','early','late','B','C']),(1,['A','B','C','early','late'])):
    m=CoverflowMachine(); m.found=[track(m,'late','/p/z',2,1),track(m,'early','/p/a',1,2)]
    m.open(); m.word(m.slide+O['SLIDE_INDEX'],2)
    m.press(100); assert m.hold()==11 and m.release()==0
    assert m.nodes[m.title]['text']=='Album 2' and m.labels()==[*COVER_ALBUM,'Add to Playlist','Go to Artist']
    assert m.hold()==0
    m.pick(action); m.pick(action); m.advance(0); blink_out(m)
    assert m.names()==want and not m.playback() and not m.plays and m.top==m.page
    assert m.query[:2]==('getMusicByAlbum','Album 2') and m.names(m.get(syms['tools_pdeq_directory']))==['staged']; passed()
m=CoverflowMachine(); m.open(); assert len(m.nodes[m.slide]['children'])==3; passed()  # no Sort or Refresh card to hold
for kwargs in ({'albums':0},{'cached':False}):
    m=CoverflowMachine(**kwargs); m.open(); m.press(100); assert m.hold()==0; passed()
for invalidate in ('selection','closed','tracks'):
    m=CoverflowMachine(); m.open(); m.press(100); assert m.hold()==11; m.release()
    if invalidate=='selection': m.word(m.slide+O['SLIDE_INDEX'],1)
    elif invalidate=='closed': m.close()
    else: m.tracks(1)
    m.pick(0); m.advance(0)
    assert m.names()==['A','B','C'] and m.toasts[-1][3]=='Queue unchanged'; passed()
m=CoverflowMachine(); m.open(); m.tracks(2); m.key(); m.word(m.slide+O['SLIDE_INDEX'],1)
assert m.run(2) is None and m.plays[-1][2] in (0,1) and m.plays[-1][3:]==(0xf001,2) and m.play_names==['T1','T2']; passed()
# A Library Albums row queues its own album alone, as a cover does: getMusicByAlbum finds every
# album of the name, here T1 in another folder.
m=CoverflowMachine(page='album_page',cls=O['CLASS_ALBUMS'],pos=2); m.word(m.found[0]+O['REC_PATH'],m.string('/q/T1'))
assert m.run(1) is None and m.names()==['A','B','C','T2'] and m.query[:3]==('getMusicByAlbum','Album',None)
assert m.names(m.get(syms['tools_pdeq_directory']))==['staged'] and m.pool()==[0,1,2,3]; passed()

# Go to artist uses the album record directly; an absent artist omits that action.
m=CoverflowMachine(); m.open(); m.run(6)
assert m.opened[-1][:2]==('localmusic/artistinfo_page',O['CLASS_ALBUMS']); passed()
m=CoverflowMachine(); m.word(m.albums[0]+O['REC_ARTIST'],0); m.open(); m.press(100); assert m.hold()==11
assert m.labels()==[*COVER_ALBUM,'Add to Playlist']; passed()
# Closing the source before the deferred open never creates a dialog.
m=CoverflowMachine(); m.open(); m.press(100)
assert m.call(O['KEY_PLAY'],address=syms['on_wm_keylong_fun'],event_type=O['EVT_KEY_LONG'],gap=0)==11
m.close(); m.advance(0); assert not any(p[0]=='dialog/sortselect_dialog' for p in m.opened); passed()

# Hold Play/Pause on a playlist's cover (queue_menu.c qm_hold): the list's own menu (playlist_hold), New Playlist
# last. The playlist is found in the live list by its cd_num, as New, Rename and Delete
# read that list again under the covers after they copied it: More… opens the More page at its index there, and a
# playlist gone from it holds nothing.
PL_COVER_MENU=['Play Next','Add to Queue','Shuffle','More…','New Playlist']
m=PlaylistCoverMachine()
m.word(m.slide+O['SLIDE_INDEX'],1); m.press(100); assert m.hold()==11 and m.release()==0
assert m.labels()==PL_COVER_MENU and m.nodes[m.title]['text']=='List 1',m.labels(); passed()
m=PlaylistCoverMachine(); m.word(syms['p_deque_playlist'],m.deque(m.lists[::-1]))  # read again, reordered
m.press(100); assert m.hold()==11 and m.nodes[m.title]['text']=='List 0'
m.pick(3); m.advance(0); assert m.opened[-1]==('localmusic/playlistsmore_page',2); passed()
for row in (0,1):  # its songs, by cd_num 10's query
    m=PlaylistCoverMachine(); m.word(syms['p_deque_playlist'],m.deque(m.lists[::-1]))
    assert m.run(row) is None and m.query[:2]==('getMusicByPlayList',10) and len(m.names())==5; passed()
m=PlaylistCoverMachine(); m.word(syms['p_deque_playlist'],m.deque(m.lists[1:]))  # List 0 deleted under the covers
m.press(100); assert m.hold()!=11 and not any(p[0]=='dialog/sortselect_dialog' for p in m.opened); passed()
# More's Rename or Delete over the covers: as the covers come back to the front the playlists are read again
# (getAllPlayList, the page under them keeping its list), a deleted one's cover gone, the centre on its playlist; nothing
# changed, the covers stay; none left, the covers close for the list.
cover_cd=lambda m: m.get(m.call(address=payload_syms['coverflow_playlist'],args=(m.page,0,0,0),gap=0)+O['REC_DISC'])
m=PlaylistCoverMachine(); m.word(m.slide+O['SLIDE_INDEX'],1); m.advance(0)
assert pl_front(m)==m.slide and len(m.nodes[m.slide]['children'])==3; passed()
m.heads=m.lists[1:]; s=pl_front(m)  # List 0 deleted
assert len(m.nodes[s]['children'])==2 and m.get(s+O['SLIDE_INDEX'])==0 and cover_cd(m)==11,(m.get(s+O['SLIDE_INDEX'])); passed()
m.heads=[]; closes=sum(c[0]=='window_manager_close_window_force' for c in m.calls); pl_front(m)
assert sum(c[0]=='window_manager_close_window_force' for c in m.calls)==closes+1; passed()
# A Rename under the covers: the covers show the new name and so does the hold's title, from the cover's own record, the
# live list (p_deque_playlist) keeping the old name until the page is on top; More… still goes by its index there.
m=PlaylistCoverMachine(); m.word(m.slide+O['SLIDE_INDEX'],1); m.advance(0)
new_one=m.song('Renamed',4); m.word(new_one+O['REC_TITLE'],m.string('Renamed')); m.word(new_one+O['REC_DISC'],11)
m.heads=[m.lists[0],new_one,m.lists[2]]; pl_front(m); assert cover_cd(m)==11
m.press(100); assert m.hold()==11 and m.release()==0 and m.nodes[m.title]['text']=='Renamed',m.nodes[m.title]['text']
m.pick(3); m.advance(0); assert m.opened[-1]==('localmusic/playlistsmore_page',1); passed()

# USB Storage's page: the card's LUN read open, then empty, is the computer's eject: OK to Disconnect, once.
# Empty before it was ever open, or no file (no gadget), is no eject; Audio and DAC have no poll.
USB_LUN='/sys/kernel/config/usb_gadget/storage_demo/functions/mass_storage.msg/lun.0/file'
for theme_ in '0':
    m,win,_,_,info,*_=usb_page(0,machine=UsbMachine)
    said=lambda: {n.get('text') for n in m.nodes.values() if isinstance(n,dict) and n.get('visible',1)} & {'Connected','OK to Disconnect'}
    for data in (None,b'',b'/dev/mmcblk0p1\n'):
        if data is not None: m.files[USB_LUN]=data
        m.advance(500); assert 'OK to Disconnect' not in said() and m.timers,(theme_,data)
    m.files.pop(USB_LUN); m.advance(500); assert 'OK to Disconnect' not in said() and m.timers,theme_  # torn down after a path: no eject
    m.files[USB_LUN]=b''; m.advance(500); assert 'OK to Disconnect' in said() and not m.timers and [c[1] for c in m.calls if c[0]=='widget_invalidate_force']==[win],theme_
    assert m.nodes[info]['visible']==0
    m,*_=usb_page(1,machine=UsbMachine); assert not m.timers
passed()
m=AlbumRateMachine(); m.open(); m.word(m.slide+O['SLIDE_INDEX'],1); a1=m.aid(m.albums[1])
assert m.menu()==[*COVER_ALBUM,'Add to Playlist','Go to Artist'] and m.top==m.page; passed()
# The rating picker over the covers has no clear widget over the page to take a tap outside it (Classic's rate_out).
rm=AlbumRateMachine(); rm.open(); rm.word(rm.slide+O['SLIDE_INDEX'],1); assert rm.run(4) is None and rm.panel()
assert not [w for w in rm.nodes[rm.page]['children'] if rm.nodes[w].get('name')=='rate_out'] and rate_poll(rm)==5; passed()
# A hold menu's rows act on the page under it: every row, Cover Flow's cover and Library's Albums.
for light in '0':
    fm=AlbumRateMachine(); fm.open(); fm.word(fm.slide+O['SLIDE_INDEX'],1); a1=fm.aid(fm.albums[1])
    assert hold_pick(fm,4) is None and fm.top==fm.page and fm.panel() and fm.nodes[fm.page]['name']=='coverflow_page'
    for k in [O['KEY_NEXT']]*3: assert fm.call(k)==11
    assert fm.call(O['KEY_CENTER'])==11 and fm.panel() is None and fm.kept()==[(a1&~7)|3] and not song_side_effects(fm)  # the existing path: the album's table, no song touched
    assert hold_pick(fm,3) is None and fm.kept()==[(a1&~7)|5]  # Add to Favourites
    fm=AlbumRateMachine(); fm.open(); fm.word(fm.slide+O['SLIDE_INDEX'],1)
    assert hold_pick(fm,0) is None and fm.top==fm.page and fm.query[:1]==('getMusicByAlbum',); passed()  # Play Next finds the cover's album
    fm=AlbumRateMachine(page='album_page',cls=O['CLASS_ALBUMS'],pos=2); fm.page=fm.top
    assert hold_pick(fm,4) is None and fm.top==fm.page and fm.panel(); passed()
# A Play/Pause hold with no menu: stock has none, so its release plays or pauses.
assert bare_hold(QueueMachine(page='sysset_page'))==(0,1); passed()
assert bare_hold(QueueMachine(page='folder_page'),0)==(0,1); passed()  # a row no menu holds, as a playlist file in Folder
# Add, then Remove from Favourites: 5 hearts, then none; the other covers stay unrated.
assert m.run(3) is None and m.kept()==[(a1&~7)|5] and [c[2] for c in fav_calls(m,'batch_add_file')]==[0xf00a] and not fav_calls(m,'deleteMusicFromFav')
assert m.menu()[3:5]==['Remove from Favourites','Rate Album  ♥♥♥♥♥']
assert m.run(3) is None and m.kept()==[] and fav_calls(m,'deleteMusicFromFav') and not fav_calls(m,'batch_add_file')
m.word(m.slide+O['SLIDE_INDEX'],0); assert m.menu()[3:5]==['Add to Favourites','Rate Album']
m.word(m.slide+O['SLIDE_INDEX'],1); passed()
# The picker over the covers, on the album's hearts; the wheel moves the rating, never the covers.
assert m.run(4) is None and m.caption()=='Unrated' and m.hearts()==['play_unfav']*5
for _ in range(3): assert m.call()==11
assert m.caption()=='3 of 5' and m.hearts()==['play_fav']*3+['play_unfav']*2 and m.get(m.slide+O['SLIDE_INDEX'])==1 and not m.slides
# Hold Play/Pause meanwhile opens nothing, and its release does not toggle playback.
m.press(9000); assert m.hold()==11 and m.top==m.page and m.release()==0 and m.panel(); passed()
# Return leaves it as it was (taken before the page's own Return), and Coverflow stays; Centre saves, without opening
# the cover.
assert m.call(O['KEY_RETURN'])==11 and m.panel() is None and m.homes==0 and m.top==m.page and m.kept()==[]
assert m.rate(3) is None and m.kept()==[(a1&~7)|3] and not song_side_effects(m)
m.advance(500); assert not m.plays and m.find('scroll_view')==0 and m.nodes[m.get(m.slide+O['W_PARENT'])]['visible']; passed()
# Every rating, each shown on the menu's row; 0 unrated, 5 the favourite.
for want in range(6):
    m.rate(want); assert m.kept()==([(a1&~7)|want] if want else [])
    rows=m.menu(); assert rows[4]==('Rate Album  '+'♥'*want+'♡'*(5-want) if want else 'Rate Album')
    assert rows[3]==('Remove from Favourites' if want==5 else 'Add to Favourites')
passed()
# Five is its favourite by the picker too: its songs in on reaching it, again on saving it again, out on leaving it.
m.rate(0); m.rate(4); assert not fav_calls(m,'batch_add_file') and not fav_calls(m,'deleteMusicFromFav')
for want,added,removed in ((5,1,0),(5,1,0),(3,0,1),(2,0,0)):
    m.rate(want); assert (len(fav_calls(m,'batch_add_file')),bool(fav_calls(m,'deleteMusicFromFav')))==(added,bool(removed)),want
m.rate(0); passed()
# A tap on a heart saves that many.
assert m.run(4) is None; heart=m.nodes[m.panel()]['children'][2]; f,ctx=m.handler(heart,O['EVT_CLICK'])
d,dctx=m.handler(heart,O['EVT_POINTER_DOWN']); m.call(address=d,args=(dctx,m.event,0,0),gap=0)  # its press, then its click
m.call(address=f,args=(ctx,m.event,0,0),gap=0); assert m.panel() is None and m.kept()==[(a1&~7)|2]; passed()
# Kept across boots, apart from the songs' table.
m2=AlbumRateMachine(files={ALBUM_RATES:m.files[ALBUM_RATES]}); m2.open(); m2.word(m2.slide+O['SLIDE_INDEX'],1)
assert m2.menu()[4]=='Rate Album  ♥♥♡♡♡' and '/mnt/data/ringnav-ratings' not in m2.files; passed()
# Another cover centred, or the page gone, before Centre: nothing is saved.
assert m.run(4) is None; m.call(); m.word(m.slide+O['SLIDE_INDEX'],0)
assert m.call(O['KEY_CENTER'])==11 and m.toasts[-1][3]=='Album changed' and m.kept()==[(a1&~7)|2]
m.word(m.slide+O['SLIDE_INDEX'],1); assert m.run(4) is None and m.panel()
for t,f,ctx in m.nodes[m.page]['handlers']:
    if t==O['EVT_DESTROY']: m.call(address=f,args=(ctx,m.event,0,0),gap=0)
m.stack.remove(m.page); m.top=m.stack[-1]; m.open(); assert m.panel() is None and m.call()==11 and m.slides; passed()
# A full table and a failed write report it, the rating as it was.
full=b''.join(struct.pack('<I',(i+1)<<3|1) for i in range(O['RATE_SLOTS']))
m=AlbumRateMachine(files={ALBUM_RATES:full}); m.open(); m.word(m.slide+O['SLIDE_INDEX'],1)
assert m.run(3)=='Ratings are full' and m.files[ALBUM_RATES]==full and m.rate(4)=='Ratings are full'; passed()
m=AlbumRateMachine(); m.open(); m.word(m.slide+O['SLIDE_INDEX'],1); m.fail_write=True
assert m.run(3)=='Rating not saved' and m.menu()[3:5]==['Add to Favourites','Rate Album'] and ALBUM_RATES not in m.files; passed()
# A malformed slot (6 or 7 hearts) reads unrated; a truncated file reads empty.
for data in (struct.pack('<I',(a1&~7)|7).ljust(4*O['RATE_SLOTS'],b'\0'),b'\x05\0'):
    m=AlbumRateMachine(files={ALBUM_RATES:data}); m.open(); m.word(m.slide+O['SLIDE_INDEX'],1)
    assert m.menu()[3:5]==['Add to Favourites','Rate Album']; passed()
# An album is album_cmp's: its name and album artist, else its folder (disc folders as one), ASCII case aside but
# the folder's; the song artist never counts, so a compilation is one album. The Unknown card is one album.
def rec(album='Album',aa=None,path='/m/A/1.mp3',artist='Artist',rid=1):
    r=m.song('x'); m.word(r+O['REC_ID'],rid&0xffffffff); m.word(r+O['REC_PATH'],m.string(path)); m.word(r+O['REC_ARTIST'],m.string(artist))
    m.word(r+O['REC_ALBUM'],m.string(album) if album is not None else 0); m.word(r+O['REC_ALBUM_ARTIST'],m.string(aa) if aa else 0)
    return r
same=[(rec(aa='Band'),rec(album='ALBUM',aa='band',path='/x/2.mp3',artist='Other')),
      (rec(path='/m/A/CD1/1.mp3'),rec(path='/m/A/Disc 2/1.mp3')),
      (rec(path='/m/A/1.mp3',artist='One'),rec(path='/m/A/2.mp3',artist='Two')),
      (rec(album='',path='/m/A/1.mp3'),rec(album=None,path='/m/A/2.mp3')),
      (rec(rid=-1,album='Unknown Album'),rec(rid=-1,album=None,path='/z/9.mp3'))]
apart=[(rec(aa='Band'),rec(aa='Other')),(rec(path='/m/A/1.mp3'),rec(path='/m/B/1.mp3')),(rec(path='/m/A/1.mp3'),rec(path='/m/a/1.mp3')),
       (rec(),rec(album='Other')),(rec(aa='Band'),rec()),(rec(rid=-1),rec())]
assert all(m.aid(x)==m.aid(y)!=0 for x,y in same) and all(m.aid(x)!=m.aid(y) for x,y in apart); passed()
# An artist's albums in Coverflow (coverflow_artist) have the same rows and picker; Return leaves the picker first.
m=AlbumRateMachine(); dq=m.deque(m.albums[:2]); m.top=m.node('window','artistinfo_page'); m.stack=[m.top]
assert m.call(address=payload_syms['coverflow_artist'],args=(dq,0,0,0),gap=0)==1; m.page=m.top; m.slide=m.find('slide_menu')
assert m.menu()==[*COVER_ALBUM,'Add to Playlist','Go to Artist'] and m.rate(5) is None and m.kept()==[(m.aid(m.albums[0])&~7)|5]
assert m.run(4) is None and m.call(O['KEY_RETURN'])==11 and m.panel() is None and m.top==m.page; passed()
# An artist's covers stop at both ends (All albums the last): a step past kicks the end and springs it back, never wrapping.
w=m.slide; index=lambda: m.get(w+O['SLIDE_INDEX'])
assert m.call(O['KEY_PREV'],gap=500)==11; _,kick,goal,_=slide(m,w); assert kick>0 and goal==0
m.advance(300); assert index()==0 and not m.slides
for i in (1,2): m.call(O['KEY_NEXT'],gap=500); m.advance(300); assert index()==i
m.call(O['KEY_NEXT'],gap=500); assert slide(m,w)[1:3]==(-kick,0)
m.advance(300); assert index()==2 and not m.slides and m.get(w+O['SLIDE_OFFSET'])==0; passed()
# The covers' Return closes the unseen artist page under them first, so the Artists list is next.
artist=m.stack[0]; m.stack.insert(0,m.node('window','localclass_page')); m.nodes[m.wm]={'children':m.stack}; m.mock('navigator_back','window_manager_close_window_force')
f,ctx=m.handler(m.page,O['EVT_KEY_UP'])
assert m.call(O['KEY_RETURN'],address=f,args=(ctx,m.event,0,0),gap=0)==11
calls=[c for c in m.calls if c[0] in ('window_manager_close_window_force','navigator_back')]
assert [c[0] for c in calls]==['window_manager_close_window_force','navigator_back'] and calls[0][1:3]==(m.wm,artist); passed()
# Go to Album from a song played in Coverflow: one coverflow_page, on the album's tracks with no covers under them
# (the open one closes); Return goes back to where you were. An album with no tracks opens nothing.
m=CoverflowMachine(); old=m.open(); m.tracks(); m.mock('navigator_back','window_manager_close_window_force',prefix='c:')
assert m.call(address=payload_syms['coverflow_goto_album'],args=(m.albums[1],0,0,0),gap=0)==1
m.page=m.top; assert m.page!=old and [c[2] for c in m.calls if c[0]=='window_manager_close_window_force']==[old]
assert not m.find('slide_menu') and m.texts()[:3]==['Album 1','T1','T2']  # no lengths: one line a song, no artist
assert m.call(address=payload_syms['coverflow_shows_album'],args=(m.albums[1],0,0,0),gap=0)==1
assert m.call(address=payload_syms['coverflow_shows_album'],args=(m.albums[0],0,0,0),gap=0)==0
f,ctx=m.handler(m.page,O['EVT_KEY_UP']); assert m.call(O['KEY_RETURN'],address=f,args=(ctx,m.event,0,0),gap=0)==11
assert [c[0] for c in m.calls].count('navigator_back')==1 and not m.find('slide_menu'); passed()
# The covers' caption is the album artist with Artists: Album Artist, when tagged (a compilation's "Various Artists" or
# its compiler), else the artist.
for kind,aa,want in ((1,'Various Artists','Various Artists'),(2,'Various Artists','Bobby Womack'),(1,'','Bobby Womack')):
    m=CoverflowMachine(); m.word(syms['artist_type'],kind)
    m.word(m.albums[0]+O['REC_ARTIST'],m.string('Bobby Womack')); m.word(m.albums[0]+O['REC_ALBUM_ARTIST'],m.string(aa))
    m.open(); assert m.texts()[:2]==['Album 0',want],m.texts(); passed()
m=CoverflowMachine(); m.found=[]; top=m.top
assert m.call(address=payload_syms['coverflow_goto_album'],args=(m.albums[0],0,0,0),gap=0)==0 and m.top==top; passed()
# Its hold menu row: Coverflow open, or Artist albums: Coverflow, goes there; else, or with no tracks, playerjumpinfo_page.
for cf_open,view,found,want in ((True,'0',True,'coverflow_page'),(False,'1',True,'coverflow_page'),(False,'0',True,'playerjumpinfo_page'),
                                (True,'1',False,'playerjumpinfo_page')):
    m=CoverflowMachine(cls=0xf001); m.config['ARTISTCF']=view
    if cf_open: m.open_pages.add('coverflow_page')
    if not found: m.found=[]
    page=m.top; assert m.run(4,steps=2) is None and m.top!=page
    assert m.nodes[m.top].get('name')==want or m.opened[-1][0]==want; passed()
# An artist's All albums card, after the covers, plays every album from the first song as a library queue: the
# covers' order, each album's songs in album order. A Play/Pause hold on it opens nothing; one album has no card.
for albums,want in (([1,0],['c','d','a','b']),([0],None)):
    m=AllAlbums(); m.by_album={'Album 0':[track(m,'b','/p/b',1,2),track(m,'a','/p/a',1,1)],
                               'Album 1':[track(m,'d','/p/d',2,1),track(m,'c','/p/c',1,1)]}
    m.top=m.node('window','artistinfo_page'); m.stack=[m.top]
    assert m.call(address=payload_syms['coverflow_artist'],args=(m.deque([m.albums[i] for i in albums]),0,0,0),gap=0)==1
    m.page=m.top; m.slide=m.find('slide_menu'); cards=m.nodes[m.slide]['children']
    assert len(cards)==len(albums)+(want is not None)
    if want:
        m.word(m.slide+O['SLIDE_INDEX'],2); m.press(100); assert m.hold()==0 and m.top==m.page
        f,ctx=m.handler(cards[2],O['EVT_CLICK']); m.call(address=f,args=(ctx,m.event,0,0),gap=0); m.advance(0)
        assert m.plays[-1][2:]==(0,0xf001,2) and m.play_names==want,(m.plays,m.play_names)
    passed()
# Library Albums rows rate as covers do, their album split as Coverflow's.
m=AlbumRateMachine(page='album_page',cls=O['CLASS_ALBUMS']); m.page=m.top; a0=m.aid(m.row(0))
assert m.menu()==[*COVER_ALBUM,'Add to Playlist','Go to Artist']
assert m.rate(4) is None and m.kept()==[(a0&~7)|4] and not song_side_effects(m)
assert m.run(3) is None and m.kept()==[(a0&~7)|5]; passed()
# A browse change under the picker saves nothing.
assert m.run(4) is None; m.u.mem_write(syms['g_folder_path'],b'/elsewhere\0')
assert m.call(O['KEY_CENTER'])==11 and m.toasts[-1][3]=='Album changed' and m.kept()==[(a0&~7)|5]; passed()
# An artist's albums tab (Grid): each row's album found among the split albums when the tab loads.
m=ArtistMachine(page='artistinfo_page',cls=0xff01,rows=2); m.word(syms['g_local_classinfo_save'],0xff01)
m.split=[m.song('Baroness')]; m.word(m.split[0]+O['REC_ALBUM_ARTIST'],m.string('Baroness'))
m.call(address=HOOKS['load_localartist_list'][0],args=(1,0,0,0),gap=0)
assert menu(m)==('Album',[*COVER_ALBUM,'Add to Playlist']); passed()
# Library > Era: a row per decade with dated music, oldest first, its albums counted (an album's year its tracks'
# latest); undated albums, audiobooks, podcasts and M4B left out. A decade's page: Play All, Shuffle, then its
# albums by year, each "Artist • year".
SONGS=[('Alpha','A1','','/mnt/mmc/m/a/1.mp3',1990),('Beta','B1','Beta Band','/mnt/mmc/m/b/1.mp3',1998),
       ('Beta','B2','Beta Band','/mnt/mmc/m/b/2.mp3',1999),('Gamma','C1','','/mnt/mmc/m/c/1.mp3',2000),
       ('Delta','D1','','/mnt/mmc/m/d/1.mp3',0),('Eta','E1','','/mnt/mmc/m/e/1.mp3',1989),
       ('Book','W1','','/mnt/mmc/audiobooks/w/1.mp3',1995),('Tale','T1','','/mnt/mmc/m/t.m4b',1993),
       ('Pod','P1','','/mnt/mmc/podcasts/p/1.mp3',1996),('','U1','','/mnt/mmc/m/u.mp3',1994)]
m=EraMachine(SONGS); assert m.open_era()==['Era','80s','1 album','90s','2 albums','2000s','1 album']
assert m.nodes[m.top]['name']=='era_page' and m.closed_db==1; passed()
into=lambda: [m.nodes[m.nodes[r]['children'][-1]].get('image')=='list_into' for r in m.nodes[m.find('scroll_view')]['children']]
assert into()==[True]*3  # a decade opens its albums
assert m.decade(1)==['90s','Play All','2 albums','Shuffle','Every song, shuffled','Alpha','A1 \u2022 1990','Beta','Beta Band \u2022 1999']
assert m.nodes[m.top]['name']=='era_albums_page' and into()==[False,False,True,True]; passed()  # an album opens Coverflow
# Era's direct SQLite queries respect markers before counting/grouping and nested exceptions.
for restore in (False,True):
    m=EraMachine(SONGS+[('Hidden','Artist','Artist','/mnt/mmc/Hidden/a.flac',1970),
                        ('Restored','Artist','Artist','/mnt/mmc/Hidden/Keep/a.flac',1985)])
    m.scope_tree={'/mnt/mmc':[('Hidden',4)],'/mnt/mmc/Hidden':[('Keep',4)],'/mnt/mmc/Hidden/Keep':[]}
    m.scope_markers={'/mnt/mmc/Hidden/database.ignore'}
    if restore: m.scope_markers.add('/mnt/mmc/Hidden/Keep/database.unignore')
    m.scope_scan()
    assert m.open_era()==['Era','80s','2 albums' if restore else '1 album','90s','2 albums','2000s','1 album']
    shown=m.decade(0)
    assert ('Restored' in shown)==restore and 'Hidden' not in shown
    passed()
# The full library is counted past stock's old 20,000-song limit, with a bounded SQLite cache.
m=EraMachine((f'Large {i//10}','Artist','Artist',f'/mnt/mmc/music/large/{i}.flac',2020) for i in range(65000))
assert m.open_era()==['Era','2020s','6500 albums']
assert m.db.execute('PRAGMA cache_size').fetchone()==(64,)
assert m.db.execute('PRAGMA temp_store').fetchone()==(1,); passed()
for failure in ('open','PRAGMA','select'):
    m=EraMachine(SONGS); m.fail=failure; top=m.top; m.open_era()
    assert m.top==top and m.toasts[-1][3]=='Era unavailable' and m.closed_db==1; passed()
# The ratings' copy on the card (ratings.c rc_*): the tables' hashes named again from the library, a page a poll.
RC_FILE='/mnt/mmc/.ratings.tsv'; RC_HEAD='#song\thearts\tpath\tcue_start\n#album\thearts\tname\talbum_artist\tfolder\n'
class RatingsCopyMachine(FileMocks,EraMachine):
    def __init__(self,songs,favs=()):
        super().__init__(); self.budget=2_000_000; self.file_mocks('rc:',{'/proc/mounts':b'/dev/mmcblk0p1 /mnt/mmc vfat rw 0 0\n'}); self.writes=0
        self.db.execute('drop table songtable')
        for t in ('songtable','myfav'): self.db.execute(f'create table {t}(id integer primary key,fileurl,time,album,albumsonger)')
        self.db.executemany('insert into songtable(fileurl,time,album,albumsonger) values(?,?,?,?)',songs)
        self.db.executemany('insert into myfav(fileurl,time,album,albumsonger) values(?,?,?,?)',favs)
    def hook(self,u,address,size,unused):
        name=self.handlers.get(address,'')
        if not name.startswith('rc:'): return super().hook(u,address,size,unused)
        name=name[3:].split('@')[0]; a,b,c,d=[u.reg_read(r) for r in REGS]; self.writes+=name=='rename' and self.text(b)==RC_FILE
        self.returns(self.file_op(u,name,a,b,c,d),clobber=True)
    def rec(self,path,cue=0,album=None,artist=None):
        r=self.record((1,0,path,cue,0,'x')); self.word(r+O['REC_ALBUM'],self.string(album) if album is not None else 0)
        self.word(r+O['REC_ALBUM_ARTIST'],self.string(artist) if artist is not None else 0); return r
    def key(self,f,*a,**k): return self.call(address=payload_syms[f],args=(self.rec(*a,**k),0,0,0),gap=0)&0xffffffff
    def rate(self,songs=(),albums=()):  # (key, hearts) each, as the tables keep them
        for path,rows in (('/mnt/data/ringnav-ratings',songs),('/mnt/data/ringnav-album-ratings',albums)):
            self.files[path]=b''.join(struct.pack('<I',(k&~7)|h) for k,h in rows).ljust(4*O['RATE_SLOTS'],b'\0')
    def poll(self,ms=5000):  # that long on, then pages until the pass ends
        self.now+=ms; f=payload_syms['ratings_copy_poll']; self.call(address=f,args=(0,0,0,0),gap=0)
        while self.get(payload_syms['rc']): self.now+=1000; self.call(address=f,args=(0,0,0,0),gap=0)
    def copy_text(self): return self.files[RC_FILE].decode()
SONGS_RC=[('/mnt/mmc/m/a.flac',0,'Alpha','Band'),('/mnt/mmc/m/a2.flac',0,'Alpha','Band'),('/mnt/mmc/m/cue.flac',0,'Live','Band'),
          ('/mnt/mmc/m/cue.flac',30,'Live','Band'),('/mnt/mmc/CD1/1.flac',0,'Solo',None),('/mnt/mmc/CD2/1.flac',0,'Solo',None),
          ('/mnt/mmc/m/t\tab.flac',0,'Ta\tb','Ban\nd')]
FAV_RC=[('/mnt/mmc/m/fav.flac',0,'Other','Band')]
m=RatingsCopyMachine(SONGS_RC,FAV_RC)
aa=m.key('album_id','/mnt/mmc/m/a.flac',album='Alpha',artist='Band'); ab=m.key('album_id','/mnt/mmc/CD2/1.flac',album='Solo',artist='')
unknown=m.rec('/x'); m.word(unknown+O['REC_ID'],0xffffffff); au=m.call(address=payload_syms['album_id'],args=(unknown,0,0,0),gap=0)&0xffffffff
m.rate([(m.key('listen_key','/mnt/mmc/m/cue.flac',cue=30),3),(m.key('listen_key','/mnt/mmc/m/t\tab.flac'),1),
        (m.key('listen_key','/mnt/mmc/m/fav.flac'),2),(m.key('listen_key','/mnt/mmc/gone.flac'),4)],[(aa,5),(ab,2),(au,1)])
# Five seconds after boot: My Fav's as 5 whatever is kept, the songs with a CUE start, an album once, the folder only where
# no album artist tells it apart, tabs and newlines as spaces, a song no longer in the library left out.
m.poll(0); assert RC_FILE not in m.files; m.poll(4999); assert RC_FILE not in m.files
m.poll(1); text=m.copy_text()
assert text==RC_HEAD+'album\t1\tUnknown Album\t\t\nsong\t5\t/mnt/mmc/m/fav.flac\t\nalbum\t5\tAlpha\tBand\t\nsong\t3\t/mnt/mmc/m/cue.flac\t30\n' \
    'album\t2\tSolo\t\t/mnt/mmc\nsong\t1\t/mnt/mmc/m/t ab.flac\t\n',text
assert m.writes==1 and m.closed_db==1 and not m.get(payload_syms['rc']+4) and '/mnt/mmc/.ratings.tsv.tmp' not in m.files; passed()
# Nothing due, nothing read; the same copy again isn't written; a change is, 5 s after the last of a run.
sql=len(m.sql); m.poll(); m.poll(); assert len(m.sql)==sql
due=payload_syms['ratings_copy_due']; m.call(address=due,args=(0,0,0,0),gap=0); m.poll(); assert len(m.sql)>sql and m.writes==1; passed()
m.db.execute('delete from myfav'); m.call(address=due,args=(0,0,0,0),gap=0); m.poll(4999); assert m.writes==1
m.call(address=due,args=(0,0,0,0),gap=0); m.poll(4999); assert m.writes==1; m.poll(1); assert m.writes==2 and 'fav.flac' not in m.copy_text(); passed()
# The card away (USB storage): it waits, then writes.
m.db.execute("insert into myfav(fileurl,time) values('/mnt/mmc/m/a.flac',0)"); mounts=m.files['/proc/mounts']; m.files['/proc/mounts']=b'none /mnt/data ubifs rw 0 0\n'
sql=len(m.sql); m.call(address=due,args=(0,0,0,0),gap=0); m.poll(); assert len(m.sql)==sql and m.writes==2
m.files['/proc/mounts']=mounts; m.poll(); assert m.writes==3 and 'song\t5\t/mnt/mmc/m/a.flac\t\n' in m.copy_text(); passed()
# USB storage taking the card during a pass: nothing written, and due again once it's back.
m.db.execute("insert into myfav(fileurl,time) values('/mnt/mmc/m/u.flac',0)"); m.call(address=due,args=(0,0,0,0),gap=0); m.now+=5000
f=payload_syms['ratings_copy_poll']; m.call(address=f,args=(0,0,0,0),gap=0); assert m.get(payload_syms['rc'])
m.files['/proc/mounts']=b'none /mnt/data ubifs rw 0 0\n'; writes=m.writes
while m.get(payload_syms['rc']): m.now+=1000; m.call(address=f,args=(0,0,0,0),gap=0)
assert m.writes==writes; m.files['/proc/mounts']=mounts; m.poll(); assert m.writes==writes+1 and 'u.flac' in m.copy_text()
m.db.execute("delete from myfav where fileurl like '%u.flac'"); m.call(address=due,args=(0,0,0,0),gap=0); m.poll(); passed()
# A scan holds a pass back and ends one under way, unwritten; the library rewritten makes the copy due again.
writes=m.writes
m.db.execute('delete from myfav'); m.call(address=due,args=(0,0,0,0),gap=0); m.word(O['SCAN_THREAD'],1); m.word(O['SCAN_DONE'],0); m.poll(); assert m.writes==writes
f=payload_syms['ratings_copy_poll']; m.word(O['SCAN_THREAD'],0); m.now+=5000; m.call(address=f,args=(0,0,0,0),gap=0); assert m.get(payload_syms['rc'])
m.word(O['SCAN_THREAD'],1); m.word(O['SCAN_DONE'],0); m.now+=1000; m.call(address=f,args=(0,0,0,0),gap=0); assert not m.get(payload_syms['rc']) and m.writes==writes
m.word(O['SCAN_DONE'],1); m.word(payload_syms['library_gen'],m.get(payload_syms['library_gen'])+1); m.poll(); assert m.writes==writes+1; passed()
# Fewer lines than the card's copy: the old one is kept as .1, so a lost table can't take the only copy.
kept=m.files[RC_FILE+'.1'].decode(); assert kept.count('\n')>m.copy_text().count('\n') and 'song\t5\t/mnt/mmc/m/a.flac' in kept; passed()
# Input holds pages back; the pass then goes on.
m.call(address=due,args=(0,0,0,0),gap=0); m.db.execute("insert into myfav(fileurl,time) values('/mnt/mmc/m/q.flac',0)"); m.now+=5000
f=payload_syms['ratings_copy_poll']; m.call(address=f,args=(0,0,0,0),gap=0); assert m.get(payload_syms['rc'])
sql=len(m.sql); m.call(address=payload_syms['ringnav_input'],args=(m.wm,m.event,0,0),gap=0); m.call(address=f,args=(0,0,0,0),gap=0); assert len(m.sql)==sql
m.poll(0); assert 'q.flac' in m.copy_text(); passed()
# A failed write leaves the copy, and no .tmp on the card.
before=m.copy_text(); m.db.execute("insert into myfav(fileurl,time) values('/mnt/mmc/m/w.flac',0)"); m.fail_write=True; writes=m.writes
m.call(address=due,args=(0,0,0,0),gap=0); m.poll(); m.fail_write=False; assert m.writes==writes and m.copy_text()==before; passed()
# A read that fails leaves the copy as it was, the connection closed.
before=m.copy_text(); writes=m.writes; m.db.execute("insert into myfav(fileurl,time) values('/mnt/mmc/m/a2.flac',0)"); m.fail='select'; closed=m.closed_db
m.call(address=due,args=(0,0,0,0),gap=0); m.poll(); assert m.writes==writes and m.copy_text()==before and m.closed_db==closed+1; m.fail=''; passed()
# So does a failed look for songtable, which isn't "no scan yet": the copy isn't cut to My Fav's alone.
m=RatingsCopyMachine(SONGS_RC,FAV_RC); m.rate([(m.key('listen_key','/mnt/mmc/m/a.flac'),3)]); m.poll(0); m.poll(); before=m.copy_text(); assert 'a.flac' in before
m.db.execute("insert into myfav(fileurl,time) values('/mnt/mmc/m/a2.flac',0)"); m.fail='select 1 from sqlite_master'; closed=m.closed_db
m.call(address=payload_syms['ratings_copy_due'],args=(0,0,0,0),gap=0); m.poll(); assert m.writes==1 and m.copy_text()==before and m.closed_db==closed+1; m.fail=''; passed()
# The longest copy stays as .1: a rating given and cleared after a lost table can't take it. A shorter copy
# whose write fails leaves the last one where it was, with no .tmp.
m=RatingsCopyMachine(SONGS_RC,FAV_RC+[(f'/mnt/mmc/m/f{i}.flac',0,'','') for i in range(3)]); m.poll(0); m.poll(); full=m.copy_text()
def rc_change(sql=''):
    if sql: m.db.execute(sql)
    m.call(address=payload_syms['ratings_copy_due'],args=(0,0,0,0),gap=0); m.poll()
rc_change('delete from myfav'); assert m.files[RC_FILE+'.1'].decode()==full and m.copy_text()==RC_HEAD
rc_change("insert into myfav(fileurl,time) values('/mnt/mmc/m/n.flac',0)"); one=m.copy_text(); assert 'n.flac' in one
m.db.execute('delete from myfav'); m.fail_write=True; rc_change(); m.fail_write=False
assert m.copy_text()==one and m.files[RC_FILE+'.1'].decode()==full and RC_FILE+'.tmp' not in m.files
rc_change(); assert m.copy_text()==RC_HEAD and m.files[RC_FILE+'.1'].decode()==full; passed()
# Out of memory ends the pass with the last copy kept, not one with rows missing.
long=[(f'/mnt/mmc/{"x"*1000}/{i}.flac',0,'','') for i in range(80)]
m=RatingsCopyMachine(SONGS_RC,long); m.poll(0); m.files[RC_FILE]=b'kept\n'; m.fail_realloc=True; m.poll(); assert m.files[RC_FILE]==b'kept\n' and m.writes==0
m.fail_realloc=False; m.call(address=payload_syms['ratings_copy_due'],args=(0,0,0,0),gap=0); m.poll(); assert m.copy_text().count('\n')==82; passed()
# No scan yet, so no songtable: My Fav's alone still get their copy.
m=RatingsCopyMachine([],FAV_RC); m.db.execute('drop table songtable'); m.poll(0); m.poll()
assert m.copy_text()==RC_HEAD+'song\t5\t/mnt/mmc/m/fav.flac\t\n' and m.closed_db==1; passed()
# A library past a page: every page is read, and a pass stops at the last rated found.
many=[(f'/mnt/mmc/l/{i}.flac',0,'','') for i in range(200)]
m=RatingsCopyMachine(many); m.rate([(m.key('listen_key','/mnt/mmc/l/100.flac'),4)]); m.poll(0); m.poll()
assert m.copy_text()==RC_HEAD+'song\t4\t/mnt/mmc/l/100.flac\t\n' and not [q for q in m.sql if 'id>128' in q]; passed()
# Full-date tags belong to their year; normalize each track before picking the album's latest.
dates=[('Dates','Artist','','/mnt/mmc/music/d1.flac',20220510),
       ('Dates','Artist','','/mnt/mmc/music/d2.flac',2023),
       ('ISO','Artist','','/mnt/mmc/music/i.flac','2021-05-10'),
       ('Month','Artist','','/mnt/mmc/music/m.flac',202004),
       ('Bad','Artist','','/mnt/mmc/music/b.flac','unknown')]
m=EraMachine(dates); assert m.open_era()==['Era','2020s','3 albums']
assert m.decade(0)==['2020s','Play All','3 albums','Shuffle','Every song, shuffled',
                     'Month','Artist \u2022 2020','ISO','Artist \u2022 2021','Dates','Artist \u2022 2023']; passed()
# Play All plays the decade's albums from the first song, each in album order; an album opens its tracks in Coverflow.
def era_track(m,album,aa,*t):
    r=track(m,*t); m.word(r+O['REC_ALBUM'],m.string(album)); m.word(r+O['REC_ALBUM_ARTIST'],m.string(aa)); return r
m=EraPlay(SONGS); m.by_album={'Alpha':[era_track(m,'Alpha','','a1','/mnt/mmc/m/a/1.mp3',1,1)],
                              'Beta':[era_track(m,'Beta','Beta Band','b2','/mnt/mmc/m/b/2.mp3',1,2),era_track(m,'Beta','Beta Band','b1','/mnt/mmc/m/b/1.mp3',1,1)]}
m.open_era(); m.decade(1); albums=m.page
row=lambda i: m.handler(m.nodes[m.find('scroll_view',albums)]['children'][i],O['EVT_CLICK'])
f,ctx=row(0); m.call(address=f,args=(ctx,m.event,0,0),gap=0)
assert m.plays[-1][2:]==(0,0xf001,2) and m.play_names==['a1','b1','b2']; passed()
f,ctx=row(3); m.call(address=f,args=(ctx,m.event,0,0),gap=0); m.page=m.top
assert m.nodes[m.top]['name']=='coverflow_page' and m.texts()[:3]==['Beta','b1','b2']; passed()
# Shuffle plays the decade's songs alone: the records stock's select * fill makes of its one query's rows (the fill
# stands in here, each row's id naming its record), the library itself never loaded.
paths=('/mnt/mmc/Music/z4dmr4cvs8lw.flac','/mnt/mmc/Music/mhf1gqxzbiuf.flac')
m=EraFill([('Old','Artist','Artist',paths[0],1990),('New','Artist','Artist',paths[1],2020)])
m.found=[m.song('old'),m.song('new')]
for ident,(r,path) in enumerate(zip(m.found,paths),1):
    m.word(r+O['REC_ID'],ident); m.word(r+O['REC_PATH'],m.string(path))
m.open_era(); m.decade(0)
f,ctx=m.handler(m.nodes[m.find('scroll_view')]['children'][1],O['EVT_CLICK'])
m.call(address=f,args=(ctx,m.event,0,0),gap=0)
assert m.play_names==['old'] and m.names(m.get(syms['tools_pdeq_directory']))==['staged']; passed()
m=EraMachine(); top=m.top; assert m.open_era() is not None and m.top==top and m.toasts[-1][3]=='No dated albums yet'; passed()
m=EraMachine([s for s in SONGS if s[4]==0]); top=m.top; m.open_era(); assert m.top==top and m.toasts[-1][3]=='No dated albums yet'; passed()
# Library > Ratings > Albums: the rated albums as Coverflow, most hearts first, with the rated Sort card alone
# (Rating, Album, Artist, Year, kept); closing it brings the library's covers back, with no card.
m=AlbumRateMachine(); ids=[m.aid(r) for r in m.albums]
assert ratings_albums(m)==m.top and m.toasts[-1][3]=='No rated albums yet'; passed()
data=b''.join(struct.pack('<I',(ids[i]&~7)|h) for i,h in ((0,2),(2,5))).ljust(4*O['RATE_SLOTS'],b'\0')
m=AlbumRateMachine(files={ALBUM_RATES:data}); menu_page=ratings_albums(m)
m.page=m.top; m.slide=m.find('slide_menu'); assert m.page!=menu_page and m.nodes[m.page]['name']=='coverflow_page'
def shown(m,i): m.word(m.slide+O['SLIDE_INDEX'],i); f,ctx=m.handler(m.slide,O['EVT_VALUE_CHANGED']); m.call(address=f,args=(ctx,m.event,0,0),gap=0); return m.texts()[0]
assert len(m.nodes[m.slide]['children'])==3 and [shown(m,i) for i in range(3)]==['Album 2','Album 0','Sort: Rating']
shown(m,0); assert m.menu()[3:5]==['Remove from Favourites','Rate Album  ♥♥♥♥♥']  # the cover's menu, as Coverflow's
f,ctx=m.handler(m.nodes[m.slide]['children'][2],O['EVT_CLICK']); m.call(address=f,args=(ctx,m.event,0,0),gap=0); m.advance(0)
m.slide=m.find('slide_menu'); assert [shown(m,i) for i in range(3)]==['Album 0','Album 2','Sort: Album']
assert [v for k,v in m.files.items() if k.endswith('ringnav-ratedsort')]==[struct.pack('<i',0)]; passed()
# Then Artist, Year and Most Played (saved as the library's SORT_PLAYED, 3), round again to Rating.
for want,saved in (('Sort: Artist',1),('Sort: Year',6),('Sort: Most Played',3),('Sort: Rating',5)):
    f,ctx=m.handler(m.nodes[m.slide]['children'][2],O['EVT_CLICK']); m.call(address=f,args=(ctx,m.event,0,0),gap=0,count=50_000_000); m.advance(0)
    m.slide=m.find('slide_menu'); assert shown(m,2)==want
    assert [v for k,v in m.files.items() if k.endswith('ringnav-ratedsort')]==[struct.pack('<i',saved)]
passed()
m.close(); m.stack.remove(m.page); m.top=m.stack[-1]; m.open(); assert len(m.nodes[m.slide]['children'])==3
assert shown(m,2)=='Album 2'; passed()
import scenarios.coverflow_tags

# Albums grids and Folder view (GRID_COVER): stock's embedded art first; ffmpeg only for an Ogg track
# stock found none in, never for an MP3 or FLAC, run with parse_cover_mutex dropped. It writes dst.ff,
# renamed onto dst only when non-empty (an empty one, left on exit 0, is removed and dst kept); waitpid
# is retried on EINTR; a miss is remembered, so the track's next row forks nothing. The Albums grid's
# call reads the folder image (toolsGetExternCover) before ffmpeg, which then never runs for it.
from build import GRID_COVER
for call,_,fn in GRID_COVER:
    assert struct.unpack_from('<I',demo,fileoff(demo,call))[0]==jal(payload_syms[fn])
m=GridCoverMachine()
for track,found in (('01.opus',1),('01.mp3',0),('01.flac',0),('opus',0)):
    assert m.cover(track,found=found)==found and m.seen==['toolsGetAlbumCover'],(track,m.seen)
m.files={m.dst:b'old'}
assert m.cover('01.OGG')==0 and m.seen==['toolsGetAlbumCover','calloc','pthread_mutex_unlock','fork','unlink',
                                         'pthread_mutex_lock'],m.seen  # fork refused: not a miss
assert m.cover('01.OGG')==0 and 'fork' in m.seen,m.seen  # so the next request tries again
assert m.cover('02.opus',out=b'')==0 and m.files=={m.dst:b'old'} and m.seen.count('waitpid')==2,(m.files,m.seen)
assert m.cover('02.opus',out=b'')==0 and m.seen==['toolsGetAlbumCover'],m.seen  # the miss is remembered
assert m.cover('03.opus',out=b'jpeg')==1 and m.files=={m.dst:b'jpeg'} and 'toolsGetExternCover' not in m.seen
assert m.seen.index('pthread_mutex_unlock')<m.seen.index('fork')<m.seen.index('pthread_mutex_lock')
assert m.cover('04.opus','coverflow_album_cover',extern=1)==1 and m.seen==['toolsGetAlbumCover','toolsGetExternCover']
assert m.cover('05.opus','coverflow_album_cover',extern=0)==1 and 'fork' in m.seen
passed()
# Folder view's folder row (coverflow_folder_cover): stock asks for each song in directory order (the order
# they were copied) until one has art; the folder's first song by name, as Folder view lists it, is tried
# first: a regular file (or one of unknown type) with the extension of stock's, whatever its case, and no
# dot file (a Mac's ._ copies). Through the walk the folder isn't listed again and its first song, without
# art, isn't tried twice; a hit ends the walk, and the next one lists the folder again. A path too long to
# keep, or with no extension, goes to stock as it is.
m=FolderCoverMachine(); A='/mnt/mmc/Музыка/Альбом'
m.scope_tree={A:[('05 Five.flac',8),('04 Four.flac',8),('cover.jpg',8),('00 Intro.mp3',8),('CD2',4),
                 ('._01 One.flac',0),('01 One.FLAC',0),('02 Two.flac',8)]}
m.art={A+'/01 One.FLAC',A+'/04 Four.flac'}
assert m.folder(A+'/05 Five.flac')==1 and m.tried==[A+'/01 One.FLAC'],m.tried
m.scope_tree[A].append(('00 Zero.flac',8)); m.art.add(A+'/00 Zero.flac')
assert m.folder(A+'/05 Five.flac')==1 and m.tried==[A+'/00 Zero.flac']  # the next walk lists again
far='/mnt/mmc/'+'x'*600+'/1.flac'; m.art.add(far)
assert m.folder(far)==1 and m.tried==[far]  # too long to keep: stock's song alone
assert m.folder('/mnt/mmc/Vol.2/notes')==0 and m.tried==['/mnt/mmc/Vol.2/notes']
m.art={A+'/04 Four.flac'}
assert m.folder(A+'/05 Five.flac')==0 and m.tried==[A+'/00 Zero.flac',A+'/05 Five.flac']
m.scope_tree[A].append(('0 New.flac',8)); m.art.add(A+'/0 New.flac')
assert m.folder(A+'/00 Zero.flac')==0 and m.tried==[]  # the same walk: not listed again, the first not tried twice
assert m.folder(A+'/04 Four.flac')==1 and m.tried==[A+'/04 Four.flac']
assert m.folder(A+'/05 Five.flac')==1 and m.tried==[A+'/0 New.flac']
m.art={'/mnt/mmc/Other/9.flac'}
assert m.folder('/mnt/mmc/Other/9.flac')==1 and m.tried==['/mnt/mmc/Other/9.flac']  # no listing: stock's song
passed()

textures=[cover_pixels(100+j) for j in range(7)]
cases=[(0,127),(16384,127),(-16384,127),(32767,127),(-32768,127),(5000,0b0111110),(0,0)]
want=host_render(textures,cases)
m=DepthMachine(); tex=m.big_alloc(7*160*160*4); m.u.mem_write(tex,b''.join(textures))
ring=m.big_alloc(60)+16; frame=m.big_alloc(4*O['CF_VIEW_W']*O['CF_VIEW_H'])  # a thumb theme's ring reaches 4 more each way
for (frac,mask),host in zip(cases,want):
    for k in range(7): m.word(ring+4*k,tex+k*160*160*4 if mask>>k&1 else 0)
    m.call(address=ps['coverflow_render'],args=(frame,O['CF_VIEW_W'],frac,ring),gap=0,count=50_000_000)
    assert bytes(m.u.mem_read(frame,len(host)))==host,(frac,mask)
    passed()

# On the page: the slide_menu spans the frame at CF_STRIDE per album, its children stay empty, and a
# paint of it draws the frame 1:1 at its origin, marked opaque; the covers around the position are
# decoded once, each load dropped at once. What is drawn is what the renderer draws for that ring.
m=DepthMachine(); page=m.open(); s=m.slide
assert len(m.frames)==1 and cf_geometry(m,s)==(0,0,O['CF_VIEW_W'],O['CF_VIEW_H'])
stride=signed(m.get(s+O['SLIDE_SPACER']))+O['CF_VIEW_H']; assert stride==O['CF_STRIDE']
assert all('image' not in m.nodes[c] for c in m.nodes[s]['children'])
def paint(m):
    return m.call(address=HOOKS['widget_on_paint_border'][0],args=(m.slide,m.canvas,0,0),gap=0,clear=False,count=50_000_000)
instructions=[0]
def count_block(u,address,size,unused): instructions[0]+=size//4
counter=m.u.hook_add(UC_HOOK_BLOCK,count_block,begin=BASE,end=SCRATCH-1)
paint(m); rest_cost=instructions[0]
assert len(m.draws)==1 and m.draws[0][1]==m.frames[0] and m.draws[0][2]==m.draws[0][3]==(0,0,O['CF_VIEW_W'],O['CF_VIEW_H'])
assert m.draws[0][4]&1  # BITMAP_FLAG_OPAQUE
assert struct.unpack('<H',bytes(m.u.mem_read(m.frames[0]+0xe,2)))[0]==O['LCD_BGRA8888']  # the screen's format: stock copies it, not blends
# The placeholder first (fx_open), then the ring round album 0 of three, nearest first, which repeats as
# the slide_menu wraps: 0, 1, 2, 0, 1, 2, 0 from -3, each album decoded once.
assert len(m.loads)==4 and m.loads[0]=='default_album_flow' and all(u.startswith('file://') for u in m.loads[1:]) and m.unloads==3
tex_of={u:columns(bytes(m.u.mem_read(m.pixels[u],160*160*4))) for u in m.pixels}  # 160 square: decoded as they are, by columns
ring_tex=[tex_of[m.loads[1+(i+2)%3]] for i in range(15)]  # its wide ring: album i - 7
assert host_render(ring_tex,[(0,(1<<15)-1)],still=True)[0]==m.draws[0][5]; passed()
# A non-square cover is fitted whole and centred between black bars, not cropped (#74).
for size in ((200,100),(60,150)):
    n=DepthMachine(); n.art_size=size; n.open(); paint(n)
    tex={u:fitted(bytes(n.u.mem_read(n.pixels[u],size[0]*size[1]*4)),*size) for u in n.loads[1:]}
    tex['default_album_flow']=columns(bytes(n.u.mem_read(n.pixels['default_album_flow'],160*160*4)))
    ring_tex=[tex[n.loads[1+(i+2)%3]] for i in range(15)]
    assert host_render(ring_tex,[(0,(1<<15)-1)],still=True)[0]==n.draws[0][5],size; passed()
# A repaint in place draws again without rendering; a quarter turn renders from the live offset.
instructions[0]=0; paint(m); assert len(m.draws)==2 and instructions[0]<rest_cost//20
m.word(s+O['SLIDE_OFFSET'],-O['CF_STRIDE']//4); instructions[0]=0; paint(m); turn_cost=instructions[0]
cost_line('coverflow first paint',rest_cost); cost_line('coverflow turn frame',turn_cost)
assert m.draws[-1][5]!=m.draws[0][5] and len(m.loads)==4 and turn_cost>rest_cost//2; passed()
m.u.hook_del(counter)
m.word(s+O['SLIDE_OFFSET'],0); paint(m)
# The wheel's centre press clicks the centre child, which opens its tracks.
m.word(s+O['SLIDE_INDEX'],2); m.tracks(2)
assert m.query[:2]==('getMusicByAlbum','Album 2') and not m.nodes[m.get(s+O['W_PARENT'])]['visible']; passed()
# Closing releases the frame and the textures; allocation failure keeps the flat covers.
m.close(); assert m.destroyed==m.frames; passed()
m=Starved(); m.open(); s=m.slide
assert cf_geometry(m,s)==(0,24,375,160) and all(m.nodes[c].get('image') for c in m.nodes[s]['children'])
paint(m); assert not m.draws; passed()

# The covers held by the thumb (docs/internals.md#coverflow-thumb): each UI pass reads the wheel raw,
# and nothing it did with ticks is lost. test/coverflow.py has the follower's numbers on the host; here, on the
# real payload, who owns the wheel and what guards it.
CF_DEFINES={k:int(v) for k,v in re.findall(r'^#define (\w+) (\d+)',(ROOT/'src/ui/coverflow/coverflow.h').read_text(),re.M)}  # LD_SLOTS, CF_FOLD_MS ...
def tpaint(m): m.call(address=HOOKS['widget_on_paint_border'][0],args=(m.slide,m.canvas,0,0),gap=0,clear=False,count=50_000_000,debounce=True)
# Raw on the covers, each pass; a turn writes the offset itself and no tick or animator is about.
# The shelf's texture pool is allocated at the open: going by letters adds the rest (below).
for theme in ('',):
    m=DepthMachine(albums=9)
    m.open(); m.handlers[sleep_hook+12]='stock_sleep'; m.fresh=1
    tp(m); assert traw(m)==2 and not m.slides,theme
    assert (15+1)*160*160*4 in m.live.values(),theme  # CF_WIDE and the placeholder, whatever Fast Navigation says
    thold(m); tp(m,-30); assert toff(m)<0 and not m.slides and m.get(m.slide+O['SLIDE_ANIMATOR'])==0 and not m.get(ps['wheel_travel']),theme
    trest(m); assert toff(m)==0,theme; passed()
# wheel_raw never stays set: each way off the covers gives the wheel back at the next pass, the travel gone, the
# covers landed on what was shown (a finger on the screen lets them run down), and coming back takes it again.
for name,off,on in thumb_exits():
    m=thumb_page(); m.scheduling=0; tp(m); assert traw(m)==2,name
    thold(m); tspin(m,300,-30); assert toff(m)<0,name; m.word(ps['wheel_travel'],-99&0xffffffff)
    off(m); tp(m); assert traw(m)==0 and not m.get(ps['wheel_travel']),name
    if name=='finger':
        for _ in range(150): tp(m)
    assert toff(m)==0 and m.get(m.slide+O['SLIDE_ANIMATOR'])==0,name
    index=tindex(m); m.word(ps['wheel_travel'],-99&0xffffffff); tp(m); assert toff(m)==0 and traw(m)==0 and tindex(m)==index,name
    on(m); tp(m); assert traw(m)==2 and not m.get(ps['wheel_travel']) and tindex(m)==index,name; passed()
# Closing the page, Return's way: the wheel's back with it; the album named is the one kept.
m=thumb_page(); tp(m); thold(m); tspin(m,300,-30); shown=tcaption(m); m.close(); m.slide=0; to_other(m); tp(m); assert traw(m)==0
tp(m); assert m.get(ps['wheel_raw'])==0; passed()
# Whoever owns the wheel next keeps it: Bricks' and a card game's flag, left alone once the covers are gone...
m=thumb_page(); tp(m); to_other(m); tp(m); assert traw(m)==0; m.word(ps['wheel_raw'],1)
for _ in range(5): tp(m)
assert traw(m)==1; m.word(ps['wheel_raw'],0); passed()
# ... and Now Playing's lyrics, in the same pass, either way round, each writing what it decides.
m=thumb_page(); tp(m); assert traw(m)==2; page=m.page
m.handlers[playing+12]='stock_playing'; scrub_page(m=m); m.lyric_size=9; m.fail_calloc=True
rows=[m.node('label') for _ in ROWS]
for i,r in enumerate(rows): m.word(r+O['W_Y'],sum(ROWS[:i])); m.word(r+O['W_H'],ROWS[i])
m.lrc=m.node('scroll_view','scroll_lrc',rows); m.word(m.lrc+O['W_H'],178); m.word(m.lrc+O['VIEW_CONTENT_H'],sum(ROWS))
m.np=m.node('slide_view','slide_view',[m.lrc],value=1); m.nodes[m.win]['children'].append(m.np)
assert m.call(address=playing,args=(m.win,7,0,0),gap=0)==0
tp(m); assert traw(m)==1,traw(m)  # the lyrics'
for _ in range(3): tp(m)
assert traw(m)==1
m.top=page; tp(m); tp(m); assert traw(m)==2  # back, past the pass where lyric_poll lets go
for _ in range(3): tp(m)
assert traw(m)==2; m.top=m.win; tp(m); assert traw(m)==1; passed()
# Stock's lockout after Centre or Return keeps its first two tenths, as ringnav does for ticks; Return's stop;
# no frame in WHEEL_FRESH_MS: their travel moves nothing, and is gone.
for gate,clear in ((lambda m:m.byte(O['KEY_LOCKOUT'],8),lambda m:m.byte(O['KEY_LOCKOUT'],8-O['LOCKOUT_KEEP'])),
                   (lambda m:m.word(ps['wheel_mute'],1),lambda m:m.word(ps['wheel_mute'],0)),
                   (lambda m:setattr(m,'fresh',0) or m.word(ps['wheel_frame_at'],m.now-O['WHEEL_FRESH_MS']),lambda m:setattr(m,'fresh',1))):
    m=thumb_page(); tp(m); thold(m); gate(m); tp(m,-50); assert toff(m)==0 and not m.get(ps['wheel_travel']) and traw(m)==2
    clear(m); tp(m,-50); tp(m); assert toff(m)<0; passed()  # a pass on: one pass's burst is held to the cap
# A turn times the idle loop and the screen itself, and clicks once an album; the thumb holding still doesn't keep
# the screen on.
m=thumb_page(); tp(m); thold(m); m.calls=[]
for _ in range(20*3): tp(m,-2,ms=60)
assert len(did(m,'reset_poweroptions_timer'))>=20*3-2 and len(did(m,'buzzeer_switch'))==3
m.calls=[]
for _ in range(10): tp(m)
assert not did(m,'reset_poweroptions_timer') and not did(m,'buzzeer_switch'); passed()
# At the cap for jump_ms a spin goes by letters, as Minimal's wheel does. Fast Navigation off, 1.7.6's: the covers
# flow on and each names the next letter's first album, its letter shown, jump_pace apart. Once in, a turn from
# fast_at keeps them, one each jump_ticks; slowing under fast_at gives albums back under the thumb, and a lift lands
# on the letter's first album. None of the held row, its entry or fold, nor the letters' slots or stage.
# With Fast Navigation on: the first carries the covers on to the next
# letter's first album, each after slides the row there through the albums between (slide_ms), its letter held (no
# LETTER_MS timer) and a click at the step; past the last letter, round to the first, and back from the first to the
# last, as the albums wrap.
# Once in, any turn keeps them, one each jump_ticks, back or slow; only a lift ends them: the row arrives, then folds
# back out, a frame each pass, then rests on the album named.
def first(seen): return all(FRUIT[i][0]!=FRUIT[i-1][0] for i in seen if i)
def plain(m): return not m.get(ps['th']+TH_AT['jump']) and not m.get(ps['th']+TH_AT['fold']) and (64-15)*160*160*4 not in m.live.values()
m=DepthMachine(albums=9)  # Fast Navigation off
for r,name in zip(m.albums,FRUIT): m.word(r+O['REC_ALBUM'],m.string(name))
m.open(); m.handlers[sleep_hook+12]='stock_sleep'; m.fresh=1
tp(m); thold(m); tspin(m,300,-30); assert not letter_on(m)  # 318 ticks/s; at the cap, short of jump_ms
seen={tcaption(m)}; m.calls=[]
for _ in range(50): tspin(m,17,-30); seen.add(tcaption(m)); tpaint(m); assert plain(m)
assert letter_on(m) and len({c[0] for c in seen})>=4 and did(m,'buzzeer_switch')
seen={tcaption(m)}
for _ in range(40): tspin(m,17,-4); seen.add(tcaption(m))  # 42 ticks/s: a letter a beat, 9 passes or so
assert letter_on(m) and len({c[0] for c in seen})>=2 and plain(m)
tspin(m,100,-1); index=tindex(m); tspin(m,500,-1)  # 11 ticks/s
assert tindex(m)!=index or toff(m)!=0
trest(m); assert toff(m)==0 and tcaption(m)==FRUIT[tindex(m)] and plain(m); passed()
m=DepthMachine(albums=9); m.config['BIGLIBRARY']='1'  # Fast Navigation
for r,name in zip(m.albums,FRUIT): m.word(r+O['REC_ALBUM'],m.string(name))
m.open(); m.handlers[sleep_hook+12]='stock_sleep'; m.fresh=1
m.word(m.slide+O['SLIDE_INDEX'],5)  # from Date: past big_jump_ms and the entry, round the nine to an early letter
tp(m); assert (15+1)*160*160*4 in m.live.values()  # opened on: no slot held for the half copies, made in a buffer of their own
thold(m); tspin(m,200,-30); assert not m.get(ps['th']+TH_AT['jump'])  # 318 ticks/s; at the cap, short of big_jump_ms
for _ in range(40):
    if m.get(ps['th']+TH_AT['jump']): break
    tspin(m,17,-30)
assert m.get(ps['th']+TH_AT['jump']) and tfloat(m,'enter')>0  # by letters, the entry first
seen=[ttarget(m)]; m.calls=[]; slid=0
for _ in range(60):  # the entry: enter_albums at the cap's 20 albums a second; then a letter a pass or so
    if seen[-1]==8: break
    tspin(m,17,-30); i=ttarget(m)
    if seen[-1]!=i: seen.append(i); slid|=toff(m)!=0  # on its way, part through an album
    n=len(m.draws); tpaint(m); assert len(m.draws)==n+1  # a frame mid-slide
assert not letter_on(m) and len(seen)>=4 and seen[1:]==sorted(seen[1:]) and seen[-1]==8 and first(seen[1:]) and slid
assert did(m,'buzzeer_switch'); tarrive(m); assert tindex(m)==8 and toff(m)==0 and tcaption(m)==FRUIT[8]
for back,to in ((-30,0),(30,8)):  # on past the last: the first letter's first album; back past it: the last's
    m.calls=[]
    for _ in range(10):
        if ttarget(m)==to: break
        tp(m,back)
    assert ttarget(m)==to and did(m,'buzzeer_switch') and not letter_on(m)
    tarrive(m); assert tindex(m)==to and toff(m)==0 and tcaption(m)==FRUIT[to]
seen=[tindex(m)]
for _ in range(30):  # 42 ticks/s back, under half the cap's: a letter back each 7 passes or so
    tspin(m,17,4); i=ttarget(m)
    if seen[-1]!=i: seen.append(i)
assert 4<=len(seen)<=6 and seen==sorted(seen,reverse=True) and first(seen)
tspin(m,100,-2); index=ttarget(m); tspin(m,500,-2)  # 21 ticks/s, under fast_at: letters still
assert ttarget(m)>index and first([ttarget(m)]) and not letter_on(m)
tarrive(m); assert tindex(m)==ttarget(m) and toff(m)==0 and tcaption(m)==FRUIT[tindex(m)]
for _ in range(O['LETTER_MS']//17+2): tp(m)  # the thumb resting, past LETTER_MS: the letter's still drawn
m.letters=[]; tpaint(m); assert [l['text'] for l in m.letters]==[FRUIT[tindex(m)][0]]
index=tindex(m); m.word(ps['wheel_held'],0); tp(m); tp(m); tp(m)  # past contact_ms
for _ in range(17):  # 289 ms of CF_FOLD_MS
    m.calls=[]; tp(m); assert ('widget_invalidate_force',m.slide) in [c[:2] for c in m.calls] and tindex(m)==index and toff(m)==0
trest(m); assert tindex(m)==index and toff(m)==0 and tcaption(m)==FRUIT[index]
m.letters=[]; tpaint(m); assert not m.letters; passed()
# Fast Navigation's letters last till the lift, so they start at a faster spin of their own: big_jump_at for big_jump_ms,
# where off keeps 1.7.6's jump_at for jump_ms. 42 and 64 ticks/s, held past jump_ms, stay albums with it on and go by
# letters off; on, letters start big_jump_ms after the rate reaches big_jump_at.
for big in (1,0):
    for units in (-4,-6):
        m=fruit_page(big); rate=-units*36/200/.017  # ticks/s
        assert (cfs(m,'jump_at'),cfs(m,'jump_ms'),cfs(m,'big_jump_at'),cfs(m,'big_jump_ms'))==(32,700,75,240)
        assert cfs(m,'jump_at')<rate<cfs(m,'big_jump_at')
        thold(m); tspin(m,cfs(m,'jump_ms')+600,units)
        assert (not m.get(ps['th']+TH_AT['jump']) and not letter_on(m)) if big else letter_on(m)
        trest(m); passed()
m=fruit_page(1); thold(m); t=0; at=None
while not m.get(ps['th']+TH_AT['jump']) and t<2000:
    tp(m,-30); t+=17  # 318 ticks/s
    if at is None and tfloat(m,'rate')>=cfs(m,'big_jump_at'): at=t
assert at is not None and cfs(m,'big_jump_ms')-17<=t-at<=cfs(m,'big_jump_ms')+17; passed()
# The Year sort's years (CF_YEAR, 1<<31) are held as letters are: the digits in a box as tall as the letter's, as wide as
# they need with the letter's padding, centred; undated, an en dash in the letter's own square.
m.char_px=30.0; LB=O['LETTER_BOX']; sw,sh=(signed(m.get(m.slide+O[k])) for k in ('W_W','W_H'))
for px in (O['LETTER_PX'],):
    for key,text in ((1<<31|1994,'1994'),(1<<31,'\u2013')):
        m.call(address=ps['coverflow_letter_hold'],args=(m.slide,key,0,0),gap=0); m.letters=[]; m.rounded=[]; tpaint(m)
        assert [l['text'] for l in m.letters]==[text] and m.letters[0]['font'][1]==px,m.letters
        bw=max(LB,int(m.char_px*len(text))+LB-px); box=((sw-bw)//2,(sh-LB)//2,bw,LB)
        assert m.letters[0]['rect']==box and (bw>LB)==(len(text)==4),(px,m.letters)
        assert [r['rect'] for r in m.rounded if r['kind']=='fill' and r['color']==O['LETTER_ALPHA']<<24|O['FILL_RGB']]==[box]
m.call(address=ps['coverflow_letter'],args=(m.slide,0,0,0),gap=0); m.letters=[]; tpaint(m); assert not m.letters; passed()
# A page closed under its held letter (Return, the thumb still on the wheel) takes the letter with it: no lift is left
# to end it, and the next widget at the slide's address would wear it.
m.call(address=ps['coverflow_letter_hold'],args=(m.slide,ord('B'),0,0),gap=0); m.letters=[]; tpaint(m); assert [l['text'] for l in m.letters]==['B']
m.close(); m.letters=[]; tpaint(m); assert not m.letters; passed()
# chord_gate: Centre under a held Return is dropped whole while the wheel's raw, the covers not landed for it.
m=thumb_page(); tp(m); thold(m); tspin(m,300,-30); off=toff(m)
assert twake(m,O['EVT_KEY_DOWN'],O['KEY_RETURN']) and not twake(m,O['EVT_KEY_DOWN']) and toff(m)==off and m.top==m.page; passed()
# hold_wheel: ticks while the page slides in wait, raw off, and play in as a step; the turn going on takes over from
# that step, its goal kept. A tick the queue still held as the wheel went raw goes nowhere.
m=thumb_page(); m.animating=1; tp(m); assert traw(m)==0 and m.call(gap=100)==11 and m.call(gap=20)==11 and not m.slides and toff(m)==0
m.animating=0; m.advance(40); a=m.get(m.slide+O['SLIDE_ANIMATOR']); assert a and signed(m.get(a+O['ANIM_X_TO']))<0
tp(m,ms=1); assert traw(m)==2 and m.get(m.slide+O['SLIDE_ANIMATOR'])==a
held=signed(m.get(a+O['ANIM_X_TO'])); thold(m)
m.u.mem_write(m.slide+O['SLIDE_OFFSET'],struct.pack('<i',-20)); tp(m,-10)
assert m.get(m.slide+O['SLIDE_ANIMATOR'])==0 and did(m,'widget_animator_destroy') and -held//O['CF_STRIDE']>=0 and not m.slides
off=toff(m); assert m.call(gap=0)==11 and m.get(m.slide+O['SLIDE_ANIMATOR'])==0 and toff(m)==off
trest(m); assert toff(m)==0; passed()
# The arch's cost, in instructions: fully formed, within a mid-turn frame's ceiling. What a frame costs on the device is measured
# with the --dev gaps; this keeps a change from quietly doubling it.
m=thumb_page(); n=[0]; h=m.u.hook_add(UC_HOOK_BLOCK,lambda u,a,size,x: n.__setitem__(0,n[0]+size//4),begin=BASE,end=SCRATCH-1)
tp(m); tpaint(m); assert m.draws; m.word(m.slide+O['SLIDE_OFFSET'],-O['CF_STRIDE']//4); n[0]=0
m.word(m.slide+O['SLIDE_ANIMATOR'],1)  # a step's frame, the covers moving (no animator is ever called by a paint)
tpaint(m); turn_cost=n[0]; m.word(m.slide+O['SLIDE_ANIMATOR'],0); m.word(m.slide+O['SLIDE_OFFSET'],0); thold(m); no_letters(m); tspin(m,600,-110); assert struct.unpack('<f',m.u.mem_read(ps['th']+156,4))[0]>.9  # th.arch: formed (Fast Navigation off)
n[0]=0; draws=len(m.draws); tpaint(m); row_cost=n[0]; m.u.hook_del(h); assert len(m.draws)==draws+1 and turn_cost>1000000 and row_cost<6_450_000,row_cost; passed()  # 6.02 million measured, the facing cover's 123 px columns over its neighbours': within the ceiling a turn's frame has below
assert turn_cost<6_450_000,turn_cost  # a frame a quarter turn on, the covers moving, a little over the 6.38 million it measured: a dearer one fails
cost_line('coverflow arch turn frame',turn_cost); cost_line('coverflow arch row frame',row_cost)
# Going by letters, as MIPS, both leans: the held row, at rest and part through an album as it slides,
# the fold half-way and the entry half-way (the facing point running) and 85% in (the row going on) draw byte for byte what
# the host draws. Each is under its FRAME_BOUND (the renderer's own instructions), set a little over the largest count clang
# 17, 18 and 23 build it to (its line gives 1's and 3's), the held row's 11 to 13 covers on the screen no dearer than
# the rest pose's; the shelf moving (as a direct render is), on a whole album and a quarter turn on, all of its ring: 5.2 to
# 5.4. Still, the page's own frame is the seven, 4.8. Each
# holds the last pass's R and B swap into the screen's BGRA8888, 4 a pixel, which spares stock's blend of the frame, 36 a
# pixel that is not counted here (image_blend against image_copy).
wide=[cover_pixels(200+j) for j in range(15)]; ALL=(1<<15)-1; FRAME_BOUND={0:5_600_000,1:4_600_000,2:4_350_000,3:4_700_000}  # 1 and 3: #329's shelf, Minimal's held row 4.47 million and its entry 4.53 (4.66 as clang 17 builds it)
TETHER_CF={k:v for k,v in theme_builtin().items() if k.startswith('cf.')}
for name,style in (('Tether',TETHER_CF),):
    cases=[(0,ALL),(16384,ALL)]+[c for lean in (1,-1) for c in ((0,ALL,1,lean,-3200*lean),(20000*lean,ALL,1,lean,-3200*lean),(0,ALL,2,lean,CF_DEFINES['CF_FOLD_MS']//2,-3200*lean),
                                                              (-8192*lean,ALL,3,lean,-2500*lean,style['cf.enter_albums']*500),
                                                              (-8192*lean,ALL,3,lean,-2500*lean,style['cf.enter_albums']*150))]
    want=host_render(wide,cases,style)
    m=DepthMachine()
    tex=m.big_alloc(15*160*160*4); m.u.mem_write(tex,b''.join(wide)); ring=m.big_alloc(60); frame=m.big_alloc(4*O['CF_VIEW_W']*style['cf.view_h'])
    for k in range(15): m.word(ring+4*k,tex+k*160*160*4)
    n=[0]; h=m.u.hook_add(UC_HOOK_BLOCK,lambda u,a,size,x: n.__setitem__(0,n[0]+size//4),begin=BASE,end=SCRATCH-1)
    for c,host in zip(cases,want):
        th_set(m,*c[2:]); n[0]=0
        m.call(address=ps['coverflow_render'],args=(frame,O['CF_VIEW_W'],c[0],ring+16),gap=0,count=50_000_000)
        assert bytes(m.u.mem_read(frame,len(host)))==host,(name,c)
        assert n[0]<FRAME_BOUND.get(c[2] if len(c)>2 else 0,1<<30),(name,c,n[0])
        cost_line(f'coverflow render {name} {cases.index(c)}',n[0])
    m.u.hook_del(h); th_set(m); passed()
# Going by letters, as MIPS, the held row from half copies: each album's <key>.jpg.half read whole (80 x 80 texels, raw)
# by the loader (its thread's body run at each wake-up, as the emulator runs no threads), LD_SLOTS a paint, nearest the
# middle of the window of the letter gone to first, spread two by two into its texture, mid-slide the frame byte for byte
# the host's from the same copies and the same held row (its window's middle, round the nine albums, one of the nine); one
# cut short is none, its own art decoding instead.
# The release build carries no dev-only code (the gap log's).
assert ('gaps' in payload_syms)==bool(manifest['dev'])  # the gap log
PAINT_BOUND=5_250_000
for cut in (False,True):
    m=HalfMachine(albums=9); m.cut=cut; m.config['BIGLIBRARY']='1'
    n=[0]; h=m.u.hook_add(UC_HOOK_BLOCK,lambda u,a,size,x: n.__setitem__(0,n[0]+size//4),begin=BASE,end=SCRATCH-1)  # before any code runs
    for r,name in zip(m.albums,FRUIT): m.word(r+O['REC_ALBUM'],m.string(name))
    m.open(); m.handlers[sleep_hook+12]='stock_sleep'; m.fresh=1
    tp(m); thold(m); tspin(m,200,-30)
    for _ in range(80):  # into letters (enter_albums at the cap's speed), the row on its way to the letter
        if m.get(ps['th']+TH_AT['jump']) and tfloat(m,'enter')<=0 and tfloat(m,'pos')!=tfloat(m,'goal'): break
        tspin(m,17,-30)
    pos=tfloat(m,'pos'); assert tfloat(m,'goal')!=pos and tfloat(m,'enter')<=0
    m.opened=[]; m.loads=[]; tpaint(m); assert len(m.opened)==min(CF_DEFINES['LD_SLOTS'],9) and m.wakes==1
    LETTERS_HEAP=((64-15)*160*160*4,CF_DEFINES['LD_SLOTS']*80*80*4)  # FX_POOL's slots past the shelf's, the loader's stage
    assert all(b in m.live.values() for b in LETTERS_HEAP)
    tpaint(m)
    if cut:  # each copy cut short: every album's own art, decoded
        assert len(m.opened)==9 and len(m.loads)==9; passed(); continue
    assert len(m.opened)==9 and not m.loads  # nine albums round the ring, all from their copies, no decode
    q=math.floor(pos+.5); frac=int(struct.unpack('<f',struct.pack('<f',pos-q))[0]*65536); c=(tindex(m)+q)%9
    lean=signed(m.get(ps['th']+TH_AT['lean']))
    held=(*(tfloat(m,f) for f in ('hold_lead','hold_run','hold_xrun','hold_xs')),signed(m.get(ps['th']+TH_AT['hold_k'])))
    case=(frac,ALL,4,lean,0,0,*held); style=TETHER_CF
    sh,sh0=host_render([cover_pixels(0)]*15,[case,(0,*case[1:])],style,windows=True)[1]  # the window's middle, the host's from the same held row, and at its letter
    g=(tindex(m)+math.floor(tfloat(m,'goal')+.5)+sh0)%9  # the middle of the window of the letter gone to
    near=[0]+[o for d in range(1,5) for o in (d,-d)]  # fx_window's order: nearest that window's middle first
    tex={(g+o)%9:spread(m.files[p]) for o,p in zip(near,m.opened)}
    host=host_render([tex[(c+sh+k-7)%9] for k in range(15)],[case],style)[0]
    assert m.draws[-1][5]==host,(frac,lean,sh)
    # One whole paint going by letters, a pass on, the row still sliding (its window found twice, the loads all made, the
    # render, the big letter): under PAINT_BOUND, set over the 5.0 million it measured (5.2 as clang 17 and 18 build it), the
    # last pass putting the paper under every pixel, opaque.
    tp(m); assert tfloat(m,'pos')!=tfloat(m,'goal'); draws=len(m.draws); n[0]=0
    tpaint(m); m.u.hook_del(h); assert len(m.draws)==draws+1 and n[0]<PAINT_BOUND,n[0]
    cost_line(f'coverflow letters paint cut={int(cut)}',n[0])
    trest(m); tpaint(m); assert LETTERS_HEAP[0] not in m.live.values() and LETTERS_HEAP[1] in m.live.values()  # landed: the slots freed, the stage kept
    m.close(); assert not any(b in m.live.values() for b in LETTERS_HEAP); passed()  # the page closed: the stage too

# A thread lowers itself (thread_lower(idle)): nice 19 through setpriority (o32 4097) on its own tid (gettid, 4222), and its
# reads, with idle (the loader, its first call), in the idle I/O class (ioprio_set, 4314, IOPRIO_WHO_PROCESS), best
# effort's lowest level when the kernel refuses idle; without (playlist art's worker, which holds stock's art locks) in
# best effort's lowest level alone. It returns what took (1: nice 19, plus the class << 1). Playlist art's worker does so
# first, once, so its reads and the ffmpeg runs it forks (which inherit both) stay below the player and the UI.
lower=payload_syms['thread_lower']
for address,idle,refused in ((lower,1,False),(lower,1,True),(lower,0,False),(lower,0,True),(payload_syms['pl_worker'],0,False)):
    m=Machine(); sc=[]
    def syscall(u,intno,unused,sc=sc,refused=refused,idle=idle):
        n,a,b,c=(u.reg_read(r) for r in (UC_MIPS_REG_V0,*REGS[:3])); sc.append((n,a,b,c)); bad=n==4314 and refused and (c==3<<13 or not idle)
        u.reg_write(UC_MIPS_REG_A3,int(bad)); u.reg_write(UC_MIPS_REG_V0,1 if bad else 321 if n==4222 else 0)
    m.u.hook_add(UC_HOOK_INTR,syscall)
    took=m.call(address=address,args=(idle,0,0,0),gap=0)
    tries=[(4314,1,321,3<<13)]*idle+[(4314,1,321,2<<13|7)]*(not idle or refused)
    assert [x[0] for x in sc[:1]]==[4222] and sc[1:2+len(tries)]==[(4097,0,321,19)]+tries,sc
    if address==lower: assert took==1|(0 if refused and not idle else 2 if refused or not idle else 3)<<1,took
    passed()

# Playlist art's SQLite stays off the UI thread: a rebuild's refresh only asks the worker (a thread, no sqlite3_open or
# _exec here), and an ask before its first read lands answers none and opens nothing. USB Storage joins that worker
# before stock's page takes the card, and none starts again while its page is there. Stock's lazy open of its shared connection (0x5c8d30) calls stock_db_open from
# 0x5c8d64, which sets the busy timeout on the connection it opened, so stock's writers wait out the worker's read.
m=PlArtMachine(); url=m.alloc(600)
m.call(address=payload_syms['playlist_art_refresh'],args=(0,0,0,0),gap=0)
assert m.call(address=payload_syms['playlist_art'],args=(3,m.string('Mix'),1,url),stack=(600,),gap=0)==0
assert not m.sql and m.threads==1 and m.get(payload_syms['pl']+20)==1; passed()
m.call(address=HOOKS['usbmode_page_init'][0],args=(0,0,0,0),gap=0)
assert m.order==[('join',0x77),('stock',0)],m.order
m.usb=1; m.call(address=payload_syms['playlist_art_refresh'],args=(0,0,0,0),gap=0)
assert m.call(address=payload_syms['playlist_art'],args=(3,m.string('Mix'),1,url),stack=(600,),gap=0)==0
assert m.threads==1 and m.get(payload_syms['pl']+20)==0; passed()
demo=(B/'demo').read_bytes(); assert STOCK_DB_OPEN[0]==0x5c8d64
assert struct.unpack_from('<I',demo,fileoff(demo,0x5c8d64))[0]==jal(payload_syms['stock_db_open'])
m=PlArtMachine(); m.u.reg_write(UC_MIPS_REG_GP,0xa3aae0)
assert m.call(address=0x5c8d30,args=(m.string('/mnt/data/database.db'),0,0,0),gap=0)==1
# stock's own pragma (since V1.36) on the connection it has just opened, after the hook's
assert m.sql==[('open','/mnt/data/database.db'),('exec',0xdb,'PRAGMA busy_timeout=500'),('exec',0xdb,'PRAGMA auto_vacuum=INCREMENTAL;')],m.sql; passed()

# Centre opens the album the caption names, at once, however far ahead of the covers that is (letters off).
m=thumb_page(); tp(m); thold(m); no_letters(m); tspin(m,600,-110); shown=tcaption(m); assert toff(m)!=0
assert m.confirm()==11 and toff(m)==0 and tcaption(m)==shown
index=tindex(m); assert m.dispatched()[-1][1]==m.nodes[m.slide]['children'][index] and shown==f'Album {index}'; passed()

print(f'Coverflow depth on MIPS: {rest_cost} instructions for the first paint (decoding the covers in reach, then the frame), {turn_cost} for a frame a quarter turn on (payload only; stock drawing mocked)')

# Home's Split pan (DRIFT_*): the cover is box filtered once to its fit zoomed DRIFT_ZOOM_PCT, sharpened
# [-1,6,-1]/4 a side (home_sharpen) and bordered by its edges, and each paint of the art (its own
# image empty) draws the panel from that at the pan's 1/256 px position, cubic B-spline, so it
# moves by fractions of a pixel at a sharpness that hardly changes with the phase. Each axis is a
# linear ping-pong of its own period across the zoom's margin, from the unzoomed crop. One timer
# runs it while Home is on top, lit and still; a step repaints only the panel.
SPLIT=O['HOME_SPLIT_W']; PW=375-SPLIT; X,Y,TICK=O['DRIFT_X_MS'],O['DRIFT_Y_MS'],O['DRIFT_TICK_MS']
m=DepthMachine(); pan_counter=m.u.hook_add(UC_HOOK_BLOCK,count_block,begin=BASE,end=SCRATCH-1)  # before any code is cached
m.budget=80_000_000  # filtering and sharpening a 1914 px cover passes 50 million
m.open(); m.top=m.home; m.word(m.home+O['W_PARENT'],m.wm); np=m.node('window','playing_page')
m.byte(syms['g_playcover_type'],1); m.u.mem_write(syms['g_lastcover_url'],b'/p/A\0')
def paint_home(): m.call(address=HOOKS['widget_on_paint_background'][0],args=(m.home,m.canvas,0,0),gap=0)
def drifts(): return [t for t in m.timers.values() if t[1]==payload_syms['home_drift']]
def invalidated(): return [(c[1],c[2] and tuple(signed(m.get(c[2]+4*i)) for i in range(4))) for c in m.calls if c[0]=='widget_invalidate_force']
def tex_of(w,h):  # the last cover loaded (opaque) as home_tex leaves it, and its zoomed size
    url,=m.pixels; px=struct.unpack(f'<{w*h}I',bytes(m.u.mem_read(m.pixels[url],w*h*4)))
    fw,fh=(PW,-(-PW*h//w)) if PW*h>290*w else (-(-290*w//h),290); tw,th=fw*O['DRIFT_ZOOM_PCT']//100,fh*O['DRIFT_ZOOM_PCT']//100
    out=[]
    for y in range(th):
        y0=y*h//th; y1=max((y+1)*h//th,y0+1)
        for x in range(tw):
            x0=x*w//tw; x1=max((x+1)*w//tw,x0+1); n=r=g=b=0
            for sy in range(y0,y1,(y1-y0+3)//4):  # at most 4 x 4 samples
                for p in px[sy*w+x0:sy*w+x1:(x1-x0+3)//4]: r+=p&255; g+=p>>8&255; b+=p>>16&255; n+=1
            out.append(0xff000000|r//n|g//n<<8|b//n<<16)
    def sharpen(line):  # home_sharpen: [-1,6,-1]/4 a channel, rounded and clamped, the ends their own neighbours
        return [0xff000000|sum(min(max((6*q-p-n_+2)>>2,0),255)<<s for s,p,q,n_ in ((s,a>>s&255,b>>s&255,c_>>s&255) for s in (0,8,16)))
                for a,b,c_ in zip([line[0]]+line[:-1],line,line[1:]+[line[-1]])]
    rows=[sharpen(out[y*tw:(y+1)*tw]) for y in range(th)]  # across, then down
    cols=[sharpen([rows[y][x] for y in range(th)]) for x in range(tw)]
    rows=[[c_[y] for c_ in cols[:1]+cols+cols[-1:]*2] for y in range(th)]  # the edges a texel left and above, two right and below
    rows=rows[:1]+rows+rows[-1:]*2
    return dict(px=[p for r in rows for p in r],ts=tw+3,u0=(fw-PW)//2,v0=(fh-290)//2,rx=tw-fw,ry=th-fh)
def at(r,period,t): t%=2*period; return r*256*((t if t<period else 2*period-t)>>4)//(period>>4)
def framed(c,t):  # the panel at phase t, as home_render filters it: across each cover row, then down
    u,v=c['u0']*256+at(c['rx'],X,t),c['v0']*256+at(c['ry'],Y,t); ts,px=c['ts'],c['px']
    wx,wy=bspline(u&255),bspline(v&255); i=(v>>8)*ts+(u>>8)  # texel -1, -1 from u, v
    rows=[[tap4(*px[j+x:j+x+4],wx) for x in range(PW)] for j in range(i,i+293*ts,ts)]
    out=[tap4(*k,wy) for y in range(290) for k in zip(*rows[y:y+4])]
    return struct.pack(f'<{len(out)}I',*out)
def drawn():
    n=len(m.draws); m.call(address=HOOKS['widget_on_paint_border'][0],args=(m.art,m.canvas,0,0),gap=0)
    assert len(m.draws)==n+1 and m.draws[-1][3]==(0,0,PW,290) and m.draws[-1][4]&1,m.draws[n:]
    return m.draws[-1][5]
# 319 square: fits 290 and zooms to 319, a texel a pixel; 638 square: each texel 2 x 2 averaged;
# 1914 square: 6 x 6 sampled 3 x 3.
m.art_size=(319,319); m.pixels.clear(); paint_home(); c=tex_of(319,319)
assert m.nodes[m.art]['image']=='' and [signed(m.get(m.art+O[k])) for k in ('W_X','W_Y','W_W','W_H')]==[SPLIT,0,PW,290]
assert (c['u0'],c['v0'],c['rx'],c['ry'])==((290-PW)//2,0,29,29) and not drifts()
assert drawn()==framed(c,0) and ('bitmap_lock_buffer_for_write',) in [x[:1] for x in m.calls]
assert drawn()==framed(c,0) and ('bitmap_lock_buffer_for_write',) not in [x[:1] for x in m.calls]  # unmoved: not rendered again
paint_home(); m.advance(0); assert len(drifts())==1  # it arms on the next paint
m.calls.clear(); m.advance(TICK); assert set(invalidated())=={(m.home,(SPLIT,0,PW,290))},invalidated()
assert drawn()==framed(c,TICK)!=framed(c,0)  # a tick moves it by a fraction of a pixel
m.advance(1000-TICK); assert drawn()==framed(c,1000) and len(drifts())==1; passed()
m.advance(TICK); instructions[0]=0; assert drawn()==framed(c,1000+TICK); frame_cost=instructions[0]
# A stalled loop steps at most DRIFT_MAX_STEP_MS.
tid=next(t for t,v in m.timers.items() if v[1]==payload_syms['home_drift']); m.timers[tid]=(m.now+5000,*m.timers[tid][1:])
m.advance(5000); t=1000+TICK+O['DRIFT_MAX_STEP_MS']; assert drawn()==framed(c,t); passed()
# Another window on top, the screen off, the lock screen or a slide: the next step removes the
# timer and nothing repaints until Home paints again, resuming at the same phase with one timer.
for cover_up in (lambda: setattr(m,'top',np),lambda: m.byte(syms['g_backlight_status'],0),
                 lambda: m.byte(syms['g_lockscreen_pageflag'],1),lambda: setattr(m,'animating',1)):
    cover_up(); m.advance(TICK); assert not drifts()
    m.calls.clear(); m.advance(2000); assert not invalidated()
    paint_home(); assert not drifts()  # still not showing
    m.top=m.home; m.byte(syms['g_backlight_status'],1); m.byte(syms['g_lockscreen_pageflag'],0); m.animating=0; added=0
    for _ in range(5): m.calls.clear(); paint_home(); added+=sum(x[:2]==('timer_add',payload_syms['home_drift']) for x in m.calls)
    assert len(drifts())==1 and added==1 and drawn()==framed(c,t)
    m.advance(400); t+=400; assert drawn()==framed(c,t)
passed()
# Layout (Home or Theme changed) drops the timer and reloads the cover; a new cover keeps the phase,
# and a large one is box filtered.
m.call(address=payload_syms['coverflow_home_layout'],args=(0,0,0,0),gap=0); assert not drifts()
paint_home(); assert drawn()==framed(c,t); paint_home(); assert len(drifts())==1
m.art_size=(638,638); m.pixels.clear(); m.byte(syms['g_playcover_type'],2)
instructions[0]=0; paint_home(); filter_cost=instructions[0]; c=tex_of(638,638)
assert drawn()==framed(c,t) and len(drifts())==1
m.art_size=(1914,1914); m.pixels.clear(); m.byte(syms['g_playcover_type'],1)
instructions[0]=0; paint_home(); big_cost=instructions[0]; m.u.hook_del(pan_counter); c=tex_of(1914,1914); assert drawn()==framed(c,t); passed()
# A player cover too long for DRIFT_TEXELS stays still, even with a Coverflow thumbnail that
# could pan; neither arms the timer.
m.art_sizes={'externpic.jpg':(4000,100)}; m.byte(syms['g_playcover_type'],2); m.advance(TICK); paint_home(); m.advance(TICK); paint_home()
assert not drifts() and m.nodes[m.art]['image'].endswith('externpic.jpg') and m.get(m.art+O['W_W'])==290*40; passed()
cost_line('home pan frame',frame_cost); cost_line('home filter 638',filter_cost); cost_line('home filter 1914',big_cost)
print(f'Home pan on MIPS: {frame_cost} instructions a frame (every DRIFT_TICK_MS), {filter_cost} and {big_cost} to filter a 638 and a 1914 px cover once (payload only)')

# Accent (docs/internals.md#accent). The mapping: stock red blended with a neutral becomes the same
# blend of the accent's red tone, alpha kept; greys and other hues stay.
ps=payload_syms; RED=(0xff,0x14,0x48)
# WCAG contrast of each preset: white text on the bar's top, the progress fill on its track, and
# white on the red tone (Graphite's silver is chosen for its lit look instead; Crimson is stock).
for i,(top,bottom,light,tone,_) in enumerate(ACCENTS):
    assert ratio(0xffffff,top)>=4.5 and ratio(0xffffff,bottom)>=4.5 and ratio(light,O['TRACK_COLOR'])>=3,i
    assert i in (0,O['CRIMSON'],O['MINIMAL_ACCENT']) or ratio(0xffffff,tone)>=3,i
assert ACCENTS[0][:2] == (0x424242, 0x424242)
assert all(top==bottom for top,bottom,*_ in ACCENTS)
assert ratio(O['NP_ARTIST_RGB'], 0) > ratio(0xaaaaaa, 0) >= 7
passed()
def rgba(r,g,b,a=255): return r|g<<8|b<<16|a<<24
def blend(t,k,to,a=255): return rgba(*(round(t*x+k) for x in to),a)
for (preset,accent),column in ((p,c) for p in [(ACCENT,ACCENTS[ACCENT])] for c in (2,3)):  # light and red tones
    hi=(accent[column]>>16,accent[column]>>8&255,accent[column]&255)
    same=preset==O['CRIMSON']
    for c in (rgba(0,0,0),rgba(255,255,255),rgba(0x80,0x80,0x80),rgba(0x2b,0x2b,0x2b,0x40),  # greys
              rgba(0xff,0x9f,0x0a),rgba(0x16,0x9a,0xa6),rgba(0xff,0,0xff),rgba(0x0a,0x84,0xff),  # other hues
              *(color_t(c) for a in ACCENTS for c in a if a is not ACCENTS[1])):  # accents never map again
        assert mapped(c,column)==c,(preset,hex(c))
    table=[(rgba(*RED),blend(1,0,hi)),                         # pure red
           (rgba(*RED,0x40),blend(1,0,hi,0x40)),               # translucent #FF144840: alpha kept
           (rgba(0x7f,0x0a,0x24),blend(0.5,0,hi)),             # red on black, half coverage
           (rgba(*(round((x+255)/2) for x in RED)),blend(0.5,127.5,hi)),  # anti-aliased onto white
           (rgba(0x3d,0x19,0x20),blend(0.153,21.6,hi))]        # the pressed tint
    for c,want in table:
        got=mapped(c,column)
        assert (got==c) if same else close(got,want),(preset,hex(c),hex(got),hex(want))
        if not same: assert mapped(got,column)==got
    passed()

# Settings: the [IPOD] keys come from the stock config.ini once, a missing or bad value is the default;
# the style color hook maps under the theme's accent.
red=color_t(0xff1448); grey=color_t(0x808080)
tramp={n:int(manifest['patch_symbols'][f'stock_{n}_trampoline'],16) for n in ('color','image','display')}
def style_color(m,stock,name='text_color'):
    m.handlers[tramp['color']]='stock_color'; out=m.alloc(4); m.stock_color=stock
    return m.call(address=HOOKS['style_get_color'][0],args=(out,0x1234,m.string(name),0),gap=0)&0xffffffff,m.get(out),out
orig_hook=Machine.hook; GET=0x1000600  # a style vtable's get_gradient
def hook(self,u,address,size,x):
    if self.handlers.get(address)=='stock_color':
        a=u.reg_read(UC_MIPS_REG_A0); self.word(a,self.stock_color); self.calls.append(('stock_color',a))
        self.returns(a); return
    if address==GET and getattr(self,'get_gradient',None): return self.get_gradient(u)
    return orig_hook(self,u,address,size,x)
Machine.hook=hook
for config,preset in (({},ACCENT),):
    m=Machine(); m.config=config
    ret,got,out=style_color(m,red)
    assert ret==out and got==(red if preset==O['CRIMSON'] else color_t(ACCENTS[preset][3])),(config,hex(got))
    # Text takes the red tone, every other color property the light tone (Graphite: silver text,
    # #6E6E6E fills under white text).
    for name in ('highlight_text_color','bg_color','fg_color','border_color','selected_fg_color'):
        want=ACCENTS[preset][3 if name.endswith('text_color') else 2]
        assert style_color(m,red,name)[1]==(red if preset==O['CRIMSON'] else color_t(want)),(config,name)
    assert style_color(m,grey)[1]==grey
    assert len(m.config_reads)==4,m.config_reads  # every key, once, on first use
    passed()
# Real paint order, no persistent widget styles: normal, metadata, disabled alpha,
# recycled text, touch hiding, Home siblings, and every accent.
def end(m,w): m.call(address=HOOKS['widget_on_paint_border'][0],args=(w,m.canvas,0,0),gap=0)
for preset in (ACCENT,):
    m=Machine(); w,rows=m.page_list(3)
    labels=[]
    for row in rows:
        l=m.node('hscroll_label'); m.nodes[row]['children'].append(l); m.word(l+O['W_PARENT'],row); labels.append(l)
    begin(m,w); begin(m,rows[0]); begin(m,labels[0])
    assert style_color(m,0xffffffff)[1]==0xff171717
    assert style_color(m,0xffaaaaaa)[1]==0xff484848
    assert style_color(m,0x66ffffff)[1]==0x66171717
    end(m,labels[0]); end(m,rows[0]); begin(m,rows[1]); begin(m,labels[1])
    assert style_color(m,0xffffffff)[1]==0xffffffff
    end(m,labels[1]); end(m,rows[1]); end(m,w)
    m.call(); begin(m,w); begin(m,labels[0]); assert style_color(m,0xffffffff)[1]==0xffffffff
    begin(m,labels[1]); assert style_color(m,0xffffffff)[1]==0xff171717
    end(m,labels[1]); end(m,w)
    m.touch(); begin(m,w); begin(m,labels[1]); assert style_color(m,0xffffffff)[1]==0xffffffff
    # Unselected metadata takes the quieter grey.
    assert style_color(m,0xffaaaaaa)[1]==0xff000000|O['SUDO_MUTED']
m=Machine(); view,imgs=home_list(m); begin(m,view)
labels=[m.nodes[m.get(img+O['W_PARENT'])]['children'][0] for img in imgs]
begin(m,labels[0]); assert style_color(m,0xffffffff)[1]==0xffffffff
end(m,labels[0]); begin(m,labels[1]); assert style_color(m,0xffffffff)[1]==0xffaaaaaa
end(m,labels[1]); end(m,view); passed()

# Decorative action labels may be disabled themselves; availability belongs to the button.
for label_name in ('label_del','label_rename'):
    m=Machine(); label=m.node('hscroll_label',label_name); m.nodes[label]['enable']=0
    button=m.node('button','button',[label]); item=m.node('list_item','item',[button])
    m.word(label+O['W_PARENT'],button); m.word(button+O['W_PARENT'],item)
    for enabled in (1,0,1):
        m.nodes[button]['enable']=enabled
        begin(m,label)
        assert style_color(m,0xffaaaaaa)[1]==(0xffffffff if enabled else 0xff000000|O['SUDO_MUTED'])
    m.nodes[item]['enable']=0; begin(m,label)
    assert style_color(m,0xffffffff)[1]==0xff000000|O['SUDO_MUTED']
passed()

m=Machine(); style_color(m,red)
# config_value passes its default in decimal: Shortcut's SHORTCUT_DEFAULT (Podcasts, 8), the switches off.
assert m.config_reads==[('/mnt/data/config.ini','IPOD','SHORTCUT','8')]+[('/mnt/data/config.ini','IPOD',key,'0') for key in ('KEEPLIT','KEYTONEHP','SCRUBSINGLE')]; passed()
# theme()/scheme(): the theme and its accent's scheme, the settings read on first use.
k=Machine(); k.seed={}
t=k.call(address=payload_syms['theme'],args=(0,0,0,0),gap=0)&0xffffffff
assert k.text(k.get(t))=='Tether' and len(k.config_reads)==4
s=k.call(address=payload_syms['scheme'],args=(0,0,0,0),gap=0)&0xffffffff
assert k.get(s)==payload_syms['accents']+20*ACCENT; passed()  # scheme_t: tones @0
# A paint before any config read draws the theme, never zeroed scratch.
k=Machine(); k.config={}; kw,_=k.page_list(5,extent=1000); assert k.config_reads==[]
k.paint(kw); assert len(k.config_reads)==4 and k.rounded; passed()

# Gradients: the leaf's null checks, then the caller's stops mapped (nr @8, stops @0xc).
def gradient(config,stops,same_out=True,vt_get=True,style=True):
    m=Machine(); m.config=config
    out=m.alloc(0x4c); other=m.alloc(0x4c); vt=m.alloc(0x20); st=m.alloc(8)
    m.word(st,vt); m.word(vt+0x18,GET if vt_get else 0)
    def get(u):
        assert u.reg_read(UC_MIPS_REG_T9)==GET and u.reg_read(UC_MIPS_REG_A0)==st and u.reg_read(UC_MIPS_REG_A2)==out
        g=out if same_out else other
        m.word(g+8,len(stops))
        for i,c in enumerate(stops): m.word(g+0xc+8*i,c); m.word(g+0x10+8*i,i)
        m.returns(g)
    m.get_gradient=get
    ret=m.call(address=ps['ringnav_style_gradient'],args=(st if style else 0,0,out,0),gap=0)&0xffffffff
    g=out if same_out else other
    return ret,[m.get(g+0xc+8*i) for i in range(len(stops))],out,other
ret,cols,out,_=gradient({},[red,grey,color_t(0x7f0a24)])
assert ret==out and cols==[color_t(ACCENTS[ACCENT][2]),grey,mapped(color_t(0x7f0a24),2)]; passed()
ret,cols,_,other=gradient({},[red],same_out=False); assert ret==other and cols==[red]; passed()
assert gradient({},[red],vt_get=False)[0]==0 and gradient({},[red],style=False)[0]==0; passed()
# Through stock style_get_color, which asks style_get_gradient first for every color: its call
# is left unmapped, so the color hook still gives text the red tone and fills the light tone.
for name,column in (('text_color',3),('bg_color',2)):
    m=Machine(); vt=m.alloc(0x20); st=m.alloc(8); m.word(st,vt); m.word(vt+0x14,0x1000700); m.word(vt+0x18,GET)
    def get(u):
        g=u.reg_read(UC_MIPS_REG_A2); m.word(g+8,1); m.word(g+0xc,red)
        m.returns(g)
    m.get_gradient=get; out=m.alloc(4)
    m.call(address=HOOKS['style_get_color'][0],args=(out,st,m.string(name),0),gap=0)
    assert m.get(out)==color_t(ACCENTS[ACCENT][column]),(name,hex(m.get(out))); passed()

# Theme images stay as they are, colourless or not (no Light Mode). 4x4 BGRA: one white pixel on transparent.
def light_image(config,name,plate,prep=None):
    m=Machine(); m.config=config
    if prep: prep(m)
    m.handlers[tramp['image']]='stock_image'
    bm=m.alloc(0x60); data=m.alloc(64)
    m.word(bm,4); m.word(bm+4,4); m.word(bm+8,16); m.u.mem_write(bm+0xe,struct.pack('<H',3)); m.word(bm+0x14,data)
    m.u.mem_write(data,bytes([0xff,0xff,0xff,0xff])+(bytes([0x44,0x44,0x44,0xff]) if plate else bytes(4))*15)
    m.call(address=HOOKS['image_manager_add'][0],args=(0x1000500,m.string(name),bm,0),gap=0)
    return bytes(m.u.mem_read(data,8))
assert light_image({},'scover_wait0',False)==bytes([0xff]*4)+bytes(4); passed()

# Images: decoded 32-bit theme bitmaps are mapped in place before stock caches them; covers by
# path or URL, stock's Home cards and other formats are left alone. bitmap_t w @0, h @4, line_length @8, format @0xe.
def image(config,name,fmt=3,prep=None,px=None):
    m=Machine(); m.config=config; m.handlers[tramp['image']]='stock_image'
    if prep: prep(m)
    bm=m.alloc(0x60); data=m.alloc(64)
    m.word(bm,2); m.word(bm+4,2); m.word(bm+8,12); m.u.mem_write(bm+0xe,struct.pack('<H',fmt)); m.word(bm+0x14,data)
    px=px or [bytes([0x48,0x14,0xff,0x80]),bytes([0x80,0x80,0x80,0xff])]  # BGRA: translucent red, grey
    for y in range(2): m.u.mem_write(data+12*y,px[0]+px[1]+b'\xee'*4)  # 4 bytes of row padding
    ret=m.call(address=HOOKS['image_manager_add'][0],args=(0x1000500,m.string(name),bm,0),gap=0)
    assert ret==0 and [c[1:] for c in m.calls if c[0]=='stock_image'][0][2]==bm
    return [bytes(m.u.mem_read(data+12*y,12)) for y in range(2)]
hi=ACCENTS[ACCENT][3]; want=bytes([hi&255,hi>>8&255,hi>>16,0x80])+bytes([0x80,0x80,0x80,0xff])+b'\xee'*4
assert image({},'switch_on')==[want,want]; passed()
# Q2_TRACE's hook answers: the style hook's colour (the word at v0); the image hook's v0 and the pixels it mapped.
saved,q2emu.TRACE=q2emu.TRACE,io.StringIO(); m=Machine(); m.config={}; style_color(m,color_t(0xff1448))
assert q2emu.TRACE.getvalue().splitlines()[-1]=='ret\tringnav_style_color\t%08x'%color_t(ACCENTS[ACCENT][3])
px=image({},'switch_on')
assert q2emu.TRACE.getvalue().splitlines()[-1]=='ret\tringnav_image_add\t00000000\t'+hashlib.sha1(b''.join(px)).hexdigest()[:12]
q2emu.TRACE=saved; passed()
stock=bytes([0x48,0x14,0xff,0x80,0x80,0x80,0x80,0xff])+b'\xee'*4
for config,name,fmt in (({},'file:///tmp/coverpic.jpg',3),({},'/mnt/mmc/a/cover.jpg',3),
                        ({},'https://resources.tidal.com/images/a/320x320.jpg',3),({},'switch_on',5),
                        ({},'menu_music',3),({},'menu_folder',3)):  # stock's Home cards
    assert image(config,name,fmt)==[stock,stock],(config,name,fmt); passed()

# The disc placeholders keep their rounded disc (round corners): a transparent corner and the row padding stay.
for config,name,square in (({},'play_defaultcover',0),):
  for fmt in (1,2):
    CONFIG.update(config); m=Machine(); CONFIG.clear(); m.handlers[tramp['image']]='stock_image'
    w,h,stride=6,4,32; bm=m.alloc(0x60); data=m.alloc(stride*h); m.word(bm,w); m.word(bm+4,h); m.word(bm+8,stride)
    m.u.mem_write(bm+0xc,struct.pack('<HH',2,fmt)); m.word(bm+0x14,data)
    at=((0,1,2,3),(3,2,1,0))[fmt-1]
    def px(c,a): p=bytearray(4); [p.__setitem__(o,v) for o,v in zip(at,(*c,a))]; return bytes(p)
    tile=px((119,118,117),255); rows=[[tile]*w for _ in range(h)]; rows[0][0]=px((0,0,0),0); rows[3][5]=px((255,255,255),102)
    source=b''.join(b''.join(r)+b'\xee'*8 for r in rows); m.u.mem_write(data,source)
    m.call(address=HOOKS['image_manager_add'][0],args=(0x1000500,m.string(name),bm,0),gap=0)
    out=bytes(m.u.mem_read(data,stride*h)); want=bytearray(source)
    if square:
        want[0:4]=tile; want[3*stride+20:3*stride+24]=px(tuple((255*102+e*153+127)//255 for e in (119,118,117)),255)
        assert m.get(bm+0xc)&1,(config,name)
    assert out==bytes(want),(config,name,fmt,out.hex()); passed()
# Artwork is rounded before caching, including the cached opacity flag. Straight RGB and row
# padding survive; every byte order and an already transparent source corner are supported. A playlist's row art (its
# 2x2 or its own picture, in Cover Flow's cache, the 52 px _s.jpg) is rounded as an album's; Cover Flow's own covers,
# a playlist's 160 px one among them, are not: Cover Flow insets their corners itself.
ROUNDED_ART=('file:///mnt/mmc/.sldp/','file:///mnt/mmc/.coverflow/pl')
for name in ('file:///mnt/mmc/.sldp/album0.jpg', 'file:///tmp/coverpic.jpg',
             'file:///tmp/externpic.jpg', 'file:///tmp/album_tidal.jpg', 'file:///mnt/mmc/photo.jpg',
             'file:///mnt/mmc/.coverflow/pl_3_0000abcd_s.jpg', 'file:///mnt/mmc/.coverflow/plc_3_0000abcd_s.jpg',
             'file:///mnt/mmc/.coverflow/pl_3_0000abcd.jpg', 'file:///mnt/mmc/.coverflow/plc_3_0000abcd.jpg',
             'file:///mnt/mmc/.coverflow/0000abcd.jpg'):
    for fmt in range(1,5):
        m=Machine(); m.handlers[tramp['image']]='stock_image'
        w,h,stride=60,52,248; bm=m.alloc(0x60); data=m.alloc(stride*h)
        m.word(bm,w); m.word(bm+4,h); m.word(bm+8,stride)
        m.u.mem_write(bm+0xc,struct.pack('<HH',3,fmt)); m.word(bm+0x14,data)
        alpha=(3,0,3,0)[fmt-1]
        pixel=bytearray([47]*4); pixel[alpha]=255
        source=bytearray((pixel*w+b'\xee'*8)*h); source[alpha]=0
        m.u.mem_write(data,bytes(source))
        args=(0x1000500,m.string(name),bm,0)
        m.call(address=HOOKS['image_manager_add'][0],args=args,gap=0)
        rounded=bytes(m.u.mem_read(data,stride*h))
        if not name.startswith(ROUNDED_ART) or ('/.coverflow/' in name and not name.endswith('_s.jpg')):
            assert rounded==source and m.get(bm+0xc)&1,name
        else:
            assert not m.get(bm+0xc)&1 and m.get(bm+0xc)&2,name
            assert all(rounded[y*stride+4*x+alpha]==0 for x,y in ((0,0),(w-1,0),(0,h-1),(w-1,h-1)))
            assert rounded[4*(w//2)+alpha]==rounded[(h//2)*stride+alpha]==255
            assert all(rounded[i]==value for i,value in enumerate(source) if i%stride>=w*4 or i%4!=alpha)
            assert any(0<rounded[y*stride+4*x+alpha]<255 for y in range(4) for x in range(4))
            m.call(address=HOOKS['image_manager_add'][0],args=args,gap=0)
            assert bytes(m.u.mem_read(data,stride*h))==rounded
        passed()

# The confirm pop-up's red discs take the dark CONFIRM_SURFACE under every accent, Crimson too:
# the stock OK disc (#FF1448, white glyph) and Cancel's tint (#FF4871 with a #FFE4EA glyph) keep
# their glyphs at 4.5:1 or more; the pressed images darken; other images keep the accent's tone.
def rgba(config,name,pixels_,fmt=3):
    m=Machine(); m.config=config; m.handlers[tramp['image']]='stock_image'
    bm=m.alloc(0x60); data=m.alloc(4*len(pixels_))
    m.word(bm,len(pixels_)); m.word(bm+4,1); m.word(bm+8,4*len(pixels_)); m.u.mem_write(bm+0xe,struct.pack('<H',fmt)); m.word(bm+0x14,data)
    at=((0,1,2,3),(3,2,1,0),(2,1,0,3),(1,2,3,0))[fmt-1]
    def packed(c,a):
        p=bytearray(4)
        for offset,value in zip(at,(c>>16,c>>8&255,c&255,a)): p[offset]=value
        return p
    m.u.mem_write(data,b''.join(packed(c,a) for c,a in pixels_))
    m.call(address=HOOKS['image_manager_add'][0],args=(0x1000500,m.string(name),bm,0),gap=0)
    raw=bytes(m.u.mem_read(data,4*len(pixels_)))
    return [(raw[4*i+at[0]]<<16|raw[4*i+at[1]]<<8|raw[4*i+at[2]],raw[4*i+at[3]]) for i in range(len(pixels_))]
def pixels(config,name,colors):
    return [c for c,_ in rgba(config,name,[(c,255) for c in colors])]
for preset,config in ((ACCENT,{}),):
    disc,glyph=pixels(config,'confirm_ok',[0xff1448,0xffffff])
    assert disc==S and glyph==0xffffff and ratio(glyph,disc)>=4.5,(preset,hex(disc))
    disc,glyph=pixels(config,'confirm_cancel',[0xff4871,0xffe4ea])
    assert ratio(glyph,disc)>=4.5 and ratio(disc,0)<ratio(glyph,0),(preset,hex(disc),hex(glyph))
    assert pixels(config,'confirm_okdown',[0x7f0a24])[0]<S  # pressed: darker than the disc
    assert pixels(config,'switch_on',[0xff1448])==[0xff1448 if preset==O['CRIMSON'] else ACCENTS[preset][3]]
    passed()

# Quick settings: the active controls' stock red discs (#FF1448, white glyph, pink anti-aliased
# glyph edges) take the accent's red tone, as everything red does; on a tone brighter than
# GLYPH_LIGHT_MAX (Graphite's silver) the glyph turns CONFIRM_SURFACE so it stays legible, else
# it stays white. Glyph and edges keep 3:1 on the disc and transparent pixels are untouched.
# Inactive (#444444) and disabled discs keep their stock greys, and an active disc reads clearly
# apart from them. The brightness suns, on black rather than a disc, keep the accent's red tone.
disc=[(0xff1448,255),(0xffffff,255),(0xffc0d0,255),(0xff1448,0),(0x000000,0)]  # disc, glyph, glyph edge, transparent
for preset,config in ((ACCENT,{}),):
    tone=0xff1448 if preset==O['CRIMSON'] else ACCENTS[preset][3]
    light=preset!=O['CRIMSON'] and perceived(tone)>O['GLYPH_LIGHT_MAX']
    for name in ACTIVE:
        (d,da),(g,ga),(e,ea),*clear=rgba(config,name,disc)
        assert d==tone and da==255 and g==(S if light else 0xffffff),(preset,name,hex(d),hex(g))
        assert ratio(g,d)>=3 and ratio(e,d)>=2,(preset,name,hex(d),hex(e))
        assert max(ratio(d,0x444444),ratio(0x444444,d))>=1.5,(preset,name,hex(d))  # reads apart from inactive
        assert [a for _,a in clear]==[0,0],(preset,name)  # transparency kept
    assert light==(preset==0)  # only Graphite's silver takes the dark glyph
    for name in INACTIVE+('drop_highgaindisable','drop_lowgaindisable'):
        grey=[(0x444444,255),(0xffffff,255),(0x5b5b5b,255),(0x222222,255)]
        assert rgba(config,name,grey)==grey,(preset,name)
    red=[(0xff1448,255)]
    for name in ('drop_lighleft','drop_lightright','eqdrop_dot','dropdown','xdrop_bt'):
        assert rgba(config,name,red)==[(tone,255)],(preset,name)
    # Red under white is a surface and takes the light tone, so the white stays legible (4.5:1
    # on Graphite, not white on silver): a switch's knob, a disc's glyph, or the label over a
    # btn_ image, which holds no white itself. A red mark alone (a tick, the knob-less pixels
    # of the tests above) keeps the red tone, and transparent white is not a glyph.
    lit=0xff1448 if preset==O['CRIMSON'] else ACCENTS[preset][2]
    for name in ('switch_on','add','dec','mulselect'):
        assert rgba(config,name,disc[:2])==[(lit,255),(0xffffff,255)] and ratio(0xffffff,lit)>=3,(preset,name)
        assert rgba(config,name,[(0xffffff,255),(0xff1448,255)])==[(0xffffff,255),(lit,255)],(preset,name)
    for name in ('btn_enter','btn_red'):
        assert rgba(config,name,red)==[(lit,255)],(preset,name)
    # Pressed images (#7F0A24, a disc's glyph #7F7F7F) follow: darker than the same red alone.
    alone=rgba(config,'sleepdot',[(0x7f0a24,255)])[0][0]
    for name,px in (('btn_enterdown',[(0x7f0a24,255)]),('add_down',[(0x7f0a24,255),(0x7f7f7f,255)])):
        dim=rgba(config,name,px)
        assert dim[1:]==px[1:] and (dim[0][0]<alone if preset==0 else dim[0][0]==alone),(preset,name,hex(dim[0][0]))
    assert rgba(config,'sleepdot',red+[(0xffffff,0)])==[(tone,255),(0xffffff,0)],preset
    # The settings rows' category icons keep their stock colours, red ones included (list_into is emptied).
    pink=[(0xcf2f53,255),(0xff1448,255),(0xffffff,255)]
    for name in ('system_netservice','netservice_dlna','wifiset_wifi','display_backlight','system_language'):
        assert rgba(config,name,pink)==pink,(preset,name)
    # A cover whose file name starts like an asset stays unmapped.
    assert rgba(config,'file:///mnt/mmc/drop_bt.png',red)==red
    passed()


# Display settings: after the stock rows, Appearance, Coverflow and Controls, each opening stock's page
# again (display_sub) with its stock rows dropped and its own rows instead. Appearance holds the Shortcut,
# Show Sample Rate and Hide in the native row widgets and styles.
def display_page(m,sub):
    m.word(payload_syms['display_sub'],sub)
    view=m.node('scroll_view','scroll_view_display',[m.entry(0) for _ in range(3)])
    for e in m.nodes[view]['children']: m.word(e+O['W_PARENT'],view)
    m.top=m.node('window','display_page',[m.node('list_view','list_view_display',[view])])
    m.nodes[m.wm]={'type':'window_manager','children':[m.top]}
    m.calls=[]; assert m.call(address=HOOKS['systemset_display_page_init'][0],args=(m.top,5,0,0),gap=0)==0
    assert m.calls[0][:3]==('stock_display',m.top,5)
    m.icons_set=[m.text(c[2]) for c in m.calls if c[0]=='image_base_set_image']
    return view
def display(config,card=True,sub=1,cls=None,setup=None):
    CONFIG.clear(); CONFIG.update(config); SETUP[:]=[setup] if setup else []; m=(cls or QueueMachine)(); SETUP.clear(); m.restack=True; m.handlers[tramp['display']]='stock_display'
    view=display_page(m,sub)
    return m,view,None
def row_text(r):  # a row's label
    b=m.nodes[m.nodes[r]['children'][0]]; return m.nodes[b['children'][1]]['text']
m,main,_=display({},sub=0)
kids=m.nodes[main]['children']
assert len(kids)==7 and [row_text(r) for r in kids[2:4]+kids[5:]]==['Smart Awake','Night Shift: Off','Appearance','Cover Flow']
keep_lit=kids[2]
assert m.icons_set==['system_display','switch_off','display_backlight','list_into','system_display','list_into','playset_covermode','list_into']
f,ctx=m.handler(m.nodes[kids[5]]['children'][0],O['EVT_CLICK']); m.calls=[]
assert m.call(address=f,args=(ctx,m.event,0,0),gap=0)==0 and m.opened[-1]==('systemset/display_page',None) and m.get(payload_syms['display_sub'])==0; passed()
# Cover Flow: Artist View, Playlist View, Sort, Refresh Cover Flow, Fast Navigation, Scan Song Durations, Position Bar,
# Hide Duplicate Albums, Hide Duplicate Songs, Log Failed Artwork; Controls, System's
# row: the wheel, the buttons and what they do.
cfv=display_page(m,2); cf,cf_pl,cf_sort,cf_refresh,cf_big,cf_durations,cf_position,cf_dup_albums,cf_dup_songs,cf_art_log=m.nodes[cfv]['children']
assert m.icons_set==['playset_covermode']*3+['system_update','playset_covermode','switch_off','playset_covermode','switch_on','playset_covermode','switch_off','playset_covermode','switch_off','playset_covermode','switch_off','playset_covermode','switch_off'],m.icons_set  # Scan Song Durations: SEED's on
ctl=display_page(m,3); wheel,hold,scrub_one,tone,hp,lock,wake,guard=m.nodes[ctl]['children']
assert [row_text(r) for r in (hold,scrub_one)]==['Hold Return: Recent','Single Press Scrub']; passed()
# Appearance's Hide page: Home's and the Library's hide switches, each off.
hv=display_page(m,5)
assert [row_text(r) for r in m.nodes[hv]['children']]==['Hide Folder','Hide Games','Hide Hi-Res']
assert m.icons_set==['system_display','switch_off']*3,m.icons_set; passed()
view=display_page(m,1); rows=m.nodes[view]['children']
assert [row_text(r) for r in rows]==['Shortcut: Podcasts','Show Sample Rate','Hide'],[row_text(r) for r in rows]
assert all(m.nodes[r]['type']=='list_item' and m.nodes[r]['style']=='s_listitem_black' for r in rows)
buttons=[m.nodes[r]['children'][0] for r in rows]; labels=[m.nodes[b]['children'][1] for b in buttons]
for b,l in zip(buttons,labels):
    icon=m.nodes[b]['children'][0]  # stock's 0x4c6b94 icon geometry, which the row layouter maps
    assert m.nodes[icon]['type']=='image' and [m.get(icon+O[k]) for k in ('W_X','W_Y','W_W','W_H')]==[10,0,52,70]
    assert m.nodes[b]['style']=='s_btn_listitem' and [m.get(b+O[k]) for k in ('W_X','W_Y','W_W','W_H')]==[20,0,335,70]
    assert m.nodes[l]['type']=='hscroll_label' and m.nodes[l]['style']=='s_scrlabel_white24l' and m.get(l+O['W_X'])==72
def texts(): return [m.nodes[l]['text'] for l in labels]
# Smart Awake (IPOD KEEPLIT, #57): a switch, off unless chosen, that only saves.
keep_label=m.nodes[m.nodes[keep_lit]['children'][0]]['children'][1]; assert m.nodes[keep_label]['text']=='Smart Awake'
f,ctx=m.handler(m.nodes[keep_lit]['children'][0],O['EVT_CLICK']); m.calls=[]
assert m.call(address=f,args=(ctx,m.event,0,0),gap=0)==0 and not did(m,'image_manager_unload_all')
assert [(c[1],m.text(c[2]),m.text(c[3])) for c in m.calls if c[0]=='write_int_config']==[(1,'IPOD','KEEPLIT')]
m.call(address=f,args=(ctx,m.event,0,0),gap=0)
# Single Press Scrub (IPOD SCRUBSINGLE): a switch, off unless chosen, that only saves.
one_label=m.nodes[m.nodes[scrub_one]['children'][0]]['children'][1]; assert m.nodes[one_label]['text']=='Single Press Scrub'
f,ctx=m.handler(m.nodes[scrub_one]['children'][0],O['EVT_CLICK']); m.calls=[]
assert m.call(address=f,args=(ctx,m.event,0,0),gap=0)==0 and not did(m,'image_manager_unload_all')
assert [(c[1],m.text(c[2]),m.text(c[3])) for c in m.calls if c[0]=='write_int_config']==[(1,'IPOD','SCRUBSINGLE')]
m.call(address=f,args=(ctx,m.event,0,0),gap=0)
load=HOOKS['ui_loader_load_widget_with_parent'][0]; m.handlers[int(manifest['patch_symbols']['stock_ui_load_trampoline'],16)]='stock_ui_load'
def loaded(name):
    m.calls=[]; m.call(address=load,args=(m.string(name),0,0,0),gap=0)
    return [m.text(c[1]) for c in m.calls if c[0]=='stock_ui_load']
assert loaded('playing_page')==['playing_page'] and loaded('home_page')==['home_page']; passed()
# Geometry sets: the first system_bar load rewrites only the stock immediates whose set value differs.
settings_m=m  # the Appearance cases go on with it below
PAGE=4096  # the Q2's kernel page: mprotect's rounding unit
TEXT=[(v,((v+m_+4095)&~4095)-v) for _,(t,o,v,_,f,m_,fl,_) in segments((B/'demo').read_bytes()) if t==1 and fl&1 and v<BASE][0]
def booted(values=(),fail=lambda page:False,geom=0):
    m=Machine(); m.u.mem_protect(*TEXT,5); m.record_syscalls(fail)
    m.handlers[int(manifest['patch_symbols']['stock_ui_load_trampoline'],16)]='stock_ui_load'
    for name,v in values: set_value(m,name,v)
    if geom: set_geom(m,geom)
    before={a:m.get(a) for a in SITES}
    m.call(address=load,args=(m.string('system_bar'),0,0,0),gap=0)
    return m,before
m,before=booted()
assert m.syscalls==[] and {a:m.get(a) for a in SITES}==before; passed()
m,before=booted((('pitch',28),))
pages=sorted({a&~(PAGE-1) for a,v in SITES.items() if v=='pitch'}); assert len(pages)>1
# All or nothing: every page goes RWX first, lowest first, and only then is any word written.
assert m.syscalls==[(4125,p,PAGE,7) for p in pages]+[s for p in pages for s in ((4147,p,PAGE,3),(4125,p,PAGE,5))]
assert {a:m.get(a) for a in SITES}=={a:(w&0xffff0000|28 if SITES[a]=='pitch' else w) for a,w in before.items()}
assert [p for b,e,p in m.u.mem_regions() for q in pages if b<=q<=e]==[5]*len(pages)
m.call(address=load,args=(m.string('system_bar'),0,0,0),gap=0); assert len(m.syscalls)==3*len(pages); passed()  # once a boot
# An mprotect that fails on the second page puts the first back to R-X and writes no word.
gm,gbefore=booted((('pitch',28),),fail=lambda page:page==pages[1])
assert gm.syscalls==[(4125,pages[0],PAGE,7),(4125,pages[1],PAGE,7),(4125,pages[0],PAGE,5)]
assert {a:gm.get(a) for a in SITES}==gbefore
assert [p for b,e,p in gm.u.mem_regions() for q in pages if b<=q<=e]==[5]*len(pages); passed()
# A set theme_boot did not write is not applied: with every mprotect failing (here with theme_t.geom written as
# the theme's set), the windows still load as SET0's, which theme_boot left in the code.
def boot_vals(g): return struct.unpack(f'<{len(VALUE_NAMES)}H',m.u.mem_read(payload_syms['boot_values']+2*len(VALUE_NAMES)*g,2*len(VALUE_NAMES)))
THEME_SET=GEOMS.index(geometry_sets(theme_builtin())[-1].name)  # the theme's own set
assert any(boot_vals(THEME_SET)[i]!=boot_vals(0)[i] for i in range(len(VALUE_NAMES)))  # the real row differs from the code
gm,gbefore=booted(fail=lambda page:True,geom=THEME_SET)
assert [s[3] for s in gm.syscalls]==[7] and {a:gm.get(a) for a in SITES}==gbefore
def gloaded(name,sets):
    gm.word(payload_syms['ui_redirects'],gm.string(name)); gm.byte(payload_syms['ui_redirects']+4,sets)
    gm.calls=[]; gm.call(address=load,args=(gm.string(name),0,0,0),gap=0)
    return [gm.text(c[1]) for c in gm.calls if c[0]=='stock_ui_load']
assert gloaded('home_page',2)==['home_page'] and gloaded('home_page',1)==['ipod_home_page']; passed()
# A set's own window: <set>_<name>, in its folder; other names load as asked.
m=Machine(); m.record_syscalls(); m.handlers[int(manifest['patch_symbols']['stock_ui_load_trampoline'],16)]='stock_ui_load'
def redirect(name): m.word(payload_syms['ui_redirects'],m.string(name)); m.u.mem_write(payload_syms['ui_redirects']+4,b'\1')
redirect('system_bar'); assert loaded('system_bar')==['ipod_system_bar'] and loaded('home_page')==['home_page']
redirect('dialog/volume_dialog'); assert loaded('dialog/volume_dialog')==['dialog/ipod_volume_dialog']; passed()
# The theme's first system_bar writes its set (every pitch word the set's) and loads the set's own bar.
TETHER_SET=geometry_sets(theme_builtin())[-1]
nm=Machine(); assert boot_set(nm)==[f'{TETHER_SET.name}_system_bar']
assert {nm.get(a)&0xffff for a,v in SITES.items() if v=='pitch'}=={TETHER_SET.pitch}; passed()
# boot_set's fail reaches the machine: it sees each RWX page it is asked.
nm=Machine(); tried=[]; assert boot_set(nm,fail=lambda page:tried.append(page)) and tried; passed()
# client_h() follows the written set: 290 when the theme's boot fails, the set's own once it is written.
for fail,want in ((lambda page:True,290),(lambda page:False,320-TETHER_SET.bar)):
    cm,_=booted(fail=fail,geom=THEME_SET)
    assert cm.call(address=payload_syms['client_h'],args=(0,0,0,0),gap=0)==want
passed()
# The path a set's window loads by lives in ringnav_ui_load's own frame (stack), so a window stock loads
# while loading another cannot overwrite it: Songs loads as its set's copy.
nm=Machine(); boot_set(nm); nm.calls=[]
nm.call(address=HOOKS['ui_loader_load_widget_with_parent'][0],args=(nm.string('localmusic/allmusic_page'),0,0,0),gap=0)
assert [(nm.text(c[1]),0x70000000<=c[1]<0x70010000) for c in nm.calls if c[0]=='stock_ui_load']==[(f'localmusic/{TETHER_SET.name}_allmusic_page',True)]; passed()
m=settings_m
# Artist albums (Q2POD ARTISTCF), the other layout choice, after Home; no key is Coverflow.
cf_label=m.nodes[m.nodes[cf]['children'][0]]['children'][1]; assert m.nodes[cf_label]['text']=='Artist View: Cover Flow'
f,ctx=m.handler(m.nodes[cf]['children'][0],O['EVT_CLICK']); m.calls=[]
assert m.call(address=f,args=(ctx,m.event,0,0),gap=0)==0 and m.nodes[cf_label]['text']=='Artist View: List'
assert [(c[1],m.text(c[2]),m.text(c[3])) for c in m.calls if c[0]=='write_int_config']==[(2,'Q2POD','ARTISTCF')]
m.call(address=f,args=(ctx,m.event,0,0),gap=0); assert m.nodes[cf_label]['text']=='Artist View: Grid'
m.call(address=f,args=(ctx,m.event,0,0),gap=0); assert m.nodes[cf_label]['text']=='Artist View: Cover Flow'; passed()
# Playlist View (Q2POD PLAYLISTCF), a value row beside Artist View: List, then Cover Flow; no key is List.
pl_label=m.nodes[m.nodes[cf_pl]['children'][0]]['children'][1]; assert m.nodes[pl_label]['text']=='Playlist View: List'
f,ctx=m.handler(m.nodes[cf_pl]['children'][0],O['EVT_CLICK']); m.calls=[]
assert m.call(address=f,args=(ctx,m.event,0,0),gap=0)==0 and m.nodes[pl_label]['text']=='Playlist View: Cover Flow'
assert [(c[1],m.text(c[2]),m.text(c[3])) for c in m.calls if c[0]=='write_int_config']==[(1,'Q2POD','PLAYLISTCF')]
m.call(address=f,args=(ctx,m.event,0,0),gap=0); assert m.nodes[pl_label]['text']=='Playlist View: List'
assert [(c[1],m.text(c[2]),m.text(c[3])) for c in m.calls if c[0]=='write_int_config'][-1]==(0,'Q2POD','PLAYLISTCF'); passed()
# Sort and Refresh Cover Flow (coverflow.c), the library Coverflow's Sort and Refresh cards
# before: no saved order is Album; Refresh empties the art cache for the next open, and stock's Library covers
# with AWTK's cached bitmaps, with a toast.
sort_label,refresh_label=(m.nodes[m.nodes[r]['children'][0]]['children'][1] for r in (cf_sort,cf_refresh))
assert m.nodes[sort_label]['text']=='Sort: Album' and m.nodes[refresh_label]['text']=='Refresh Cover Flow'
f,ctx=m.handler(m.nodes[cf_refresh]['children'][0],O['EVT_CLICK']); m.mock('opendir@GLIBC_2.0'); m.calls=[]
assert m.call(address=f,args=(ctx,m.event,0,0),gap=0)==0 and m.toasts[-1][3]=='Cover Flow rebuilds artwork next time'
assert [m.text(c[1]) for c in m.calls if c[0]=='opendir@GLIBC_2.0']==['/mnt/mmc/.coverflow','/mnt/mmc/.sldp']
assert did(m,'image_manager_unload_all') and m.nodes[refresh_label]['text']=='Refresh Cover Flow'; passed()
# Shortcut: no key, or 0 (q2-pod's card app), is Podcasts, shown; None hides the row.
for config,first,shown in (({},'Podcasts',1),({'SHORTCUT':'0'},'Podcasts',1),({'SHORTCUT':'11'},'None',0)):
    CONFIG.clear(); CONFIG.update(config); d=Machine(); CONFIG.clear()
    assert d.text(d.call(address=payload_syms['ipod_home_shortcut'],args=(0,0,0,0),gap=0))==first
    assert d.call(address=payload_syms['ipod_home_shown'],args=(0,0,0,0),gap=0)==shown
passed()
# Shortcut: Playlists (7) opens the Library's Playlists list, as stock's Home does (context 0: not Add to Playlist).
CONFIG.clear(); CONFIG['SHORTCUT']='7'; d=Machine(); del CONFIG['SHORTCUT']
assert d.text(d.call(address=payload_syms['ipod_home_shortcut'],args=(0,0,0,0),gap=0))=='Playlists'
d.calls=[]; d.call(address=payload_syms['home_shortcut_open'],args=(0,d.event,0,0),gap=0)
assert [(d.text(c[1]),c[2]) for c in d.calls if c[0]=='navigator_to_with_context']==[('localmusic/playlist_page',0)]; passed()
# Initialize the real Home asset on this machine, then toggle its cached settings in Display.
home=asset_tree(m,HOME_PAGE)
m.handlers[HOOKS['home_page_init'][0]+12]='stock_home'
m.call(address=HOOKS['home_page_init'][0],args=(home,0,0,0),gap=0)
art=named(m,home,'img_homeart')
shortcut=rows[0]
shortcut_button=m.nodes[shortcut]['children'][0]
sf,sc=m.handler(shortcut_button,O['EVT_CLICK'])
under=m.top; m.calls=[]; m.call(address=sf,args=(sc,m.event,0,0),gap=0)  # the row opens its picker, a Display sub-page
assert m.opened[-1]==('systemset/display_page',None) and not [c for c in m.calls if c[0]=='write_int_config']
m.stack.pop(); m.top=under  # the picker's page, as its press leaves it (navigator_back, mocked below)
# A pick (shortcut_pick) saves it and Home's row names it at once; None hides the row.
m.mock('navigator_back')
for value,label in ((5,'Shuffle'),(4,'Rated Albums'),(7,'Playlists'),(1,'Artists'),(2,'Albums'),(6,'Games'),(8,'Podcasts'),
                    (9,'Audiobooks'),(11,'None'),(3,'Favourites')):
    m.calls=[]; m.call(address=payload_syms['shortcut_pick'],args=(value,m.event,0,0),gap=0)
    assert [(w[1],m.text(w[3])) for w in m.calls if w[0]=='write_int_config']==[(value,'SHORTCUT')] and did(m,'navigator_back')
    assert m.nodes[m.nodes[shortcut_button]['children'][1]]['text']=='Shortcut: '+label
    assert m.nodes[named(m,home,'label_shortcut')]['text']==label
    assert bool(m.nodes[named(m,home,'btn_shortcut')]['visible'])==(label!='None')
passed()
# The wheel walks onto the new rows and Centre clicks them, as any fixed settings list.
m,view,_=display({},sub=0)
m.paint(view)
for _ in range(3): m.call()
assert m.selected(view)==3 and m.confirm()==11 and m.dispatched()[0][1]==m.nodes[m.nodes[view]['children'][3]]['children'][0]; passed()
# PEQ's value edit has action_text "done": stock edit_on_event reports the keyboard's OK only for it (or "next").
stock=(B/'stock-demo').read_bytes()
def at(va,n): return next(stock[o+va-v:o+va-v+n] for _,(t,o,v,_,f,*_) in segments(stock) if t==1 and v<=va<v+f)
assert at(0x626d78,4)==bytes.fromhex('8c0aa524') and at(0x790a8c,5)==b'done\0'; passed()  # edit_on_event: strcmp(action_text, "done")

# Settings rows (docs/ipod.md#settings). The real stock builders create their rows; the build
# points the list_view layouter's vtable slot at ipod_list_layout, which normalises stock 78px
# items, runs the stock layout (stacking modelled here: item_height, else the item's own height,
# else default_item_height, as 0x5fd454 onward) and maps each row's children. Stock's
# list_view(m=0,s=0) has no keep_invisible, so widget_get_children_for_layout (0x5fd074) drops a
# hidden row: it is neither placed nor sized.
def geometry(m,w): return tuple(signed(m.get(w+O[k])) for k in ('W_X','W_Y','W_W','W_H'))
def settings(builder,default=SET['ROW'],sub=0,boot=None):
    m=SettingsMachine(); m.layouts=0; boot and boot(m)
    m.mock('list_item_create','button_create','image_create','hscroll_label_create','label_create','widget_use_style',
           'widget_set_name','image_set_draw_type','image_base_set_image','set_hscroll_label_attribute','widget_on',
           'widget_set_text_utf8','widget_set_visible','widget_move_resize')
    m.handlers[syms['widget_destroy_children']]='widget_destroy_children'
    for n in syms:  # string helpers the builders format their names with
        if n.endswith('@GLIBC_2.0') and syms[n] not in m.handlers: m.handlers[syms[n]]=n
    m.handlers[O['LIST_VIEW_LAYOUT']]='stock_list_layout'
    view=m.node('scroll_view'); lst=m.node('list_view','list_view',[view]); m.top=m.node('window','display_page' if builder=='display' else 'sysset_page',[lst])
    m.word(view+O['W_PARENT'],lst); m.word(lst+O['W_PARENT'],m.top); m.word(m.top+O['W_PARENT'],m.wm)
    m.word(lst+O['ROW_HEIGHT'],0); m.word(lst+O['LIST_DEFAULT_ITEM_HEIGHT'],default)
    m.word(lst+O['W_Y'],SET['TOP']); m.word(lst+O['W_H'],SET['ROWS']*SET['ROW'])
    m.nodes[m.wm]={'type':'window_manager','children':[m.top]}
    m.word(view+O['W_W'],375); m.word(view+O['W_H'],SET['ROWS']*SET['ROW'])
    if builder=='display':  # the payload's Accent and Home rows, after three stock-shaped ones
        m.handlers[tramp['display']]='stock_display'; m.nodes[view]['name']='scroll_view_display'; m.word(payload_syms['display_sub'],sub)
        assert m.call(address=HOOKS['systemset_display_page_init'][0],args=(m.top,5,0,0),gap=0)==0
    else:
        for unused in range(2):  # learn the names it looks up, its scroll view's and its list view's: it stops at the first one missing
            m.call(address=builder,args=(m.top,0,0,0),gap=0)
            for c in m.calls:
                if c[0]=='widget_lookup': m.nodes[view if m.text(c[2]).startswith('scroll_view') else lst]['name']=m.text(c[2])
            m.calls.clear()
        assert m.call(address=builder,args=(m.top,0,0,0),gap=0)==0
    return m,view
def lay(m,view): return m.call(address=m.get(O['LIST_VIEW_LAYOUT_SLOT']),args=(0x1234,view,0,0),gap=0)
def tree(m,view):
    return [(geometry(m,i),[(geometry(m,b),[geometry(m,c) for c in m.nodes[b]['children']]) for b in m.nodes[i]['children']])
            for i in m.nodes[view]['children']]
# Stock's own list rows, built as stock's builders build them: a row, a box, the More page's speed row.
def stock_row(m,view,children,h=0):
    item=m.node('list_item'); button=m.node('button','0',children); m.nodes[item]['children']=[button]; m.word(item+O['W_W'],0); m.word(item+O['W_PARENT'],view); m.word(button+O['W_PARENT'],item)
    m.word(item+O['W_H'],h); m.nodes[view]['children'].append(item)
    em=m.alloc(4); it=m.alloc(0x28); m.word(button+O['W_EMITTER'],em); m.word(em,it); m.word(it+O['EMIT_TYPE'],O['EVT_CLICK'])  # stock's builder gives the row's button its click
    for k,v in zip(('W_X','W_Y','W_W','W_H'),(20,0,335,70)): m.word(button+O[k],v)
    for c in children: m.word(c+O['W_PARENT'],button)
    return item,button
def box(m,kind,name,x,y,w,h):
    c=m.node(kind,name)
    for k,v in zip(('W_X','W_Y','W_W','W_H'),(x,y,w,h)): m.word(c+O[k],v)
    return c
def speed_row(m,view):
    labels=[box(m,'hscroll_label','title',72,12,40,20),box(m,'hscroll_label','note',72,44,253,16)]; images=[box(m,'image',f'img_forward_{i}',x,9,42,61) for i,x in enumerate((120,177,231,283))]
    icon=box(m,'image','image',10,0,52,70); item,button=stock_row(m,view,[icon,*labels,*images]); return item,button,icon,labels,images
# The artist page's title: load_artistinfo_list writes "%s" of the record's artist, glibc's "(null)" for an artist
# with no name; the tab's load writes the language's Unknown Artist over it before the navbar is built from it, and
# leaves a named artist's alone.
for stock,want,keys in (('(null)','Unknown Artist',['player_unknown']),('Baroness','Baroness',[]),('(null) Jazz','(null) Jazz',[])):
    m=TitleMachine(page='artistinfo_page',cls=0xff01,rows=2); m.keys=[]; m.word(syms['g_local_classinfo_save'],0xff01)
    m.split=[m.song('Baroness')]; m.word(m.split[0]+O['REC_ALBUM_ARTIST'],m.string('Baroness'))
    m.u.mem_write(O['ARTIST_TITLE'],stock.encode()+b'\0')
    for tab in (1,0): m.call(address=HOOKS['load_localartist_list'][0],args=(tab,0,0,0),gap=0)
    assert m.text(O['ARTIST_TITLE'])==want and m.keys==keys,(stock,m.text(O['ARTIST_TITLE']),m.keys)
passed()
m,view=stock_list(lambda _:None,78); item,button,icon,labels,images=speed_row(m,view)
m.handlers[int(manifest['patch_symbols']['stock_playermore_trampoline'],16)]='stock_playermore'
assert m.call(address=HOOKS['playermore_page_init'][0],args=(m.top,0,0,0),gap=0)==0; lay(m,view)
assert m.nodes[icon]['visible'] and geometry(m,labels[0])==(72,12,40,20) and 'style:normal:font_size' not in m.nodes[labels[0]]; passed()
# More's white chevron: on the selected row only, and only where its kind opens a screen (PLAYMORE_ROWS: Queue, Add to Playlist, Download Cover & Lyrics, Album and Artist info), not on Delete's dialog, A-B Repeat's switch or Speed's buttons. Those rows' text ends before its box at 317.
def more_rows(boot):
    m,view=stock_list(boot,78); labels=[]
    for _ in range(6):
        labels.append(box(m,'hscroll_label','hscroll_label',72,0,253,70)); stock_row(m,view,[box(m,'image','image',10,0,52,70),labels[-1]])
    ab=box(m,'hscroll_label','hscroll_label',72,0,200,70); stock_row(m,view,[box(m,'image','image',10,0,52,70),ab,box(m,'image','img_abmode',276,0,50,70)])
    speed_row(m,view)
    m.handlers[int(manifest['patch_symbols']['stock_playermore_trampoline'],16)]='stock_playermore'
    assert m.call(address=HOOKS['playermore_page_init'][0],args=(m.top,0,0,0),gap=0)==0; lay(m,view)
    return m,view,labels,ab
m,view,labels,ab=more_rows(lambda _:None); assert all(len(m.nodes[i]['children'])==1 for i in m.nodes[view]['children']) and not m.icons; passed()  # SET0's stays stock's
# Stock's own table rows: under SET0 a title's bind is stock's and nothing else, and a row's layout is stock's.
for boot,classic in ((lambda _:None,False),):
    m=Machine(); boot(m); m.mock('widget_set_text_utf8','widget_move_resize','widget_set_children_layout')
    q=box(m,'hscroll_label','scrlabel_name',10,0,315,28); folder=box(m,'hscroll_label','listsscrlabel',128,0,140,28)
    bind=lambda w,t: m.call(address=payload_syms['stock_row_text'],args=(w,m.string(t),0,0),gap=0)
    assert bind(q,'Billie Jean')==0 and bind(folder,'Music')==0
    assert m.nodes[q]['text']=='Billie Jean'
    if classic:
        assert geometry(m,q)==(0,0,325,28) and geometry(m,folder)==(128,0,140,28) and m.nodes[q]['style:normal:font_name']=='classic-light' and m.nodes[q]['style:normal:font_size']==27
        m.nodes[q]['text']=''; bind(q,'\u5468\u6770\u502b'); assert m.nodes[q]['style:normal:font_name']=='default'
    else: assert geometry(m,q)==(10,0,315,28) and 'style:normal:font_name' not in m.nodes[q]
    row=m.node('button'); m.call(address=payload_syms['stock_set_row_layout'],args=(row,m.string('default(r=1,c=0,s=14)'),0,0),gap=0)
    vtable=m.get(m.get(row+O['W_CHILDREN_LAYOUT'])+O['CHILDREN_LAYOUT_VTABLE'])
    assert m.get(vtable+8)==payload_syms['compact_row_layout'] if classic else vtable==O['DEFAULT_LAYOUT_VTABLE']
passed()
# Queue's playing row: the build makes the red style white for every theme, so under a re-pitched set the row says so inline, red for the playing row, white (the ink) on any
# other, each bind; stock's use_style call comes here. The style hook then treats it as any stock red. Minimal keeps stock's call and no inline colour.
assert struct.unpack_from('<I',demo,fileoff(demo,0x53aeac))[0]==0x0c000000|payload_syms['stock_row_style']>>2
for boot,classic in ((lambda k:None,False),):
    m=Machine(); boot(m); q=box(m,'hscroll_label','scrlabel_name',10,0,315,28); use=lambda n: m.call(address=payload_syms['stock_row_style'],args=(q,m.string(n),0,0),gap=0)
    use('s_scrlabel_red24l'); on=m.nodes[q].get('style:normal:text_color'); use('s_scrlabel_white24l'); off=m.nodes[q].get('style:normal:text_color')
    assert m.nodes[q]['style']=='s_scrlabel_white24l'
    assert (on&0xffffffff,off&0xffffffff)==(color_t(O['STOCK_RED']),0xffffffff) if classic else (on,off)==(None,None)
passed()
# The playlist More page under SET0 keeps its 50 px icons, the text after them.
def pl_more(boot):
    m=Machine(); boot(m); m.handlers[int(manifest['patch_symbols']['stock_playlistsmore_trampoline'],16)]='stock_playlistsmore'
    b=[(box(m,'image',i,10,0,52,28),box(m,'hscroll_label',l,72,0,253,28)) for i,l in (('img_rename','label_rename'),('img_del','label_del'))]
    win=m.top=m.node('window','playlistsmore_page',[x for p in b for x in p]); m.word(win+O['W_PARENT'],m.wm)
    assert m.call(address=HOOKS['localmusic_playlistsmore_page_init'][0],args=(win,1,0,0),gap=0)==0
    return m,win,b
m,win,pl=pl_more(lambda k:None)
for img,lab in pl: assert m.nodes[img].get('visible',1) and geometry(m,lab)[0]==72
passed()
# Rows at the top and bottom of the four visible slots: text bands, icons and the trailing
# bitmaps' ink (switch_off/on span 0..50 x 13..38 of their 50px square; list_into and ticks fit
# inside) stay clear of the rounded glass, and nothing overlaps.
def check_row(m,item,slot):
    top=30+m.get(m.get(m.get(item+O['W_PARENT'])+O['W_PARENT'])+O['W_Y'])+slot*SET['ROW']
    for b in m.nodes[item]['children']:
        bx,by,bw,bh=geometry(m,b)
        assert (bx,by,bw,bh)==(0,0,375,geometry(m,item)[3])
        icon=label=trail=None
        for c in m.nodes[b]['children']:
            x,y,w,h=geometry(m,c); kind=m.nodes[c]['type']
            if kind=='image' and w==SET['ICON']:
                icon=(x,y,w,h); box=(x,top+y,w,h)
                assert (x,h)==(SET['ICON_X'],SET['ICON']) and y*2+h==bh and m.nodes[c]['draw_type']==O['IMAGE_DRAW_SCALE_DOWN']
            elif kind=='image':
                assert w==50 and x+w==375-SET['EDGE'], (x,w); trail=x; box=(x,top+y+(h-50)//2+13,50,25)
            else:
                label=(x,w); size=20 if h<30 else 24
                box=(x,top+y+(h-size)//2,w,size)
            x,y,w,h=box; inset=max(corner_inset(y),corner_inset(y+h))
            assert inset<=x and x+w<=375-inset, (m.nodes[c]['type'],box,inset)
        if icon and label: assert label[0]==icon[0]+icon[2]+SET['GAP']
        elif label: assert label[0]==SET['TEXT_X']
        if label and not trail: assert label[0]+label[1]==375-SET['TEXT_X']
        if label and trail: assert label[0]+label[1]<=trail+30  # the chevron's glyph starts 20px in
# A stock row with a second text line under its title (Bluetooth's Quality, 0x4c39e8) keeps SET0's row.
m,view=settings(0x4c617c); item,*_=stacked_row(m,view); assert lay(m,view)==0 and geometry(m,item)[3]==SET['ROW']; passed()
for classic in (0,):  # SET0's rows
    for builder in (0x4ca914, 0x4c617c, 0x4d3594, 0x4d5950, 'display'):  # language, Date and Time, System settings, Wi-Fi, Display
        m,view=settings(builder); items=[i for i in m.nodes[view]['children'] if m.nodes[i]['visible']]
        before=tree(m,view); assert lay(m,view)==0 and m.layouts==1
        assert m.get(m.get(view+O['W_PARENT'])+O['W_Y'])==(0 if classic else SET['TOP'])
        assert [geometry(m,i)[1] for i in items]==[SET['ROW']*k for k in range(len(items))], builder  # 78px items too
        assert all(geometry(m,i)[3]==SET['ROW'] for i in items)
        for item in items: check_row(m,item,0); check_row(m,item,SET['ROWS']-1)
        after=tree(m,view); assert after!=before
        assert lay(m,view)==0 and tree(m,view)==after, builder  # a later layout changes nothing
        passed()
# A list whose default_item_height is not SET_ROW (local pages, Home) keeps its rows as built.
m,view=settings(0x4d3594,default=72); before=tree(m,view); lay(m,view); after=tree(m,view)
assert [r[1] for r in after]==[r[1] for r in before] and all(r[0][3]==72 for r in after); passed()
# No settings label the payload builds is cut off (docs/internals.md#settings-labels): each row's text fits its laid-out box, a value row at each value a Centre steps it to (Sort at each of coverflow.c's names) and a
# slider's row at its widest. AWTK draws each glyph's stb advance, ascent - descent scaled to the size and rounded, no kerning;
# the box less hscroll_label's 2 px each side. A string key's text is stock's translation. Network Update and Lock Screen get
# stock's rows as its page built them. ponytail: pages built elsewhere aren't run (internals lists them).
FACES={}
def label_room(m,c,text=None):  # px its text needs beyond its box
    n=m.nodes[c]; face=n.get('style:normal:font_name','default'); px=n.get('style:normal:font_size') or int(re.search(r'(\d+)[lcr]$',n['style'])[1])
    f=FACES.get(face) or FACES.setdefault(face,TTFont(B/f'{face}.ttf',lazy=True)); cmap=f.getBestCmap(); scale=px/(f['hhea'].ascent-f['hhea'].descent)
    return sum(int(f['hmtx'][cmap[ord(ch)]][0]*scale+0.5) for ch in text or n['text'])+4-geometry(m,c)[2]
stock_page=lambda name: lambda k: k.handlers.__setitem__(int(manifest['patch_symbols'][f'stock_{name}_trampoline'],16),'stock_'+name)
SORTS=re.findall(r'"(Sort: [^"]+)"',re.search(r'sort_names\[\] = \{([^}]*)',(pathlib.Path(__file__).parent.parent/'src/ui/coverflow/coverflow.c').read_text())[1]); assert len(SORTS)==7,SORTS
playset=HOOKS['playset_playset_page_init'][0]
for boot,row in ((lambda k:None,SET['ROW']),):
    for builder,sub,more,rows in [('display',s,None,0) for s in range(4)]+[(HOOKS['systemset_sysset_page_init'][0],0,None,0),(playset,0,None,0),
                                  (playset,0,lambda k:k.word(payload_syms['playset_sub'],1),0),(HOOKS['systemset_powermanager_page_init'][0],0,stock_page('power'),0),
                                  (HOOKS['btmenu_rows'][0],0,lambda k:(stock_page('btrows')(k),k.byte(syms['g_bluetoothflag'],1)),0),
                                  (HOOKS['systemset_fwupdate_page_init'][0],0,stock_page('fwupdate'),2),(HOOKS['screensaver_rows'][0],0,stock_page('saverrows'),2),
                                  (HOOKS['screensaver_rows'][0],0,lambda k:(stock_page('saverrows')(k),k.config.update(LOCKLAYOUT='1')),2)]:  # At a Glance's rows
        CONFIG.clear(); CONFIG.update(WHEELSENSITIVITY='200',RESUMEMIN='120',XFADE='1',XFADESEC='15')
        m,view=settings(builder,default=row,sub=sub,boot=lambda k:(boot(k),k.byte(syms['g_keytone_flag'],1),more and more(k)))
        if rows: stock_rows(m,view,rows); assert m.call(address=builder,args=(m.top,5,0,0),gap=0,count=5_000_000)==0
        lay(m,view); assert m.nodes[view]['children'],builder
        if m.config.get('LOCKLAYOUT')=='1': assert any(m.nodes[c].get('text')=='Wheel Unlocks' for c in m.nodes),'At a Glance rows built'
        for r in m.nodes[view]['children']:
            b=m.nodes[r]['children'][0]; f,ctx=m.nodes[b].get('click',(0,0)); seen=[]
            while m.nodes[r].get('visible',1):  # a value row: Centre until its text comes round; a switch, a chevron or stock's row stays
                labels=list(row_labels(m,r)); texts=[m.nodes[c]['text'] for c in labels]
                if texts in seen: break
                seen.append(texts)
                for c in labels:
                    for text in SORTS if m.nodes[c]['text'] in SORTS else (None,): assert label_room(m,c,text)<=0,(builder,sub,text or m.nodes[c]['text'],label_room(m,c,text))
                if f<BASE or not texts or any(k.get('image')=='list_into' or k.get('name')=='_setting_switch'
                                              for k in (m.nodes[k] for k in m.nodes[b]['children'])): break
                assert m.call(address=f,args=(ctx,m.event,0,0),gap=0)==0
CONFIG.clear(); passed()
# A 78px item some other builder made (no stock settings button) keeps its height and children.
m,view=settings(0x4d3594); odd=m.node('list_item'); other=m.node('button')
m.nodes[odd]['children']=[other]; m.word(odd+O['W_H'],78); m.word(odd+O['W_W'],0)
for k,v in (('W_X',8),('W_Y',0),('W_W',359),('W_H',70)): m.word(other+O[k],v)
m.nodes[view]['children'].append(odd); lay(m,view)
assert geometry(m,odd)[3]==78 and geometry(m,other)==(8,0,359,70); passed()
# The wheel walks the laid-out rows, the bar spans the whole 68px row, the list
# scrolls to keep the row in view, and Centre and a tap reach the same button.
m,view=settings(0x4d3594); lay(m,view); items=m.nodes[view]['children']
buttons=[m.nodes[i]['children'][0] for i in items]
m.paint(view); assert m.selected(view)==0
for k in range(1,len(items)):
    m.call(); m.paint(view); i=k; assert m.selected(view)==i
    y=geometry(m,items[i])[1]-signed(m.get(view+O['SCROLL_Y']))
    assert 0<=y and y+SET['ROW']<=SET['ROWS']*SET['ROW'], (k,y)
    assert not m.bands and m.sel()[2:]==(375,SET['ROW'])
assert m.confirm()==11 and m.dispatched()[0][1]==buttons[-1]; passed()
m.click(buttons[2]); assert m.selected(view)==2; passed()

# The theme's rows get no face of their own: the bind is stock's.
for setup in (None,):
    ck,cb,ct=font_row(setup,'Title'); assert not [p for p in ck.nodes[ct] if p.endswith(':font_name') or p=='_font']
for config,face in (({},'default'),):
    ck=Machine(); ck.config.update(config); cw=ck.node('hscroll_label',text='Песни'); ck.call(address=payload_syms['theme_font'],args=(cw,3,-1,0),gap=0)
    assert ck.nodes[cw]['style:normal:font_name']==face and 'style:normal:font_size' not in ck.nodes[cw],config
passed()
# The fast-scroll letter (draw_centred) takes the system font.
for setup,face in ((lambda k: None,'default'),):
    lm=Machine(); setup(lm); lm.word(lm.canvas+O['CANVAS_ALIGN_V'],2); lm.word(lm.canvas+O['CANVAS_ALIGN_H'],3)
    lw,les=lm.page_list(40,extent=40*48,name='allmusic_page')
    for e in les: lm.nodes[e]['text']='row'
    lm.paint(lw,gap=0)
    for _ in range(4): lm.call(gap=100)
    lm.paint(lw,gap=0); assert [l['font'][0] for l in lm.letters]==[face],(face,lm.letters)
passed()
# Home at init: Split halves the screen and shows the art.
for config,listw,roww,shown in (({},O['HOME_SPLIT_W'],O['HOME_SPLIT_W'],1),):
    CONFIG.clear(); CONFIG.update(config); m=CoverflowMachine(); m.open()
    rowsw=[m.get(w+O['W_W']) for w in [m.list,*m.imgs]]
    assert rowsw==[listw]+[roww]*7 and m.nodes[m.art].get('visible',1)==shown,(config,rowsw); passed()
Machine.hook=orig_hook; CONFIG.clear()

# Wheel precision (docs/internals.md, Wheel movement): every tick moves, the list ends, and Key Tone
# moved from the press to the row change.
KEYDOWN=HOOKS['on_wm_keydown_before_fun'][0]
TONE=syms['g_keytone_flag']; SOUND_LATCH=0xa4bc00; KEY_LATCH=0xa4bbf8  # stock: one click a press; wheel lockout
def audible(m,tone=1):
    """Key Tone as on the device: the real stock buzzeer_switch runs, and only the system() command it
    hands the MCU, the hardware boundary, is mocked."""
    m.handlers.pop(syms['buzzeer_switch'],None); m.mock('system@GLIBC_2.0'); m.byte(TONE,tone)
    m.handlers[syms['pthread_create@GLIBC_2.2']]='thread:run'  # the click's worker, run at once
    return m
def press(m,key=NEXT,gap=1000):
    """The window manager's key-down-before through the stock entry (iPod: the hook), leaving the stock
    latches as stock does. Returns its buzzer commands; the Key Tone byte must come back as it was."""
    tone=bytes(m.u.mem_read(TONE,1))
    m.down=m.call(key,address=KEYDOWN,event_type=O['EVT_KEY_DOWN_BEFORE'],gap=gap,debounce=True)
    assert bytes(m.u.mem_read(TONE,1))==tone
    return buzzes(m)
def lift(m,key=NEXT):
    """Its key-up-before, at once; m.ret is the hook's result."""
    tone=bytes(m.u.mem_read(TONE,1))
    m.ret=m.call(key,event_type=O['EVT_KEY_UP_BEFORE'],gap=0,debounce=True)
    assert bytes(m.u.mem_read(TONE,1))==tone and m.u.mem_read(SOUND_LATCH,1)==b'\0'
    return buzzes(m)
def tick(m,key=NEXT,gap=1000): return press(m,key,gap)+lift(m,key)
def debounced(m):
    """Stock's wheel lockout after a button runs out: on_wm_timer_setup_state counts it down."""
    for _ in range(8): assert m.call(address=syms['on_wm_timer_setup_state'],args=(0,0,0,0),gap=0,debounce=True)==8
    assert m.u.mem_read(KEY_LATCH,1)==b'\0'
PLAY_STATUS,OUTPUT_WAY=0xa50084,0xa50088  # mclGetPlayStatus, mclGetOutputWay: their stock leaves read these
def routed(m,status=3,way=0,po=0,bal=0):
    """Key Tone's routing (ringnav_buzzer): the stock leaves run on these play status, output way and jacks."""
    for n in ('mclGetPlayStatus','mclGetOutputWay'): m.handlers.pop(syms[n],None)
    m.word(PLAY_STATUS,status); m.word(OUTPUT_WAY,way); m.byte(syms['g_po_status'],po); m.byte(syms['g_bal_status'],bal)
    return m
# Every Key Tone click (stock's three and ringnav()'s) goes through buzzeer_switch: with nothing plugged
# in, the buzzer as stock, playing or not; with either jack plugged in or a Bluetooth (1) or USB (2)
# output, none; Key Tone off, none.
for kw,want in (({'status':1},1),({},1),({'status':2},1),({'po':1},0),({'bal':1},0),({'way':1},0),
                ({'way':2},0),({'status':2,'po':1},0)):
    m=routed(audible(Machine()),**kw); m.call(address=syms['buzzeer_switch'],args=(1,0,0,0))
    assert buzzes(m)==want,kw
m=routed(audible(Machine(),tone=0)); m.call(address=syms['buzzeer_switch'],args=(1,0,0,0)); assert not buzzes(m); passed()
# Click With Headphones (IPOD KEYTONEHP=1): the buzzer clicks with either jack or BT/USB too, as stock; Key
# Tone off is still silent.
for kw,tone,want in (({'po':1},1,1),({'bal':1},1,1),({'way':1},1,1),({'way':2},1,1),({'po':1},0,0),({},0,0)):
    m=Machine(); m.config['KEYTONEHP']='1'; m=routed(audible(m,tone=tone),**kw)
    m.call(address=syms['buzzeer_switch'],args=(1,0,0,0)); assert buzzes(m)==want,(kw,tone)
passed()
# The click's own write (tone_worker). The cases above have no /dev/mcu, so they sound through stock's
# command. With one, the worker hands the MCU what cmd_mcu write_str buzzer does: libhardware2's
# mcu_write_data_timeout request with the string, its length with the NUL and cmd_mcu's timeout, twelve
# bytes as the Q2's kernel reads them, then closes it, and stock's command never runs.
class McuMachine(Machine):
    def __init__(self):
        super().__init__(); self.mcu=[]
        for n in ('open','ioctl','close'): self.handlers[syms[n+'@GLIBC_2.0']]='mcu:'+n
    def hook(self,u,address,size,unused):
        name=self.handlers.get(address,''); a,b,c=[u.reg_read(r) for r in REGS[:3]]
        if not name.startswith('mcu:'): return super().hook(u,address,size,unused)
        if name=='mcu:open': assert (self.text(a),b)==('/dev/mcu',2); self.mcu.append('open'); ret=9
        elif name=='mcu:ioctl': self.mcu.append((a,b,self.text(self.get(c)),self.get(c+4),self.get(c+8))); ret=7
        else: self.mcu.append(('close',a)); ret=0
        self.returns(ret,clobber=True)
m=routed(audible(McuMachine())); m.call(address=syms['buzzeer_switch'],args=(1,0,0,0))
assert m.mcu==['open',(9,0x80044d76,'buzzer',7,300000),('close',9)] and not buzzes(m); passed()
# A reboot keeps the place (playback.c ringnav_reboot): Restart (device_reboot) and the firmware update's
# dialog, which stops the player before it flashes, save as power-off does (save_memoryplay_info, which
# ringnav_savequeue hooks) before stock runs, with the dialog's arguments; a stopped player (1) saves nothing.
for entry,stock in (('device_reboot','reboot'),('dialog_checkfw_dialog_init','checkfw')):
    for status in (1,2,3):
        m=Machine(); m.handlers.pop(syms['mclGetPlayStatus'],None); m.word(PLAY_STATUS,status)
        m.handlers[payload_syms[f'stock_{stock}_trampoline']]='stock_'+stock
        m.call(address=syms[entry],args=(0x1234,0x5678,0,0),gap=0)
        got=[c for c in m.calls if c[0] in ('save_memoryplay_info','stock_'+stock)]
        assert [c[0] for c in got]==['save_memoryplay_info'][:status!=1]+['stock_'+stock],(entry,status)
        assert stock!='checkfw' or got[-1][1:3]==(0x1234,0x5678)
passed()

def turn(m,w,gaps,key=NEXT):
    got=[]
    for gap in gaps: assert m.call(key,gap=gap)==11; got.append(m.selected(w))
    return got
# 1. Every tick moves, however soon after the last (the wheel's ticks are real travel).
# Short and long lists and virtual tables, from row 0.
for table in (False,True):
    for count in (16,40):
        for gaps in ((1000,80),(1000,140),(1000,100,100),(1000,50,100),(1000,100,141,100,100)):
            m=Machine()
            if table:
                w,rs,es=m.table_page(n=4,name='playerqueue_page',rebind=True); m.word(w+O['TABLE_ROWS'],count)
            else: w,es=m.page_list(count,extent=count*48)
            m.paint(w); assert turn(m,w,gaps)==list(range(1,len(gaps)+1)),(table,count,gaps)
            passed()
# Home as built: the same, its ends bump then wrap after a pause, and Centre opens the row that is highlighted.
m=Machine(); view,imgs=home_list(m); click_target(m,imgs[2]); m.paint(view)
assert turn(m,view,(1000,100,100,1000,100,100,100,400))==[1,2,3,4,5,6,6,0]
assert m.get(view+O['SCROLL_Y'])==0 and turn(m,view,(1000,400,100,100),PREV)==[0,6,5,4]
assert m.confirm()==11 and m.dispatched()[0][1]==imgs[4]; passed()
# A BUTTONS dialog: the same between its buttons, and nothing scrolls.
m=Machine(); d=m.node('dialog','confirminfo_dialog'); m.word(d+O['W_PARENT'],m.wm); m.top=d
buttons=[m.entry(d,220) for _ in range(3)]; m.nodes[d]['children']=buttons
for b,x in zip(buttons,(20,147,274)): m.word(b+O['W_X'],x); m.word(b+O['W_W'],80); m.word(b+O['W_H'],80)
m.paint(d); got=[]
for gap in (1000,100,100): assert m.call(gap=gap)==11 and not m.moved(); got.append(m.selected(d))
assert got==[1,2,2] and m.confirm()==11 and m.dispatched()[0][1]==buttons[2]; passed()

# 4. List ends. Reaching an end ends the run, and every
# tick against an end bumps and re-arms the stop, so ticks 100 or 200ms apart never wrap, and only a tick
# EDGE_PAUSE_MS after the last one does, once. The tick after the wrap is a first one.
def ring(name='playlist_page'):
    m=Machine(); w,es=m.page_list(6,height=96,extent=288,name=name); m.paint(w)
    assert turn(m,w,(1000,)*5)==[1,2,3,4,5]
    return m,w,es
m,w,es=ring()
for gap in (100,100,200,200,O['EDGE_PAUSE_MS']-1):
    assert m.call(gap=gap)==11 and m.selected(w)==5 and m.get(w+O['SCROLL_Y'])==192,gap
    m.paint(w,gap=0); assert m.sel()==(0,42,240,48)  # bumped against the end
assert m.call(gap=O['EDGE_PAUSE_MS'])==11 and m.selected(w)==0 and m.get(w+O['SCROLL_Y'])==0
m.paint(w,gap=0); assert m.sel()==(0,0,240,48)
assert turn(m,w,(100,100,100))==[1,2,3] and turn(m,w,(100,100,100),PREV)==[2,1,0]
assert m.call(PREV,gap=100)==11 and m.selected(w)==0
m.paint(w,gap=0); assert m.sel()==(0,6,240,48)   # bumped down at the top, on the first tick
assert m.call(PREV,gap=O['EDGE_PAUSE_MS'])==11 and m.selected(w)==5; passed()
# A list that loads more at its end keeps hard ends: no bump and no wrap, however long the pause.
m,w,es=ring('tidal_mycollection_page')
for gap in (100,O['EDGE_PAUSE_MS'],1000):
    assert m.call(gap=gap)==11 and m.selected(w)==5
    m.paint(w,gap=0); assert m.sel()==(0,48,240,48)
passed()

# 5. Key Tone follows the row. Each tick is the pair the window manager delivers: key-down-before
# through the hook and the stock callback, then key-up-before. The count is the buzzer commands
# the real buzzeer_switch issues. On Home as built, four ticks leave rows 1, 2, 3, 4 and click
# once each; stock's one-click-per-press latch is set by the press and cleared by the
# release, as without the hook.
def home_machine(tone=1):
    m=audible(Machine(),tone); view,imgs=home_list(m); click_target(m,imgs[2]); m.paint(view)
    return m,view
m,view=home_machine(); got=[]
for gap in (1000,100,100,1000):
    n=press(m,gap=gap); assert n==0 and m.down==0 and m.u.mem_read(SOUND_LATCH,1)==b'\x01'
    got.append((n+lift(m),m.selected(view))); assert m.ret==11
assert got==[(1,1),(1,2),(1,3),(1,4)],got; passed()
# Slow ticks click on every row; Home's end bumps silently, then the wrap after a pause clicks;
# a repaint and a long wait add nothing.
m,view=home_machine()
assert [tick(m) for _ in range(6)]==[1]*6 and m.selected(view)==6
assert [tick(m,gap=gap) for gap in (1000,50,400,100)]==[0,0,1,1] and m.selected(view)==1
m.paint(view); assert not buzzes(m)
m.advance(10000); assert not buzzes(m); passed()
# buzzeer_switch also runs when it is silent, so its calls are not the count: stock always calls
# it on the press, with Key Tone held off; a row change adds the release's call.
m,view=home_machine(); seen=[]
m.u.hook_add(UC_HOOK_CODE,lambda u,a,size,x: seen.append(u.mem_read(TONE,1)[0]),begin=syms['buzzeer_switch'],end=syms['buzzeer_switch'])
assert tick(m)==1 and seen==[0,1] and tick(m,gap=100)==1 and seen==[0,1,0,1]; passed()
# An accelerated step is one click however many rows it takes (100ms ticks step
# 1,1,1,2,2,3,3,4,4,5,5,6,6,7,7,8 rows).
m,w,es=long_list(100,audible(Machine()))
assert [tick(m,gap=100) for _ in range(16)]==[1]*16 and m.selected(w)==65; passed()
# An end bump is silent and the wrap clicks once; the tick after it is a first one and clicks.
m=audible(Machine()); w,es=m.page_list(6,height=96,extent=288,name='playlist_page'); m.paint(w)
assert sum(tick(m) for _ in range(5))==5 and m.selected(w)==5
assert [tick(m,gap=gap) for gap in (100,200,200,O['EDGE_PAUSE_MS']-1)]==[0,0,0,0] and m.selected(w)==5
assert tick(m,gap=O['EDGE_PAUSE_MS'])==1 and m.selected(w)==0
assert tick(m,gap=100)==1 and m.selected(w)==1; passed()
# Rejected input is silent: a finger down, a window animation (held, its tick plays after),
# stock's wheel lockout after a button (until its countdown ends), and a turn while the screen
# is locked still clicks as stock.
m,w,es=long_list(8,audible(Machine()))
for field in ('pressed','animating'):
    setattr(m,field,1); assert tick(m)==0 and m.ret==11 and m.selected(w)==0; setattr(m,field,0)
m.advance(O['HOLD_POLL_MS']); assert m.selected(w)==1 and not m.timers  # the slide's tick plays after it
assert press(m,RETURN)==1 and lift(m,RETURN)==0 and m.ret==0 and m.u.mem_read(KEY_LATCH,1)==b'\x08'
assert tick(m)==0 and m.ret==11 and m.selected(w)==1
debounced(m); assert tick(m)==1 and m.selected(w)==2; passed()
# Restoring the selection is not a step: a recreated page recalls its row on paint silently.
m,w,es=long_list(20,audible(Machine()))
assert [tick(m) for _ in range(6)]==[1]*6 and m.selected(w)==6
w2,es2=m.page_list(20,extent=960,name='allmusic_page'); m.paint(w2)
assert m.selected(w2)==6 and not buzzes(m); passed()
# Centre is a button: its press clicks as stock, and the delayed confirmation adds nothing.
m,w,es=long_list(8,audible(Machine()))
assert press(m,CENTER)==1 and lift(m,CENTER)==0 and m.ret==11
m.advance(O['DOUBLE_CLICK_MS']); assert m.clicks==[es[0]] and not buzzes(m); passed()

# 6. The Key Tone setting. Off: everything above is silent and the rows still move. The click
# uses the setting at the moment of the step, and the byte is never left changed: press() and
# lift() check it after every call, whatever its value.
m,view=home_machine(tone=0)
assert [tick(m) for _ in range(4)]==[0,0,0,0] and m.selected(view)==4 and m.u.mem_read(TONE,1)==b'\0'; passed()
m,view=home_machine()
assert press(m)==0; m.byte(TONE,0); assert lift(m)==0 and m.selected(view)==1      # switched off in between
assert press(m)==0; m.byte(TONE,1); assert lift(m)==1 and m.selected(view)==2      # and back on
m.byte(TONE,0x5a); assert tick(m)==1 and m.u.mem_read(TONE,1)==b'\x5a'; passed()
# The paths outside row navigation sound exactly as the stock binary does, press for press,
# and do what they did: the volume, a scrub, the carousels, the pixel-scroll fallback, the
# buttons, a held key, a double press, and the wheel with the screen off or locked.
def stock(keys,**flags):
    s=audible(Machine(patched=False))
    for flag,value in flags.items(): s.byte(syms[flag],value)
    out=[]
    for key in keys:
        out.append(press(s,key)); s.call(key,address=HOOKS['on_wm_keyup_before_fun'][0],gap=0,debounce=True)
    return out
m=audible(Machine()); m.page('playing_page')
assert [tick(m,key) for key in (NEXT,PREV,NEXT)]==stock((NEXT,PREV,NEXT))==[1,1,1] and m.ret==0; passed()
m=audible(scrub_page()); centre(m); debounced(m)  # the double press's stock wheel lockout runs out
assert [tick(m,gap=100) for _ in range(3)]==stock((NEXT,)*3)==[1,1,1] and m.nodes[m.slider]['value']==130; passed()
m=audible(CoverflowMachine()); m.open()
assert [tick(m,gap=20) for _ in range(2)]==[1,1] and slide(m,m.slide)[3]==120; passed()
m=audible(Machine()); m.page('sysset_page','slide_menu')
assert tick(m)==1 and [c[0] for c in m.moved()]==['slide_menu_scroll_to_next']; passed()
m=audible(Machine()); w=m.page(t='table_client')
assert [tick(m,gap=100) for _ in range(3)]==[1,1,1] and m.get(w+O['TABLE_TOP'])==288; passed()
keys=(CENTER,RETURN,O['KEY_PLAY'],222,223)
m,w,es=long_list(8,audible(Machine()))
assert [tick(m,key) for key in keys]==stock(keys)==[1]*5 and m.selected(w)==0; passed()
# Either jack or Bluetooth in: the buttons and a row change are silent.
for kw in ({'po':1},{'bal':1},{'way':1}):
    m,w,es=long_list(8,routed(audible(Machine()),**kw))
    assert tick(m)==0 and m.selected(w)==1 and [tick(m,key) for key in keys]==[0]*5
    assert m.u.mem_read(TONE,1)==b'\x01'
passed()
# Music playing with nothing plugged in: the speaker still clicks.
m,w,es=long_list(8,routed(audible(Machine()),status=2))
assert tick(m)==1 and m.selected(w)==1 and [tick(m,key) for key in keys]==[1]*5; passed()
# A held key clicks once: stock's latch holds through its repeats and the long-press event.
m,w,es=long_list(8,audible(long_machine()))
assert [press(m,RETURN),press(m,RETURN,gap=500)]==[1,0]; long_return(m); assert not buzzes(m) and lift(m,RETURN)==0
assert len(destinations(m))==0 and press(m,RETURN)==1; passed()
m,w,es=long_list(3,audible(Machine()))
assert press(m,CENTER)==1 and m.release()==11 and press(m,CENTER,gap=100)==1 and m.release()==0 and m.screens==[0]; passed()
for flags in (dict(g_backlight_status=0),dict(g_backlight_status=0,g_keylock_flag=1,g_keylock_mode=1),
              dict(g_lockscreen_pageflag=1),dict(g_testmode_flag=1)):
    m,w,es=long_list(8,audible(Machine()))
    for flag,value in flags.items(): m.byte(syms[flag],value)
    locked='g_keylock_flag' in flags
    first=tick(m); ui_pass(m)  # each key its own pass, as its 1000 ms gap makes it: dark, a pass clicks once
    assert [first,tick(m,CENTER)]==stock((NEXT,CENTER),**flags)==[0 if locked else 1,1],flags
    assert m.selected(w)==0; passed()
# Screen off, the ticks one idle slept through are dispatched in one pass and click once (tone_dark); the
# next pass clicks again. Lit, each clicks, as stock.
for lit,want in ((0,[1,0,1]),(1,[1,1,1])):
    m,w,es=long_list(8,audible(Machine())); m.byte(syms['g_backlight_status'],lit)
    got=[tick(m),tick(m)]; ui_pass(m); assert got+[tick(m)]==want,lit
passed()
# Between a press and its release the page may change. List to volume: the silenced press is
# spent, the volume step is stock's, and the next press there clicks. Volume to list: stock
# already clicked, so the row change adds none.
m,w,es=long_list(8,audible(Machine())); lst=m.top
assert press(m)==0; m.page('playing_page'); assert lift(m)==0 and m.ret==0 and m.selected(w)==0
assert tick(m)==1 and m.ret==0
assert press(m)==1; m.top=lst; assert lift(m)==0 and m.ret==11 and m.selected(w)==1
assert tick(m)==1 and m.selected(w)==2; passed()
# A recreated page between the two, or a surface rebuilt at the same address: one click for the
# one row change on the live list.
m,w,es=long_list(8,audible(Machine()))
assert press(m)==0; w2,es2=m.page_list(8,extent=8*48,name='allmusic_page'); m.paint(w2,gap=0)
assert lift(m)==1 and m.selected(w2)==1 and m.selected(w)==0
wiped(m,w2); m.paint(w2,gap=0); assert m.selected(w2)==1 and tick(m)==1 and m.selected(w2)==2; passed()
# A dropped release (AWTK aborts pressed keys when windows change) leaves nothing behind. The
# next pair on the list clicks once. A new press elsewhere is stock's again: stock's own latch,
# still set by the dropped press, skips one click there, then the volume clicks as before. A
# release without its press moves the row silently, and a button's press takes the ownership
# back (stock's lockout then rejects that wheel release). Key Tone is never left off.
m,w,es=long_list(8,audible(Machine())); lst=m.top
assert press(m)==0 and tick(m)==1 and m.selected(w)==1
assert press(m)==0; m.page('playing_page'); assert [tick(m),tick(m)]==[0,1] and m.ret==0
m.top=lst; assert lift(m)==0 and m.ret==11 and m.selected(w)==2
assert press(m)==0 and press(m,RETURN)==0 and lift(m)==0 and m.ret==11 and m.selected(w)==2
assert lift(m,RETURN)==0 and press(m,RETURN)==1 and lift(m,RETURN)==0
debounced(m); assert tick(m)==1 and m.selected(w)==3
m.advance(10000); assert not buzzes(m) and m.u.mem_read(TONE,1)==b'\x01'; passed()
CONFIG.clear()

# Shuffle and Most Played: after stock's 11 Local Music rows, more in the same widgets and styles,
# moved first. The Shuffle row opens shuffle_page; its Shuffle Songs row saves shuffle as the
# play-mode setting does and plays every song (library class 0xf001) from a random track, leaving the staging deque
# as it was. Picks leave the page open; an empty library only says so. Most Played plays the
# counted songs, most played first, and leaves the play mode alone.
m=ShuffleMachine(); stock=[m.node('list_item') for _ in range(11)]
view=m.node('scroll_view','scroll_view_localmusic',stock); m.top=m.node('window','localmusic_page',[view])
assert m.call(address=HOOKS['localmusic_page_init'][0],args=(m.top,5,0,0),gap=0)==0
assert m.calls[0][:3]==('stock_localmusic',m.top,5)
# Library order: Shuffle; Artist, Album, All Songs, Genre, Era, Playlist, Ratings (in My Fav's place, hidden);
# Recently Added, Recent, Most Played, Frequent (hidden: Most Played is its list), Hi-Res, Long Songs, Games; then
# Update Library, last (stock rows by get_localmusic_showinfo index).
kids=m.nodes[view]['children']; row,era,rated,top,long=kids[0],kids[5],kids[7],kids[11],kids[14]
assert [kids[i] for i in (*range(1,5),6,8,9,10,12,13,16)]==[stock[i] for i in (3,2,1,4,10,6,9,8,7,5,0)] and m.nodes[row]['style']=='s_listitem_black'
icon,label,into=m.nodes[m.nodes[era]['children'][0]]['children']
assert m.nodes[icon]['image']=='local_era' and m.nodes[label]['text']=='Era' and m.nodes[into]['image']=='list_into'
icon,label,into=m.nodes[m.nodes[kids[15]]['children'][0]]['children']
assert m.nodes[icon]['image']=='local_games' and m.nodes[label]['text']=='Games' and len(kids)==17
icon,label,into=m.nodes[m.nodes[long]['children'][0]]['children']
assert m.nodes[icon]['image']=='local_longsongs' and m.nodes[label]['text']=='Long Songs'
assert [k for k in kids if not m.nodes[k].get('visible',1)]==[stock[6],stock[7]]  # My Fav and Frequent
icon,label,into=m.nodes[m.nodes[top]['children'][0]]['children']
assert m.nodes[icon]['image']=='local_frequentplay' and m.nodes[label]['text']=='Most Played'
icon,label,into=m.nodes[m.nodes[rated]['children'][0]]['children']
assert m.nodes[icon]['image']=='local_fav' and m.nodes[label]['text']=='Ratings' and m.nodes[into]['image']=='list_into'
# The Shuffle row: the local_shuffle icon, its label and stock's list_into trailing image, as the
# stock Local Music categories place them. Its button has no name, so stock's row click ignores it.
button=m.nodes[row]['children'][0]; icon,label,into=m.nodes[button]['children']
# Compare with the shipped constructor, whose iPod body and icon x differ from stock's.
library_body,library_icon_w,library_icon_x,library_draw_type=[struct.unpack_from('<I',demo,fileoff(demo,a))[0]&0xffff
                                                           for a in (0x535540,0x53566c,0x535678,0x5356a4)]
assert (library_body,library_icon_w,library_icon_x,library_draw_type)==(68,52,8,1)
assert m.nodes[button]['style']=='s_btn_listitem' and [m.get(button+O[k]) for k in ('W_X','W_Y','W_W','W_H')]==[20,0,335,library_body]
assert m.nodes[icon]['image']=='local_shuffle'
def library_geometry(m,k):
    b=m.nodes[k]['children'][0]; icon=m.nodes[b]['children'][0]
    assert [m.get(icon+O[f]) for f in ('W_X','W_Y','W_W','W_H')]==[library_icon_x,0,library_icon_w,library_body] and m.nodes[icon]['draw_type']==library_draw_type
    assert all(m.get(c+O['W_H'])==library_body for c in [b,*m.nodes[b]['children']])
for k in (row,rated,top,long): library_geometry(m,k)
assert m.nodes[label]['style']=='s_scrlabel_white24l' and m.nodes[label]['text']=='Shuffle' and not m.nodes[button].get('name')
assert m.nodes[into]['image']=='list_into' and [m.get(into+O[k]) for k in ('W_X','W_Y','W_W','W_H')]==[282,0,50,library_body]
f,ctx=m.handler(button,O['EVT_CLICK'])
assert m.call(address=f,args=(ctx,m.event,0,0),gap=0)==0
# It opens the menu: a black shuffle_page holding the three 48px rows and the grey note under them.
# The note is no tap target, so the wheel never lands on it. A second press opens nothing new.
page=m.top; assert m.nodes[page]['name']=='shuffle_page' and m.nodes[page]['style:normal:bg_color']==-0x1000000
assert m.call(address=f,args=(ctx,m.event,0,0),gap=0)==0 and m.top==page
m.page=page; menu=m.find('scroll_view'); rows=m.nodes[menu]['children']
def caption(r): return m.nodes[m.nodes[r]['children'][0]]['text']
assert [m.get(r+O['W_H']) for r in rows]==[48]*3 and [caption(r) for r in rows]==['Shuffle Songs','Shuffle Albums','Shuffle Folders']
assert m.texts()==['Shuffle']+[caption(r) for r in rows]+['Albums and folders take a moment to shuffle']
note=m.nodes[page]['children'][-1]
assert m.nodes[note]['type']=='hscroll_label' and m.nodes[note]['style:normal:text_color']==-0x555556 and m.nodes[note]['style:normal:font_size']==16 and not m.nodes[note].get('handlers')
# Shuffle Songs from the menu: the stock play-mode save, a random start, the staging deque kept.
def called(n): return [c[1:3] for c in m.calls if c[0]==n]
f0,ctx0=m.handler(rows[0],O['EVT_CLICK']); m.handlers[payload_syms['playback_shuffle']]='stock_playback_shuffle'  # a payload call: no t9
assert m.call(address=f0,args=(ctx0,m.event,0,0),gap=0)==0
assert called('config_playmode')==[(2,1)] and called('stock_playback_shuffle') and len(m.plays)==1 and m.plays[0][0]=='playing_page' and m.plays[0][2] in (0,1) and m.plays[0][3:]==(0xf001,2)
assert called('getAllMusic')==[(3,1)] and m.get(payload_syms['library_music'])==0
assert m.names(m.get(syms['tools_pdeq_directory']))==['staged'] and not m.toasts and m.top==page; passed()
# The note's place and font: under the rows, stock's face.
for t in ('0',):
    nm=ShuffleMachine(); note=shuffle_note(nm)
    assert [nm.get(note+O[k]) for k in ('W_X','W_Y','W_W','W_H')]==[20,200,335,24] and 'style:normal:font_name' not in nm.nodes[note],t
passed()
m.found=[]; m.plays=[]; m.calls=[]
assert m.call(address=f0,args=(ctx0,m.event,0,0),gap=0)==0
assert not called('config_playmode') and not m.plays and m.toasts[-1][0]=='dialog/msginfo_dialog' and m.toasts[-1][3]=='Update Library first' and m.top==page; passed()
# The other two rows queue and group the whole library, then play from the first shuffled group;
# the same handler runs with the row's index, and the page stays for another pick.
m.found=[m.song('T1'),m.song('T2')]; m.toasts=[]
for i in (1,2):
    m.plays=[]; m.calls=[]
    f2,ctx2=m.handler(rows[i],O['EVT_CLICK']); assert f2==f0 and ctx2==i
    assert m.call(address=f2,args=(ctx2,m.event,0,0),gap=0)==0 and m.top==page
    assert called('getAllMusic')==[(3,1)] and m.get(payload_syms['library_music'])==0
    assert m.plays and m.plays[-1][0]=='playing_page' and signed(m.plays[-1][3])==0xf001 and not m.toasts; passed()
# Return leaves the menu; a later press opens a fresh one. (key()'s advance clears calls, so the
# navigator_back check drives the page's own handler.)
m.plays=[]
assert m.key()==11
fk,ck=m.handler(page,O['EVT_KEY_UP'])
ev=m.alloc(0x40); m.word(ev,O['EVT_KEY_UP']); m.word(ev+O['EVENT_KEY'],O['KEY_RETURN'])
assert m.call(address=fk,args=(ck,ev,0,0),gap=0)==11 and [c[0] for c in m.calls].count('navigator_back')==1
m.close(); assert m.call(address=f,args=(ctx,m.event,0,0),gap=0)==0 and m.top!=page and m.nodes[m.top]['name']=='shuffle_page'; passed()
def home_settings(full,modern=0):
        # Home's Shortcut row with None picked: hidden, it moves after Settings, so the list's layout leaves no gap.
        CONFIG['SHORTCUT']='11'; m=ShuffleMachine(); del CONFIG['SHORTCUT']; view,imgs=home_list(m)
        assert m.call(address=home_hook[0],args=(m.top,0,0,0),gap=0)==0
        btn=named(m,m.top,'btn_shortcut'); order=lambda: [m.nodes[r]['name'][4:] for r in m.nodes[view]['children']]
        assert order()==['playing','localmusic','coverflow','folder','settings','shortcut'] and not m.nodes[btn]['visible']
        assert m.nodes[btn]['sensitive']==0; passed()  # hidden rows keep no taps
        # Its click and Settings' are bound at Home init. Settings slides the Settings list, stock's
        # Playback and System setting rows (stock binds them), into the list's place from the right,
        # the art staying; the wheel walks it, and Return slides the list back from the left with
        # its row kept.
        assert m.handler(named(m,m.top,'img_shortcut'),O['EVT_CLICK'])[0]==payload_syms['home_shortcut_open']
        m.mock('widget_animator_prop_create','widget_animator_prop_set_params','widget_animator_start')
        lst,sets,art=(named(m,m.top,n) for n in ('list_view_home','list_view_homeset','img_homeart'))
        sview=named(m,m.top,'scroll_view_homeset'); assert not m.nodes[sets]['visible']
        assert m.get(lst+O['W_Y'])==m.get(sets+O['W_Y'])==(0 if modern else O['HOME_TOP'])
        if modern:
            png=subprocess.check_output(['unsquashfs','-cat',str(B/'rootfs.squashfs'),
                                         'release/assets/default/raw/images/xx/list_into.png'])
            rgba=imagemagick('png:-','-depth','8','rgba:-',data=png)
            ink=[(i//4%50,i//4//50) for i in range(0,len(rgba),4) if rgba[i+3]]
        def arrow(v):  # Modern's chevron rides its bar, inside the glass
            if not modern: return
            m.clip=(0,0,375,320); m.paint(v)
            roww=O['HOME_MODERN_ROW'] if full else O['HOME_SPLIT_W']
            x,y,_=m.icons[0]
            shift=O['HOME_FULL_CHEVRON_SHIFT'] if full else O['HOME_CHEVRON_SHIFT']
            assert x==roww-O['CHEVRON_W']+25+shift and y==m.sel()[1]+SET0.home_row//2
            # Check the shipped glyph's ink, including its tapered ends, against the glass.
            for ix,iy in ink:
                inset=corner_inset(30+y-25+iy)
                assert inset<=x-25+ix<375-inset
        arrow(view)
        assert m.nodes[sets].get('sensitive')==0  # hidden rows take no taps on the top level
        for img in (named(m,m.top,'img_playset'),named(m,m.top,'img_sysset')): click_target(m,img)
        m.paint(view)
        for _ in range(6): m.call()
        assert m.selected(view)==6
        arrow(view)
        m.calls=[]; f,ctx=m.handler(named(m,m.top,'img_settings'),O['EVT_CLICK'])
        assert m.call(address=f,args=(ctx,m.event,0,0),gap=0)==0
        assert m.nodes[sets]['visible'] and not m.nodes[lst]['visible'] and m.nodes[art]['visible']==(not full) and m.nodes[sets]['animated']=='x'
        assert m.nodes[sets]['sensitive']==1 and m.nodes[lst]['sensitive']==0
        assert [c[1:3] for c in m.calls if c[0]=='widget_move_resize'][:1]==[(sets,375 if full else O['HOME_SPLIT_W'])]; passed()
        assert next(c[2] for c in m.calls if c[0]=='widget_animator_prop_create')==O['PAGE_SLIDE_MS']==120
        m.advance(119); assert signed(m.get(sets+O['W_X']))>0
        m.advance(1); assert m.get(sets+O['W_X'])==0 and not m.props
        m.paint(sview); arrow(sview); assert m.selected(sview)==0 and m.call()==11 and m.selected(sview)==1; arrow(sview); passed()
        m.calls=[]; assert m.call(O['KEY_RETURN'])==11
        assert m.nodes[lst]['visible'] and not m.nodes[sets]['visible'] and m.nodes[lst]['animated']=='x'
        assert m.nodes[lst]['sensitive']==1 and m.nodes[sets]['sensitive']==0
        assert [c[1:3] for c in m.calls if c[0]=='widget_move_resize'][:1]==[(lst,-(375 if full else O['HOME_SPLIT_W'])&0xffffffff)]
        assert next(c[2] for c in m.calls if c[0]=='widget_animator_prop_create')==120
        m.advance(120); assert m.get(lst+O['W_X'])==0 and not m.props
        m.paint(view); assert m.selected(view)==6; passed()
        # Return on Home's main list selects Now Playing; Return there opens it without starting a track.
        m.calls=[]; assert m.call(O['KEY_RETURN'])==11 and m.selected(view)==0 and not destinations(m)
        m.calls=[]; assert m.call(O['KEY_RETURN'])==11 and m.selected(view)==0
        dest=destinations(m); assert len(dest)==1 and m.text(dest[0][1])=='playing_page'
        assert [m.get(dest[0][2]+4*i) for i in range(4)]==[0,0,255,2]
        assert not any(c[0]=='player_start' for c in m.calls); passed()
kept=m  # the next case's machine, after these
m=kept

def home_back(full):
    m=NavigationMachine()
    view,imgs=home_list(m); home=m.top; m.order=[home]; m.sync_order(); m.paint(view)
    assert m.call(O['KEY_RETURN'])==11 and m.nodes[m.top]['name']=='playing_page'
    assert not any(c[0]=='player_start' for c in m.calls)
    m.call(O['KEY_RETURN'],address=0x53da5c,args=(m.top,m.event,0,0),gap=0)
    assert m.top==home; passed()
    # Screen, lock and held-release gates still precede the shortcut; animation also blocks it.
    for flag,value in GATES+[(None,1)]:
        m=Machine(); view,imgs=home_list(m); m.paint(view)
        if flag: m.byte(syms[flag],value)
        else: m.animating=value
        m.call(O['KEY_RETURN'])
        assert not destinations(m), flag
    m=long_machine(); view,imgs=home_list(m); m.paint(view)
    long_return(m); m.call(O['KEY_RETURN'],gap=0)
    assert not destinations(m); passed()
for full in (0,):
    home_settings(full); home_back(full)
# The theme's swap: Home's Settings list pushes in over its ms and easing; a list still sliding starts
# again from its rest, and at ms 0 the list is simply there.
def home_swap_motion():
    CONFIG.update(SHORTCUT='11'); m=ShuffleMachine(); del CONFIG['SHORTCUT']; view,imgs=home_list(m)
    assert m.call(address=home_hook[0],args=(m.top,0,0,0),gap=0)==0
    m.mock('widget_animator_prop_create','widget_animator_prop_set_params','widget_animator_start'); sets=named(m,m.top,'list_view_homeset')
    set_motion(m,'swap',300,2); f,ctx=m.handler(named(m,m.top,'img_settings'),O['EVT_CLICK'])
    def push(): m.calls=[]; m.call(address=f,args=(ctx,m.event,0,0),gap=0); return [c for c in m.calls if c[0]=='widget_animator_prop_create']
    assert push()[0][2]==300 and m.nodes[sets]['animated_easing']==2
    m.advance(299); assert signed(m.get(sets+O['W_X']))>0; m.advance(1); assert m.get(sets+O['W_X'])==0
    m.call(O['KEY_RETURN']); push(); m.advance(100); x=signed(m.get(sets+O['W_X'])); assert 0<x<O['HOME_SPLIT_W']
    m.call(O['KEY_RETURN']); assert push(); assert signed(m.get(sets+O['W_X']))==O['HOME_SPLIT_W']
    m.advance(300); assert m.get(sets+O['W_X'])==0
    m.call(O['KEY_RETURN']); m.advance(300); set_motion(m,'swap',0,0); assert not push() and m.nodes[sets]['visible'] and m.get(sets+O['W_X'])==0; passed()
home_swap_motion()
# Most Played opens a black mostplayed_page list (nothing played: "No plays yet", no rows); a second
# press while it is open does nothing. Its rows are the top PLAYS_TOP, most played first and, among
# equal counts, the most recently counted (earlier slot) first; a row plays that ranked list as a
# library queue (0xf001) from itself, leaving the play mode alone.
f,ctx=m.handler(m.nodes[top]['children'][0],O['EVT_CLICK'])
m.found=[m.song(n) for n in ('T1','T2','T3')]; m.calls=[]; toasts=len(m.toasts)
assert m.call(address=f,args=(ctx,m.event,0,0),gap=0)==0 and not m.plays and len(m.toasts)==toasts
m.page=m.top; assert m.nodes[m.page]['name']=='mostplayed_page' and m.nodes[m.page]['style:normal:bg_color']==-0x1000000
assert m.texts()==['No plays yet'] and not m.nodes[m.find('scroll_view')]['children']
assert m.call(address=f,args=(ctx,m.event,0,0),gap=0)==0 and m.top==m.page; m.close(); passed()
# Geometry sets: Edit Playlist's row follows the live pitch and body, as the page's asset rows do.
m=PlaylistEditMachine(); set_value(m,'pitch',28); set_value(m,'body',26); m.open_editor(28,26); passed()
gm=PlaylistEditMachine(); set_geom(gm,THEME_SET); gm.open_editor(); passed()  # the set theme_boot wrote, SET0
# Home's Settings list pushes in over 120 ms, sin_inout.
CONFIG.update(SHORTCUT='11'); m=ShuffleMachine(); del CONFIG['SHORTCUT']; home_list(m)
assert m.call(address=home_hook[0],args=(m.top,0,0,0),gap=0)==0; m.mock('widget_animator_prop_create','widget_animator_prop_set_params','widget_animator_start')
swap_values(m,120,8); passed()
# Windows from the theme: what each kind's hint does to a window as it loads or opens.
OTHER_HINT='htranslate(duration=270,easing=linear)'; FADE_HINT='fade(duration=300,easing=quadratic_out)'; ASSET_HINT=f"htranslate(duration={O['PAGE_SLIDE_MS']})"
EXTRA=('playerqueue_page','playermore_page','playerjumpinfo_page')
PAYLOAD=('shuffle_page','mostplayed_page','ratings_page','rated_page','era_page','era_albums_page','upnext_page','playlistedit_page','games_page')
DIALOGS=('confirminfo_dialog','addplaylist_dialog','sortselect_dialog')
# The theme's pages: a stock page with a slide keeps the asset's, over Home or anything else, and nothing is written.
for t in '0':
    for below in ('home_page','album_page',None):
        m=motion_machine()
        if below: motion_over(m,below)
        w=motion_load(m,'localmusic/albuminfo_page',anim_hint=ASSET_HINT); assert m.nodes[w]['anim_hint']==ASSET_HINT and hint_writes(m)==0,(t,below)
passed()
# A theme's page hint holds over any window, Home included.
for below in ('album_page','home_page'):
    m=motion_machine(); set_hint(m,'page',FADE_HINT); motion_over(m,below); assert m.nodes[motion_load(m,'localmusic/albuminfo_page',anim_hint=ASSET_HINT)]['anim_hint']==FADE_HINT,below
passed()
# Queue, More and Go to, a page with no slide, and the payload's own pages stay instant, over Home too; Cover Flow's too.
for t in '0':
    m=motion_machine(); assert all('anim_hint' not in m.nodes[motion_load(m,n)] for n in (*EXTRA,'wifi_page')),t
    for name in (*PAYLOAD,'chapters_page','coverflow_page'):
        m=motion_machine(); assert 'anim_hint' not in m.nodes[motion_open(m,name)],(t,name)
        motion_over(m,'home_page'); assert 'anim_hint' not in m.nodes[motion_open(m,name)],(t,name)
passed()
# A theme with a Cover Flow hint: its page takes it, and no other page does.
m=motion_machine(); set_hint(m,'coverflow',FADE_HINT); assert m.nodes[motion_open(m,'coverflow_page')]['anim_hint']==FADE_HINT; passed()
# Now Playing stays instant. A theme with a hint pushes it back on Return only.
m=motion_machine(); np=motion_load(m,'playing_page'); assert not {'anim_hint','open_anim_hint','close_anim_hint'}&set(m.nodes[np])
m=motion_machine(); set_hint(m,'playing',OTHER_HINT); np=motion_load(m,'playing_page')
assert m.nodes[np]['close_anim_hint']==OTHER_HINT and not {'anim_hint','open_anim_hint'}&set(m.nodes[np]); passed()
# The list under a close-hinted Now Playing draws its held row while Now Playing slides out.
def under_np(hint):
    q=vol_np(); vol_closed(q)
    if hint: set_hint(q,'playing',hint)
    w,_=q.page_list(3); q.paint(w); assert q.call()==11 and q.selected(w)==1; q.word(w+O['W_PARENT'],q.top); q.word(q.top+O['W_PARENT'],q.wm)
    q.top=q.win; bare(q); q.strokes=[]; q.paint(w,gap=0); return q,w
q,w=under_np(OTHER_HINT); assert q.drawn() and q.selected(w)==1
q,w=under_np(None); assert not q.drawn(); passed()
# Dialogs show at once: a confirm, add to playlist and the hold menu take no hint, and keep their dim as the asset has it.
for name in DIALOGS:
    m=motion_machine(); d=motion_load(m,name,'dialog',highlight='default(alpha=200)')
    assert 'anim_hint' not in m.nodes[d] and m.nodes[d]['highlight']=='default(alpha=200)' and hint_writes(m)==0,name
passed()
# The volume dialog is no window slide, and a dialog not named here stays as it is.
m=motion_machine(); d=motion_load(m,'dialog/volume_dialog','dialog'); assert 'anim_hint' not in m.nodes[d]
m=motion_machine(); d=motion_load(m,'dialog/other_dialog','dialog',highlight='default(alpha=200)'); assert 'anim_hint' not in m.nodes[d] and m.nodes[d]['highlight']=='default(alpha=200)'; passed()
# The artist veil keeps the theme's hint: cleared to open unseen, the push back for its own Return.
am=ArtistCoverflow(page='localclass_page',cls=0xff01,rows=2)
am.handed=[]; am.config['ARTISTCF']='1'; am.split=[am.song('Baroness'),am.song('STP')]; am.word(am.row(1)+O['REC_ALBUM'],am.string('Other album'))
for r in am.split: am.word(r+O['REC_ALBUM_ARTIST'],am.get(r+O['REC_NAME']))
am.found=[am.split[0]]; am.artist_page('artistinfo_page'); am.nodes[am.top]['anim_hint']=OTHER_HINT
am.call(address=HOOKS['load_localartist_list'][0],args=(1,0,0,0),gap=0); assert am.nodes[am.top]['anim_hint']==''
am.advance(0); assert am.handed==[1] and am.nodes[am.top]['anim_hint']==OTHER_HINT; passed()
# A sliding page of ours holds wheel ticks as a stock page does.
m=motion_machine(); p=motion_open(m,'shuffle_page'); m.nodes[p]['anim_hint']=ASSET_HINT
w,es=m.page_list(10); m.top=p; m.nodes[p]['children']=[w]; m.word(w+O['W_PARENT'],p); m.paint(w); m.animating=1
for gap in (1000,20,20): assert m.call(gap=gap)==11
assert m.selected(w)==0; m.animating=0
for i in (1,2,3): m.advance(O['HOLD_POLL_MS']); assert m.selected(w)==i
assert not m.timers; passed()
# The theme declares no hints: no load or open writes a hint or a highlight.
for t in ('0',):
    m=motion_machine(); hints=0; motion_over(m,'home_page')
    for n,kw in (('playing_page',{}),('localmusic/albuminfo_page',{'anim_hint':ASSET_HINT}),*((n,{'highlight':'default(alpha=200)'}) for n in (*DIALOGS,*EXTRA))):
        motion_load(m,n,**kw); hints+=hint_writes(m)
    motion_open(m,'shuffle_page'); hints+=hint_writes(m); motion_open(m,'coverflow_page'); hints+=hint_writes(m); assert hints==0,t
passed()
# The Library rows follow the constructor's live body and icon x, whichever group the audit gave them.
m=ShuffleMachine(); m.record_syscalls(); m.handlers[int(manifest['patch_symbols']['stock_ui_load_trampoline'],16)]='stock_ui_load'
set_value(m,SITES[0x535540],60); set_value(m,SITES[0x535678],6)
m.call(address=load,args=(m.string('system_bar'),0,0,0),gap=0)
stock=[m.node('list_item') for _ in range(11)]; view=m.node('scroll_view','scroll_view_localmusic',stock); m.top=m.node('window','localmusic_page',[view])
assert m.call(address=HOOKS['localmusic_page_init'][0],args=(m.top,5,0,0),gap=0)==0
button=m.nodes[m.nodes[view]['children'][0]]['children'][0]; icon=m.nodes[button]['children'][0]
assert m.get(button+O['W_H'])==60 and m.get(icon+O['W_X'])==6; passed()
# The Library's labels get no face of their own: the bind is stock's.
lm=ShuffleMachine(); lstock=[lm.node('list_item') for _ in range(11)]
lv=lm.node('scroll_view','scroll_view_localmusic',lstock); lm.top=lm.node('window','localmusic_page',[lv])
assert lm.call(address=HOOKS['localmusic_page_init'][0],args=(lm.top,5,0,0),gap=0)==0
assert not [k for n in lm.nodes.values() for k in n if str(k).endswith('font_name')]; passed()
m=ShuffleMachine(); m.found=[m.song(f'T{i}') for i in range(130)]
m.word(m.found[1]+O['REC_ARTIST'],0)  # untagged: the count alone
slots=[(fnv('/p/T3'),5),(fnv('/p/T1'),2),(fnv('/p/T7'),5)]+[(fnv(f'/p/T{i}'),1) for i in range(8,130)]
m.counts=b''.join(struct.pack('<2I',*e) for e in slots).ljust(8*O['PLAYS_SLOTS'],b'\0')
m.calls=[]
assert m.call(address=f,args=(ctx,m.event,0,0),gap=0,count=50_000_000)==0; m.page=m.top
# Only the counted songs' rows are read, uncopied: a pass over songtable's ids and paths, then those rows by id, scoped
# to music there. A copy of the whole library OOM-killed demo on a 47,000-song library.
reads=[m.text(c[2]) for c in m.calls if c[0] in ('toolsQueryDbTable','dbquery')]
assert not called('getAllMusic') and len(reads)==2 and reads[0]=='select id,fileurl,time from songtable'
assert reads[1].startswith('select * from songtable not indexed where id in (')
assert reads[1].endswith(f") and {MUSIC_WHERE.replace(LIBRARY_SCOPE,'1')} order by time_create desc,id")  # no scope rules
assert sorted(map(int,re.search(r'in \(([\d,]*)\)',reads[1])[1].split(',')))==[1,3,7]+list(range(8,130))
assert not [c for c in m.calls if c[0] in ('deque_init_copy','deque_assign')]
assert m.names(m.get(syms['tools_pdeq_directory']))==['staged']
ranked=['T3','T7','T1']+[f'T{i}' for i in range(8,130)][:O['PLAYS_TOP']-3]
# Each 64px row: the title over its artist (when tagged) and play count, in 16px stock grey.
details=['Artist · 5 plays','Artist · 5 plays','2 plays']+['Artist · 1 play']*(O['PLAYS_TOP']-3)
assert m.texts()==['Most Played']+[x for p in zip(ranked,details) for x in p]
rows=m.nodes[m.find('scroll_view')]['children']; assert len(rows)==O['PLAYS_TOP']
assert [(m.get(rows[1]+O['W_Y']),m.get(rows[1]+O['W_H']))]==[(64,64)]
title,detail=m.nodes[rows[1]]['children']
assert m.nodes[title]['style']==m.nodes[detail]['style'] and m.nodes[title]['style']=='s_scrlabel_white20l' and m.get(title+O['W_Y'])+m.get(title+O['W_H'])<=m.get(detail+O['W_Y'])
assert m.nodes[detail]['style:normal:text_color']==-0x555556 and m.nodes[detail]['style:normal:font_size']==16
assert m.get(detail+O['W_Y'])+m.get(detail+O['W_H'])<=64
r=m.nodes[m.find('scroll_view')]['children'][2]; g,c=m.handler(r,O['EVT_CLICK'])
assert m.call(address=g,args=(c,m.event,0,0),gap=0)==0
assert m.queued==ranked and m.plays==[('playing_page',m.plays[0][1],2,0xf001,2)] and not called('config_playmode'); passed()
# A Play/Pause hold on a row opens the song menu, as Coverflow's tracks do, over the ranked list.
m.handlers[syms['navigator_to']]='q:navigator_to'; view=m.find('scroll_view'); m.paint(view); m.call()
m.press(100); assert m.hold()==11 and m.nodes[m.title]['text']=='T7' and m.release()==0
assert m.labels()==['Play Next','Add to Queue','Add to Favourites','Go to Artist']; passed()
# Opened again, the kept tracks are ranked again without reading the library; a library change reads it again.
m.close(); m.found=m.found[:8]; m.calls=[]
assert m.call(address=f,args=(ctx,m.event,0,0),gap=0,count=50_000_000)==0 and not called('toolsQueryDbTable')
m.page=m.top; assert m.texts()==['Most Played']+[x for p in zip(ranked,details) for x in p]
m.close(); m.calls=[]; m.rescan(); m.calls=[]
assert m.call(address=f,args=(ctx,m.event,0,0),gap=0,count=50_000_000)==0 and called('toolsQueryDbTable')
m.page=m.top; assert m.texts()==['Most Played']+[x for p in zip(ranked[:3],details[:3]) for x in p]; passed()
# Without memory for the fetch's SQL (songs_by_id's calloc refused, as test/playback.py refuses songs_by_path's), the
# whole library is read once, as getAllMusic(3) gives it, and ranked the same.
m=FetchRefused(); m.found=[m.song(f'T{i}') for i in range(130)]; m.word(m.found[1]+O['REC_ARTIST'],0)
m.counts=b''.join(struct.pack('<2I',*e) for e in slots).ljust(8*O['PLAYS_SLOTS'],b'\0'); m.calls=[]
assert m.call(address=f,args=(ctx,m.event,0,0),gap=0,count=50_000_000)==0; m.page=m.top
assert m.refused==1 and [c[0] for c in called('getAllMusic')]==[3]
assert m.texts()==['Most Played']+[x for p in zip(ranked,details) for x in p]; passed()

# View Queue on a shuffle (Now Playing's hold menu, Up Next's list): a Play/Pause hold on a row plays its track
# next, a move, not Play Next's copy, the queue as it was; the rows are taken again with the pick at row 0, the
# selection there, with no menu, toast or play/pause. A row already next stays there; playback is not touched; once
# the queue changes under the page a hold says so and takes the rows again from the live queue.
m=CoverflowMachine(page='playing_page',pos=1); q=m.deque([m.song(c) for c in 'ABCDE'])
m.word(syms['mcl_pdeqplaylist'],q); m.word(O['MCL_POOL'],m.deque(list(range(5)),'int'))
assert m.call(address=payload_syms['playback_set'],args=(0,1,0,0),gap=0)==1
m.press(10); assert m.hold()==11 and 'Up Next' not in m.labels(); m.release()
m.pick(m.labels().index('View Queue')); m.advance(0); m.page=m.top; assert m.nodes[m.page]['name']=='upnext_page'
up=m.texts()[1::2]; assert len(up)==4 and 'B' not in up and m.texts()[0]=='View Queue'
view=m.find('scroll_view'); m.paint(view); m.call(); assert m.selected(view)==1
m.press(20); assert m.hold()==11 and m.release()==0 and not m.toasts
want=[up[1],up[0]]+up[2:]; assert m.texts()[1::2]==want and m.names()==list('ABCDE') and m.mcl('MCL_POS')==1
view=m.find('scroll_view'); assert m.selected(view)==0 and not m.playback() and m.top==m.page
m.paint(view); m.call(O['KEY_NEXT']); assert m.selected(view)==1
m.call(O['KEY_PREV']); assert m.selected(view)==0
toasts=len(m.toasts); m.press(30); assert m.hold()==11 and m.release()==0 and len(m.toasts)==toasts
assert m.texts()[1::2]==want and m.names()==list('ABCDE')
m.deqs[q][1][4]=m.song('F'); m.call(O['KEY_NEXT']); toasts=len(m.toasts)
m.press(40); assert m.hold()==11 and m.release()==0 and len(m.toasts)==toasts+1 and m.toasts[-1][3]=='Queue changed'
fresh=m.texts()[1::2]; assert fresh[0]==up[1] and 'F' in fresh and 'E' not in fresh and m.selected(m.find('scroll_view'))==0
m.close(); passed()

# Ratings (ratings.c rate_*): 5 hearts are stock's My Fav, 1-4 kept in /mnt/data/ringnav-ratings by listen_key with
# the hearts in its low three bits. Now Playing's heart: stock's click (0x53c968, bound to img_fav with the window) is
# swapped for one telling a tap, stock's toggle that leaves nothing kept, from a RATE_HOLD_MS hold, which opens the
# picker: five of the heart's images on a dark panel, the wheel moving the rating, Centre saving and Return leaving it.
m=RateMachine()
# Bound: stock's click off img_fav, the payload's click and press on, the fill hidden; nothing read yet beyond the file.
assert ('widget_off_by_func',m.fav,O['EVT_CLICK'],FAV_CLICK) in m.calls and m.badge() is None and m.panel() is None
assert [t for t,f,ctx in m.nodes[m.fav]['handlers']]==[O['EVT_CLICK'],O['EVT_POINTER_DOWN']]
assert m.nodes[m.nodes[m.get(m.fav+O['W_PARENT'])]['children'][-1]]['sensitive']==0; passed()  # the fill leaves the heart its taps
# A tap is stock's heart: B (playing) into My Fav, nothing kept; again, out. Its click returns 0, as stock's:
# a STOP would skip the slide_view's own release and leave its grab on the window.
assert m.tap()==0 and m.favs=={'B'} and m.nodes[m.fav]['image']=='play_fav' and m.kept()==[]
assert m.tap()==0 and m.favs==set(); passed()
# A press shorter than the hold, then its click: still the tap.
def aborts(): return [c for c in m.calls if c[0]=='widget_dispatch_event_to_target_recursive' and m.get(c[2])==O['EVT_POINTER_ABORT']]
m.calls=[]; m.heart(O['RATE_HOLD_MS']-1); assert m.panel() is None and not aborts() and m.tap(press=False)==0 and m.favs=={'B'}; passed()
# A hold opens the picker on 5 (My Fav), aborting the press so the slide_view drops its grab; its release's click does nothing.
m.calls=[]; m.heart(); assert m.hearts()==['play_fav']*5 and m.caption()=='5 of 5' and [c[1] for c in aborts()]==[m.np]
assert m.tap(press=False)==0 and m.favs=={'B'}; passed()
# The wheel moves the rating within 0-5; Return leaves it as it was.
m.top=m.np
for k,want in ((O['KEY_NEXT'],5),(O['KEY_PREV'],4),(O['KEY_PREV'],3)): assert m.call(k)==11
assert m.hearts()==['play_fav']*3+['play_unfav']*2 and m.caption()=='3 of 5' and m.favs=={'B'}
assert m.call(O['KEY_RETURN'])==11 and m.panel() is None and m.favs=={'B'} and m.kept()==[]; passed()
# Centre saves 3: My Fav out through stock's own click, 3 kept, the fill on the empty heart.
m.heart()
for _ in range(2): m.call(O['KEY_PREV'])
assert m.call(O['KEY_CENTER'])==11 and m.panel() is None and m.favs==set()
assert m.kept()==[(key_of('B')&~7)|3] and m.badge()=='3'; passed()
# Down to 0 clears it; a tap on the third heart saves 3 again; a tap on the heart (into My Fav) leaves nothing kept.
m.heart()
for _ in range(4): m.call(O['KEY_PREV'])
assert m.caption()=='Unrated' and m.hearts()==['play_unfav']*5
m.call(O['KEY_CENTER']); assert m.kept()==[] and m.badge() is None and m.favs==set()
m.heart(); p=m.panel(); assert m.nodes[p]['sensitive']==1; heart=[h for h in m.nodes[p]['children'] if m.nodes[h]['type']=='image'][2]
# The hold's own release lands on the picker, which opened under the finger: with no press on a heart, or one within
# RATE_SETTLE_MS of the opening, it picks nothing (#303). A press after that and its click are the tap.
f,ctx=m.handler(heart,O['EVT_CLICK']); d,dctx=m.handler(heart,O['EVT_POINTER_DOWN'])
assert m.call(address=f,args=(ctx,m.event,0,0),gap=0)==11 and m.panel()==p and m.kept()==[]
m.call(address=d,args=(dctx,m.event,0,0),gap=0); assert m.call(address=f,args=(ctx,m.event,0,0),gap=0)==11 and m.panel()==p and m.kept()==[]
m.now+=400; m.call(address=d,args=(dctx,m.event,0,0),gap=0); m.call(address=f,args=(ctx,m.event,0,0),gap=0)
assert m.panel() is None and m.nodes[p]['sensitive']==0 and m.kept()==[(key_of('B')&~7)|3] and m.badge()=='3'
assert m.tap()==0 and m.favs=={'B'} and m.kept()==[] and m.badge() is None; passed()
# A tap or a saved rating makes the card's copy due, 5 s on; a picker left unsaved doesn't.
rc_due=payload_syms['rc_due']; m.word(rc_due,0); m.heart(); m.call(O['KEY_RETURN']); assert not m.get(rc_due)
assert m.tap()==0 and m.get(rc_due)==1
m.word(rc_due,0); m.heart(); m.call(O['KEY_NEXT']); m.call(O['KEY_CENTER']); assert m.get(rc_due)==1 and m.kept()==[(key_of('B')&~7)|1]
assert m.tap()==0 and m.favs=={'B'} and m.kept()==[]; passed()
# Kept across boots; the fill follows the playing track on the UI tick.
assert m.tap()==0 and m.favs==set(); m.heart(); m.call(O['KEY_NEXT']); m.call(O['KEY_NEXT']); m.call(O['KEY_CENTER'])
m2=RateMachine(m.files['/mnt/data/ringnav-ratings']); assert m2.badge()=='2'
m2.word(O['MCL_POS'],0); m2.advance(500); assert m2.badge() is None; passed()
# Hold Play/Pause on Now Playing: Rate last, with the hearts, and no Next/Previous album outside Shuffle Albums/Folders; its row opens the same picker.
m2.word(O['MCL_POS'],1); m2.handlers[syms['navigator_to']]='q:navigator_to'; m2.press(100)
assert m2.hold()==11 and m2.labels()[-2:]==['Group by: Album','Rate  ♥♥♡♡♡'] and m2.release()==0
m2.pick(len(m2.labels())-1); m2.advance(0); m2.top=m2.np; assert m2.caption()=='2 of 5' and m2.call(O['KEY_RETURN'])==11; passed()
# More…: last, below Rate, while Now Playing has its img_more; its row clicks that as a tap would
m3=RateMachine(); more=m3.node('image','img_more'); m3.nodes[m3.np]['children'].append(more); m3.word(more+O['W_PARENT'],m3.np)
m3.handlers[syms['navigator_to']]='q:navigator_to'; m3.press(100)
assert m3.hold()==11 and m3.labels()[-2:]==['Rate','More…'] and m3.release()==0
m3.pick(len(m3.labels())-1); m3.advance(0)
assert [m3.get(c[2]) for c in m3.dispatched() if c[1]==more]==[O['EVT_CLICK']]; passed()
# Ratings: Top Rated (4-5), Loved (5), All Rated and Disliked (1), most hearts first, then title order.
m=RateMachine(b''.join(struct.pack('<I',(fnv(path)&~7)|h) for path,h in (('/p/A',1),('/mnt/mmc/Audiobooks/C.m4b',4),('/mnt/mmc/Podcasts/E.mp3',2))).ljust(4*O['RATE_SLOTS'],b'\0'))
m.found=[m.song(n) for n in ('A','B','C','D','E')]; m.fav_songs=[m.song('D')]
m.word(m.found[2]+O['REC_PATH'],m.string('/mnt/mmc/Audiobooks/C.m4b'))
m.word(m.found[4]+O['REC_PATH'],m.string('/mnt/mmc/Podcasts/E.mp3'))
m.top=m.node('window','localmusic_page'); view=m.node('scroll_view','scroll_view_localmusic',[m.node('list_item') for _ in range(11)])
m.nodes[m.top]['children']=[view]; m.call(address=HOOKS['localmusic_page_init'][0],args=(m.top,5,0,0),gap=0)
f,ctx=m.handler(m.nodes[m.nodes[view]['children'][7]]['children'][0],O['EVT_CLICK'])
assert m.call(address=f,args=(ctx,m.event,0,0),gap=0)==0; menu=m.top; m.page=menu
assert m.nodes[menu]['name']=='ratings_page' and m.texts()==['Ratings','Top Rated','Loved','Albums','All Rated','Disliked']
want={0:['D','C'],1:['D'],2:['D','C','E','A'],3:['A']}
hearts={'D':'♥♥♥♥♥','C':'♥♥♥♥♡','E':'♥♥♡♡♡','A':'♥♡♡♡♡'}
for i,names in want.items():
    row=m.nodes[m.find('scroll_view',menu)]['children'][i+(i>=2)]; g,c=m.handler(row,O['EVT_CLICK'])  # Albums aside
    assert m.call(address=g,args=(c,m.event,0,0),gap=0,count=50_000_000)==0; m.page=m.top
    assert m.nodes[m.page]['name']=='rated_page'
    assert [c for c in m.calls if c[0]=='getAllMusic'][-1][1:]==(0,0)
    assert m.texts()==[('Top Rated','Loved','All Rated','Disliked')[i]]+[x for n in names for x in (n,hearts[n]+' · Artist')],m.texts()
    if i==2:  # a row plays the list from there, as a library queue
        r=m.nodes[m.find('scroll_view')]['children'][1]; g,c=m.handler(r,O['EVT_CLICK'])
        assert m.call(address=g,args=(c,m.event,0,0),gap=0)==0 and m.queued==names and m.plays[-1][2:]==(1,0xf001,2)
    m.close(); m.page=menu
m.found=[m.song('Z')]; m.fav_songs=[]; m.calls=[]; row=m.nodes[m.find('scroll_view',menu)]['children'][0]; g,c=m.handler(row,O['EVT_CLICK'])
m.call(address=g,args=(c,m.event,0,0),gap=0); m.page=m.top
assert m.texts()==['Top Rated','No songs yet','Hold the heart on Now Playing to rate']; passed()
# A Ratings list's cost, in payload instructions: each song looks itself up in My Fav's keys and in the kept, each
# sorted, not in every rated one. 1,000 songs, 250 My Fav rows and 250 kept, 12 of each in the library (so few rows
# are built), All Rated: 626,420 measured, where walking every rated key took 6,265,139 (12 a song and key).
names=[f'S{i}' for i in range(1000)]; kept=[*names[500:512],*(f'K{i}' for i in range(238))]
m=RateMachine(b''.join(struct.pack('<I',(key_of(n)&~7)|1+i%4) for i,n in enumerate(kept)).ljust(4*O['RATE_SLOTS'],b'\0'))
m.found=[m.song(n) for n in names]; m.fav_songs=[m.song(n) for n in [*names[:12],*(f'F{i}' for i in range(238))]]
m.call(address=payload_syms['ratings_menu'],args=(0,m.event,0,0),gap=0); menu=m.top
g,c=m.handler(m.nodes[m.find('scroll_view',menu)]['children'][3],O['EVT_CLICK'])
cost=[0]; hook=m.u.hook_add(UC_HOOK_CODE,lambda *a: cost.__setitem__(0,cost[0]+1),begin=BASE,end=SCRATCH-1)
assert m.call(address=g,args=(c,m.event,0,0),gap=0,count=50_000_000)==0; m.u.hook_del(hook); m.page=m.top
assert m.texts()[:3]==['All Rated','S0','♥♥♥♥♥ · Artist'] and len(m.texts())==1+2*24,m.texts()
assert cost[0]<1_000_000,cost
cost_line('ratings list 1000 songs 500 rated',cost[0]); passed()

# Long Songs: over LONG_SONG_S, longest first, whatever Scan Song Durations is. Each file is statted on a worker and
# one whose signature the cache lacks probed once by TagLib (a CUE track with both ends among them: the file's length
# serves its other tracks), kept by path key in the shared duration cache; 0 for an unreadable file.
cached=duration_cache(('/p/E',1200))
m=RateMachine(); m.files[DUR_CACHE]=cached
m.found=[m.song(n) for n in 'ABCDE']; m.word(m.found[2]+O['REC_CUE_END'],900)
m.lengths={'/p/A':700,'/p/B':300}
m.top=m.node('window','localmusic_page'); view=m.node('scroll_view','scroll_view_localmusic',[m.node('list_item') for _ in range(11)])
m.nodes[m.top]['children']=[view]; m.call(address=HOOKS['localmusic_page_init'][0],args=(m.top,5,0,0),gap=0)
f,ctx=m.handler(m.nodes[m.nodes[view]['children'][14]]['children'][0],O['EVT_CLICK'])
assert m.call(address=f,args=(ctx,m.event,0,0),gap=0)==0; m.page=m.top
assert m.nodes[m.page]['name']=='longsongs_page' and m.texts()==['Measuring songs…','Cancel'] and len(m.threads)==1
worker,arg=m.threads[0]; assert m.call(address=worker,args=(arg,0,0,0),gap=0)==0 and sorted(m.probed)==['/p/A','/p/B','/p/C','/p/D']
m.advance(250)
want=['Long Songs','E','Artist · 20:00','C','Artist · 15:00','A','Artist · 11:40']
assert m.texts()==want,m.texts()
saved=duration_pairs(m.files[DUR_CACHE],['/p/'+n for n in 'ABCDE']); assert saved=={'/p/A':700,'/p/B':300,'/p/C':0,'/p/D':0,'/p/E':1200}
r=m.nodes[m.find('scroll_view')]['children'][2]; g,c=m.handler(r,O['EVT_CLICK'])
assert m.call(address=g,args=(c,m.event,0,0),gap=0)==0 and m.queued==['E','C','A']; passed()
# Again: a whole pass covered this library, so no worker: the list at once. Cancel keeps what was measured.
m.close(); m.probed=[]; m.threads=[]; m.call(address=f,args=(ctx,m.event,0,0),gap=0); m.page=m.top
assert not m.threads and not m.probed and m.texts()==want; m.close(); passed()
m=RateMachine(); m.found=[m.song(n) for n in 'AB']; m.lengths={'/p/A':700,'/p/B':900}
m.top=m.node('window','localmusic_page'); view=m.node('scroll_view','scroll_view_localmusic',[m.node('list_item') for _ in range(11)])
m.nodes[m.top]['children']=[view]; m.call(address=HOOKS['localmusic_page_init'][0],args=(m.top,5,0,0),gap=0)
f,ctx=m.handler(m.nodes[m.nodes[view]['children'][14]]['children'][0],O['EVT_CLICK']); m.call(address=f,args=(ctx,m.event,0,0),gap=0); m.page=m.top
cancel=m.nodes[m.find('scroll_view')]['children'][0]; g,c=m.handler(cancel,O['EVT_CLICK']); m.call(address=g,args=(c,m.event,0,0),gap=0)
worker,arg=m.threads[0]; m.call(address=worker,args=(arg,0,0,0),gap=0); assert m.probed==[]  # cancelled before the first
m.advance(250); assert m.texts()==['Long Songs','No songs over 10 minutes'] and m.joins==[77]; passed()
# Two CUE tracks to the end of one file probe it once and keep one cache entry.
m=RateMachine(); m.found=[m.song('A'),m.song('A')]; m.lengths={'/p/A':1300}; m.word(m.found[1]+O['REC_CUE_START'],600)
m.top=m.node('window','localmusic_page'); view=m.node('scroll_view','scroll_view_localmusic',[m.node('list_item') for _ in range(11)])
m.nodes[m.top]['children']=[view]; m.call(address=HOOKS['localmusic_page_init'][0],args=(m.top,5,0,0),gap=0)
f,ctx=m.handler(m.nodes[m.nodes[view]['children'][14]]['children'][0],O['EVT_CLICK']); m.call(address=f,args=(ctx,m.event,0,0),gap=0); m.page=m.top
worker,arg=m.threads[0]; m.call(address=worker,args=(arg,0,0,0),gap=0); m.advance(250)
assert duration_pairs(m.files[DUR_CACHE],['/p/A'])=={'/p/A':1300} and len(m.files[DUR_CACHE])==8+24 and m.probed==['/p/A']
assert m.texts()==['Long Songs','A','Artist · 21:40','A','Artist · 11:40']; passed()

# Upload Scrobbles: the second-last row, above Update Library, only with an account in the card's .scrobble.ini (a
# ListenBrainz token or all four Last.fm keys). Without Wi-Fi it only says so; otherwise scrobble.c's thread
# starts, a second press finds it running, and a timer reports the result once the thread ends.
m=ShuffleMachine(); m.config.update(USER='u',PASSWORD='p',API_KEY='k')  # no API_SECRET: no row
view=m.node('scroll_view','scroll_view_localmusic',[m.node('list_item') for _ in range(11)]); m.top=m.node('window','localmusic_page',[view])
assert m.call(address=HOOKS['localmusic_page_init'][0],args=(m.top,5,0,0),gap=0)==0 and len(m.nodes[view]['children'])==19
assert ('/mnt/mmc/.scrobble.ini','LASTFM','API_SECRET','') in m.config_reads
m.config['TOKEN']='tok'; m.nodes[view]['children']=[m.node('list_item') for _ in range(11)]
assert m.call(address=HOOKS['localmusic_page_init'][0],args=(m.top,5,0,0),gap=0)==0 and len(m.nodes[view]['children'])==20
button=m.nodes[m.nodes[view]['children'][-2]]['children'][0]; icon,label=m.nodes[button]['children']
assert m.nodes[icon]['image']=='local_scrobble' and m.nodes[label]['text']=='Upload Scrobbles' and not m.nodes[button].get('name')
library_geometry(m,m.nodes[view]['children'][-2])
f,ctx=m.handler(button,O['EVT_CLICK'])
assert m.call(address=f,args=(ctx,m.event,0,0),gap=0)==0 and m.toasts[-1][3]=='Connect to Wi-Fi first' and not m.threads
m.wifi=3; assert m.call(address=f,args=(ctx,m.event,0,0),gap=0)==0 and m.toasts[-1][3]=='Uploading scrobbles' and len(m.threads)==1
assert m.call(address=f,args=(ctx,m.event,0,0),gap=0)==0 and m.toasts[-1][3]=='Already uploading' and len(m.threads)==1
m.advance(2000); assert m.toasts[-1][3]=='Already uploading' and not m.joins  # still uploading
worker,arg=m.threads[0]; assert m.call(address=worker,args=(arg,0,0,0),gap=0)==0  # no log on the card
m.advance(600); assert m.toasts[-1][3]=='Nothing to upload' and m.joins==[77] and not m.timers; passed()
# [SCROBBLE] AUTO=1 (scrobble_auto): the oldest unsent listen waits 3 h, 4 min less per listen, never under 1 h.
auto=lambda n: m.call(address=payload_syms['scrobble_auto_ms'],args=(n,0,0,0),gap=0)
assert [auto(n)//60000 for n in (0,1,10,30,31,1000)]==[180,176,140,60,60,60]; passed()

import scenarios.folders_photos

# Local Music's last row opens the card's Photos folder (case aside) as albums: All Photos, then
# each subfolder holding a photo, by name; hidden files, other types and empty folders are left out.
R='/mnt/mmc/photos'
tree={'/mnt/mmc':[('Music',4),('photos',4)],R:[('b.jpg',8),('A.png',8),('._b.jpg',8),('notes.txt',8),('Trip',4),('Empty',4),('.hidden',4)],
      R+'/Trip':[('2.JPG',8),('1.jpg',0)],R+'/Empty':[('x.txt',8)],R+'/.hidden':[('h.jpg',8)]}
data={R+'/b.jpg':exif(6),R+'/A.png':b'\x89PNG',R+'/Trip/1.jpg':b'corrupt',R+'/Trip/2.JPG':exif(1)}
m=PhotosMachine(tree,data)
view=m.node('scroll_view','scroll_view_localmusic',[m.node('list_item') for _ in range(11)]); m.top=m.node('window','localmusic_page',[view])
assert m.call(address=HOOKS['localmusic_page_init'][0],args=(m.top,5,0,0),gap=0,count=5_000_000)==0
button=m.nodes[m.nodes[view]['children'][-4]]['children'][0]; icon,label,into=m.nodes[button]['children']
assert m.nodes[icon]['image']=='local_photos' and m.nodes[label]['text']=='Photos' and len(m.nodes[view]['children'])==20
f,ctx=m.handler(button,O['EVT_CLICK']); assert m.call(address=f,args=(ctx,m.event,0,0),gap=0,count=5_000_000)==0
page=m.top; assert m.nodes[page]['name']=='photos_page' and m.nodes[page]['style:normal:bg_color']==-0x1000000
albums,grid,viewer=m.nodes[page]['children']; assert not m.nodes[grid]['visible'] and not m.nodes[viewer]['visible']
def labels(w): return [m.nodes[x].get('text') for x in m.nodes if m.nodes[x]['type']=='hscroll_label' and m.get(x+O['W_PARENT']) in m.nodes and x in m.nodes[m.get(x+O['W_PARENT'])]['children'] and under(x,w)]
def under(x,w):
    while x and x!=w: x=m.get(x+O['W_PARENT']) if m.get(x+O['W_PARENT']) in m.nodes else 0
    return x==w
assert labels(albums)==['Photos','All Photos','Trip']; passed()
# All Photos: the folder's own, then Trip's, by name; four tiles of three whole rows' grid, each a
# s_listitem_black list_item in a bare vertical scroll view, and the worker for the uncached ones.
rows=m.find('scroll_view',albums); first=m.nodes[rows]['children'][0]
f,ctx=m.handler(first,O['EVT_CLICK']); m.call(address=f,args=(ctx,m.event,0,0),gap=0); m.advance(0)
assert not m.nodes[albums]['visible'] and m.nodes[grid]['visible'] and labels(grid)==['All Photos']
tiles_view=m.find('scroll_view',grid); tiles=m.nodes[tiles_view]['children']
assert m.nodes[tiles_view].get('yslidable')==1 and m.nodes[tiles_view].get('virtual_h')==O['PH_TILE_H']
assert [cf_geometry(m,t) for t in tiles]==[(O['PH_GRID_X']+i*O['PH_TILE_W'],0,O['PH_TILE_W'],O['PH_TILE_H']) for i in range(4)]
assert all(m.nodes[t]['style']=='s_listitem_black' for t in tiles) and len(m.threads)==1
paths=[R+'/A.png',R+'/b.jpg',R+'/Trip/1.jpg',R+'/Trip/2.JPG']; keys=[fnv(p) for p in paths]
def cache(i,s): return f'/mnt/mmc/.photos/{keys[i]:08x}{s}'
# Grey until made; the worker makes each photo's screen copy (sides swapped for a turned photo),
# then its thumbnail from that copy, and marks the corrupt one bad.
def border(w): return m.call(address=HOOKS['widget_on_paint_border'][0],args=(w,m.canvas,0,0),gap=0,clear=False,count=50_000_000)
border(tiles[0]); assert m.bands[-1][:5]==((O['PH_TILE_W']-O['PH_THUMB_W'])//2,(O['PH_TILE_H']-O['PH_THUMB_H'])//2,O['PH_THUMB_W'],O['PH_THUMB_H'],O['PH_GREY'])
m.ff_pid=99  # ffmpeg runs and fails too: the corrupt photo's marker (a refused or killed one leaves none)
worker,arg=m.threads[0]; assert m.call(address=worker,args=(arg,0,0,0),gap=0,count=20_000_000)==0
SW,SH,TW,TH=O['PH_SHOT_W'],O['PH_SHOT_H'],O['PH_THUMB_W'],O['PH_THUMB_H']
assert m.thumbs==[(paths[0],cache(0,'.tmp'),SW,SH),(cache(0,'.jpg'),cache(0,'.tmp'),TW,TH),
                  (paths[1],cache(1,'.tmp'),SH,SW),(cache(1,'.jpg'),cache(1,'.tmp'),TH,TW),
                  (paths[2],cache(2,'.tmp'),SW,SH),
                  (paths[3],cache(3,'.tmp'),SW,SH),(cache(3,'.jpg'),cache(3,'.tmp'),TW,TH)],m.thumbs
assert m.forks==1 and m.bad=={cache(2,'.bad')} and cache(2,'.jpg') not in m.cache
m.advance(250); assert m.joins==[77]; passed()
# thumb reads the header first: a PNG over 1024 px, or a progressive JPEG over 1024 px, goes to ffmpeg alone, as
# stock would decode it whole in demo (#216); a smaller one, or a baseline JPEG of any size, stays with stock.
heads={R+'/a.png':(png_head(4000,4000),1),R+'/b.png':(png_head(1024,1024),0),R+'/c.jpg':(frame_jpeg(0xc2,3000,3000),1),
       R+'/d.jpg':(frame_jpeg(0xc2,1024,1024),0),R+'/e.jpg':(frame_jpeg(0xc0,4000,4000),0)}
thumb_m=PhotosMachine({},{p:d for p,(d,_) in heads.items()})
for p,(_,ff) in heads.items():
    thumb_m.thumbs=[]; thumb_m.forks=0  # ffmpeg's fork refused, so thumb answers 0
    assert thumb_m.call(address=ps['thumb'],args=(thumb_m.string(p),thumb_m.string('/tmp/x.jpg'),160,160),gap=0,count=5_000_000)==1-ff,p
    assert (len(thumb_m.thumbs),thumb_m.forks)==(1-ff,ff),p
passed()
# The turned photo's thumbnail is drawn upright, centred in its tile; the bad one stays grey.
border(tiles[1]); assert m.draws[-1]==((0,0,54,72),((O['PH_TILE_W']-54)//2,(O['PH_TILE_H']-O['PH_THUMB_H'])//2,54,72))
border(tiles[2]); assert m.bands[-1][4]==O['PH_GREY']
# Centre on a tile: the viewer, a slide_menu one photo per child, a screen wide per step, drawing
# the photo fitted and centred; at rest its neighbours are decoded too.
f,ctx=m.handler(tiles[1],O['EVT_CLICK']); m.call(address=f,args=(ctx,m.event,0,0),gap=0); m.advance(0)
s=m.find('slide_menu',viewer); m.slide=s
assert m.nodes[viewer]['visible'] and not m.nodes[grid]['visible'] and len(m.nodes[s]['children'])==4
assert signed(m.get(s+O['SLIDE_SPACER']))+O['PH_SHOT_H']==375 and m.get(s+O['SLIDE_INDEX'])==1
m.draws=[]; m.loads=[]; paint(m)
assert m.draws==[((0,0,281,375),((375-217)//2,0,217,290))] and m.loads==['file://'+cache(1,'.jpg'),'file://'+cache(0,'.jpg')]
# Mid-slide back to the first photo: this one moves right and the first follows a screen behind it.
m.draws=[]; m.word(s+O['SLIDE_OFFSET'],375//4); paint(m)
(_,a),(_,b)=m.draws; assert len(m.draws)==2 and a[0]-(375-217)//2==b[0]+375 and 0<a[0]-(375-217)//2<375//2 and b[1:]==(4,375,281)
m.word(s+O['SLIDE_OFFSET'],0); passed()
# Centre shows "2 of 4" and the name; a bad photo says so whatever.
info=[x for x in m.nodes[viewer]['children'] if m.nodes[x]['type']=='hscroll_label'][0]
x,y,bw,bh=cf_geometry(m,info); inset=max(corner_inset(30+y),corner_inset(30+y+bh))
assert not m.nodes[info]['visible'] and inset<=x and x+bw<=375-inset  # the whole rounded band clears the glass
f,ctx=m.handler(m.nodes[s]['children'][1],O['EVT_CLICK']); m.call(address=f,args=(ctx,m.event,0,0),gap=0)
assert m.nodes[info]['visible'] and m.nodes[info]['text']=='2 of 4  b.jpg' and m.nodes[info]['style:normal:bg_color']==signed(0xb3000000)
m.call(address=f,args=(ctx,m.event,0,0),gap=0); assert not m.nodes[info]['visible']
m.word(s+O['SLIDE_INDEX'],2); f,ctx=m.handler(s,O['EVT_VALUE_CHANGED']); m.call(address=f,args=(ctx,m.event,0,0),gap=0)
assert m.nodes[info]['visible'] and m.nodes[info]['text']=="Can't open this photo"; passed()
# The wheel steps the viewer a screen at a time, as Coverflow's covers.
m.top=page; assert m.call()==11 and signed(m.get(m.get(s+O['SLIDE_ANIMATOR'])+O['ANIM_X_TO']))==-375; passed()
# Return: the grid with the photo last shown selected, then the albums, then Local Music.
m.page=page; assert m.key()==11 and m.nodes[grid]['visible'] and not m.nodes[viewer]['visible']
assert m.nodes[tiles_view]['_ringnav_index']==2 and m.nodes[tiles_view]['_ringnav_count']==4
assert m.key()==11 and m.nodes[albums]['visible'] and not m.nodes[grid]['visible']
assert m.key()==11 and [c[0] for c in m.calls].count('navigator_back')==1
m.close(); assert sorted(m.destroyed)==sorted(m.frames) and m.frames; passed()
# The grid's height: 240 px under the title under SET0. Back from the viewer the fifth row's photo (y 320 to 400)
# shows whole in that height.
photo_tree={'/mnt/mmc':[('photos',4)],R:[(f'{i:02}.jpg',8) for i in range(20)]}; photo_data={f'{R}/{i:02}.jpg':exif(1) for i in range(20)}
for t in ('0',):
    pm_=PhotosMachine(photo_tree,photo_data); page,tv,y,h=photo_grid(pm_)
    assert (y,h)==(48,240) and photo_back(pm_,page,tv)==172,(t,y,h)
passed()
# The theme's set: an album's grid pushes in, Return pushes the albums back; the viewer doesn't push, and a
# card with no albums opens on its grid unmoved.
photo_albums={'/mnt/mmc':[('photos',4)],R:[('Trip',4)],R+'/Trip':[('1.jpg',8)]}; photo_trip={R+'/Trip/1.jpg':exif(1)}
m=photos_at(photo_tree,photo_data); assert m.x_pushes()==[]; passed()
m=photos_at(photo_albums,photo_trip); albums,grid,_=m.nodes[m.page]['children']; assert m.x_pushes()==[]
f,ctx=m.handler(m.nodes[m.find('scroll_view',albums)]['children'][0],O['EVT_CLICK']); m.call(address=f,args=(ctx,m.event,0,0),gap=0); m.advance(0); assert m.x_pushes()==[(375,0)]
f,ctx=m.handler(m.nodes[m.find('scroll_view',grid)]['children'][0],O['EVT_CLICK']); m.call(address=f,args=(ctx,m.event,0,0),gap=0); m.advance(0); assert m.x_pushes()==[(375,0)]  # the viewer
assert m.key()==11 and m.x_pushes()==[(375,0)]  # back on its tiles
assert m.key()==11 and m.x_pushes()==[(375,0),(-375,0)] and m.nodes[albums]['visible'] and not m.nodes[grid]['visible']; m.advance(120); assert m.get(albums+O['W_X'])==0; passed()
# Failed key/state allocation releases the scanned paths too, so reopening Photos can recover.
for fail_size in (5, 20):
    m=PhotosMachine(tree,data); m.fail_size=fail_size
    m.call(address=payload_syms['photos_open'],args=(m.string(R),0,0,0),gap=0,count=5_000_000)
    m.page=m.top
    rows=m.find('scroll_view'); first=m.nodes[rows]['children'][0]
    f,ctx=m.handler(first,O['EVT_CLICK']); m.call(address=f,args=(ctx,m.event,0,0),gap=0)
    m.advance(0); assert m.freed==4 and not m.threads
    m.close(); assert m.freed==8
passed()

# Games (src/ui/media/games.c, iPod): the Library's Games row, always there, opens a chooser of Sudoku,
# Bricks, Solitaire and Snake. A game's keys never reach stock's filter or the media keys; Return goes game -> chooser ->
# Library. Bricks' frame timer and raw wheel run only while it plays: Play/Pause, the screen going
# off and leaving each stop them, and closing frees the state.
CONFIG['SHORTCUT']='6'; m=CardMachine({},{}); del CONFIG['SHORTCUT']
G_SCREEN,G_PICKING,G_PAUSED,G_CELL,G_CUR,G_VX=36,44,56,76,157,164
def games_open():
    view=m.node('scroll_view','scroll_view_localmusic',[m.node('list_item') for _ in range(11)]); m.top=m.node('window','localmusic_page',[view])
    assert m.call(address=HOOKS['localmusic_page_init'][0],args=(m.top,5,0,0),gap=0,count=5_000_000)==0
    button=m.nodes[m.nodes[view]['children'][-2]]['children'][0]; icon,label,into=m.nodes[button]['children']
    assert m.nodes[icon]['image']=='local_games' and m.nodes[label]['text']=='Games'
    library_geometry(m,m.nodes[view]['children'][-2])
    f,ctx=m.handler(button,O['EVT_CLICK']); assert m.call(address=f,args=(ctx,m.event,0,0),gap=0,count=5_000_000)==0
    m.page=m.top; assert m.nodes[m.page]['name']=='games_page' and m.nodes[m.page]['style:normal:bg_color']==-0x1000000
    return m.nodes[m.page]['children']
assert m.text(m.call(address=payload_syms['ipod_home_shortcut'],args=(0,0,0,0),gap=0))=='Games'
assert m.call(address=payload_syms['home_shortcut_open'],args=(0,m.event,0,0),gap=0,count=5_000_000)==0
m.page=m.top; assert m.nodes[m.page]['name']=='games_page'
m.close()
sheet,chooser=games_open(); G=m.get(payload_syms['g'])
assert labels(chooser)==['Games','Sudoku','Bricks','Solitaire','Snake'] and not m.nodes[sheet]['visible']
rows=m.nodes[m.find('scroll_view',chooser)]['children']
# The wheel carries over at both ends of the real chooser: a bump, then after a pause the other end.
w=m.find('scroll_view',chooser); m.paint(w,gap=0)
for _ in range(5):
    if m.selected(w)!=3: assert m.call(gap=1000)==11; m.paint(w,gap=0)
assert m.selected(w)==3
assert m.call(gap=100)==11 and m.selected(w)==3; m.paint(w,gap=0)
assert m.call(gap=O['EDGE_PAUSE_MS'])==11 and m.selected(w)==0; m.paint(w,gap=0)
assert m.call(PREV,gap=100)==11 and m.selected(w)==0; m.paint(w,gap=0)
assert m.call(PREV,gap=O['EDGE_PAUSE_MS'])==11 and m.selected(w)==3; m.paint(w,gap=0); passed()
def pick(i):
    f,ctx=m.handler(rows[i],O['EVT_CLICK']); m.call(address=f,args=(ctx,m.event,0,0),gap=0); m.advance(0)
def paint(): m.call(address=HOOKS['widget_on_paint_border'][0],args=(sheet,m.canvas,0,0),gap=0,clear=False,count=50_000_000)
stock=[]; tramp=int(manifest['patch_symbols']['stock_keyup_trampoline'],16)
for a in (tramp,payload_syms['media_key']): m.u.hook_add(UC_HOOK_CODE,lambda u,a,n,_: stock.append(a),begin=a,end=a)
def key(k): r=m.call(k,count=2_000_000); assert r==11 and not stock,(k,stock); return r
byte=lambda o: m.u.mem_read(G+o,1)[0]; word=lambda o: signed(m.get(G+o))
frames=lambda: [t for t in m.timers.values() if t[1]==payload_syms['frame']]
pick(0); assert m.nodes[sheet]['visible'] and not m.nodes[chooser]['visible'] and word(G_SCREEN)==1; paint()
key(O['KEY_NEXT']); assert byte(G_CUR)==1
key(O['KEY_PREV']); key(O['KEY_PREV']); assert byte(G_CUR)==80
key(O['KEY_FWD_BTN']); assert byte(G_CUR)==8
key(O['KEY_BACK_BTN']); assert byte(G_CUR)==80; passed()
# Centre on a blank cell picks its digit with the wheel, Centre writes it and saves; Return cancels; a
# clue takes no digit. Play/Pause then asks before a new game.
cells=lambda: bytes(m.u.mem_read(G+G_CELL,81))
blank=cells().index(0); clue=next(i for i,c in enumerate(cells()) if c&16)
m.byte(G+G_CUR,clue); key(O['KEY_CENTER']); assert not word(G_PICKING)
m.byte(G+G_CUR,blank); key(O['KEY_CENTER']); assert word(G_PICKING)
for _ in range(3): key(O['KEY_NEXT'])
paint(); key(O['KEY_CENTER']); assert cells()[blank]==3 and not word(G_PICKING)
m.advance(2000); saved=bytes(m.files['/mnt/data/ringnav-sudoku']); assert len(saved)==92 and saved[4:85]==cells()
key(O['KEY_CENTER']); key(O['KEY_NEXT']); key(O['KEY_RETURN']); assert cells()[blank]==3 and not word(G_PICKING) and word(G_SCREEN)==1
before=cells(); key(O['KEY_PLAY']); assert cells()==before and word(52); paint()
key(O['KEY_RETURN']); assert cells()==before and not word(52)
key(O['KEY_RETURN']); m.advance(0); assert word(G_SCREEN)==0 and m.nodes[chooser]['visible'] and not m.nodes[sheet]['visible']
assert m.key()==11; passed()
# Bricks: the frame timer and the raw wheel while it plays; the wheel's travel turns the paddle.
m.page=m.top; pick(1); assert word(G_SCREEN)==2 and len(frames())==1 and m.get(payload_syms['wheel_raw'])==1
m.word(payload_syms['wheel_travel'],-50&0xffffffff); m.advance(34); assert word(G_VX+16)==0 and m.get(payload_syms['wheel_travel'])==0
made=lambda *a: [c[0] for c in m.calls if c[0] in a]
assert made('reset_poweroptions_timer') and made('widget_invalidate_force')
# Idle, waiting to launch: no repaint and the screen's timeout runs; the ball in play repaints, still
# leaving the screen to time out; a key the game ignores paints nothing.
m.advance(500); assert not made('reset_poweroptions_timer','widget_invalidate_force')
key(O['KEY_CENTER']); m.advance(500); assert word(G_VX)==1 and made('widget_invalidate_force') and not made('reset_poweroptions_timer'); paint()
key(O['KEY_FWD_BTN']); assert not made('widget_invalidate_force')
key(O['KEY_PLAY']); assert word(G_PAUSED)==1 and not frames() and m.get(payload_syms['wheel_raw'])==0
x=word(G_VX+20),word(G_VX+24); m.advance(500); assert (word(G_VX+20),word(G_VX+24))==x; paint()
key(O['KEY_PLAY']); assert word(G_PAUSED)==0 and len(frames())==1 and m.get(payload_syms['wheel_raw'])==1
m.byte(syms['g_backlight_status'],0); m.advance(40); m.byte(syms['g_backlight_status'],1)
assert word(G_PAUSED)==1 and not frames() and m.get(payload_syms['wheel_raw'])==0
key(O['KEY_RETURN']); assert word(G_PAUSED)==2; key(O['KEY_NEXT']); paint(); key(O['KEY_CENTER']); m.advance(0)
assert word(G_SCREEN)==0 and not frames() and m.get(payload_syms['wheel_raw'])==0
assert m.key()==11; passed()  # Return in the chooser after Bricks goes back to the Library
# Solitaire (piles 0 stock, 1 waste, 2-5 foundations, 6-12 columns; a card suit*13+rank, 64 up): Centre on
# the stock draws and saves; the wheel walks the piles, Previous/Next jump between the rows; Centre picks a
# run up and drops it where it fits, turning the card under it; Centre twice sends a card home; Return
# drops the held run, then leaves.
G_SOL=220; sol=lambda: bytes(m.u.mem_read(G+G_SOL,336)); n=lambda p: byte(G_SOL+316+p); cur=lambda: byte(G_SOL+329)
def put(p,cards): m.u.mem_write(G+G_SOL+4+24*p,bytes(cards)); m.byte(G+G_SOL+316+p,len(cards))
m.page=m.top; pick(2); assert word(G_SCREEN)==3 and cur()==0 and [n(p) for p in range(13)]==[24,0,0,0,0,0,1,2,3,4,5,6,7]; paint()
key(O['KEY_CENTER']); m.advance(2000); assert (n(0),n(1))==(23,1) and bytes(m.files['/mnt/data/ringnav-solitaire'])==sol()
key(O['KEY_NEXT']); assert cur()==1; key(O['KEY_FWD_BTN']); assert cur()==7; key(O['KEY_BACK_BTN']); assert cur()==1
key(O['KEY_PREV']); key(O['KEY_PREV']); assert cur()==12; key(O['KEY_BACK_BTN']); assert cur()==5; passed()
put(6,[64|13+11]); put(7,[3,64|10]); m.byte(G+G_SOL+329,7)  # Q of hearts; a face-down 4 under the J of spades
key(O['KEY_CENTER']); assert word(G_PICKING) and word(48)==7; paint()
put(1,[]); key(O['KEY_FWD_BTN']); key(O['KEY_CENTER']); assert word(G_PICKING) and word(48)==7  # not onto the waste, empty: still held
key(O['KEY_FWD_BTN']); key(O['KEY_PREV']); key(O['KEY_CENTER']); assert not word(G_PICKING); m.advance(2000)
assert (n(6),n(7),byte(G_SOL+4+24*6+1),byte(G_SOL+4+24*7))==(2,1,64|10,64|3) and bytes(m.files['/mnt/data/ringnav-solitaire'])==sol()
put(1,[64|26]); m.byte(G+G_SOL+329,1); key(O['KEY_CENTER']); key(O['KEY_CENTER'])  # the Ace of diamonds, home
assert not word(G_PICKING) and n(1)==0 and n(2)==1 and byte(G_SOL+4+48)==64|26
m.byte(G+G_SOL+329,6); key(O['KEY_CENTER']); key(O['KEY_CENTER']); assert not word(G_PICKING) and n(6)==2  # nothing home: put back
key(O['KEY_CENTER']); key(O['KEY_RETURN']); assert not word(G_PICKING) and word(G_SCREEN)==3
before_sol=sol(); key(O['KEY_PLAY']); assert word(52); paint(); key(O['KEY_RETURN']); assert not word(52) and sol()==before_sol
key(O['KEY_RETURN']); m.advance(0); assert word(G_SCREEN)==0 and m.nodes[chooser]['visible']; passed()
# Snake (the body a ring of cells y*20+x, head last; dir 0 up 1 right 2 down 3 left): its frame timer steps it
# with side keys only; wheel ticks are consumed without changing the game. One turn waits for the next step. Play/Pause
# pauses, Return's menu quits; a wall ends it, a record saves Best and says so, Centre plays again.
G_SN=G_SOL+336+52+12; sn=lambda o: m.get(G+G_SN+o)&0xffff; body=lambda: [sn(2*((sn(800)+i)%400)) for i in range(sn(802))]
def skey(k): r=m.call(k,gap=0,count=2_000_000); assert r==11 and not stock,(k,stock)  # no time between keys
sdir=lambda: byte(G_SN+806); sstate=lambda: byte(G_SN+808)
m.page=m.top; pick(3); assert word(G_SCREEN)==4 and len(frames())==1 and m.get(payload_syms['wheel_raw'])==0
assert body()==[207,208,209] and sdir()==1 and sstate()==1; paint()
snake_before=bytes(m.u.mem_read(G+G_SN,820))
skey(O['KEY_NEXT']); skey(O['KEY_PREV']); assert bytes(m.u.mem_read(G+G_SN,820))==snake_before
skey(O['KEY_FWD_BTN']); skey(O['KEY_FWD_BTN']); assert sdir()==2
m.advance(170); assert body()[-1]==229 and sdir()==3 and made('widget_invalidate_force')  # the second turn, waiting
skey(O['KEY_BACK_BTN']); assert sdir()==3  # waits for the next step
skey(O['KEY_PLAY']); assert word(G_PAUSED)==1 and not frames(); was=body(); m.advance(500); assert body()==was; paint()
skey(O['KEY_NEXT']); assert sdir()==3  # no turning while paused
skey(O['KEY_PLAY']); assert word(G_PAUSED)==0 and len(frames())==1
m.word(G+G_SN+812,5); m.advance(170*12); assert sstate()==2 and not frames() and body()[-1]==388  # left, then down to the wall
best=bytes(m.files['/mnt/data/ringnav-snake']); assert len(best)==12 and best[:8]==b'SNK1'+struct.pack('<I',5)
paint(); skey(O['KEY_CENTER']); assert sstate()==1 and body()==[207,208,209] and len(frames())==1
skey(O['KEY_BACK_BTN']); assert sdir()==0  # side Previous turns left, without the wheel
m.advance(170); assert body()[-1]==189
skey(O['KEY_FWD_BTN']); assert sdir()==1  # side Next turns right
skey(O['KEY_PLAY']); skey(O['KEY_BACK_BTN']); skey(O['KEY_FWD_BTN']); assert sdir()==1
skey(O['KEY_PLAY'])
skey(O['KEY_RETURN']); assert word(G_PAUSED)==2 and word(60)==0
skey(O['KEY_NEXT']); assert word(60)==1  # the wheel picks in the menu
skey(O['KEY_PREV']); assert word(60)==0
skey(O['KEY_BACK_BTN']); assert word(60)==1
skey(O['KEY_FWD_BTN']); assert word(60)==0
skey(O['KEY_FWD_BTN']); paint(); skey(O['KEY_CENTER']); m.advance(0)
assert word(G_SCREEN)==0 and not frames(); passed()
# Closing frees the state, also mid-game; opening again starts clean and resumes the Sudoku.
m.close(); assert m.get(payload_syms['g'])==0 and not frames()
sheet,chooser=games_open(); G=m.get(payload_syms['g']); rows=m.nodes[m.find('scroll_view',chooser)]['children']
pick(0); assert cells()==before
key(O['KEY_RETURN']); m.advance(0); pick(2); assert sol()[:-4]==before_sol[:-4]  # and the cursor, kept on leaving
# Moves save once, SAVE_MS after the first unsaved one, not per move; leaving with nothing new writes nothing.
saves=[]; m.u.hook_add(UC_HOOK_CODE,lambda u,a,n,_: saves.append(a),begin=syms['rename@GLIBC_2.0'],end=syms['rename@GLIBC_2.0'])
m.byte(G+G_SOL+329,0)
for _ in range(10): m.call(O['KEY_CENTER'],gap=100,count=2_000_000)
assert not saves; m.advance(2000); assert len(saves)==1 and bytes(m.files['/mnt/data/ringnav-solitaire'])==sol()
key(O['KEY_RETURN']); m.advance(0); pick(0); key(O['KEY_RETURN']); m.advance(0); assert len(saves)==1; pick(2)
key(O['KEY_RETURN']); m.advance(0); pick(1); assert len(frames())==1
m.close(); assert m.get(payload_syms['g'])==0 and not frames() and m.get(payload_syms['wheel_raw'])==0; passed()

# The reentrant clock import resolves tzset's lazy GOT slot once (no shared buffer written), then
# calls localtime_r with the caller's buffer, preserving both arguments and the return address.
from build import run
clock_got=next(int(w[0],16) for line in run('readelf','-AW',B/'stock-demo').splitlines()
               if len(w:=line.split())>=6 and 'UND' in w and w[-1].split('@')[0]=='tzset')
class ClockImportMachine(Machine):
    def hook(self,u,address,size,unused):
        if self.handlers.get(address)=='tzset@GLIBC_2.0':
            self.word(clock_got,syms['tzset@GLIBC_2.0']+4+7724)  # loader's resolved tzset
        super().hook(u,address,size,unused)
m=ClockImportMachine(); del m.handlers[payload_syms['peq_lib_localtime_r']]
m.handlers[syms['tzset@GLIBC_2.0']+4]='localtime_r'
now=m.alloc(4); buf=m.alloc(44); m.word(now,m.wall[1])
assert m.call(address=payload_syms['peq_lib_localtime_r'],args=(now,buf,0,0),gap=0)==buf
assert m.get(buf+8)==18 and m.get(buf+4)==14
m.word(clock_got,0); m.clock=(7,30)
assert m.call(address=payload_syms['peq_lib_localtime_r'],args=(now,buf,0,0),gap=0)==buf
assert m.get(buf+8)==7 and m.get(buf+4)==30; passed()

# Every saved timezone index applies its TZ; stock's indices keep their city.
zones=TimezoneMachine()
assert TIMEZONES[22]==('GMT+8 Shanghai','Asia/Shanghai') and TIMEZONES[6][1]=='CST6' and TIMEZONES[27][1]=='Pacific/Marquesas'
for index, (_, name) in enumerate(TIMEZONES):
    zones.byte(syms['g_time_zone'],index)
    zones.call(address=HOOKS['select_timezone'][0],args=(0,0,0,0),gap=0)
    assert [zones.text(c[1]) for c in zones.calls if c[0]=='toolsSetTimeZone']==[name]
    assert len([c for c in zones.calls if c[0]=='tzset@GLIBC_2.0'])==1
passed()
# autotime_page's zone rows show the offset each zone has now and run west to east by it, ties in
# TIMEZONE_ORDER; each is built, ticked and named (image_choice) by its saved index, then the saved
# zone is set again. Here New York and Halifax are on daylight saving. A label too long for the row keeps its ellipsis rather than scrolling once.
assert [timezone_offset(TIMEZONES[i][0]) for i in TIMEZONE_ORDER]==sorted(timezone_offset(l) for l,_ in TIMEZONES)
zones=ZoneRowMachine(); zones.tz=None
zones.mock('image_create','hscroll_label_create','widget_use_style','widget_set_name','toolsSetTimeZone',
           'image_set_draw_type','image_base_set_image','set_hscroll_label_attribute','widget_set_tr_text','widget_on','tk_snprintf')
zone_now={i:timezone_offset(l)+60*(z in SUMMER) for i,(l,z) in enumerate(TIMEZONES)}
zone_rows=sorted(TIMEZONE_ORDER,key=lambda i:zone_now[i])
def zone_label(i):
    m=abs(zone_now[i]); return f"GMT{'-' if zone_now[i]<0 else '+'}{m//60}{f':{m%60:02d}' if m%60 else ''} {TIMEZONES[i][0].split(' ',1)[1]}"
saved=zone_rows[5]; zones.byte(syms['g_time_zone'],saved)
for row in range(1,len(TIMEZONES)+1):
    item=zones.node('list_item'); zones.calls=[]; zones.call(address=HOOKS['timezone_row'][0],args=(item,row,0,0),gap=0)
    if row==1:
        assert len([c for c in zones.calls if c[0]=='tzset@GLIBC_2.0'])==len(TIMEZONES)+1
        assert [zones.text(c[1]) for c in zones.calls if c[0]=='toolsSetTimeZone']==[z for _,z in TIMEZONES]+[TIMEZONES[saved][1]]
    index=zone_rows[row-1]; button,=zones.nodes[item]['children']; label,image=zones.nodes[button]['children']
    assert zones.nodes[button]['name']==str(index+1)  # the click handler's atoi, less one, is the saved index
    assert zones.nodes[label]['text']==zone_label(index) and zones.nodes[label]['hscroll_label_set_only_focus']==1
    assert zones.nodes[image]['name']==f'image_choice{index}' and zones.nodes[image]['image']==('select' if index==saved else 'unselect')
zone_labels=[zone_label(i) for i in zone_rows]
assert zone_labels.index('GMT-4 New York')<zone_labels.index("GMT-3:30 St. John's")<zone_labels.index('GMT-3 Halifax')<zone_labels.index('GMT-3 Buenos Aires')
assert 'GMT-5 Chicago' not in zone_labels and 'GMT-6 Chicago' in zone_labels
passed()
# Stock's caption, in the row-high item between row 0 and row 1, sits at y 20 of it, over row 1, under SET0. No caption (Automatic off): row 0 stays as it is.
def zone_caption(light,text=1):
    z=ZoneRowMachine()
    z.mock('image_create','hscroll_label_create','widget_use_style','widget_set_name','toolsSetTimeZone','image_set_draw_type','image_base_set_image','set_hscroll_label_attribute','widget_set_tr_text','widget_on','tk_snprintf')
    cap=z.node('hscroll_label','',text='Time Zone Selection') if text else z.node('button','0'); first=z.node('list_item'); capitem=z.node('list_item','',[cap]); item=z.node('list_item')
    sv=z.node('scroll_view','scroll_view',[first,capitem,item]); parents(z,sv); place(z,cap,0,20,375,20)
    z.call(address=HOOKS['timezone_row'][0],args=(item,1,0,0),gap=0); return z,cap
z,zc=zone_caption(0,0); assert wbox(z,zc)==(0,20,375,20)
z,zc=zone_caption(0); assert wbox(z,zc)==(0,20,375,20); passed()
def texts(w): return [t for t in labels(w) if t is not None]

# Download Cover & Lyrics' lyrics (onlinematch.c ringnav_lyric_search, at kugou_obtainlyric's entry): LRCLIB
# alone. keyinfo's title and artist are searched; the first result with synced lyrics goes to out with a BOM,
# less its opening credits. None found, the names without accents are searched, if that changes them; a busy
# reply is asked again, three requests in all. Found or not, it returns 1, so online_lyricthd skips NetEase,
# and Kugou's own search (past the entry's jump) never runs. demo's cJSON is stood in for by Python's json.
m=LyricSearchMachine()
found=json.dumps([{'syncedLyrics':None,'plainLyrics':'x'},{'syncedLyrics':'[00:00.00] Lyrics : A\n[00:12.00]Look at the stars'},
                  {'syncedLyrics':'[00:01.00]Second'}]).encode()
stars='﻿[00:12.00]Look at the stars'.encode()  # the first synced result, its credit cut
LRCLIB='https://lrclib.net/api/search?track_name=%s&artist_name=%s'
busy=b'{"message":"The server is busy, please retry in a moment","name":"ServerOverloaded","statusCode":503}'
def kugou(): return 'kugou' in [c[0] for c in m.calls]
assert m.search('Yellow','Coldplay',found)==1 and m.urls==[LRCLIB%('Yellow','Coldplay')] and m.written=={'/tmp/oslyric_7':stars}
assert m.search('Yellow','Coldplay',b'[]')==1 and len(m.urls)==1 and not m.written and not kugou()  # nothing to fold
# Hataałii: none under its own name, so its folded one, Hataalii; an instrumental counts as none.
plain=LRCLIB%('Rains%20Over%20Dzil','Hataalii')
assert m.search('Rains Over Dził','Hataałii',b'[]',found)==1 and m.urls[1:]==[plain] and m.written=={'/tmp/oslyric_7':stars}
assert m.urls[0]==LRCLIB%('Rains%20Over%20Dzi%C5%82','Hataa%C5%82ii')
for none in (b'[]',json.dumps([{'syncedLyrics':None,'instrumental':True}]).encode()):
    assert m.search('Rains Over Dził','Hataałii',none,none)==1 and len(m.urls)==2 and not m.written and not kugou()
# Busy: asked again, three requests at most, the fold only after an answer; offline: one request.
assert m.search('Yellow','Coldplay',busy,found)==1 and len(m.urls)==2 and m.written=={'/tmp/oslyric_7':stars}
assert m.search('Rains Over Dził','Hataałii',b'[]',busy,b'[]',found)==1 and m.urls[1::2]==[plain,plain] and m.written
assert m.search('Yellow','Coldplay',busy,busy,busy,found)==1 and len(m.urls)==3 and not m.written and not kugou()
assert m.search('Yellow','Coldplay',found,code=0)==1 and len(m.urls)==1 and not m.written and not kugou()
assert m.search('','Coldplay',found)==1 and not m.written and not m.urls; passed()  # no title: no request

# Its accept (onlinematch.c ringnav_lyric_save, at LYRIC_SAVE_CALL): stock's snprintf of cp -rf /tmp/oslyric_N
# "/mnt/mmc/.downpic/<name>" for system() becomes a copy beside the song, through .part, as Download Album Lyrics
# saves, the .downpic copy stock's loader would show first goes, and system() gets ":". The song is the queue's
# whose file name stock turns into name. Not in the queue, a CUE track's, or a card that can't be written there: the
# copy goes to stock's .downpic/<name> instead, never stock's command, whose name the shell would run (GHSA-qp92-mq7c-6r64).
from build import LYRIC_SAVE_CALL
assert m.text(0x7867f0)=='cp -rf %s "/mnt/mmc/.downpic/%s"' and m.get(LYRIC_SAVE_CALL)==jal(payload_syms['ringnav_lyric_save'])
m=lyric_save(); assert m.save('01 Yellow.lrc')==':' and m.files['/mnt/mmc/Coldplay/01 Yellow.lrc']==LRC
assert m.unlinked==['/mnt/mmc/.downpic/01 Yellow.lrc'] and '/mnt/mmc/.downpic/01 Yellow.lrc' not in m.files
assert not [p for p in m.files if p.endswith('.part')]; passed()
m=lyric_save(); assert m.save('02 Other.lrc')==':' and m.files['/mnt/mmc/.downpic/02 Other.lrc']==LRC and not m.unlinked; passed()  # not in the queue
m=lyric_save(); assert m.save('x$(touch p)`id`".lrc')==':' and m.files['/mnt/mmc/.downpic/x$(touch p)`id`".lrc']==LRC; passed()
m=lyric_save(); assert m.save('../../x.lrc')==':' and set(m.files)=={'/tmp/oslyric_7','/mnt/mmc/.downpic/01 Yellow.lrc'}; passed()  # a '/' leaves .downpic
m=lyric_save(REC_CUE_END=90); assert m.save('01 Yellow.lrc')==':' and '/mnt/mmc/Coldplay/01 Yellow.lrc' not in m.files
assert m.files['/mnt/mmc/.downpic/01 Yellow.lrc']==LRC; passed()
m=lyric_save(); m.fail_write=True; assert m.save('01 Yellow.lrc')==':' and m.files['/mnt/mmc/.downpic/01 Yellow.lrc']==b'[00:00.00]Kugou'; passed()  # can't write the card
# No lyrics chosen there (ringnav_lyric_drop, at LYRIC_DROP_CALL): stock's snprintf of rm -rf "/mnt/mmc/.downpic/<name>"
# for the same system() becomes an unlink of that copy, and system() gets ":" again, whatever the name holds.
from build import LYRIC_DROP_CALL
assert m.text(0x786814)=='rm -rf "/mnt/mmc/.downpic/%s"' and m.get(LYRIC_DROP_CALL)==jal(payload_syms['ringnav_lyric_drop'])
m=lyric_save(); assert lyric_drop(m,'01 Yellow.lrc')==':' and m.unlinked==['/mnt/mmc/.downpic/01 Yellow.lrc']; passed()
m=lyric_save(); assert lyric_drop(m,'x$(touch p)`id`".lrc')==':' and m.unlinked==['/mnt/mmc/.downpic/x$(touch p)`id`".lrc']; passed()
m=lyric_save(); assert lyric_drop(m,'../../x.lrc')==':' and lyric_drop(m,'y'*0x201)==':' and not m.unlinked  # a '/', or too long
assert lyric_drop(m,'y'*0x200)==':' and m.unlinked==['/mnt/mmc/.downpic/'+'y'*0x200]; passed()  # the longest that fits
# Now Playing's cover thread showing that pick (ringnav_cover_copy, at COVER_PICK_CALL): stock's snprintf of
# cp -f "/mnt/mmc/.downpic/<file name>.jpg" '/tmp/externpic.jpg' for system() becomes the copy, through .part.
from build import COVER_PICK_CALL
assert m.text(0x782974)=='cp -f "%s" \'%s\'' and m.get(COVER_PICK_CALL)==jal(payload_syms['ringnav_cover_copy'])
src='/mnt/mmc/.downpic/x$(touch p)`id`.flac.jpg'
m=LyricSaveMachine({src:LRC}); assert cover_copy(m,src)==':' and m.files=={src:LRC,'/tmp/externpic.jpg':LRC}; passed()
m=LyricSaveMachine({}); assert cover_copy(m,src)==':' and not m.files; passed()  # gone since stock's access()
# A folder's delete (folder_delete.c ringnav_folder_rm, at FOLDER_RM_CALL): remove_file's rm -rf "<folder>" puts the
# path in single quotes instead, so the shell expands nothing in it; test/fw runs the command through /bin/sh.
from build import FOLDER_RM_CALL
assert m.text(0x782ff8)=='rm -rf "%s"' and m.get(FOLDER_RM_CALL)==jal(payload_syms['ringnav_folder_rm'])
from build import LOCK_DARK_CALL
assert m.get(LOCK_DARK_CALL[0])==jal(payload_syms['lockscreen_dark']); passed()  # screen off: black under the next lock screen
cmd=m.alloc(0x61b); m.call(address=payload_syms['ringnav_folder_rm'],args=(cmd,0x61b,0x782ff8,m.string("/mnt/mmc/$NOT/Guns N' Roses")),gap=0)
assert m.text(cmd)=="rm -rf '/mnt/mmc/$NOT/Guns N'\\'' Roses'"; passed()

# The import's listing (stock importPlayList's toolsGetDirectoryM3u8 call, patched to playlist_m3u_dir): stock's
# whole folder, as its own Import Playlists row has it, unless the Tether link is importing: then only the files it
# named, so the user's own exports there aren't imported over playlists edited since.
from build import M3U_DIR_CALL
import scenarios.requests_update


# Resume: once a second the UI loop polls the playing track; one of Q2POD RESUMEMIN minutes (30) or
# longer keeps its place in a ring written whole to /mnt/data (a .tmp, renamed), every RESUME_SAVE_S
# of play, after a pause and on a track change, and jumps back there when it next starts playing near
# its beginning.
# A place near either end is forgotten; a short or CUE track, or a paused start, is left alone.
def playing(m,sec,total=3600,pos=None,n=1):  # n polls a second apart while it plays on from sec
    m.poll(sec,total,pos)
    for _ in range(n-1): m.poll(m.play[0]+1,total)
    return m
m=ResumeMachine().poll(0,100,pos=1,n=3)  # a short track: no file read or write
assert not m.opens; m=ResumeMachine()
playing(m,0,pos=0,n=70)
assert len(m.places())==1 and m.places()[0][1]==61 and m.renames==1 and not m.seeks; passed()
m.poll(80,n=3); assert m.places()[0][1]==80 and m.renames==2; passed()  # paused: saved once it stands still
m.poll(80,n=5); assert m.renames==2  # still paused: nothing more to write
playing(m,81,n=5); m.poll(0,pos=1,n=3)  # another track: A's last second is kept
assert m.places()[0][1]==85 and not m.seeks; passed()
m.poll(0,pos=0,n=3); assert not m.seeks  # back to A, paused at its start: waits for Play
playing(m,1,n=3); assert m.seeks==[85] and m.places()[0][1]==85; passed()
m=ResumeMachine(m.files); m.poll(0,pos=0,n=2); playing(m,2,n=1); assert m.seeks==[85]; passed()  # after a reboot
m=ResumeMachine(m.files); m.poll(0,pos=0,n=2); playing(m,O['RESUME_START_S'],n=1); assert not m.seeks; passed()  # already under way
m.poll(3590,n=3); m.poll(0,pos=1,n=2); assert not m.places(); passed()  # finished: forgotten
m=ResumeMachine(); cue=m.items(m.get(syms['mcl_pdeqplaylist']))[0]; m.word(cue+O['REC_CUE_START'],1200)
playing(m,0,pos=0,n=70); assert not m.places() and not m.renames; passed()
m=ResumeMachine()
for i in range(O['RESUME_SLOTS']+2):  # the last is saved by no later change
    m.word(m.items(m.get(syms['mcl_pdeqplaylist']))[0]+O['REC_PATH'],m.string(f'/p/long{i}')); m.poll(100+i,pos=0,n=3)
assert len(m.places())==O['RESUME_SLOTS']>=512 and m.places()[0][1]==100+O['RESUME_SLOTS'] and m.places()[-1][1]==101; passed()
old32=struct.pack('<II',fnv('/p/old'),700)+bytes(8*31)  # an earlier release's 32-slot file keeps its places
m=ResumeMachine({'/mnt/data/ringnav-resume':old32}); m.word(m.items(m.get(syms['mcl_pdeqplaylist']))[0]+O['REC_PATH'],m.string('/p/old'))
m.poll(0,pos=0,n=2); playing(m,1,n=3); assert m.seeks==[700]; passed()
# Q2POD RESUMEMIN (crossfade.c resume_min): the minutes a music track needs, 30 unless 0 (Off) or a
# five in 20-120; Off leaves music alone while Podcasts/Audiobooks still resume.
for config,total,kept in (({},1799,0),({},1800,1),({'RESUMEMIN':'20'},1199,0),({'RESUMEMIN':'20'},1200,1),
                          ({'RESUMEMIN':'0'},7200,0),({'RESUMEMIN':'125'},1800,1),({'RESUMEMIN':'25'},1500,1),
                          ({'RESUMEMIN':'22'},1799,0),({'RESUMEMIN':'x'},1800,1)):
    m=ResumeMachine(); m.config.update(config); playing(m,0,total,pos=0,n=70)
    assert len(m.places())==kept and ('/mnt/data/config.ini','Q2POD','RESUMEMIN','30') in m.config_reads,(config,total)
m=ResumeMachine(); m.config['RESUMEMIN']='0'; r=m.items(m.get(syms['mcl_pdeqplaylist']))[0]
m.word(r+O['REC_PATH'],m.string('/mnt/mmc/podcasts/Show/01.mp3')); playing(m,0,200,pos=0,n=70)
assert m.places()==[(fnv('/mnt/mmc/podcasts/Show/01.mp3'),61)]; passed()

m=ResumeMachine(); r=m.items(m.get(syms['mcl_pdeqplaylist']))[0]  # Podcasts/Audiobooks: any length, never counted
m.word(r+O['REC_PATH'],m.string('/mnt/mmc/audiobooks/Book/01.mp3')); playing(m,0,200,pos=0,n=110)
assert m.places()==[(fnv('/mnt/mmc/audiobooks/Book/01.mp3'),61)] and '/mnt/data/ringnav-plays' not in m.files
assert '/mnt/mmc/.scrobbler.log' not in m.files; passed()

# resume_held: a long track past RESUME_EDGE_S holds a place a restart would lose; ringnav_change asks then.
def held(m): return m.call(address=payload_syms['resume_held'],args=(0,0,0,0),gap=0)
m=ResumeMachine(); playing(m,0,pos=0,n=O['RESUME_EDGE_S']); assert not held(m)
playing(m,O['RESUME_EDGE_S'],n=2); assert held(m)
m=ResumeMachine(); playing(m,100,200,pos=0,n=3); assert not held(m); passed()  # short: nothing kept
m=ResumeMachine(); playing(m,0,pos=0,n=3); playing(m,3600-O['RESUME_EDGE_S']-1); assert held(m)
playing(m,3600-O['RESUME_EDGE_S']); assert not held(m); passed()  # the last seconds keep no place either

# A spoken CUE book: a chapter keeps its file's place (CUE start + seconds) and never jumps by itself;
# a chapter row's hold menu starts with Resume, which plays the list's songs from the chapter holding
# the place and seeks into it once that chapter starts. A chapter within RESUME_EDGE_S of the file's
# start keeps the book's place; the last chapter's end forgets it. A music CUE image gets neither.
def place(sec,path=book): return {'/mnt/data/ringnav-resume':struct.pack('<II',fnv(path),sec)+bytes(8*O['RESUME_SLOTS']-8)}
m=ResumeMachine(); chapter(m,m.items(m.get(syms['mcl_pdeqplaylist']))[0],600,1200)
playing(m,0,600,pos=0,n=70); assert m.places()==[(fnv(book),661)] and '/mnt/data/ringnav-plays' not in m.files
assert not held(m)  # a chapter's restart leaves the book's place alone: nothing to ask
m=ResumeMachine(m.files); chapter(m,m.items(m.get(syms['mcl_pdeqplaylist']))[0],600,1200)
m.poll(0,600,pos=0,n=2); playing(m,1,600,n=3); assert not m.seeks; passed()  # picking a chapter plays it
for start,end,sec,kept in ((0,600,10,[(fnv(book),700)]),(1200,0,590,[])):  # the book's first or last 30 s
    m=ResumeMachine(place(700)); chapter(m,m.items(m.get(syms['mcl_pdeqplaylist']))[0],start,end)
    playing(m,sec-5,600,pos=0,n=6); m.poll(0,pos=1,n=2); assert m.places()==kept; passed()
m=ResumeMachine(place(700)); rows=m.items(m.get(syms['p_deque_showlist']))
for r,(s0,s1) in zip(rows,((0,600),(600,1200),(1200,0))): chapter(m,r,s0,s1)
m.run(0); assert m.labels()[0]=='Resume' and m.opened[-1][2:]==(1,0xf001,2) and len(m.opened[-1][1])==20
q=m.items(m.get(syms['mcl_pdeqplaylist']))[0]; chapter(m,q,600,1200)  # the chapter at 600 starts
m.poll(0,600,pos=0,n=2); playing(m,1,600,n=2); assert m.seeks==[100]; passed()
m=ResumeMachine(place(700)); rows=m.items(m.get(syms['p_deque_showlist']))  # chapter 1 paused at 10 s,
for r,(s0,s1) in zip(rows,((0,600),(600,1200),(1200,0))): chapter(m,r,s0,s1)  # the queue switching late
q=m.items(m.get(syms['mcl_pdeqplaylist']))[0]; chapter(m,q,0,600); playing(m,0,600,pos=0,n=11); m.poll(10,600,n=3)
assert m.places()==[(fnv(book),700)]; m.run(0); m.poll(10,600,n=2); assert not m.seeks
chapter(m,q,600,1200); m.poll(0,600,n=2); playing(m,1,600,n=2); assert m.seeks==[100]; passed()
m=ResumeMachine(place(700)); q=m.items(m.get(syms['mcl_pdeqplaylist']))[0]; chapter(m,q,2400,3000)  # chapter 5
playing(m,0,600,pos=0,n=11); m.poll(10,600,n=3); assert m.places()==[(fnv(book),700)]  # paused at 10 s: kept
playing(m,11,600,n=30); m.poll(40,600,n=3); assert m.places()==[(fnv(book),2440)]; passed()  # past 30 s: moved
m=ResumeMachine(place(700)); rows=m.items(m.get(syms['p_deque_showlist']))  # the chapter never comes: no seek
for r,(s0,s1) in zip(rows,((0,600),(600,1200),(1200,0))): chapter(m,r,s0,s1)
q=m.items(m.get(syms['mcl_pdeqplaylist']))[0]; chapter(m,q,0,600); playing(m,40,600,pos=0,n=3)
m.run(0); m.poll(43,600,n=9); chapter(m,q,600,1200); m.poll(0,600,n=2); playing(m,1,600,n=2); assert not m.seeks; passed()
m=ResumeMachine(place(700)); rows=m.items(m.get(syms['p_deque_showlist']))  # Resume onto the chapter playing
for r,(s0,s1) in zip(rows,((0,600),(600,1200),(1200,0))): chapter(m,r,s0,s1)
q=m.items(m.get(syms['mcl_pdeqplaylist']))[0]; chapter(m,q,600,1200); playing(m,40,600,pos=0,n=3)
m.run(0); m.poll(43,600); assert not m.seeks  # still the old position
m.poll(0,600); playing(m,1,600,n=1); assert m.seeks==[100]; passed()
m=ResumeMachine(place(700,'/p/album.flac'))
for r,(s0,s1) in zip(m.items(m.get(syms['p_deque_showlist'])),((0,600),(600,0))): chapter(m,r,s0,s1,'/p/album.flac')
m.run(0); assert 'Resume' not in m.labels()
m=ResumeMachine(); r=m.items(m.get(syms['mcl_pdeqplaylist']))[0]; chapter(m,r,600,1200,'/p/album.flac')
playing(m,0,600,pos=0,n=70); assert not m.places(); passed()

# Play counts: a track over LISTEN_MIN_S counts once half of it, or LISTEN_MAX_S, has been heard,
# seeks aside; a repeat counts again. Counts are written whole to /mnt/data, most recent first, the
# least recently played of the lowest counts replaced when full.
m=ResumeMachine(); playing(m,0,200,pos=0,n=101); assert not counts(m)
playing(m,100,200,n=50); assert counts(m)==[(fnv('/p/A'),1)]; passed()
m.poll(0,200); playing(m,1,200,n=101); assert counts(m)==[(fnv('/p/A'),2)]; passed()  # repeat-one
playing(m,0,200,pos=1,n=5); m.poll(150,200); playing(m,151,200,n=40); assert len(counts(m))==1; passed()  # seeked past half
playing(m,0,20,pos=2,n=25); assert len(counts(m))==1; passed()  # too short
playing(m,0,3600,pos=1,n=242); assert counts(m)[0]==(fnv('/p/B'),1); passed()  # 4 minutes of a long track
log=m.files['/mnt/mmc/.scrobbler.log'].decode().split('\n')  # the same listens, scrobbled
assert log[:3]==['#AUDIOSCROBBLER/1.1','#TZ/UTC','#CLIENT/Q2 Pod'] and log[-1]=='' and len(log)==7
assert log[3]==f'Artist\tAlbum\tA\t\t200\tL\t{1700000000-100}\t' and log[4]==log[3] and log[5].startswith('Artist\tAlbum\tB\t\t3600\tL\t'); passed()
m=ResumeMachine(); m.epoch=2**32-1000; playing(m,0,200,pos=0,n=101); playing(m,100,200,n=50)  # 2106: time() wrapped
assert m.files['/mnt/mmc/.scrobbler.log'].decode().split('\n')[3].endswith(f'\tL\t{2**32-1000-100}\t'); passed()
m=ResumeMachine(); r=m.items(m.get(syms['mcl_pdeqplaylist']))[0]
m.word(r+O['REC_ARTIST'],m.string('')); m.word(r+O['REC_TITLE'],m.string('Tab\tbed')); m.word(r+O['REC_TRACK'],7)
playing(m,0,200,pos=0,n=110); assert counts(m) and '/mnt/mmc/.scrobbler.log' not in m.files  # no artist: counted only
m.word(r+O['REC_ARTIST'],m.string('X')); m.poll(0,200); playing(m,1,200,n=110)  # the tag's title, not the file name
assert m.files['/mnt/mmc/.scrobbler.log'].decode().split('\n')[3].startswith('X\tAlbum\tTab bed\t7\t200\t'); passed()
m.word(r+O['REC_TITLE'],m.string('')); m.word(r+O['REC_NAME'],m.string('Song.flac')); m.word(r+O['REC_PATH'],m.string('/p/Song.flac'))
m.poll(0,200); playing(m,1,200,n=110)  # untitled: the file name without its extension
assert m.files['/mnt/mmc/.scrobbler.log'].decode().split('\n')[4].startswith('X\tAlbum\tSong\t7\t200\t'); passed()
# ALBUM_ARTIST=1 (issue #15): the parsed album artist, as a folder queue's record has none; else the record's
m.config['ALBUM_ARTIST']='1'; id3=syms['g_play_id3_info']; m.u.mem_write(id3,b'/p/Song.flac\0')
m.u.mem_write(id3+O['ID3_ARTIST'],b'X\0'); m.u.mem_write(id3+O['ID3_ALBUM']+O['MUSIC_INFO_ALBUM_ARTIST'],b'AA\0')
m.poll(0,200); playing(m,1,200,n=110); assert m.files['/mnt/mmc/.scrobbler.log'].decode().split('\n')[5].startswith('AA\t'); passed()
m.u.mem_write(id3+O['ID3_ALBUM']+O['MUSIC_INFO_ALBUM_ARTIST'],b'\0'); m.word(r+O['REC_ALBUM_ARTIST'],m.string('RA'))
m.poll(0,200); playing(m,1,200,n=110); assert m.files['/mnt/mmc/.scrobbler.log'].decode().split('\n')[6].startswith('RA\t'); passed()
del m.config['ALBUM_ARTIST']
# Issue #240: a Folder play's record has no title: the player's parsed one, not the file name; a CUE's is the chapter's.
m.u.mem_write(id3+O['ID3_ARTIST'],b'X\0'); m.u.mem_write(id3+O['ID3_ALBUM'],b'Album\0'); m.u.mem_write(id3+O['ID3_TITLE'],b'Parsed\0')
m.poll(0,200); playing(m,1,200,n=110); assert m.files['/mnt/mmc/.scrobbler.log'].decode().split('\n')[-2].startswith('X\tAlbum\tParsed\t7\t200\t'); passed()
m.word(r+O['REC_TITLE'],m.string('Song')); m.poll(0,200); playing(m,1,200,n=110)  # a row that took its file name as title (ringnav_localclass)
assert m.files['/mnt/mmc/.scrobbler.log'].decode().split('\n')[-2].startswith('X\tAlbum\tParsed\t7\t200\t'); passed()
for parsed in (b'\0',b'(null)\0'):  # parsed but untitled: back to the file's
    m.u.mem_write(id3+O['ID3_TITLE'],parsed); m.poll(0,200); playing(m,1,200,n=110)
    assert m.files['/mnt/mmc/.scrobbler.log'].decode().split('\n')[-2].startswith('X\tAlbum\tSong\t7\t200\t'),parsed; passed()
# PERCENT=25: a quarter of the song scrobbles, while the play count still waits for half; 100 needs
# all but the last 2 s; out of range keeps half or LISTEN_MAX_S.
m=ResumeMachine(); m.config['PERCENT']='25'; playing(m,0,200,pos=0,n=45); assert logged(m)==-3
playing(m,45,200,n=15); assert logged(m)==1 and not counts(m)
playing(m,60,200,n=50); assert logged(m)==1 and counts(m); passed()
m=ResumeMachine(); m.config['PERCENT']='100'; playing(m,0,200,pos=0,n=190); assert logged(m)==-3
playing(m,190,200,n=10); assert logged(m)==1; passed()
m=ResumeMachine(); m.config['PERCENT']='0'; playing(m,0,200,pos=0,n=90); assert logged(m)==-3
playing(m,90,200,n=20); assert logged(m)==1; passed()
m=ResumeMachine(); m.epoch=86400; playing(m,0,200,pos=0,n=110)  # clock never set: counted only
assert counts(m) and '/mnt/mmc/.scrobbler.log' not in m.files; passed()
# A full table replaces the furthest back of the lowest counts, but never one of the PLAYS_FRESH counted last:
# the one song played once there (slot 5) stays and the last slot goes; one at PLAYS_FRESH goes itself.
for at,gone in ((5,O['PLAYS_SLOTS']-1),(O['PLAYS_FRESH'],O['PLAYS_FRESH'])):
    full=[(i+1,1 if i==at else 2) for i in range(O['PLAYS_SLOTS'])]
    m=ResumeMachine({'/mnt/data/ringnav-plays':b''.join(struct.pack('<II',*e) for e in full)})
    playing(m,0,200,pos=0,n=110); assert counts(m)==[(fnv('/p/A'),1)]+full[:gone]+full[gone+1:],at; passed()

# Both lock UIs use stock's persistent flag/mode, and the existing key gates enforce each choice.
LOCK_NAMES=['Off','Everything','Buttons only','Volume only']
m=QueueMachine(); view=m.node('scroll_view','scroll_view_keylock')
m.byte(syms['g_keylock_flag'],1); m.byte(syms['g_keylock_mode'],2)  # stock's buttons-only is kept
m.top=m.node('window','keylock_page',[view])
assert m.call(address=HOOKS['keylock_rows'][0],args=(m.top,0,0,0),gap=0)==0
rows=m.nodes[view]['children']; buttons=[m.nodes[r]['children'][0] for r in rows]
labels=[next(c for c in m.nodes[b]['children'] if m.nodes[c]['type']=='hscroll_label') for b in buttons]; icons=[m.nodes[b]['children'][0] for b in buttons]
assert [m.nodes[l]['text'] for l in labels]==LOCK_NAMES
assert [m.nodes[i]['image'] for i in icons]==['unselect','unselect','select','unselect']
assert not [c for c in m.calls if c[0]=='write_int_config']
for choice in (1,2,3,0):
    f,ctx=m.handler(buttons[choice],O['EVT_CLICK']); m.call(address=f,args=(ctx,m.event,0,0),gap=0)
    assert [m.nodes[i]['image'] for i in icons]==['select' if j==choice else 'unselect' for j in range(4)]
    assert [c[1:2]+(m.text(c[2]),m.text(c[3])) for c in m.calls if c[0]=='write_int_config']==[
        (4-choice if choice else 3,'SYSSET','LOCKMODE'),(int(choice!=0),'SYSSET','LOCKFLAG')]
passed()
for old_mode in (0,4):
    m.byte(syms['g_keylock_flag'],1); m.byte(syms['g_keylock_mode'],old_mode)
    m.call(address=HOOKS['keylock_rows'][0],args=(m.top,0,0,0),gap=0)
    assert m.u.mem_read(syms['g_keylock_mode'],1)==b'\x03'
    assert [(c[1],m.text(c[2]),m.text(c[3])) for c in m.calls if c[0]=='write_int_config']==[(3,'SYSSET','LOCKMODE')]
m.byte(syms['g_keylock_flag'],0)
img=m.node('image','img_lock'); label=m.node('label','label_lock')
m.top=m.node('window','statusbar_dialog',[img,label])
m.handlers[int(manifest['patch_symbols']['stock_quicksettings_trampoline'],16)]='stock_quicksettings'
for choice in (1,2,3,0):
    assert m.call(address=HOOKS['quick_lock'][0],args=(m.top,m.event,0,0),gap=0)==0
    assert m.nodes[label]['text']==LOCK_NAMES[choice]
    assert m.nodes[img]['image']==('drop_keylockopen' if choice else 'drop_keylock')
    # Reopening quick settings keeps the saved choice and paints its label immediately.
    m.call(address=HOOKS['dialog_statusbar_dialog_init'][0],args=(m.top,0,0,0),gap=0)
    assert m.nodes[label]['text']==LOCK_NAMES[choice]
    for light in (0,1):
        for key in (O['KEY_PREV'],O['KEY_NEXT'],O['KEY_PLAY'],O['KEY_BACK_BTN'],O['KEY_FWD_BTN']):
            gate=Machine(); gate.byte(syms['g_backlight_status'],light)
            gate.byte(syms['g_keylock_flag'],choice!=0); gate.byte(syms['g_keylock_mode'],4-choice if choice else 3)
            wheel=key in (O['KEY_PREV'],O['KEY_NEXT'])
            blocked=not light and (choice==1 or choice==2 and not wheel or choice==3 and wheel)
            for address in (HOOKS['on_wm_keydown_before_fun'][0],HOOKS['on_wm_keyup_before_fun'][0]):
                assert (gate.call(key,address=address)==11)==blocked,(choice,light,key,address)
passed()

# Quick settings (#70): a tap passes unchanged; a stationary hold opens settings (Playback: the EQ page) without a click.
for radio,page in (('wifiswitch','systemset/wifi_page'),('btswitch','systemset/bluetooth_page'),('playset','playset/equalizer_page')):
    def quick_page():
        m=QueueMachine(); m.mock('dialog_quit','widget_dispatch_event_to_target_recursive')
        m.handlers[int(manifest['patch_symbols']['stock_quicksettings_trampoline'],16)]='stock_quicksettings'
        icon=m.node('image','img_'+radio)
        win=m.node('dialog','statusbar_dialog',[icon,m.node('image','img_lock'),m.node('label','label_lock')])
        m.top=win
        m.call(address=HOOKS['dialog_statusbar_dialog_init'][0],args=(win,0,0,0),gap=0)
        def down():
            m.pressed=1
            m.word(m.event+O['EVENT_X'],30); m.word(m.event+O['EVENT_Y'],40)
            f,ctx=m.handler(icon,O['EVT_POINTER_DOWN'])
            m.call(key=30,address=f,args=(ctx,m.event,0,0),event_type=O['EVT_POINTER_DOWN'],gap=0)
        def dispatch(kind,x=30):
            m.word(m.event+O['EVENT_X'],x); m.word(m.event+O['EVENT_Y'],40)
            return m.call(key=x,address=HOOKS['widget_dispatch'][0],args=(icon,m.event,0,0),event_type=kind,gap=0)
        return m,icon,win,down,dispatch
    m,icon,win,down,dispatch=quick_page(); down()
    m.advance(O['RATE_HOLD_MS']-1); assert not m.opened
    dispatch(O['EVT_POINTER_UP_BEFORE']); assert not m.timers
    assert dispatch(O['EVT_CLICK'])==0 and any(c[0]=='stock_dispatch' for c in m.calls)
    m.advance(O['RATE_HOLD_MS']); assert not m.opened; passed()
    m,icon,win,down,dispatch=quick_page(); down(); m.advance(O['RATE_HOLD_MS'])
    assert m.opened==[(page,None)] and [c[1:3] for c in m.calls if c[0]=='dialog_quit']==[(win,0)]
    assert any(c[0]=='widget_dispatch_event_to_target_recursive' for c in m.calls)
    assert dispatch(O['EVT_CLICK'])==11 and not any(c[0]=='stock_dispatch' for c in m.calls)
    # A later touch can tap the same icon normally.
    m.top=win; down(); dispatch(O['EVT_POINTER_UP_BEFORE']); assert dispatch(O['EVT_CLICK'])==0; passed()
    if radio=='playset':  # pulled down over the EQ page, the top window: the hold only closes the panel, no second EQ page
        m,icon,win,down,dispatch=quick_page(); m.nodes[m.wm]=dict(type='window_manager',name='',children=[m.node('window','equalizer_page'),win],visible=1)
        down(); m.advance(O['RATE_HOLD_MS'])
        assert not m.opened and [c[1:3] for c in m.calls if c[0]=='dialog_quit']==[(win,0)]; passed()
    for kind in (O['EVT_POINTER_MOVE_BEFORE'],O['EVT_POINTER_ABORT'],O['EVT_KEY_DOWN_BEFORE']):
        m,icon,win,down,dispatch=quick_page(); down(); dispatch(kind,x=50)
        m.advance(O['RATE_HOLD_MS']); assert not m.opened, (kind,m.opened)
    for kind in (O['EVT_DESTROY'],O['EVT_WINDOW_CLOSE'],O['EVT_WINDOW_BACKGROUND']):
        m,icon,win,down,dispatch=quick_page(); down(); f,ctx=m.handler(win,kind)
        m.call(address=f,args=(ctx,m.event,0,0),event_type=kind,gap=0)
        m.advance(O['RATE_HOLD_MS']); assert not m.opened
    m,icon,win,down,dispatch=quick_page(); down(); m.top=m.node('window','other')
    m.advance(O['RATE_HOLD_MS']); assert not m.opened
    m,icon,win,down,dispatch=quick_page(); m.timer_fail=True; down()
    assert dispatch(O['EVT_CLICK'])==0 and not m.opened; passed()

# Settings rows (docs/internals.md#charge-limit, #album-artists): Power management gains
# Charge limit, Audio settings gains Artists, after the stock rows in the same widgets
# and styles; Centre or tap toggles and saves each. Artists is stock's own PLAYSET ARTISTTYPE.
m,rows,texts,icons,click=settings_page('power','scroll_view_powermanager')
assert all(switch_image(m,rows[i])=='switch_off' for i in (1,3,4))  # 2, USB DAC Charging, is a value
assert len(rows)==7 and icons==['system_powermanager','usb_chargeswitch','usb_chargeswitch','wifiset_wifi','system_carmode','system_powermanager','system_powermanager'] and all(m.nodes[r]['style']=='s_listitem_black' for r in rows)
assert texts()==['Standby Limit: Off','Charge Limit (80%)','USB DAC Charging: Off','Smart Wi-Fi','system_carmode','Battery History','Boot to: Q2 Pod']
assert click(1)==[(1,'Q2POD','CHARGELIMIT')] and texts()[1]==f"Charge Limit ({O['CHARGE_STOP']}%)"
assert click(1)==[(0,'Q2POD','CHARGELIMIT')] and texts()==['Standby Limit: Off','Charge Limit (80%)','USB DAC Charging: Off','Smart Wi-Fi','system_carmode','Battery History','Boot to: Q2 Pod']; passed()
# In-Vehicle Mode, System's stock row before (0x4d34c0): its byte, its key, and the state byte cleared.
m.byte(syms['g_carmode_state'],1)
assert click(4)==[(1,'SYSSET','CARMODE')] and m.u.mem_read(syms['g_carmode'],1)==b'\1' and m.u.mem_read(syms['g_carmode_state'],1)==b'\0' and switch_image(m,rows[4])=='switch_on'
assert click(4)==[(0,'SYSSET','CARMODE')] and m.u.mem_read(syms['g_carmode'],1)==b'\0' and switch_image(m,rows[4])=='switch_off'; passed()
# Standby limit (its alarm with the power poll's tests): each click steps to the next limit, then Off.
limits=[f"Standby Limit: {O[f'STANDBY_LIMIT_{i}']} h" for i in (1,2,3)]
for v,want in ((1,limits[0]),(2,limits[1]),(3,limits[2]),(0,'Standby Limit: Off')):
    assert click(0)==[(v,'Q2POD','STANDBYLIMIT')] and texts()[0]==want
passed()
# Volume guard (#46; its wheel engine in test/playback.py): off by default, the dark wheel as stock;
# the row saves VOLGUARD and sets wheel_guard, which the encoder thread reads.
m,rows,texts,icons,click=settings_page('display','scroll_view_display',stock_rows=3,sub=3)
assert texts()==['Wheel Sensitivity: 50%','Hold Return: Recent','Single Press Scrub','system_keytone','Click With Headphones','system_keylock','Wake: Single Press','Volume Guard']  # stock's two by key, for their translations
assert icons==['system_display','playset_folderjump','playset_covermode','system_keytone','system_keytone','system_keylock','system_keylock','system_keylock']
guard=lambda: m.get(payload_syms['wheel_guard'])
assert guard()==0 and click(7)==[(1,'Q2POD','VOLGUARD')] and texts()[7]=='Volume Guard' and guard()==1
assert click(7)==[(0,'Q2POD','VOLGUARD')] and texts()[7]=='Volume Guard' and guard()==0; passed()
# Fast Navigation (Display, Cover Flow's page, the sixth row from its end): off by default; the row saves BIGLIBRARY, and Cover
# Flow reads it at once (pod_value(POD_BIG_LIB): letters, years and half copies); a stored value other than 1 is off.
bm,brows,btexts,bicons,bclick=settings_page('display','scroll_view_display',stock_rows=3,sub=2)
assert btexts()[-6]=='Fast Navigation' and bicons[-6]=='playset_covermode',(btexts(),bicons)
big=lambda bm: bm.call(address=payload_syms['pod_value'],args=(POD['POD_BIG_LIB'],0,0,0),gap=0)
k=len(brows)-6
assert big(bm)==0 and bclick(k)==[(1,'Q2POD','BIGLIBRARY')] and btexts()[k]=='Fast Navigation' and big(bm)==1
assert bclick(k)==[(0,'Q2POD','BIGLIBRARY')] and btexts()[k]=='Fast Navigation' and big(bm)==0; passed()
for v,on in (('1',1),('2',0),('0',0)):
    bm,*_=settings_page('display','scroll_view_display',{'BIGLIBRARY':v},stock_rows=3,sub=2)
    assert big(bm)==on,v
passed()
# The independent duration switch is off, persists on/off, and cancels on off.
dm,drows,dtexts,dicons,dclick=settings_page('display','scroll_view_display',{'SCANDURATIONS':'0'},stock_rows=3,sub=2)
assert dtexts()[-5]=='Scan Song Durations'
assert dclick(len(drows)-5)==[(1,'Q2POD','SCANDURATIONS')]
assert dclick(len(drows)-5)==[(0,'Q2POD','SCANDURATIONS')]; passed()
# The browsing-position indicator is optional, off by default, and persists independently.
pm,prows,ptexts,picons,pclick=settings_page('display','scroll_view_display',stock_rows=3,sub=2)
assert ptexts()[-4]=='Position Bar'
position_on=lambda pm: pm.call(address=payload_syms['pod_value'],args=(POD['POD_CF_POSITION'],0,0,0),gap=0)
assert position_on(pm)==0 and pclick(len(prows)-4)==[(1,'Q2POD','CFPOSITION')] and position_on(pm)==1
assert pclick(len(prows)-4)==[(0,'Q2POD','CFPOSITION')] and position_on(pm)==0
for v,on in (('1',1),('2',0),('0',0)):
    pm,*_=settings_page('display','scroll_view_display',{'CFPOSITION':v},stock_rows=3,sub=2)
    assert position_on(pm)==on,v
passed()
# Hide Duplicate Albums and Hide Duplicate Songs (Cover Flow's third and second rows from its end; music_albums and
# coverflow_cover_tracks): off by default, each saves its key, read at once; a stored value other than 1 is off.
dup=lambda um,pod: um.call(address=payload_syms['pod_value'],args=(POD[pod],0,0,0),gap=0)
for k,row,key,pod in ((3,'Hide Duplicate Albums','CFDUPALBUMS','POD_CF_DUP_ALBUMS'),(2,'Hide Duplicate Songs','CFDUPSONGS','POD_CF_DUP_SONGS')):
    um,urows,utexts,uicons,uclick=settings_page('display','scroll_view_display',stock_rows=3,sub=2)
    assert utexts()[-k]==row and uicons[-k]=='playset_covermode',(utexts(),uicons)
    assert dup(um,pod)==0 and uclick(len(urows)-k)==[(1,'Q2POD',key)] and dup(um,pod)==1
    assert uclick(len(urows)-k)==[(0,'Q2POD',key)] and dup(um,pod)==0
    for v,on in (('1',1),('2',0),('0',0)):
        um,*_=settings_page('display','scroll_view_display',{key:v},stock_rows=3,sub=2)
        assert dup(um,pod)==on,(key,v)
passed()
# Log Failed Artwork (Cover Flow's last row; build_art names an album whose ffmpeg was stopped in q2-crash.log): off by
# default, saves CFARTLOG, read at once; a stored value other than 1 is off.
lm,lrows,ltexts,licons,lclick=settings_page('display','scroll_view_display',stock_rows=3,sub=2)
assert ltexts()[-1]=='Log Failed Artwork' and licons[-1]=='playset_covermode',(ltexts(),licons)
art_log=lambda lm: lm.call(address=payload_syms['pod_value'],args=(POD['POD_CF_ART_LOG'],0,0,0),gap=0)
assert art_log(lm)==0 and lclick(len(lrows)-1)==[(1,'Q2POD','CFARTLOG')] and art_log(lm)==1
assert lclick(len(lrows)-1)==[(0,'Q2POD','CFARTLOG')] and art_log(lm)==0
for v,on in (('1',1),('2',0),('0',0)):
    lm,*_=settings_page('display','scroll_view_display',{'CFARTLOG':v},stock_rows=3,sub=2)
    assert art_log(lm)==on,v
passed()
# Show Sample Rate (Appearance's row after the Shortcut, samplerate.c): a switch, off by default, saving SAMPLERATE,
# read at once; a stored value other than 1 is off.
sm,srows,stexts,sicons,sclick=settings_page('display','scroll_view_display',stock_rows=3,sub=1)
sr=stexts().index('Show Sample Rate'); assert stexts()[sr-1].startswith('Shortcut') and sicons[sr]=='system_display',(stexts(),sicons)
show_rate=lambda sm: sm.call(address=payload_syms['pod_value'],args=(POD['POD_SAMPLERATE'],0,0,0),gap=0)
assert show_rate(sm)==0 and sclick(sr)==[(1,'Q2POD','SAMPLERATE')] and show_rate(sm)==1
assert sclick(sr)==[(0,'Q2POD','SAMPLERATE')] and show_rate(sm)==0
for v,on in (('1',1),('2',0),('0',0)):
    sm,*_=settings_page('display','scroll_view_display',{'SAMPLERATE':v},stock_rows=3,sub=1)
    assert show_rate(sm)==on,v
passed()
# Buttons Lock opens stock's page, as its row on System did. Key Tone, System's stock row before
# (0x4cc49c): its byte and key; Click With Headphones shows while it is on, and saves IPOD KEYTONEHP.
assert click(5)==[] and m.opened[-1]==('systemset/keylock_page',None)
hp=rows[4]; assert m.nodes[hp]['visible']==0
for on in (1,0):
    assert click(3)==[(on,'SYSSET','KEYTONE')] and m.u.mem_read(syms['g_keytone_flag'],1)==bytes([on]) and m.nodes[hp]['visible']==on
assert click(4)==[(1,'IPOD','KEYTONEHP')]; passed()
# Wake (docs/internals.md#wake): screen off, a lone centre press and its release never reach the UI;
# a second press within WAKE_MS passes, press and release. Other keys, the screen on, or the
# setting off pass untouched, except one more centre press within WAKE_MS of the waking one (#45).
inp=HOOKS['window_manager_dispatch_input_event'][0]; m.handlers[inp+12]='stock_input'
def wake(kind,key=O['KEY_CENTER'],gap=0):
    m.calls=[]; assert m.call(key,address=inp,args=(m.wm,m.event,0,0),event_type=kind,gap=gap,clear=False)==0
    return any(c[0]=='stock_input' for c in m.calls)
DOWN,UP=O['EVT_KEY_DOWN'],O['EVT_KEY_UP']
m.byte(syms['g_backlight_status'],0)
assert wake(DOWN,gap=1000) and wake(UP)  # setting off: as stock
RET,LONG=O['KEY_RETURN'],O['EVT_KEY_LONG']
def back_dark(): return not any(wake(t,RET,gap=1000) for t in (DOWN,LONG,UP))  # Back does nothing dark (#28)
assert back_dark()
m.byte(O['BOOT_KEY_GUARD'],1); assert wake(DOWN,gap=1000) and m.u.mem_read(O['BOOT_KEY_GUARD'],1)==b'\0' and wake(UP)  # Single press wakes after Standby
# md-gpio-keys repeats DOWN at ~258 ms, then every 50 ms. AWTK generates LONG downstream
# of ringnav_input from the first DOWN it receives, never through wake_gate itself.
class WakeMachine(Machine):
    def __init__(self,double=False):
        super().__init__(); self.config['WAKEDOUBLE']=str(int(double)); self.held_at=None
        self.handlers[inp+12]='stock_input'; self.handlers[sleep_hook+12]='stock_sleep'
        self.mock('awake_screen','getFormatString','navigator_to_with_context')
        self.byte(syms['g_backlight_status'],0)
        self.call(address=sleep_hook,args=(0,0,0,0),gap=0)
    def key(self,kind,gap=0):
        self.calls=[]
        self.call(O['KEY_CENTER'],address=inp,args=(self.wm,self.event,0,0),event_type=kind,gap=gap,clear=False)
        passed=any(c[0]=='stock_input' for c in self.calls)
        if passed and kind==DOWN and self.held_at is None: self.held_at=self.now
        if kind==UP: self.held_at=None
        return passed
    def long(self):
        # Stock's default long timer is 1000 ms after an accepted down. Its callback bypasses inp.
        assert self.held_at is not None and self.now-self.held_at>=1000
        self.calls=[]
        self.call(O['KEY_CENTER'],address=syms['on_wm_keylong_fun'],event_type=LONG,gap=0,clear=False)
        assert any(c[0]=='awake_screen' for c in self.calls) and any(c[0]=='navigator_to_with_context' for c in self.calls)
for double in (False,True):
    for duration in (258,458,708):
        w=WakeMachine(double)
        if double: assert not w.key(DOWN,1000) and not w.key(UP,50)
        assert w.key(DOWN,100)
        assert w.key(DOWN,258), 'a waking hold must keep its first repeat'
        for _ in range(258,duration,50): assert w.key(DOWN,50)
        assert w.key(UP,10), 'a waking hold must keep the release that lights the screen'
    # A fresh Standby guard identifies an accepted down whose release never arrived.
    w=WakeMachine(double)
    if double: assert not w.key(DOWN,1000) and not w.key(UP,50)
    assert w.key(DOWN,100) and w.key(DOWN,258)
    w.byte(O['BOOT_KEY_GUARD'],1)
    assert w.key(DOWN,1000)==(not double) and w.key(UP,50)==(not double)
    assert w.u.mem_read(O['BOOT_KEY_GUARD'],1)==b'\0'
    # Standby may also lose a blocked press's release; consume its new guard once, not on repeats.
    w=WakeMachine(double)
    if not double:
        assert w.key(DOWN,100) and w.key(UP,50)
        w.byte(syms['g_backlight_status'],1)
    assert not w.key(DOWN,100)
    w.byte(syms['g_backlight_status'],0); w.byte(O['BOOT_KEY_GUARD'],1)
    assert w.key(DOWN,1000)==(not double)
    assert w.u.mem_read(O['BOOT_KEY_GUARD'],1)==b'\0'
    for gap in (258,50,750): assert w.key(DOWN,gap)==(not double)
    assert w.key(UP,10)==(not double)
    if double:
        assert not w.key(DOWN,100) and not w.key(UP,50)
        assert w.key(DOWN,100) and w.key(UP,50)
    # A blocked press stays blocked beyond WAKE_MS: holding adds no new wake gesture.
    for blind_second in (False,True):
        if not double and not blind_second: continue
        w=WakeMachine(double)
        if blind_second:
            if double: assert not w.key(DOWN,1000) and not w.key(UP,50)
            assert w.key(DOWN,100) and w.key(UP,50)
            w.byte(syms['g_backlight_status'],1)
        assert not w.key(DOWN,100) and not w.key(DOWN,258)
        for _ in range(25): assert not w.key(DOWN,50)
        assert w.held_at is None and not w.key(UP,10)
    # Accepted Single presses and eligible Double presses retain stock long-press power-off.
    w=WakeMachine(double)
    if double: assert not w.key(DOWN,1000) and not w.key(UP,50)
    assert w.key(DOWN,100) and w.key(DOWN,258)
    for _ in range(15): assert w.key(DOWN,50)
    w.long()
    assert w.key(UP,10)
passed()
def eaten():  # blind presses and their repeats stay dropped with the release
    m.byte(syms['g_backlight_status'],1)
    r=not wake(DOWN,gap=100) and not wake(UP,gap=50) and not wake(DOWN,gap=50) and not wake(DOWN,gap=258)
    r=r and not wake(DOWN,gap=750) and not wake(UP)
    m.byte(syms['g_backlight_status'],0); return r
assert eaten() and wake(DOWN,gap=O['WAKE_MS']) and wake(UP)  # a blind double press only wakes
m.byte(syms['g_backlight_status'],1); assert not wake(DOWN,gap=100) and not wake(UP,gap=50); m.byte(syms['g_backlight_status'],0)
assert wake(DOWN,gap=1000) and wake(UP)  # a new press does not inherit the dropped press's flag
assert click(6)==[(1,'Q2POD','WAKEDOUBLE')] and texts()[6]=='Wake: Double Press' and back_dark()
assert not wake(DOWN,gap=1000) and not wake(UP,gap=50)  # a pocket bump
assert wake(DOWN,gap=100) and wake(UP,gap=50) and eaten()  # the double press; a third only wakes
assert not wake(DOWN,gap=O['WAKE_MS']) and not wake(UP) and not wake(DOWN,gap=O['WAKE_MS']) and not wake(UP)  # too slow
assert wake(DOWN,O['KEY_PLAY'],gap=1000) and wake(UP,O['KEY_PLAY']) and wake(UP,O['KEY_NEXT'])  # media and wheel work dark
m.byte(syms['g_backlight_status'],1); assert wake(DOWN,gap=1000) and wake(UP) and all(wake(t,RET,gap=1000) for t in (DOWN,LONG,UP)); passed()
# A loose wheel's Centre under a held Return (chord_gate): the press is dropped whole, Return passes;
# Centre held first, or long after Return's press (a lost release), passes.
assert wake(DOWN,RET,gap=1000) and not wake(DOWN,gap=30) and not wake(DOWN,gap=258) and not wake(UP,gap=50) and wake(UP,RET)
assert wake(DOWN,gap=1000) and wake(DOWN,RET,gap=30) and wake(UP) and wake(UP,RET)
assert wake(DOWN,RET,gap=1000) and wake(DOWN,gap=600) and wake(UP) and wake(UP,RET)
assert wake(DOWN,RET,gap=1000) and not wake(DOWN,gap=30) and wake(UP,RET) and wake(DOWN,gap=1000)  # its release lost
assert wake(DOWN,gap=1000) and wake(UP); passed()
# A Return hold's release can ghost a press: one starting within RETURN_GHOST_MS is dropped whole;
# later, or after a short press, it passes.
hold=700
assert wake(DOWN,RET,gap=1000) and wake(UP,RET,gap=hold) and not wake(DOWN,RET,gap=60) and not wake(UP,RET,gap=30)
assert wake(DOWN,RET,gap=1000) and wake(UP,RET,gap=hold) and wake(DOWN,RET,gap=200) and wake(UP,RET,gap=30)
assert wake(DOWN,RET,gap=1000) and wake(UP,RET,gap=100) and wake(DOWN,RET,gap=60) and wake(UP,RET,gap=30)
# The stamp rounds up (| 1): a ghost in the same even millisecond as the release is still inside the window.
assert wake(DOWN,RET,gap=1000); m.now+=hold; m.now+=m.now&1
assert wake(UP,RET,gap=0) and not wake(DOWN,RET,gap=0) and not wake(UP,RET,gap=30); passed()
# A hold whose release stock never saw (the windows closing under it) leaves its release latch armed, which would swallow
# the next short Return: a new press clears it, a held press's repeats and a ghost (dropped whole) do not.
LATCH=O['RETURN_RELEASE_LATCH']
assert wake(DOWN,RET,gap=1000); m.byte(LATCH,1); assert wake(DOWN,RET,gap=100) and m.u.mem_read(LATCH,1)==b'\1'
assert wake(UP,RET,gap=hold) and not wake(DOWN,RET,gap=60) and m.u.mem_read(LATCH,1)==b'\1' and not wake(UP,RET,gap=30)
assert wake(DOWN,RET,gap=200) and m.u.mem_read(LATCH,1)==b'\0' and wake(UP,RET,gap=30); passed()
# The symptom: left armed, stock's filter eats a short Return's release and Home does nothing; the new press clears it, and that first release reaches Home.
def home_after_hold(press):
    h=NavigationMachine(); view,_=home_list(h); h.order=[h.top]; h.sync_order(); h.paint(view)
    for _ in range(3): h.call()
    assert h.selected(view)==3; h.byte(LATCH,1); h.handlers[inp+12]='stock_input'
    if press: h.call(RET,address=inp,args=(h.wm,h.event,0,0),event_type=DOWN,gap=1000,clear=False)
    h.call(RET); return h.selected(view)
assert home_after_hold(False)==3 and home_after_hold(True)==0; passed()
# Every edge button guards Centre as Return does: a thumb on the rim closes Centre with Play/Pause,
# Previous or Next too. Centre pressed first passes, but an edge press within CHORD_MS of it ends
# Centre's hold timer, so stock's Centre hold (Shut Down) never comes; a later one leaves it.
for k in (O['KEY_PLAY'],O['KEY_BACK_BTN'],O['KEY_FWD_BTN']):
    assert wake(DOWN,k,gap=1000) and not wake(DOWN,gap=30) and not wake(UP,gap=50) and wake(UP,k),k
hold_timer=payload_syms['ringnav_hold_timer']
def centre_hold(): return m.call(address=hold_timer,args=(0x1234,m.wm,1000,O['KEY_CENTER']),gap=0,clear=False)
FWD=O['KEY_FWD_BTN']
assert wake(DOWN,gap=1000); t=centre_hold(); assert t in m.timers
assert wake(DOWN,FWD,gap=100) and t not in m.timers and wake(UP,gap=50) and wake(UP,FWD)
assert wake(DOWN,gap=1000); t=centre_hold(); assert wake(DOWN,FWD,gap=600) and t in m.timers
m.timers.pop(t); assert wake(UP,gap=50) and wake(UP,FWD)
# The stamp rounds up (| 1): an edge press in the same even millisecond as Centre's still ends the hold.
m.now+=1000; m.now+=m.now&1; assert wake(DOWN,gap=0); t=centre_hold()
assert wake(DOWN,FWD,gap=0) and t not in m.timers and wake(UP,gap=50) and wake(UP,FWD); passed()
# A lost release (Standby while held) leaves the guards whole: a press long after its button's last
# event is a new press, while repeats within 258 ms of each other are still the first press.
assert wake(DOWN,FWD,gap=1000) and wake(DOWN,FWD,gap=1000) and not wake(DOWN,gap=30) and not wake(UP,gap=50) and wake(UP,FWD)
assert wake(DOWN,FWD,gap=1000) and wake(DOWN,FWD,gap=258) and wake(DOWN,FWD,gap=258) and wake(DOWN,gap=100) and wake(UP,gap=50) and wake(UP,FWD)
assert wake(DOWN,gap=1000) and wake(DOWN,gap=1000); t=centre_hold()  # Centre's release lost
assert wake(DOWN,FWD,gap=100) and t not in m.timers and wake(UP,gap=50) and wake(UP,FWD); passed()
# Standby's resume (STANDBY_WAKE, device_standby's awake_screen) stays dark in both modes, so the
# resuming key acts as dark (#27); a wake press clears stock's resume guard, which would drop its release.
from build import STANDBY_WAKE
assert struct.unpack_from('<I',demo,fileoff(demo,STANDBY_WAKE[0]))[0]==STANDBY_WAKE[2]
m.byte(syms['g_backlight_status'],0)
m.byte(O['BOOT_KEY_GUARD'],1); assert not wake(DOWN,gap=1000) and not wake(UP,gap=50) and m.u.mem_read(O['BOOT_KEY_GUARD'],1)==b'\0'
assert wake(DOWN,gap=100) and m.u.mem_read(O['BOOT_KEY_GUARD'],1)==b'\0' and wake(UP,gap=50)
assert click(6)==[(0,'Q2POD','WAKEDOUBLE')]; passed()
# Stock V1.36's Show Navigation Bar and Wheel Function stay where Q2 Pod's themes and wheel need them (build.py
# NAV_SHOWN, WHEEL_MODE): config_init's own code, from its NAVHIDE read to past its WHEELMODE store, leaves the bar
# shown and Volume Mode whatever the keys hold, missing included (stock reads a missing WHEELMODE as 0). Neither is written.
for held in ({},{'WHEELMODE':'0','NAVHIDE':'1'},{'WHEELMODE':'1','NAVHIDE':'0'},{'WHEELMODE':'7','NAVHIDE':'7'}):
    for patched in (True,False):
        c=Machine(patched); c.config.update(held); before=dict(c.config); c.byte(syms['g_navhide_flag'],1); c.byte(syms['g_wheelmode'],0)
        for r,v in ((UC_MIPS_REG_SP,0x7000f000),(UC_MIPS_REG_S0,c.alloc(0x100)),(UC_MIPS_REG_S1,0x780000),(UC_MIPS_REG_S4,0x780000),(UC_MIPS_REG_S2,c.string('0'))):
            c.u.reg_write(r,v)
        c.word(0x7000f000+0x18,GP); c.u.emu_start(0x504afc,0x504bc0,count=100000)
        assert c.u.reg_read(UC_MIPS_REG_PC)==0x504bc0 and [r[:3] for r in c.config_reads]==[('/mnt/data/config.ini','SYSSET',k) for k in ('NAVHIDE','WHEELMODE')]
        stock=tuple(int(v) if v in ('0','1') else 0 for v in (held.get('NAVHIDE','0'),held.get('WHEELMODE','0')))
        assert (c.u.mem_read(syms['g_navhide_flag'],1)[0],c.u.mem_read(syms['g_wheelmode'],1)[0])==((0,1) if patched else stock),(held,patched)
        assert c.config==before
passed()
# Every unit boots in English (build.py LANGUAGE_EN): config_init's own code, from its LANGUAGE read to its g_language
# store, gives en_US's index, 2, whatever an older version saved, missing included (stock's 0, Simplified Chinese). The
# key is not written; a missing one still starts stock's first-boot guide (g_guideflag).
for held in ({},{'LANGUAGE':'0'},{'LANGUAGE':'2'},{'LANGUAGE':'6'}):
    for patched in (True,False):
        c=Machine(patched); c.mock('puts@GLIBC_2.0'); c.config.update(held); before=dict(c.config); c.byte(syms['g_language'],9); c.byte(syms['g_guideflag'],0)  # puts: stock's note of a missing key
        for r,v in ((UC_MIPS_REG_SP,0x7000f000),(UC_MIPS_REG_S0,c.alloc(0x100)),(UC_MIPS_REG_S1,0x780000),(UC_MIPS_REG_S4,0x780000),(UC_MIPS_REG_S2,c.string('0')),(UC_MIPS_REG_S6,1)):
            c.u.reg_write(r,v)
        c.word(0x7000f000+0x18,GP); c.u.emu_start(0x5047dc,0x504854,count=100000)
        assert c.u.reg_read(UC_MIPS_REG_PC)==0x504854 and [r[:3] for r in c.config_reads]==[('/mnt/data/config.ini','SYSSET','LANGUAGE')]
        assert c.u.mem_read(syms['g_language'],1)[0]==(2 if patched else int(held.get('LANGUAGE','0'))),(held,patched)
        assert c.u.mem_read(syms['g_guideflag'],1)[0]==(not held) and c.config==before,(held,patched)
passed()
# Home binds no key-up of its own (build.py HOME_KEYUP): stock V1.36's home_page_init gives the page one, whose Return
# opens Now Playing, where Home's keys are ringnav's. The word that goes is a `jalr $25`, which tens of thousands of
# stock's calls are, so the build's check can't tell this call from another. home_page_init's own code, from the
# event's load to the call's delay slot, which loads the handler: stock binds EVT_KEY_UP to it here (one of the page's
# two binds; the other, at 0x534dd0, is the window manager's dispatch); patched, the same handler is loaded and nothing
# is bound. The window starts at the call's argument setup (HOME_KEYUP[0]-0x18): re-derive it if the site moves. Its
# Return is on_home_playing_onclick.
assert home_keyup(True)[0]==[] and home_keyup(False)[0]==[(O['EVT_KEY_UP'],home_keyup(True)[1])]
assert home_return(home_keyup(True)[1])==(0xb,['on_home_playing_onclick']); passed()
# Buttons lock acts only with the screen off, as on V1.32 (build.py KEYLOCK_LIT): stock V1.36's on_wm_keyup_before_fun
# applies it on the lit lock window too, where Q2 Pod's wheel and keys already have their own rules. Its own test, from
# the backlight's byte, with Next under lock mode 1: locked, it leaves by the STOP exit; else it goes on to 0x4f276c.
assert [lock_applies(True,*s) for s in ((0,0),(0,1),(1,0),(1,1))]==[True,True,False,False] and not lock_applies(True,0,0,on=0)
assert [lock_applies(False,*s) for s in ((0,0),(0,1),(1,0),(1,1))]==[True,True,False,True]; passed()
# The volume dialog steps the volume with the screen off, as on V1.32 (build.py VOL_DARK, #303): stock V1.36's
# volume_dialog_on_keyup returns 0 dark, so the tick went on to on_wm_keyup_fun, which opened one more volume dialog over
# the last and changed nothing. Stock's own handler, a wheel tick up at 10: patched it stores 11, sets and saves it and
# stops the key (RET_STOP) dark as lit; stock's does so only lit.
for lit in (0,1): assert vol_steps(True,lit)==(0xb,11,['device_set_volume','write_int_config']),lit
assert vol_steps(False,1)==(0xb,11,['device_set_volume','write_int_config']) and vol_steps(False,0)==(0,10,[]); passed()
# A press the window in front changed under stays ended until its release, as on V1.32 (build.py KEY_ABORTED, #303).
# Stock's own input_device_status, a held Play/Pause: its press, its hold, the window change (the abort a window's open
# event makes), the button's next repeat, time for another hold, its release. Stock V1.36 takes the repeat as a new press:
# a key-down with a new time, a second hold, and the release delivered, which played or paused under the hold's menu.
# Patched, the window gets none of the three and the record is free again at the release; with no window change a
# repeat and the release go through, on either.
down,up=['widget_on_keydown'],['widget_on_keyup']
assert held_key(True)==[down,down,[],0,[],[],0] and held_key(False)==[down,down,down,1250,down,up,0]
for patched in (True,False): assert held_key(patched,changed=False)==[down,down,down,0,[],up,0],patched
passed()
# A headset's keys are read once (build.py BT_INPUT): stock V1.36's own reader of BlueZ's AVRCP device, which would post
# each press as a button beside headset.c's worker, opens nothing and starts no thread; stock's does both.
for patched in (True,False):
    b=Machine(patched); b.mock('tk_thread_create','tk_thread_start','tk_strdup','close@GLIBC_2.0'); b.mock('tk_calloc','tk_free',prefix='alloc:')
    started=b.call(address=syms['btinput_thread_run'],args=(b.string('/dev/input/event4'),0x1234,0,0),gap=0)
    assert [c[0] for c in b.calls if c[0] in ('open@GLIBC_2.0','tk_thread_create')]==([] if patched else ['open@GLIBC_2.0','tk_thread_create']) and (not started or not patched)
passed()
# What stock's own key-up handlers do with a key ringnav lets through, on the pages and dialogs Q2 Pod keeps: stop it,
# or pass it on to on_wm_keyup_fun (stock's volume, screen off and track keys), and the stock function that acts on it.
# V1.34 changed two things here, in functions that hold no patch site: the toast and the confirm stop the wheel and
# Centre themselves (how the Shut Down prompt lost its Centre, #303), and with the screen off a handler passes every
# key on untouched, as the volume dialog's did before VOL_DARK (above). V1.36 changed a third: Now Playing's handler
# takes Centre, for a screen-off of its own 350 ms on, which NP_CENTRE undoes (below). Each runs alone, lit then dark,
# with g_wheelmode as WHEEL_MODE holds it; whatever it calls answers 0 (no widget, nothing playing) and is named if
# stock exports it, widget lookups aside. Q2 Pod patches none of the others, so stock's own answer the same.
stock_keyups(); passed()
# SyncLink (#113): Eddict Player's keys, which stock posts with main_loop_post_key_event, reach
# stock's lock filters dark with the Buttons lock off; the same keys from the buttons stay locked.
post=HOOKS['main_loop_post_key_event'][0]
class LockMachine(Machine):
    def hook(self,u,address,size,_):
        if self.handlers.get(address)=='stock_input': self.locks.append(self.u.mem_read(syms['g_keylock_flag'],1)[0])
        return super().hook(u,address,size,_)
l=LockMachine(); l.handlers[inp+12]='stock_input'; l.handlers[post+12]='stock_post_key'
l.byte(syms['g_backlight_status'],0); l.byte(syms['g_keylock_flag'],1)
def lock_seen(key,kind,posted=None,gap=0):
    if posted: l.call(address=post,args=(0x1000400,int(kind==DOWN),posted,0),gap=1000)
    l.advance(gap,clear=False); l.word(l.event+O['EVENT_TIME'],l.now); l.locks=[]
    l.call(key,address=inp,args=(l.wm,l.event,0,0),event_type=kind,gap=0)
    return l.locks
for key in (O['KEY_PLAY'],O['KEY_BACK_BTN'],O['KEY_FWD_BTN']):
    assert lock_seen(key,DOWN,key)==[0] and lock_seen(key,UP,key)==[0]
    assert lock_seen(key,DOWN,gap=1000)==[1] and lock_seen(key,UP,gap=1000)==[1]
assert lock_seen(O['KEY_FWD_BTN'],DOWN,O['KEY_PLAY'])==[1] and lock_seen(O['KEY_PLAY'],DOWN)==[0]  # by key
assert lock_seen(O['KEY_PLAY'],UP,O['KEY_PLAY'],gap=1)==[1]  # and by its stamp
assert l.u.mem_read(syms['g_keylock_flag'],1)==b'\1'; passed()
# Play/Pause and Return hold after KEY_HOLD_MS (HOLD_KEYS), every other key at stock's time.
from build import HOLD_KEYS
assert all(struct.unpack_from('<I',demo,fileoff(demo,a))[0]==(new or jal(payload_syms[fn])) for a,_,new,fn in HOLD_KEYS)
for key,ms in ((O['KEY_PLAY'],700),(O['KEY_RETURN'],700),(O['KEY_CENTER'],1000)):
    l.timers={}; l.call(address=payload_syms['ringnav_hold_timer'],args=(0x1234,l.wm,1000,key),gap=0)
    assert [t[3] for t in l.timers.values()]==[ms]
for key in (O['KEY_PLAY'],O['KEY_RETURN']):
    info=l.call(address=payload_syms['ringnav_hold_info'],args=(l.wm,key),gap=0)
    assert struct.unpack('<2i',l.u.mem_read(info,8))==(key,700)
passed()
# Lighting the screen stalls the UI loop about WAKE_MS (stock's on_wm_keyup_fun, the paint), so a
# blind double press's last press is dispatched only after the first lit loop pass: still dropped.
for double in ('0','1'):
    w=Machine(); w.config['WAKEDOUBLE']=double; w.handlers[inp+12]='stock_input'; w.handlers[sleep_hook+12]='stock_sleep'
    def press(kind,gap):
        w.calls=[]; assert w.call(O['KEY_CENTER'],address=inp,args=(w.wm,w.event,0,0),event_type=kind,gap=gap,clear=False)==0
        return any(c[0]=='stock_input' for c in w.calls)
    def loop_pass(): w.call(address=sleep_hook,args=(0x1234,0,0,0),gap=0,clear=False)
    w.byte(syms['g_backlight_status'],0); loop_pass()
    assert double=='0' or not press(DOWN,1000) and not press(UP,50)
    assert press(DOWN,100) and press(UP,50)  # it wakes the screen, the loop stalls, then its first lit pass
    w.byte(syms['g_backlight_status'],1); w.now+=O['WAKE_MS']; loop_pass()
    assert not press(DOWN,0) and not press(UP,50) and press(DOWN,O['WAKE_MS']) and press(UP,50),double
passed()
m,rows,texts,*_=settings_page('power','scroll_view_powermanager',{'CHARGELIMIT':'1','WAKEDOUBLE':'1','VOLGUARD':'1','STANDBYLIMIT':'2'})
assert texts()==[limits[1],f"Charge Limit ({O['CHARGE_STOP']}%)",'USB DAC Charging: Off','Smart Wi-Fi','system_carmode','Battery History','Boot to: Q2 Pod']
m,rows,texts,*_=settings_page('display','scroll_view_display',{'WAKEDOUBLE':'1','VOLGUARD':'1'},stock_rows=3,sub=3)
assert texts()[6:]==['Wake: Double Press','Volume Guard']
assert m.get(payload_syms['wheel_guard'])==1; passed()
m,rows,texts,*_=settings_page('power','scroll_view_powermanager',{'STANDBYLIMIT':'4'})
assert texts()[0]=='Standby Limit: Off'; passed()  # out of range: Off
import scenarios.settings_playback
# Mono Audio with the EQ off and the player stopped (mono_sync): the filter is not attached until something
# plays (peq_chain), then is attached; once the filter is in (peq_chained) a later sync does not attach it again.
class MonoStoppedMachine(MonoMachine):
    def __init__(self):
        super().__init__(); self.word(syms['g_equalizer_flag'],0); self.handlers.pop(syms['mclGetPlayStatus'],None)
        self.word(PLAY_STATUS,1); self.handlers[payload_syms['peq_attach']]='mono:peq_attach'
m,rows,texts,icons,click=settings_page('audioset','scroll_view_playset',stock_rows=13,cls=MonoStoppedMachine)
assert click(2)==[(1,'Q2POD','MONO')] and not [c for c in m.calls if c[0]=='mono:peq_attach']
m.word(PLAY_STATUS,2)
m.call(address=payload_syms['mono_sync'],args=(0,0,0,0),gap=0)
assert [c[0] for c in m.calls].count('mono:peq_attach')==1
m.word(payload_syms['peq_chained'],1)  # what the attach's peq_stock_eq leaves, as any EQ switch this boot
m.call(address=payload_syms['mono_sync'],args=(0,0,0,0),gap=0)
assert 'mono:peq_attach' not in [c[0] for c in m.calls]; passed()
# Playback Setting restacks by use (navigation.c playset_order): stock's rows by id, then ours.
def stacked(m,view_name): return [(m.entries+rows).index(c) for c in m.nodes[named(m,m.top,view_name)]['children'] if c in m.entries+rows]
assert stacked(m,'scroll_view_playset')==[3,2,7,13,6,14,8,0,9,18,19,10,15,16,20,1,4,5,17]; passed()
assert all(r in m.entries+rows for r in m.nodes[m.settings_view]['children'])  # no headings
for i in (0,1,4,5,6):
    button=m.nodes[rows[i]]['children'][0]
    assert m.nodes[m.nodes[button]['children'][-1]]['image']=='list_into'
passed()
import scenarios.settings_rows

# Lock screen (docs/internals.md#lock-screen). The picture list gains the six built-ins between
# stock's default and the card images, once however often it is rebuilt, and a picked built-in
# survives stock's reset of a picture that is no file.
WALLS=['q2pod:'+n for n in ('aurora','sunrise','graphite','tide','ember','black')]
class LockMachine(QueueMachine):
    reset=False
    def hook(self,u,address,size,unused):
        if address==syms['strcpy@GLIBC_2.0']:
            a,b=[u.reg_read(r) for r in REGS[:2]]
            self.u.mem_write(a,self.raw(b)+b'\0'); self.returns(a); return
        if self.handlers.get(address)=='stock_saverlist' and self.reset:
            self.u.mem_write(syms['g_screensaver_picture'],b'screensaver_default\0')
        return super().hook(u,address,size,unused)
def lock_machine(picture='screensaver_default',config={}):
    m=LockMachine(); m.config.update(config); m.restack=True
    for h in ('saverlist','saverrows','saver','savercover'): m.handlers[int(manifest['patch_symbols'][f'stock_{h}_trampoline'],16)]='stock_'+h
    m.u.mem_write(syms['g_screensaver_picture'],picture.encode()+b'\0')
    return m
# Startup and list validation call the same narrow access wrapper, without repair writes.
for picture in WALLS+['q2pod:invalid','/mnt/mmc/missing.jpg','/mnt/mmc/exists.jpg']:
    m=lock_machine(picture); m.present.add('/mnt/mmc/exists.jpg')
    result=m.call(address=payload_syms['lockscreen_access'],args=(m.string(picture),4,0,0),gap=0)
    assert (result==0)==(picture in WALLS or picture.endswith('/exists.jpg'))
    assert not any(c[0]=='toolsWriteConfig' for c in m.calls)
passed()
# Execute config_init's real validation/copy block, including the patched access call.
for picture in WALLS+['screensaver_default','/mnt/mmc/missing.jpg','/mnt/mmc/exists.jpg']:
    m=lock_machine(); m.present.add('/mnt/mmc/exists.jpg')
    path=m.string(picture); stack=0x7000f000
    for _ in range(2):
        m.calls=[]; m.u.reg_write(UC_MIPS_REG_SP,stack); m.word(stack+24,0xa3aae0)
        m.u.reg_write(UC_MIPS_REG_GP,0xa3aae0); m.u.reg_write(UC_MIPS_REG_S0,path)
        m.u.emu_start(0x504d18,0x504d68,count=100000)
        assert m.u.reg_read(UC_MIPS_REG_PC)==0x504d68
        expected='screensaver_default' if picture.endswith('/missing.jpg') else picture
        assert m.text(syms['g_screensaver_picture'])==expected
        assert not any(c[0]=='toolsWriteConfig' for c in m.calls)
passed()
cards=['/mnt/mmc/lockscreenimage/a.jpg','/mnt/mmc/lockscreenimage/b.png']
m=lock_machine('q2pod:tide'); m.reset=True
m.word(syms['p_deque_screensaverlist'],m.deque([m.string(n) for n in ['screensaver_default',*cards]],'char*'))
listed=lambda:[m.text(e) for e in m.items(m.get(syms['p_deque_screensaverlist']))]
for _ in range(2):
    m.calls=[]; assert m.call(address=HOOKS['get_screensaver_image'][0],args=(0,0,0,0),gap=0)==0
    assert listed()==['screensaver_default',*WALLS,*cards] and m.text(syms['g_screensaver_picture'])=='q2pod:tide'
    assert not [c for c in m.calls if c[0]=='toolsWriteConfig']
m.u.mem_write(syms['g_screensaver_picture'],cards[0].encode()+b'\0'); m.reset=False; m.calls=[]
assert m.call(address=HOOKS['get_screensaver_image'][0],args=(0,0,0,0),gap=0)==0
assert listed()==['screensaver_default',*WALLS,*cards] and not [c for c in m.calls if c[0]=='toolsWriteConfig']; passed()
# The Lock screen page's list: Layout right after Time show, then Clock and Return Unlocks, iconless and 78 high as stock's rows,
# Standard unless Q2POD LOCKCLOCK is 1; the built-ins' thumbnails lose their (file://) image.
def lock_page(config={}):
    m=lock_machine(config=config)
    m.word(syms['p_deque_screensaverlist'],m.deque([m.string(n) for n in ['screensaver_default',*WALLS,cards[0]]],'char*'))
    stock=[m.entry(0) for _ in range(2)]
    thumbs=[m.node('image',f'image_{i}',image='file://x') for i in range(8)]
    grid=[m.node('list_item','',thumbs[i:i+3]) for i in range(0,8,3)]
    view=m.node('scroll_view','scroll_view',stock+grid)
    for e in m.nodes[view]['children']: m.word(e+O['W_PARENT'],view)
    m.top=m.node('window','screensaver_page',[m.node('list_view','list_view',[view])]); m.nodes[m.wm]={'children':[m.top]}
    assert m.call(address=HOOKS['screensaver_rows'][0],args=(m.top,0,0,0),gap=0)==0 and m.calls[0][:2]==('stock_saverrows',m.top)
    row=m.nodes[view]['children'][2]; button=m.nodes[row]['children'][0]; label=m.nodes[button]['children'][-1]
    return m,row,button,label,thumbs
m,row,button,label,thumbs=lock_page()
assert len(m.nodes[named(m,m.top,'scroll_view')]['children'])==8 and m.get(row+O['W_H'])==78  # 2 stock rows, Layout, Clock, Return Unlocks, 3 grid rows
assert len(m.nodes[button]['children'])==1 and m.get(label+O['W_X'])==10 and m.nodes[label]['text']=='Clock: Standard'
assert [m.nodes[t]['image'] for t in thumbs]==['file://x']+['']*6+['file://x']
def clock_click():
    m.calls=[]; f,ctx=m.handler(button,O['EVT_CLICK']); assert m.call(address=f,args=(ctx,m.event,0,0),gap=0)==0
    return [(c[1],m.text(c[2]),m.text(c[3])) for c in m.calls if c[0]=='write_int_config']
assert clock_click()==[(1,'Q2POD','LOCKCLOCK')] and m.nodes[label]['text']=='Clock: Large'
assert clock_click()==[(0,'Q2POD','LOCKCLOCK')] and m.nodes[label]['text']=='Clock: Standard'; passed()
m,_,_,label,_=lock_page({'LOCKCLOCK':'1'}); assert m.nodes[label]['text']=='Clock: Large'; passed()
# Layout (Q2POD LOCKLAYOUT, Default unless 1) follows Time show, 78 high; a click saves the other and has the rows built again a
# loop pass later: Clock under Default, Background and Classic Slider under At a Glance, then Return Unlocks (Q2POD LOCKRETURN, On
# unless 0), and under At a Glance Wheel Unlocks (Q2POD LOCKWHEEL, Off unless 1).
def layout_row(m,at):
    row=m.nodes[named(m,m.top,'scroll_view')]['children'][at]; button=m.nodes[row]['children'][0]
    return row,button,next(c for c in m.nodes[button]['children'] if 'text' in m.nodes[c])  # a switch's image follows its label
m,_,_,_,_=lock_page(); row,button,label=layout_row(m,1)
assert m.nodes[layout_row(m,3)[2]]['text']=='Return Unlocks' and m.get(layout_row(m,3)[0]+O['W_H'])==78
assert m.get(row+O['W_H'])==78 and m.nodes[label]['text']=='Layout: Default'
m.calls=[]; f,ctx=m.handler(button,O['EVT_CLICK']); assert m.call(address=f,args=(ctx,m.event,0,0),gap=0)==0
assert [(c[1],m.text(c[2]),m.text(c[3])) for c in m.calls if c[0]=='write_int_config']==[(1,'Q2POD','LOCKLAYOUT')] and m.nodes[label]['text']=='Layout: At a Glance'
assert not [c for c in m.calls if c[0]=='stock_saverrows']; passed()  # not inside the row's own click
m,_,_,_,_=lock_page({'LOCKLAYOUT':'1'}); row,button,label=layout_row(m,1)
assert len(m.nodes[named(m,m.top,'scroll_view')]['children'])==10 and m.nodes[label]['text']=='Layout: At a Glance'  # no Clock
assert [m.nodes[layout_row(m,i)[2]]['text'] for i in (2,3,4)]==['Background: Cover Colour','Classic Slider','Return Unlocks']
assert m.nodes[layout_row(m,5)[2]]['text']=='Wheel Unlocks'; passed()  # off until set: the wheel stays the volume
# Background steps its three values; Classic Slider is off until its click saves it on
m,_,_,_,_=lock_page({'LOCKLAYOUT':'1'}); row,button,label=layout_row(m,2)
for want in ('Background: Plain','Background: Blurred Cover','Background: Cover Colour'):
    m.calls=[]; f,ctx=m.handler(button,O['EVT_CLICK']); assert m.call(address=f,args=(ctx,m.event,0,0),gap=0)==0 and m.nodes[label]['text']==want
row,button,label=layout_row(m,3)
m.calls=[]; f,ctx=m.handler(button,O['EVT_CLICK']); assert m.call(address=f,args=(ctx,m.event,0,0),gap=0)==0
assert [(c[1],m.text(c[2]),m.text(c[3])) for c in m.calls if c[0]=='write_int_config']==[(1,'Q2POD','LOCKSLIDER')]
assert [m.nodes[c].get('image') for c in m.nodes[button]['children'] if 'text' not in m.nodes[c]]==['switch_on']; passed()
# The theme keeps this page's toolbar under SET0 and gets no row: stock's rows alone.
def lock_switch(boot):
    m=lock_machine(); boot(m); sw=m.node('image','img_switch',image='switch_off'); stock=[m.entry(0) for _ in range(2)]
    view=m.node('scroll_view','scroll_view',stock); m.top=m.node('window','screensaver_page',[m.node('view','view_navbar',[sw],visible=0),m.node('list_view','list_view',[view])])
    for e in stock: m.word(e+O['W_PARENT'],view)
    m.nodes[m.wm]={'children':[m.top]}; m.handlers[syms['button_create']]='button_create'
    assert m.call(address=HOOKS['screensaver_rows'][0],args=(m.top,0,0,0),gap=0)==0
    return m,sw,view,stock
m,sw,view,stock=lock_switch(lambda _:None); assert m.nodes[view]['children'][0]==stock[0] and len(m.nodes[view]['children'])==5; passed()
# The lock window: a built-in drops stock's picture name (the wallpaper paints over it); Large lays
# the date, battery and time out across the top; Standard and card pictures stay stock's.
def lock_window(picture,config={}):
    m=lock_machine(picture,config)
    w={n:m.node(k,n) for k,n in (('image','img_screensaver'),('digit_clock','clock_time'),('digit_clock','clock_date'),
                                   ('label','label_battery'),('image','img_battery'))}
    m.nodes[w['img_screensaver']]['image']=picture
    info=m.node('view','view_timeinfo',[w[n] for n in ('clock_time','label_battery','img_battery','clock_date')])
    m.top=m.node('window','saverscreen_page',[m.node('gesture','app_gesture',[w['img_screensaver'],info])])
    assert m.call(address=HOOKS['saverscreen_page_init'][0],args=(m.top,0,0,0),gap=0)==0
    box=lambda n:tuple(signed(m.get(w[n]+O[k])) for k in ('W_X','W_Y','W_W','W_H'))
    return m,w,info,box
m,w,info,box=lock_window('q2pod:aurora',{'LOCKCLOCK':'1'})
assert m.nodes[w['img_screensaver']]['image']=='' and box('clock_time')[::2]==(0,375) and box('clock_date')[:3]==(0,0,375)
assert m.nodes[w['clock_time']]['style:normal:text_align_h']=='center' and m.nodes[w['clock_time']]['style:normal:font_size']>70
assert signed(m.get(info+O['W_Y']))+box('clock_time')[1]+box('clock_time')[3]<=190 and not m.nodes[w['img_battery']]['visible']
assert box('label_battery')[2]>=60 and box('label_battery')[0]+box('label_battery')[2]<=375; passed()
# The battery's percentage shows on the Large clock (iPod only).
for mode in (2,):
    m,w,_,_=lock_window('q2pod:aurora',{'LOCKCLOCK':'1'})
    assert m.nodes[w['label_battery']]['visible']==(mode!=0) and not m.nodes[w['img_battery']]['visible']
passed()
m,w,info,box=lock_window(cards[0])
assert m.nodes[w['img_screensaver']]['image']==cards[0] and 'style:normal:font_size' not in m.nodes[w['clock_time']]; passed()
# A new cover: stock sets img_playcover by the same name and never invalidates it; the hook does.
m=lock_machine(); cover=m.node('image','img_playcover'); m.top=m.node('window','saverscreen_page',[m.node('view','view_playinfo',[cover])])
assert m.call(address=HOOKS['saver_cover'][0],args=(m.top,0,0,0),gap=0)==0
assert [c[:2] for c in m.calls if c[0] in ('stock_savercover','widget_invalidate_force')]==[('stock_savercover',m.top),('widget_invalidate_force',cover)]; passed()
def put(m,w,*g):
    for k,v in zip(('W_X','W_Y','W_W','W_H'),g): m.word(w+O[k],v)
def blank(m): m.bands=[]; m.letters=[]; m.rounded=[]; m.image_draws=[]; m.calls=[]
# Every Search row site holds stock's value under SET0.
STOCK_SITES={0x49d470:78,0x49e7b0:78,0x49f320:78,0x49d4a8:70,0x49e7e8:70,0x49f35c:70,0x49f6fc:70,0x49cdd8:70,0x49cec4:70,0x49d62c:70,0x49e970:70,0x49f164:70,0x49cde0:50,0x49d67c:11,0x49e9c0:14,0x49d670:24,0x49e9b4:24,0x49d724:41,0x49ea28:41,0x49d718:16,0x49ea1c:16}
imm=lambda m,a: m.get(a)&0xffff
k=Machine(); assert {a:imm(k,a) for a in STOCK_SITES}==STOCK_SITES; passed()
# Stock's Songs builder under SET0: stock's rows of 78.
k=search_rows(lambda k: None); button,=[n_ for n_,v in k.nodes.items() if v['type']=='button']; items=[n_ for n_,v in k.nodes.items() if v['type']=='list_item']
assert [signed(k.get(i+O['W_H'])) for i in items]==[78] and signed(k.get(button+O['W_H']))==70; passed()
# The lock screen: stock's clock format, stock's layout (Large as today), no images.
for t_ in '0':
    SETUP[:]=[lambda k,t_=t_:(k.config.update(LOCKCLOCK='1'),k)]
    try: lk=lock_machine()
    finally: SETUP.clear()
    d=lk.node('digit_clock','clock_date'); d_=lk.node('digit_clock','clock_time'); pc=lk.node('label','label_battery'); bt_=lk.node('image','img_battery'); inf=lk.node('view','view_timeinfo',[d_,pc,bt_,d]); im=lk.node('image','img_screensaver'); lk.nodes[d]['format']='Y-MM-DD'
    lk.top=lk.node('window','saverscreen_page',[lk.node('gesture','app_gesture',[im,inf])]); parents(lk,lk.top); lk.call(address=HOOKS['saverscreen_page_init'][0],args=(lk.top,0,0,0),gap=0)
    blank(lk); lk.call(address=HOOKS['widget_on_paint_border'][0],args=(im,lk.canvas,0,0),gap=0)
    assert lk.nodes[d]['format']=='Y-MM-DD' and not lk.image_draws and not lk.bands and wbox(lk,d_)[2:]==(375,124) and lk.nodes[d_]['style:normal:font_size']==116
    passed()

# The power poll, on the UI loop. Charge limit: the charger stops (switch_charge_enable(0), the
# active-low charge enable) at CHARGE_STOP, again whenever it charges meanwhile, and is handed
# back at CHARGE_RESUME: on, or USB mode's own choice while its page is open. Every CHARGE_POLL_MS.
m=PowerMachine({'CHARGELIMIT':'1'})
for pct,charging,want in ((79,2,[]),(80,2,[0]),(79,0,[]),(78,2,[0]),(76,0,[]),(75,0,[1]),(79,2,[])):
    level(m,pct,charging); assert m.pass_()[0]==want,(pct,charging); passed()
level(m,90); assert m.pass_(O['CHARGE_POLL_MS']-1)[0]==[] and m.pass_(1)[0]==[0]; passed()  # polled, not every pass
m.open_pages=['usbmode_page']; m.byte(syms['g_usbdac_chargeflag'],0); level(m,70); assert m.pass_()[0]==[0]; passed()
m=PowerMachine(); level(m,95,2); assert m.pass_()[0]==[]; passed()  # the limit off: stock charges
import scenarios.power
import scenarios.radio_system

# M4B is spoken audio anywhere, at short duration; persistence and CUE rules stay shared.
for path in ('/mnt/mmc/Novel.m4b','/mnt/mmc/Music/Novel.M4B','/mnt/mmc/Novel.m4B'):
    m=ResumeMachine(); r=m.items(m.get(syms['mcl_pdeqplaylist']))[0]
    m.word(r+O['REC_PATH'],m.string(path)); playing(m,0,200,pos=0,n=110)
    assert m.places()==[(fnv(path),61)] and '/mnt/data/ringnav-plays' not in m.files and '/mnt/mmc/.scrobbler.log' not in m.files
    m.poll(110,200,n=3)
    files=m.files
    m=ResumeMachine(files); r=m.items(m.get(syms['mcl_pdeqplaylist']))[0]; m.word(r+O['REC_PATH'],m.string(path))
    m.poll(0,200,pos=0,n=2); playing(m,1,200,n=2); assert m.seeks==[110]
    m.poll(195,200,n=3); assert not m.places()
    passed()
m=ResumeMachine(); r=m.items(m.get(syms['mcl_pdeqplaylist']))[0]
m.word(r+O['REC_PATH'],m.string('/mnt/mmc/cue.m4b')); m.word(r+O['REC_CUE_START'],200)
playing(m,0,200,pos=0,n=110); assert m.places()==[(fnv('/mnt/mmc/cue.m4b'),261)] and not m.seeks; passed()  # its file's place

# Mock only player endpoints, exercising the actual routing and ear/AVRCP state machine.
for owner in (1,2,3):
    m=HeadsetMachine(owner); m.byte(syms['g_backlight_status'],0)
    m.ears(3); assert m.playing and not m.actions
    m.ears(2); assert not m.playing and m.actions==[(owner,'pause')]
    m.command(201); m.command(164); assert not m.playing and len(m.actions)==1
    m.ears(0); m.ears(1); assert not m.playing  # other bud alone does not resume
    m.ears(3); assert m.playing and m.actions[-1]==(owner,'play')
    m.ears(2); m.fn('headset_manual'); m.ears(3); assert not m.playing
    m=HeadsetMachine(owner); m.ears(3); m.command(201); m.ears(2); m.ears(3); assert m.playing
    m=HeadsetMachine(owner); m.ears(0); m.ears(3); assert not m.playing  # initial report establishes state
    m=HeadsetMachine(owner); m.ears(3); m.ears(2); m.owner=1 if owner!=1 else 2; m.ears(3); assert not m.playing
    m=HeadsetMachine(owner); m.ears(3); m.ears(2)
    if owner!=1: m.session+=1
    else: m.word(O['MCL_POS'],1)
    m.ears(3); assert not m.playing
    m=HeadsetMachine(owner); m.command(163); m.command(163,gap=1); assert len(m.actions)==1
    m.command(165); assert len(m.actions)==2 and all(a[0]==owner for a in m.actions)
    passed()
m=HeadsetMachine(); good=bytes([4,0,4,0,6,0,0,2])
for packet in (b'',good[:7],good+b'\0',bytes([4,0,4,0,6,0,3,0]),bytes([4,1,4,0,6,0,0,0])):
    p=m.alloc(max(1,len(packet))); m.u.mem_write(p,packet)
    assert m.call(address=payload_syms['ringnav_aap_parse'],args=(p,len(packet),0,0),gap=0)==0
p=m.alloc(8); m.u.mem_write(p,good); assert m.call(address=payload_syms['ringnav_aap_parse'],args=(p,8,0,0),gap=0)==2; passed()
import scenarios.headset_np
# on_wm_idle_status's player_mainscheduling (its status round trip) runs every MAINSCHEDULING_MS, a second
# while dark with nothing playing, or dark mid-track.
from build import MAINSCHEDULING_CALL
assert struct.unpack_from('<I',demo,fileoff(demo,MAINSCHEDULING_CALL[0]))[0]==jal(payload_syms['ringnav_mainscheduling'])
m=Machine()
def scheduled(): return sum(c[0]=='player_mainscheduling' for c in m.calls)
def schedule(): m.call(address=payload_syms['ringnav_mainscheduling'],args=(0,0,0,0),gap=0,clear=False)
for wait,runs in ((0,1),(50,0),(50,1),(99,0),(1,1)):
    m.now+=wait; m.calls=[]; schedule(); assert scheduled()==runs,(wait,runs)
m.word(payload_syms['dark_quiet'],1); m.now+=100; m.calls=[]; schedule(); assert scheduled()==0
m.now+=900; schedule(); assert scheduled()==1; m.word(payload_syms['dark_quiet'],0)
# Playing, from a second before the track's end (player_playtime_and_length: 225 s) until
# MAINSCHEDULING_END_MS after, every pass: a change without Gapless starts as soon as stock's did.
# Paused there, it stays paced.
m.handlers.pop(syms['mclGetPlayStatus']); m.word(PLAY_STATUS,2)
m.playtime=223; m.now+=100; schedule(); m.calls=[]; m.now+=10; schedule(); assert scheduled()==0
m.playtime=224; m.now+=10; m.calls=[]; schedule(); schedule(); assert scheduled()==2
del m.playtime; m.now+=1900; schedule(); m.calls=[]; m.now+=10; schedule(); assert scheduled()==1
m.now+=90; m.calls=[]; schedule(); assert scheduled()==0
m.playtime=224; m.word(PLAY_STATUS,3); m.now+=100; schedule(); m.calls=[]; m.now+=10; schedule()
assert scheduled()==0; passed()
# Dark and playing, a second apart from a track's second 2 while more than MAINSCHEDULING_NEAR_S (7 s)
# of a known length remain; stock's 100 ms again from there (Gapless's next file goes under 6 s from
# the end), and for a track that short, an unknown length, its first seconds, paused or lit.
m.byte(syms['g_backlight_status'],0); m.word(PLAY_STATUS,2); m.playtime=100; m.now+=5000; schedule()
for wait,runs in ((100,0),(899,0),(1,1),(100,0)):
    m.now+=wait; m.calls=[]; schedule(); assert scheduled()==runs,(wait,runs)
m.playtime=217; m.now+=100; m.calls=[]; schedule(); assert scheduled()==0  # 8 s left
m.playtime=218; m.calls=[]; schedule(); assert scheduled()==1              # 7 s left: at once
m.now+=99; m.calls=[]; schedule(); assert scheduled()==0
m.now+=1; m.calls=[]; schedule(); assert scheduled()==1
def paced(): # 100 ms apart, not a second
    m.now+=5000; schedule(); m.now+=100; m.calls=[]; schedule(); return scheduled()==1
m.playtime=2; m.length=6; assert paced()                                     # a 6 s file
m.length=0; assert paced(); del m.length                                     # no length known
m.playtime=1; assert paced()                                                 # a track's first seconds
m.playtime=100; m.word(PLAY_STATUS,3); assert paced(); m.word(PLAY_STATUS,2) # paused
m.byte(syms['g_backlight_status'],1); assert paced()                         # lit
m.byte(syms['g_backlight_status'],0); m.word(payload_syms['dark_quiet'],1)   # quiet: a second still
m.now+=5000; schedule(); m.now+=100; m.calls=[]; schedule(); assert scheduled()==0
m.word(payload_syms['dark_quiet'],0); m.byte(syms['g_backlight_status'],1); del m.playtime; passed()

# Chapter subprocess syscalls use Linux o32 and pass the filename through argv.
for name,number,args,error in (('chapter_pipe2',4328,(0x1001000,0x80000,0,0),False),
                                ('chapter_pipe2',4328,(0x1001000,0x80000,0,0),True),
                                ('chapter_kill',4037,(123,9,0,0),False),
                                ('chapter_execv',4011,(0x1001000,0x1002000,99,0),False)):
    m=Machine(); seen=[]
    def chapter_syscall(u,interrupt,unused):
        seen.append((u.reg_read(UC_MIPS_REG_V0),*[u.reg_read(r) for r in REGS[:3]]))
        u.reg_write(UC_MIPS_REG_A3,int(error)); u.reg_write(UC_MIPS_REG_V0,13 if error else 0)
    m.u.hook_add(UC_HOOK_INTR,chapter_syscall)
    result=m.call(address=payload_syms[name],args=args,gap=0)
    assert result==(-1 if error else 0)
    assert seen==[(number,args[0],args[1],0 if name=='chapter_execv' else args[2])]; passed()

for ext,shown in (('m4b',True),('M4B',True),('M4b',True),('mp3',False),('m4b.mp3',False)):
    m=playing_menu(); r=m.items(m.get(syms['mcl_pdeqplaylist']))[1]
    m.word(r+O['REC_PATH'],m.string('/p/book.'+ext))
    m.press(6000); assert m.hold()==11 and ('Chapters' in m.labels())==shown; passed()
# A spoken file in any format has Chapters (ffmpeg reads ID3, FLAC and Ogg chapters too); a CUE track
# other than an M4B's doesn't, the first (start 0, end set) included, as its sheet lists them.
for path,cue,end,shown in (('/mnt/mmc/Audiobooks/Book/01.mp3',0,0,True),('/mnt/mmc/podcasts/Show/e.MP3',0,0,True),
                           ('/mnt/mmc/AUDIOBOOKS/b.flac',0,0,True),('/mnt/mmc/Music/book.mp3',0,0,False),
                           ('/mnt/mmc/AudiobooksX/b.mp3',0,0,False),('/p/Audiobooks/b.mp3',0,0,False),
                           ('/mnt/mmc/Audiobooks/b.mp3',10,0,False),('/mnt/mmc/Audiobooks/b.mp3',0,300,False),
                           ('/p/b.m4b',10,0,True),('/p/b.m4b',0,300,True)):
    m=playing_menu(); r=m.items(m.get(syms['mcl_pdeqplaylist']))[1]
    m.word(r+O['REC_PATH'],m.string(path)); m.word(r+O['REC_CUE_START'],cue); m.word(r+O['REC_CUE_END'],end)
    m.press(6000); assert m.hold()==11 and ('Chapters' in m.labels())==shown,path; passed()
# An M4B CUE track: rows on the track's clock (playtime 70 is CUE-relative), as the seek is. The chapter
# playing at the cue start shows at 0:00 and earlier ones go; from the cue end on, none.
for cue,end,want,gone,index,to in ((70,0,('Chapter 2','0:00:00','日本語','0:00:50'),'Opening',1,50),
                                   (50,100,('Opening','0:00:00','Chapter 2','0:00:10'),'日本語',1,10)):
    m=ChapterMachine(); m.word(m.track+O['REC_CUE_START'],cue); m.word(m.track+O['REC_CUE_END'],end)
    m.open_chapters(); m.advance(50); view=m.find('scroll_view'); m.paint(view)
    assert all(t in m.texts() for t in want) and gone not in m.texts() and len(m.rows())==2,m.texts()
    assert m.nodes[view]['_ringnav_index']==index
    m.choose(index)
    assert [(c[0],c[1]) for c in m.calls if c[0] in ('player_seek_time','mclSetSeek')]==[('player_seek_time',to)]
    passed()
m=ChapterMachine(path='/mnt/mmc/Audiobooks/Book ; $x/01.mp3'); m.open_chapters(); m.advance(50)
assert 'Chapter 2' in m.texts() and '日本語' in m.texts(); passed()
for state in (2,3):
    m=ChapterMachine(); m.word(0xa50084,state); m.open_chapters()
    assert 'Loading chapters…' in m.texts()
    m.advance(50); view=m.find('scroll_view'); m.paint(view)
    assert m.nodes[view]['_ringnav_index']==1
    assert 'Chapter 2' in m.texts() and '0:01:00' in m.texts() and '日本語' in m.texts()
    m.choose(2)
    seeks=[c for c in m.calls if c[0] in ('player_seek_time','mclSetSeek','mclSetResume')]
    assert [(c[0],c[1]) for c in seeks]==[('player_seek_time' if state==2 else 'mclSetSeek',120)]
    assert any(c[0]=='navigator_back' for c in m.calls); passed()
# A book whose MP4 index would not fit in RAM: a toast, and no ffmpeg.
m=ChapterMachine(); m.fits=0; m.press(6000); assert m.hold()==11; m.release()
m.pick(m.labels().index('Chapters')); m.advance(0)
assert m.nodes[m.top]['name']!='chapters_page' and m.toasts[-1][3]=='Too long to read chapters on the Q2'; passed()
m=ChapterMachine(); m.open_chapters(); m.advance(50); m.word(O['MCL_POS'],2); m.choose(1)
assert not any(c[0] in ('player_seek_time','mclSetSeek') for c in m.calls)
assert any(c[0]=='navigator_back' for c in m.calls); passed()
for count,failed,title in ((0,False,'No embedded chapters'),(0,True,'Could not read chapters')):
    m=ChapterMachine(count,failed); m.open_chapters(); m.advance(50)
    assert title in m.texts() and not m.rows(); passed()
m=ChapterMachine(ready=False); m.open_chapters(); m.advance(50)
f,ctx=m.handler(m.page,O['EVT_DESTROY']); m.call(address=f,args=(ctx,m.event,0,0),gap=0)
assert m.cancelled==1
m.advance(50); assert m.freed==1 and not m.timers; passed()

# Centre/wheel and touch reach the same guarded row handler.
for touch in (False,True):
    m=ChapterMachine(); m.open_chapters(); m.advance(50); view=m.find('scroll_view'); m.paint(view)
    if touch:
        m.choose(2)
    else:
        assert m.call(O['KEY_NEXT'],gap=0)==11
        assert m.nodes[view]['_ringnav_index']==2
        m.on_click=lambda w,e: m.nested(m.handler(w,O['EVT_CLICK'])[0],m.handler(w,O['EVT_CLICK'])[1],e)
        assert m.confirm()==11
    assert any(c[0]=='player_seek_time' and c[1]==120 for c in m.calls); passed()

class ChapterResumeMachine(ChapterMachine):
    def __init__(self):
        super().__init__()
        self.files=place(85,'/mnt/mmc/Book ; $x.M4B'); self.open={}; self.play=(0,225)
        self.seeks=[]; self.opens=self.renames=0; self.epoch=1700000000
        self.handlers[sleep_hook+12]='stock_sleep'
        for name in ('fopen@GLIBC_2.2','fread@GLIBC_2.0','fwrite@GLIBC_2.0','fclose@GLIBC_2.2',
                     'rename@GLIBC_2.0','access@GLIBC_2.0','time@GLIBC_2.0',
                     'player_playtime_and_length','player_seek_time'):
            self.handlers[syms[name]]='r:'+name
        self.handlers[payload_syms['stock_seek_time_trampoline']]='r:player_seek_time'
    def hook(self,u,address,size,unused):
        if self.handlers.get(address,'').startswith('r:'): return ResumeMachine.hook(self,u,address,size,unused)
        return super().hook(u,address,size,unused)
    poll=ResumeMachine.poll
for polls in (0,1,2):  # before first resume poll, during settling, or with a restore pending
    m=ChapterResumeMachine()
    if polls: m.poll(0,225,pos=1,n=polls)
    m.open_chapters(); m.advance(50); m.choose(0)
    assert m.seeks==[0]
    m.poll(0,225,n=2); m.poll(1,225,n=3)
    assert m.seeks==[0], (polls,m.seeks); passed()


# EQ per Output (headset.c eq_output_key): what plays names the output; nothing is asked while the
# setting is off, and with no output in use the EQ stays where it is.
for kw,want in ((dict(headset=0,po=1),['3.5mm']),(dict(headset=1,bal=1),['4.4mm']),(dict(headset=1,po=1,bal=1),['4.4mm']),
                (dict(headset=0,po=1,bal=1),['3.5mm']),(dict(headset=0),[]),(dict(headset=1),[]),(dict(headset=0,bal=1),[]),
                (dict(way=2,headset=3),['usb']),(dict(way=2,headset=3,po=1),['usb']),
                (dict(way=1,headset=2,links=[(a_mac,3)]),[a_mac]),
                (dict(way=1,headset=2,links=[(a_mac,3),(b_mac,5)]),[a_mac]),(dict(way=1,headset=2,links=[(a_mac,5)]),[]),
                (dict(way=1,headset=2),[]),(dict(headset=0,po=1,on=0),[])):
    assert EqOutputMachine(**kw).poll()==want,kw
m=EqOutputMachine(headset=0,po=1); m.poll(); m.call(address=payload_syms['headset_eq_poll'],args=(0,0,0,0),gap=100); assert m.keys==['3.5mm']; passed()
# Advanced EQ's row (peq_ui.c): off unless set, and turning it off forgets whose EQ plays.
for config,on in (({},0),({'EQOUTPUT':'1'},1)):
    m=EqRowMachine(); m.config.update(config); m.handlers[payload_syms['eq_output_forget']]='eq_output_forget'
    assert m.call(address=payload_syms['pod_value'],args=(POD['POD_EQ_OUTPUT'],0,0,0),gap=0)==on,config
    m.calls=[]; m.call(address=payload_syms['ringnav_eq_output_toggle'],args=(0,0,0,0),gap=0)
    assert [(c[1],m.text(c[2]),m.text(c[3])) for c in m.calls if c[0]=='write_int_config']==[(1-on,'Q2POD','EQOUTPUT')],config
    assert m.forgets==on and m.call(address=payload_syms['pod_value'],args=(POD['POD_EQ_OUTPUT'],0,0,0),gap=0)==1-on,config
passed()

# The theme's scrollbar draws nothing where nothing scrolls, and stock's bar stays clear (its grey asked for is stock's).
for table in (False,True):
    m_,parent,bar=sb_machine(96,0,table=table); assert sb_drawn(m_,parent)==[]
    assert sb_stock(m_,bar)==0x808080; passed()
# A list with no bar, a bar that has no range yet, a track wholly under the glass: nothing, and no crash.
m_,parent,bar=sb_machine(960,0); m_.nodes[parent]['children']=m_.nodes[parent]['children'][:1]; assert sb_drawn(m_,parent)==[]
m_,parent,bar=sb_machine(960,0); m_.word(bar+O['BAR_MAX'],0); assert sb_drawn(m_,parent)==[]
m_,parent,bar=sb_machine(960,0,y=261); assert sb_drawn(m_,parent)==[]; passed()
import scenarios.flat_pages  # last: its cases follow every other's
import scenarios.rotate  # after flat_pages: its cases follow
import scenarios.name_sort  # after rotate: its cases follow
print(f'{q2emu.checks} MIPS execution scenarios passed; toolkit services mocked, stock lock filter executed.')
