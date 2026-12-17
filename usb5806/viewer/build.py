"""Package KiCad readback and reviewed cards as local browser data, no web requests."""
from pathlib import Path
import csv,json,sys
ROOT=Path(__file__).resolve().parent.parent
OUT=ROOT/'output'
def load(f):return json.loads(f.read_bytes())
def data():
    m=load(OUT/'measured.json')
    a=load(OUT/'audit.json')
    layout=load(OUT/'design.json')
    pins=list(csv.DictReader((OUT/'pin-review.csv').open(encoding='utf8')))
    gaps=[]
    for layer,z in a['geometry'].items():
        gaps.extend([dict(g,layer=layer) for g in z['track_spacing_review']])
    gaps.sort(key=lambda g:(g['gap_mm'],g['pair'],g['other']))
    projection=load(OUT/'exposure.json')
    for i,(gap,row) in enumerate(zip(gaps,projection['reviews'],strict=True),1):
        if row['id']!=i or any(row[k]!=gap[k] for k in ('layer','pair','other','gap_mm','target_mm')):
            raise ValueError('mismatched spacing review')
        gap.update(near_mm=row['near_mm'],parallel_mm=row['parallel_mm'])
    coverage={r['pair']:r['nominal_percent'] for r in projection['nominal']}
    source=ROOT.parent/'learning/cards.json'
    cards=[c for c in load(source if source.is_file() else ROOT/'data/cards.json') if c['id'].startswith('USB')]
    if len(cards)!=50:raise ValueError('USB lesson count')
    for card in cards:
        for ref in card['refs']:
            if ref['kind']=='lab':
                if source.is_file() and not ref['url'].startswith('../usb5806/'): raise ValueError('not a portable reference')
                ref['url']=ref['url'].removeprefix('../usb5806/')
                if not (ROOT/ref['url']).resolve().is_relative_to(ROOT) or not (ROOT/ref['url']).is_file():raise FileNotFoundError(ref['url'])
    (ROOT/'data/cards.json').write_text(json.dumps(cards,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    # Preserve the saved filled polygons, including reliefs. No redrawing from rectangle extents.
    fills={}
    for z in m['zones']:
        fills.setdefault(z['layer'],[]).append([z['net'],' '.join(
            'M'+' '.join(f'{x:g},{y:g}' if int(x)==x and int(y)==y else f'{x},{y}' for x,y in r)+'Z' for r in z['rings'])])
    bodies=[]
    for ref,p in m['components'].items():
        fp=p['footprint'].split(':')[1]
        if fp=='Mount_M3':continue
        bodies.append([ref,*p['at'],p['angle'],p['layer'],*layout['packages'][fp]['body']])
    board={
        'bounds':m['bounds'],'bodies':bodies,
        'tracks':[[t['net'],t['layer'],t['w'],*t['a'],*t['b']] for t in m['tracks']],
        'vias':[[v['net'],v['d'],v['drill'],*v['at']] for v in m['vias']],
        'pads':[[p['ref'],p['n'],p['net'],p['layer'],*p['at'],*p['dims'],*p['drill']] for p in m['pads'] if p['cu'] or p['npth']],
        'channels':a['channels'],'gaps':gaps,'coverage':coverage,'planes':fills,'pins':pins,'cards':cards,
        'startup':load(OUT/'spice.json')['port_cases'],'power':load(OUT/'plane-dc.json')['ports'],
        'rail':load(OUT/'electrical.json')['rails'],'stack':layout['stack']}
    js=json.dumps(board,ensure_ascii=False,separators=(',',':'),allow_nan=False)
    (ROOT/'viewer/evidence.js').write_text('const HUB = '+js+';\n',encoding='utf8')
    print('viewer',len(cards),'cards',len(gaps),'reviews',len(js),'characters')
if __name__=='__main__':data()
