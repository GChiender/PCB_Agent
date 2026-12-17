"""Solve control connections once. Windows redraw only consumes the reviewed waypoints."""
from pathlib import Path
import ctypes, subprocess, tempfile, json, os
import numpy as np
import shapely as sh
from geometry_check import items,diagnostics,close_pairs
from placement import fixed
from circuit import PCTL,ROOT
from geometry import WIDTH,HEIGHT

N=10
W,H=int(WIDTH*N+1),int(HEIGHT*N+1)
GRID=np.mgrid[:H,:W].astype(float)
X=(GRID[1]-(W-1)/2)/N
Y=(GRID[0]-(H-1)/2)/N

def grid_idx(x,y):
    return int(round((y+HEIGHT/2)*N))*W+int(round((x+WIDTH/2)*N))
def decode(i):
    return int(i//(W*H)),((i%W-W//2)/N,((i%(W*H))//W-H//2)/N)

def paint(arr,poly,margin,value):
    poly=poly.buffer(margin,quad_segs=16)
    a,b,c,d=poly.bounds
    region=np.s_[max(0,int((b+HEIGHT/2)*N)):int((d+HEIGHT/2)*N)+2,
                 max(0,int((a+WIDTH/2)*N)):int((c+WIDTH/2)*N)+2]
    sh.prepare(poly)
    mask=sh.intersects_xy(poly,X[region],Y[region])
    block=arr[region]
    block[mask]=np.maximum(block[mask],value)

class Solver:
    def __init__(self,b,so):
        self.so=ctypes.CDLL(str(so))
        self.so.route.argtypes=[ctypes.c_int]*2+[ctypes.c_void_p]*3+[ctypes.c_int]*2+[ctypes.c_void_p]+[ctypes.c_int]*3
        self.b=b
        self.cost=np.zeros((2,H,W),np.uint8)
        self.fixed=np.zeros_like(self.cost)
        self.vb=np.zeros((H,W),np.uint8)
        self.vb[:]=((abs(X)>WIDTH/2-.9)|(abs(Y)>HEIGHT/2-.9))
        self.fixed[:]=self.vb
        self.own={}
        for n,l,poly,label,tag in items(b):
            slots=[0,1] if l=='*' else ['FB'.index(l)]
            controllable=n is not None and (n.startswith('PRT_CTL') or n in ('VBUS_DET','RESET_N'))
            if controllable:
                self.own.setdefault(n,[]).append((poly,slots))
            if tag=='hole' and label.startswith('H'):
                poly=poly.buffer(2.4)
            hf=tag in ('paired','D transfer','clock') or (n and n.startswith(('UP_','P1_','P2_','P3_','P4_','P5_','P6_')) and not n.endswith('VBUS'))
            for slot in slots:
                if not controllable: paint(self.fixed[slot],poly,.212,1)
                if hf:
                    paint(self.cost[slot],poly,.95 if l!='B' else .59,42)
            # Keep all new holes away from high-speed traces and same-net pads.
            paint(self.vb,poly,1.08 if hf else .394,1)
        for pin in [24,25,*PCTL]:
            a=b.point('U1',pin)
            z=(6.80 if a[0]>0 else -6.80,a[1])
            poly=sh.LineString([a,z]).buffer(.075)
            self.own[b.net('U1',pin)].append((poly,[0]))
            paint(self.vb,poly,.39,1)
    def solve(self,net,za,zb,direction):
        own=self.fixed.copy()
        for n,regions in self.own.items():
            if n!=net:
                for poly,slots in regions:
                    for k in slots: paint(own[k],poly,.212,1)
        buf=np.empty(20000,dtype=np.int32)
        n=self.so.route(W,H,own.ctypes.data,self.vb.ctypes.data,self.cost.ctypes.data,
                        grid_idx(*za),grid_idx(*zb),buf.ctypes.data,len(buf),810,direction)
        if n<=0: raise RuntimeError(f'route {net} {za} -> {zb} status {n}')
        data=[decode(int(i)) for i in reversed(buf[:n])]
        pts=[data[0]]
        for i in range(1,len(data)-1):
            if buf[n-i-1]-buf[n-i-2]!=buf[n-i]-buf[n-i-1]: pts.append(data[i])
        pts.append(data[-1])
        for (k,p),(l,q) in zip(pts,pts[1:]):
            if k==l:
                poly=sh.LineString([p,q]).buffer(.075)
                self.own.setdefault(net,[]).append((poly,[k]))
                paint(self.vb,poly,.39,1)
            else:
                poly=sh.Point(p).buffer(.25)
                self.own.setdefault(net,[]).append((poly,[0,1]))
                paint(self.vb,poly,.39,1)
        return [net,pts]

def replay(b,paths):
    for net,pts in paths:
        z=[pts[0][1]]
        l=0
        for k,q in pts[1:]:
            if k!=l:
                assert q==z[-1]
                b.trace(net,'FB'[l],.15,z,'control')
                b.via(net,q,.50,.25,'control')
                z=[q]
                l=k
            else: z.append(q)
        assert l==0
        b.trace(net,'F',.15,z,'control')

def solve():
    b=fixed()
    jobs=[(24,'U10',4),(25,'R10',1)]+[(p,f'U{2+i}',3) for i,p in enumerate(PCTL)]
    jobs+=[('R10','U8',1),('U8','U9',1)]
    with tempfile.TemporaryDirectory(prefix='pcb-route-') as tmp:
        so=Path(tmp)/'solve.so'
        subprocess.run(['g++','-O3','-shared','-std=c++17','-fPIC',str(ROOT/'search.cpp'),'-o',so],check=True)
        solver=Solver(b,so)
        paths=[]
        for i in map(int,os.environ.get('ORDER','8 9 4 0 1 2 3 5 6 7').split()):
            a,d,pin=jobs[i]
            if type(a)==int:
                start=b.point('U1',a)
                start=((5.3 if a in (70,62,58,52) else 6.8) if start[0]>0 else -6.8,start[1])
                net=b.net('U1',a)
            else:
                start=b.point(a)
                net=b.net(a)
            assert net==b.net(d,pin)
            direction=-1 if type(a)!=int else (0 if start[0]>b.point("U1",a)[0] else 4)
            net,pts=solver.solve(net,start,b.point(d,pin),direction)
            if type(a)==int:
                pts.insert(0,(0,b.point('U1',a)))
            paths.append([net,pts])
            print(net,len(pts),'points',sum(x[0]!=y[0] for x,y in zip(pts,pts[1:])),'vias',flush=True)
    replay(b,paths)
    diagnostics(b)
    if list(close_pairs(b)): raise ValueError('routing clearance')
    (ROOT/'data'/'controls.json').write_text(json.dumps(paths,separators=(',',':'))+'\n')
if __name__=='__main__': solve()
