"""Portable fixed-scope four-layer connectivity pilot, KiCad 9 file format."""
import json
import os
import platform
import sys
from pathlib import Path
from uuid import UUID, uuid5

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE if (HERE/'board.py').exists() else HERE.parent))
import board
import design
import project

REQUEST = dict(name='winpilot', supply_v=5, width_mm=50, height_mm=32, layers=4,
               led_count=2, resistor_ohm=680, switch='NO', npth_mm=3.2)
# Relative to the upper left corner, in mm.
LOC = {'J1': (9, 12), 'SW1': (7, 22), 'R1': (19, 10), 'D1': (36, 10),
       'R2': (19, 22), 'D2': (36, 22), 'H1': (5, 5), 'H2': (45, 27)}
PLANES = {'In1.Cu': 'GND', 'In2.Cu': 'VCC'}
HOLE = 'MountingHole:MountingHole_3.2mm_M3'
xy = board.physical


def part_list():
    p = design.part
    return [p('J1', 'header', '5V', 'VCC', 'GND'),
            p('R1', 'r', '680', 'VCC', 'A1'),
            p('D1', 'led', 'RED', 'GND', 'A1'),
            p('SW1', 'switch', 'NO', 'VCC', 'SW_OUT'),
            p('R2', 'r', '680', 'SW_OUT', 'A2'),
            p('D2', 'led', 'RED', 'GND', 'A2')]


def hole(ref):
    path = board.library_root()/'MountingHole.pretty'/'MountingHole_3.2mm_M3.kicad_mod'
    fp = board.parse(path.read_text(encoding='utf-8'))
    fp[1] = f'"{HOLE}"'
    fp = [x for x in fp if not isinstance(x, list) or x[0] not in ('generator', 'version')]
    board.field(fp, 'attr').append('board_only')
    board.field(fp, 'property')[2] = f'"{ref}"'
    return fp


def region(layer, net, index, pads):
    # KiCad 9 stores a cached, fractured contour for an editable zone. For
    # this layout merge rectangles <0.2 mm apart to avoid thin copper slivers.
    # A retraced vertical cut joins each void to its nearest horizontal edge.
    outline = [(1, 1), (49, 1), (49, 31), (1, 31)]
    voids = [(p['x'], p['y'], p['r'] + 0.35) for p in pads if p['net'] != net]
    voids += [(*LOC[h], 2.2) for h in ('H1', 'H2')]
    ring = []
    for side, edge in [(1, 1), (-1, 31)]:
        ring.append((1 if side == 1 else 49, edge))
        half = []
        for x,y,r in sorted(v for v in voids if (16-v[1])*side > 0):
            if half and x-r-half[-1][1] < 0.20:
                left,right,prev_y,prev_r = half.pop()
                if (prev_y,prev_r) != (y,r):
                    raise ValueError('Clearance cuts require a different placement')
                half.append((left,x+r,y,r))
            else:
                half.append((x-r,x+r,y,r))
        for left,right,y,r in half[::side]:
            x = (left+right)/2
            if side < 0:
                left,right = right,left
            a,b = y-side*r, y+side*r
            ring.extend([(x,edge),(x,a),(left,a),(left,b),(right,b),
                         (right,a),(x,a),(x,edge)])
        ring.append((49 if side == 1 else 1, edge))
    def pts(points):
        return ' '.join('(xy '+xy(p)+')' for p in points)
    return (f'(zone (net {index}) (net_name "{net}") (layer "{layer}") '
            '(hatch edge 0.5) (connect_pads yes (clearance 0.30)) (min_thickness 0.20) (filled_areas_thickness no) '
            '(fill yes (thermal_gap 0.3) (thermal_bridge_width 0.4)) '
            f'(polygon (pts {pts(outline)})) (filled_polygon (layer "{layer}") (pts {pts(ring)})))')


def draw(spec):
    ids = {n:i for i,n in enumerate(dict.fromkeys(n for p in spec['parts'] for n in p['nets']),1)}
    layers = board.LAYERS.replace('(2 "B.Cu"', '(4 "In1.Cu" power) (6 "In2.Cu" power) (2 "B.Cu"')
    lines = ['(kicad_pcb (version 20241229) (generator "BoardAgent")',
             '(general (thickness 1.6)) (paper "A4")', layers,
             '(setup (pad_to_mask_clearance 0))', '(net 0 "")',
             *(f'(net {i} "{n}")' for n,i in ids.items()),
             '(gr_rect (start 80 60) (end 130 92) (stroke (width 0.05) (type default)) '
             '(fill no) (layer "Edge.Cuts"))']
    pads = []
    for part in spec['parts']:
        ref = part['ref']
        fp, pins = board.footprint(part, ids)
        x,y = LOC[ref]
        fp.insert(3, ['at',xy((x,y))])
        fp.insert(3, ['uuid', f'"{uuid5(UUID(part["uuid"]), "fp")}"'])
        fp.append(['path', '"/'+part['uuid']+'"'])
        fp.append(['sheetfile', '"winpilot.kicad_sch"'])
        lines.append(board.sexpr(fp))
        for pin,dx,dy,r,net in pins:
            pads.append(dict(ref=ref, pin=pin, x=x+dx, y=y+dy, r=r, net=net))
    for ref in ('H1','H2'):
        fp = hole(ref)
        fp.insert(3, ['at',xy(LOC[ref])])
        lines.append(board.sexpr(fp))
    for layer,net in PLANES.items():
        lines.append(region(layer,net,ids[net],pads))
    paths = {'SW_OUT': ('B.Cu', [(13.5,22),(19,22)])}
    for i,y in enumerate((10,22),1):
        paths[f'A{i}'] = ('F.Cu', [(26.62,y),(30,y),(32,y+2),(36.54,y+2),(38.54,y)])
    for net,(layer,path) in paths.items():
        for start,end in zip(path,path[1:]):
            lines.append(f'(segment (start {xy(start)}) (end {xy(end)}) (width 0.3) '
                         f'(layer "{layer}") (net {ids[net]}))')
    for text,x,y,size in [('5V +',13.5,12,1),('GND',13.5,14.54,1),('WINPILOT   /   4L',25,3.8,1.5),
                          ('POWER',43,10,1),('KEY',42,22,1),('PRESS',10,26,1),
                          ('5 V   /   REV A   /   DRAFT',26,28.5,0.9)]:
        lines.append(f'(gr_text "{text}" (at {xy((x,y))}) (layer "F.SilkS") '
                     f'(effects (font (size {size} {size}) (thickness 0.16))))')
    return '\n'.join(lines+[')\n']),dict(origin_mm=board.ORIGIN, positions_mm=LOC,
        holes_mm=[[5,5,3.2],[45,27,3.2]], planes=PLANES, pads=pads, paths_mm=paths,
        system=platform.system(), python=platform.python_version())


def main(src, out):
    request = json.loads(src.read_text(encoding='utf-8-sig'))
    if request != REQUEST:
        raise ValueError('Request outside the four-layer pilot specification')
    if (HERE/'footprints').is_dir():
        os.environ['PCB_AGENT_KICAD_ROOT'] = str(HERE/'footprints')
        os.environ['KICAD9_FOOTPRINT_DIR'] = str(HERE/'footprints')
    raw = dict(name=request['name'], width=request['width_mm'],
               height=request['height_mm'], parts=part_list())
    spec = design.validate(raw)
    pcb, geometry = draw(spec)
    out.mkdir()
    project.write_project(out,spec,raw,pcb)
    table = out/'fp-lib-table'
    data = table.read_text().rstrip()
    table.write_text(data[:-1]+' (lib (name "MountingHole")(type "KiCad")'
                     '(uri "${KICAD9_FOOTPRINT_DIR}/MountingHole.pretty")(options "")(descr ""))\n)\n')
    project.dump(out/'geometry.json', geometry)
    print('winpilot / '+platform.system()+' / '+platform.python_version())


if __name__ == '__main__':
    main(*map(Path,sys.argv[1:]))
