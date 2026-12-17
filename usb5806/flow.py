"""Run the USB5806 reference exercise. LangGraph controls explicit review gates, never fabrication."""
from datetime import datetime,timezone
from importlib.metadata import version
from pathlib import Path
from typing import TypedDict
import argparse, csv, io, json, os, platform, subprocess, sys, tempfile, time, traceback
from langgraph.graph import StateGraph,START,END

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from common import NAME,jsonout
import station
BASE=Path(os.getenv('HUB_STATE',Path.home()/'.local/state/pcb-agent/usb5806'))
SCI=os.getenv('HUB_SCI_PY',str(Path.home()/'miniconda3/envs/isaaclab/bin/python'))
MODELS=os.getenv('HUB_MODEL_PY',str(BASE/'modelenv/bin/python'))
FC=os.getenv('HUB_FREECAD_PY',str(Path.home()/'.local/opt/FreeCAD/FreeCAD-1.1.4/usr/bin/python'))
CLI=HERE.parent/'tools/kicad-cli'
KROOT=Path(os.getenv('PCB_AGENT_KICAD_ROOT',Path.home()/'.local/opt/pcb-agent-kicad'))/'usr'
PCB=NAME+'.kicad_pcb'
SCH=NAME+'.kicad_sch'
def get(path): return json.loads(path.read_bytes())
def check(value,reason):
    if not value: raise ValueError(reason)

class State(TypedDict,total=False):
    windows:bool
    steps:list
    failed:str
    status:str

def graph(actions):
    """Never fall back from explicitly requested Windows to a local success."""
    build=StateGraph(State)
    def task(name):
        def execute(s):
            started=time.monotonic()
            try:
                details=actions[name]()
                failed=''
            except Exception as exc:
                traceback.print_exc()
                failed=name
                details={'error_class':type(exc).__name__}
            row=dict(step=name,seconds=round(time.monotonic()-started,3),accepted=not failed,details=details)
            print(name,'hold' if failed else 'pass',row['seconds'],flush=True)
            return dict(failed=failed,steps=s['steps']+[row])
        return execute
    ordered=['local','windows','native','connectivity','power_and_si','assembly','counterexamples','review']
    for name in ['evidence',*ordered]: build.add_node(name,task(name))
    build.add_node('hold',lambda s:{'status':'STOPPED_AT_GATE'})
    build.add_node('study',lambda s:{'status':'STUDY_COMPLETE_ONLY'})
    build.add_edge(START,'evidence')
    build.add_conditional_edges('evidence',lambda s:'hold' if s.get('failed') else ('windows' if s['windows'] else 'local'),
                                  ['hold','windows','local'])
    for i,name in enumerate(ordered):
        nxt='study' if i==len(ordered)-1 else ordered[max(i+1,2)]
        def route(n):
            return lambda s:'hold' if s.get('failed') else n
        build.add_conditional_edges(name,route(nxt),['hold',nxt])
    build.add_edge('hold',END)
    build.add_edge('study',END)
    return build.compile()

def actions(out):
    def run(*args,env=None,timeout=420,cwd=out):
        env2=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',PYTHONPATH='',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1')
        env2.update(env or {})
        p=subprocess.run(args,cwd=cwd,env=env2,capture_output=True,timeout=timeout,stdin=subprocess.DEVNULL)
        if p.returncode:
            print((p.stdout+p.stderr).decode('utf-8','replace')[-1600:],file=sys.stderr)
            raise RuntimeError('non-zero exit code in '+Path(args[0]).name)
        return p.stdout.decode('utf8','replace').strip()
    def science(name,*options):
        return run(SCI,'-B',HERE/(name+'.py'),*(options or (out,)),env={'PYTHONPATH':str(BASE/'packages')})
    def swig(*flags):
        run('/usr/bin/python3','-B',HERE/'measure.py',*flags,env=dict(PYTHONPATH=str(KROOT/'lib/python3/dist-packages'),
                                          LD_LIBRARY_PATH=str(KROOT/'lib/x86_64-linux-gnu')))
    def evidence():
        source=get(HERE/'data/sources.json')
        check(len(source)==22,'evidence manifest')
        for k,v in source.items():
            check(len(v['sha256'])==64 and v['url'].startswith('https://'),'evidence digest')
        db=HERE/'data/pins.csv'
        check(len(list(csv.DictReader(io.StringIO(db.read_text()))))==100,'pin count')
        run(sys.executable,'-B','-m','unittest','discover','-s','usb5806/tests',cwd=HERE.parent)
        check(run(CLI,'version').startswith('9.'),'this study targets KiCad 9')
        return dict(variant='USB5806/KD',pins_csv_sha256=station.sha(db.read_bytes()),sources=len(source),
                    cli=run(CLI,'version'),langgraph=version('langgraph'),reference_study=True)
    def native():
        swig('--fill')
        run(CLI,'sch','export','netlist','--format','kicadxml','-o','netlist.xml',SCH)
        # Replace only the two local directory prefixes, before any consumer reads the XML.
        f=out/'netlist.xml'
        f.write_bytes(f.read_bytes().replace((str(out)+'/').encode(),b''))
        run(CLI,'sch','erc','--format','json','--severity-all','-o','erc.json',SCH)
        run(CLI,'pcb','drc','--format','json','--all-track-errors','--schematic-parity','--severity-all','-o','drc.json',PCB)
        erc=get(out/'erc.json')
        drc=get(out/'drc.json')
        rows=dict(erc=sum(len(s['violations']) for s in erc['sheets']),drc=len(drc['violations']),
                  opens=len(drc['unconnected_items']),parity=len(drc['schematic_parity']))
        check(not any(rows.values()),'KiCad violation')
        return rows
    def connectivity():
        science('audit')
        science('screen')
        run(sys.executable,'-IB',HERE/'exposure.py',out)
        exposed=get(out/'exposure.json')
        check(len(exposed['nominal'])==21 and not exposed['release'],'pair projection coverage')
        results=get(out/'audit.json')
        return {**results['native'],'spacing_reviews':len(exposed['reviews']),'pairs':len(results['channels']),'vias':results['board']['vias']}
    def power_and_si():
        science('field',out/'field.json')
        science('power')
        science('electrical')
        science('spice')
        run(sys.executable,'-B',HERE/'bench.py',out)
        sp=get(out/'spice.json')
        triage=get(out/'bench.json')
        plane=get(out/'plane-dc.json')
        impedance=get(out/'field.json')['convergence'][-1]['Zdiff_ohm']
        check(max(plane['refinement_delta_mV'].values())<.5,'DC refinement')
        check(87<impedance<93,'nominal section review')
        return dict(nominal_diff_ohm=impedance,min_port_condition_V=min(x['at_pad_V'] for x in plane['ports']),
                    ngspice=sp['simulator'],dc_cases=len(sp['corners']),startup_cases=len(sp['port_cases']),
                    synthetic_troubleshooting=len(triage['triage'])+len(triage['overcurrent']),verified_in_silicon=False)
    def assembly():
        run(MODELS,'-B',HERE/'models.py',out)
        run(MODELS,'-B',HERE/'harness.py',out)
        run(CLI,'sch','export','pdf','-o',NAME+'.pdf',SCH)
        run(CLI,'pcb','export','step','--force','--cut-vias-in-body','-o',NAME+'.step',PCB)
        run(FC,'-B',HERE/'mechanical.py',out)
        for n,size,angle,z in [('assembly.jpg',['1900','1400'],'305,0,27','.84'),
                               ('top.png',['1600','1600'],'0,0,0','.92'),('bottom.png',['1400','1400'],'180,0,0','.92')]:
            run(CLI,'pcb','render','-w',size[0],'-h',size[1],'--rotate',angle,'--zoom',z,'--quality','high',
                '--background','opaque' if n.endswith('jpg') else 'transparent','-o',n,PCB)
        m=get(out/'mechanical.json')
        return {k:m[k] for k in ('engine','components','bodies','plated_tails_verified','proxy_collisions','release')}
    def counterexamples():
        science('mutate')
        science('native_controls')
        cases=get(out/'native-controls.json')
        check(cases['source_unchanged'] and len(cases['cases'])==4,'native mutation failure')
        rejected=get(out/'negative.json')['rejected']
        check(rejected>=35,'missing counterexample')
        return dict(readback_and_fixtures=rejected,disposable_KiCad_projects=len(cases['cases']))
    def review():
        (out/(NAME+'.kicad_prl')).unlink(missing_ok=True)
        m=get(out/'mechanical.json')
        for f,expected in get(out/'audit.json')['files'].items():
            check(station.sha((out/f).read_bytes())==expected,f+' changed since audit')
        check(station.sha((out/(NAME+'.step')).read_bytes())==m['assembly_sha256'],'assembly hash')
        check(m['all_valid'] and m['proxy_collisions']==0 and not m['release'],'unexpected CAD evidence')
        check(not get(out/'electrical.json')['engineering_release'],'unexpected engineering release')
        check(all((out/n).stat().st_size>10000 for n in ['top.png','assembly.jpg','bottom.png','harness.svg',NAME+'.pdf']),'missing outputs')
        return dict(fabrication=False,awaiting=['part identity and revisions','vendor geometry and assembly review',
            'stackup, loss, differential impedance and EMC','power, reset and load validation','independent schematic and layout approval','USB bench compliance'])
    return {**{name:fn for name,fn in locals().items() if name in ('evidence','native','connectivity','power_and_si','assembly','counterexamples','review')},
            'local':lambda:station.replay(out,False),'windows':lambda:station.replay(out,True)}

def main():
    p=argparse.ArgumentParser(description='USB5806 engineering study, new directory only')
    p.add_argument('output',type=Path)
    p.add_argument('--windows',action='store_true',help='require an authenticated multiplexed SSH connection')
    args=p.parse_args()
    out=args.output.resolve()
    out.mkdir(mode=0o700,parents=True,exist_ok=False)
    app=graph(actions(out))
    result=app.invoke(dict(windows=args.windows,steps=[],status='RUNNING'))
    (out/'workflow.mmd').write_text(app.get_graph().draw_mermaid(),encoding='utf8')
    result.update(utc=datetime.now(timezone.utc).isoformat(timespec='seconds'),release=False)
    jsonout(out/'flow.json',result)
    if result['failed']:raise SystemExit(1)
if __name__=='__main__': main()
