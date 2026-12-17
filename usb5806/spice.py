"""Run small falsifiable SPICE experiments. No silicon macromodels and no hardware commands."""
from pathlib import Path
from itertools import product
from tempfile import TemporaryDirectory
import os,sys,shutil,subprocess,re,csv
import numpy as np
from audit import require,load,save,sha,padmap

def generate(folder,m):
    pads=padmap(m)
    def value(key,a,b):
        require([pads[key,p]['net'] for p in [1,2]]==[a,b],'unexpected '+key)
        return m['components'][key]['value'].split()[0]
    ru=value('R11','HOST_VBUS','HOST_SENSE')
    rl=value('R12','HOST_SENSE','GND')
    rd=value('R13','VBUS_DET','GND')
    cr=value('C20','HOST_VBUS','GND')
    pull=value('R10','RESET_N','VDD33')
    bulk=value('C51','P1_VBUS','GND')
    require((ru,rl,rd,cr,pull,bulk)==('12k','22k','10k','100n','12k','150u'),'review the SPICE model')
    lines=['USB5806 bench | passive and imposed behavioral scenarios only',
           '* No manufacturer macro-models. All times, slopes and test loads below are fixtures.',
           '* Open the host connection after 2 ms. Nominal C20, ignore internal host discharge.',
           'VSource feed 0 5','Venable control 0 DC 1 PWL(0 1 2m 1 2.00001m 0)',
           '.model OPENING SW(Ron=0.1 Roff=1e12 Vt=0.5 Vh=0.1)',
           'SHost feed host_vbus control 0 OPENING',
           f'R11 host_vbus host_sense {ru}',f'R12 host_sense 0 {rl}',f'C20 host_vbus 0 {cr}',
           'Cin host_sense 0 4.5p',
           '* R13 and worst positive Ioff test current at VCC=0. Not the power transition.',
           f'R13 vbus_det 0 {rd}','Ioff 0 vbus_det 10u',
           '* Open drain release after 1 ms. A 50 pF lump, two 300 nA monitor leakages.',
           'Vio vdd33 0 3.3',f'R10 vdd33 reset_n {pull}','Cfixture reset_n 0 50p',
           'Vrelease hold 0 DC 1 PWL(0 1 1m 1 1.00001m 0)','SReset reset_n 0 hold 0 OPENING',
           'Ireset reset_n 0 0.6u','* Divider corners with imposed signed leakage at the U10 input.']
    vectors=['host_vbus','host_sense','vbus_det','reset_n']
    dc=[]
    for i,(vbus,a,b,leak) in enumerate(product([4.5,5.5],[.99,1.01],[.99,1.01],[-5,5])):
        vectors.append('x'+str(i))
        lines.extend([f'V{i} h{i} 0 {vbus}',f'Rup{i} h{i} x{i} {a*12000}',f'Rlo{i} x{i} 0 {b*22000}',f'I{i} x{i} 0 {leak}u'])
        dc.append(dict(host_V=vbus,top_ohm=round(a*12000),bottom_ohm=round(b*22000),leak_uA=leak))
    lines+=['* One port per case, imposed driver rise. I=min(max((Vcommand-Vout)/0.135,0),1.2).',
            '* A 5.667 ohm load at startup is an artificial stress, not a USB power entitlement.']
    tests=[]
    for i,(c,t,load_) in enumerate(product([120,150],[.65,1,1.6],[False,True])):
        lines.extend([f'Vcmd{i} cmd{i} 0 DC 0 PWL(0 0 0.1m 0 {t+.1:.3f}m 5.1)',
           f'Bpass{i} 0 tap{i} I=min(max((V(cmd{i})-V(out{i}))/0.135,0),1.2)',
           f'Vmet{i} tap{i} out{i} 0',f'Cload{i} out{i} 0 {c}u',f'Rtest{i} out{i} 0 '+('5.666667' if load_ else '100MEG')])
        vectors.extend([f'out{i}',f'i(Vmet{i})'])
        tests.append(dict(port_cap_uF=c,demand_ms=t,stress_resistor=load_))
    cols=['v('+n+')' if '(' not in n else n for n in vectors]
    lines.extend(['.options reltol=1e-6 abstol=1e-11 method=gear','.control','set wr_singlescale','set numdgt=10',
                  'tran 2u 10m 0 2u','wrdata transient.dat '+' '.join(cols),'quit','.endc','.end'])
    deck=folder/'supply.cir'
    deck.write_text('\n'.join(lines)+'\n',encoding='ascii')
    return deck,vectors,dc,tests

def cross(t,x,limit,rising=True):
    i=next(i for i,v in enumerate(x) if (v>=limit if rising else v<=limit))
    require(i>0,'missing threshold crossing')
    return t[i-1]+(limit-x[i-1])*(t[i]-t[i-1])/(x[i]-x[i-1])

def run(folder):
    deck,vectors,dc,tests=generate(folder,load(folder/'measured.json'))
    default=Path(os.getenv('HUB_STATE',Path.home()/'.local/state/pcb-agent/usb5806'))/'spice/app/usr/bin/ngspice'
    exe=Path(os.environ.get('HUB_NGSPICE',shutil.which('ngspice') or str(default))).resolve()
    with TemporaryDirectory(prefix='hub-spice-') as tmp:
        env=dict(os.environ,LC_ALL='C',HOME=tmp,SPICE_LIB_DIR=str(exe.parents[1]/'share/ngspice'))
        spinit=exe.parents[1]/'share/ngspice/scripts/spinit'
        if spinit.is_file() and exe.parents[1]!=Path('/usr'):
            (Path(tmp)/'spinit').write_text(spinit.read_text().replace('/usr/lib/',str(exe.parents[1])+'/lib/'))
            env.update(SPICE_SCRIPTS=tmp)
        banner=subprocess.check_output([exe,'--version'],cwd=tmp,env=env,text=True)
        engine=re.search(r'ngspice-\d+(?:\.\d+)?',banner)[0]
        p=subprocess.run([exe,'-n','-b',deck],cwd=tmp,env=env,capture_output=True,text=True,timeout=60)
        raw=Path(tmp)/'transient.dat'
        if p.returncode or not raw.is_file() or re.search(r'(?i)error|abort|failed|warning',p.stderr+p.stdout):
            raise RuntimeError(p.stderr[:250]+p.stdout[-240:])
        data=np.loadtxt(raw).T
    t=data[0]*1000
    a=dict(zip(vectors,data[1:],strict=True))
    require(len(t)>4900 and np.isfinite(data).all() and abs(t[-1]-10)<1e-6,'transient output')
    err=[]
    for i,case in enumerate(dc):
        ru,rl=case['top_ohm'],case['bottom_ohm']
        expect=(case['host_V']-ru*case['leak_uA']*1e-6)*rl/(ru+rl)
        obs=a['x'+str(i)][0]
        err.append(abs(obs-expect))
        case['sense_V']=round(obs,6)
    require(max(err)<1e-6,'SPICE DC divider mismatch')
    drop=cross(t,a['host_sense'],.89,False)-2
    analytic=3.4*np.log((5*22/34)/.89)
    require(abs(drop-analytic)<.01,'unplug time constant')
    require(abs(a['vbus_det'][0]-.1)<1e-6,'Ioff equivalence')
    release_us=1000*(cross(t,a['reset_n'],2.1)-1)
    require(.55<release_us<.74,'reset slope')
    for i,test in enumerate(tests):
        x=a[f'out{i}']
        amps=a[f'i(Vmet{i})']
        test.update(peak_A=round(float(max(amps)),5),
                    at_4p75_ms=round(cross(t,x,4.75)-.1,5),
                    clipped_ms=round(float(np.sum(np.diff(t)*(amps[1:]>=1.1999))),5),
                    final_V=round(x[-1],5))
        require(0<max(amps)<1.20001 and x[-1]>4.75,'test supply')
    require(0<sum(x['clipped_ms']>0 for x in tests)<len(tests),'need both clipped and smooth examples')
    chosen=['host_vbus','host_sense','vbus_det','reset_n','out6','i(Vmet6)','out8','i(Vmet8)','out9','i(Vmet9)']
    with (folder/'transient.csv').open('w',encoding='ascii',newline='') as f:
        writer=csv.writer(f,lineterminator='\n')
        writer.writerow(['t_ms',*chosen])
        keep=(np.arange(len(t))%10==0)|((t>=.995)&(t<=1.005))|((t>=1.995)&(t<=2.005))|(t==t[-1])
        writer.writerows([[f'{v:.9g}' for v in row] for row in np.stack([t]+[a[n] for n in chosen],axis=1)[keep]])
    result=dict(simulator=engine,deck_sha256=sha(deck),samples=len(t),corners=dc,dc_max_error_V=float(max(err)),
        unplug=dict(C20_nF=100,R11_k=12,R12_k=22,host_source_V=5,sense_fall_to_0p89_ms=round(drop,6),
            analytic_no_Cin_ms=round(analytic,6),threshold_sample_VCC_V=3,threshold_not_for_guarantees=True),
        reset_fixture=dict(R10_k=12,pF=50,leak_uA=.6,threshold_test_V=2.1,rise_us=round(release_us,6),excludes_supervisor_hold=True),
        port_cases=tests,clipped=sum(q['clipped_ms']>0 for q in tests),
        limits='Independent passive fixtures and imposed slew/current-limit law. No silicon macromodels, enumeration, cable, hot-plug, overcurrent latch behavior, powered-off host leakage, or compliance tests.')
    save(folder/'spice.json',result)
    print(engine,len(t),max(err),drop,release_us,result['clipped'])
    return result
if __name__=='__main__':run(Path(sys.argv[1]).resolve())
