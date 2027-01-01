"""Metrics on already drawn straight segments. Input row = (layer, width_nm, x1, y1, x2, y2)."""
from collections import Counter, defaultdict,deque
from math import gcd,dist,hypot,fsum

def intervals(rows,strict):
    lines=defaultdict(list)
    for l,w,x,y,u,v in rows:
        i,j=u-x,v-y
        q=gcd(i,j)
        if q==0:raise ValueError('zero stroke')
        i,j=i//q,j//q
        if i<0 or (not i and j<0):i,j=-i,-j
        a,b=sorted([x*i+y*j,u*i+v*j])
        lines[(l,w if strict else None,i,j,x*j-y*i)].append((a,b))
    for k,cols in list(lines.items()):
        merged=[]
        for a,b in sorted(cols):
            if not merged or a>merged[-1][1]:merged.append([a,b])
            else:merged[-1][1]=max(b,merged[-1][1])
        lines[k]=merged
    return lines

def overlap(a,b):
    """Common centreline in mm, then common width on that same layer and centreline."""
    totals=[]
    for strict in (False,True):
        u,v=intervals(a,strict),intervals(b,strict)
        parts=[]
        for k in sorted(u.keys()&v.keys()):
            norm=hypot(k[2],k[3])
            for p,q in u[k]:
                for r,s in v[k]:
                    z=min(q,s)-max(p,r)
                    if z>0:parts.append(z/norm)
        totals.append(round(fsum(parts)/1e6,9))
    return totals

def centres(rows):
    width=Counter();lengths=Counter()
    graph=defaultdict(list)
    for l,w,x,y,u,v in rows:
        mm=dist((x,y),(u,v))/1e6
        width[w]+=mm;lengths[l]+=mm
        graph[l,x,y].append((u-x,v-y,w))
        graph[l,u,v].append((x-u,y-v,w))
    turns=0;changes=0
    for pairs in graph.values():
        if len(pairs)!=2:continue
        (i,j,w),(k,m,t)=pairs
        if i*m!=j*k:turns+=1
        if w!=t:changes+=1
    dominant=[w for w in width if abs(width[w]-max(width.values()))<1e-10]
    return dict(length=round(fsum(width.values()),9),primary=dominant[0] if len(dominant)==1 else None,
        widths=[[n,round(v,9)]for n,v in sorted(width.items())],
        layers=sorted(lengths),turns=turns,steps=changes,count=len(rows),minimum=min(width,default=None))

def span(rows,holes,start,end,*,grid=0,radii=(0,0)):
    """Follow a single continuous chain. Ambiguous topology, offsets and breaks remain unmeasured."""
    via=set(map(tuple,holes))
    start=tuple(start);end=tuple(end)
    def node(layer,p):
        if p in via:return (0,*p)
        if grid:
            found=[q for q in via if dist(p,q)<=grid]
            if len(found)==1:return (0,*found[0])
        return (layer,*p)
    s=node(1,start);e=node(1,end)
    layers=defaultdict(set);graph=defaultdict(dict)
    for l,w,x,y,u,v in rows:layers[l].update([(x,y),(u,v)])
    layers[1].update([start,end])
    unknown=dict(mm=None,vias=None,tail=None)
    for l,w,x,y,u,v in rows:
        dx=u-x;dy=v-y
        points=sorted((dx*(i-x)+dy*(j-y),node(l,(i,j)))for i,j in (layers[l]|via)
                      if (j-y)*dx==(i-x)*dy and min(x,u)<=i<=max(x,u)and min(y,v)<=j<=max(y,v))
        for (da,a),(db,b)in zip(points,points[1:]):
            if a==b:
                if grid and a[0]==0:continue
                return unknown
            length=(db-da)/hypot(dx,dy)
            if b in graph[a]:
                if graph[a][b][1]!=l or abs(graph[a][b][0]-length)>1e-5:return unknown
                continue
            graph[a][b]=graph[b][a]=(length,l)
    transitions=[]
    def land(p,limit):
        if p in graph or not limit:return p
        hits=[k for k in graph if k[0]==1 and len(graph[k])==1 and dist(p[1:],k[1:])<=limit]
        if len(hits)!=1:return p
        transitions.append(round(dist(p[1:],hits[0][1:])/1e6,9))
        return hits[0]
    s,e=land(s,radii[0]),land(e,radii[1])
    if s==e or s not in graph or e not in graph:return unknown
    leaves=deque(k for k in graph if k not in (s,e) and len(graph[k])==1)
    while leaves:
        p=leaves.popleft()
        if len(graph[p])==1:
            other=next(iter(graph[p]))
            graph[p].clear();del graph[other][p]
            if len(graph[other])==1 and other not in (s,e):leaves.append(other)
    prev=None;now=s;visited=set();length=[];stack=[]
    while now!=e:
        if now in visited:return unknown
        visited.add(now)
        links=[k for k in graph[now] if k!=prev]
        if len(links)!=1:return unknown
        part,l=graph[now][links[0]]
        length.append(part);stack.append(l)
        prev,now=now,links[0]
    if len(graph[e])!=1:return unknown
    mm=fsum(length)/1e6
    return dict(mm=round(mm,9),offsets=transitions,vias=sum(l!=m for l,m in zip(stack,stack[1:])),tail=round(centres(rows)['length']-mm,9))

