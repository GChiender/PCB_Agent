"""Local 45-degree pair channels, ordered escapes, no signal stubs at TVS."""
from math import sqrt
from geometry import SITES, PW, rot, tangent, G, lead
from circuit import FIRST, lane

def shift(t0,t1,r,delta):
    """Two 45° bends, odd-mode spacing constant through the mitres."""
    s=1 if t1>t0 else -1
    y=r-delta*s*(sqrt(2)-1)
    return [(t0+delta,y),(t1+delta,y+abs(t1-t0))]

def port(b,i):
    a,t,r=SITES[i]
    idx=FIRST[i]
    ref=f'J{i+1}'
    def loc(x,y):
        return rot((x,y),a)
    def point(x,y):
        return loc(t+x,r+y)
    def tr(net,l,points):
        return b.trace(net,l,PW,[loc(*z) for z in points],'paired')
    def tvs(k,side,x,y,bottom=False):
        sign=(side*2-1)*(-1 if k==2 and i else 1)
        dref='D'+str(1+6*i+2*k+side)
        b.put(dref,loc(x+sign*.35,y),a+(0 if sign>0 else 180),bottom)
        assert b.point(dref,1)==loc(x,y)
        p=(x+sign*(1.39 if i else 1.18),y)
        b.via(G,loc(*p),.46,.22,'TVS return')
        b.trace(G,'B' if bottom else 'F',.28,[b.point(dref,2),loc(*p)],'TVS return')
    b.put(ref,loc(t,r),a)
    b.label('J'+str(i+1)+('  P'+str(i) if i else '  HOST'),point(0,-9.6),.96,a if a<180 else a-180)
    for k,kind in enumerate(['TX','RX']):
        takeoff=idx+(2 if k==0 else 5)
        start=tangent(takeoff)+.2
        dest=t+(k*2-1)*(3 if i else 3.375)
        # Keep the neighbouring pair outside of each bend.
        yr=(14.0 if i in (1,2) else 9.85)+(1.6 if (dest<start)==(k==1) else 0)+(4 if i==4 else 0)
        for s in (0,1):
            sig=lane(i,kind,s)
            mult=(-1,1)[s]
            d=.2*mult
            fan=start+(.11 if k else -.11)
            # Release the mandatory 0.4 mm package pitch once clear of the D vias.
            track=[(start+d,5.85)]+shift(start,fan,8.95,d)+shift(fan,dest,yr,d)
            assert track[-1][1]<r-8.5, (i,kind,track)
            u=takeoff+s
            assert loc(*track[0])==b.point('U1',u)
            cap=None
            length=0
            if k==0:
                cap=f'C{100+2*i+s}'
                cx=dest+.47*mult
                b.put(cap,loc(cx,r-6.4),a-90)
                track+=[(dest+d,r-8.05),(cx,r-7.78),(cx,r-6.9)]
                assert loc(*track[-1])==b.point(cap)
                length+=tr(lane(i,'TX_IC',s),'F',track)
                track=[(cx,r-5.9),(cx,r-5.23),(dest+d,r-4.96)]
                assert loc(*track[0])==b.point(cap,2)
            io=dest+.24*mult
            tvs(k,s,io,r-2.72)
            end=dest+(1 if i else .875)*mult
            jpin=((9,8),(6,5))[k][s] if i else ((5,6),(8,9))[k][s]
            track+=[(dest+d,r-3.3),(io,r-3.26),(io,r-2.72),(io,r-1.82),
                    (end,r-1.82+abs(end-io)),(end,r)]
            assert b.point(ref,jpin)==loc(*track[-1])
            length+=tr(sig,'F',track)
            b.pairs[sig]=dict(port=i,kind=kind,side=s,chip=u,ref=ref,pin=jpin,
                              tvs=f'D{1+6*i+2*k+s}',cap=cap,via=0,mm=round(length,6))
    h=tangent(idx)+.2
    b.via(G,loc(h,4.76),.50,.25,'D return')
    goal=t if i else t-1.25
    # At Standard-A the mating D pins reverse order. Change the physical order
    # at the paired layer transfer without ever remapping electrical polarity.
    for s in (0,1):
        sig=lane(i,'D',s)
        d=(s*2-1)*.2
        mult=(s*2-1)*(-1 if i else 1)
        x=goal+.2*mult
        ini=[(h+d,5.85)]
        # Offset the via column and splay the opposite conductor around each
        # antipad. The two legs accumulate the same lateral excursion.
        if i:
            if s==0:
                ini+=[(h-.2,6.52),(h-.30,6.62),(h-.30,7.33),(h+.15,7.78),(h+.15,8.45)]
                tail=[ini[-1],(h+.15,8.83),(h+.20,8.88)]
            else:
                ini+=[(h+.20,6.58),(h+.15,6.63),(h+.15,7)]
                tail=[ini[-1],(h+.15,7.63),(h-.30,8.08),(h-.30,8.78),(h-.20,8.88)]
        elif s==0:
            ini+=[(h-.20,6.56),(h-.30,6.66),(h-.30,7.38),(h-.15,7.53),(h-.15,8.55)]
            tail=[ini[-1],(h-.15,8.95),(h-.2,9)]
        else:
            ini+=[(h+.20,6.62),(h+.15,6.67),(h+.15,7.15)]
            tail=[ini[-1],(h+.15,8),(h+.30,8.15),(h+.30,8.93),(h+.20,9.03)]
        b.via(sig,loc(*ini[-1]),.40,.20,'D transfer')
        tail+=shift(h,goal,14.20 if i in (1,2) else 12.25,.2*mult)
        if i:
            tvsy=r-3.35
        else:
            # Extra 2.787 mm on D- to meet the second-row D+ pad at the same length.
            if s:
                amp=(1/(sqrt(2)-1)+.95)/2
                y0=r-12.9
                for _ in range(2):
                    tail+=[(x,y0),(x+amp,y0+amp),(x+amp,y0+amp+.95),(x,y0+2*amp+.95)]
                    y0+=2*amp+.95+.86
            tvsy=r-2.16
        tvsx=goal+.24*mult
        tvs(2,s,tvsx,tvsy,True)
        tail+=[(x,tvsy-.62),(tvsx,tvsy-.58),(tvsx,tvsy),(tvsx,tvsy+.62),(x,tvsy+.66)]
        if i:
            tail+=[(x,r-1.96),(goal+mult,r-1.16),(goal+mult,r+1.50)]
        elif s:
            tail+=[(x,r+.95),(goal,r+1.15),(goal,r+2)]
        else:
            tail+=[(x,r+.63),(goal-1.15,r+1.58),(goal-1.15,r+2.85),(goal,r+4)]
        assert loc(*ini[0])==b.point('U1',idx+s)
        assert loc(*tail[-1])==b.point(ref,3-s)
        length=tr(sig,'F',ini)+tr(sig,'B',tail)
        b.pairs[sig]=dict(port=i,kind='D',side=s,chip=idx+s,ref=ref,pin=3-s,
                          tvs=f'D{5+6*i+s}',cap=None,via=1,mm=round(length,6))
    # Full shell contact loop, DC bleed and AC path in parallel, separate per socket
    if i:
        shield='SHIELD'+str(i)
        for sign in (-1,1):
            b.trace(shield,'F',.65,[point(sign*6.4,.75),point(sign*6.4,9.25)],'shield') if sign>0 else \
                b.trace(shield,'B',.65,[point(sign*6.4,.75),point(sign*6.4,9.25)],'shield')
        sy=9.25
        startx=6.4
    else:
        shield='SHIELD0'
        sy=6.71
        startx=6.02
    b.trace(shield,'F',.65,[point(-startx,sy),point(startx,sy)],'shield')
    x=9.5
    b.put(f'R{30+i}',point(x-.28,sy+1.50),a)
    b.put(f'C{60+i}',point(x,sy),a)
    b.trace(shield,'F',.46,[point(startx,sy),point(x-.78,sy),point(x-.78,sy+1.50)],'shield')
    b.trace(G,'F',.36,[point(x+.22,sy+1.50),point(x+.22,sy+1.25),point(x+.78,sy+.69),point(x+.78,sy)],'shield')
    for dx in (1.73,):
        p=point(x+dx,sy)
        b.trace(G,'F',.45,[point(x+.78,sy),p],'shield')
        b.via(G,p,.55,.28,'shield')
