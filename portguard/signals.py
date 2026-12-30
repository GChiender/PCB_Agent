"""Centreline metrology of already drawn signal networks. No CAD writes."""
from collections import defaultdict
from itertools import combinations
import json, math, sys
from pathlib import Path

import networkx as nx
from shapely import LineString, Point, union_all, shortest_line
from portguard.copper import solid,pad_name

# Source, receiving land and optional third contact projection.
TERMS={
    12:('U3.U13','J6.4','R27.2'),87:('U3.R17','J2.11'),
    94:('U3.J1','J4.7','R41.2'),95:('U3.L3','J4.1','R43.2'),
    96:('U3.K3','J4.8','R40.2'),97:('U3.M1','J4.2'),98:('U3.K2','J4.3','R42.2'),
    99:('U3.K1','J4.5'),161:('J2.3','U9.2','C71.1'),162:('J2.7','U9.6','R50.1'),
    163:('J2.6','U9.7','R49.1'),164:('J2.5','U9.8','R48.1'),165:('J2.8','U9.5','R51.1'),
    166:('J2.9','U9.4','R6.1'),167:('J2.10','U9.3','R3.1'),
    168:('J3.B7','R29.2','TP27.1','J3.A7'),169:('J3.A6','R21.1','TP26.1','J3.B6'),
    117:('R29.1','U3.M2'),118:('R21.2','U3.N1','R20.1'),
    136:('R3.2','U3.T17'),137:('R50.2','U3.N4'),138:('R49.2','U3.N3'),
    139:('R48.2','U3.L4'),140:('R51.2','U3.H4'),141:('R6.2','U3.G4'),
}
REVIEW=[1,61,91,135,12,87,99,98,94,96,95,97,161,164,163,162,165,166,167,169,168]
POST={168:117,169:118,162:137,163:138,164:139,165:140,166:141,167:136}
def r(v):return round(v,5)
def centreline(pads,tracks,vias,terminals,*,all_contacts=False):
    # Intersect and split saved centre lines in each layer. No new XY connection across a gap.
    strokes=[(t['layer'],LineString([t['a'],t['b']]),t) for t in tracks]
    marks=defaultdict(set)
    vertices=defaultdict(set)
    graph=nx.Graph()
    for i,(layer,line,t) in enumerate(strokes):
        marks[i].update([0,line.length])
        for j,(other,m,u) in enumerate(strokes[:i]):
            if layer!=other:continue
            overlap=line.intersection(m)
            if overlap.is_empty:continue
            for xy in overlap.coords:
                marks[i].add(line.project(Point(xy)))
                marks[j].add(m.project(Point(xy)))
    offsets={}
    refs=[]
    for p in pads:
        if pad_name(p) not in terminals:continue
        for layer in p['layers']:
            shape=union_all([solid(poly)for poly in p['copper'][str(layer)]])
            refs.append((pad_name(p),p['xy'],layer,shape))
    for i,v in enumerate(vias):
        for layer in v['layers']:
            refs.append(('@'+str(i),v['xy'],layer,Point(v['xy']).buffer(v['d']/2)))
    for ref,xy,layer,shape in refs:
        matches=[]
        for i,(l,line,t) in enumerate(strokes):
            if l==layer and line.distance(shape)<t['w']/2+1e-6:
                matches.append((line.distance(Point(xy)),i,line.project(Point(xy))))
        if matches:
            best=min(matches)[0]
            for gap,i,x in matches:
                if all_contacts or gap<=best+0.000002:
                    marks[i].add(x)
                    node=(layer,*[round(a,6) for a in strokes[i][1].interpolate(x).coords[0]])
                    vertices[ref].add(node)
                    offsets[ref]=max(offsets.get(ref,0),gap)
    for i,(layer,line,t) in enumerate(strokes):
        pts=sorted(marks[i])
        nodes=[(layer,*[round(a,6) for a in line.interpolate(x).coords[0]])for x in pts]
        for a,b in zip(nodes,nodes[1:]):
            if a!=b:graph.add_edge(a,b,length=math.dist(a[1:],b[1:]),key=t['tag'])
    # A barrel or a land has zero contribution to reported XY length.
    for p in pads:
        if pad_name(p) not in terminals:continue
        for i,v in enumerate(vias):
            if (math.dist(p['xy'],v['xy'])<0.000002 and set(p['layers'])&set(v['layers'])):
                vertices[pad_name(p)].update(vertices['@'+str(i)])
    for name,nodes in vertices.items():
        for a,b in combinations(sorted(nodes),2):
            graph.add_edge(a,b,length=0,key=name)
    a,b,*arms=terminals
    def existing(left,right):
        if not left or not right:return None,None
        lengths,paths=nx.multi_source_dijkstra(graph,sorted(left),weight='length')
        matches=sorted((lengths[k],paths[k])for k in right if k in lengths)
        return matches[0] if matches else (None,None)
    length,path=existing(vertices[a],vertices[b])
    info=dict(ends=[a,b],length=r(length) if path else None,extra={},
              offsets={k:r(u)for k,u in offsets.items() if u>0.000002})
    if not path:return info
    info['keys']=list(dict.fromkeys(graph[u][v]['key']for u,v in zip(path,path[1:])
                                    if graph[u][v]['length']))
    for k in arms:
        size,_=existing(vertices[k],set(path))
        info['extra'][k]=r(size) if size is not None else None
    return info


def neighbours(target,clocks):
    found=[]
    for t in target:
        l=LineString([t['a'],t['b']])
        for c in clocks:
            if c['layer']!=t['layer']or c['net']==t['net']:continue
            m=LineString([c['a'],c['b']])
            found.append((l.distance(m)-(c['w']+t['w'])/2,t['tag'],c['tag'],c['net'],t['layer'],
                          list(shortest_line(l,m).coords)))
    if not found:return None
    v,a,b,n,layer,p=min(found)
    return dict(gap=r(v),self=a,other=b,net=n,layer=layer,pos=p)


def drawn_projection(snapshot, number, removed):
    """Omit strokes that leave no copper after drilling. Retain the original track IDs."""
    def take(kind):
        return [q for q in snapshot[kind] if q['net'] == number]
    tracks = [t for t in take('tracks') if t['tag'] not in removed]
    if len(take('tracks'))-len(tracks) != len(removed):
        raise ValueError('unbound erased segment')
    def measure(all_contacts):
        result = centreline(take('pads'),tracks,take('vias'),TERMS[number],all_contacts=all_contacts)
        if (not result['length'] or set(result['extra']) != set(TERMS[number][2:])
                or any(v is None for v in result['extra'].values())):
            raise ValueError('incomplete signal after drilling ' + str(number))
        return result
    primary, alternative = measure(False), measure(True)
    primary['contact'] = dict(length=alternative['length'],extra=alternative['extra'])
    return primary


def compute(s):
    filled=defaultdict(list)
    candidates={1:2,3:2,4:5,6:5}
    for z in s['filled']:
        if z['net']==1:
            filled[z['layer']].extend(solid(ring)for ring in z['points'])
    refs={k:union_all(shapes)for k,shapes in filled.items()}
    for i,t in enumerate(s['tracks'],1):t['tag']='t'+str(i)
    def get(net,kind):return [p for p in s[kind]if p['net']==net]
    clocks=[t for t in s['tracks'] if t['net'] in (3,12,43,87,99)]
    returns=get(1,'vias')
    results={}
    for n in [*REVIEW,107,*POST.values()]:
        pads=get(n,'pads')
        tracks=get(n,'tracks')
        vias=get(n,'vias')
        ls=defaultdict(float)
        widths=defaultdict(float)
        observed=absent=invalid=total=0.
        for t in tracks:
            line=LineString([t['a'],t['b']])
            layer=t['layer']
            total+=line.length
            ls[layer]+=line.length
            widths[t['w']]+=line.length
            if layer in candidates:
                observed+=line.length
                absent+=line.difference(refs[candidates[layer]]).length
            else:invalid+=line.length
        sig=centreline(pads,tracks,vias,TERMS[n]) if n in TERMS else None
        if n in TERMS:
            # Measure to the nearest pad centre projection. Independently check *all*
            # contacts for attachments via another offset, without truncating the recorded line.
            alt=centreline(pads,tracks,vias,TERMS[n],all_contacts=True)
            def finite(q):
                return (q['length'] is not None and q['length']>0 and
                        set(q['extra'])==set(TERMS[n][2:]) and
                        all(x is not None and math.isfinite(x) for x in q['extra'].values()))
            if not finite(alt):raise ValueError('unmeasured signal or branch '+str(n))
            if not finite(sig):
                raise ValueError('unmeasured centreline projection '+str(n))
            sig['contact']={'length':alt['length'],'extra':alt['extra']}
        near=[]
        if n!=1:
            for v in vias:
                gap,pos=min((math.dist(v['xy'],u['xy']),u['xy'])for u in returns)
                near.append(dict(via=v['xy'],gnd=pos,mm=r(gap)))
        item=dict(total=r(total),layers={k:r(x)for k,x in sorted(ls.items())},
                  widths={str(k):r(x)for k,x in sorted(widths.items())},low=min(widths),
                  high=max(widths),vias=len(vias),pads=sorted(set(pad_name(p) for p in pads)),
                  length=sig,returns=near,projected=r(observed),outside=r(absent),other=r(invalid))
        if n in TERMS:
            item['clock']=neighbours(tracks,clocks)
        if n in (168,169,117,118):item['pair']=neighbours(tracks,get({168:169,169:168,117:118,118:117}[n],'tracks'))
        if n==1:item['ground_area']={k:r(g.area)for k,g in refs.items()}
        results[n]=item
    return results


if __name__=='__main__':
    d=Path(sys.argv[1])
    data=compute(json.loads((d/'snapshot.json').read_bytes()))
    for n,item in data.items():
        a=item['length']
        if a:
            print(n,a['length'],a['extra'],a['offsets'],round(item['total'],3))
    with Path(sys.argv[2]).open('x',encoding='utf-8')as f:
        json.dump(data,f,separators=(',',':'),allow_nan=False)
