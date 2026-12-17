"""Run KiCad itself on throwaway input copies, separate from the geometry mutations."""
import json,sys,re,subprocess,os,shutil,tempfile,hashlib
from pathlib import Path
from common import NAME,uid
from audit import design_checks,load,planes,save,require,sha
ROOT=Path(__file__).resolve().parent
CLI=ROOT.parent/'tools/kicad-cli'
PCB=NAME+'.kicad_pcb'
SCH=NAME+'.kicad_sch'
def run(folder):
    env=os.environ.copy()
    prefix=Path(env.get('PCB_AGENT_KICAD_ROOT',Path.home()/'.local/opt/pcb-agent-kicad'))/'usr'
    env.update(PYTHONPATH=str(prefix/'lib/python3/dist-packages'),LD_LIBRARY_PATH=str(prefix/'lib/x86_64-linux-gnu'))
    def swig(d,src):
        subprocess.run(['/usr/bin/python3','-B','-c',src],cwd=d,env=env,capture_output=True,check=True,timeout=60)
    start=[sha(folder/k) for k in (PCB,SCH,NAME+'.kicad_pro')]
    cases=[]
    for job in ['open-SS','swap-D-in-sheet','bad-straps-in-both','omit-near-ground']:
        with tempfile.TemporaryDirectory(prefix='hub-check-') as tmp:
            d=Path(tmp)
            for file in (PCB,SCH,NAME+'.kicad_pro','HubLab.kicad_sym','sym-lib-table','fp-lib-table'):
                shutil.copyfile(folder/file,d/file)
            shutil.copytree(folder/'HubLab.pretty',d/'HubLab.pretty')
            if job=='swap-D-in-sheet':
                data=(d/SCH).read_text()
                for n,old,new in [(2,'N','P'),(3,'P','N')]:
                    needle=uid('J3','label',n)
                    before,sep,after=data.partition(needle)
                    require(sep and 'global_label' in before[-180:],'label UUID unavailable')
                    i=before.rindex('global_label')
                    require('P2_D_'+old in before[i:],'incorrect pin')
                    data=before[:i]+before[i:].replace('P2_D_'+old,'P2_D_'+new)+sep+after
                (d/SCH).write_text(data)
            elif job=='bad-straps-in-both':
                for f in (PCB,SCH):
                    data=(d/f).read_text()
                    require(data.count('200k 1%')==3,'strap sample')
                    (d/f).write_text(data.replace('200k 1%','10k 1%'))
            else:
                how=("b.Remove(max((t for t in b.GetTracks() if t.GetNetname()=='UP_RX_P'),key=lambda t:t.GetLength()))" if job=='open-SS'
                     else "b.Remove(next(z for z in b.Zones() if z.GetLayer()==k.In1_Cu))")
                swig(d,f"import pcbnew as k\np={PCB!r}\nb=k.LoadBoard(p)\n{how}\nb.BuildConnectivity()\nk.SaveBoard(p,b)\n")
            for tool,op,opts,file in [('sch','erc',[],SCH),('pcb','drc',['--all-track-errors','--schematic-parity'],PCB)]:
                subprocess.run([CLI,tool,op,*opts,'--severity-all','--format','json','-o',op+'.json',file],
                               cwd=d,capture_output=True,check=True,timeout=60)
            drc,erc=load(d/'drc.json'),load(d/'erc.json')
            stats=dict(case=job,erc=sum(len(x['violations']) for x in erc['sheets']),drc=len(drc['violations']),
                       opens=len(drc['unconnected_items']),parity=len(drc['schematic_parity']))
            if job=='open-SS':require(stats['opens']>0,'open lane missed')
            if job=='swap-D-in-sheet':require(stats['parity']>0,'polarity mismatch missed')
            if job in ('bad-straps-in-both','omit-near-ground'):
                subprocess.run(['/usr/bin/python3','-B',ROOT/'measure.py'],cwd=d,env=env,capture_output=True,check=True,timeout=60)
                m=load(d/'measured.json')
                try:
                    if job=='bad-straps-in-both': design_checks(m)
                    else: planes(m)
                except ValueError as e: stats['additional_gate']=str(e)
                else: raise ValueError('false accept '+job)
            cases.append(stats)
            print(stats,flush=True)
    require(start==[sha(folder/k) for k in (PCB,SCH,NAME+'.kicad_pro')],'source changed')
    save(folder/'native-controls.json',dict(cases=cases,source_unchanged=True))
if __name__=='__main__':run(Path(sys.argv[1]))
