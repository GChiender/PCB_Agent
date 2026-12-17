"""Verify the portable project from a fresh copy using KiCad 9 and its Python API."""
import json,os,re,subprocess,sys,tempfile
from pathlib import Path
from zipfile import ZipFile
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import package
from package import must


def verify():
    driver=ROOT.parent/'tools/kicad-cli'
    prefix=Path(os.environ.get('PCB_AGENT_KICAD_ROOT',Path.home()/'.local/opt/pcb-agent-kicad'))/'usr'
    env=dict(os.environ,PYTHONPATH=str(prefix/'lib/python3/dist-packages'),
             LD_LIBRARY_PATH=str(prefix/'lib/x86_64-linux-gnu'))
    package.checkzip(ROOT/package.SMALL,package.project(ROOT))
    with tempfile.TemporaryDirectory(prefix='hub-roundtrip-') as tmp:
        with ZipFile(ROOT/package.SMALL) as z:
            z.extractall(tmp)
        work=Path(tmp)/'USB5806_Lab'
        name='USB5806_Lab'
        def run(*args,env=None):
            process=subprocess.run(args,cwd=work,env=env,stdin=subprocess.DEVNULL,capture_output=True,timeout=120)
            if process.returncode:
                raise RuntimeError((process.stdout+process.stderr).decode('utf8','replace')[-900:])
            return process.stdout.decode('utf8','replace').strip()
        def read(file):
            return json.loads((work/file).read_bytes())
        def drc(file):
            run(driver,'pcb','drc','--all-track-errors','--schematic-parity','--severity-all','--format','json',
                '-o',file,name+'.kicad_pcb')
            data=read(file)
            return {n:len(data[n]) for n in ('violations','unconnected_items','schematic_parity')}
        report={'cli':run(driver,'version'),'unpacked_files':len(package.KICAD)}
        run(driver,'sch','erc','--format','json','--severity-all','-o','erc.json',name+'.kicad_sch')
        report['erc']=sum(len(k['violations']) for k in read('erc.json')['sheets'])
        report['drc_before']=drc('before.json')
        run(driver,'sch','export','netlist','--format','kicadxml','-o','netlist.xml',name+'.kicad_sch')
        run(driver,'pcb','export','step','--force','--cut-vias-in-body','-o',name+'.step',name+'.kicad_pcb')
        must((work/(name+'.step')).stat().st_size>2_000_000,'missing 3D components')
        report['exported_step']=True
        run('/usr/bin/python3','-B',ROOT/'measure.py','--fill',env=env)
        report['drc_after']=drc('after.json')
        must(not report['erc'] and not any(report['drc_before'].values()) and not any(report['drc_after'].values()),'rules')
        report['geometry_matches']=read('measured.json')==json.loads((ROOT/'output/measured.json').read_bytes())
        def normalized(folder):
            text=(folder/'netlist.xml').read_text(encoding='utf8')
            return re.sub(r'<date>[^<]*</date>','',text.replace(str(work)+'/',''))
        report['same_netlist_ignoring_date_and_path']=normalized(work)==normalized(ROOT/'output')
        must(report['geometry_matches'] and report['same_netlist_ignoring_date_and_path'],'roundtrip mismatch')
        return report


if __name__=='__main__':
    print(json.dumps(verify(),indent=2))
