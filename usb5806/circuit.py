"""Six-port, externally powered bench exercise. All pin numbers are 1-based."""
import csv
from pathlib import Path

ROOT=Path(__file__).resolve().parent
V12='VDD12'
V33='VDD33'
V5='PORT5V'
G='GND'
RAILS=(G,V12,V33,V5)
FIRST=(94,6,13,28,35,43,86)
PCTL=(70,62,58,57,52,51)
ATTACH=(76,73,66,65)
def lane(i,kind,side):
    return ('P'+str(i) if i else 'UP')+'_'+kind+'_'+'PN'[side]

def chip_pins():
    with (ROOT/'data'/'pins.csv').open(encoding='utf-8') as f:
        rows=list(csv.DictReader(f))
    if [r['pin'] for r in rows]!=list(map(str,range(1,101))): raise ValueError('pin order')
    return [r['name'] for r in rows]+['VSS_EP']

def build():
    parts={}
    def add(ref,kind,value,fp,nets,role):
        if ref in parts: raise ValueError(ref)
        parts[ref]=dict(kind=kind,value=value,fp=fp,nets=nets,role=role)
    def r(n,val,a,b,role):
        add(f'R{n}','R',val,'R0402',[a,b],role)
    def c(n,val,a,b=G,role='bypass',fp='C0402'):
        add(f'C{n}','CP' if fp=='E63' else 'C',val,fp,[a,b],role)
    u=[None]*101
    add('U1','HUB','USB5806/KD','VQFN100_KD',u,'6-port Gen1 hub / external sequenced rails')
    def pin(n,net):
        if u[n-1] is not None: raise ValueError(n)
        u[n-1]=net
    for n in [2,5,27,42,54,64,72,93]: pin(n,V33)
    for n in [10,17,26,32,39,47,59,78,83,90,98]: pin(n,V12)
    for n,name in {1:'RBIAS',3:'REF25',20:'CFG_STRAP',21:'FLEX_CMD',23:G,24:'VBUS_DET',
                   25:'RESET_N',67:'CFG_BC_EN',68:'CFG_NON_REM',101:G}.items(): pin(n,name)
    for i,n in enumerate(ATTACH):
        name=f'C_ATTACH{i}'
        pin(n,name)
        r(6+i,'10k 1%',name,V33,'legacy A/B attach')
    r(1,'12k 1%','RBIAS',G,'dedicated analog return')
    for i,name in enumerate(['CFG_STRAP','CFG_BC_EN','CFG_NON_REM']):
        r(i+2,'200k 1%',name,G,['CONFIG1','no charging','all removable'][i])
    r(5,'10k 1%','FLEX_CMD',G,'normal host role')
    r(10,'12k 1%','RESET_N',V33,'wired open-drain reset')
    # VBUS detector front end. The host is never used as a source of board power.
    r(11,'12k 1%','HOST_VBUS','HOST_SENSE','divider high')
    r(12,'22k 1%','HOST_SENSE',G,'divider low')
    r(13,'10k 1%','VBUS_DET',G,'define host-off while buffer is unpowered')
    c(20,'100n 16V','HOST_VBUS',role='host input')
    add('U10','SCHMITT','SN74LVC1G17DBVR','DBV5',[None,'HOST_SENSE',G,'VBUS_DET',V33],'partial power down / Schmitt')
    c(21,'100n 10V',V33,role='U10 bypass')
    for i,rail in enumerate((V12,V33)):
        add('U'+str(i+8),'SUP','TPS3808G'+('12','33')[i]+'DBVR','DBV6',
            ['RESET_N',G,V33,None,rail,V33],'CT open / reset monitor '+rail)
        c(22+i,'100n 10V',V33,role=f'U{i+8} bypass')
    add('Y1','XO','ASE-25.000MHz-L-R-T','ASE3225',[V33,G,'REF25',V33],'25 MHz external clock')
    c(24,'10n 10V',V33,role='Y1 bypass')
    add('J8','FEED5','6P-SCN / K','SCN6K',[V5]*3+[G]*3,'fixed 5V feed / SCN-001T-1.0K')
    add('J9','FEEDIC','6P-SCN / K','SCN6K',[V12]*2+[V33]+[G]*3,'fixed logic feed / SCN-001T-1.0K')
    for i,rail in enumerate([V5,V12,V33]):
        c(25+i,'22u 10V',rail,role='input reservoir',fp='C1210')
    for i,rail in enumerate([V12,V33,V12,V33]):
        c(28+i,'10u 10V',rail,role='hub reservoir',fp='C0805')
    for i,idx in enumerate(FIRST):
        tx=[lane(i,'TX',s) for s in (0,1)]
        rx=[lane(i,'RX',s) for s in (0,1)]
        d=[lane(i,'D',s) for s in (0,1)]
        for s in (0,1):
            pin(idx+s,d[s])
            pin(idx+2+s,lane(i,'TX_IC',s))
            pin(idx+5+s,rx[s])
            c(100+2*i+s,'100n 16V',lane(i,'TX_IC',s),tx[s],'TX DC block')
        for k,signal in enumerate(tx+rx+d):
            add('D'+str(1+i*6+k),'ESD','TPD1E05U06DPYR','DPY',[signal,G],'data ESD shunt')
        shield='SHIELD'+str(i)
        port=f'P{i}_VBUS' if i else 'HOST_VBUS'
        if i:
            ss=[rx[1],rx[0],G,tx[1],tx[0]]
            pin(PCTL[i-1],f'PRT_CTL{i}')
            ctl=f'PRT_CTL{i}'
            add(f'U{i+1}','SW','TPS2553DBVR','DBV6',[V5,G,ctl,ctl,f'ILIM{i}',port],'port switch')
            r(20+i,'20k 1%',f'ILIM{i}',G,'current limit')
            c(40+i,'1u 10V',V5,role='switch input',fp='C0603')
            c(50+i,'150u 10V BIN',port,role='port bulk / qualify effective 120 to 150uF',fp='E63')
        else:
            # Standard-B: SSTX-/+, SSRX-/+ in assembly order. Invert both SS pairs only.
            ss=[tx[0],tx[1],G,rx[0],rx[1]]
        add(f'J{i+1}','A' if i else 'B','48393-0003' if i else '692221030100',
            'A48393' if i else 'B692221',[port,d[1],d[0],G]+ss+[shield],
            f'downstream P{i}' if i else 'upstream / SS polarity inversion')
        r(30+i,'330R 1%',shield,G,'shield return')
        c(60+i,'100n 50V',shield,role='shield return',fp='C0603')
    for i,n in enumerate([n for n,v in enumerate(u,1) if v in (V33,V12)]):
        c(i+1,'100n 10V',u[n-1],role='U1.'+str(n))
    for i in range(1,5):
        add(f'H{i}','NPTH','M3','Mount_M3',[],'3.2 mm NPTH')
    return parts
