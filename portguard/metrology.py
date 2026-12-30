"""Supplementary measurements on the exact KiCad export. No path synthesis."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import combinations
import json
import math
from pathlib import Path
import sys

from shapely import LineString, Point, STRtree, box, union_all
from portguard.copper import solid
from portguard.audit import require

@dataclass(frozen=True)
class Element:
    uid: str
    tag: str
    net: int
    layers: tuple
    geom: object
    radius: float

    def gap(self,b):
        return self.geom.distance(b.geom)-self.radius-b.radius


def primitives(s):
    copper,holes=[],[]
    for kind in ['pads','vias','tracks','filled']:
        for i,o in enumerate(s[kind],1):
            def part(shape,r=0,ls=None):
                return Element(o['uid'],kind[0]+str(i),o['net'],
                               tuple(ls if ls is not None else o['layers']),shape,r)
            if kind=='tracks':
                copper.append(part(LineString([o['a'],o['b']]),o['w']/2,[o['layer']]))
            elif kind=='vias':
                p=Point(o['xy'])
                copper.append(part(p,o['d']/2))
                holes.append(part(p,o['drill']/2))
            elif kind=='filled':
                if o['points']:
                    copper.append(part(union_all([solid(p) for p in o['points']]),0,[o['layer']]))
            else:
                if o['hole']:
                    x,y=o['drill']
                    if x==y:
                        # These four pad families have centred, round drills.
                        lo,bt,hi,tp=solid(o['hole'][0]).bounds
                        require(math.dist([(lo+hi)/2,(bt+tp)/2],o['xy'])<0.0002,'offset drill')
                        holes.append(part(Point(o['xy']),x/2))
                    else:
                        holes.append(part(union_all([solid(r)for r in o['hole']])))
                if o['plated'] or not o['hole']:
                    for layer,polys in o['copper'].items():
                        copper.append(part(union_all([solid(r)for r in polys]),0,[int(layer)]))
    return copper,holes


def drill_scan(copper,holes,gap=0.25):
    # Directed drill-to-foreign-copper pairs, one record per object pair across all layers.
    tree=STRtree([o.geom for o in copper])
    widest=max(o.radius for o in copper)
    collisions={}
    for h in holes:
        for idx in tree.query(h.geom,predicate='dwithin',distance=gap+widest+h.radius+0.00012):
            c=copper[idx]
            if (c.net and c.net==h.net) or h.uid==c.uid:
                continue
            layers=set(h.layers)&set(c.layers)
            if not layers:continue
            distance=h.gap(c)
            if distance>=gap-1e-9:continue
            k=h.uid,c.uid
            if k not in collisions:
                collisions[k]=dict(drill=h.uid,copper=c.uid,d=h.tag,c=c.tag,nets=[h.net,c.net],
                                   xy=list(h.geom.centroid.coords[0]),layers=[],mm=round(distance,7))
            r=collisions[k]
            r['layers']=sorted(set(r['layers'])|layers)
            r['mm']=min(r['mm'],round(distance,7))
    return list(collisions.values())


def nearest(a,others):
    dist,b=min(((a.gap(o),o) for o in others if o.uid!=a.uid and o.net!=a.net
                and set(a.layers)&set(o.layers)),key=lambda p:p[0])
    return dict(mm=round(dist,7),key=b.tag,net=b.net,uid=b.uid)


def battery(s,copper,holes):
    records=[]
    # Actual outline is a 50.8 x 22.86 mm rectangle with four R2.54 corners.
    edge=box(137.05,94.06,182.77,111.84).buffer(2.54,quad_segs=192)
    for e in copper:
        if e.net!=107 or e.tag[0]!='t':continue
        d=nearest(e,holes)
        c=nearest(e,copper)
        clearance=edge.boundary.distance(e.geom)-e.radius if edge.covers(e.geom)else -e.radius
        records.append(dict(uid=e.uid,key=e.tag,drill=d,copper=c,edge=round(clearance,7)))
    return records


def measurements(s):
    cs,hs=primitives(s)
    require(len(hs)==512 and len({h.uid for h in hs})==512,'wrong drill set')
    drills=drill_scan(cs,hs)
    rings=[dict(uid=v['uid'],net=v['net'],xy=v['xy'],width=round((v['d']-v['drill'])/2,6))
           for v in s['vias'] if (v['d']-v['drill'])/2<0.1-1e-9]
    return dict(board=s['sha256'],drills=drills,rings=rings,rail=battery(s,cs,hs))


def verify_report(data,report):
    hits={frozenset((v['drill'],v['copper']))for v in data['drills']}
    rings={v['uid']for v in data['rings']}
    odd=[]
    for v in report['violations']:
        uids=frozenset(t['uuid'] for t in v['items'])
        if (v['type']=='hole_clearance' and uids not in hits or
            v['type']=='annular_width' and not uids<=rings):
            odd.append(v)
    return odd


if __name__=='__main__':
    d=Path(sys.argv[1])
    s=json.loads((d/'snapshot.json').read_bytes())
    data=measurements(s)
    odd=verify_report(data,json.loads((d/'DRC.json').read_bytes()))
    print('drills',len(data['drills']),'rings',len(data['rings']),'unmatched',len(odd),str(odd[:1])[:260])
    print('touched counts',Counter(t['c'][0]for t in data['drills']))
    print('VBATT exceptions',[(t['key'],t['drill']['mm'],t['copper']['mm'],t['edge'])for t in data['rail']
                              if t['drill']['mm']<.25 or t['copper']['mm']<.0889 or t['edge']<.5])
    with Path(sys.argv[2]).open('x',encoding='utf-8')as f:
        json.dump(data,f,separators=(',',':'),allow_nan=False)
