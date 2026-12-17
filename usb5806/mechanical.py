"""Read the exported STEP with FreeCAD, an engine separate from KiCad's importer."""
from pathlib import Path
from collections import Counter
import sys,json,itertools,math,hashlib
sys.path.insert(0,str(Path(sys.executable).parents[1]/'lib'))
import FreeCAD, Part

def box(s):
    b=s.BoundBox
    return [b.XMin,b.YMin,b.ZMin,b.XMax,b.YMax,b.ZMax]
def numbers(vals):
    return [round(x,6) for x in vals]
def require(value,message):
    if not value: raise ValueError(message)

def measure(directory):
    src=directory/'USB5806_Lab.step'
    a=Part.read(str(src))
    data=json.loads((directory/'measured.json').read_text())
    models=json.loads((directory/'models.json').read_text())
    pop=[p['footprint'].split(':')[1] for p in data['components'].values() if not p['footprint'].endswith('Mount_M3')]
    solids=sorted(a.Solids,key=lambda s:s.Volume,reverse=True)
    print('read',len(solids),'solids',flush=True)
    substrate,rest=solids[0],solids[1:]
    require(sum(models[key]['solids'] for key in pop)==len(rest),'component solid count')
    target=sum(models[key]['volume_mm3'] for key in pop)
    actual=sum(s.Volume for s in rest)
    require(abs(target-actual)<.025,'missing component volume')
    require(all(s.isValid() and s.Volume>.000001 for s in solids),'invalid CAD body')
    lower=box(substrate)
    require(numbers(lower)==[82,-167,0,210,-37,1.13],'bare body / copper reference')
    tips=[s for s in rest if s.BoundBox.ZMin<1.129 and s.BoundBox.ZMax>.001]
    print(len(tips),'solder tails through substrate range',flush=True)
    require(len(tips)==101,'through-hole tail count')
    # Distinct modeled pins must traverse holes at distinct design positions.
    holes=[p for p in data['pads'] if p['drill'][0] and p['n']]
    require(len(holes)==len(tips),'plated holes')
    prox=[]
    for h in holes:
        x,y=h['at']
        dist,i=min((math.hypot(x-p.BoundBox.Center.x,-y-p.BoundBox.Center.y),i) for i,p in enumerate(tips))
        require(dist<.00001,'tail centre / drill '+str((h['ref'],h['n'],dist)))
        prox.append(i)
    require(len(set(prox))==len(prox),'duplicate tail')
    intersect=substrate.common(Part.makeCompound(tips))
    overlap=abs(intersect.Volume)
    print('tail/board intersections',overlap,'mm3',flush=True)
    require(overlap<1e-5,'proxy pin interference')
    boxes=[box(s) for s in rest]
    bad=[]
    narrow=0
    for i,j in itertools.combinations(range(len(rest)),2):
        x,y=boxes[i],boxes[j]
        if any(min(x[l+3],y[l+3])-max(x[l],y[l])<.00001 for l in (0,1,2)): continue
        narrow+=1
        v=abs(rest[i].common(rest[j]).Volume)
        if v>1e-6: bad.append([i,j,round(v,5)])
    require(not bad,'overlapping proxies '+str(bad[:10]))
    # Fasteners: conservative Ø7.2 free cylinder to either side, centred on NPTH.
    for h in [p for p in data['pads'] if p['npth']]:
        x,y=h['at']
        require(not substrate.isInside(FreeCAD.Vector(x,-y,.4),1e-6,True),'closed M3')
        require(all(math.hypot(max(t[0]-x,x-t[3],0),max(t[1]+y,-y-t[4],0))>=3.6 for t in boxes),'M3 proxy collision')
    assembly=box(a)
    report=dict(engine='FreeCAD '+'.'.join(FreeCAD.Version()[:3]),assembly_sha256=hashlib.sha256(src.read_bytes()).hexdigest(),
        populations=dict(Counter(pop)),components=len(pop),bodies=len(solids),all_valid=True,
        body_bounds_mm=numbers(lower),assembly_bounds_mm=numbers(assembly),
        xyz_mm=numbers([assembly[i+3]-assembly[i] for i in range(3)]),substrate_mm=1.13,outer_copper_each_mm=.035,
        nominal_mm=1.20,max_proxy_z_mm=round(assembly[5]-1.215,3),
        plated_tails_verified=len(prox),proxy_board_overlap_mm3=round(overlap,8),m3_cylinders_clear=4,
        solid_pairs=len(rest)*(len(rest)-1)//2,exact_overlap_tests=narrow,proxy_collisions=len(bad),
        type_A_tail_minus_board_mm=[-.25,-.10,.05],release=False,
        note='Representative, non-vendor solids. No solder, lead spring/compression, cable envelope, hole finish tolerance, paste process or mating guarantee.')
    (directory/'mechanical.json').write_text(json.dumps(report,indent=2)+'\n')
    print(report['xyz_mm'],len(pop),'instances',len(bad),'proxy overlaps',flush=True)
if __name__=='__main__': measure(Path(sys.argv[1]))
