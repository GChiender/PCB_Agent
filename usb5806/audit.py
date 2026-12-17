"""Independent, post-KiCad, positive and negative design-review gates.

Do not import the generator or trust its route counters. The measured graph is
built from saved copper coordinates. Distances are geometric, not delays.
"""
from collections import Counter,defaultdict
from pathlib import Path
import csv,hashlib,json,math,sys,xml.etree.ElementTree as ET
import shapely as sh
from shapely.geometry import LineString,Point,Polygon
import numpy as np

ROOT=Path(__file__).resolve().parent
def require(condition,text):
    if not condition: raise ValueError(text)
def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))
def save(path,data):
    Path(path).write_text(json.dumps(data,ensure_ascii=False,allow_nan=False,indent=2)+'\n',encoding='utf-8')
def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def padmap(m):
    out={}
    for p in m['pads']:
        if p['n']:
            key=(p['ref'],int(p['n']))
            if key in out:
                require(p['ref'].startswith('J') and p['n']=='10' and p['net']==out[key]['net'],'repeated pad')
            else: out[key]=p
    return out

def native_checks(folder,m):
    root=ET.parse(folder/'netlist.xml')
    nodes={(a.attrib['ref'],int(a.attrib['pin'])):n.attrib['name'] for n in root.findall('./nets/net') for a in n.findall('node')}
    pats=padmap(m)
    require(len(nodes)==504 and nodes=={k:p['net'] for k,p in pats.items()},'pad/netlist mismatch')
    parts={a.attrib['ref']:(a.findtext('value'),a.findtext('footprint')) for a in root.findall('./components/comp')}
    require(parts=={k:(v['value'],v['footprint']) for k,v in m['components'].items()},'part/netlist mismatch')
    design=load(folder/'design.json')
    spec={(ref,i):net for ref,part in design['parts'].items() for i,net in enumerate(part['nets'],1)}
    norm={k:(None if v.startswith('unconnected-(') else v) for k,v in nodes.items()}
    require(spec==norm,'design/netlist mismatch')
    require(len(parts)==156 and len(set(norm.values())-{None})==99,'population')
    require(all(len([1 for v in nodes.values() if v==x])==1 for x in nodes.values() if x.startswith('unconnected-(')),'NC merged')
    erc=[v for s in load(folder/'erc.json')['sheets'] for v in s['violations']]
    drc=load(folder/'drc.json')
    require(not erc and not any(drc[x] for x in ('schematic_parity','unconnected_items','violations')),'KiCad violations')
    cfg=load(folder/'USB5806_Lab.kicad_pro')
    settings=cfg['board']['design_settings']
    require(not settings.get('drc_exclusions'),'DRC exclusions')
    require(not [k for k,v in settings['rule_severities'].items() if v=='ignore'],'disabled DRC checks')
    require(settings['rules']['min_clearance']==.12 and cfg['net_settings']['classes'][0]['clearance']==.12,'wrong clearance')
    return dict(parts=len(parts),pins=len(nodes),nets=99,unconnected_markers=list(norm.values()).count(None),
                drc=0,erc=0,parity=0,unrouted=0,exclusions=0,ignored_drc_rules=0,version=m['version'])

def design_checks(m):
    pads=padmap(m)
    def n(ref,pin):
        return pads[ref,pin]['net']
    def pins(ref,*nets):
        require([n(ref,i) for i in range(1,len(nets)+1)]==list(nets),'pin map '+ref)
    def single(ref,i):
        require(n(ref,i).startswith('unconnected-('),f'{ref}.{i} should be isolated')
    def value(ref):
        return m['components'][ref]['value']
    ctl=[70,62,58,57,52,51]
    require(value('U1')=='USB5806/KD','training variant')
    require(m['layers']==['F.Cu','In1.Cu','In2.Cu','In3.Cu','In4.Cu','B.Cu'] and m['thickness']==1.20,'layer stack')
    lo,hi=m['bounds']
    require([y-x for x,y in zip(lo,hi)]==[128,130],'outline')
    holes=[p for p in m['pads'] if p['npth']]
    require(len(holes)==4 and all(p['drill']==[3.2,3.2] for p in holes),'M3 clearance')
    require(sorted((p['at'][0]-lo[0],p['at'][1]-lo[1]) for p in holes)==[(6,6),(6,124),(122,6),(122,124)],'mount positions')
    with (ROOT/'data/pins.csv').open() as f: db=list(csv.DictReader(f))
    require(len(db)==100 and all(pads['U1',int(r['pin'])]['name']==r['name'].replace('/','_') for r in db),'silicon map')
    for i in (4,22,50,53,55,56,60,61,63,69,71,74,75,77,79,80,81,82,84,85): single('U1',i)
    require(n('U1',101)=='GND' and pads['U1',101]['dims']==[8.1,8.1],'EP')
    ox,oy=pads['U1',101]['at']
    for pin in range(1,101):
        t=round(((pin-1)%25-12)*.4,2)
        x,y=[(-5.85,t),(t,5.85),(5.85,-t),(-t,-5.85)][(pin-1)//25]
        pad=pads['U1',pin]
        require(math.dist(pad['at'],(ox+x,oy+y))<1e-6 and sorted(pad['dims'])==[.2,1.05],'QFN pitch / pin '+str(pin))
    thermal={(round(a-ox,2),round(b-oy,2)) for v in m['vias'] for a,b in [v['at']] if v['net']=='GND' and v['drill']==.33}
    require(thermal=={(round(1.2*x-3,2),round(1.2*y-3,2)) for x in range(6) for y in range(6)},'thermal')
    pst=[p for p in m['pads'] if p['ref']=='U1' and not p['n']]
    require(len(pst)==36 and not any(x['cu'] for x in pst),'stencil')
    for pin,net in {1:'RBIAS',3:'REF25',20:'CFG_STRAP',21:'FLEX_CMD',23:'GND',24:'VBUS_DET',25:'RESET_N',
                    67:'CFG_BC_EN',68:'CFG_NON_REM'}.items():
        require(n('U1',pin)==net,f'U1.{pin} assignment')
    pins('R1','RBIAS','GND')
    require(value('R1')=='12k 1%','RBIAS value')
    pins('Y1','VDD33','GND','REF25','VDD33')
    for i,pin in enumerate([20,67,68]):
        ref='R'+str(2+i)
        require(value(ref)=='200k 1%','strap resistance')
        pins(ref,n('U1',pin),'GND')
    pins('R5','FLEX_CMD','GND')
    for i,pin in enumerate([76,73,66,65]):
        require(n('U1',pin)=='C_ATTACH'+str(i),'legacy select')
        pins(f'R{6+i}',n('U1',pin),'VDD33')
    pins('J8',*['PORT5V']*3,*['GND']*3)
    pins('J9','VDD12','VDD12','VDD33','GND','GND','GND')
    for j in ('J8','J9'):
        for k in range(1,7):
            pad=pads[j,k]
            require(pad['drill']==[1,1] and math.dist(pad['at'],pads[j,1]['at'])==(k-1)*2.5,'wire-in K6')
    pins('R10','RESET_N','VDD33')
    require(value('R10')=='12k 1%','reset pullup range')
    require(value('Y1')=='ASE-25.000MHz-L-R-T','oscillator grade')
    require(value('U10')=='SN74LVC1G17DBVR','partial power down')
    require(value('C20')=='100n 16V','upstream capacitance')
    require(value('R5')=='10k 1%' and all(value('R'+str(i))=='10k 1%' for i in range(6,10)),'mode strapping')
    for i in (8,9):
        u='U'+str(i)
        require(value(u)==('TPS3808G12DBVR' if i==8 else 'TPS3808G33DBVR'),'reset SKU')
        single(u,4)
        pins(u,'RESET_N','GND','VDD33',n(u,4),'VDD12' if i==8 else 'VDD33','VDD33')
    pins('U10',n('U10',1),'HOST_SENSE','GND','VBUS_DET','VDD33')
    pins('R11','HOST_VBUS','HOST_SENSE')
    pins('R12','HOST_SENSE','GND')
    pins('R13','VBUS_DET','GND')
    require([value('R'+str(n)) for n in (11,12,13)]==['12k 1%','22k 1%','10k 1%'],'sense circuit')
    require({k for k,x in pads.items() if x['net']=='HOST_VBUS'}=={('J1',1),('R11',1),('C20',1)},'VBUS isolation')
    det=[]
    for j,q in enumerate([int(r['pin']) for r in db if r['name'] in ('VDD33','VDD12')],1):
        v=db[q-1]['name']
        require(n('U1',q)==v,'supply pin '+str(q))
        ref='C'+str(j)
        pins(ref,v,'GND')
        require(value(ref)=='100n 10V','decoupling '+ref)
        x=pads['U1',q]['at'];y=pads[ref,1]['at']
        length=min(math.dist(x,p['at'])+math.dist(p['at'],y) for p in m['vias'] if p['net']==v)
        require(length<=2.5 and pads[ref,1]['layer']=='B.Cu','local decoupling distance')
        det.append(dict(pin=q,ref=ref,rail=v,via_path_xy_mm=round(length,4)))
    require(len(det)==19,'19 bypass')
    for j,pin in enumerate(ctl,1):
        u='U'+str(j+1)
        wire='PRT_CTL'+str(j)
        power=f'P{j}_VBUS'
        require({k for k,x in pads.items() if x['net']==wire}=={('U1',pin),(u,3),(u,4)},'port control '+wire)
        require(value(u)=='TPS2553DBVR','switch polarity')
        require(value('C'+str(50+j))=='150u 10V BIN','bulk capacitance')
        pins(u,'PORT5V','GND',wire,wire,f'ILIM{j}',power)
        pins('R'+str(20+j),f'ILIM{j}','GND')
        require(value('R'+str(20+j))=='20k 1%','ILIM resistance')
        pins('C'+str(50+j),power,'GND')
        require(n('J'+str(j+1),1)==power,'downstream supply')
    for j in range(7):
        u='J'+str(j+1)
        require(n(u,4)==n(u,7)=='GND','connector returns')
        for ref in ('R'+str(30+j),'C'+str(60+j)): pins(ref,'SHIELD'+str(j),'GND')
        require(value('R'+str(30+j))=='330R 1%' and value('C'+str(60+j))=='100n 50V','shield values')
        require(n(u,10)=='SHIELD'+str(j),'shield')
    return dict(thermal_holes=len(thermal),ep_paste_percent=round(100*sum(x['dims'][0]*x['dims'][1] for x in pst)/8.1**2,2),
                bypass=det,physical_pad_count=len([p for p in m['pads'] if p['cu'] and not p['npth']]),
                plated_slots=sum(x['drill'][0]!=x['drill'][1] for x in m['pads']),vias=len(m['vias']),tracks=len(m['tracks']))

def planes(m):
    fills={}
    for z in m['zones']:
        require(len(z['rings'])==1 and z['area']>0,'broken power island')
        # Remove the zero-width cuts KiCad uses to serialize interior contours.
        g=Polygon(z['rings'][0]).buffer(0)
        require(abs(g.area-z['area'])<.08,'zone area disagreement')
        sh.prepare(g)
        fills[z['layer'],z['net']]=g
    require(set(fills)=={('In1.Cu','GND'),('In4.Cu','GND'),('In2.Cu','VDD12'),
                       ('In3.Cu','VDD33'),('In3.Cu','PORT5V')},'reference layers')
    return fills

def point(p,l=None):
    return (l or p['layer'],*p['at'])
def channel_checks(m):
    pads=padmap(m)
    pins=defaultdict(set)
    for k,p in pads.items(): pins[p['net']].add(k)
    tracks=defaultdict(list)
    for t in m['tracks']: tracks[t['net']].append(t)
    vias=defaultdict(list)
    for v in m['vias']: vias[v['net']].append(v)
    records=[]
    for idx,base in enumerate([94,6,13,28,35,43,86]):
        tag=f'P{idx}' if idx else 'UP'
        ref='J'+str(idx+1)
        for kind,offset,esdo,order in [('TX',2,0,(9,8) if idx else (5,6)),
                                      ('RX',5,2,(6,5) if idx else (8,9)),
                                      ('D',0,4,(3,2))]:
            pair=dict(name=f'{tag}_{kind}',connector=ref,lanes=[])
            for s in (0,1):
                n=f'{tag}_{kind}_'+('N' if s else 'P')
                start=('U1',base+offset+s);end=(ref,order[s])
                tvs=('D'+str(1+6*idx+esdo+s),1)
                require(pads[end]['net']==n and pads[tvs]['net']==n and pads[tvs[0],2]['net']=='GND',n+' polarity or clamp')
                leadnets=[n]
                cap=None
                if kind=='TX':
                    cap=f'C{100+idx*2+s}'
                    leadnets.insert(0,n[:-1]+'IC_'+n[-1])
                    require(m['components'][cap]['value']=='100n 16V' and
                            pins[leadnets[0]]=={start,(cap,1)} and pins[n]=={end,tvs,(cap,2)},n+' series')
                else: require(pins[n]=={start,end,tvs},n+' extra load')
                graph=defaultdict(list)
                def edge(p,q):
                    graph[p].append(q);graph[q].append(p)
                length=0
                via_count=0
                nearest=0
                for code in leadnets:
                    for t in tracks[code]:
                        dx=abs(t['a'][0]-t['b'][0]);dy=abs(t['a'][1]-t['b'][1])
                        require(t['w']==.16 and min(dx,dy,abs(dx-dy))<.000002,n+' width/angle')
                        require(t['layer'] in (['F.Cu','B.Cu'] if kind=='D' else ['F.Cu']),n+' layer')
                        require(abs(t['length']-math.hypot(dx,dy))<.000002,n+' length')
                        edge((t['layer'],*t['a']),(t['layer'],*t['b']))
                        length+=t['length']
                    for v in vias[code]:
                        require(v['layers']==m['layers'] and v['drill']==.2,n+' transition')
                        edge(point(v,'F.Cu'),point(v,'B.Cu'))
                        via_count+=1
                        nearest=min(math.dist(v['at'],x['at']) for x in vias['GND'])
                require(via_count==(1 if kind=='D' else 0),n+' via count')
                if cap: edge(point(pads[cap,1]),point(pads[cap,2]))
                a=point(pads[start])
                z=point(pads[end],'B.Cu' if kind=='D' else 'F.Cu')
                require(len(graph[a])==len(graph[z])==1 and point(pads[tvs]) in graph,n+' endpoints or TVS bypass')
                seen=set()
                while a!=z:
                    require(a not in seen,n+' loop')
                    seen.add(a)
                    nxt=[x for x in graph[a] if x not in seen]
                    require(len(nxt)==1,n+' stub or break')
                    a=nxt[0]
                require(len(graph)==len(seen)+1,n+' disconnected copper')
                pair['lanes'].append(dict(net=n,pin=start[1],socket=end[1],clamp=tvs[0],cap=cap,
                    vias=via_count,return_mm=round(nearest,4) if nearest else None,copper_mm=round(length,6),
                    nominal_with_gap_and_barrel_mm=round(length+(1.0 if cap else 0)+via_count*m['thickness'],6)))
            pos,neg=pair['lanes']
            pair['skew_mm']=round(abs(pos['copper_mm']-neg['copper_mm']),6)
            pair['limit_mm']=1.25 if kind=='D' else .05
            require(pair['skew_mm']<=pair['limit_mm'],pair['name']+' length delta')
            records.append(pair)
    return records

def si_geometry(m,channels,fills=None):
    if fills is None: fills=planes(m)
    names={}
    for pair in channels:
        for w in pair['lanes']:
            net=w['net']
            names[net]=pair['name']
            if w['cap']: names[net[:-1]+'IC_'+net[-1]]=pair['name']
    out={}
    terminals=[p for p in m['pads'] if p['net'] in names and p['ref'].startswith('J')]
    holes=[p for p in m['vias'] if p['net'] in names]
    for layer,groundlayer in [('F.Cu','In1.Cu'),('B.Cu','In4.Cu')]:
        plane=fills[groundlayer,'GND']
        ts=[t for t in m['tracks'] if t['layer']==layer]
        lines=[LineString([t['a'],t['b']]) for t in ts]
        tree=sh.STRtree(lines)
        fanout=sh.box(146-9.4,102-9.4,146+9.4,102+9.4)
        outside_fanout={}
        width_area=0
        # Limit the exception to the conductor's own transition/connector pad.
        local={}
        for p in holes+terminals:
            local.setdefault(p['net'],[]).append(Point(p['at']).buffer(.55 if p in holes else .98))
        local={n:sh.union_all(g) for n,g in local.items()}
        result=defaultdict(lambda:dict(total_mm=0,beyond_terminal_clearances_mm=0,inside_clearances_mm=0))
        worst={}
        for idx,t in enumerate(ts):
            key=names.get(t['net'])
            if not key: continue
            r=result[key]
            path=lines[idx]
            r['total_mm']+=path.length
            uncovered=path.difference(plane)
            strip=path.buffer(t['w']/2)
            missing=strip.difference(plane)
            if not missing.is_empty:
                width_area+=(missing.difference(local[t['net']]) if t['net'] in local else missing).area
            outside=uncovered.difference(local[t['net']]).length if t['net'] in local else uncovered.length
            r['beyond_terminal_clearances_mm']+=outside
            r['inside_clearances_mm']+=uncovered.length-outside
            limit=.48 if key.endswith('_D') else .8
            for j in tree.query(path,predicate='dwithin',distance=limit+.8):
                other=ts[j]
                if names.get(other['net'])==key: continue
                gap=path.distance(lines[j])-(t['w']+other['w'])/2
                if gap>=limit-1e-6: continue
                clipped=path.difference(fanout)
                if not clipped.is_empty and other['net']!='GND':
                    d=clipped.distance(lines[j])-(t['w']+other['w'])/2
                    if d<limit-1e-6:
                        label=key+' / '+other['net']
                        outside_fanout[label]=round(min(d,outside_fanout.get(label,1000)),6)
                # Report per-pair exposure, with the worst segment's counterpart.
                tkey=(key,names.get(other['net'],other['net']))
                if tkey not in worst or gap<worst[tkey]['gap_mm']:
                    worst[tkey]=dict(pair=key,other=tkey[1],gap_mm=round(gap,5),target_mm=limit,
                                     at=[round(x,3) for x in sh.shortest_line(path,lines[j]).coords[0]])
        out[layer]=dict(reference=groundlayer,uncovered_strip_mm2=round(width_area,7),
                        signal_gap_flags_outside_18p8mm_square=outside_fanout,per_pair={n:{k:round(v,5) for k,v in d.items()} for n,d in result.items()},
                        track_spacing_review=sorted(worst.values(),key=lambda t:t['gap_mm']))
    return out

def check_escape(m):
    # U1.58 has an inward launch. Reserve the first 0.9 mm outwards as a
    # diagnostic keep-clear window for adjacent output tracks during routing.
    launch=padmap(m)['U1',58]['at']
    end=(launch[0]+.75,launch[1])
    for t in m['tracks']:
        if t['layer']=='F.Cu' and t['net']!='PRT_CTL3':
            require(Point(end).distance(LineString([t['a'],t['b']]))>=t['w']/2+.075+.12-1e-6,
                    'U1.58 escape reserved for PRT_CTL3')

def guard_geometry(geo):
    require(not any(g['uncovered_strip_mm2']>1e-6 for g in geo.values()),'ground void outside own antipad')
    require(not any(g['signal_gap_flags_outside_18p8mm_square'] for g in geo.values()),'remote crosstalk spacing')

def report(folder):
    m=load(folder/'measured.json')
    a=native_checks(folder,m)
    b=design_checks(m)
    channels=channel_checks(m)
    geo=si_geometry(m,channels)
    guard_geometry(geo)
    check_escape(m)
    r=dict(native=a,board=b,channels=channels,geometry=geo,
           files={f:sha(folder/f) for f in ('USB5806_Lab.kicad_pcb','USB5806_Lab.kicad_sch','netlist.xml','measured.json','design.json')})
    save(folder/'audit.json',r)
    print(a)
    print(len(channels),'pairs, max skew',max(p['skew_mm'] for p in channels),'mm')
    for layer,d in geo.items():
        print(layer,'extra voids',[(k,v['beyond_terminal_clearances_mm']) for k,v in d['per_pair'].items() if v['beyond_terminal_clearances_mm']>.00001])
        print('spacing reviews',len(d['track_spacing_review']),d['track_spacing_review'][:2])
    print('ground return max',max(p['return_mm'] or 0 for z in channels for p in z['lanes']))
    return r
if __name__=='__main__': report(Path(sys.argv[1]))
