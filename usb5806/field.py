"""Quasi-static 2D odd-mode finite volumes for a uniform symmetric surface pair.

Distances in mm. Plane and antisymmetry wall at 0 V. Right strip +1 V.
Remote top/right boundaries insulating. Discrete flux gives charge per unit length.
This model cannot predict connector discontinuities, skew, losses or eye margin.
"""
import json, math
from pathlib import Path
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import spsolve
EPS0=8.8541878128e-12
C0=299792458

def grid(edges,dx):
    edges=sorted(set(edges))
    parts=[]
    for a,b in zip(edges,edges[1:]):
        if a < 0.54:
            n=math.ceil((b-a)/dx-1e-9)
            parts.extend(np.linspace(a,b,n,endpoint=False))
        else:
            # Geometric coarsening far from strips
            q=a
            while q < b-1e-9:
                parts.append(q)
                q += max(dx, min(0.08, (q-a)*.09))
    return np.array(parts+[edges[-1]])

def capacity(w=.15,pitch=.40,h=.1,t=.035,er=4.1,m=.012,mr=3.5,dx=.005,extent=2.5):
    a,b=(pitch-w)/2,(pitch+w)/2
    assert 0<a<b<.54 and h+t+m<.54
    x=grid([0,a,b,.54,extent],dx)
    y=grid([0,h,h+t,h+t+m,.54,extent],dx)
    X,Y=np.meshgrid(x,y)
    i=np.arange(X.size).reshape(X.shape)
    strip=(X>=a)&(X<=b)&(Y>=h)&(Y<=h+t)
    fixed=((X==0)|(Y==0)|strip).ravel()
    # Rectangular planarized mask to m above copper when m>0
    cy=(y[:-1]+y[1:])/2
    eu=np.where(cy<h,er,np.where((m>0)&(cy<h+t+m),mr,1.))
    ex=np.diff(x)
    ey=np.diff(y)
    weightx=(np.pad(ex,(1,0))+np.pad(ex,(0,1)))/2
    weighty=(np.pad(ey*eu,(1,0))+np.pad(ey*eu,(0,1)))/2
    gh=weighty[:,None]/ex
    gv=np.outer(eu/ey,weightx)
    j=np.r_[i[:,:-1].ravel(),i[:-1,:].ravel()]
    k=np.r_[i[:,1:].ravel(),i[1:,:].ravel()]
    d=np.r_[gh.ravel(),gv.ravel()]
    A=coo_matrix((np.r_[d,d,-d,-d],(np.r_[j,k,j,k],np.r_[j,k,k,j])),shape=(X.size,X.size)).tocsr()
    v=strip.ravel().astype(float)
    rhs=-(A@v)[~fixed]
    v[~fixed]=spsolve(A[~fixed,:][:,~fixed],rhs)
    q=A@v
    assert abs(q.sum())<1e-7 and v.min()>-1e-8 and v.max()<1.0000001
    return EPS0*q[strip.ravel()].sum()

def impedance(**params):
    cap=capacity(**params)
    air=capacity(**{**params,'er':1.,'mr':1.})
    return dict(params=params,Zdiff_ohm=round(2/(C0*math.sqrt(cap*air)),3),
                Codd_pF_m=round(cap*1e12,4),Cair_pF_m=round(air*1e12,4),
                delay_ps_mm=round(1e9/C0*math.sqrt(cap/air),4))


def sweep():
    models={
        'nominal': {},
        'limit_near':dict(extent=1.55), 'limit_far':dict(extent=4.0),
        'no_mask':dict(m=0), 'narrow':dict(w=.145), 'wide':dict(w=.175),
        'thin_dielectric':dict(h=.09),'thick_dielectric':dict(h=.11),
        'low_Dk':dict(er=3.8),'high_Dk':dict(er=4.4),
        'tight':dict(pitch=.36),'spread':dict(pitch=.44),
        'stress_low_Z':dict(w=.175,h=.09,er=4.4,t=.04),
        'stress_high_Z':dict(w=.145,h=.11,er=3.8,t=.030),
        'uncoupled_contact_screen':dict(pitch=.84)}
    def case(**d):
        return impedance(**dict(dict(w=.16,pitch=.40,h=.100,t=.035,er=4.1,m=.012,mr=3.5,dx=.004,extent=2.5),**d))
    g=[case(dx=d) for d in (.010,.006,.004,.0025,.0016)]
    a={name:case(**d) for name,d in models.items()}
    if abs(g[-1]['Zdiff_ohm']-g[-2]['Zdiff_ohm'])>.7: raise ValueError('refine grid')
    if abs(a['limit_near']['Zdiff_ohm']-a['limit_far']['Zdiff_ohm'])>.6: raise ValueError('extend domain')
    if not a['narrow']['Zdiff_ohm']>a['nominal']['Zdiff_ohm']>a['wide']['Zdiff_ohm']: raise ValueError('width trend')
    if not a['thin_dielectric']['Zdiff_ohm']<a['nominal']['Zdiff_ohm']<a['thick_dielectric']['Zdiff_ohm']: raise ValueError('height trend')
    return dict(convergence=g,scenarios=a,assumptions='2D odd mode, rectangular trace, uniform filled mask, no roughness, dispersion, discontinuities or losses. Stress cases are hypotheses, not fab tolerances.')

if __name__=='__main__':
    import sys
    s=sweep()
    Path(sys.argv[1]).write_text(json.dumps(s,indent=2)+'\n')
    print([(a['params']['dx'],a['Zdiff_ohm']) for a in s['convergence']])
    print({k:v['Zdiff_ohm'] for k,v in s['scenarios'].items()})
