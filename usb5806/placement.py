"""Place input, hub, decoupling, supervisors, switches and compute fixed routes."""
from geometry import Board, SITES, rot, plus, side, tangent, lead, G,V12,V33,V5
from pairs import port

def link(b,ref,pin,z,width=.32,d=.50,drill=.25,tag='plane access'):
    net=b.net(ref,pin)
    via=b.via(net,z,d,drill,tag)
    b.trace(net,b.parts[ref]['layer'],width,[b.point(ref,pin),via],tag)

def hub(b):
    b.put('U1',(0,0))
    for u in range(6):
        for v in range(6):
            b.via(G,(-3+1.2*u,-3+1.2*v),.62,.33,'thermal')
    for i in range(1,20):
        ref=f'C{i}'
        n=int(b.parts[ref]['role'].split('.')[1])
        a=side(n)
        t=tangent(n)
        def at(t0,r):
            return rot((t0,r),a)
        out=n==27
        via=at(t-.23 if out else t,7.06 if out else 4.78)
        if out:
            b.via(V33,via,.40,.20,'U1 feed')
            b.trace(V33,'F',.2,[lead(n),at(t,6.65),at(t-.23,6.88),via],'U1 feed')
        else:
            link(b,'U1',n,via,.20,.40,.20,'U1 feed')
        center=5.85 if out else 6.15
        offset={26:-.46,27:.13}.get(n,0)
        b.put(ref,at(t+offset,center),a+(90 if out else -90),True)
        pt=b.point(ref)
        mid=at(t+offset,6.7) if out else at(t+offset,4.78+abs(offset))
        b.trace(b.net(ref),'B',.30,[via,mid,pt],'decoupling')
        link(b,ref,2,at(t+offset,4.55 if out else 7.67),.30,.40,.20,'bypass GND')
        b.powerpins[n]=ref
    link(b,'U1',23,lead(23,4.80),.2,.42,.20,'TESTEN')
    # Bias return remains separate all the way to the reference planes.
    b.put('R1',(-7.58,-5.66),90)
    b.trace('RBIAS','F',.18,[lead(1),(-6.77,-4.8),(-7.13,-5.16),b.point('R1')])
    link(b,'R1',2,(-7.58,-6.89),.22,.50,.25,'RBIAS')
    b.put('Y1',(-10.22,-5.05),270)
    b.trace('REF25','F',.16,[lead(3),b.point('Y1',3)],'clock')
    b.put('C24',(-12.52,-5.05),270)
    b.trace(V33,'F',.36,[b.point('Y1',4),b.point('Y1',1),(-11.97,-6.1),b.point('C24')])
    b.trace(G,'F',.36,[b.point('Y1',2),(-11.97,-4),b.point('C24',2)])
    link(b,'Y1',4,(-9.395,-7.32))
    link(b,'C24',2,(-13.25,-4.55))
    for i,(n,t) in enumerate([(20,3.38),(21,4.46)]):
        ref=('R2','R5')[i]
        b.put(ref,(-9.28,t),180)
        r=7.6-.82*i
        b.trace(b.net(ref),'F',.16,[lead(n),(-r,tangent(n)),(-r-(t-tangent(n)),t),b.point(ref)])
        link(b,ref,2,(-10.51,t))
    # VDD33/12 distributed reservoirs on the reverse side.
    for i,(x,y) in enumerate([(-9,-10),(10,-10),(11,10),(-10,10)]):
        ref=f'C{28+i}'
        b.put(ref,(x,y),0,True)
        for p,s in ((1,-1),(2,1)): link(b,ref,p,(x+s*2.1,y),.45,.56,.28)
    # The four adjacent digital straps fan out in order.
    for j,(n,ref,y) in enumerate([(65,'R9',.35),(66,'R8',-.85),(67,'R3',-2.05),(68,'R4',-3.25)]):
        b.put(ref,(10.15,y))
        x=(8.13,8.34,7.7,6.8)[j]
        b.trace(b.net(ref),'F',.16,[lead(n),(x,lead(n)[1]),(x+abs(y-lead(n)[1]),y),b.point(ref)])
        link(b,ref,2,(11.38,y))
    b.put('R7',(9.9,-6.2))
    b.trace('C_ATTACH1','F',.16,[lead(73),(6.89,-4),(9.09,-6.2),b.point('R7')])
    link(b,'R7',2,(11.13,-6.2))
    b.put('R6',(4.8,-9.45),90)
    b.trace('C_ATTACH0','F',.16,[lead(76),b.point('R6')])
    link(b,'R6',2,(4.8,-10.68))

def power(b):
    for i in range(2):
        ref=f'J{8+i}'
        y=(-10.5,10.5)[i]
        b.put(ref,(46,y),90)
        b.label(ref+('  PORTS','  LOGIC')[i],(41.4,y),1.06,90)
        for j in range(6):
            lab=['5V','5V','5V','GND','GND','GND'] if not i else ['1V2','1V2','3V3','GND','GND','GND']
            b.label(str(1+j)+'   '+lab[j],(53,-6.25+y+2.5*j),.94)
    b.label('22 AWG   /   SCN K   /   FIXED WIRING',(60,0),.90,90)
    for i,(x,y) in enumerate([(36,-14.5),(36,5.6),(36,10.8)]):
        ref=f'C{25+i}'
        b.put(ref,(x,y),180)
        for p,s in ((1,1),(2,-1)):
            for dy in [-.67,.67]:
                v=(x+s*2.98,y+dy)
                b.via(b.net(ref,p),v,.62,.30,'input')
                b.trace(b.net(ref,p),'F',.6,[(x+s*1.55,y+dy),v])
    for i,x in enumerate((18,24)):
        ref='U'+str(8+i)
        b.put(ref,(x,7.2))
        b.put(f'C{22+i}',(x+.8,4.92),180)
        b.trace(V33,'F',.36,[b.point(ref,6),b.point(f'C{22+i}')])
        link(b,f'C{22+i}',1,(x+1.3,4.10))
        link(b,f'C{22+i}',2,(x+.30,4.10))
        link(b,ref,2,(x,7.2))
        link(b,ref,3,(x-1.3,9.10))
        link(b,ref,5,(x+2.35,7.2))
    b.put('R10',(14,5.45),90)
    link(b,'R10',2,(14,4.22))
    for i,(x,y) in enumerate([(-58,-59),(58,-59),(58,59),(-58,59)]):
        b.put(f'H{i+1}',(x,y))

def downstream(b,i):
    a,t,r=SITES[i]
    def p(x,y): return rot((x+t,y+r),a)
    def path(net,w,*pts,l='F',tag='port'):
        b.trace(net,l,w,[p(x,y) for x,y in pts],tag)
    ref='U'+str(i+1)
    vb=f'P{i}_VBUS'
    b.put(ref,p(-11.6,4.48),a)
    b.put('C'+str(50+i),p(-11.60,-2.57),a+90)
    b.put('C'+str(40+i),p(-14.76,4.31),a-90)
    b.put('R'+str(20+i),p(-8.66,4.98),a-90)
    path(vb,.68,(-10.30,3.53),(-10.3,2.60),(-11.6,1.30),(-11.6,.13))
    path(vb,.69,(-10.30,3.53),(-5.53,3.53),(-3.5,1.5))
    for dx in (-.56,.56):
        z=p(-11.60+dx,-7.79)
        b.via(G,z,.65,.32,'bulk')
        path(G,.55,(-11.60+dx,-5.27),(-11.60+dx,-7.79))
    path(V5,.68,(-12.90,3.53),(-14.76,3.53))
    for x in (-13.63,-14.76):
        z=p(x,2.43)
        b.via(V5,z,.62,.30,'switch input')
        path(V5,.56,(x,2.43),(x,3.53))
    link(b,ref,2,p(-11.60,4.48),.40)
    link(b,'C'+str(40+i),2,p(-14.76,6.15),.48,.56,.28)
    path('ILIM'+str(i),.20,(-10.3,4.48),(-8.66,4.48))
    link(b,'R'+str(20+i),2,p(-8.66,6.20))
    path('PRT_CTL'+str(i),.16,(-12.9,5.43),(-10.3,5.43))
    b.label('+'+str(i),p(-8.1,1.95),.75,a%180)

def upstream(b):
    a,t,r=SITES[0]
    def p(x,y): return rot((x+t,y+r),a)
    def path(net,w,*pts): b.trace(net,'F',w,[p(x,y) for x,y in pts],'sense')
    b.put('U10',p(12.55,1.12),a)
    b.put('R11',p(9.08,1.62),a+90)
    b.put('R12',p(9.08,-.62),a+90)
    b.put('R13',p(13.85,4.12),a-90)
    path('VBUS_DET',.18,(13.85,2.07),(13.85,3.62))
    link(b,'R13',2,p(13.85,5.4))
    b.put('C20',p(9.08,3.87),a-90)
    b.put('C21',p(13.35,-1.35),a+180)
    path('HOST_VBUS',.3,(1.25,2),(2.83,3.58),(7.93,3.58),(9.08,2.43),(9.08,2.12))
    path('HOST_VBUS',.3,(9.08,2.12),(9.08,3.37))
    path('HOST_SENSE',.2,(9.08,-.12),(9.08,1.12),(11.25,1.12))
    path(V33,.28,(13.85,.17),(13.85,-1.35))
    link(b,'C20',2,p(9.08,5.09))
    link(b,'R12',2,p(9.08,-1.90))
    link(b,'U10',3,p(11.25,3.05))
    link(b,'C21',1,p(13.85,-2.08))
    link(b,'C21',2,p(12.85,-2.08))

def fixed():
    b=Board()
    hub(b)
    power(b)
    for i in range(7):
        port(b,i)
        if i: downstream(b,i)
        else: upstream(b)
    return b

if __name__=='__main__':
    from geometry_check import diagnostics
    b=fixed()
    print(len(b.as_dict()['parts']), 'parts',len(b.vias),'vias',len(b.tracks),'track groups')
    diagnostics(b)
