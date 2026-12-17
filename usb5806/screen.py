"""Independently reconcile the saved copper, the device pin table and AN2316 Table 277."""
import csv, math,sys
from pathlib import Path
from collections import Counter
from shapely.geometry import Point,box
from audit import load,save,require,padmap,ROOT

def rows(path):
    with path.open(encoding='utf-8') as f: return list(csv.DictReader(f))
def dump(path,header,data):
    with path.open('w',newline='',encoding='utf-8') as f:
        f=csv.writer(f,lineterminator='\n')
        f.writerow(header); f.writerows(data)

def verify_connectors(m):
    # Contact locations in each maker's component-side view. Origin = first SuperSpeed row centre.
    pts=padmap(m)
    for i in range(7):
        ref='J'+str(i+1)
        c=m['components'][ref]
        ctr=c['at']
        co=round(math.cos(math.radians(c['angle'])))
        si=round(math.sin(math.radians(c['angle'])))
        require(c['value']==('48393-0003' if i else '692221030100'),'connector SKU '+ref)
        def offset(p):
            x,y=(a-b for a,b in zip(p['at'],ctr))
            return round(x*co-y*si,4),round(x*si+y*co,4)
        pos=[offset(pts[ref,j]) for j in range(1,10)]
        if i:
            expected=[(x,1.50) for x in (-3.50,-1,1,3.50)]+[(x,0) for x in (4,2,0,-2,-4)]
            shell={(x,y,.6,d) for x in (-6.4,6.4) for y,d in ((.75,1.70),(9.25,1.40))}
        else:
            expected=[(1.25,2),(-1.25,2),(-1.25,4),(1.25,4)]+[(x,0) for x in (-4.25,-2.5,0,2.5,4.25)]
            shell={(-6.02,6.71,2.30,2.30),(6.02,6.71,2.30,2.30)}
        require(pos==expected,'mirror or hole shift '+ref)
        for j in range(1,10):require(pts[ref,j]['drill']==[.92 if i==0 and j<=4 else .70]*2,'socket drill '+ref)
        found={(*offset(p),*sorted(p['drill'])) for p in m['pads'] if p['ref']==ref and p['n']=='10'}
        require(found==shell,'shell hole or slot '+ref)
        edge=next(v for v,flag in [(ctr[0]-82,si==-1),(210-ctr[0],si==1),(ctr[1]-37,co==-1),(167-ctr[1],co==1)] if flag)
        require(abs((13.25 if i else 17.01)-edge-(1.25 if i else 2.01))<1e-6,'mouth orientation '+ref)
    for ref in ('J8','J9'):
        pts1=[pts[ref,j]['at'] for j in range(1,7)]
        require(pts1==[[192.,(85.25 if ref=='J8' else 106.25)+2.5*j] for j in range(6)],'feed rotation '+ref)

def contacts(m):
    vias=m['vias']
    copper=[p for p in m['pads'] if p['cu'] and not p['npth']]
    small=[]
    for p in copper:
        if p['drill'][0]:continue
        x,y=p['at'];w,h=p['dims']
        rec=box(x-w/2,y-h/2,x+w/2,y+h/2)
        for v in vias:
            if math.dist(p['at'],v['at'])>max(w,h)+2:continue
            d=Point(v['at']).distance(rec)-v['drill']/2
            small.append((round(d,5),p['ref']+'.'+p['n'],v['net']))
    keep=[q for q in small if q[1]!='U1.101']
    ep=[q for q in small if q[1]=='U1.101' and q[0]<0]
    require(len(ep)==36 and all(k[2]=='GND' for k in ep),'EP via count')
    require(min(keep)[0]>=.18-1e-6,'via in SMT land')
    holes=[q for q in copper if q['drill'][0]]
    slots=[q for q in holes if q['drill'][0]!=q['drill'][1]]
    npth=sum(p['npth'] for p in m['pads'])
    require((len(holes),len(slots),npth)==(101,24,4),'drill groups')
    ann=min(round((v['d']-v['drill'])/2,5) for v in vias)
    via_counts=Counter((v['d'],v['drill']) for v in vias)
    require(ann>=.10,'annular ring')
    return dict(vias=len(vias),via_groups=[dict(land_mm=d,drill_mm=h,count=n) for (d,h),n in sorted(via_counts.items())],
        plated_round=len(holes)-len(slots),plated_slots=len(slots),mounting_npth=npth,
        total_nominal_features=len(holes)+npth+len(vias),thermal_subset_of_vias=len(ep),min_via_annulus_mm=ann,
        closest_hole_to_smd_mm_excluding_ep=min(keep)[0],closest_smd=min(keep)[1],
        method='Conservative pad rectangles and nominal holes. No mask swell, plating, registration, router tool paths or tolerance simulation.')

def geometry(m,root):
    # Nominal coupling and distance to components are taken from exported segment centre lines.
    pads=padmap(m)
    pins={int(r['pin']):r for r in rows(ROOT/'data/pins.csv')}
    port={int(r['pin']):r for r in rows(ROOT/'data/portmap.csv')}
    pairs=load(root/'audit.json')['channels']
    require(len(pins)==100 and len(port)==42,'primary data count')
    lookup={}
    scores=[]
    for item in pairs:
        mode=item['name'].split('_')[-1]
        ref=item['connector']
        for lane in item['lanes']:
            n=lane['pin']
            r=port[n]
            pos=r['function']
            expect=r['physical']
            require(pins[n]['name'].split('/')[0]==pos and r['logical']==expect==str(int(ref[1:])-1),'logical/physical map')
            pol='P' if 'DP' in pos else 'N'
            kind='D' if pos.startswith('USB2') else ('TX' if 'TX' in pos else 'RX')
            require(mode==kind and lane['net'].endswith('_'+pol),'lane agreement')
            plug=pads[ref,lane['socket']]
            if mode=='D': expected_pin=3 if pol=='P' else 2
            elif mode=='TX': expected_pin=(5 if pol=='P' else 6) if ref=='J1' else (9 if pol=='P' else 8)
            else: expected_pin=(8 if pol=='P' else 9) if ref=='J1' else (6 if pol=='P' else 5)
            require(expected_pin==lane['socket'] and plug['net']==lane['net'],'USB physical contact')
            require(plug['name'].rstrip('+-')==mode and plug['name'][-1]==('+' if ((pol=='P')!=(mode!='D' and ref=='J1')) else '-'),'connector contact name')
            tvs=lane['clamp']
            require(m['components'][tvs]['value']=='TPD1E05U06DPYR','clamp type')
            p=pads[tvs,1]
            reach=math.dist(plug['at'],p['at'])
            ret=min(math.dist(pads[tvs,2]['at'],v['at']) for v in m['vias'] if v['net']=='GND')
            require(ret<=.70,'ESD return via distance')
            cap=lane.get('cap')
            lookup[n]=(ref,lane['socket'],plug['name'],tvs,cap or '',lane['net'],lane['copper_mm'])
            scores.append(dict(net=lane['net'],clamp=tvs,connector_to_tvs_xy_mm=round(reach,4),tvs_gnd_pad_to_via_xy_mm=round(ret,4)))
    require(set(lookup)==set(port),'every SS and HS terminal traced')
    pins[101]=dict(name='VSS_EP (local number)',reset='')
    data=[]
    for n,row in pins.items():
        pad=pads['U1',n]
        r=port.get(n,{})
        net=pad['net']
        data.append([n,row['name'],row['reset'],'NC' if net.startswith('unconnected-') else net,
                     r.get('physical',''),r.get('logical',''),*lookup.get(n,('',)*7),r.get('an2316_page','')])
    dump(root/'pin-review.csv',['U1 pin','Function','At reset','PCB at IC','Physical port','Logical port','Socket','Socket pin',
         'Socket function','TVS','DC block','Net at socket','Trace mm','AN2316 page'],data)
    return dict(pins=len(data)-1,land_101='local EP designation',mapped_functions=len(lookup),
        tvs_distance_max_mm=max(q['connector_to_tvs_xy_mm'] for q in scores),clamps=scores)

def run(out):
    m=load(out/'measured.json')
    verify_connectors(m)
    results=dict(holes=contacts(m),interfaces=geometry(m,out),nominal_thickness_mm=1.20,
           recommendation_B_mm=1.6,recommendation_A_mm=1.2,
           B_note='New revision 002.002 permits other thicknesses with process review. Confirm J1 heat profile and retention at 1.2 mm.',
           fabrication=False)
    save(out/'screen.json',results)
    print(results['holes'])
    print('max TVS reach',results['interfaces']['tvs_distance_max_mm'])
if __name__=='__main__':run(Path(sys.argv[1]))
