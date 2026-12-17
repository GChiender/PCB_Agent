"""Deterministic KiCad project generation. Standard-library-only, including on Windows."""
import io,csv,sys,json,platform
from pathlib import Path
from common import NAME,LIBNAME,uid,uuid,num,q,pair,jsonout,textout
from geometry import WIDTH,HEIGHT,MID,STACK,THICKNESS,LIB,plus
from placement import fixed
from circuit import ROOT
import sheet

LAYERS='''(layers
 (0 "F.Cu" signal) (4 "In1.Cu" power) (6 "In2.Cu" power)
 (8 "In3.Cu" power) (10 "In4.Cu" power) (2 "B.Cu" signal)
 (5 "F.SilkS" user "F.Silkscreen") (7 "B.SilkS" user "B.Silkscreen")
 (13 "F.Paste" user) (15 "B.Paste" user)
 (1 "F.Mask" user) (3 "B.Mask" user) (25 "Edge.Cuts" user)
 (31 "F.CrtYd" user "F.Courtyard") (29 "B.CrtYd" user "B.Courtyard")
 (35 "F.Fab" user) (33 "B.Fab" user))'''
def coord(z):
    return pair(*plus(z,MID))

def stackup():
    a=['(stackup','(layer "F.SilkS" (type "Top Silk Screen"))','(layer "F.Paste" (type "Top Solder Paste"))',
       '(layer "F.Mask" (type "Top Solder Mask") (thickness 0.012) (material "Solder Mask") (epsilon_r 3.5))']
    for i,(k,h) in enumerate(STACK):
        if i%2==0:
            a.append(f'(layer "{k}" (type "copper") (thickness {num(h)}))')
        else:
            a.append(f'(layer "dielectric {(i+1)//2}" (type "{k}") (thickness {num(h)}) '
                     '(material "FR4") (epsilon_r 4.1) (loss_tangent 0.018))')
    a+=['(layer "B.Mask" (type "Bottom Solder Mask") (thickness 0.012) (material "Solder Mask") (epsilon_r 3.5))',
        '(layer "B.Paste" (type "Bottom Solder Paste"))','(layer "B.SilkS" (type "Bottom Silk Screen"))',
        '(copper_finish "ENIG") (dielectric_constraints yes))']
    return '\n'.join(a)

def control(b):
    paths=json.loads((ROOT/'data'/'controls.json').read_text())
    for net,pts in paths:
        z=[pts[0][1]]
        l=0
        for k,p in pts[1:]:
            if k!=l:
                if p!=z[-1]: raise ValueError('discontinuous via')
                b.trace(net,'FB'[l],.15,z,'control')
                b.via(net,p,.50,.25,'control')
                z=[p]
                l=k
            else: z.append(p)
        if l: raise ValueError('incomplete surface')
        b.trace(net,'F',.15,z,'control')

def build():
    b=fixed()
    control(b)
    for text,z,h in [
        ('USB5806',(41,-39.5),3.3),('SIX PORT HUB    /    5 Gb/s',(41,-34.3),1.05),
        ('2S4P    +    REV A',(41,-29.6),1.02),('LAB STUDY    /    DO NOT FAB',(41,-25),.87),
        ('1V2 FIRST   /   3V3 SECOND',(44,23),.92),('EXTERNAL SUPPLY ONLY',(44,26),.92),
        ('REF 25M',(-16,-7.8),.78),('U1',(7.8,-8.65),.98)]:
        b.label(text,z,h)
    for i in range(4):
        t=b.parts['H'+str(i+1)]['z']
        b.label('M3',(t[0],t[1]+(-4.6 if t[1]>0 else 4.6)),.82)
    b.label('USB5806    /    PROTOTYPE    /    1.20 mm    +    6 LAYERS',(12,-34),1.25,0,'B.SilkS')
    return b

def netname(b,ref,n):
    net=b.net(ref,n)
    if net is None:
        pin=sheet.info(b.parts[ref]['kind'])[n-1][0]
        return f'unconnected-({ref}-{pin}-Pad{n})'
    return net

def properties(ref,value,side,a,bounds):
    x1,y1,x2,y2=bounds
    mirror='(justify mirror)' if side=='B' else ''
    size=max(.28,min(.8,(x2-x1)/max(len(ref),2)*.78,(y2-y1)*.64))
    pos=pair((x1+x2)/2,(y1+y2)/2)
    def field(name,val,y,hide=''):
        return (f'(property "{name}" {q(val)} (at {pos if y==0 else pair(0,y)} {a}) '
                f'(layer "{side}.Fab") {hide} {uuid(ref,"field",name)} '
                f'(effects (font (size {num(size)} {num(size)}) (thickness {num(size*.16)})) {mirror}))')
    return [field('Reference',ref,0),field('Value',value,y2+1.0,'(hide yes)')]

def footprint(fp,ref=None,b=None,ids=None):
    lib=LIB[fp]
    instance=ref is not None
    key=ref or fp
    p=b.parts[ref] if instance else {}
    l,a=p.get('layer','F'),p.get('angle',0)
    name=LIBNAME+':'+fp if instance else fp
    lines=[f'(footprint "{name}"']
    if not instance: lines.append('(version 20241229) (generator "HubLab")')
    lines.append(f'(layer "{l}.Cu")')
    if instance:
        lines.append(f'{uuid(ref,"fp")} (at {coord(p["z"])} {a})')
    lines+=properties(ref or 'REF**',p.get('value',fp),l,a,lib['body'])
    if instance:
        lines.append(f'(path "/{uid(ref)}") (sheetfile "{NAME}.kicad_sch")')
    smd=not any(t[5] for t in lib['pads'])
    lines.append('(attr '+('smd' if smd else 'through_hole')+')')
    def rect(layer,x1,y1,x2,y2,width,idx):
        lines.append(f'(fp_rect (start {pair(x1,y1)}) (end {pair(x2,y2)}) '
                     f'(stroke (width {width}) (type default)) (fill no) (layer "{l}.{layer}") {uuid(key,idx)})')
    x1,y1,x2,y2=lib['body']
    rect('Fab',x1,y1,x2,y2,.08,'body')
    for n,x,y,w,h,*_ in lib['pads']:
        x1=min(x1,x-w/2);y1=min(y1,y-h/2)
        x2=max(x2,x+w/2);y2=max(y2,y+h/2)
    gap=.075 if smd else .15
    rect('CrtYd',x1-gap,y1-gap,x2+gap,y2+gap,.05,'courtyard')
    def dot(x,y,r):
        lines.append(f'(fp_circle (center {pair(x,y)}) (end {pair(x+r,y)}) '
                     f'(stroke (width 0.10) (type default)) (fill solid) (layer "{l}.SilkS") {uuid(key,"mark")})')
    if fp=='VQFN100_KD': dot(-6.82,-5.16,.17)
    if fp=='E63': dot(-2.04,-2.78,.24)
    if fp in ('DBV6','DBV5'): dot(-1.30,-1.73,.13)
    if fp=='ASE3225': dot(-1.05,1.79,.14)
    if fp=='SCN6K': dot(7.83,0,.24)
    for i,(n,x,y,w,h,dx,dy) in enumerate(lib['pads']):
        shape='circle' if w==h else 'oval'
        typ='thru_hole' if n else 'np_thru_hole'
        if not dx:
            shape='rect' if fp=='VQFN100_KD' else 'roundrect'
            typ='smd'
        lines.append(f'(pad "{n or ""}" {typ} {shape} (at {pair(x,y)} {a}) (size {pair(w,h)})')
        if dx:
            drill=num(dx) if dx==dy else 'oval '+pair(dx,dy)
            lines.append(f'(drill {drill}) (layers "*.Cu" "*.Mask") (remove_unused_layers no)')
        else:
            paste=f'"{l}.Paste"' if n!=101 else ''
            lines.append(f'(layers "{l}.Cu" "{l}.Mask" {paste})')
        if shape=='roundrect': lines.append('(roundrect_rratio 0.12)')
        if instance and n:
            net=netname(b,ref,n)
            pin,typ=sheet.info(p['kind'])[n-1]
            if b.net(ref,n) is None and typ!='no_connect': typ+='+no_connect'
            lines.append(f'(net {ids[net]} {q(net)}) (pinfunction {q(pin)}) (pintype {q(typ)})')
        lines.append(uuid(key,"pad",i)+')')
    if fp=='VQFN100_KD':
        # Windowed stencil approx. 55%. Requires capped + filled thermal vias.
        for i in range(6):
            for j in range(6):
                lines.append(f'(pad "" smd rect (at {pair((i-2.5)*1.31,(j-2.5)*1.31)} {a}) '
                             f'(size 1 1) (layers "F.Paste") {uuid(key,"paste",i,j)})')
    if fp!='Mount_M3':
        lines.append('(model "${KIPRJMOD}/models/'+fp+'.step" (offset (xyz 0 0 0)) '
                     '(scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))')
    return '\n '.join(lines+[')'])

def render(b):
    nets=sorted(set(netname(b,ref,n+1) for ref,p in b.parts.items() for n in range(len(p['nets']))))
    ids={n:i+1 for i,n in enumerate(nets)}
    out=['(kicad_pcb (version 20241229) (generator "HubLab")',
         f'(general (thickness {THICKNESS})) (paper "A4")',
         '(title_block (title "USB5806   /   6-port laboratory hub") (rev "A") (comment 1 "Design study only"))',
         LAYERS,'(setup '+stackup()+' (pad_to_mask_clearance 0) (allow_soldermask_bridges_in_footprints no))','(net 0 "")']
    for n,i in ids.items():
        out.append(f'(net {i} {q(n)})')
    x,y=WIDTH/2,HEIGHT/2
    out.append(f'(gr_rect (start {coord((-x,-y))}) (end {coord((x,y))}) (stroke (width 0.05) (type default)) '
               f'(fill no) (layer "Edge.Cuts") {uuid("edge")})')
    for ref,p in b.parts.items():
        out.append(footprint(p['fp'],ref,b,ids))
    for i,(net,l,w,points,tag) in enumerate(b.tracks):
        for j,(p,r) in enumerate(zip(points,points[1:])):
            out.append(f'(segment (start {coord(p)}) (end {coord(r)}) (width {num(w)}) (layer "{l}.Cu") '
                       f'(net {ids[net]}) {uuid("line",i,j)})')
    for i,(net,z,w,drill,tag) in enumerate(b.vias):
        out.append(f'(via (at {coord(z)}) (size {w}) (drill {drill}) (layers "F.Cu" "B.Cu") '
                   f'(net {ids[net]}) {uuid("via",i)})')
    for i,(l,n,prio,poly) in enumerate(b.zones):
        points=' '.join(f'(xy {coord(v)})' for v in poly)
        out.append(f'(zone (net {ids[n]}) (net_name "{n}") (layer "{l}") {uuid("zone",i)} '
                   f'(hatch edge 0.5) (priority {prio}) (connect_pads yes (clearance {0.15 if n=="GND" else 0.18})) '
                   '(min_thickness 0.15) (filled_areas_thickness no) '
                   f'(fill yes (thermal_gap 0.25) (thermal_bridge_width 0.3)) (polygon (pts {points})))')
    for i,(txt,z,size,angle,l) in enumerate(b.labels):
        justify='(justify mirror)' if l.startswith('B.') else ''
        out.append(f'(gr_text {q(txt)} (at {coord(z)} {angle}) (layer "{l}") {uuid("silk",i)} '
                   f'(effects (font (size {size} {size}) (thickness {num(max(.125,size*.165))})) {justify}))')
    return '\n'.join(out+[')'])

def project(out):
    rules=dict(min_clearance=.12,min_track_width=.12,min_copper_edge_clearance=.35,min_via_diameter=.40,
               min_through_hole_diameter=.2,min_via_annular_width=.10,min_hole_clearance=.18,
               min_hole_to_hole=.25,min_silk_clearance=.10,min_text_height=.7,min_text_thickness=.12)
    jsonout(out/(NAME+'.kicad_pro'),dict(meta=dict(filename=NAME+'.kicad_pro',version=1),
            board={'design_settings':{'rules':rules, 'rule_severities':{k:'warning' for k in ('footprint_filters_mismatch','footprint_type_mismatch','missing_courtyard','npth_inside_courtyard','pth_inside_courtyard')}}},
            net_settings={'meta':{'version':4},'classes':[dict(name='Default',priority=2147483647,clearance=.12,track_width=.16,
                                          via_diameter=.5,via_drill=.25,diff_pair_width=.16,diff_pair_gap=.24)]},
            sheets=[[uid("root"),'Root']]))
    for kind,ext in (('sym','kicad_sym'),('fp','pretty')):
        textout(out/(kind+'-lib-table'),'('+kind+'_lib_table (version 7)\n'
                ' (lib (name "HubLab")(type "KiCad")(uri "${KIPRJMOD}/HubLab.'+ext+'")(options "")(descr "USB5806 study")))')
def bom(b):
    buf=io.StringIO()
    writer=csv.writer(buf,lineterminator='\n')
    writer.writerow(['Ref','Value','Footprint','Function','Side','X from left (mm)','Y from top (mm)','CCW deg','Nets in pin order'])
    for ref,p in sorted(b.parts.items(),key=lambda item:(item[0][0],int(item[0][1:]))):
        writer.writerow([ref,p['value'],p['fp'],p['role'],p['layer'],*plus(p['z'],(WIDTH/2,HEIGHT/2)),p['angle'],
                         ' '.join(n or 'NC' for n in p['nets'])])
    return buf.getvalue()

def draw(out):
    out.mkdir(parents=True,exist_ok=True)
    if any(out.iterdir()):
        raise FileExistsError('a new or empty drawing directory is required')
    b=build()
    project(out)
    textout(out/'HubLab.kicad_sym',sheet.symbols(b))
    (out/'HubLab.pretty').mkdir(exist_ok=True)
    for k in sorted(LIB):
        textout(out/'HubLab.pretty'/(k+'.kicad_mod'),footprint(k))
    textout(out/(NAME+'.kicad_sch'),sheet.render(b))
    textout(out/(NAME+'.kicad_pcb'),render(b))
    textout(out/'bom.csv',bom(b))
    jsonout(out/'design.json',b.as_dict())
    return dict(system=platform.system(),python=platform.python_version(),parts=len(b.parts),nets=len(set(n for p in b.parts.values() for n in p['nets'] if n)),
                pairs=len(b.pairs)//2,vias=len(b.vias),segments=sum(len(pts)-1 for _,_,_,pts,_ in b.tracks))

if __name__=='__main__': print(json.dumps(draw(Path(sys.argv[1]))))
