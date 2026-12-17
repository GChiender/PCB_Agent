"""Original colored STEP proxies for envelope review, never vendor mating solids."""
from pathlib import Path
import json,sys
import cadquery as cq

SILVER=(.72,.76,.79)
DARK=(.10,.125,.15)
NICKEL=(.50,.55,.60)
INK=(.025,.032,.04)
GOLD=(.85,.62,.25)
BLUE=(.07,.39,.72)
WHITE=(.88,.90,.86)
TAN=(.70,.50,.28)

def box(x,y,w,h,z=0,t=.25,r=0):
    # Coordinates of centres follow the footprint convention. STEP Y is up.
    b=cq.Workplane('XY').box(w,h,t,centered=(True,True,False))
    if r: b=b.edges('|Z').fillet(r)
    return b.val().translate((x,-y,z))
def cylinder(x,y,z,r,h):
    return cq.Solid.makeCylinder(r,h,cq.Vector(x,-y,z))

def construct(key,spec):
    parts=[]
    def add(name,shape,color):
        if not shape.isValid() or shape.Volume()<=0: raise ValueError(key+' invalid '+name)
        parts.append((name,shape,color))
    pads=spec['pads']
    x1,y1,x2,y2=spec['body']
    xx,yy=(x1+x2)/2,(y1+y2)/2
    w,h=x2-x1,y2-y1
    z=spec['height']
    if key=='VQFN100_KD':
        add('mould',box(0,0,12,12,.18,.67,.12),DARK)
        add('pin1',cylinder(-5,-5,.85,.39,.012),(.82,.83,.79))
        add('paddle',box(0,0,8,8,0,.18),NICKEL)
        pins=[]
        for n,x,y,dx,dy,*_ in pads[:-1]:
            if dx>dy: pins.append(box(5.70 if x>0 else -5.70,y,.60,.20,0,.18))
            else: pins.append(box(x,5.70 if y>0 else -5.70,.20,.60,0,.18))
        add('lands',cq.Compound.makeCompound(pins),SILVER)
    elif key in ('DBV5','DBV6'):
        add('epoxy',box(0,0,1.60,2.90,.14,1.16,.12),DARK)
        add('dimple',cylinder(-.44,-.96,1.30,.14,.012),NICKEL)
        for n,x,y,*_ in pads:
            sign=1 if x>0 else -1
            terminal=box(1.30*sign,y,.5,.38,0,.16)
            terminal=terminal.fuse(box(1.05*sign,y,.16,.38,.08,.62))
            terminal=terminal.fuse(box(.89*sign,y,.18,.38,.54,.16))
            add('lead'+str(n),terminal,SILVER)
    elif key in ('A48393','B692221'):
        typea=key.startswith('A')
        length=14.25 if typea else 18.30
        front=y2
        height=6.86 if typea else 12.21
        span=13.8 if typea else 12.0
        opening=12.6 if typea else 8.7
        opening_z=.88 if typea else 1.45
        opening_h=5.2 if typea else 6.7
        throat=10.9 if typea else 11.5
        outer=box(0,yy,span,length,0,height,.15)
        outer=outer.cut(box(0,front-throat/2+.05,opening,throat+.1,opening_z,opening_h))
        if not typea:
            outer=outer.cut(box(0,front-throat/2+.05,6.30,throat+.1,7.85,3.47))
        add('shield',outer,SILVER)
        tongue=box(0,front-throat/2-.4,11.4 if typea else 5.7,throat-.8,4.08 if typea else 3.05,1.58 if typea else 3.6,.15)
        if not typea:
            tongue=tongue.fuse(box(0,front-throat/2-.4,4.95,throat-.8,6.65,3.20,.15))
        add('insulator',tongue,BLUE)
        if typea:
            for i in range(4):
                add('spring'+str(i),box(-3.5+i*7/3,front-5,1.0,6.1,3.96,.12,.08),GOLD)
        for idx,(n,x,y,d,e,hx,hy) in enumerate(pads):
            if n==10:
                if typea:
                    sh=box(x,y,.30,1.5 if hy>1.5 else 1.0,-1.1,1.1,.09)
                else:
                    sh=box(x,y,1.40,.50,-3.9,3.9,.12)
            else:
                depth=1.10 if typea else 3.06
                sh=cylinder(x,y,-depth,.22 if hx==.7 else .29,depth)
            add('tail'+str(idx),sh,NICKEL)
    elif key=='SCN6K':
        sh=box(0,yy,w,h,.04,8.06,.14)
        for n,x,y,*_ in pads:
            sh=sh.cut(box(x,0,1.90,2.28,4.12,4.10,.16))
            add('terminal'+str(n),box(x,0,.55,.44,-1.8,1.84,.06),NICKEL)
            add('barrel'+str(n),cylinder(x,0,4.12,.67,3.44).cut(cylinder(x,0,5,.48,3)),NICKEL)
        add('insulator',sh,WHITE)
        add('pin1',box(7.65,0,.35,2.5,8.10,.03),(.74,.14,.12))
    elif key=='ASE3225':
        add('ceramic',box(0,0,3.2,2.5,.16,.83,.18),DARK)
        add('lid',box(0,0,3.05,2.35,.99,.18,.16),SILVER)
        add('pin1',cylinder(-1.05,.7,1.17,.15,.015),INK)
        for n,x,y,*_ in pads: add('termination'+str(n),box(x,y,.90,.80,0,.16,.05),GOLD)
    elif key=='E63':
        add('base',box(0,0,6.60,6.60,.13,.72,.25),DARK)
        add('can',cylinder(0,0,.85,3.15,4.95),SILVER)
        add('cathode',cylinder(0,0,5.80,3.15,.022).intersect(box(2.75,0,2.25,6,.01,6)),INK)
        for n,x,y,*_ in pads: add('terminal'+str(n),box(x,0,2.1,1,0,.13),NICKEL)
    else:
        term=w*.20
        height={'C0402':.5,'C0603':.82,'C0805':1.00,'C1210':2.10,'R0402':.36,'DPY':.41}[key]
        color=INK if key in ('R0402','DPY') else TAN
        add('body',box(0,0,w-2*term,h,.03,height-.03),color)
        for sign in (-1,1):
            add('end'+str(sign),box(sign*(w-term)/2,0,term,h,0,height),NICKEL if key=='DPY' else SILVER)
        if key=='DPY': add('pin1',box(-.17,0,.083,.53,height,.013),WHITE)
    assembly=cq.Assembly(name=key)
    for name,part,color in parts:
        assembly.add(part,name=name,color=cq.Color(*color))
    return assembly

def main(folder):
    data=json.loads((folder/'design.json').read_text())
    dest=folder/'models';dest.mkdir(exist_ok=True)
    report={}
    for key,pkg in data['packages'].items():
        if key=='Mount_M3':continue
        model=construct(key,pkg)
        path=dest/(key+'.step')
        model.export(str(path))
        item=cq.importers.importStep(str(path)).val()
        if not item.isValid(): raise ValueError(key+' bad import')
        box=item.BoundingBox()
        report[key]=dict(bounds_mm=[round(x,4) for x in [box.xmin,box.ymin,box.zmin,box.xmax,box.ymax,box.zmax]],
                         solids=len(item.Solids()),volume_mm3=round(item.Volume(),5),representation='illustrative proxy')
        print(key,report[key]['bounds_mm'],flush=True)
    (folder/'models.json').write_text(json.dumps(report,indent=2)+'\n')
if __name__=='__main__': main(Path(sys.argv[1]))
