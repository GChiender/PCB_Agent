"""Generate an isolated KiCad project and validate it with the native tools."""

import csv
import json
import os
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import board
import schematic

CLI = Path(__file__).resolve().parent / 'tools/kicad-cli'


def dump(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + '\n')


def run(directory, *args):
    try:
        p = subprocess.run([CLI, *args], cwd=directory, timeout=90, text=True, capture_output=True)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f'KiCad 操作超时 {args}') from exc
    with (directory / 'kicad.log').open('a') as f:
        print('kicad-cli', *args, file=f)
        print(p.stdout, p.stderr, 'exit', p.returncode, file=f)
    if p.returncode:
        raise RuntimeError(f'KiCad 返回 {p.returncode} · {p.stderr.strip() or p.stdout.strip()}')
    return p.stdout.strip()


def write_project(out, spec, raw, pcb):
    name = spec['name']
    dump(out / 'design.json', raw)
    dump(
        out / (name + '.kicad_pro'),
        {
            'meta': {'filename': name + '.kicad_pro', 'version': 1},
            'board': {
                'design_settings': {
                    'rules': {
                        'min_clearance': 0.2,
                        'min_track_width': 0.2,
                        'min_copper_edge_clearance': 0.5,
                    }
                }
            },
            'net_settings': {
                'classes': [{'name': 'Default', 'clearance': 0.2, 'track_width': board.WIDTH}]
            },
            'sheets': [[spec['uuid'], 'Root']],
        },
    )
    (out / (name + '.kicad_pcb')).write_text(pcb)
    (out / (name + '.kicad_sch')).write_text(schematic.render(spec))
    (out / 'BoardAgent.kicad_sym').write_text(schematic.library(spec))
    (out / 'sym-lib-table').write_text(
        '(sym_lib_table (version 7)\n'
        ' (lib (name "BoardAgent")(type "KiCad")(uri "${KIPRJMOD}/BoardAgent.kicad_sym")(options "")(descr "")))\n'
    )
    libs = sorted({p['footprint'].split(':')[0] for p in spec['parts']})
    table = ['(fp_lib_table (version 7)']
    for lib in libs:
        table.append(
            f' (lib (name "{lib}")(type "KiCad")(uri "${{KICAD9_FOOTPRINT_DIR}}/{lib}.pretty")(options "")(descr ""))'
        )
    (out / 'fp-lib-table').write_text('\n'.join(table + [')\n']))
    with (out / 'bom.csv').open('w', newline='', encoding='utf-8-sig') as f:
        writer = csv.writer(f)
        writer.writerow(['位号', '类别', '参数', '封装', '网络（按引脚序号）'])
        for p in spec['parts']:
            writer.writerow([p['ref'], p['kind'], p['value'], p['footprint'], ', '.join(p['nets'])])


def check(out, spec):
    sch, pcb = (spec['name'] + suffix for suffix in ('.kicad_sch', '.kicad_pcb'))
    version = run(out, 'version')
    run(out, 'sch', 'erc', '--format', 'json', '-o', 'erc.json', sch)
    run(
        out,
        'pcb',
        'drc',
        '--schematic-parity',
        '--all-track-errors',
        '--format',
        'json',
        '-o',
        'drc.json',
        pcb,
    )
    run(out, 'sch', 'export', 'netlist', '--format', 'kicadxml', '-o', 'netlist.xml', sch)
    erc, drc = [json.loads((out / name).read_text()) for name in ('erc.json', 'drc.json')]
    nodes = sorted(
        (node.get('ref'), int(node.get('pin')), net.get('name'))
        for net in ET.parse(out / 'netlist.xml').findall('./nets/net')
        for node in net.findall('node')
    )
    expected = sorted((p['ref'], i, n) for p in spec['parts'] for i, n in enumerate(p['nets'], 1))
    violations = [v for sheet in erc['sheets'] for v in sheet['violations']]
    issues = violations + drc['violations'] + drc['unconnected_items'] + drc['schematic_parity']
    result = dict(
        kicad=version,
        pins_checked=len(nodes),
        pins_match=nodes == expected,
        erc=len(violations),
        drc=len(drc['violations']),
        parity=len(drc['schematic_parity']),
        unconnected=len(drc['unconnected_items']),
        errors=sum(v['severity'] == 'error' for v in issues),
        warnings=sum(v['severity'] == 'warning' for v in issues),
    )
    dump(out / 'check.json', result)
    if nodes != expected:
        raise ValueError('导出网表与输入不一致，检查 netlist.xml 和 design.json')
    if result['errors'] or result['unconnected'] or result['parity']:
        raise ValueError('未通过连通性或规则检查，检查 erc.json 和 drc.json')
    return result


def export(out, spec):
    name = spec['name']
    run(out, 'sch', 'export', 'svg', '-o', '.', name + '.kicad_sch')
    (out / (name + '.svg')).rename(out / 'schematic.svg')
    run(out, 'sch', 'export', 'svg', '-e', '-n', '-o', '.', name + '.kicad_sch')
    (out / (name + '.svg')).rename(out / 'circuit.svg')
    run(
        out,
        'pcb',
        'export',
        'svg',
        '--mode-single',
        '--page-size-mode',
        '2',
        '--exclude-drawing-sheet',
        '--layers',
        'F.Cu,B.Cu,F.Silkscreen,Edge.Cuts',
        '-o',
        'board.svg',
        name + '.kicad_pcb',
    )


def generate(spec, raw, dest, prompt=None, render=False):
    if dest.is_symlink():
        raise ValueError('输出不能是符号链接')
    dest = dest.resolve()
    if dest.exists():
        raise ValueError(f'已有目录或文件，未覆盖 {dest}')
    pcb, pads, tracks = board.render(spec)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(dir=dest.parent, prefix='.pcb-work-'))
    try:
        write_project(tmp, spec, raw, pcb)
        if prompt:
            (tmp / 'request.txt').write_text(prompt + '\n')
        result = check(tmp, spec)
        export(tmp, spec)
        if render:
            run(
                tmp,
                'pcb',
                'render',
                '--width',
                '1280',
                '--height',
                '880',
                '--quality',
                'high',
                '--rotate',
                '325,0,15',
                '--zoom',
                '0.90',
                '-o',
                'preview.png',
                spec['name'] + '.kicad_pcb',
            )
        from preview import page

        circuit = (tmp / 'circuit.svg').read_text()
        (tmp / 'index.html').write_text(page(spec, result, pads, tracks, render, prompt, circuit))
        if dest.exists():
            raise ValueError('目标目录在生成期间已被占用')
        os.rename(tmp, dest)
    except Exception as exc:
        raise RuntimeError(f'{exc}。诊断文件保留在 {tmp}') from exc
    print(dest / 'index.html')
    print(json.dumps(result, ensure_ascii=False))
