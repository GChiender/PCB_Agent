"""Read S44-R2 through pcb-rnd. The tEDAx netlist alone cannot prove continuity."""
import hashlib
import itertools
import json
import re
import subprocess
from collections import Counter
from pathlib import Path

from .geometry import require, xy
from .layout import attempt, revised, stack_names

RULES = dict(bloat=.15, min_wid=.10, min_ring=.15, min_drill=.40, shrink=.05)


def verdict(log):
    return ('--- netlist check ---' in log and
            'The layout is complete and has no shorted nets.' in log and
            'DRC: 12/12 invalid_text_chars -1/-1' in log and
            not re.search(r'(?m)^\s*(?:[EW]:|\d+:|.*Violations: [1-9])',log))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def number(s):
    if s.endswith("in"):
        return round(float(s[:-2])*25.4,6)
    if s.endswith("um"):
        return round(float(s[:-2])*.001,6)
    if s.endswith('mm'):
        return round(float(s[:-2]),6)
    if s.endswith('mil'):
        return round(float(s[:-3])*.0254,6)
    require(float(s)==0,'Unknown units')
    return 0.


def records(text):
    """Restricted to editor output for this single writer. Coordinates in millimetres."""
    layer=None
    kind=None
    data={}
    trace,holes,pads,outline=[],[],[],[]
    for row in text.splitlines():
        row=row.strip()
        if row.startswith(('ha:Cu','ha:Outline ', 'ha:placements ', 'ha:keepouts ')):
            layer=row.split()[0][3:]
        if row.startswith('refdes='):
            ref=row[7:]
        if row.startswith(('ha:line.','ha:padstack_ref.')):
            data={}
            kind=row.split('.')[0][3:]
        elif kind and row.startswith(('x1=','proto=','term=','s44_', 's44=', 'clearline=')):
            data.update(re.findall(r'(\w+)=([^;\s]+)',row))
            if kind=='line' and row.startswith(('s44_','s44=')):
                points=tuple(number(data[k]) for k in ('x1','y1','x2','y2'))
                if layer=='Outline':
                    outline.append(points)
                elif 's44_net' in data:
                    trace.append((int(layer[2:4]),data['s44_net'],*points,number(data['thickness'])))
                kind=None
            elif kind=='padstack_ref' and row.startswith(('term=', 's44_id=', 's44_hole=')):
                point=(number(data['x']),number(data['y']))
                if 'term' in data:
                    pads.append((ref,data['term'],*point))
                else:
                    holes.append((data.get('s44_id',data.get('s44_hole')),int(data['proto']),
                                  *point,number(data['clearance']),int(data.get('clearline',0))))
                kind=None
    return [Counter(items) for items in (trace,holes,pads,outline)]


def compare(board, stack, connections, exported):
    layers=stack_names(stack)
    require(layers==['Cu'+l['name'][1:] for l in board['layers']], 'layer identity')
    nets,lines,holes,pads=[],[],[],[]
    for pair in board['pairs']:
        for k in 'PN':
            t=pair[k]
            n=t['net']
            for ref,pad in zip([pair['asic_boundary'],pair['connector']],t['pads']):
                nets.append((n,ref,n))
                pads.append((ref,n,*xy(pad)))
            for s in t['segments']:
                for a,b in itertools.pairwise(s['points']):
                    lines.append((s['layer'],n,*a,*b,t['width']))
            for v in t['vias']:
                holes.append((v['id'],0,*xy(v),.15,1))
    holes.extend((v['id'],0,*xy(v),0.,0) for v in board['returns'])
    holes.extend((v['id'],{4.5:1,3.4:2}[v['diameter']],*xy(v),0.,0) for v in board['holes'])
    outline=[(*a,*b) for a,b in itertools.pairwise(board['board']['outline'])]
    parsed=records(exported)
    for label,want,got in zip(('line','hole','terminal','outline'),(lines,holes,pads,outline),parsed):
        require(Counter(want)==got, f'{label} changed after save: {list((Counter(want)-got).items())[:2]}')
    require(exported.count('ha:polygon.')==20 and exported.count('ta:hole {')==240,
            'missing reference planes or mechanical cutouts')
    require('end netlist' in connections and Counter(tuple(r.split()[1:]) for r in connections.splitlines()
            if r.strip().startswith('conn '))==Counter(nets),'terminal mapping')
    return dict(copper=len(layers),lines=len(lines),copper_terminals=len(pads),holes=len(holes),
                nets=len(nets)//2,profile_centerline_mm=[265,370],reference_polygons=20)


def inspect(board_file, folder):
    board=revised(attempt())
    read=lambda n:(folder/n).read_text()
    for n in ('load.log','stat.log'):
        require(not read(n).strip(), 'load failed or warned: '+n)
    result=compare(board, read('stackup.tdx'),read('nets.tdx'),read('roundtrip.lht'))
    stats=read('editor.stat')
    for key,v in [('physical_copper_layers',44),('holes_plated',8192),('holes_unplated',12),
                  ('nets',2048),('terms',4096)]:
        require(re.findall(rf'(?m)^\s*{key}=(\d+)$',stats) and
                all(int(i)==v for i in re.findall(rf'(?m)^\s*{key}=(\d+)$',stats)),key)
    require(not re.search(r'ha:rat\.',read('post.lht')), 'unrouted nets')
    require(verdict(read('verify.log')), 'check native DRC evidence')
    return dict(result, revision="S44-R2", board_sha256=digest(board_file), rules_mm=RULES,
                eda='pcb-rnd 3.0.3 + PCB_MAX_LAYER=96', drc='clear under practice rules only',
                release='BLOCKED', evidence={n:digest(folder/n) for n in
                ('roundtrip.lht','editor.stat','stackup.tdx','nets.tdx','post.lht','verify.log')})


def run(eda,board_file,output):
    """Run only on a trusted S44 file and a local wide-layer pcb-rnd build."""
    folder=output.resolve()
    require(not re.search(r'[,()\r\n\x00]',str(folder)),'unsafe output path for batch actions')
    folder.mkdir(exist_ok=False,parents=True)
    tool=str(Path(eda).resolve(strict=True))
    def call(name,args,script=''):
        with (folder/name).open('x') as log:
            subprocess.run([tool,*map(str,args)],input=script,text=True,cwd=folder,timeout=480,
                           check=True,stdout=log,stderr=subprocess.STDOUT)
    saved=folder/'roundtrip.lht'
    call('load.log',['--gui','batch',board_file.resolve()],f'SaveTo(LayoutAs,{saved},lihata)\nQuit()\n')
    call('stat.log',['-x','stat','--outfile',folder/'editor.stat',saved])
    flags=[arg for key,n in RULES.items() for arg in ['-c',f'design/{key}={n}mm']]
    call('verify.log',['--gui','batch',*flags,saved],
         f'SaveTedax(stackup,{folder}/stackup.tdx)\nSaveTedax(netlist,{folder}/nets.tdx)\n'
         f'AddRats(AllRats)\nSaveTo(LayoutAs,{folder}/post.lht,lihata)\nDRC(simple)\nQuit()\n')
    result=inspect(board_file,folder)
    (folder/'native.json').write_text(json.dumps(result,indent=2)+'\n')
    return result
