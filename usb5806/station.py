"""A minimal, in-memory drawing packet for isolated local replay or a connected Windows station."""
from pathlib import Path
import base64, hashlib, json, os, secrets, subprocess, sys, textwrap, zlib

HERE=Path(__file__).resolve().parent
INPUT=('circuit.py','common.py','geometry.py','placement.py','sheet.py','draw.py','pairs.py','data/pins.csv','data/controls.json')
def sha(b): return hashlib.sha256(b).hexdigest()
def encode(d):
    return base64.b64encode(zlib.compress(json.dumps(d,sort_keys=True).encode('ascii'),9)).decode('ascii')

def worker(payload):
    from pathlib import Path
    import sys,json,platform,base64,tempfile,zlib,hashlib
    body=json.loads(zlib.decompress(base64.b64decode(payload,validate=True)))
    if platform.system()!=body['system'] or sys.version_info<(3,10): raise ValueError('peer or version')
    with tempfile.TemporaryDirectory(prefix='hub-lab-') as fresh:
        root=Path(fresh)
        (root/'data').mkdir()
        for key,raw in body['code'].items():
            dst=root/key
            if not dst.resolve().is_relative_to(root.resolve()):raise ValueError('bad member')
            dst.write_bytes(raw.encode('utf-8'))
        sys.path.insert(0,str(root))
        import draw
        out=root/'work'
        counters=draw.draw(out)
        result={p.relative_to(out).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(out.rglob('*')) if p.is_file()}
    print(json.dumps(dict(nonce=body['nonce'],digest=hashlib.sha256(payload.encode('ascii')).hexdigest(),
                          stats=counters,outputs=result,removed=not root.exists())))

def command(online):
    if not online: return [sys.executable,'-IB','-X','utf8','-']
    # Never guess a host, open another session, or read a credential.
    import re, stat
    target=os.environ['PCB_WIN_TARGET']
    if not re.fullmatch(r'[\w.-]+@[A-Za-z0-9.][A-Za-z0-9.\-]*',target) or target.startswith('-'):
        raise ValueError('explicit Windows user and host required')
    path=Path(os.environ['PCB_WIN_CONTROL'])
    st=path.lstat()
    if not stat.S_ISSOCK(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode & 0o077:
        raise ValueError('a private, connected SSH control socket is required')
    return ['ssh','-F','/dev/null','-T','-S',str(path),'-o','BatchMode=yes',
            '-o','ProxyCommand=/bin/false','-o','ClearAllForwardings=yes',target,'py.exe -3 -X utf8 -IB -']

def replay(out,online=False):
    import draw,inspect,platform
    code={key:(HERE/key).read_text(encoding='utf8') for key in INPUT}
    nonce=secrets.token_hex(16)
    system='Windows' if online else platform.system()
    payload=encode(dict(nonce=nonce,system=system,code=code))
    blocks='\n'.join(repr(x) for x in textwrap.wrap(payload,1400))
    source=(inspect.getsource(worker)+'\nworker(\n'+blocks+'\n)\n').encode('ascii')
    r=subprocess.run(command(online),input=source,capture_output=True,timeout=125)
    if r.returncode or len(r.stdout)>64000:
        raise RuntimeError('isolated redraw failed on '+system)
    msg=json.loads(r.stdout)
    if msg['nonce']!=nonce or msg['digest']!=sha(payload.encode('ascii')) or msg['stats']['system']!=system or not msg['removed']:
        raise ValueError('station identity or cleanup')
    before=set(out.rglob('*'))
    primary=draw.draw(out)
    reference={p.relative_to(out).as_posix():sha(p.read_bytes()) for p in sorted(set(out.rglob('*'))-before) if p.is_file()}
    if len(reference)!=23 or msg['outputs']!=reference:
        raise ValueError('divergent files '+str([name for name,d in reference.items() if msg['outputs'].get(name)!=d]))
    receipt=dict(reference=primary,peer=msg['stats'],remote_windows=online,
        scope='Deterministic pre-fill drawing. Hashes of all 23 source outputs were returned. The reference copy is used for local KiCad review.',
        matched_before_fill=len(reference),outputs=reference,inputs={k:sha(v.encode('utf-8')) for k,v in code.items()},
        peer_ephemeral_cleanup=True)
    (out/'station.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    return {k:receipt[k] for k in ('reference','peer','remote_windows','matched_before_fill')}

if __name__=='__main__':
    import argparse
    ap=argparse.ArgumentParser()
    ap.add_argument('dest',type=Path)
    ap.add_argument('--windows',action='store_true')
    a=ap.parse_args()
    a.dest.mkdir(parents=True,exist_ok=False)
    print(replay(a.dest,a.windows))
