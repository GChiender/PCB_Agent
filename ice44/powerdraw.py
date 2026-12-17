"""A readable KiCad projection of the SMB core power paths. Connectivity only."""

from collections import Counter
from pathlib import Path
import argparse
import json
import subprocess
import xml.etree.ElementTree as ET

from . import core, ledger, reference as ref
from .clocks import pad, passive
from .compare import save
from .geometry import require
from .sheets import HEAD, STROKE, at, mm, note, prop, run, uid

PAGES = tuple(f"Power{i:02}" for i in range(1, 5))


def stage():
    # All co-connected pins get individual, visible pin numbers and wire stubs.
    # Here dy is positive downward as on the printed schematic, not in symbol space.
    return [(-24, -12, 28, "PWM")] + [
        (x, y + 2 * i, num, role)
        for x, y, nums, role in [
            (-24, -10, [2, 3, 4, 23, 24, 25], "VIN"),
            (24, -12, range(10, 18), "SW"),
            (-24, 4, [6, 7, 8, 9, 18], "SG"),
            (24, 4, [19, 20, 21, 22, 33], "SG"),
        ]
        for i, num in enumerate(nums)
    ]


def verify(xml, wanted):
    nets = {}
    for row in ET.fromstring(xml).findall("./nets/net"):
        path = row.get("name", "").split("/")
        require(len(path) == 1 or (len(path) == 3 and not path[0] and path[1] in PAGES), "unknown sheet")
        key = path[-1]
        require(key and key not in nets, "renamed or duplicate circuit")
        nets[key] = Counter(r.get("ref", "") + "." + r.get("pin", "") for r in row.findall("node"))
    require(nets == {k: Counter(v) for k, v in wanted.items()}, "different KiCad netlist")
    return sum(len(v) for v in nets.values())


def fields(name, value, x, y, above, below=None):
    return " ".join(
        (
            prop("Reference", name, x, y - above),
            prop("Value", value, x, y + (above if below is None else below)),
            prop("Footprint", "", x, y, True),
            prop("Datasheet", "", x, y, True),
        )
    )


def chip(name, width, height, locations):
    parts = [
        f'(symbol "{name}" (pin_names (offset 1.27)) (in_bom no) (on_board no)',
        fields("U", name, 0, 0, height + 2),
        f'(symbol "{name}_0_1" (rectangle (start {mm(-width)} {mm(height)}) (end {mm(width)} {mm(-height)}) {STROKE} (fill (type background))))',
        f'(symbol "{name}_1_1"',
    ]
    for x, y, num, legend in locations:
        parts.append(pad("passive", at(x, -y, 0 if x < 0 else 180), str(num), legend, abs(x) - width))
    return "\n".join(parts) + "))"


def symbols(legs):
    outlets = [(26, 8 * i - 60, int(r.source), "PWM" + str(r.number)) for i, r in enumerate(legs[::2])]
    return dict(
        CONTROL=chip("CONTROL", 19, 64, outlets),
        DRIVER=chip("DRIVER", 17, 14, stage()),
        L4=chip("L4", 14, 9, [(-22, -5, 1, "1"), (22, -5, 4, "4"), (-22, 5, 2, "2"), (22, 5, 3, "3")]),
        L2=chip("L2", 7, 4, [(-12, 0, 1, "~"), (12, 0, 2, "~")]),
        C=passive(False),
        R=passive(True),
    )


def device(kind, name, value, x, y, pins, page="", dnp=False):
    above = dict(CONTROL=66, DRIVER=15.5, L4=11, L2=5.8, C=2.8, R=2.6)[kind]
    tag = "core/device/" + name
    path = "/" + uid("core") + ("/" + uid("core/" + page) if page else "")
    pieces = [
        f'(symbol (lib_id "Core:{kind}") {at(x, y)} (unit 1) (in_bom no) (on_board no) (dnp {"yes" if dnp else "no"}) (uuid "{uid(tag)}")',
        fields(name, value, x, y, above),
    ]
    pieces.extend(f'(pin "{pin}" (uuid "{uid(tag + "/" + str(pin))}"))' for pin in pins)
    pieces.append(f'(instances (project "Core" (path "{path}" (reference "{name}") (unit 1)))))')
    return "\n".join(pieces)


def wire(tag, x, y, r, t):
    return f'(wire (pts (xy {mm(x)} {mm(y)}) (xy {mm(r)} {mm(t)})) {STROKE} (uuid "{uid(f"{tag}/w/{x}/{y}/{r}/{t}")}"))'


def junction(tag, x, y):
    return f'(junction {at(x, y).replace(" 0)", ")")} (diameter 0) (color 0 0 0 0) (uuid "{uid(f"{tag}/j/{x}/{y}")}"))'


def label(tag, net, x, y, local=False, left=False):
    orientation = "left bottom" if local else ("right" if left else "left")
    command = f'label "{net}"' if local else f'global_label "{net}" (shape passive)'
    return f'({command} {at(x, y, 180 if left else 0)} (effects (font (size 1.23 1.23)) (justify {orientation})) (uuid "{uid(tag + "/label/" + net)}"))'


def bus(tag, edge, x, ys, tap, remote, net, loc=None, split=None):
    parts = [wire(tag, edge, h, x, h) for h in ys]
    parts.extend(wire(tag, x, a, x, b) for a, b in zip(ys, ys[1:]))
    parts.extend(junction(tag, x, h) for h in ys[1:-1])
    if split:
        parts.extend(
            [
                wire(tag, x, tap, split, tap),
                wire(tag, split, tap, remote, tap),
                junction(tag, split, tap),
            ]
        )
    else:
        parts.append(wire(tag, x, tap, remote, tap))
    parts.append(
        label(tag, net, remote if loc is None else loc, tap, loc is not None, left=remote < edge)
    )
    return parts


def arm(b, page, y):
    t = "core/" + b.key
    parts = [
        note(t + "/k", 15, y - 8, b.key, 3.5),
        note(t + "/source", 15, y - 1, "p." + str(79 + b.number), 1.6),
        note(t + "/bank", 15, y + 6, "BANK " + str(b.bank), 1.4),
        device("R", b.resistor, "0R", 93, y - 12, [1, 2], page),
        label(t, b.pwm, 73, y - 12, left=True),
        wire(t, 73, y - 12, 88, y - 12),
        wire(t, 98, y - 12, 160, y - 12),
        label(t, b.leg, 106, y - 12, True),
        device("DRIVER", b.stage, "POWER STAGE", 184, y, [n for _, _, n, _ in stage()], page),
        device("L4", b.choke, "4-TERMINAL", 364, y - 1, [1, 2, 3, 4], page),
        wire(t, 386, y - 6, 403, y - 6),
        label(t, core.RAIL, 403, y - 6),
        wire(t, 386, y + 4, 403, y + 4),
        label(t, b.output_link, 403, y + 4),
        wire(t, 334, y + 4, 342, y + 4),
        label(t, b.input_link, 334, y + 4, left=True),
        wire(t, 225, y - 6, 225, y + 9),
        wire(t, 225, y + 9, 233, y + 9),
        device("C", b.snubber_c, "DNP", 238, y + 9, [1, 2], page, True),
        wire(t, 243, y + 9, 286, y + 9),
        label(t, b.phase + "_SNB", 246, y + 9, True),
        device("R", b.snubber_r, "DNP", 291, y + 9, [1, 2], page, True),
        wire(t, 296, y + 9, 302, y + 9),
        label(t + "/sg2", "SG", 302, y + 9),
    ]
    parts += bus(t + "/vin", 160, 154, list(range(y - 10, y + 1, 2)), y - 6, 98, b.feed)
    parts += bus(
        t + "/sw", 208, 214, list(range(y - 12, y + 3, 2)), y - 6, 342, b.phase + "_SW", 246, 225
    )
    parts += bus(t + "/left", 160, 154, list(range(y + 4, y + 13, 2)), y + 8, 134, "SG")
    parts += bus(t + "/right", 208, 214, list(range(y + 4, y + 13, 2)), y + 8, 218, "SG")
    return "\n".join(parts)


def header(key, title, library, types, root=False):
    return [
        HEAD,
        f'(uuid "{uid(key)}") (paper "{"A3" if root else "A2"}")',
        f'(title_block (title "{title}") (rev "R12") (company "S44    STUDY ONLY") (comment 1 "Partial circuit. Not for manufacture."))',
        "(lib_symbols "
        + "\n".join(library[k].replace(f'(symbol "{k}"', f'(symbol "Core:{k}"', 1) for k in types)
        + ")",
    ]


def overview(legs, library):
    rows = legs[::2]
    parts = header("core", "Core rail and PWM control", library, ["CONTROL", "L2"], True)
    parts += [
        note("core/title", 15, 16, "S44    /    Core supply connectivity", 3.6),
        note("core/stat", 175, 16, "16 PWM OUT     /     32 LEGS     /     150 NETS", 2.46),
        note("core/c1", 15, 30, "Controller outputs    /    SMB p.79", 1.85),
        device("CONTROL", core.CTRL, "PWM OUTPUTS", 46, 105, [r.source for r in rows]),
        note("core/c2", 150, 30, "Input distribution     /     SMB p.80", 1.85),
        note("core/c3", 150, 85, "Auxiliary series links     /     SMB pp.80 - 95", 1.85),
        note(
            "core/s1",
            150,
            133,
            "Follow pins 2 and 3 of the four-terminal parts on the next sheets.",
            1.64,
        ),
        note(
            "core/s2",
            150,
            141,
            "Trace order     A odd, A even, B odd, B even. Check 15A to 2A, 16A to 1B and 15B to 2B.",
            1.64,
        ),
        note(
            "core/s3",
            150,
            151,
            "Pin 1 belongs to the switching node. Pin 4 joins the common core rail.",
            1.64,
        ),
        note(
            "core/s4",
            150,
            159,
            "Numbers follow the drawing. Winding polarity and controller timing are out of scope.",
            1.64,
        ),
    ]
    for i, r in enumerate(rows):
        h = 45 + i * 8
        parts.extend(
            [
                wire("core/" + r.pwm, 72, h, 80, h),
                label("core/root", r.pwm, 80, h),
                note("core/port" + r.key, 113, h, "p." + str(80 + i) + "    A + B", 1.35),
            ]
        )
    for i, (part, a, b, h) in enumerate(
        [
            ("PL3037", "XP12R0V", core.VIN + "0", 47),
            ("PL1560", "XP12R0V", core.VIN + "1", 66),
            ("PL3045", "SG", core.FIRST, 100),
            ("PL3224", "SG", core.LAST, 118),
        ]
    ):
        tag = "core/feed" + str(i)
        parts.extend(
            [
                device("L2", part, "INPUT" if i < 2 else "LINK", 205, h, [1, 2]),
                wire(tag, 176, h, 193, h),
                label(tag, a, 176, h, left=True),
                wire(tag, 217, h, 235, h),
                label(tag, b, 235, h),
            ]
        )
    for i, key in enumerate(PAGES):
        x, y = 22 + i * 70, 181
        parts.extend(
            [
                f'(sheet (at {mm(x)} {mm(y)}) (size {mm(55)} {mm(13)}) {STROKE} (fill (color 0 0 0 0.0)) (uuid "{uid("core/" + key)}") '
                + prop("Sheetname", key, x + 1, y - 2)
                + " "
                + prop("Sheetfile", key + ".kicad_sch", x + 1, y + 15)
                + f' (instances (project "Core" (path "/{uid("core")}" (page "{i + 2}")))))',
                note(
                    "core/sheet/" + key,
                    x + 4,
                    y + 6.5,
                    f"{i + 2:02}    /    PWM {i * 4 + 1:02} - {i * 4 + 4:02}",
                    2.0,
                ),
            ]
        )
    parts.extend(
        [
            note(
                "core/limits",
                15,
                207,
                "Projection only. Neutral pin types. DNP marks the unpopulated RC options.",
                1.61,
            ),
            note(
                "core/limits2",
                15,
                215,
                "Input filtering, feedback, control bias, load and protection are not fully shown.",
                1.61,
            ),
            '(sheet_instances (path "/" (page "1")))',
        ]
    )
    return "\n".join(parts) + "\n)\n"


def child(index, legs, library):
    key = PAGES[index]
    group = legs[8 * index : 8 * (index + 1)]
    parts = header("core/" + key, "Core supply branches", library, ["R", "C", "DRIVER", "L4"])
    parts.extend(
        [
            note(
                key + "/title",
                15,
                13,
                f"Core rail    /    PWM {group[0].number:02} - {group[-1].number:02}",
                2.67,
            ),
            note(
                key + "/guide",
                250,
                13,
                "SW, optional RC and auxiliary chain     /     Global tags connect across sheets",
                1.83,
            ),
        ]
    )
    parts.extend(arm(r, key, 33 + 34 * i) for i, r in enumerate(group))
    parts.extend(
        [
            note(
                key + "/footer",
                15,
                299,
                "Global labels join adjacent windings, power, returns and control outputs. Each row has a distinct switch node.",
                1.78,
            ),
            note(
                key + "/footer2",
                15,
                307,
                "The RC branch is shown as drawn, with DNP retained. Match the full device, BOM option and footprint before any use.",
                1.78,
            ),
        ]
    )
    return "\n".join(parts) + "\n)\n"


def emit(legs, folder):
    folder.mkdir()
    library = symbols(legs)
    files = {}

    def write(key, text):
        dest = folder / key
        with dest.open("x", encoding="utf-8", newline="\n") as f:
            f.write(text)
        files[key] = ref.digest(dest)

    info = dict(
        meta=dict(filename="Core.kicad_pro", version=1),
        sheets=[[uid("core"), "Root"]] + [[uid("core/" + k), k] for k in PAGES],
    )
    write("Core.kicad_pro", json.dumps(info, indent=2) + "\n")
    write(
        "sym-lib-table",
        '(sym_lib_table (version 7) (lib (name "Core")(type "KiCad")(uri "$'
        + '{KIPRJMOD}/Core.kicad_sym")(options "")(descr "Core rail study only")))\n',
    )
    write(
        "Core.kicad_sym",
        '(kicad_symbol_lib (version 20231120) (generator "S44")\n'
        + "\n".join(library.values())
        + "\n)\n",
    )
    write("Core.kicad_sch", overview(legs, library))
    for i, key in enumerate(PAGES):
        write(key + ".kicad_sch", child(i, legs, library))
    return files


def export(folder, cli):
    cli = cli.resolve(strict=True)
    for name, args in [
        ("net.xml", ("export", "netlist", "--format", "kicadxml")),
        ("erc.json", ("erc", "--severity-all", "--format", "json")),
        ("Core.pdf", ("export", "pdf", "--exclude-pdf-property-popups")),
    ]:
        run(folder, cli, "sch", *args, "-o", name, "Core.kicad_sch")


def flags(xml, expected, dnp):
    parts = ET.fromstring(xml).findall("./components/comp")
    require(Counter(v.get("ref") for v in parts) == Counter(expected), "symbol set mismatch")
    marked = set()
    for item in parts:
        attrs = {p.get("name") for p in item.findall("property")}
        require({"exclude_from_board", "exclude_from_bom"} <= attrs, "unexpected manufacturing symbol")
        if "dnp" in attrs:
            marked.add(item.get("ref"))
    require(marked == dnp, "changed population variant")
    return len(marked)


def permute(text):
    """Difficult control. Exchange only two outgoing auxiliary net names."""
    a, b = [
        f'(global_label "{name}" (shape passive) (at {mm(403)} '
        for name in (core.PREFIX + "16A1B", core.LAST)
    ]
    require(text.count(a) == text.count(b) == 1 and "@@TEST@@" not in text, "missing target labels")
    return text.replace(a, "@@TEST@@").replace(b, a).replace("@@TEST@@", b)


def erc(folder):
    result = ledger.read(folder / "erc.json")
    require(
        set(result["included_severities"]) == {"warning", "error", "exclusion"}
        and len(result["sheets"]) == 5
        and {p["path"] for p in result["sheets"]} == {"/", *("/" + p + "/" for p in PAGES)}
        and not any(p["violations"] for p in result["sheets"]),
        "incomplete or nonempty ERC",
    )
    return result["kicad_version"]


def printed(pdf, legs):
    payload = ET.fromstring(
        subprocess.check_output(["/usr/bin/pdftotext", "-bbox", pdf, "-"], timeout=60)
    )
    pages = payload.findall(".//{*}page")
    require(len(pages) == 5, "missing core page")

    def lookup(n):
        words = [
            (t.text, float(t.get("xMin")) / 3.6, float(t.get("yMin")) / 3.6)
            for t in pages[n].findall(".//{*}word")
        ]

        def find(name, x, y, tolerance=2):
            core.one(
                (t for t, u, v in words if name == t and abs(u - x) < tolerance and abs(v - y) < 2),
                "printed " + name,
            )

        return find

    find = lookup(0)
    find(core.CTRL, 43, 39)
    for i, b in enumerate(legs[::2]):
        find("PWM" + str(b.number), 60, 45 + 8 * i)
        find(b.pwm, 80, 45 + 8 * i)
    for i, b in enumerate(legs):
        if i % 8 == 0:
            find = lookup(1 + i // 8)
        y = 33 + 34 * (i % 8)
        for text, x, dy in (
            (b.key, 15, -9),
            (b.pwm, 54, -12),
            (b.leg, 106, -13),
            (b.resistor, 90, -15),
            (b.stage, 181, -16),
            (b.choke, 361, -12),
            (b.snubber_c, 235, 6),
            (b.snubber_r, 288, 6),
            (b.phase + "_SW", 246, -7),
            (b.phase + "_SNB", 246, 8),
            (b.input_link, 320, 4),
            (b.output_link, 403, 4),
            (core.RAIL, 403, -6),
        ):
            find(text, x, y + dy, 3)
    return len(legs)


def test_permutation(legs, wanted, cli):
    from tempfile import TemporaryDirectory

    with TemporaryDirectory() as d:
        folder = Path(d) / "Wrong"
        emit(legs, folder)
        sheet = folder / "Power04.kicad_sch"
        sheet.write_text(permute(sheet.read_text()))
        export(folder, cli)
        erc(folder)
        xml = (folder / "net.xml").read_bytes()
        adjusted = {k: s.copy() for k, s in wanted.items()}
        a, b = core.PREFIX + "16A1B", core.LAST
        u, v = legs[-2].choke + ".3", legs[-1].choke + ".3"
        adjusted[a].remove(u)
        adjusted[b].remove(v)
        adjusted[a].add(v)
        adjusted[b].add(u)
        verify(xml, adjusted)
        try:
            verify(xml, wanted)
        except ValueError:
            return dict(erc_findings=0, swapped=[u, v], rejected=True)
        raise ValueError("missed coupling swap")


def check(detail, folder, cli):
    data = core.checked(detail)
    legs = [core.Branch(**r) for r in data["branches"]]
    projection = core.endpoints(legs)
    project = emit(legs, folder)
    export(folder, cli)
    version = erc(folder)
    xml = (folder / "net.xml").read_bytes()
    parts = {p.split(".")[0] for group in projection.values() for p in group}
    count = flags(xml, parts, {name for r in legs for name in (r.snubber_c, r.snubber_r)})
    pins = verify(xml, projection)
    rows = printed(folder / "Core.pdf", legs)
    result = dict(
        project=project,
        model="S44-R12",
        source=data["source"],
        details=ref.digest(detail),
        pages=5,
        kicad=version,
        erc_findings=0,
        devices=len(parts),
        nets=len(projection),
        terminals=pins,
        dnp=count,
        printed=rows,
        negative=test_permutation(legs, projection, cli),
        scope="Core PWM, selected switch pins, RC options and 4-terminal connectivity only",
        footprints=False,
        electrical_signoff=False,
        release="BLOCKED",
    )
    save(folder / "powerdraw.json", result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("detail", "folder", "cli"):
        parser.add_argument(name, type=Path)
    print(check(**vars(parser.parse_args())))
