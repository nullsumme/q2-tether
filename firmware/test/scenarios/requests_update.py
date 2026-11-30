"""About's versions."""
from q2emu import *

# About: FW. Version shows the stock firmware's version again, not the updater tag in demo's
# literal, and a CFW. Version row follows it. Stock's own row builder (0x4c0de4) builds Model and FW.
# Version, so the added row is checked against the real stock widgets, geometry and styles. A page of another
# count of rows (V1.32's seven) is left as stock built it. Stock's thanks, V1.36's eighth child, is dropped.
m=ShuffleMachine(); m.handlers[int(manifest['patch_symbols']['stock_about_trampoline'],16)]='stock_about'
m.mock('strcpy@GLIBC_2.0','widget_set_tr_text')
def tree(w):
    n=m.nodes[w]
    return (n['type'],[m.get(w+O[k]) for k in ('W_X','W_Y','W_W','W_H')],n.get('style'),
            n.get('hscroll_label_set_only_focus'),n.get('hscroll_label_set_ellipses'),[tree(c) for c in n['children']])
view=m.node('scroll_view','scroll_view_about'); m.top=m.node('window','about_page',[view])
for i in range(8):  # stock's seven rows and its thanks, the eighth child
    row=m.node('list_item'); m.nodes[view]['children'].append(row)
    if i<2: assert m.call(address=0x4c0de4,args=(row,i,0,0),gap=0)==0
rows=list(m.nodes[view]['children'])
assert m.call(address=HOOKS['systemset_about_page_init'][0],args=(m.top,5,0,0),gap=0)==0 and m.calls[0][:3]==('stock_about',m.top,5)
kids=m.nodes[view]['children']; assert kids[:2]==rows[:2] and kids[3:]==rows[2:7]
fw=m.nodes[m.nodes[rows[1]]['children'][0]]['children'][1]; assert m.nodes[fw]['text']=='V1.36'
item=kids[2]; button=m.nodes[item]['children'][0]; title,value=m.nodes[button]['children']
# Stock's row, title and value widgets alike.
want=tree(m.nodes[rows[1]]['children'][0])
assert m.nodes[item]['style']=='s_listitem_black' and tree(button)==want
assert m.nodes[title]['text']=='CFW. Version' and m.nodes[value]['text']==f"{VERSION}{f" dev {manifest['dev']}" if manifest['dev'] else f' beta {BETA}' if BETA else ''}"
assert not m.nodes[button].get('handlers') and not m.nodes[button].get('name'); passed()
m.nodes[view]['children']=rows[:7]; assert m.call(address=HOOKS['systemset_about_page_init'][0],args=(m.top,5,0,0),gap=0)==0 and m.nodes[view]['children']==rows[:7]; passed()
