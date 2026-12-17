"""R6 TSC PLL0 reference-clock study from the actual three-sheet path and R6 board."""

import argparse
from collections import Counter
from contextlib import closing
from dataclasses import dataclass, asdict
from math import fsum
from pathlib import Path
import re
import sqlite3
import subprocess
import xml.etree.ElementTree as ET

from . import ledger, reference as ref, trace
from .compare import save
from .geometry import require
from .sheets import HEAD, STROKE, PIN_SIZE, at, mm, note, prop, run, uid

DRIVERS = {101: ("U25", 1), 104: ("U24", 2)}
CHAIN = re.compile(
    r"\b(OUT([0-7])_([PN])(?:/GPI[01])?) (\d+) (R_SI5361_\d_OUT\d+_[PN]) "
    r"(R\d+) 1 2 0OHM (SI5361_\d_OUT\d+_[PN]) (C\d+) 1 2 0\.01UF (TH6_TSC(\d+)_PLL0_REFCLK[PN]) 128[A-Z]\d+<"
)


@dataclass(frozen=True)
class Chain:
    driver: str
    output: int
    polarity: str
    function: str
    source: str
    resistor: str
    capacitor: str
    bank: int
    target: str
    names: tuple


def parse(page, legend, sink):
    driver, n = DRIVERS[page]
    match = CHAIN.findall(" ".join(legend.split()))
    require(len(match) == 1, "unrecognized clock path")
    fn, idx, side, pin, a, r, b, c, net, bank = match[0]
    require(
        a == "R_" + b and b == f"SI5361_{n}_OUT{idx}_{side}" and net.endswith(side),
        "clock index mismatch",
    )
    label = net.removeprefix("TH6_")
    roles = re.findall(rf"\b{page}[A-Z]\d+> {net} ([A-Z]+\d+) {label}\b", " ".join(sink.split()))
    require(len(roles) == 1, "unique ASIC clock input required")
    return Chain(driver, int(idx), side, fn, pin, r, c, int(bank), roles[0], (a, b, net))


def nodes(chains):
    nets = {}
    used = set()
    for r in chains:
        boundaries = [
            {(r.driver, r.source), (r.resistor, "1")},
            {(r.resistor, "2"), (r.capacitor, "1")},
            {(r.capacitor, "2"), ("U1", r.target)},
        ]
        for net, ends in zip(r.names, boundaries, strict=True):
            require(net not in nets and len(ends) == 2 and not used & ends, "duplicate clock endpoint")
            nets[net] = ends
            used.update(ends)
    return nets


def verify_xml(xml, chains):
    root = ET.fromstring(xml)
    want = nodes(chains)
    drivers = {r.driver for r in chains}
    values = {name: "SI5361_OUT" for name in drivers}
    values["U1"] = "TH6C_PLL"
    for r in chains:
        values.update({r.resistor: "0R", r.capacitor: "0.01uF"})
    parts = root.findall("./components/comp")
    require(
        {e.get("ref"): e.findtext("value") for e in parts} == values and len(parts) == len(values),
        "clock values or reference changed",
    )
    found = {}
    for net in root.findall("./nets/net"):
        name = net.get("name")
        require(name.startswith("/") and name[1:] in want and name not in found, "unexpected clock net")
        pins = net.findall("node")
        found[name] = {(p.get("ref"), p.get("pin")) for p in pins}
        require(len(pins) == 2 and found[name] == want[name[1:]], "clock net mismatch")
        for pin in pins:
            device = pin.get("ref")
            role = "input" if device == "U1" else "output" if device in drivers else "passive"
            require(pin.get("pintype") == role, "incorrect clock pin role")
    require(len(found) == len(want), "missing clock net")
    return sum(map(len, found.values()))


def extract(db):
    def body(n):
        return db.execute("SELECT body FROM pages WHERE doc='icesmb.pdf' AND page=?", (n,)).fetchone()[0]

    sink = body(128)
    result = []
    for page, (driver, idx) in DRIVERS.items():
        schematic = body(page)
        require(re.findall(r"\bU2[45]\b", schematic) == [driver], "wrong clock generator")
        records = [parse(page, line, sink) for line in schematic.splitlines() if "_PLL0_REFCLK" in line]
        require(
            [(r.output, r.polarity) for r in records] == [(i, p) for i in range(8) for p in "PN"],
            "generator order",
        )
        result.extend(records)
    require(
        len({r.bank for r in result}) == 16
        and all(r.bank == s.bank for r, s in zip(result[::2], result[1::2])),
        "unpaired clock inputs",
    )
    bom = {name: (a, b) for name, a, b in db.execute("SELECT * FROM bom")}
    for r in result:
        for name, part in [(r.resistor, "G155-100R0-J0"), (r.capacitor, "G105-0B103-DK")]:
            require(bom.get(name) == (part, part), "passive option conflicts with BOM")
    return result


def copper(db, graph, chains):
    evidence = {}
    for name, ends in sorted(nodes(chains).items()):
        (a, b) = sorted(".".join(pair) for pair in ends)
        start, n = trace.pin(graph, a)
        goal, m = trace.pin(graph, b)
        require(
            m == n
            and graph.execute("SELECT name,pins FROM nets WHERE id=?", (n,)).fetchone() == (name, 2),
            "clock pins not on this net",
        )
        members = {
            k: (first, last)
            for k, first, last in graph.execute("SELECT k,first,last FROM node WHERE net=?", (n,))
        }
        proof = trace.witness(
            members,
            graph.execute("SELECT a,b,layer FROM node JOIN joins ON k=a WHERE net=?", (n,)),
            start,
            goal,
        )
        lines = db.execute("SELECT * FROM traces WHERE net=? ORDER BY rowid", (n,)).fetchall()
        require(
            lines and {"W" + str(t[0]) for t in lines} == {k for k in members if k.startswith("W")},
            "missing trace",
        )
        evidence[name] = dict(
            first=a,
            last=b,
            touches=proof,
            wire_layers=sorted({row[3] + 1 for row in lines}),
            xy_mm=round(fsum(ref.length(row) for row in lines), 9),
        )
    return evidence


def examine(index, mesh, tdx):
    _, uri = ledger.registered(index, "R6")
    require(
        ref.digest(tdx)
        == ledger.read(ref.HERE / "evidence/model6.json")["roundtrip"]["evidence"]["nets.tdx"],
        "not R6 native netlist",
    )
    with (
        closing(sqlite3.connect(uri, uri=True)) as db,
        closing(sqlite3.connect(trace.checked(mesh, 6), uri=True)) as graph,
    ):
        db.execute("PRAGMA trusted_schema=OFF")
        graph.execute("PRAGMA trusted_schema=OFF")
        chains = extract(db)
        evidence = copper(db, graph, chains)
    want = nodes(chains)
    found = Counter(
        tuple(line.split()[1:])
        for line in tdx.read_text().splitlines()
        if line.strip().startswith("conn ") and line.split()[1] in want
    )
    require(
        found == Counter((name, part, pin) for name, ends in want.items() for part, pin in ends)
        and len(found) == 192,
        "wrong R6 clock export",
    )
    return chains, evidence


def axis(i):
    return 42 + 207 * (i // 16) + 20 * ((i % 16) // 2) + 8 * (i % 2)


def props(refdes, value, x, y, chip=False):
    return " ".join(
        (
            prop("Reference", refdes, x, y - (81 if chip else 2.15)),
            prop("Value", value, x, y + (81 if chip else 2.15)),
            prop("Footprint", "", x, y, True),
            prop("Datasheet", "", x, y, True),
        )
    )


def pad(role, location, number, name, length=8):
    return f'(pin {role} line {location} (length {mm(length)}) (name "{name}" {PIN_SIZE}) (number "{number}" {PIN_SIZE}))'


def endpoint(name, groups, source):
    w = 21 if source else 27
    body = [
        f'(symbol "{name}" (pin_names (offset 1.27)) (in_bom no) (on_board no)',
        props("U", name, 0, 0, True),
        f'(symbol "{name}_0_1" (rectangle (start {mm(-w)} {mm(78)}) (end {mm(w)} {mm(-78)}) {STROKE} (fill (type background))))',
    ]
    for unit, group in enumerate(groups, 1):
        body.append(f'(symbol "{name}_{unit}_1"')
        for j, row in enumerate(group):
            y = 116 - axis(j)
            body.append(
                pad("output", at(w + 8, y, 180), row.source, row.function)
                if source
                else pad("input", at(-w - 8, y), row.target, row.names[2][4:])
            )
        body.append(")")
    return "\n".join(body) + ")"


def passive(resistor):
    key, value = ("R", "0R") if resistor else ("C", "0.01uF")
    mask = (
        f"(rectangle (start -3.81 1.27) (end 3.81 -1.27) {STROKE} (fill (type none)))"
        if resistor
        else (
            "(polyline (pts (xy -0.635 1.9) (xy -0.635 -1.9)) (stroke (width 0.38) (type default)) (fill (type none)))"
            "(polyline (pts (xy 0.635 1.9) (xy 0.635 -1.9)) (stroke (width 0.38) (type default)) (fill (type none)))"
        )
    )
    length = 2 if resistor else 4.5
    return (
        f'(symbol "{key}" (pin_numbers hide) (pin_names hide) (in_bom no) (on_board no) '
        + props(key, value, 0, 0)
        + (
            f'(symbol "{key}_0_1" {mask}) (symbol "{key}_1_1" '
            + pad("passive", at(-5, 0), "1", "~", length)
            + " "
            + pad("passive", at(5, 0, 180), "2", "~", length)
            + "))"
        )
    )


def place(name, refdes, value, x, y, unit, pins):
    tag = "clk/" + refdes + "/" + str(unit)
    parts = [
        f'(symbol (lib_id "PLL:{name}") {at(x, y)} (unit {unit}) (in_bom no) (on_board no) (dnp no) (uuid "{uid(tag)}")',
        props(refdes, value, x, y, name.startswith("U")),
    ]
    for key in pins:
        parts.append(f'(pin "{key}" (uuid "{uid(tag + "/" + key)}"))')
    parts.append(
        f'(instances (project "PLL" (path "/{uid("clk")}" (reference "{refdes}") (unit {unit})))))'
    )
    return "\n".join(parts)


def link(r, y):
    parts = [
        place("R", r.resistor, "0R", 118, y, 1, ["1", "2"]),
        place("C", r.capacitor, "0.01uF", 173, y, 1, ["1", "2"]),
    ]
    for net, (a, b) in zip(r.names, [(66, 113), (123, 168), (178, 248)], strict=True):
        parts += [
            f'(wire (pts (xy {mm(a)} {mm(y)}) (xy {mm(b)} {mm(y)})) {STROKE} (uuid "{uid("clk/w/" + net)}"))',
            f'(label "{net}" {at(a + 5, y)} (effects (font (size 1.15 1.15)) (justify left bottom)) (uuid "{uid("clk/n/" + net)}"))',
        ]
    return "\n".join(parts)


def emit(chains, evidence, output):
    output.mkdir()
    groups = [chains[:16], chains[16:]]
    require(len(chains) == 32 and len(evidence) == 96, "incomplete clock schematic")
    symbols = {g[0].driver: endpoint(g[0].driver, [g], True) for g in groups}
    symbols.update(U1=endpoint("U1", groups, False), R=passive(True), C=passive(False))
    project = {}

    def write(key, text):
        path = output / key
        with path.open("x", encoding="utf-8", newline="\n") as f:
            f.write(text)
        project[key] = ref.digest(path)

    write(
        "PLL.kicad_pro",
        '{"meta": {"filename":"PLL.kicad_pro","version":1},"sheets":[["' + uid("clk") + '","Root"]]}\n',
    )
    write(
        "sym-lib-table",
        '(sym_lib_table (version 7) (lib (name "PLL")(type "KiCad")(uri "$'
        + '{KIPRJMOD}/PLL.kicad_sym")(options "")(descr "R6 TSC reference clock study")))\n',
    )
    write(
        "PLL.kicad_sym",
        '(kicad_symbol_lib (version 20231120) (generator "S44")\n'
        + "\n".join(symbols.values())
        + "\n)\n",
    )
    body = [
        HEAD,
        f'(uuid "{uid("clk")}") (paper "A2" portrait)',
        '(title_block (title "TSC PLL0 reference clocks") (rev "R6") (company "S44    STUDY ONLY") (comment 1 "Clock outputs only. Not for manufacture."))',
        "(lib_symbols "
        + "\n".join(
            sym.replace(f'(symbol "{key}"', f'(symbol "PLL:{key}"', 1) for key, sym in symbols.items()
        )
        + ")",
        note("clock/title", 14, 15, "S44   /   TSC PLL0 reference clocks", 3.45),
        note("clock/sub", 213, 15, "16 PAIRS      /      96 NETS", 2.13),
    ]
    for i, group in enumerate(groups):
        chip = group[0].driver
        y = 116 + 207 * i
        origin = 101 + 3 * i
        body += [
            note(
                f"clock/{chip}",
                14,
                y - 89,
                f"{chip}    /    SI5361   {i + 1}       /      OUT0 - OUT7",
                2.13,
            ),
            note(
                f"clock/src{i}",
                181,
                y - 89,
                f"Drawing p.{origin} to p.128    /    XY length in mm",
                1.78,
            ),
            place(chip, chip, "SI5361_OUT", 37, y, 1, [r.source for r in group]),
            place("U1", "U1", "TH6C_PLL", 283, y, i + 1, [r.target for r in group]),
        ]
        for j, r in enumerate(group):
            height = axis(i * 16 + j)
            length = fsum(evidence[k]["xy_mm"] for k in r.names)
            body.extend(
                [link(r, height), note("clk/len/" + r.target, 219, height + 2, f"{length:.3f}", 1.05)]
            )
    body += [
        note(
            "clock/left",
            14,
            421,
            "Reference values follow the schematic. Zero-ohm links and series capacitors separate the three copper nets on each leg.",
            1.72,
        ),
        note(
            "clock/footer",
            14,
            428,
            "Lengths sum the three planar copper runs only. Component, via and package delays are excluded.",
            1.72,
        ),
        note(
            "clock/warn",
            14,
            435,
            "Study only. Select the actual device option and verify signal integrity before reuse.",
            1.72,
        ),
        '(sheet_instances (path "/" (page "1")))',
    ]
    write("PLL.kicad_sch", "\n".join(body) + "\n)\n")
    return project


def legends(pdf, chains, details):
    payload = ET.fromstring(subprocess.check_output(["pdftotext", "-bbox", pdf, "-"], timeout=90))
    (page,) = payload.findall(".//{*}page")
    words = [(float(w.get("xMin")), float(w.get("yMin")), w.text) for w in page.findall(".//{*}word")]
    for i, row in enumerate(chains):
        y = axis(i) * 3.6
        length = fsum(details[k]["xy_mm"] for k in row.names)
        for key, lo, hi in [
            (row.source, 59, 64),
            (row.resistor, 110, 120),
            (row.capacitor, 165, 175),
            (row.names[0], 70, 73),
            (row.names[1], 127, 129),
            (row.names[2], 182, 184),
            (row.target, 248, 255),
            (f"{length:.3f}", 218, 220),
        ]:
            hits = [v for x, b, v in words if key == v and lo <= x / 3.6 <= hi and abs(b - y) < 10]
            require(hits == [key], f"missing print field on clock row {i + 1} at {lo}")
    return len(chains)


def check(index, mesh, tdx, output, cli):
    chains, evidence = examine(index, mesh, tdx)
    project = emit(chains, evidence, output)
    cli = cli.resolve(strict=True)
    for key, args in [
        ("net.xml", ("export", "netlist", "--format", "kicadxml")),
        ("erc.json", ("erc", "--severity-all", "--format", "json")),
        ("PLL.pdf", ("export", "pdf", "--exclude-pdf-property-popups")),
    ]:
        run(output, cli, "sch", *args, "-o", key, "PLL.kicad_sch")
    xml = (output / "net.xml").read_bytes()
    count = verify_xml(xml, chains)
    roles = {
        (v.get("ref"), v.get("pin")): v.get("pinfunction")
        for v in ET.fromstring(xml).findall("./nets/net/node")
    }
    for r in chains:
        require(
            roles[r.driver, r.source] == r.function and roles["U1", r.target] == r.names[2][4:],
            "changed clock function",
        )
    erc = ledger.read(output / "erc.json")
    require(
        set(erc["included_severities"]) == {"warning", "error", "exclusion"}
        and len(erc["sheets"]) == 1
        and erc["sheets"][0]["path"] == "/"
        and not erc["sheets"][0]["violations"],
        "unresolved ERC",
    )
    printed = legends(output / "PLL.pdf", chains, evidence)
    individual = [fsum(evidence[name]["xy_mm"] for name in r.names) for r in chains]
    layer_groups = Counter(tuple(evidence[r.names[2]]["wire_layers"]) for r in chains)
    save(output / "witness.json", dict(chains=[asdict(r) for r in chains], copper=evidence))
    return dict(
        project=project,
        model="S44-R6",
        scope="TSC PLL0 branches only",
        pages=[101, 104, 128],
        pairs=len(chains) // 2,
        terminals=count,
        signals=len(evidence),
        printed=printed,
        passives_in_both_boms=64,
        refclks_per_layer={"+".join(map(str, k)): v for k, v in layer_groups.items()},
        kicad=erc["kicad_version"],
        erc_findings=0,
        xy_mm=[round(f(individual), 6) for f in (min, max)],
        max_pair_difference_mm=round(
            max(abs(a - b) for a, b in zip(individual[::2], individual[1::2])), 9
        ),
        timing_signoff=False,
        ledger=ref.digest(index),
        graph=ref.digest(mesh),
        native=ref.digest(tdx),
        witnesses=ref.digest(output / "witness.json"),
        release="BLOCKED",
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("index", "mesh", "tdx", "output", "cli"):
        ap.add_argument(name, type=Path)
    args = ap.parse_args()
    report = check(**vars(args))
    save(args.output / "clocks.json", report)
    print(report["pairs"], report["terminals"], report["max_pair_difference_mm"])
