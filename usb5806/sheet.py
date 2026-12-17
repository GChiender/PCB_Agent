"""Functional single-sheet, A2 landscape schematic. Grid unit = 50 mil."""
from common import NAME, LIBNAME, uid, uuid, q, num, pair
from circuit import chip_pins, FIRST, PCTL
from functools import lru_cache

def grid(x,y):
    return pair(1.27*x,1.27*y)
def effects(size=1,extra='',bold=False):
    return f'(effects (font (size {size} {size})'+(' (bold yes)' if bold else '')+') '+extra+')'
def prop(key,val,x,y,hidden=False):
    return f'(property "{key}" {q(val)} (at {grid(x,y)} 0) '+effects(1,'(hide yes)' if hidden else '')+')'

def info(kind):
    # Signal names and electrical pin types, always in physical pin order.
    if kind=='HUB':
        rows=[]
        for n,name in enumerate(chip_pins(),1):
            typ='bidirectional'
            if name in ('VDD12','VDD33','VSS_EP'): typ='power_in'
            elif name=='NC': typ='no_connect'
            elif n==1: typ='passive'
            elif n in (3,20,21,23,24,25,67,68,65,66,73,76) or 'RX' in name: typ='input'
            elif n in (4,22,53,55,77) or 'TX' in name or name.startswith('SPEED'): typ='output'
            rows.append((name.replace('/','_'),typ))
        return rows
    if kind in ('A','B'):
        order=['VBUS','D-','D+','GND']+(['RX-','RX+','DRAIN','TX-','TX+'] if kind=='A' else
                                       ['TX-','TX+','DRAIN','RX-','RX+'])+['SHELL']
        return [(k,'power_out' if k=='VBUS' and kind=='B' else 'passive') for k in order]
    if kind in ('FEED5','FEEDIC'):
        labels=(['5V']*3 if kind=='FEED5' else ['1V2','1V2','3V3'])+['RET']*3
        sources=(1,4) if kind=='FEED5' else (1,3)
        return [(v,'power_out' if i in sources else 'passive') for i,v in enumerate(labels,1)]
    if kind=='NPTH': return []
    if kind in ('C','CP','R','ESD'): return [('~','passive'),('~','passive')]
    names,types={'SW':('IN GND EN FAULT_N ILIM OUT','power_in power_in input open_collector output power_out'),
        'SUP':('RESET_N GND MR_N CT SENSE VDD','open_collector power_in input passive input power_in'),
        'SCHMITT':('NC A GND Y VCC','no_connect input power_in output power_in'),
        'XO':('OE GND OUT VDD','input power_in output power_in')}[kind]
    return list(zip(names.split(),types.split(),strict=True))

def graphic(kind):
    style='(stroke (width 0.22) (type default)) (fill (type none))'
    def path(*points):
        return '(polyline (pts '+' '.join('(xy '+grid(x,y)+')' for x,y in points)+') '+style+')'
    if kind=='R': return [path((-2,-.75),(-2,.75),(2,.75),(2,-.75),(-2,-.75))]
    if kind in ('C','CP'):
        lines=[path((x,-1),(x,1)) for x in (-.45,.45)]
        if kind=='CP': lines.extend([path((-2,.8),(-1,.8)),path((-1.5,.3),(-1.5,1.3))])
        return lines
    if kind=='ESD':
        # Cathode at pin 1 (the I/O line), anode at pin 2 (ground).
        return [path((1.3,1),(1.3,-1),(-1.3,0),(1.3,1)),
                path((-1.85,-1),(-1.3,-1),(-1.3,1),(-.75,1))]
    if kind=='NPTH':
        return [f'(circle (center 0 0) (radius 2) {style})']
    return []

@lru_cache(None)
def layout(kind):
    pins=info(kind)
    items=graphic(kind)
    place={}
    if not pins: return items,place,2
    if len(pins)==2:
        ll={'R':3,'C':4.55,'CP':4.55,'ESD':3.7}[kind]
        place={1:(-5,0,ll),2:(5,0,ll)}
        return items,place,1.1
    step=3
    if kind=='HUB':
        seq=[n+d for n in FIRST for d in (0,1,2,3,5,6)]
        left=seq+list(PCTL)+[24,25,21]
        right=[n for n in range(1,102) if n not in left]
        w=26
    else:
        n=(len(pins)+1)//2
        left=list(range(1,n+1))
        right=list(range(n+1,len(pins)+1))
        if kind in ('SW','SUP','SCHMITT','XO'): right.reverse()
        w=7
    h=(step*(max(len(left),len(right))-1)+1)//2+2
    for sign,indices in [(-1,left),(1,right)]:
        for row,i in enumerate(indices):
            place[i]=(sign*(w+3),h-2-row*step,3)
    items.append(f'(rectangle (start {grid(-w,h)}) (end {grid(w,-h)}) '
                 '(stroke (width 0.254) (type default)) (fill (type background)))')
    if kind=='HUB':
        for row in range(6,49,6):
            y=h-.5-step*row
            items.append(f'(polyline (pts (xy {grid(-w,y)}) (xy {grid(-4,y)})) '
                         '(stroke (width 0.13) (type default)) (fill (type none)))')
    return items,place,h

def definition(kind,prefix):
    body,place,h=layout(kind)
    tag={'C':'C','CP':'C','R':'R','ESD':'D','B':'J','A':'J','FEED5':'J','FEEDIC':'J','NPTH':'H','XO':'Y'}.get(kind,'U')
    hidden='(pin_numbers (hide yes))' if len(place)==2 else ''
    items=[f'(symbol "{prefix}{kind}" {hidden} (pin_names (offset 0.8)) (in_bom yes) (on_board yes)',
           prop('Reference',tag,0,h+2),prop('Value',kind,0,-h-2),
           prop('Footprint','',0,0,True),prop('Datasheet','',0,0,True),
           f'(symbol "{kind}_0_1" '+' '.join(body)+')']
    if place:
        items.append(f'(symbol "{kind}_1_1"')
        for i,(name,typ) in enumerate(info(kind),1):
            x,y,l=place[i]
            items.append(f'(pin {typ} line (at {grid(x,y)} {180 if x>0 else 0}) (length {num(l*1.27)}) '
                         f'(name {q(name)} {effects(.92)}) (number "{i}" {effects(.9)}))')
        items.append(')')
    return '\n  '.join(items)+')'

def defs(b,prefix):
    return '\n'.join(definition(k,prefix) for k in sorted(set(p['kind'] for p in b.parts.values())))
def symbols(b):
    return '(kicad_symbol_lib (version 20231120) (generator "HubLab")\n'+defs(b,'')+'\n)'

def instance(b,ref,x,y):
    p=b.parts[ref]
    k=p['kind']
    _,place,h=layout(k)
    if len(place)!=len(p['nets']): raise ValueError(ref)
    a=1.91 if len(place)==2 else h+1.85
    refpos=prop('Reference',ref,x,y-a)
    valpos=prop('Value',p['value'],x,y+a)
    items=[f'(symbol (lib_id "{LIBNAME}:{k}") (at {grid(x,y)} 0) (unit 1) '
           f'(in_bom yes) (on_board yes) (dnp no) {uuid(ref)}',refpos,valpos,
           prop('Footprint',LIBNAME+':'+p['fp'],x,y,True),prop('Datasheet','',x,y,True),
           prop('Function',p['role'],x,y,True)]
    wires=[]
    for n,(dx,dy,_) in place.items():
        items.append(f'(pin "{n}" {uuid(ref,"pin",n)})')
        net=p['nets'][n-1]
        start=grid(x+dx,y-dy)
        if net is None:
            wires.append(f'(no_connect (at {start}) {uuid(ref,"nc",n)})')
            continue
        end=grid(x+dx+(2 if dx>0 else -2),y-dy)
        wires.append(f'(wire (pts (xy {start}) (xy {end})) (stroke (width 0) (type default)) {uuid(ref,"w",n)})')
        justify='left' if dx>0 else 'right'
        wires.append(f'(global_label {q(net)} (shape passive) (at {end} {0 if dx>0 else 180}) '
                     +effects(1,f'(justify {justify})')+f' {uuid(ref,"label",n)})')
    items.append(f'(instances (project "{NAME}" (path "/{uid("root")}" (reference "{ref}") (unit 1)))))')
    return '\n'.join(wires+items)

def render(b):
    doc=['(kicad_sch (version 20231120) (generator "HubLab")',
         f'{uuid("root")} (paper "A2")',
         '(title_block (title "USB5806  /  Six-port laboratory hub") (date "2026-12-17") (rev "A") '
         '(company "PCB Agent  /  engineering study") (comment 1 "For review only. Not released for fabrication."))',
         '(lib_symbols\n'+defs(b,LIBNAME+':')+')']
    placed=set()
    def part(ref,x,y):
        if ref in placed: raise ValueError('duplicate '+ref)
        placed.add(ref)
        doc.append(instance(b,ref,x,y))
    def line(x1,y1,x2,y2):
        doc.append(f'(polyline (pts (xy {grid(x1,y1)}) (xy {grid(x2,y2)})) '
                   f'(stroke (width 0.18) (type default)) (fill (type none)) {uuid("line",x1,y1,x2,y2)})')
    def label(x,y,title,size=1.42,bold=False):
        doc.append(f'(text {q(title)} (exclude_from_sim no) (at {grid(x,y)} 0) '
                   +effects(size,'(justify left)',bold)+f' {uuid("note",x,y,title)})')
    def frame(x,y,w,h,title):
        for k,l,m,n in ((0,0,w,0),(0,h,w,h),(0,0,0,h),(w,0,w,h),(0,7,w,7)):
            line(x+k,y+l,x+m,y+n)
        label(x+3,y+3.7,title,1.9,True)
    label(16,18,'USB5806   /   01 + 06   |   SUPERSPEED HUB',3.4,True)
    label(218,18,'GEN 1     /     TYPE B TO SIX TYPE A     /     EXTERNAL RAILS     /     LAB USE ONLY',1.75)
    frame(16,26,101,170,'01    HUB    /    KD-100   +   EXPOSED PAD')
    part('U1',66,114)
    centers=[161,244,327,410]
    for i in range(7):
        x=centers[i%4]
        y=26+(i//4)*86
        title='HOST   /   TYPE B   +   SENSE' if not i else f'PORT {i}   /   TYPE A   +   SWITCH {i}'
        frame(x-40,y,81,84,title)
        part('J'+str(1+i),x-18,y+23)
        if not i: part('R13',x-20,y+37)
        for s in range(2): part('C'+str(100+i*2+s),x+20,y+12+7*s)
        part('U'+str(i+1 if i else 10),x+20,y+33)
        for idx in range(6):
            part('D'+str(1+i*6+idx),x-20,y+44+7*idx)
        more=[f'R{30+i}',f'C{60+i}']+([f'R{20+i}',f'C{40+i}',f'C{50+i}'] if i else ['C20','R11','R12','C21'])
        for idx,ref in enumerate(more):
            part(ref,x+20,y+44+7*idx)
        if i: label(x+5,y+79,'EN + FAULT_N    /    NO EXTERNAL PULL-UP',1.04)
    frame(370,112,81,84,'READOUT   /   SIGNAL CONVENTIONS')
    for j,line_ in enumerate([
        'UP = J1, facing the host.  P1...P6 = J2...J7.',
        'Signal suffixes P and N refer to hub polarity.',
        'J1 inverts the polarity of each SS pair.',
        'TX_P to 5 (TX-), TX_N to 6 (TX+).',
        'RX_P to 8 (RX-), RX_N to 9 (RX+).',
        'D+ always reaches pin 3. D- reaches pin 2.',
        'TX_IC nets end at 100 nF blocking capacitors.',
        'Pin 101 denotes the grounded thermal pad.',
        'J8 and J9 take fixed, soldered power harnesses.',
        'The bulk capacitors require binning and testing.',
        'No PD, charging, external SPI or port remapping.',
        'Check silicon stepping before any substitution.']):
        label(373,125+j*5.9,line_,1.21)
    frame(16,199,101,87,'02    LOCAL BYPASS   /   100 nF AT EACH SUPPLY PIN')
    for j in range(19):
        x=41+(j//10)*50
        y=212+(j%10)*7
        part(f'C{1+j}',x,y)
        label(x+16,y,b.parts[f'C{1+j}']['role'],.98)
    frame(121,199,81,87,'03   /   DEFAULTS + STRAPS')
    for j in range(10): part(f'R{1+j}',141+(j//5)*40,212+(j%5)*8)
    for j,s in enumerate(['CONFIG1   /   I2C master, bus unused','No BC. All six sockets are removable.',
                          'ATTACH[0...3] held high for legacy sockets.',
                          'FLEX_CMD low. TESTEN tied to GND.','No external ROM or custom OTP.']):
        label(124,253+6.1*j,s,1.24)
    frame(204,199,81,87,'04   /   STARTUP AND REFERENCE')
    for j,ref in enumerate(('U8','U9','Y1')):
        y=218+j*25
        part(ref,224,y)
        part(f'C{22+j}',264,y)
        label(249,y+7,['SENSE   /   1.20 V','SENSE   /   3.30 V','25 MHz   /   XTALO NC'][j],1.20)
    frame(287,199,81,87,'05   /   POWER INPUT AND RESERVOIRS')
    part('J8',307,214)
    part('J9',307,232)
    for i in range(7): part(f'C{25+i}',347,211+i*8)
    for j,s in enumerate(['J8   /   1...3   5 V','J9   /   1, 2     1.20 V',
                          'J9   /   3         3.30 V','BOTH   /   4...6   GND']):
        label(290,244+5*j,s,1.16)
    label(290,274,'Sequence 1.20 V before or with 3.30 V.',1.22)
    label(290,280,'Stabilize the clock before releasing reset.',1.22)
    frame(370,199,81,87,'06   /   MECHANICAL + REVIEW')
    for j in range(4): part(f'H{1+j}',381+j*19,216)
    for j,s in enumerate(['128 x 130 mm   /   1.20 mm nominal   /   2S4P',
                         'L1  high speed     L2  GND       L3  1.2 V',
                         'L4  5 V + 3.3 V    L5  GND       L6  control + USB2',
                         'No upstream VBUS connection to the output rail.',
                         'Check harness pinout, creepage and thermal limits.',
                         'Confirm stackup, coupon and via process with fab.',
                         'Require SI, compliance, power and hot-plug tests.',
                         'ENGINEERING SAMPLE    /    NO RELEASE']):
        label(373,232+j*6.4,s,1.17,j==7)
    label(17,294,'DESIGN BASIS    /    DS00002236E     +     AN26.2     +     DS00004190A (C cross-check only)',1.50,True)
    label(17,301,'External rails enter on J8 and J9. Supervisor outputs share RESET_N. Host VBUS drives a partial-power-down Schmitt input.',1.35)
    label(17,307,'Documentation includes the complete pin/source audit, controlled inversions, electrical limits and bench acceptance plan.',1.35)
    if placed!=set(b.parts): raise ValueError(set(b.parts)-placed)
    return '\n'.join(doc+['(sheet_instances (path "/" (page "1")))',')'])
