"""Read back the exported S44 dataset, without importing the generator."""
import csv
import copy
import hashlib
import json
import math
import sys
from collections import Counter, defaultdict, namedtuple
from itertools import combinations, pairwise
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TOL = 1e-7
LIMIT = .15
ROWS = [3, 5, 7, 9, 14, 16, 18, 20, 25, 27, 29, 31, 36, 38, 40, 42]
POWER = {11, 12, 22, 23, 33, 34}
GND = set(range(2,44))-POWER-set(ROWS)

def sha(name):
    return hashlib.sha256((ROOT/name).read_bytes()).hexdigest()

def require(value, message):
    if not value:
        raise ValueError(message)

def close(x,y):
    return abs(x-y) < TOL

def xy(p):
    return p["x"],p["y"]

def project(face,point):
    x,y = point[0]-132.5,point[1]-185
    return {"N":(-y,x),"E":(x,y),"S":(y,-x),"W":(-x,-y)}[face]

def orient(p,q,r):
    return (q[0]-p[0])*(r[1]-p[1])-(q[1]-p[1])*(r[0]-p[0])

def point_segment(p,a,b):
    if a==b:
        return math.dist(p,a)
    dx,dy = b[0]-a[0],b[1]-a[1]
    ratio = min(1.,max(0.,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/(dx*dx+dy*dy)))
    return math.hypot(p[0]-a[0]-ratio*dx,p[1]-a[1]-ratio*dy)

def segdist(p,q,a,b):
    if p==q:
        return point_segment(p,a,b)
    if a==b:
        return point_segment(a,p,q)
    if orient(p,q,a)*orient(p,q,b)<0 and orient(a,b,p)*orient(a,b,q)<0:
        return 0.
    return min(point_segment(p,a,b),point_segment(q,a,b),
               point_segment(a,p,q),point_segment(b,p,q))

def in_box(p,rect,margin=0):
    a,b,c,d=rect
    return a+margin-TOL<=p[0]<=c-margin+TOL and b+margin-TOL<=p[1]<=d-margin+TOL

def overlap(a,b):
    return min(a[2],b[2])>max(a[0],b[0])+TOL and min(a[3],b[3])>max(a[1],b[1])+TOL

Item = namedtuple("Item","name net a b radius kind")
def bounds(item,pad=0.):
    a,b=item.a,item.b
    return min(a[0],b[0])-pad,min(a[1],b[1])-pad,max(a[0],b[0])+pad,max(a[1],b[1])+pad

class SpatialIndex:
    """Centerlines indexed by bounding box. Include every neighbor within 2.2 mm."""
    def __init__(self):
        self.cells=defaultdict(list)

    @staticmethod
    def cells_for(rect):
        a,b,c,d = [math.floor(x/2.0) for x in rect]
        for i in range(a,c+1):
            for j in range(b,d+1):
                yield i,j

    def add(self,s):
        for key in self.cells_for(bounds(s)):
            self.cells[key].append(s)

    def nearby(self,s):
        seen=set()
        for key in self.cells_for(bounds(s,2.2)):
            for t in self.cells.get(key,()):
                if t.name not in seen:
                    seen.add(t.name)
                    yield t

def guard_fields(data):
    require(data["meta"]["sha256"] == sha("PROMPT.md"),"prompt changed")
    b=data["board"]
    require(b["width"]==265 and b["height"]==370 and b["thickness"]==5.62,"board")
    require(b["outline"]==[[0,0],[265,0],[265,370],[0,370],[0,0]],"outline")
    require(b["ground_inset"]==.5 and data["rules"]["clearance"]==LIMIT,"rules")
    layers = {s["id"]:s for s in data["layers"]}
    require(len(data["layers"])==len(layers)==44 and set(layers)==set(range(1,45)),"layer count")
    for n,layer in layers.items():
        kind = "signal" if n in ROWS+[1,44] else "gnd" if n in GND else "power"
        require(layer["kind"]==kind and layer["net"]==("GND" if n in GND else None),f"layer {n}")
        require(close(layer["z"],(n-1)*5.62/43),"z model")
        if kind=="signal":
            require(set(layer["refs"])=={n-1,n+1}&GND,"refs")
            require(len(layer["refs"])==(1 if n in (1,44) else 2),"reference count")
    require(len(data["pairs"])==1024 and len(data["returns"])==4096,"pair or return count")
    return layers

def assembly(data):
    placements=data["placements"]
    keepouts=data["keepouts"]
    refs={p["ref"]:p for p in placements}
    require(len(refs)==len(placements)==39,"projection count")
    require(len({k["id"] for k in keepouts})==len(keepouts)==33,"keepout count")
    for item in placements+keepouts:
        a,b,c,d=item["rect"]
        require(0<=a<c<=265 and 0<=b<d<=370,f"outside board {item}")
    for p,q in combinations(placements,2):
        if p["side"]==q["side"]:
            require(not overlap(p["rect"],q["rect"]),f'projection overlap: {p["ref"]}/{q["ref"]}')
    for k in keepouts:
        for p in placements:
            if not overlap(k["rect"],p["rect"]):
                continue
            if k["kind"]=="hardware":
                raise ValueError("mounting head conflict "+p["ref"])
            if k["kind"]=="cold_plate" and p["side"]=="top":
                require(p["ref"]=="U_ASIC" or p["ref"].startswith("ASIC_"),"cold plate conflict")
            if k["kind"]=="cable_mating":
                require(k["id"]=="MATE_"+p["ref"],"mating conflict")
            if k["kind"]=="high_speed":
                require(p["role"] in ("asic_port_boundary","cable_interface"),"lane conflict")
    for path in data["auxiliary_paths"]:
        require(path["src"] in refs and path["dst"] in refs and
                path["status"]=="block_diagram_only","auxiliary path endpoints")
    require(len(data["holes"])==12 and len({x["id"] for x in data["holes"]})==12,"hole set")
    for h in data["holes"]:
        require(h["kind"]=="NPTH" and h["diameter"] in (3.4,4.5) and h["clearance"]==1,"NPTH rules")
        hardware=next(u for u in keepouts if u["id"]==h["id"]+"_HEAD")
        require(in_box(xy(h),hardware["rect"],h["diameter"]/2+h["clearance"]),"hole/head mismatch")
    return refs

def verify_csv(csvrow,pair,line,pol,points):
    a,b=line["vias"]
    values = [line["net"],pair["port"],pair["group_800"],pair["lane"],pair["dir"],pol,
              pair["card"],pair["connector"],pair["bank"],pair["row"],pair["layer"],
              *pair["refs"],1,a["start"],a["end"],*(n for p in points for n in p),
              a["id"],b["id"],a["return_id"],b["return_id"],line["length_xy"],
              a["active_depth"],a["unused_tail"],line["length_3d"],a["backdrill"]]
    require(csvrow==[str(v) for v in values],f'CSV mismatch: {line["net"]}')

def read_routes(data,layers,refs):
    groups=Counter()
    assigned=set()
    pairs_per_layer=Counter()
    nets=set()
    pth=[]
    ground={v["id"]:v for v in data["returns"]}
    require(len(ground)==4096,"duplicate ground IDs")
    bylayer=defaultdict(list)
    skews, xylengths, lengths, tails=[],[],[],[]
    used_returns=set()
    csvrows=csv.reader((ROOT/"routes.csv").read_text(encoding="utf-8").splitlines())
    header="net port group_800 lane direction polarity card connector bank row layer ref_1 ref_2 terminal_layer via_start via_end pad_A_x pad_A_y via_A_x via_A_y bend_A_x bend_A_y bend_B_x bend_B_y via_B_x via_B_y pad_B_x pad_B_y via_A via_B return_A return_B length_xy active_z_each unused_tail_each length_3d backdrill"
    require(next(csvrows)==header.split(),"CSV header")
    envelopes={k["id"]:k["rect"] for k in data["keepouts"] if k["kind"]=="high_speed"}
    for pair in data["pairs"]:
        port,lane,direction=pair["port"],pair["lane"],pair["dir"]
        logical=f"P{port:02d}_L{lane}_{direction}"
        key=(port,lane,direction)
        require(key not in assigned and pair["id"]==logical,"duplicate channel")
        assigned.add(key)
        face="NESW"[(port-1)//16]
        group=lane//4+1
        layer=pair["layer"]
        row=2*lane+int(direction=="RX")
        jack=f"J{(port+3)//4:02d}"
        require((pair["bank"],pair["card"],pair["connector"],pair["asic_boundary"])==
                (face,"A" if port<=32 else "B",jack,"ASIC_"+face),"endpoint map")
        require(pair["row"]==row and layer==ROWS[row] and pair["group_800"]==group,"lane map")
        require(pair["refs"]==[layer-1,layer+1] and set(pair["refs"])<=GND,"return references")
        groups[port,group,direction]+=1
        pairs_per_layer[layer]+=1
        span=envelopes["LANES_"+face]
        boundaries=(refs["ASIC_"+face]["rect"],refs[jack]["rect"])
        pole_data=[]
        for pol in ("P","N"):
            line=pair[pol]
            net=line["net"]
            require(net==logical+"_"+pol and net not in nets,"net or polarity")
            nets.add(net)
            parts,holes,pads=line["segments"],line["vias"],line["pads"]
            require(len(holes)==len(pads)==2 and [p["layer"] for p in parts]==[1,layer,1],"layer jumps")
            require([len(s["points"]) for s in parts]==[2,4,2] and line["width"]==.1,"polyline")
            pointlist=[tuple(parts[0]["points"][0]),*(tuple(q) for q in parts[1]["points"]),
                       tuple(parts[2]["points"][-1])]
            require(tuple(parts[0]["points"][1])==pointlist[1]==xy(holes[0]) and
                    tuple(parts[2]["points"][0])==pointlist[-2]==xy(holes[1]),"via center discontinuity")
            require(pointlist[0]==xy(pads[0]) and pointlist[-1]==xy(pads[-1]),"pad discontinuity")
            depth=layers[layer]["z"]-layers[1]["z"]
            for i,(v,p,region) in enumerate(zip(holes,pads,boundaries)):
                q=xy(p)
                require(p["layer"]==1 and p["net"]==net and p["shape"]=="circle" and
                        p["diameter"]==.42 and p["role"]==("ASIC","CABLE")[i],"terminal properties")
                require(in_box(q,region,.21) and in_box(xy(v),region,.35),"off-boundary launch")
                bylayer[1].append(Item(p["id"],net,q,q,.21,"pad"))
                require(v["net"]==net and v["kind"]=="signal" and v["used"]==[1,layer],"via usage")
                require(close(v["active_depth"],depth) and close(v["unused_tail"],5.62-depth)
                        and v["backdrill"]=="UNRESOLVED","stub metadata")
                tails.append(v["unused_tail"])
                g=ground[v["return_id"]]
                require(g["id"] not in used_returns and g["signal_via"]==v["id"] and
                        g["kind"]=="return" and g["net"]=="GND" and g["used"]==[1,44],"return ID")
                used_returns.add(g["id"])
                require(in_box(xy(g),region,.35) and close(math.dist(xy(g),xy(v)),1.2),"return location")
                pth.extend((v,g))
            distance=0.
            for block,part in enumerate(parts):
                for i,(u,v) in enumerate(pairwise(part["points"])):
                    delta=math.dist(u,v)
                    require(delta>0 and in_box(u,span,.05) and in_box(v,span,.05),"zero or escaped edge")
                    dx,dy=abs(u[0]-v[0]),abs(u[1]-v[1])
                    require(min(dx,dy)<TOL or close(dx,dy),"non-45-degree")
                    distance+=delta
                    bylayer[part["layer"]].append(Item(f"{net}.{block}.{i}",net,tuple(u),tuple(v),.05,"trace"))
            full=distance+2*depth
            require(close(line["length_xy"],distance) and close(line["length_3d"],full),"length")
            lengths.append(full)
            xylengths.append(distance)
            local=[project(face,q) for q in pointlist]
            require(all(q[0]>p[0] for p,q in pairwise(local)),"nonmonotonic or self-contact")
            pole_data.append((local,full))
            verify_csv(next(csvrows),pair,line,pol,pointlist)
        (positive,pl),(negative,nl)=pole_data
        skews.append(abs(pl-nl))
        target_center=((port-1)%16-7.5)*5.8
        for (xp,yp),(xn,yn),gap in zip(positive,negative,[2,2,.25,.25,2,2]):
            require(close(xp,xn) and close(yn-yp,gap) and close((yp+yn)/2,target_center),
                    f"polarity or pairing mismatch: {logical}")
    require(next(csvrows,None) is None,"extra CSV data")
    require(assigned=={(p,l,d) for p in range(1,65) for l in range(8) for d in ["TX","RX"]},"coverage")
    require(len(groups)==256 and set(groups.values())=={4},"800G groups")
    require(set(pairs_per_layer)==set(ROWS) and set(pairs_per_layer.values())=={64},"bank balance")
    require(set(ground)==used_returns and len(nets)==2048,"connectivity coverage")
    require(max(skews)<TOL,"pair skew")
    result = dict(ports=64,groups_800=128,lanes_full_duplex=512,tx_pairs=512,rx_pairs=512,
                  conductors=len(nets),terminals=2*len(nets),positive_length_segments=5*len(nets),
                  csv_rows_compared=len(nets),pairs_by_inner_layer=dict(sorted(pairs_per_layer.items())),
                  xy_range=[round(min(xylengths),9),round(max(xylengths),9)],
                  xyz_range=[round(min(lengths),9),round(max(lengths),9)],
                  max_pn_difference=round(max(skews),9),
                  unused_tail_range_each=[min(tails),max(tails)])
    return pth,bylayer,result

def geometry(data,pth,bylayer):
    """Closed disks and capsule distance checks, common barrel field on all layers."""
    best={}
    witnesses={}
    candidates=Counter()
    def record(key,gap,limit,left,right):
        if gap+TOL<limit:
            raise ValueError(f"{key}: gap {gap} < {limit} between {left} and {right}")
        if gap<best.get(key,math.inf)-TOL:
            best[key]=gap
            witnesses[key]=[left,right]
        candidates[key]+=1

    heads=[k["rect"] for k in data["keepouts"] if k["kind"]=="hardware"]
    holes=data["holes"]
    # GND plane is an inset rectangle with mutually disjoint holes.
    # Antipads for signals, drill holes for ground barrels, clearances for NPTHs.
    plane_area=(265-1)*(370-1)
    plane=SpatialIndex()
    apertures={}
    copper=SpatialIndex()
    all_items=[]
    def plane_edge(p,r,name):
        x,y=p
        record("ground_aperture_to_border",min(x,265-x,y,370-y)-.5-r,.2,name,"outer ground border")
    for v in pth:
        name=v["id"]
        require(v["start"]==1 and v["end"]==44 and v["diameter"]==.7 and
                v["drill"]==.4 and v["antipad"]==1 and name not in apertures,"PTH fields or ID")
        p=xy(v)
        r=.5 if v["kind"]=="signal" else .2
        if v["kind"]=="signal":
            record("signal_ring_to_ground_plane",r-v["diameter"]/2,LIMIT,name,"GND")
        plane_edge(p,r,name)
        plane_area-=math.pi*r*r
        aperture=Item(name,v["net"],p,p,r,v["kind"])
        apertures[name]=aperture
        for other in plane.nearby(aperture):
            center=math.dist(p,other.a)
            record("plane_web",center-r-other.radius,.2,name,other.name)
            record("drilled_hole_to_hole",center-.4,.15,name,other.name)
            record("annulus_to_annulus_all",center-.7,.15,name,other.name)
            if other.net!=aperture.net:
                record("different_net_copper",center-.7,.15,name,other.name)
        plane.add(aperture)
        via_item=Item(name,v["net"],p,p,.35,"via")
        copper.add(via_item)
        all_items.append(via_item)
    require(len(apertures)==8192,"missing plated hole")
    for h in holes:
        center=xy(h)
        r=h["diameter"]/2+h["clearance"]
        plane_area-=math.pi*r*r
        plane_edge(center,r,h["id"])
        for other in apertures.values():
            record("plane_web",math.dist(center,other.a)-r-other.radius,.2,h["id"],other.name)
        apertures[h["id"]]=Item(h["id"],None,center,center,r,"NPTH")
    require(0<plane_area<(265-1)*(370-1),"ground area")

    # A conductor must be supported by continuous plane copper except at
    # its own signal via. An incident segment has a 0.55 mm partial/no plane
    # support window ending at radial clearance 0.50 + trace radius 0.05.
    windows=0
    for layer,items in bylayer.items():
        idx=SpatialIndex()
        for s in items:
            for other in idx.nearby(s):
                if s.net==other.net:
                    continue
                dist=segdist(s.a,s.b,other.a,other.b)-s.radius-other.radius
                record("different_net_copper",dist,LIMIT,s.name,other.name)
                record("_to_".join(sorted((s.kind,other.kind))),dist,LIMIT,s.name,other.name)
            idx.add(s)
            for other in copper.nearby(s):
                distance=point_segment(other.a,s.a,s.b)
                opening=apertures[other.name]
                if s.net!=other.net:
                    dist=distance-s.radius-other.radius
                    record("different_net_copper",dist,LIMIT,s.name,other.name)
                    record(s.kind+"_to_via",dist,LIMIT,s.name,other.name)
                if s.net==other.net and s.kind=="trace" and other.a in (s.a,s.b):
                    require(close(opening.radius+s.radius,.55) and math.dist(s.a,s.b)>.55,
                            "unexpected launch intersection")
                    windows+=1
                    continue
                gap=distance-opening.radius-s.radius
                record(s.kind+"_projected_to_reference_opening",gap,0,s.name,other.name)
            all_items.append(s)

    require(windows==8192,"reference window count")
    require(len({item.name for item in all_items})==len(all_items),"duplicate primitive ID")
    for item in all_items:
        x0,y0,x1,y1=bounds(item,item.radius)
        record("routed_copper_to_board",min(x0,y0,265-x1,370-y1),.5,item.name,"board")
        for head in heads:
            require(not overlap([x0,y0,x1,y1],head),f"head intrusion {item.name}")
        for h in holes:
            dist=point_segment(xy(h),item.a,item.b)-item.radius-h["diameter"]/2
            record("routed_copper_to_npth_edge",dist,h["clearance"],item.name,h["id"])
    # The near query is complete for centerline distances <= 2.2 mm. Each
    # measured minimum below lies within that threshold even after adding
    # the largest two involved radii, so distant omitted objects cannot win.
    for name in ("plane_web","drilled_hole_to_hole","annulus_to_annulus_all",
                 "different_net_copper","pad_to_via","trace_to_via","trace_to_trace",
                 "pad_to_trace","pad_to_pad","pad_projected_to_reference_opening",
                 "trace_projected_to_reference_opening"):
        require(best[name]+1 < 2.2,"query extent too small for "+name)
    return dict(
        minimum_mm={key:round(value,9) for key,value in sorted(best.items())},
        witnesses=witnesses,
        measured_candidate_counts=dict(candidates),
        primitives=dict(plated_holes=len(pth),signal_vias=len(pth)//2,return_vias=len(pth)//2,
                        npth=len(holes),distinct_copper_items=len(all_items)),
        ground_model=dict(
            continuous_by_disjoint_apertures=True,layers=sorted(GND),
            projected_area_per_layer_mm2=round(plane_area,6),
            signal_annular_clearance=.15,ground_via_connection="solid",
            partially_or_fully_unsupported_legs=windows,
            transition_length_each=.55,transition_total_per_conductor=2.2,
            other_aperture_crossings=0,
            caveat="Analytic nominal model only. Via transitions interrupt reference coverage. Field return, plane meshing, fabrication and SI remain unverified."))

def controls():
    """Known good and bad geometric inputs. No mutation of the answer."""
    cases=[
        ((0,0),(1,1),(0,1),(1,0),0),
        ((0,0),(2,0),(1,0),(3,0),0),
        ((0,0),(1,0),(1,0),(2,1),0),
        ((0,0),(4,0),(1,.25),(3,.25),.25),
        ((0,0),(0,0),(1,1),(2,2),math.sqrt(2)),
        ((1,2),(1,2),(1,0),(1,4),0),
        ((0,1),(0,1),(1,0),(2,1),math.sqrt(2)),
    ]
    for a,b,c,d,v in cases:
        require(close(segdist(a,b,c,d),v),"distance control failed")
    return len(cases)

def conducting_components(data,bylayer):
    """Build conductive nodes from coincident endpoints and plated barrels."""
    parent={}
    def root(q):
        while parent[q]!=q:
            parent[q]=parent[parent[q]]
            q=parent[q]
        return q

    def join(p,q):
        parent.setdefault(p,p)
        parent.setdefault(q,q)
        parent[root(q)]=root(p)

    # Cross-net contact at non-endpoints is independently excluded by
    # capsule/disk checks. These nodes carry XY and layer, not net labels.
    for layer,items in bylayer.items():
        for item in items:
            join((layer,*item.a),(layer,*item.b))
    endpoints=[]
    for pair in data["pairs"]:
        for pol in ("P","N"):
            route=pair[pol]
            for v in route["vias"]:
                for layer in range(v["start"]+1,v["end"]+1):
                    join((layer-1,*xy(v)),(layer,*xy(v)))
            endpoints.append([(1,*xy(p)) for p in route["pads"]])
    # Ground layers form independent connected sheets by the positive
    # aperture-web proof. The dedicated ground barrels connect all sheets.
    for v in data["returns"]:
        for layer in range(v["start"]+1,v["end"]+1):
            join((layer-1,*xy(v)),(layer,*xy(v)))
            if layer in GND:
                join(("plane",layer),(layer,*xy(v)))
    require(all(root(a)==root(b) for a,b in endpoints),"open net in geometry graph")
    owners=Counter(root(a) for a,b in endpoints)
    require(len(owners)==2048 and root(("plane",2)) not in owners,"merged net in geometry graph")
    components={root(key) for key in parent}
    require(len(components)==2049 and len({root(("plane",n)) for n in GND})==1,
            "orphan barrel, unused segment or isolated sheet")
    return dict(nodes=len(parent),signal_components=2048,ground_components=1,orphan_components=0,
                method="Layer + XY nodes, coincident centers, continuous barrels, solid connected GND sheets. Other contacts excluded by shape distances.")

def rejection_controls(data,layers,refs,pth,bylayer):
    """Exercise guard conditions with modified in-memory copies only."""
    found={}
    def rejected(name,reason,fn):
        try:
            fn()
        except ValueError as err:
            require(str(err).startswith(reason),f"unexpected diagnostic in {name}: {err}")
            found[name]=str(err)
        else:
            raise ValueError("checker accepted "+name)
    rejected("lost_pair","pair or return count",
             lambda:guard_fields(dict(data,pairs=data["pairs"][1:])))
    broken=copy.deepcopy(data["layers"])
    broken[1]["kind"]="power"
    rejected("lost_ground_plane","layer 2",lambda:guard_fields(dict(data,layers=broken)))
    blocks=copy.deepcopy(data["placements"])
    blocks[1]["rect"]=blocks[0]["rect"]
    rejected("component_overlap","projection overlap",lambda:assembly(dict(data,placements=blocks)))
    first=copy.deepcopy(data["pairs"][0])
    def read_first():
        return read_routes(dict(data,pairs=[first]),layers,refs)
    first["P"],first["N"]=first["N"],first["P"]
    rejected("swapped_polarity","net or polarity",read_first)
    first=copy.deepcopy(data["pairs"][0])
    first["P"]["segments"][0]["points"][1][0]+=.01
    rejected("broken_launch","via center discontinuity",read_first)
    first=copy.deepcopy(data["pairs"][0])
    first["P"]["length_xy"]+=1.
    rejected("false_length","length",read_first)
    first=copy.deepcopy(data["pairs"][0])
    first["P"]["vias"][0]["used"]=[1,4]
    rejected("wrong_layer_jump","via usage",read_first)
    first=copy.deepcopy(data["pairs"][0])
    first["P"]["vias"][0]["return_id"]=first["N"]["vias"][0]["return_id"]
    rejected("wrong_return","return ID",read_first)
    missing=copy.deepcopy(data["holes"])
    missing[0].update(x=pth[0]["x"],y=pth[0]["y"])
    rejected("mount_over_signal","plane_web",
             lambda:geometry(dict(data,holes=missing),pth,bylayer))
    altered=bylayer[3].copy()
    original=altered[1]
    intruder=altered[4]
    altered[4]=intruder._replace(a=original.a,b=original.b)
    rejected("coincident_foreign_trunk","different_net_copper",
             lambda:geometry(data,pth,{3:altered}))
    return found

def main():
    control_count=controls()
    data=json.loads((ROOT/"answer.json").read_text(encoding="utf-8"))
    layers=guard_fields(data)
    refs=assembly(data)
    pth,bylayer,metrics=read_routes(data,layers,refs)
    result=geometry(data,pth,bylayer)
    connectivity=conducting_components(data,bylayer)
    rejected=rejection_controls(data,layers,refs,pth,bylayer)
    report=dict(
        verdict="PASS_EXERCISE_GEOMETRY_ONLY",
        disposition="HOLD_DO_NOT_FABRICATE_OR_POWER",
        source_sha256={n:sha(n) for n in ["PROMPT.md","answer.json","routes.csv","design.py","check.py"]},
        runtime=sys.version,geometry_control_cases=control_count,
        assembly=dict(placement_proxies=len(refs),keepouts=len(data["keepouts"]),
                      same_face_box_overlaps=0,hardware_conflicts=0,
                      unknown="Actual parts, Z envelopes, tolerances, cold plate, backing plate and cable sweep."),
        mapping=metrics,geometry=result,connectivity=connectivity,
        negative_controls_rejected=rejected,
        failures_detected=dict(copper_clearance=0,logical_opens=0,wrong_polarity=0,
                               missing_or_duplicate_lane=0,reference_unrelated_hole=0),
        unresolved=data["open_items"])
    (ROOT/"check.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(report["verdict"])
    print(json.dumps(metrics,ensure_ascii=False))
    print(json.dumps(result["minimum_mm"],ensure_ascii=False))
    print(json.dumps(result["ground_model"],ensure_ascii=False))

if __name__=="__main__":
    main()
