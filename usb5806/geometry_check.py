"""Fast geometric checks before KiCad's final authoritative DRC."""
import shapely as sh
from shapely.geometry import box,Point,LineString
from geometry import LIB, place, rot, plus, dims
from collections import Counter
from itertools import combinations

def capsule(z,size):
    x,y=z
    w,h=size
    d=min(w,h)
    p=((w-d)/2,(h-d)/2)
    return LineString([plus(z,p),plus(z,rot(p,180))]).buffer(d/2,quad_segs=24)
def rect(z,size):
    x,y=z
    w,h=size
    return box(x-w/2,y-h/2,x+w/2,y+h/2)
def items(b):
    for ref,n,net,z,size,drill,layer in b.pads():
        poly=(capsule if drill[0] else rect)(z,size)
        yield net,'*' if drill[0] else layer,poly,f'{ref}.{n}','hole' if not n else 'pad'
    for net,z,d,h,tag in b.vias:
        yield net,'*',Point(z).buffer(d/2,quad_segs=24),f'V{z}',tag
    for num,(net,l,w,pts,tag) in enumerate(b.tracks):
        yield net,l,LineString(pts).buffer(w/2,quad_segs=24),f'T{num}',tag

def close_pairs(b,clearance=.12):
    data=list(items(b))
    shapes=[item[2] for item in data]
    idx=sh.STRtree(shapes)
    for i,j in idx.query(shapes,predicate='dwithin',distance=clearance-1e-6).T:
        if i>=j: continue
        n,l,poly,label,tag=data[i]
        m,k,p,q,v=data[j]
        if n and n==m: continue
        if l!='*' and k!='*' and l!=k: continue
        yield round(poly.distance(p),5), (n,label,tag), (m,q,v)
def bodies(b):
    for ref,p in b.parts.items():
        if 'z' not in p: continue
        x,y,u,v=LIB[p['fp']]['body']
        x,y=place((x,y),p['z'],p['angle'])
        u,v=place((u,v),p['z'],p['angle'])
        yield ref,p['layer'],box(min(x,u),min(y,v),max(x,u),max(y,v))
def diagnostics(b):
    bad=list(close_pairs(b))
    print('clearance failures',len(bad),Counter((x[2],y[2]) for d,x,y in bad).most_common(10))
    for row in bad[:21]: print(row)
    bad=[]
    for (ref,l,x),(ref2,k,y) in combinations(bodies(b),2):
        if k==l and x.distance(y)<.14999: bad.append([ref,ref2,round(x.distance(y),4)])
    print('near bodies',len(bad),bad[:18])
