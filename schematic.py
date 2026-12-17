"""Self-contained KiCad schematic and a matching, editable project symbol library."""

import json
from collections import Counter
from uuid import UUID, uuid5


def _q(text):
    return json.dumps(text, ensure_ascii=False)


def _mm(grid):
    # Both the symbol and its wires use integer units of KiCad's 50 mil grid.
    return round(grid * 1.27, 3)


def _id(part, key):
    return f'(uuid "{uuid5(UUID(part["uuid"]), key)}")'


_PREFIX = {"r": "R", "c": "C", "diode": "D", "led": "D", "switch": "SW", "dip": "U", "header": "J"}


def _name(part):
    return f'{part["kind"].upper()}_{len(part["nets"])}'


def _pins(part):
    """Yield pin number and local (x, y) in Cartesian grid units, then length."""
    count = len(part["nets"])
    if part["kind"] == "header":
        for i in range(count):
            yield i + 1, 5, 2 * (count - 1) - 4 * i, 3
    elif part["kind"] == "dip":
        for i in range(count // 2):
            y = count - 2 - 4 * i
            yield i + 1, -9, y, 4
            yield count - i, 9, y, 4
    else:
        # D1.1 is K on the right, D1.2 is A on the left.
        first = 2 if part["kind"] in ("led", "diode") else 1
        length = {"r": 3, "c": 4.5}.get(part["kind"], 3.5)
        yield first, -5, 0, length
        yield 3 - first, 5, 0, length


def _body(part):
    stroke = '(stroke (width 0.254) (type default)) (fill (type none))'

    def line(*points):
        vertices = " ".join(f'(xy {_mm(x)} {_mm(y)})' for x, y in points)
        return f'(polyline (pts {vertices}) {stroke})'

    def rect(w, h):
        return f'(rectangle (start {-_mm(w)} {_mm(h)}) (end {_mm(w)} {-_mm(h)}) {stroke})'

    def circle(x, y, r):
        return f'(circle (center {_mm(x)} {_mm(y)}) (radius {_mm(r)}) {stroke})'

    kind = part["kind"]
    n = len(part["nets"])
    if kind == "r":
        return rect(2, 0.85)
    if kind == "c":
        return " ".join(line((x, 1.5), (x, -1.5)) for x in (-0.5, 0.5))
    if kind == "switch":
        return " ".join([
            circle(-1.25, 0, 0.25),
            circle(1.25, 0, 0.25),
            line((-1.25, 0.25), (1.25, 1.55)),
        ])
    if kind == "header":
        return (
            rect(2, n * 2)
            + " "
            + " ".join(
                circle(0, y, 0.6) + " " + line((0.6, y), (2, y)) for _, _, y, _ in _pins(part)
            )
        )
    if kind == "dip":
        return rect(5, n) + " " + circle(-3.5, n - 1.5, 0.45)
    diode = [line((-1.5, 1.5), (1.5, 0), (-1.5, -1.5), (-1.5, 1.5)), line((1.5, 1.5), (1.5, -1.5))]
    if kind == "led":
        for i in (0, 1.35):
            diode += [
                line((i - 1.1, 2.1), (i + 0.25, 3.45)),
                line((i - 0.45, 3.45), (i + 0.25, 3.45), (i + 0.25, 2.75)),
            ]
    return " ".join(diode)


def _height(part):
    return max(y for _, _, y, _ in _pins(part)) + 2


def _property(key, value, x, y, hidden=False):
    hide = " (hide yes)" if hidden else ""
    return (
        f'(property "{key}" {_q(value)} (at {_mm(x)} {_mm(y)} 0) '
        f'(effects (font (size 1.27 1.27)){hide}))'
    )


def _definition(part, prefix):
    kind, name = part["kind"], _name(part)
    height = _height(part)
    numbers = "" if kind in ("header", "dip") else "(pin_numbers (hide yes))"
    items = [
        f'(symbol "{prefix}{name}" {numbers} (pin_names (offset 0) (hide yes))',
        '(in_bom yes) (on_board yes)',
        _property("Reference", _PREFIX[kind], 0, height + 3),
        _property("Value", name, 0, -height - 2),
        _property("Footprint", "", 0, 0, True),
        _property("Datasheet", "", 0, 0, True),
        f'(symbol "{name}_0_1" {_body(part)})',
        f'(symbol "{name}_1_1"',
    ]
    for number, x, y, length in _pins(part):
        angle = 180 if x > 0 else 0
        items.append(
            f'(pin passive line (at {_mm(x)} {_mm(y)} {angle}) '
            f'(length {_mm(length)}) (name "~" (effects (font (size 1 1)))) '
            f'(number "{number}" (effects (font (size 1 1)))))'
        )
    return "\n    ".join(items) + "))"


def _definitions(spec, prefix):
    unique = {_name(p): p for p in spec["parts"]}
    return "\n  ".join(_definition(p, prefix) for p in unique.values())


def library(spec: dict) -> str:
    return (
        '(kicad_symbol_lib (version 20231120) (generator "BoardAgent")\n  '
        + _definitions(spec, "")
        + "\n)\n"
    )


def _chains(parts, limit):
    """Place point-to-point series stages in order regardless of input order."""
    counts = Counter(net for p in parts if p["kind"] not in ("dip", "header") for net in p["nets"])
    stages = {}
    for p in parts:
        if p["kind"] in ("dip", "header"):
            continue
        lhs, rhs = [p["nets"][i - 1] for i, *_ in _pins(p)]
        stages[p["ref"]] = (p, lhs, rhs)
    links = {
        left: ref
        for ref, (_, left, _) in stages.items()
        if counts[left] == 2 and left.upper() not in ("VCC", "GND", "VDD", "VSS")
    }
    downstream = {links.get(right) for _, _, right in stages.values()}
    for ref in sorted(stages, key=lambda r: r in downstream):
        row = []
        while ref in stages:
            part, _, right = stages.pop(ref)
            row.append(part)
            ref = links.get(right)
            if len(row) == limit:
                yield row
                row = []
        if row:
            yield row


_PITCH = 36  # Grid units between adjacent series components.
_TAP = 14  # Offset of the labelled branch from the first symbol's centre.


def _layout(spec):
    parts = spec["parts"]
    # Values are at most 12 chars and net names at most 10. Leave room on
    # both sides for the boxed labels and in the middle for branch labels.
    blocks = [p for p in parts if p["kind"] in ("header", "dip")]
    columns = [blocks[i : i + 4] for i in range(0, len(blocks), 4)]
    widths = [56 if any(p["kind"] == "dip" for p in col) else 34 for col in columns]
    heights = [sum(2 * _height(p) + 12 for p in col) for col in columns]
    rows = list(_chains(parts, 3))
    right = _PITCH * max(map(len, rows), default=0) + (12 if rows else 0)
    height = max([18 * len(rows), *heights])
    for paper, w, h in (
        ("A5", 165, 116),
        ("A4", 233, 165),
        ("A3", 330, 233),
        ("A2", 467, 330),
        ("A1", 662, 467),
        ("A0", 936, 662),
    ):
        if sum(widths) + right <= w - 20 and height <= h - 60:
            break
    else:
        raise ValueError("原理图超出单页容量，请拆分电路")
    x0 = (w - sum(widths) - right) // 2
    y_mid = (h - 30) // 2
    positions = []
    for col, width, height in zip(columns, widths, heights):
        y = y_mid - height // 2
        for p in col:
            x = x0 + (width // 2 if p["kind"] == "dip" else 8)
            size = 2 * _height(p) + 12
            positions.append((p, x, y + size // 2, False, False))
            y += size
        x0 += width
    for i, row in enumerate(rows):
        for j, p in enumerate(row):
            x = x0 + 24 + _PITCH * j
            y = y_mid + 18 * i - 9 * (len(rows) - 1)
            positions.append((p, x, y, j > 0, j < len(row) - 1))
    return paper, positions


def _instance(spec, part, x, y):
    root = spec["uuid"]
    ref = _q(part["ref"])
    name = _name(part)
    height = _height(part)
    items = [
        f'(symbol (lib_id "BoardAgent:{name}") (at {_mm(x)} {_mm(y)} 0) '
        f'(unit 1) (in_bom yes) (on_board yes) (dnp no) (uuid "{part["uuid"]}")',
        _property("Reference", part["ref"], x, y - height - 3),
        _property("Value", part["value"], x, y + height + 2),
        _property("Footprint", part["footprint"], x, y, True),
        _property("Datasheet", "", x, y, True),
    ]
    for number, *_ in _pins(part):
        items.append(f'(pin "{number}" {_id(part, f"pin-{number}")})')
    items.append(
        f'(instances (project {_q(spec["name"])} (path "/{root}" (reference {ref}) (unit 1)))))'
    )
    return "\n    ".join(items)


def _connections(part, x, y, joined_left, joined_right):
    for number, dx, dy, _ in _pins(part):
        net = _q(part["nets"][number - 1])
        angle, justify, step = (0, "left", 3) if dx > 0 else (180, "right", -3)
        start, end, yy = _mm(x + dx), _mm(x + dx + step), _mm(y - dy)
        if dx < 0 and joined_left:
            end = _mm(x - _PITCH + _TAP)
        if dx > 0 and joined_right:
            end = _mm(x + _TAP)
        yield (
            f'(wire (pts (xy {start} {yy}) (xy {end} {yy})) '
            f'(stroke (width 0) (type default)) {_id(part, f"wire-{number}")})'
        )
        if dx < 0 and joined_left:
            continue
        if dx > 0 and joined_right:
            yield (
                f'(junction (at {end} {yy}) (diameter 0) (color 0 0 0 0) {_id(part, "junction")})'
            )
            yield (
                f'(wire (pts (xy {end} {yy}) (xy {end} {_mm(y - 4)})) '
                f'(stroke (width 0) (type default)) {_id(part, "stub")})'
            )
            yy = _mm(y - 4)
        yield (
            f'(global_label {net} (shape passive) (at {end} {yy} {angle}) '
            f'(effects (font (size 1.1 1.1)) (justify {justify})) '
            f'{_id(part, f"label-{number}")})'
        )


def render(spec: dict) -> str:
    paper, positions = _layout(spec)
    items = [
        '(kicad_sch (version 20231120) (generator "BoardAgent")',
        f'(uuid "{spec["uuid"]}") (paper "{paper}")',
        f'(title_block (title {_q(spec["name"])}) (company "BoardAgent") '
        '(comment 1 "DRAFT  /  Verify component pinouts and ratings before fabrication."))',
        '(lib_symbols\n  ' + _definitions(spec, "BoardAgent:") + ")",
    ]
    for part, x, y, left, right in positions:
        items.extend(_connections(part, x, y, left, right))
        items.append(_instance(spec, part, x, y))
    items.append('(sheet_instances (path "/" (page "1")))\n)\n')
    return "\n  ".join(items)
