"""DC screening of the KiCad zone shapes. Not an electrothermal sign-off."""
import sys,math,json
from pathlib import Path
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import spsolve
from scipy.spatial import cKDTree
import shapely as sh
from audit import load, save, require, planes, padmap

RHO=2.10e-8  # explicit, conservative resistivity scenario (ohm metre)
SQUARE=RHO/35e-6
def potential(polygon,source,sinks,h,box):
    # Polygon including antipads; no copper barrels, no extra R at source nodes.
    x0,y0,x1,y1=box
    yy,xx=np.mgrid[y0+h/2:y1:h,x0+h/2:x1:h]
    active=sh.contains_xy(polygon,xx,yy)
    y,x=yy[active],xx[active]
    index=np.full(active.shape,-1,dtype='int32')
    index[active]=np.arange(len(x))
    i,j=[],[]
    for p,q in [(index[:,:-1],index[:,1:]),(index[:-1],index[1:])]:
        both=(p>=0)&(q>=0)
        a=p[both]; b=q[both]
        ok=sh.contains_xy(polygon,(x[a]+x[b])/2,(y[a]+y[b])/2)
        i.append(a[ok]); j.append(b[ok])
    u,v=np.concatenate(i),np.concatenate(j)
    val=np.ones(u.shape)
    M=coo_matrix((np.r_[val,val,-val,-val],(np.r_[u,v,u,v],np.r_[u,v,v,u])),shape=(len(x),len(x))).tocsr()
    tree=cKDTree(np.stack([x,y],axis=-1))
    d,feed=tree.query(source)
    maxdist=max(d)
    _,labels=connected_components(M,directed=False)
    ids=labels==labels[feed[0]]
    require(ids[feed].all(),'mesh lost feed')
    I=np.zeros(len(x))
    idxs={}
    for ref,p,current in sinks:
        d,i=tree.query(p)
        require(bool(ids[i]),'mesh disconnected '+ref)
        maxdist=max(maxdist,d)
        I[i]+=current
        idxs[ref]=i
    require(maxdist<h*1.30,'mesh roundoff')
    ids[feed]=False
    V=np.zeros(len(x))
    V[ids]=spsolve(M[ids,:][:,ids],I[ids]*SQUARE)
    currents=(M@V)/SQUARE
    require(abs(sum(currents[feed])+sum(I))<.00001,'current balance')
    require(max(abs(currents[ids]-I[ids]))<1e-6,'KCL fail')
    return dict(cells=int(ids.sum()),ampere=round(I.sum(),5),feed_ideal_A=[round(-i,5) for i in currents[feed]],
        worst_mV=round(max(V)*1e3,4),load_mV={r:round(V[i]*1e3,4) for r,i in idxs.items()},
        loss_mW=round(sum(V*I)*1e3,4),max_position_error_mm=round(maxdist,5))

def study(m,h):
    sheets=planes(m)
    pads=padmap(m)
    def z(ref,pin):
        return pads[ref,pin]['at']
    def nearest(net,p):
        return min((v['at'] for v in m['vias'] if v['net']==net),key=lambda q:math.dist(p,q))
    sources={'PORT5V':[z('J8',k) for k in (1,2,3)],'VDD12':[z('J9',1),z('J9',2)],
             'VDD33':[z('J9',3)],'GND':[z(j,k) for j in ('J8','J9') for k in (4,5,6)]}
    loads={s:[] for s in sources}
    for j in range(1,7):
        reg=f'U{j+1}'
        p=z(reg,1)
        local=sorted([v['at'] for v in m['vias'] if v['net']=='PORT5V'],key=lambda a: math.dist(a,p))[:2]
        require(all(math.dist(a,p)<2.5 for a in local),'switch via')
        for k,a in enumerate(local): loads['PORT5V'].append((f'P{j}-{k}',a,.45))
        loads['GND'].append((f'P{j}',z(f'J{j+1}',4),.9))
    for net,amps in [('VDD12',.911),('VDD33',.137)]:
        pins=[p for p in m['pads'] if p['ref']=='U1' and p['net']==net]
        for p in pins:
            loads[net].append(('U1.'+p['n'],nearest(net,p['at']),amps/len(pins)))
    for ref,num,amps in [('U8',6,.0001),('U9',6,.0001),('U10',5,.001),('Y1',4,.013)]:
        loads['VDD33'].append((ref,nearest('VDD33',z(ref,num)),amps))
        loads['GND'].append((ref,nearest('GND',z(ref,3 if ref=='U10' else 2)),amps))
    local=[v for v in m['vias'] if v['drill']==.33 and v['net']=='GND']
    for i,v in enumerate(local):
        loads['GND'].append(('EP'+str(i),v['at'],(.911+.137)/len(local)))
    out={}
    for (l,n),shape in sheets.items():
        if l=='In4.Cu':continue # single return layer scenario
        out[n]=potential(shape,sources[n],loads[n],h,[*m['bounds'][0],*m['bounds'][1]])
        print(h,n,out[n]['worst_mV'],out[n]['feed_ideal_A'],flush=True)
    return out

def main(folder):
    m=load(folder/'measured.json')
    result={str(dx):study(m,dx) for dx in (.5,.25,.20)}
    final=result['0.2']
    convergence={n:round(max(abs(result['0.25'][n]['load_mV'][key]-value) for key,value in d['load_mV'].items()),5)
                 for n,d in final.items()}
    port_results=[]
    for j in range(1,7):
        out=[t for t in m['tracks'] if t['net']==f'P{j}_VBUS' and t['w']==.69]
        require(len(out)==2,'unspecified output geometry')
        l=sum(t['length'] for t in out)
        trace_mv=.9*SQUARE*(l/.69+1.86/.68+1.10/.56)*1000
        plane_mv=max(final['PORT5V']['load_mV'][f'P{j}-{i}'] for i in range(2))
        ret_mv=final['GND']['load_mV'][f'P{j}']
        low=5.1*.99-.9*.135-(plane_mv+ret_mv+trace_mv)*.001
        port_results.append(dict(port=j,trace_mV=round(trace_mv,3),switch_mV=121.5,feed_mV=plane_mv,
                            ground_mV=ret_mv,at_pad_V=round(low,5),remaining_to_4p75_mV=round((low-4.75)*1000,2)))
    mode=dict(model='2D distributed copper screen. Only one return plane. Excludes contact, wire, barrel R, solder, other copper and dynamic impedance.',
              rho_ohm_m=RHO,foil_um=35,equipotential_feeds='J8 and J9 pads',voltages_at_inputs_V=[5.10,1.20,3.30],
              relative_tolerance=.01,assumed_load='6 x 0.9 A + 6 SS/HS typical + assumed auxiliaries. Equal current per hub pin and VIN pair.',
              square_mOhm=SQUARE*1000,mesh=result,refinement_delta_mV=convergence,ports=port_results)
    save(folder/'plane-dc.json',mode)
    print('delta',convergence, 'minimum port V',min(z['at_pad_V'] for z in port_results))
if __name__=='__main__':main(Path(sys.argv[1]))
