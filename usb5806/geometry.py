"""Package and board coordinates. Screen y increases downwards, positive angle CCW."""
from math import hypot
from circuit import G,V5,V12,V33,build

WIDTH,HEIGHT,THICKNESS=128,130,1.20
MID=(146,102)
PW=.16
SITES=((180,16,50),(270,-16,52),(270,16,52),(0,-31,53),(0,0,53),
       (0,31,53),(180,-16,53))
STACK=[('F.Cu',.035),('prepreg',.10),('In1.Cu',.035),('core',.15),
       ('In2.Cu',.035),('prepreg',.49),('In3.Cu',.035),('core',.15),
       ('In4.Cu',.035),('prepreg',.10),('B.Cu',.035)]

def xy(x,y):
    return (round(x,6),round(y,6))
def rot(p,a):
    assert a%90==0
    x,y=xy(*p)
    return ((x,y),(y,-x),(-x,-y),(-y,x))[(a//90)%4]
def plus(p,v):
    return xy(p[0]+v[0],p[1]+v[1])
def place(p,z,a):
    return plus(z,rot(p,a))
def dims(size,a):
    return size if a%180==0 else size[::-1]
def side(n):
    return (270,0,90,180)[(n-1)//25]
def tangent(n):
    return round(((n-1)%25-12)*.4,4)
def lead(n,r=5.85):
    return rot((tangent(n),r),side(n))

# Pad rows use (pin,x,y,w,h,drill X,drill Y). NPTH uses pin 0.
def smd(n,x,y,w,h):
    return (n,x,y,w,h,0,0)
def thru(n,x,y,d,hole):
    return (n,x,y,d,d,hole,hole)

def families():
    lib={}
    def put(name,pads,x1,y1,x2,y2,z):
        lib[name]={'pads':pads,'body':(x1,y1,x2,y2),'height':z}
    pins=[smd(n,*lead(n),*dims((.20,1.05),side(n))) for n in range(1,101)]
    put('VQFN100_KD',pins+[smd(101,0,0,8.1,8.1)],-6,-6,6,6,1)
    for fp,off,l,w,a,b,z in (
            ('R0402',.50,.54,.56,1,.50,.4),('C0402',.50,.54,.56,1,.50,.6),
            ('C0603',.78,.88,.94,1.6,.8,.95),('C0805',.95,1.0,1.35,2,1.25,1.4),
            ('C1210',1.55,1.3,2.7,3.2,2.5,2.7),('E63',2.7,3.5,1.6,6.6,6.6,6.2),
            ('DPY',.35,.30,.50,1,.60,.45)):
        put(fp,[smd(1,-off,0,l,w),smd(2,off,0,l,w)],-a/2,-b/2,a/2,b/2,z)
    put('ASE3225',[smd(i,x,y,1.30,1.10) for i,(x,y) in enumerate(
        ((-1.05,.825),(1.05,.825),(1.05,-.825),(-1.05,-.825)),1)],-1.6,-1.25,1.6,1.25,1.2)
    for count in (5,6):
        pads=[smd(i,-1.3,.95*(i-2),1.1,.60) for i in (1,2,3)]
        pads+=[smd(i,1.3,.95*(1-(i-4)*(2 if count==5 else 1)),1.1,.60) for i in range(4,count+1)]
        put('DBV'+str(count),pads,-.9,-1.55,.9,1.55,1.45)
    # SD-48393-001 rev B, component view, front edge at y = 13.25
    a=[thru(i,x,1.5,1.2,.7) for i,x in enumerate((-3.5,-1,1,3.5),1)]
    a+=[thru(i,x,0,1.2,.7) for i,x in enumerate((4,2,0,-2,-4),5)]
    a+=[(10,x,y,1.2,h,.6,k) for x in (-6.4,6.4) for y,h,k in ((.75,2.4,1.7),(9.25,2.1,1.4))]
    put('A48393',a,-6.9,-1,6.9,13.25,7.2)
    b=[thru(i,x,y,1.50,.92) for i,(x,y) in enumerate(((1.25,2),(-1.25,2),(-1.25,4),(1.25,4)),1)]
    b+=[thru(i,x,0,1.2,.7) for i,x in enumerate((-4.25,-2.50,0,2.50,4.25),5)]
    b+=[thru(10,x,6.71,3.2,2.30) for x in (-6.02,6.02)]
    put('B692221',b,-7.2,-1.29,7.2,17.01,16.1)
    # Top view. Positive local Y is the lance side, pin 1 on the right.
    j=[thru(n,(3.5-n)*2.5,0,1.8,1.0) for n in range(1,7)]
    put('SCN6K',j,-8.25,-2.10,8.25,1.8,8.5)
    put('Mount_M3',[thru(0,0,0,3.2,3.2)],-3.6,-3.6,3.6,3.6,0)
    return lib

LIB=families()

class Board:
    def __init__(self):
        self.parts=build()
        self.tracks=[]
        self.vias=[]
        self.labels=[]
        self.pairs={}
        self.points={}
        self.powerpins={}
        x,y=WIDTH/2,HEIGHT/2
        outline=[(-x,-y),(x,-y),(x,y),(-x,y)]
        # L4: VDD33 island below hub with two branches for detector and input.
        island=[(-17,-14),(-34,-14),(-34,-55),(-23,-55),(-23,-20),
                (-12,-20),(-12,-14),(31,-14),(31,4),(50,4),(50,14),(31,14),
                (31,17),(-17,17)]
        self.zones=[('In1.Cu',G,0,outline),('In2.Cu',V12,0,outline),('In3.Cu',V33,1,island),
                    ('In3.Cu',V5,0,outline),('In4.Cu',G,0,outline)]
    def put(self,ref,z,a=0,bottom=False):
        p=self.parts[ref]
        assert 'z' not in p, ref
        p.update(z=xy(*z),angle=a%360,layer='B' if bottom else 'F')
        for n,x,y,*_ in LIB[p['fp']]['pads']:
            if n:
                self.points.setdefault((ref,n),place((x,y),z,a))
    def point(self,ref,pin=1):
        return self.points[ref,pin]
    def net(self,ref,pin=1):
        return self.parts[ref]['nets'][pin-1]
    def pads(self):
        for ref,p in self.parts.items():
            if 'z' not in p: continue
            for n,x,y,w,h,a,b in LIB[p['fp']]['pads']:
                yield ref,n,self.net(ref,n) if n else None,place((x,y),p['z'],p['angle']),dims((w,h),p['angle']),dims((a,b),p['angle']),p['layer']
    def trace(self,net,layer,width,pts,tag=''):
        if net is None: raise ValueError('blank net')
        clean=[]
        for v in pts:
            v=xy(*v)
            if not clean or clean[-1]!=v: clean.append(v)
        if len(clean)>1: self.tracks.append((net,layer,width,clean,tag))
        return sum(hypot(b[0]-a[0],b[1]-a[1]) for a,b in zip(clean,clean[1:]))
    def via(self,net,z,d=.5,drill=.25,tag=''):
        self.vias.append((net,xy(*z),d,drill,tag))
        return xy(*z)
    def label(self,text,z,size=1,angle=0,layer='F.SilkS'):
        self.labels.append([text,z,size,angle,layer])
    def as_dict(self):
        missing=[ref for ref,p in self.parts.items() if 'z' not in p]
        if missing: raise ValueError('unplaced '+str(missing))
        return dict(size=[WIDTH,HEIGHT,THICKNESS],stack=STACK,parts=self.parts,packages=LIB,tracks=self.tracks,
                    vias=self.vias,labels=self.labels,pairs=self.pairs,zones=self.zones)
