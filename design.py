"""Offline shortcuts and the input contract shared by Codex and the CLI."""

import re
import unicodedata
from collections import Counter
from uuid import NAMESPACE_URL, uuid5

FOOTPRINTS = {
    'r': 'Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P7.62mm_Horizontal',
    'c': 'Capacitor_THT:C_Disc_D5.0mm_W2.5mm_P5.00mm',
    'switch': 'Button_Switch_THT:SW_PUSH_1P1T_6x3.5mm_H4.3_APEM_MJTP1243',
    'led': 'LED_THT:LED_D3.0mm',
    'diode': 'Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal',
    'header': 'Connector_PinHeader_2.54mm:PinHeader_1x{n:02}_P2.54mm_Vertical',
    'dip': 'Package_DIP:DIP-{n}_W7.62mm',
}


def part(ref, kind, value, *nets):
    return dict(ref=ref, kind=kind, value=value, nets=list(nets))


def interpret(prompt):
    """Reject unconsumed clauses instead of pretending that a template satisfies them."""
    s = unicodedata.normalize('NFKC', prompt).lower()
    s = re.sub(r'[\s、,。!！;，]+', ' ', s).replace('毫米', 'mm').replace('伏', 'v')

    def take(pattern, default=None):
        nonlocal s
        matches = list(re.finditer(pattern, s))
        if not matches:
            return default
        if len(matches) > 1:
            raise ValueError('同一参数出现多次，请保留一个值')
        m = matches[0]
        s = s[: m.start()] + s[m.end() :]
        return m.groups()

    size = take(r'(\d+) *(?:mm)? *[x×*] *(\d+) *(?:mm)?')
    if re.search(
        r'(?:\d+|[一二两三四双]) *(?:个|路|只|颗) *(?:电源|输入|供电|直流|dc|\d+[.\d]* *v)', s
    ):
        raise ValueError('供电与指示灯数量有歧义，请明确输入与支路')
    # Strip command words before interpreting component counts.
    s = re.sub(
        r'一块|一张|帮我|请|制作|做个|做|生成|设计|画|一个板|板子|电路板|双层|两层|尺寸|大小|板框|pcb|板',
        '',
        s,
    )
    supply = take(
        r'(?:(?:供电|直流|电源|输入|dc) *:? *)?(\d+(?:\.\d+)?) *v *(?:供电|电源输入|输入|电源|直流|dc)?'
    )
    s = s.replace(' ', '')
    if supply and supply[0] not in ('3.3', '5', '5.0'):
        raise ValueError('快捷入口仅支持 3.3V 或 5V')
    j = part('J1', 'header', 'IN', 'VCC', 'GND')
    if re.search(r'指示灯|led|发光二极管', s) and supply:
        take(r'led指示灯|led灯|led|指示灯|发光二极管')
        n = take(r'(\d+|[一二两三四双])(?:个|路|颗|只)|双(?=红|$)')
        count = int(
            ((n[0] or '2') if n else '1').translate(str.maketrans('一二两三四双', '122342'))
        )
        if not 1 <= count <= 4:
            raise ValueError('快捷入口支持一到四路常亮指示灯')
        s = re.sub(r'红色|红|常亮', '', s)
        name = 'indicator'
        w, h = 40, max(22, count * 9 + 6)
        j['value'] = supply[0] + 'V'
        parts = [j]
        for i in range(1, count + 1):
            parts += [
                part(f'R{i}', 'r', '680' if supply[0] != '3.3' else '330', 'VCC', f'A{i}'),
                part(f'D{i}', 'led', 'RED', 'GND', f'A{i}'),
            ]
    elif s in ('上拉按键', '按键上拉', '按键', '上拉按钮', '按钮') and supply:
        s = ''
        name, w, h = 'button', 40, 26
        parts = [
            part('J1', 'header', supply[0] + 'V-IO', 'VCC', 'OUT', 'GND'),
            part('R1', 'r', '10k', 'VCC', 'OUT'),
            part('SW1', 'switch', 'NO', 'OUT', 'GND'),
        ]
    elif s in ('rc低通滤波器', 'rc低通', 'rc低通滤波', '低通rc'):
        if supply:
            raise ValueError('无源 RC 快捷入口不指定供电，请仅输入 RC 低通滤波板与尺寸')
        s = ''
        name, w, h = 'lowpass', 40, 26
        parts = [
            part('J1', 'header', 'IN', 'IN', 'GND'),
            part('R1', 'r', '1k', 'IN', 'OUT'),
            part('C1', 'c', '100nF', 'OUT', 'GND'),
            part('J2', 'header', 'OUT', 'OUT', 'GND'),
        ]
    elif s in ('分压', '分压器', '二分压', '等比分压', '1:1分压', '电阻分压') and supply:
        s = ''
        name, w, h = 'divider', 40, 26
        parts = [
            part('J1', 'header', supply[0] + 'V-IO', 'VCC', 'OUT', 'GND'),
            part('R1', 'r', '10k', 'VCC', 'OUT'),
            part('R2', 'r', '10k', 'OUT', 'GND'),
        ]
    else:
        raise ValueError(
            '无法完整解释。请明确功能与电压，例如「5V 两路红色 LED 指示灯板」，或在 Codex 中使用 pcb-agent/AGENTS.md。'
        )
    if s:
        raise ValueError(
            '尚未理解的条件「' + s + '」，已停止。可通过 Codex 生成自定义 design.json。'
        )
    if size:
        w, h = map(int, size)
    return dict(name=name, width=w, height=h, parts=parts)


def validate(src):
    if not isinstance(src, dict) or set(src) != {'name', 'width', 'height', 'parts'}:
        raise ValueError('设计需要且仅接受 name、width、height、parts')
    if not isinstance(src['name'], str) or not re.fullmatch(
        '[A-Za-z][A-Za-z0-9_-]{0,31}', src['name']
    ):
        raise ValueError('工程名应为英文开头的短文件名')
    if any(type(src[k]) is not int or not 16 <= src[k] <= 120 for k in ('width', 'height')):
        raise ValueError('板宽和板高需为 16 到 120 mm 整数')
    if not isinstance(src['parts'], list) or not 2 <= len(src['parts']) <= 16:
        raise ValueError('每张图允许 2 到 16 个元件')
    root = uuid5(NAMESPACE_URL, 'board-agent/' + src['name'])
    spec = dict(src, uuid=str(root), parts=[])
    refs = set()
    counts = Counter()
    for p in src['parts']:
        if not isinstance(p, dict) or set(p) != {'ref', 'kind', 'value', 'nets'}:
            raise ValueError('元件需要且仅接受 ref、kind、value、nets')
        ref, kind, value, nets = (p[k] for k in ('ref', 'kind', 'value', 'nets'))
        if not isinstance(ref, str) or not re.fullmatch(r'[A-Z]{1,3}[1-9]\d?', ref) or ref in refs:
            raise ValueError(f'重复或无效位号 {ref}')
        refs.add(ref)
        if not isinstance(value, str) or not re.fullmatch(
            r'[a-zA-Z0-9][a-zA-Z0-9_.+-]{0,11}', value
        ):
            raise ValueError(f'{ref} 的值应为 1 到 12 字符的英文或数字短名')
        if not isinstance(kind, str) or kind not in FOOTPRINTS or not isinstance(nets, list):
            raise ValueError(f'{ref} 元件类型或脚位列表无效')
        n = len(nets)
        allowed = {'header': range(2, 9), 'dip': (8, 14, 16)}.get(kind, (2,))
        if n not in allowed or any(
            not isinstance(t, str) or not re.fullmatch('[A-Z][A-Z0-9_]{0,9}', t) for t in nets
        ):
            raise ValueError(f'{ref} 的脚数或网络名无效')
        if kind not in ('header', 'dip') and nets[0] == nets[1]:
            raise ValueError(f'{ref} 两脚被短接')
        counts.update(nets)
        spec['parts'].append(
            dict(p, footprint=FOOTPRINTS[kind].format(n=n), uuid=str(uuid5(root, ref)))
        )
    for net, num in counts.items():
        if num < 2:
            raise ValueError(f'网络 {net} 仅有一个引脚，请确认接线')
    return spec
