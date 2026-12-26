from pathlib import Path
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import HexColor
import json

D=Path(__file__).resolve().parent
root=Path.cwd()
catalog=json.loads((root/'deck/catalog.json').read_text(encoding='utf-8'))['actions']
out=root/'output/pdf/Loupedeck CT - Quick Guide.pdf'
W,H=landscape(A4)
for f,name in [('R','segoeui'),('S','seguisb'),('B','segoeuib'),('X','seguisym')]:
    fm.registerFont(TTFont(f,'C:/Windows/Fonts/'+name+'.ttf'))
navy='#101F33'; ink='#152C44'; teal='#00766D'; blue='#175F9F'; gray='#425B70'; line='#CEDCE5'; white='#FFFFFF'
mint='#6EF2CA'; pale='#E9F6F4'; muted='#51697E'; frost='#EFF5F9'
c=Canvas(str(out),pagesize=(W,H),pageCompression=1)
c.setTitle('Loupedeck CT | Pages and shortcuts')
c.setAuthor('Hardware Bar')
c.setSubject('Loupedeck CT quick guide for Windows. Physical controls, Status, Charts, Windows, Edit, Gaming and Tiling.')
c.setViewerPreference('DisplayDocTitle', 'true')
M=34; R=W-M
buttons=[None,None,1,2,3,4,5,8]
titles=['Loupedeck CT at a glance','Dials, wheel and keys','Status','Charts','Windows','Edit','Gaming mode','Tiling mode']
targets=['overview','controls','status','charts','windows','edit','gaming','tiling']
labels=[(str(n)+'   ' if n else '')+name.title() for n,name in zip(buttons,targets)]
def col(x):return HexColor(x)
def rect(x,y,w,h,color,r=0):
    c.setFillColor(col(color))
    if r: c.roundRect(x,H-y-h,w,h,r,stroke=0,fill=1)
    else: c.rect(x,H-y-h,w,h,fill=1,stroke=0)
def dot(x,y,r,color):
    c.setFillColor(col(color));c.circle(x,H-y,r,stroke=0,fill=1)
def rule(x,y,x1,y1,color=line,w=0.65):
    c.setStrokeColor(col(color));c.setLineWidth(w)
    c.line(x,H-y,x1,H-y1)
def tx(x,y,s,sz=11,font='R',color=ink,al='l',limit=None):
    width=fm.stringWidth(s,font,sz)
    if limit and width>limit+0.1: print('Wide',round(width,1),'vs',limit,s)
    c.setFont(font,sz);c.setFillColor(col(color))
    if al=='r':x-=width
    elif al=='c':x-=width/2
    c.drawString(x,H-y,s)
def lines(x,y,ls,sz=11,step=15,color=gray,limit=360):
    for i,s in enumerate(ls):tx(x,y+i*step,s,sz,'R',color,limit=limit)
def cap(x,y,s): tx(x,y,s,10,'B',teal)
def link(i,x,y,w,h):
    c.linkRect('',targets[i],(x,H-y-h,x+w,H-y),relative=0,thickness=0)
def img(name,x,y,w,ratio=.75):
    c.drawImage(str(D/(name+'.png')),x,H-y-w*ratio,w,w*ratio,mask='auto')
def screen(name,x,y,w):
    rect(x-4,y-4,w+8,w*.75+8,'#080D16',7)
    img(name,x,y,w)
def chev(x,y,color=blue):
    rule(x-3,y-4,x+1,y,color,1.5);rule(x+1,y,x-3,y+4,color,1.5)
def number(x,y,n,r=11,color=blue,fg=white):
    dot(x,y,r,color);tx(x,y+r*.38,str(n),r*1.11,'B',fg,'c')
def header(i,sub):
    global idx
    idx=i
    c.bookmarkPage(targets[i],fit="Fit")
    c.addOutlineEntry(labels[i].replace('   ','  '),targets[i],level=0)
    rect(0,0,W,45,navy)
    for r in range(3):
        for j in range(4):rect(M+j*6.8,14+r*6.6,5,4.9,mint if j<2 and r==0 else '#91C9E9',1)
    tx(M+36,28,'Loupedeck CT',15,'B',white)
    link(0,25,5,157,34)
    edges=[200,278,359,435,514,608,673,750,R+5]
    for j,s in enumerate(labels):
        l,h=edges[j:j+2]
        if j==i:
            rect(l+5,42,h-l-10,3,mint)
        tx((l+h)/2,27,s,11,'B' if i==j else 'S',mint if j==i else '#D9E7F1','c')
        link(j,l,4,h-l,40)
    x=M
    if i>1:
        number(M+16,77,buttons[i],16,blue)
        x+=44
    tx(x,87,titles[i],29,'B')
    tx(M,111,sub,12.5,'R',gray,limit=R-M)
def foot(hint):
    rule(M,552,R,552)
    tx(M,573,hint,10,'S',muted,limit=565)
    tx(R-85,573,'Overview',10.4,'B',teal,'r')
    link(0,R-150,554,76,30)
    rule(R-69,562,R-69,576,line)
    tx(R,573,f'{idx+1:02}  /  {len(buttons):02}',10.5,'S',gray,'r')
    c.showPage()
def key(action):
    names={'PGUP':'Page Up','PGDN':'Page Down','ESC':'Esc','PLUS':'+','MINUS':'-'}
    return ' + '.join(names.get(k,k.title()) for k in catalog[action]['keys'].split('+'))
def little(x,y,heading,body,maxw=368):
    tx(x,y,heading,12,'B',ink,limit=maxw)
    lines(x,y+16,body,11.1,15,limit=maxw)
def quickrow(x,y,n,title,details):
    number(x+12,y,n,11,blue)
    tx(x+35,y-1,title,13.7,'B')
    tx(x+35,y+14,details,10.9,'R',gray,limit=284)
    chev(R-7,y+3)
    link(n+1,x,y-17,R-x,39)
def table_head(x,y,width,cols):
    rule(x,y+9,x+width,y+9,teal,1.1)
    for a,label in cols:cap(x+a,y,label)

header(0,'Press a round button to choose a page or run a shortcut. The active page button lights up white.')
img('device',24,137,434,648/742)
# The diagram mirrors the controls and links within the guide.
for i,n in enumerate(buttons):
    if n: link(i,24+434*(34+87.14*(n-1))/742,137+434*356/742,38,38)
for a in [38,643]:link(1,24+434*a/742,177,36,155)
link(1,178,379,122,125)
x=477
cap(x,145,'PAGES   /   BUTTONS 1 TO 4')
rule(x,154,R,154,teal,1.1)
for j,(title,description) in enumerate([
('Status','Check live readings and inspect a device.'),
('Charts','Open graphs on the PC. Press 2 to switch views.'),
('Windows','Arrange windows, open Settings and snip.'),
('Edit','Copy, paste and move through a document.')]):
    quickrow(x,176+43*j,j+1,title,description)
    if j<3: rule(x+34,197+43*j,R,197+43*j)
cap(x,353,'MODES AND SHORTCUTS   /   BUTTONS 5 TO 8')
rule(x,362,R,362,teal,1.1)
for j,(s,shortcut,cl) in enumerate([
    ('Gaming mode','FPS and hardware','#90D2FF'),
    ('Next audio output','Cycle devices','#C8A5FF'),
    ('Task Manager',key('task-manager'),'#65DFB5'),
    ('Tiling mode','Tile / restore','#FF99B5')]):
    y=384+31*j
    number(x+12,y,j+5,10,cl,navy)
    tx(x+34,y+4,s,11.9,'S')
    tx(R-4,y+4,shortcut,10.7,'S',muted,'r')
    if j+5 in buttons:link(buttons.index(j+5),x,y-12,R-x,26)
    if j<3:rule(x+34,y+15.5,R,y+15.5)
tx(x,519,'Dials, wheel and keys',12,'B',teal)
chev(x+136,515,teal)
link(1,x-3,501,164,28)
tx(241,530,'Press the bottom-right dial for help on the CT.',11,'S',gray,'c')
foot('Click a tab, a page name or buttons 1 to 5 and 8 in the diagram. The readings are examples.')

header(1,'These are the normal controls. When button 8 glows green, use the Tiling tab for the alternate shortcuts.')
def dial_table(x,title,rows):
    tx(x,148,title,16,'B')
    table_head(x,171,371,[(0,'POSITION'),(72,'TURN LEFT / RIGHT'),(251,'PRESS')])
    for j,(position,turn,press) in enumerate(rows):
        y=201+27*j
        tx(x,y,position,11.4,'S')
        tx(x+72,y,turn,11.4,'R',gray,limit=173)
        tx(x+251,y,press,11.4,'S',ink,limit=120)
        rule(x,y+9,x+371,y+9)
dial_table(M,'Left dials',[('Top','Dim / brighten main display','Night Light'),('Middle','Zoom out / in','Reset (Ctrl + 0)'),('Bottom','Previous / next tab','New tab (Ctrl + T)')])
dial_table(R-371,'Right dials',[('Top','Go back / forward','Reopen closed tab'),('Middle','Previous / next track','Play / pause'),('Bottom','Scroll up / down','Button guide')])
rect(M,281,R-M,47,pale,6)
tx(M+14,301,'Center wheel',12.4,'B',teal)
tx(M+14,316,'Volume',10.6,'S',teal)
tx(M+139,300,'Turn to adjust volume by 2 percentage points per step. Tap the center to mute or unmute.',11.5,'S',ink)
tx(M+139,316,'In Gaming mode the wheel returns to FPS after you adjust the volume.',10.9,'R',gray)
tx(M,358,'Keys around the wheel',16,'B')
for x,entries in [(M,[
('Home (O)','Toggle the PC dashboard.'),
('Enter','Confirm or start a new line.'),
('Undo','Undo the last edit (Ctrl + Z).'),
('Save','Save your work (Ctrl + S).'),
('Keyboard','Switch to Edit and back.')]), (M+272,[
('A / B','Move up / down.'),
('C / D','Move left / right.'),
('E','Send Esc or leave a detail view.'),
('Left Fn','Go to the previous page.'),
('Right Fn','Go to the next page.')])]:
    for j,(keyname,desc) in enumerate(entries):
        y=386+26*j
        tx(x,y,keyname,11.1,'B',ink)
        tx(x+68,y,desc,10.9,'R',gray,limit=187)
        rule(x,y+8,x+249,y+8)
screen('guide',R-215,350,210)
tx(R-110,533,'Tap the screen to dismiss the guide.',10.4,'S',gray,'c')
tx(M,526,'Press E to close the guide. Fn cycles pages 1 to 4. Use button 5 to start Gaming mode.',10.7,'S',teal,limit=524)
foot('Browser tabs     Ctrl + Tab moves forward. Ctrl + Shift + Tab moves back. Ctrl + Shift + T reopens a closed tab.')
def duo(title1,image1,title2,image2):
    for x,t,n in [(M,title1,image1),(R-371,title2,image2)]:
        tx(x+14,145,t,14.2,'B',ink,limit=354)
        screen(n,x+15,160,340)
    rule(W/2,133,W/2,532,line)

header(2,'Tap either square in a pair for details on the CT. Tap the touchscreen again, press E or press 1 to go back.')
duo('Six pairs of live readings','status','After tapping P2 or T500','drives')
a=M+14;b=R-357
little(a,447,'CPU and GPU',['Each pair shows load and temperature. Tap for clock','speed in GHz and power in watts.'])
little(a,502,'RAM and VRAM',['Read the percentage in use and the amount in GB.','Tap to see free space and total capacity.'])
little(b,447,'Storage',['P2 and T500 show the two NVMe temperatures. Tap','either to see activity and temperature for all four SSDs.'])
little(b,502,'Network',['Down shows downloads. Up shows uploads. Tap to see','each direction with its transfer rate and unit.'])
foot('The P2 is your Windows drive (C:). The T500 has no drive letter. A dash means a reading is unavailable.')

header(3,'Tap a reading or its graph to open a chart on your PC. Tap the pair again to close it. Press 2 to switch views.')
duo('View 1/2     CPU, GPU and memory','charts-one','View 2/2     Storage, combined charts and network','charts-two')
little(a,447,'Read a pair',['The left square shows the current value. The right','square plots the last 60 samples, about one minute.'])
dot(a+4.8,498,4.3,'#129981')
little(a+16,502,'An open chart',['A green dot marks an open chart, like CPU Load here.','Drag a chart window to save its new position.'],340)
little(b,447,'Disk Busy and Disk Temp',['The previews show the busiest and hottest drives. Open','either chart to compare all four drives individually.'])
little(b,502,'Arrange and Close All',['Arrange groups charts on the primary monitor.','Close All closes only Hardware Bar charts in both views.'])
foot('On combined graphs, blue is CPU, purple is GPU and gold is storage. Network uses green for down and gold for up.')

def shortcut_table(rows,start,step):
    x=414
    table_head(x,start,R-x,[(0,'TILE'),(96,'WHAT IT DOES'),(280,'SHORTCUT')])
    for j,(id,t,description) in enumerate(rows):
        y=start+31+step*j
        tx(x,y,t,11.6,'B',ink,limit=90)
        tx(x+96,y,description,11.25,'R',gray,limit=179)
        tx(x+280,y,key(id),11.0,'S',blue,limit=115)
        rule(x,y+step*.36,x+(R-x),y+step*.36)
def demo(heading,first,second):
    tx(M,445,heading,15.6,'B')
    for n,txt in [(1,first),(2,second)]:
        number(M+10,469+(n-1)*37,n,9,pale,teal)
        lines(M+29,473+(n-1)*37,txt,11.4,15,gray,318)
def single_screen(name):
    screen(name,M+4,146,343)
def tip(x,y,title,rows):
    rect(x,y,R-x,66,pale,6)
    tx(x+14,y+18,title,11.4,'B',teal)
    lines(x+14,y+36,rows,11.05,15,ink,R-x-24)
header(4,'Select the window you want to control first. On a wide tile, tapping the icon or the label runs the same shortcut.')
single_screen('windows')
shortcut_table([
('snap-left','Left','Snap to the left side'),
('maximize','Max','Maximize the window'),
('restore','Restore','Restore or minimize'),
('snap-right','Right','Snap to the right side'),
('task-view','Task view','See open windows'),
('desktop','Show desktop','Hide or restore windows'),
('explorer','Files','Open File Explorer'),
('settings','Settings','Open Windows Settings'),
('search','Search','Open Windows Search'),
('snip','Snip','Capture a screen region')],151,28.5)
demo('Put two windows side by side',['Select your first window and tap Left.'],['Choose the second window in Snap Assist,','or select it yourself and tap Right.'])
tip(414,465,'What Restore does',['Restore sends Win + Down. From a maximized window, one','tap restores its size. A second tap can minimize it.'])
foot('When button 8 glows green, button 3 opens the tiling controls. Snip is still available there.')
header(5,'Click in the document or text field first. Press the keyboard key to switch between Edit and your previous page.')
single_screen('edit')
shortcut_table([
('copy','Copy','Copy the selection'),
('paste','Paste','Paste from the clipboard'),
('select','Select All','Select all content'),
('clipboard','Clipboard','Open clipboard history'),
('find','Find','Search within the app'),
('redo','Redo','Redo the last undone edit'),
('top','Top','Go to the beginning'),
('page-up','Pg Up','Move up one page'),
('page-down','Pg Dn','Move down one page'),
('bottom','Bottom','Go to the end')],151,28.5)
demo('Copy text between tabs',['Select the text, press 4 and tap Copy.'],['Turn the bottom-left dial to the destination tab.','Click in the text field and tap Paste.'])
tip(414,465,'Paste an earlier item',['Tap Clipboard, then choose a saved item. Windows may ask','you to enable clipboard history the first time.'])
foot('Undo and Save are physical keys. Release Ctrl, Shift, Alt and Win before using shortcuts or scrolling.')
header(6,'Focus your game and press 5. Press 5 again to return to your previous page, or choose a page with buttons 1 to 4.')
single_screen('gaming')
dot(M+57,479,54,navy)
c.saveState()
cut=c.beginPath()
cut.circle(M+57,H-479,53)
c.clipPath(cut,stroke=0,fill=0)
img('gaming-wheel',M+4,426,106,1)
c.restoreState()
little(M+122,440,'Watch the wheel',[
    'Flight Simulator uses a 60 FPS target.',
    'Other games use your display refresh',
    'rate (120 Hz here). Turn for volume or',
    'tap the center to mute. The FPS gauge',
    'returns after a moment.'],235)
x=414
cap(x,147,'TAP EITHER SQUARE IN A PAIR FOR DETAILS')
rule(x,156,R,156,teal,1.1)
for j,(label,body) in enumerate([
    ('FPS and 1% low', ['See average FPS and lows over the last minute. The 1% and 0.1%',
                        'lows show a dash until 100 and 1,000 frames have arrived.']),
    ('Frame time and hitches', ['Tap for 24 seconds of history. Gold marks the 16.7 ms budget at',
                              '60 FPS. Pink marks pauses of at least 50 ms that exceed twice',
                              'the recent median. A run of slow frames counts as one hitch.']),
    ('GPU load and temperature', ['Check graphics clock speed, fan speed, temperature and power.']),
    ('CPU load and temperature', ['Load stays within 0–100%. Tap for clock speed, watts and core loads.']),
    ('VRAM and RAM', ['The VRAM meter turns amber at 80% and pink at 90%. Tap to',
                     'compare used, free and total graphics and system memory.']),
    ('GPU and CPU power', ['See current watts and peaks since entering Gaming or resetting.'])]):
    little(x,[178,232,301,341,381,435][j],label,body,390)
tip(x,467,'After loading, tap FPS or 1% LOW',[
    'Tap RESET in the third square of the top row. CLEARED confirms',
    'that frame history and power peaks have restarted. Tap Back.'])
foot('Tap Back or press E to leave details. While tiling, button 5 toggles Solo. Press 8 to exit tiling first.')
header(7,'Focus an app and press 8. Windows tile on its monitor and button 8 lights up green. Press 8 again to restore.')
tx(M,146,'Page 3 while tiling is active',15,'B')
rect(M,161,396,221,navy,8)
img('tiling',M+4,165,388,270/492)
little(M,409,'Tap a layout in the top row',[
    'Center gives the main app the middle of the screen. Stack puts',
    'it on the left. With two apps, both use a 60/40 split. Grid and',
    'Columns share the available space more evenly.'],395)
little(M,489,'Work with one app',[
    'Float releases the focused app. Select it and tap Rejoin to bring',
    'it back. Re-fit rearranges the tiles after a manual move.'],395)
x=458
table_head(x,145,R-x,[(0,'BUTTON'),(114,'ACTION WHILE TILING')])
for j,(k,s) in enumerate([
    ('5','Toggle Solo for the focused app'),
    ('6','Switch audio output as usual'),
    ('7','Make the focused app the main tile'),
    ('8','Restore windows and exit tiling'),
    ('A / B / C / D','Focus up / down / left / right'),
    ('Fn + A / B / C / D','Swap tiles in that direction'),
    ('E or Balance','Reset the sizes and gaps')]):
    y=173+j*21
    tx(x,y,k,11.1,'B',limit=112)
    tx(x+114,y,s,11.1,'R',gray,limit=234)
    rule(x,y+8,R,y+8)
table_head(x,327,R-x,[(0,'DIAL'),(114,'TURN / PRESS')])
for j,(k,s) in enumerate([
    ('Middle left','Resize column / reset widths'),
    ('Bottom left','Resize a stacked tile / reset heights'),
    ('Top right','Cycle apps / promote to main'),
    ('Middle right','Adjust gaps / reset to 10 pixels')]):
    y=356+j*24
    tx(x,y,k,11.1,'B')
    tx(x+114,y,s,11.1,'R',gray,limit=234)
    rule(x,y+8,R,y+8)
tip(x,464,'Three ways to go back',[
    'Undo reverses a layout adjustment. Keep exits with the',
    'new positions. Button 8 restores the original positions.'])
foot('New windows join automatically. If you see Size Limit, try another layout or float an app that needs more room.')
c.save()
print(out)

