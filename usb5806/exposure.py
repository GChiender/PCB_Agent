"""Independent finite-segment spacing review. No field, compliance or timing inference."""
from collections import defaultdict, Counter
from pathlib import Path
import csv
import json
import math
import sys


def union_length(spans):
    total = 0.0
    end = -math.inf
    for a, b in sorted(spans):
        total += max(0., b - max(end, a))
        end = max(end, b)
    return total


def intervals(a, b, c, d, radius):
    """On AB, intersect the open capsule around CD and the parallel projection of CD.

    Lengths are measured from A in mm. Caps add proximity but never parallel length.
    Projected pieces are deliberately returned unmerged for downstream set union.
    """
    length, base = math.dist(a, b), math.dist(c, d)
    if min(length, base, radius) <= 0:
        raise ValueError('a nonzero trace and radius are required')
    ux, uy = (b[0]-a[0])/length, (b[1]-a[1])/length
    vx, vy = (d[0]-c[0])/base, (d[1]-c[1])/base
    dx, dy = a[0]-c[0], a[1]-c[1]
    along, across = ux*vx+uy*vy, ux*vy-uy*vx
    close, parallel = [], []
    lo, hi = 0., length
    # Clip AB against the strip and the two flat ends of CD.
    for pos, slope, low, high in [(dx*vx+dy*vy, along, 0., base),
                                  (dx*vy-dy*vx, across, -radius, radius)]:
        if abs(slope) < 1e-12:
            if not low < pos < high:
                hi = -1.
                break
        else:
            x, y = (low-pos)/slope, (high-pos)/slope
            lo, hi = max(lo, min(x, y)), min(hi, max(x, y))
    if hi > lo:
        close.append((lo, hi))
        if abs(across) <= 1.e-6:
            parallel.append((lo, hi))
    # Circular caps. Include perpendicular traces exactly over either endpoint.
    for e in (c, d):
        x, y = e[0]-a[0], e[1]-a[1]
        midpoint = x*ux + y*uy
        r2 = radius*radius - (x*uy-y*ux)**2
        if r2 <= 0:
            continue
        delta = math.sqrt(r2)
        lo, hi = max(0., midpoint-delta), min(length, midpoint+delta)
        if hi > lo:
            close.append((lo, hi))
    return close, parallel


def classify(n, names):
    if n in names:
        return 'D' if n.endswith('_D') else 'SS'
    if n == 'GND':
        return 'ground'
    return 'power' if n in ('VDD12', 'VDD33', 'PORT5V') else 'control'


def analyze(m, audit):
    mapping = {}
    pairs = {p['name'] for p in audit['channels']}
    for ch in audit['channels']:
        for wire in ch['lanes']:
            n = wire['net']
            mapping[n] = ch['name']
            if wire['cap']:
                mapping[n[:-1]+'IC_'+n[-1]] = ch['name']
    flags = {(layer, g['pair'], g['other']): g for layer, record in audit['geometry'].items()
             for g in record['track_spacing_review']}
    spans = defaultdict(lambda: defaultdict(list))
    along = defaultdict(lambda: defaultdict(list))
    coupled, lengths = defaultdict(list), Counter()
    found = set()
    for layer in audit['geometry']:
        edges = [(k, t, sorted((t['a'][0], t['b'][0])), sorted((t['a'][1], t['b'][1])))
                 for k, t in enumerate(m['tracks']) if t['layer'] == layer]
        for k, t, x, y in edges:
            n = t['net']
            if n not in mapping:
                continue
            name = mapping[n]
            lengths[name] += math.dist(t['a'], t['b'])
            for j, other, u, v in edges:
                if k == j:
                    continue
                neighbor = mapping.get(other['net'], other['net'])
                same = name == neighbor
                if same and n[-1] == other['net'][-1]:
                    continue
                target = .242 if same else (.48 if name.endswith('_D') else .80)
                sumr = .5 * (t['w'] + other['w'])
                radius = target + sumr - 1e-6
                if max(x[0]-u[1], u[0]-x[1], y[0]-v[1], v[0]-y[1]) >= radius:
                    continue
                close, par = intervals(t['a'], t['b'], other['a'], other['b'], radius)
                if same:
                    if par:
                        a, b, c = t['a'], t['b'], other['a']
                        gap = abs((b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])) / math.dist(a,b) - sumr
                        if gap >= .238:
                            coupled[name,k].extend(par)
                    continue
                if union_length(close) <= 1e-8:
                    continue
                key = (layer, name, neighbor)
                found.add(key)
                spans[key][k].extend(close)
                along[key][k].extend(par)
    if found != set(flags):
        raise ValueError('analytical spacing review differs from KiCad readback screen '+str(found ^ set(flags)))
    coverage = []
    for name in sorted(pairs):
        nominal = sum(union_length(s) for (n,k), s in coupled.items() if n == name)
        coverage.append(dict(pair=name, total_mm=round(lengths[name], 5),
                             nominal_parallel_mm=round(nominal, 5),
                             nominal_percent=round(100*nominal/lengths[name], 3)))
    reviews = []
    for layer, name, other in sorted(flags, key=lambda key: (flags[key]['gap_mm'], key[1], key[2], key[0])):
        key = layer, name, other
        g = flags[key]
        close = sum(map(union_length, spans[key].values()))
        parallel = sum(map(union_length, along[key].values()))
        if not (0 <= parallel <= close+1e-8 <= lengths[name]+1e-6):
            raise ValueError(key)
        reviews.append(dict(id=len(reviews)+1, layer=layer, pair=name, other=other,
                            neighbor=classify(other,pairs), gap_mm=g['gap_mm'], target_mm=g['target_mm'],
                            near_mm=round(close,5), parallel_mm=round(parallel,5),
                            x_mm=g['at'][0], y_mm=g['at'][1], status='REVIEW'))
    return dict(method='Sum of the disjoint projected lengths on both conductors per directed group, excluding pads and vias. Parallel excludes circular ends. Nominal pair coverage uses 0.240 mm edge gap within 0.002 mm on parallel segments. No crosstalk, delay or pass/fail prediction.',
                reviews=reviews, nominal=coverage, counts=dict(Counter(r['neighbor'] for r in reviews)),
                source='measured.json + audit.json', release=False)


def run(root):
    data = analyze(*(json.loads((root/f).read_bytes()) for f in ('measured.json','audit.json')))
    (root/'exposure.json').write_text(json.dumps(data, indent=2, allow_nan=False)+'\n',encoding='utf8')
    for rows, name in [(data['reviews'],'spacing-review.csv'),(data['nominal'],'pair-coverage.csv')]:
        with (root/name).open('w', newline='', encoding='utf-8-sig') as f:
            writer = csv.DictWriter(f, list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    print(len(data['reviews']), data['counts'])
    print('Longest combined parallel projection',max(data['reviews'],key=lambda g:g['parallel_mm']))
    print('Nominal geometry coverage', min(r['nominal_percent'] for r in data['nominal']),
          max(r['nominal_percent'] for r in data['nominal']))


if __name__ == '__main__':
    run(Path(sys.argv[1]))
