"""Portable interactive inspection of native KiCad exports, no external scripts."""

from html import escape
from pathlib import Path
from string import Template

LABELS = {
    'r': '电阻',
    'c': '电容',
    'header': '排针',
    'led': 'LED',
    'switch': '按键',
    'diode': '二极管',
    'dip': 'DIP',
}


def overlay(spec, pads, tracks):
    w, h = spec['width'], spec['height']
    result = [
        f'<svg viewBox="0 0 {w} {h}" aria-label="按网络高亮的走线图">',
        f'<image href="board.svg" width="{w}" height="{h}" preserveAspectRatio="none" opacity=".20"/>',
    ]
    for net, layer, (x1, y1), (x2, y2) in tracks:
        color = '#a33123' if layer == 'F.Cu' else '#1c64b6'
        result.append(
            f'<line data-net="{net}" stroke="{color}" stroke-width=".30" stroke-linecap="round" '
            f'x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}"/>'
        )
    refs = {}
    for p in pads:
        ref, net, x, y, r = (p[k] for k in ('ref', 'net', 'x', 'y', 'r'))
        refs.setdefault(ref, []).append((x, y))
        label = f'{ref}.{p["pin"]} · {net}'
        result.append(
            f'<g data-net="{net}"><title>{label}</title><circle cx="{x}" cy="{y}" r="{r * 0.93}" fill="#283433"/>'
            f'<text x="{x}" y="{y + 0.25}" text-anchor="middle" font-size=".78" fill="white">{p["pin"]}</text></g>'
        )
    for ref, points in refs.items():
        x = sum(p[0] for p in points) / len(points)
        y = min(p[1] for p in points) - 1.65
        result.append(
            f'<text x="{x}" y="{y}" text-anchor="middle" font-size="1.05" font-weight="bold">{ref}</text>'
        )
    return ''.join(result) + '</svg>'


def page(spec, result, pads, tracks, render, prompt, circuit):
    rows = []
    for p in spec['parts']:
        pins = ' '.join(
            f'<button class="pin" data-pick="{n}" title="{p["ref"]} 的 {i} 脚">{i} {n}</button>'
            for i, n in enumerate(p['nets'], 1)
        )
        val = p['value'] + (' Ω' if p['kind'] == 'r' and p['value'][-1].isdigit() else '')
        rows.append(
            f'<tr><th>{p["ref"]}</th><td title="{p["footprint"]}">{LABELS[p["kind"]]} · {val}</td><td>{pins}</td></tr>'
        )
    template = Template(Path(__file__).with_name('preview.html').read_text())
    return template.substitute(
        name=spec['name'],
        w=spec['width'],
        h=spec['height'],
        prompt=escape(prompt or '自定义连接表 · ' + spec['name']),
        rows=''.join(rows),
        count=len(rows),
        overlay=overlay(spec, pads, tracks),
        first='model' if render else 'copper',
        render='<button data-tab="model">3D 外观</button>' if render else '',
        image='<a id="model" class="pane" href="preview.png"><img src="preview.png" alt="KiCad 装配预览"></a>'
        if render
        else '',
        circuit=circuit[circuit.index('<svg') :],
        **result,
    )
