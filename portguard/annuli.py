"""Inspect fixed six-layer geometry. No CAD writer or route generation."""
import hashlib
import json
import math
import re

from shapely import STRtree, box, union_all

from .audit import require, unique
from .metrology import primitives
from .remedy import evaluate

BOARD = 'c8b3afe52a90a21510a7a225275c37936948c866137520befc96926159ed3a3e'
PROJECT = '09852868c2a1113c801bc525bdb714a8a346ccdbff562b5ff152a13d17d754b5'
SNAPSHOT = '857cf208a94b197604bb636d2de367e8bf97c78d3d379eef539ba4a471164af8'
SOURCE = 'aa250ce63bc19207d36b91b85c498ac63f19aea1c2cd289c60cbfd6cc88668f2'
ORIGIN = 'f29c6a8f0b10f793b01845f205b22e7b684c135563b4eee20637b401fea8c9b1'
SOT = 'Package_TO_SOT_SMD.pretty/SOT-563.kicad_mod'
SOT_SHA = '91dab1ef0c954e7dba4a2ed921a1911deb193406f19f8d19889c4110b934b203'


def load(path, pin):
    data=path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == pin, path.name + " input digest")
    return data


def package(board, pads):
    footprints = board.split("\n\t(footprint ")[1:]
    refs = set()
    for block in footprints:
        if not block.startswith('"Package_TO_SOT_SMD:SOT-563"'):
            continue
        ref = re.search(r'\(property "Reference" "([^"]+)',block)[1]
        require('(property "Value" "TLV62569DRL"' in block,"wrong regulator")
        x,y,a = map(float,re.search(r'\(at ([^\)]+)',block)[1].split())
        points=[(px,py) for pad in pads if pad["ref"]==ref
                for polys in pad["copper"].values() for poly in polys for px,py in poly]
        require(points and a in (-90,90,180), "regulator orientation")
        span=[round(max(abs(p[i]-c) for p in points),5) for i,c in enumerate([x,y])]
        if abs(a)==90:
            span.reverse()
        require(span==[1.1,0.7], "changed land pattern")
        refs.add(ref)
    require(refs=={"U1","U2","U7"}, "regulator set")
    return evaluate(dict(kind="court",part="TLV62569DRLR",body=[1.6,1.6],
                         half_lands=[1.1,0.7], clearance=0.25,complete=True))



APERTURES = "5b7f0697171874406feb59513330dc3c0aa2672ac675ee119835c8b164458f26"


def mask_index(folder):
    from .copper import solid
    film=json.loads(load(folder/"apertures.json",APERTURES),object_pairs_hook=unique)
    require(film["board"]==BOARD and len(film["masks"])==967,"mask provenance")
    apertures=[(uid,side,union_all([solid(poly) for poly in outlines]).buffer(0.00012))
               for uid,_ref,side,_growth,outlines in film["masks"]]
    return STRtree([shape for _,_,shape in apertures]),apertures


def new_area(v,near,index,masks,target,raw_contacts):
    # Envelope the proposed disk from *outside*. Subtract only guaranteed existing
    # same-net copper on a matching layer. Ignore zones in this credit since they
    # can be re-poured. Inner buffers and clearance allowance cover tessellation.
    disk=v.geom.buffer(target+.00001,quad_segs=128)
    solid={}
    def existing(layer,without="",cut=""):
        key=layer,without,cut
        if key not in solid:
            pieces=[]
            for o in near:
                if o.net!=v.net or layer not in o.layers or o.tag[0]=="f" or o.tag==without or o.tag==cut:
                    continue
                if o.radius:
                    pieces.append(o.geom.buffer(o.radius,quad_segs=64))
                else:
                    pieces.append(o.geom.buffer(-.000002))
            solid[key]=union_all(pieces)
        return solid[key]
    exposed=[]
    for idx in sorted(index.query(disk,predicate="intersects")):
        uid,layer,mask=masks[idx]
        if not existing(layer).covers(mask.intersection(disk)):
            exposed.append(str(layer)+"/"+uid)
    unresolved=[]
    single_cut={}
    for o in near:
        if o.tag not in raw_contacts:
            continue
        if o.tag[0]!="t":
            unresolved.append(o.tag)
            continue
        # A different segment may already occupy the *entire* overlap at a bend.
        cross=disk.intersection(o.geom.buffer(o.radius+.00012,quad_segs=64))
        layer=o.layers[0]
        if cross.is_empty or not existing(layer,o.tag).covers(cross):
            unresolved.append(o.tag)
            continue
        # A single existing conductor must not be all that masks a future
        # shortcut. Check the same overlap after removing each supporter.
        weak=sorted(z.tag for z in near if z.tag[0] in ("v","t","p") and
                    z.tag not in (o.tag,v.tag) and layer in z.layers and
                    not existing(layer,o.tag,z.tag).covers(cross))
        if weak:
            single_cut[o.tag]=weak
            unresolved.append(o.tag)
    return dict(single_cut=single_cut,new_openings=sorted(set(exposed)), raw_contacts=sorted(raw_contacts),
                unresolved=sorted(set(unresolved)))

def propose(folder):
    board=load(folder/"Check.kicad_pcb", BOARD).decode("utf8").replace("\r\n","\n")
    s=json.loads(load(folder/"snapshot.json",SNAPSHOT),object_pairs_hook=unique)
    config=json.loads(load(folder/"Check.kicad_pro",PROJECT),object_pairs_hook=unique)
    load(folder/SOT,SOT_SHA)
    require(s["sha256"]==BOARD and s["layer_count"]==6 and len(s["tracks"])==3285 and
            len(s["vias"])==441 and len(s["pads"])==1097, "fixed geometry")
    require(board.count("(keepout")==5 and board.count("(vias allowed)")==5 and
            "(tenting front back)" in board, "unknown keepout or mask policy")
    rules=config["board"]["design_settings"]["rules"]
    clearance=max(n["clearance"] for n in config["net_settings"]["classes"])
    edge=box(137.05,94.06,182.77,111.84).buffer(2.54,quad_segs=192)
    copper,holes=primitives(s)
    require(len(holes)==512, "hole inventory")
    # Use a conservative envelope for *both* vias of an unlike-net pair.
    # 0.0001 mm bounds the pad polygon export error. Recheck filled zones again
    # on the native, independently refilled candidate before accepting the change.
    def lower(distance):
        return math.floor(distance*1e7+1e-7)/1e7

    def tree(objects):
        return STRtree([x.geom for x in objects])
    cindex=tree(copper)
    hindex=tree(holes)
    require(max(o.radius for o in holes+copper)<1.4,"search radius")
    by_uid={v["uid"]:v for v in s["vias"]}
    mi,masks=mask_index(folder)
    results=[]
    for v in (el for el in copper if el.tag.startswith("v")):
        src=by_uid[v.uid]
        radius=round(src["drill"]/2+rules["min_via_annular_width"],6)
        require(edge.contains(v.geom), "via outside outline")
        # With a 2.5 mm search radius all outside distances exceed 0.9 mm.
        nearest=(0.9,"far")
        closest=(0.9,"far")
        contacts=set()
        near=[v]
        for i in cindex.query(v.geom,predicate="dwithin",distance=2.5):
            o=copper[i]
            if o.uid==v.uid:
                continue
            d=v.geom.distance(o.geom)-radius-o.radius
            token=o.tag[0]
            if o.net==v.net and d<=.0402:
                near.append(o)
            if v.net!=o.net:
                bound=radius-o.radius if token=="v" else 0.0001 if token in ("p","f") else 0
                nearest=min(nearest,(lower(d-bound),o.tag))
            elif v.gap(o)>0.0001 and d <= 0.0001+(radius-o.radius if token=="v" else 0):
                contacts.add(o.tag)
        for i in hindex.query(v.geom,predicate="dwithin",distance=2.5):
            o=holes[i]
            if o.net!=v.net:
                closest=min(closest,(lower(v.geom.distance(o.geom)-o.radius-radius),o.tag))
        proof=new_area(v,near,mi,masks,radius,contacts)
        record=dict(kind="ring", source=BOARD, key=v.tag, fixed=True,
                    keepout=False, net=v.net, layers=len(v.layers), hole=src["drill"],
                    diameter=src["d"], candidate=round(2*radius,6),
                    ring_min=rules["min_via_annular_width"], drill_min=rules["min_hole_clearance"],
                    copper_min=clearance, edge_min=rules["min_copper_edge_clearance"],
                    copper=nearest[0], drill_gap=closest[0],
                    edge=lower(edge.boundary.distance(v.geom)-radius),
                    extra_contacts=proof["unresolved"], exposed=proof["new_openings"])
        results.append(dict(uid=v.uid, xy=src["xy"], measured=record, copper_item=nearest[1],
                            hole_item=closest[1], proof=proof, verdict=evaluate(record)))
    require(len(set(x["uid"]for x in results))==len(results)==441, "missing or duplicate via")
    return dict(engine="langgraph", source=BOARD, candidates=results, checks={"openings":len(masks)}, envelope=package(board,s["pads"]),
                decision="BLOCK", production=False)
