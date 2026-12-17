"""Place stock KiCad 9 THT footprints, then route point-to-point on two layers."""

import heapq
import math
import os
import re
from collections import defaultdict
from pathlib import Path
from uuid import UUID, uuid5

GRID = 0.635
WIDTH = 0.30
ORIGIN = (80, 60)
LAYERS = """(layers (0 "F.Cu" signal) (2 "B.Cu" signal)
 (5 "F.SilkS" user "F.Silkscreen") (7 "B.SilkS" user "B.Silkscreen")
 (1 "F.Mask" user) (3 "B.Mask" user) (25 "Edge.Cuts" user)
 (31 "F.CrtYd" user "F.Courtyard") (29 "B.CrtYd" user "B.Courtyard")
 (35 "F.Fab" user) (33 "B.Fab" user))"""


def library_root():
    prefix = Path(os.getenv('PCB_AGENT_KICAD_ROOT', Path.home() / '.local/opt/pcb-agent-kicad'))
    path = prefix / 'usr/share/kicad/footprints'
    if path.is_dir():
        return path
    return Path(os.getenv('KICAD9_FOOTPRINT_DIR', '/usr/share/kicad/footprints'))


def parse(text):
    """Read the S-expressions of the trusted, allowlisted stock footprints."""
    stack = [[]]
    for tok in re.findall(r'"(?:[^"\\]|\\.)*"|[()]|[^\s()"]+', text):
        if tok == '(':
            stack.append([])
        elif tok == ')':
            node = stack.pop()
            stack[-1].append(node)
        else:
            stack[-1].append(tok)
    if len(stack) != 1 or len(stack[0]) != 1:
        raise ValueError('封装表达式不完整')
    return stack[0][0]


def sexpr(node):
    if isinstance(node, str):
        return node
    return '(' + ' '.join(map(sexpr, node)) + ')'


def children(node, key):
    return [n for n in node if isinstance(n, list) and n[0] == key]


def field(node, key):
    return children(node, key)[0]


def rekey(node, parent):
    # Some stock footprints include per-item IDs. Each placed copy must own its IDs.
    if node[0] == 'uuid':
        node[1] = f'"{uuid5(parent, node[1])}"'
    for sub in node:
        if isinstance(sub, list):
            rekey(sub, parent)


def footprint(part, ids):
    lib, name = part['footprint'].split(':')
    path = library_root() / (lib + '.pretty') / (name + '.kicad_mod')
    fp = parse(path.read_text())
    rekey(fp, UUID(part['uuid']))
    fp[1] = '"' + part['footprint'] + '"'
    fp = [
        x
        for x in fp
        if not isinstance(x, list) or x[0] not in ('version', 'generator', 'generator_version')
    ]
    props = {n[1]: n for n in children(fp, 'property')}
    props['"Reference"'][2] = '"' + part['ref'] + '"'
    props['"Value"'][2] = '"' + part['value'] + '"'
    pads = []
    for pad in children(fp, 'pad'):
        pin = int(pad[1].strip('"'))
        net = part['nets'][pin - 1]
        pad.append(['net', str(ids[net]), '"' + net + '"'])
        x, y = map(float, field(pad, 'at')[1:3])
        radius = max(map(float, field(pad, 'size')[1:])) / 2
        pads.append((pin, x, y, radius, net))
    if sorted(p[0] for p in pads) != list(range(1, len(part['nets']) + 1)):
        raise ValueError('实际焊盘与定义不一致 ' + part['ref'])
    return fp, pads


def positions(spec):
    parts = spec['parts']
    w, h = spec['width'], spec['height']
    # For repeated R + LED branches keep each series pair in its own row.
    if (
        len(parts) % 2
        and parts[0]['kind'] == 'header'
        and len(parts[0]['nets']) == 2
        and all(p['kind'] == ('r' if i % 2 else 'led') for i, p in enumerate(parts[1:], 1))
    ):
        rows = len(parts) // 2
        if w < 30 or h < rows * 8 + 2:
            raise ValueError('指示灯板空间不足，请加大板框')
        yield w * 0.13, h / 2
        for i in range(rows):
            y = (i + 0.5) * h / rows + 0.65
            yield w * 0.47, y
            yield w * 0.82, y
        return

    # Choose a grid that accommodates the largest part in each cell.
    def extent(p):
        count = len(p['nets'])
        if p['kind'] == 'header':
            return 7, 2.54 * count + 5
        if p['kind'] == 'dip':
            return 14, 2.54 * count / 2 + 6
        return (9 if p['kind'] == 'led' else 13), 9

    choices = []
    for cols in range(1, len(parts) + 1):
        rows = math.ceil(len(parts) / cols)
        cw, ch = w / cols, h / rows
        if all(cw >= extent(p)[0] and ch >= extent(p)[1] for p in parts):
            choices.append((abs(cw / ch - 1.25) + (cols * rows - len(parts)) * 0.35, cols, cw, ch))
    if not choices:
        raise ValueError('现有布局容不下全部元件，请加大板框')
    _, cols, cw, ch = min(choices)
    for i in range(len(parts)):
        yield (i % cols + 0.5) * cw, (i // cols + 0.5) * ch + 0.7


def snap(mm):
    return round(mm / GRID)


def physical(point):
    return ' '.join(str(round(mm + off, 4)) for mm, off in zip(point, ORIGIN))


def layout(spec, ids):
    footprints, pads = [], []
    for part, (cx, cy) in zip(spec['parts'], positions(spec), strict=True):
        fp, holes = footprint(part, ids)
        x = snap(cx - max(p[1] for p in holes) / 2) * GRID
        y = snap(cy - max(p[2] for p in holes) / 2) * GRID
        uid = uuid5(UUID(part['uuid']), 'footprint')
        fp[3:3] = [['uuid', f'"{uid}"'], ['at', physical((x, y))]]
        fp.append(['path', '"/' + part['uuid'] + '"'])
        fp.append(['sheetfile', '"' + spec['name'] + '.kicad_sch"'])
        footprints.append('\n  '.join(['(footprint ' + fp[1]] + [sexpr(n) for n in fp[2:]]) + ')')
        for pin, dx, dy, r, net in holes:
            pads.append(
                dict(net=net, ref=part['ref'], pin=pin, r=r, x=round(x + dx, 4), y=round(y + dy, 4))
            )
    return footprints, pads


STEPS = [(1, 0), (0, 1), (-1, 0), (0, -1), (1, 1), (-1, 1), (-1, -1), (1, -1)]


def pathfind(start, end, blocked, xmax, ymax):
    # A* on a single layer, preferring straight and 45-degree runs.
    if start in blocked or end in blocked:
        return
    queue = [(0, 0, start, None)]
    costs = {start: 0}
    prev = {}
    while queue:
        _, cost, point, direction = heapq.heappop(queue)
        if cost > costs[point]:
            continue
        if point == end:
            result = [point]
            while point != start:
                point = prev[point]
                result.append(point)
            return result[::-1]
        x, y = point
        for dx, dy in STEPS:
            q = (x + dx, y + dy)
            if not (2 <= q[0] <= xmax and 2 <= q[1] <= ymax) or q in blocked:
                continue
            if dx and dy and ((x + dx, y) in blocked or (x, y + dy) in blocked):
                continue
            score = (
                cost + (14 if dx and dy else 10) + (4 if direction and direction != (dx, dy) else 0)
            )
            if costs.get(q, math.inf) <= score:
                continue
            costs[q] = score
            prev[q] = point
            a, b = abs(end[0] - q[0]), abs(end[1] - q[1])
            heapq.heappush(queue, (score + 10 * max(a, b) + 4 * min(a, b), score, q, (dx, dy)))


def edges(pads):
    # Prim's tree per net. Plated holes provide the only layer transitions.
    groups = defaultdict(list)
    for p in pads:
        groups[p['net']].append((snap(p['x']), snap(p['y'])))
    links = []
    for net, points in groups.items():
        done = [points.pop(0)]
        while points:
            distance, a, b = min((math.dist(a, b), a, b) for a in done for b in points)
            links.append((distance, net, a, b))
            points.remove(b)
            done.append(b)
    return sorted(links)


def route(spec, pads):
    obstacles = defaultdict(set)
    for p in pads:
        x, y = snap(p['x']), snap(p['y'])
        for dx in range(-3, 4):
            for dy in range(-3, 4):
                if (
                    max(abs((x + dx) * GRID - p['x']), abs((y + dy) * GRID - p['y']))
                    < p['r'] + 0.43
                ):
                    obstacles[p['net']].add((x + dx, y + dy))
    links = edges(pads)
    limits = tuple(int((spec[k] - 1) / GRID) for k in ('width', 'height'))
    for attempt in (links, links[::-1]):
        tracks = {'F.Cu': {}, 'B.Cu': {}}
        result = []
        for _, net, a, b in attempt:
            blocked = set().union(*(v for k, v in obstacles.items() if k != net))
            options = []
            for layer, used in tracks.items():
                other = {xy for xy, n in used.items() if n != net}
                path = pathfind(a, b, blocked | other, *limits)
                if path:
                    options.append((len(path) + (layer == 'B.Cu') * 2, layer, path))
            if not options:
                break
            _, layer, path = min(options)
            tracks[layer].update(dict.fromkeys(path, net))
            corners = [a]
            for u, v, w in zip(path, path[1:], path[2:]):
                if (v[0] - u[0], v[1] - u[1]) != (w[0] - v[0], w[1] - v[1]):
                    corners.append(v)
            corners.append(b)
            for start, end in zip(corners, corners[1:]):
                result.append((
                    net,
                    layer,
                    tuple(i * GRID for i in start),
                    tuple(i * GRID for i in end),
                ))
        else:
            return result
    raise ValueError(f'网络 {net} 未能布通，请调整 parts 顺序或增大板框')


def render(spec):
    ids = dict.fromkeys(n for p in spec['parts'] for n in p['nets'])
    ids = {net: i for i, net in enumerate(ids, 1)}
    fps, pads = layout(spec, ids)
    tracks = route(spec, pads)
    lines = [
        '(kicad_pcb (version 20241229) (generator "BoardAgent")',
        '(general (thickness 1.6)) (paper "A4")',
        LAYERS,
        '(setup (pad_to_mask_clearance 0))',
        '(net 0 "")',
        *(f'(net {i} "{n}")' for n, i in ids.items()),
        *fps,
    ]
    corner = physical((spec['width'], spec['height']))
    lines.append(
        f'(gr_rect (start {physical((0, 0))}) (end {corner}) '
        '(stroke (width 0.05) (type default)) (fill no) (layer "Edge.Cuts"))'
    )
    headers = {
        p['ref']
        for p in spec['parts']
        if p['kind'] == 'header' and 'VCC' in p['nets'] and 'GND' in p['nets']
    }
    for pad in pads:
        mark = {'VCC': '+', 'GND': '-'}.get(pad['net'])
        if mark and pad['ref'] in headers and pad['x'] >= 4.25:
            pos = physical((pad['x'] - 2.75, pad['y']))
            lines.append(
                f'(gr_text "{mark}" (at {pos}) (layer "F.SilkS") '
                '(effects (font (size 1.1 1.1) (thickness 0.2))))'
            )
    for net, layer, a, b in tracks:
        lines.append(
            f'(segment (start {physical(a)}) (end {physical(b)}) (width {WIDTH}) '
            f'(layer "{layer}") (net {ids[net]}))'
        )
    return '\n'.join(lines + [')\n']), pads, tracks
