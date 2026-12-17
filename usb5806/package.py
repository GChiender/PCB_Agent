"""Explicit release lists. No recursive scans, temporary machine state or vendor files."""
from pathlib import Path, PurePosixPath
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
import argparse, hashlib, json, os, tempfile

ROOT=Path(__file__).resolve().parent
SMALL='output/USB5806-KiCad.zip'
FULL='USB5806-EDA.zip'
DRIVERS=('tools/kicad-cli','pcb-hub')
MODELS='A48393 ASE3225 B692221 C0402 C0603 C0805 C1210 DBV5 DBV6 DPY E63 R0402 SCN6K VQFN100_KD'.split()
KICAD=tuple(sorted([
    *'USB5806_Lab.kicad_pcb USB5806_Lab.kicad_sch USB5806_Lab.kicad_pro HubLab.kicad_sym sym-lib-table fp-lib-table bom.csv pin-review.csv'.split(),
    *('HubLab.pretty/'+m+'.kicad_mod' for m in MODELS+['Mount_M3']),
    *('models/'+m+'.step' for m in MODELS)
]))
RESULTS=KICAD+tuple('''USB5806_Lab.pdf USB5806_Lab.step assembly.jpg top.png bottom.png
audit.json bench-template.csv bench.json design.json drc.json electrical.json erc.json exposure.json
field.json flow.json harness.png harness.svg harness.yml leads.csv measured.json mechanical.json
models.json native-controls.json negative.json netlist.xml pair-coverage.csv plane-dc.json screen.json
spacing-review.csv spice.json station.json supply.cir transient.csv workflow.mmd'''.split())
SOURCES='''__init__ audit bench circuit common draw electrical exposure field flow geometry geometry_check
harness hub measure mechanical models mutate native_controls package pairs placement power route screen
sheet spice station study'''.split()
DATA='cards.json catalog.json controls.json pins.csv portmap.csv sources.json variants.json videos.json web.json'.split()
VIEW='''browser.cjs art.cjs print.cjs back.png board.png build.py compare.png evidence.js gnd.png manual.py p3.png pin83.png print.css
style.css up.png vcc.png view.js'''.split()
CHECKS='frozen hub-final hub-first hub-full manual projection reopen ui'.split()
TESTS='''compare_projection.py reopen.py extra.txt lookup.txt negative.txt paraphrase.txt
test_device.py test_exposure.py test_graph.py test_portable.py'''.split()
FILES=tuple(sorted(['.gitattributes','README.md','USB5806-研读手册.pdf','USB5806设计与研读.md','研读手册.html',
                    'index.html','lessons.txt','search.cpp',SMALL,
                    *(m+'.py' for m in SOURCES),*('data/'+n for n in DATA),*('viewer/'+n for n in VIEW),
                    *('checks/'+n+'.json' for n in CHECKS),*('tests/'+n for n in TESTS),
                    *('output/'+c for c in RESULTS)]))
ARCHIVED=FILES+('SHA256SUMS',FULL,FULL+'.sha256')
def digest(b):
    return hashlib.sha256(b).hexdigest()

def must(condition, message):
    if not condition:
        raise ValueError(message)

def content(root, name):
    p=root/name
    must(not p.is_symlink() and p.is_file() and p.resolve()==p.absolute() and p.stat().st_size>0, 'missing or linked '+name)
    return p.read_bytes()

def project(root):
    return {'USB5806_Lab/'+f:content(root, 'output/'+f) for f in KICAD}

def complete(root):
    files={'usb5806/'+f:content(root, f) for f in FILES+('SHA256SUMS',)}
    files.update({f:content(root.parent,f) for f in DRIVERS})
    return files

def checkzip(path, members):
    with ZipFile(path) as z:
        names=z.namelist()
        must(len(names)==len(members) and set(names)==set(members) and not z.comment,'zip member set differs')
        for i in z.infolist():
            f=i.filename
            must(not i.comment and not i.extra and i.external_attr>>16==(0o100755 if f in DRIVERS else 0o100644)
                 and i.file_size==len(members[f]) and z.read(i)==members[f], 'zip member differs '+f)

def writezip(path, members):
    with tempfile.TemporaryDirectory(dir=path.parent) as staging:
        temp=Path(staging)/path.name
        with ZipFile(temp,'x') as z:
            for name,raw in sorted(members.items()):
                parts=PurePosixPath(name)
                must(not parts.is_absolute() and '..' not in parts.parts and '\\' not in name and ':' not in name, 'unsafe path')
                item=ZipInfo(name, (2026,12,17,0,0,0))
                item.create_system=3
                item.external_attr=(0o100755 if name in DRIVERS else 0o100644)<<16
                z.writestr(item,raw,compress_type=ZIP_DEFLATED,compresslevel=9)
        checkzip(temp,members)
        os.replace(temp,path)

def sums(root):
    must(len(set(FILES))==len(FILES),'duplicate allowlist entries')
    return ''.join(digest(content(root,k))+'  '+k+'\n' for k in FILES).encode('utf8')

def validate(root=ROOT, require_full=False):
    must(content(root,'SHA256SUMS')==sums(root),'manifest differs')
    checkzip(root/SMALL,project(root))
    present=(root/FULL).exists() or (root/(FULL+'.sha256')).exists()
    if require_full or present:
        checkzip(root/FULL,complete(root))
        must(content(root,FULL+'.sha256')==(digest(content(root,FULL))+'  '+FULL+'\n').encode(),'full archive differs')
    return dict(signed=False,manifest_files=len(FILES),project_files=len(KICAD),
                complete_files=len(FILES)+1+len(DRIVERS) if present else None,matched=True)

def build(mode='all',root=ROOT):
    writezip(root/SMALL,project(root))
    if mode=='project':
        return {'project_files':len(KICAD)}
    (root/'SHA256SUMS').write_bytes(sums(root))
    writezip(root/FULL,complete(root))
    (root/(FULL+'.sha256')).write_bytes((digest(content(root,FULL))+'  '+FULL+'\n').encode())
    return validate(root,True)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['project','all','verify'])
    mode=parser.parse_args().mode
    print(json.dumps(validate() if mode=='verify' else build(mode)))
