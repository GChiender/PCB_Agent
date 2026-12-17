"""R6 signal-only KiCad hierarchy. Derived wiring, never an original production schematic."""

import argparse
from contextlib import closing
from collections import Counter
import json
import math
from pathlib import Path
import re
import sqlite3
import subprocess
from uuid import uuid5, NAMESPACE_URL
import xml.etree.ElementTree as ET

from . import ledger, reference as ref
from .compare import save
from .geometry import require

ASIC = "Switch_TSC"
HEAD = '(kicad_sch (version 20231120) (generator "S44")'
STROKE = "(stroke (width 0) (type default))"
PIN_SIZE = "(effects (font (size 1 1)))"
ROLES = {"TD": ("output", "TX"), "RD": ("input", "RX")}


def uid(label):
    return str(uuid5(NAMESPACE_URL, "urn:s44:study:r6/" + label))


def mm(n):
    return f"{n * 1.27:.4f}".rstrip("0").rstrip(".")


def at(x, y, angle=0):
    return f"(at {mm(x)} {mm(y)} {angle})"


def arrange(records):
    groups = {f"J{i}": {"TD": [], "RD": []} for i in range(17, 33)}
    seen = set()
    pads = set()
    functions = set()
    for r in records:
        name = r["label"]
        require(re.fullmatch(r"TSC\d{2}_[RT]D[0-7][PN]", name) and name not in seen, "unexpected route")
        seen.add(name)
        bank = int(name[3:5])
        side = name[6:8]
        j = bank // 4 + 17
        socket = "J" + str(j)
        phase = r["function"]
        require(
            bank < 64
            and re.fullmatch(r"U1\.[A-Z]{1,2}\d{1,3}", r["asic"])
            and re.fullmatch(socket + r"\.[A-H]\d{1,2}", r["contact"])
            and r["asic"] not in pads
            and r["contact"] not in pads,
            "duplicate or inconsistent pin",
        )
        pads.update([r["asic"], r["contact"]])
        require(
            re.fullmatch(r"TSC\d{1,2}_" + side + "[0-7][PN]", phase)
            and phase not in functions
            and r["swapped_label"] == int(name[-1] != phase[-1])
            and r["mate"] == name[:-1] + ("P" if name[-1] == "N" else "N")
            and r["layer"] in (ref.TX if side == "TD" else ref.RX)
            and 0 < r["final_mm"] < 500
            and math.isfinite(r["final_mm"]),
            "incorrect function or layer",
        )
        functions.add(phase)
        require(
            r["asic_page"] == 119 + bank // 8
            and r["contact_page"] == 164 + bank // 8
            and r["harness"] == f"R4118-F080{bank // 8 + 1}-02",
            "wrong page or harness",
        )
        groups[socket][side].append(r)
    for sides in groups.values():
        for seq in sides.values():
            seq.sort(key=lambda r: (r["label"][:-1], r["label"][-1] == "N"))
            require(len(seq) == 64, "missing signal bank")
            for p, n in zip(seq[::2], seq[1::2]):
                require(
                    p["mate"] == n["label"]
                    and p["layer"] == n["layer"]
                    and p["function"][:-1] == n["function"][:-1],
                    "split pair",
                )
    return groups


def expected(groups):
    return {
        f"/{socket}/" + r["label"]: {
            ("U1", r["asic"].split(".")[1], r["function"], ROLES[side][0]),
            (socket, r["contact"].split(".")[1], ROLES[side][1], "passive"),
        }
        for socket, sides in groups.items()
        for side, seq in sides.items()
        for r in seq
    }


def check_xml(xml, want):
    root = ET.fromstring(xml)
    components = [v.attrib["ref"] for v in root.findall("./components/comp")]
    unique = {node[0] for group in want.values() for node in group}
    require(len(components) == len(unique) and set(components) == unique, "unexpected symbol list")
    found = {}
    for net in root.findall("./nets/net"):
        key = net.attrib["name"]
        nodes = net.findall("node")
        require(len(nodes) == 2 and key not in found, "extra nodes or repeated export")
        found[key] = {
            tuple(node.get(k, "") for k in ("ref", "pin", "pinfunction", "pintype")) for node in nodes
        }
        require(key in want and found[key] == want[key], "pinout mismatch " + key)
    require(found == want, "incomplete schematic")
    return sum(map(len, found.values()))


def axis(i):
    return 29 + 2 * i + i // 2 + i // 16


def prop(key, value, x, y, hide=False):
    hidden = " (hide yes)" if hide else ""
    return f'(property "{key}" "{value}" {at(x, y)} (effects (font (size 1.27 1.27)){hidden}))'


def props(refdes, name, x, y):
    return "\n".join(
        [
            prop("Reference", refdes, x, y - 84),
            prop("Value", name, x, y + 85),
            prop("Footprint", "", x, y, True),
            prop("Datasheet", "", x, y, True),
        ]
    )


def symbol(name, units, asic=False):
    items = [
        f'(symbol "{name}" (pin_names (offset 1.27)) (in_bom no) (on_board yes)',
        props("U" if asic else "J", name, 0, 0),
    ]
    w = 34 if asic else 10
    items.append(
        f'(symbol "{name}_0_1" (rectangle (start {mm(-w)} {mm(82)}) (end {mm(w)} {mm(-82)}) {STROKE} (fill (type background))))'
    )
    for unit, channels in enumerate(units, 1):
        items.append(f'(symbol "{name}_{unit}_1"')
        for side, seq in channels.items():
            sign = (-1 if side == "TD" else 1) * (1 if asic else -1)
            kind = "asic" if asic else "contact"
            for i, r in enumerate(seq):
                k = ROLES[side][0] if asic else "passive"
                number = r[kind].split(".")[1]
                function = r["function"] if asic else ROLES[side][1]
                items.append(
                    f"(pin {k} line {at(sign * (w + 8), 108 - axis(i), 180 if sign == 1 else 0)} (length 10.16) "
                    f'(name "{function}" {PIN_SIZE}) (number "{number}" {PIN_SIZE}))'
                )
        items.append(")")
    return "\n".join(items) + ")"


def instance(socket, name, unit, refdes, x, pins):
    key = socket + "/" + refdes + "/" + str(unit)
    items = [
        f'(symbol (lib_id "S44:{name}") {at(x, 108)} (unit {unit}) (in_bom no) (on_board yes) (dnp no) (uuid "{uid(key)}")',
        props(refdes, name, x, 108),
    ]
    for pin in pins:
        items.append(f'(pin "{pin}" (uuid "{uid(key + "/" + pin)}"))')
    path = "/" + uid("root") + "/" + uid("sheet/" + socket)
    items.append(f'(instances (project "S44" (path "{path}" (reference "{refdes}") (unit {unit})))))')
    return "\n".join(items)


def note(key, x, y, text, size=1.27):
    return (
        f'(text "{text}" {at(x, y)} (effects (font (size {size} {size})) '
        f'(justify left)) (uuid "{uid("note/" + key)}"))'
    )


def title(label):
    return f'(title_block (title "{label}") (rev "R6") (company "S44   /   STUDY ONLY") (comment 1 "Signals only   -   No footprint or manufacturing authority"))'


def page(socket, index, sides, lib):
    chip = ASIC
    connector = socket + "_TSC"
    embed = "\n".join(
        lib[k].replace('(symbol "' + k + '"', '(symbol "S44:' + k + '"', 1) for k in (chip, connector)
    )
    group = sides["TD"][0]
    top = f"{socket}     /     TSC {4 * index:02} - {4 * index + 3:02}"
    items = [
        HEAD,
        f'(uuid "{uid("file/" + socket)}") (paper "A3")',
        title(top + "   /   SIGNAL MAP"),
        "(lib_symbols " + embed + ")",
        note(socket + "t", 14, 14, top, 2.4),
        note(
            socket + "s",
            120,
            14,
            f"U1   p.{group['asic_page']}        {socket}   p.{group['contact_page']}        {group['harness']}",
            1.85,
        ),
        note(socket + "k", 259, 14, "LAYER     /     XY mm     /     * POLARITY", 1.5),
        instance(
            socket,
            chip,
            index + 1,
            "U1",
            165,
            [r["asic"].split(".")[1] for seq in sides.values() for r in seq],
        ),
    ]
    for unit, (side, seq) in enumerate(sides.items(), 1):
        tx = side == "TD"
        x, u, v, t, m = (29, 47, 123, 56, 94) if tx else (301, 283, 207, 216, 254)
        items.append(
            instance(socket, connector, unit, socket, x, [r["contact"].split(".")[1] for r in seq])
        )
        items.append(
            note(
                socket + side,
                t,
                24,
                "TX     /     ASIC TO CABLE" if tx else "RX     /     CABLE TO ASIC",
                1.57,
            )
        )
        for i, r in enumerate(seq):
            name = r["label"]
            y = axis(i)
            items.extend(
                [
                    f'(wire (pts (xy {mm(u)} {mm(y)}) (xy {mm(v)} {mm(y)})) {STROKE} (uuid "{uid("wire/" + name)}"))',
                    f'(label "{name}" {at(t, y)} (effects (font (size 1 1)) (justify left bottom)) (uuid "{uid("label/" + name)}"))',
                    note(
                        "length/" + name,
                        m,
                        y - 0.9,
                        f"L{r['layer']:02}    {r['final_mm']:.3f}"
                        + ("    *" if r["swapped_label"] else ""),
                        0.95,
                    ),
                ]
            )
    items.extend(
        [
            note(
                socket + "f",
                14,
                203,
                "*   Function polarity differs from the route label. Confirm the silicon and cable assignments before use.",
                1.38,
            ),
            note(
                socket + "g",
                14,
                209,
                "R6 planar lengths omit vertical launches and cable delay. This sheet excludes supply and return pins.",
                1.38,
            ),
            note(
                socket + "h",
                14,
                215,
                "SMB     /     HS subset     /     TH6C     /     no layout synchronisation",
                1.38,
            ),
        ]
    )
    return "\n".join(items) + "\n)\n"


def overview(groups):
    items = [
        HEAD,
        f'(uuid "{uid("root")}") (paper "A3")',
        title("ICECUBE SMB   /   TSC hierarchy"),
        "(lib_symbols)",
        note("title", 15, 16, "S44    /    High-speed interconnects", 3.1),
        note("count", 199, 16, "16 SOCKETS     /     1,024 PAIRS     /     4,096 PINS", 1.95),
        note(
            "sub",
            15,
            24,
            "Select a sheet for the U1 ball, signal name, polarity, layer and planar length of each path.",
            1.8,
        ),
    ]
    for i, (socket, sides) in enumerate(groups.items()):
        r = sides["TD"][0]
        x = 16 + 76 * (i % 4)
        y = 37 + 39 * (i // 4)
        n = sum(t["swapped_label"] for seq in sides.values() for t in seq) // 2
        items.extend(
            [
                f"(sheet (at {mm(x)} {mm(y)}) (size {mm(69)} {mm(27)}) {STROKE} (fill (color 0 0 0 0.0000)) "
                f'(uuid "{uid("sheet/" + socket)}") '
                + prop("Sheetname", socket, x + 3, y - 2)
                + " "
                + prop("Sheetfile", socket + ".kicad_sch", x + 9, y + 29)
                + f' (instances (project "S44" (path "/{uid("root")}" (page "{i + 2}")))))',
                note(
                    socket + "map", x + 5, y + 6, f"{socket}    /    TSC {4 * i:02} - {4 * i + 3:02}", 2
                ),
                note(
                    socket + "pp",
                    x + 5,
                    y + 13,
                    f"Source    p.{r['asic_page']}   +   p.{r['contact_page']}      {r['harness']}",
                    1.25,
                ),
                note(
                    socket + "q",
                    x + 5,
                    y + 20,
                    f"64 pairs       /       {n} with reversed function polarity",
                    1.25,
                ),
            ]
        )
    items.extend(
        [
            note("warning", 15, 199, "TRAINING   /   SIGNAL-ONLY MODEL   /   HOLD FOR REVIEW", 2.1),
            note(
                "warning1",
                15,
                206,
                "The harness code follows the source schematic. Check F0801 and F0808 against the assembly list.",
                1.4,
            ),
            note(
                "warning2",
                15,
                212,
                "The U1 symbol is split into 16 units. Connectors are split into TX and RX units from the ASIC perspective.",
                1.4,
            ),
            note(
                "warning3",
                15,
                218,
                "No power, management, clocks, returns or footprint mapping. Do not update a physical PCB from this hierarchy.",
                1.4,
            ),
            '(sheet_instances (path "/" (page "1")))',
        ]
    )
    return "\n".join(items) + "\n)\n"


def emit(groups, folder):
    folder.mkdir()
    library = {ASIC: symbol(ASIC, groups.values(), True)}
    pro = dict(meta=dict(filename="S44.kicad_pro", version=1), sheets=[[uid("root"), "Root"]])
    for socket, sides in groups.items():
        name = socket + "_TSC"
        library[name] = symbol(name, ({k: v} for k, v in sides.items()))
        pro["sheets"].append([uid("sheet/" + socket), socket])
    files = {}

    def write(name, text):
        path = folder / name
        with path.open("x", encoding="utf-8", newline="\n") as f:
            f.write(text)
        files[name] = ref.digest(path)

    write("S44.kicad_pro", json.dumps(pro, indent=2) + "\n")
    write("S44.kicad_sch", overview(groups))
    write(
        "S44.kicad_sym",
        '(kicad_symbol_lib (version 20231120) (generator "S44")\n'
        + "\n".join(library.values())
        + "\n)\n",
    )
    write(
        "sym-lib-table",
        '(sym_lib_table (version 7) (lib (name "S44")(type "KiCad")(uri "${KIPRJMOD}/S44.kicad_sym")(options "")(descr "Private TSC study")))\n',
    )
    for i, (socket, sides) in enumerate(groups.items()):
        write(socket + ".kicad_sch", page(socket, i, sides, library))
    return files


def read_groups(index):
    _, uri = ledger.registered(index, "R6")
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.row_factory = sqlite3.Row
        groups = arrange([dict(r) for r in db.execute("SELECT * FROM route ORDER BY label")])
    return groups


def generate(index, folder):
    groups = read_groups(index)
    return emit(groups, folder), expected(groups)


def check_tdx(text, want):
    physical = {}
    for k, nodes in want.items():
        for part, pin, fn, io in nodes:
            terminal = (part, pin)
            require(terminal not in physical, "duplicate terminal")
            physical[terminal] = k.split("/")[-1]
    observed = {}
    require(
        text.startswith("tEDAx v1\nbegin netlist v1 ") and text.strip().endswith("end netlist"),
        "netlist type",
    )
    names = set(physical.values())
    for line in text.splitlines():
        if line.strip().startswith("conn "):
            stmt, wire, part, pin = line.split()
            if (part, pin) in physical or wire in names:
                require((part, pin) not in observed, "reused pin")
                observed[part, pin] = wire
    require(physical == observed, "pin mismatch with native board")
    return len(observed)


def inspect(report):
    require(
        set(report["included_severities"]) == {"error", "warning", "exclusion"}, "ERC severity filter"
    )
    paths = {"/"} | {f"/J{i}/" for i in range(17, 33)}
    require(
        len(report["sheets"]) == len(paths) and {s["path"] for s in report["sheets"]} == paths,
        "ERC missing sheets",
    )
    return dict(Counter(v["type"] for s in report["sheets"] for v in s["violations"]))


def pdf_rows(pdf, groups):
    # Poppler's layout mode wraps some rows around the frame letters. Work from
    # the measured word bounding boxes, 3.6 PDF points per 50 mil grid unit.
    raw = subprocess.check_output(["pdftotext", "-bbox", str(pdf.resolve()), "-"], timeout=60)
    pages = ET.fromstring(raw).findall(".//{*}page")
    require(len(pages) == 17, "missing schematic pages")
    labels = 0
    for page, (socket, sides) in zip(pages[1:], groups.items(), strict=True):
        words = [
            (float(w.get("xMin")), float(w.get("xMax")), float(w.get("yMin")), w.text)
            for w in page.findall(".//{*}word")
        ]
        require(any(w[3] == socket for w in words), "wrong page")
        for i, (tx, rx) in enumerate(zip(sides["TD"], sides["RD"], strict=True)):
            y = axis(i) * 3.6
            row = sorted(w for w in words if 80 < w[0] < 1110 and y - 5.6 < w[2] < y + 0.7)

            def legend(d):
                return [d["label"], f"L{d['layer']:02}", f"{d['final_mm']:.3f}"] + (
                    ["*"] if d["swapped_label"] else []
                )

            seq = [
                "TX",
                tx["contact"].split(".")[1],
                *legend(tx),
                tx["asic"].split(".")[1],
                tx["function"],
                rx["function"],
                rx["asic"].split(".")[1],
                *legend(rx),
                rx["contact"].split(".")[1],
                "RX",
            ]
            require(
                [w[3] for w in row] == seq and all(a[1] < b[0] for a, b in zip(row, row[1:])),
                f"missing or overlapping legend {socket} row {i + 1}",
            )
            labels += 2
    return labels


def exercise(groups, want, folder, cli):
    result = {}
    for name in ("open", "swap"):
        dest = folder / name
        emit(groups, dest)
        target = dest / "J17.kicad_sch"
        text = target.read_text()
        if name == "open":
            segment = next(line for line in text.splitlines() if uid("wire/TSC00_TD0P") in line)
            require(segment.startswith("(wire "), "wrong test wire")
            text = text.replace(segment + "\n", "")
        else:
            for s, t in [
                ("TSC00_TD0P", "pending"),
                ("TSC00_TD0N", "TSC00_TD0P"),
                ("pending", "TSC00_TD0N"),
            ]:
                fragment = '(label "' + s + '"'
                require(text.count(fragment) == 1, "wrong test label")
                text = text.replace(fragment, '(label "' + t + '"')
        target.write_text(text)
        export(dest, cli)
        counts = inspect(ledger.read(dest / "erc.json"))
        require(
            ("pin_not_connected" in counts) if name == "open" else not counts, "check negative control"
        )
        try:
            check_xml((dest / "net.xml").read_bytes(), want)
        except ValueError as e:
            result[name] = dict(erc=counts, rejected=True, reason=str(e))
        else:
            raise ValueError("accepted deliberately wrong pinout")
    return result


def run(folder, cli, *args):
    return subprocess.run(
        [cli, *args], cwd=folder, capture_output=True, text=True, check=True, timeout=180
    )


def export(folder, cli):
    run(
        folder, cli, "sch", "export", "netlist", "--format", "kicadxml", "-o", "net.xml", "S44.kicad_sch"
    )
    run(
        folder,
        cli,
        "sch",
        "erc",
        "--format",
        "json",
        "--severity-all",
        "-o",
        "erc.json",
        "S44.kicad_sch",
    )


def check(index, folder, cli, tdx):
    expected_sha = ledger.read(ref.HERE / "evidence/model6.json")["roundtrip"]["evidence"]["nets.tdx"]
    require(ref.digest(tdx) == expected_sha, "missing R6 native pins")
    groups = read_groups(index)
    files, want = emit(groups, folder), expected(groups)
    cli = cli.resolve(strict=True)
    version = run(folder, cli, "version").stdout.strip()
    export(folder, cli)
    pins = check_xml((folder / "net.xml").read_bytes(), want)
    require(check_tdx(tdx.read_text(), want) == pins == 4096, "inconsistent export")
    require(not inspect(ledger.read(folder / "erc.json")), "inspect ERC findings")
    run(
        folder,
        cli,
        "sch",
        "export",
        "pdf",
        "--exclude-pdf-property-popups",
        "-o",
        "S44.pdf",
        "S44.kicad_sch",
    )
    count = pdf_rows(folder / "S44.pdf", groups)
    require(
        all(ref.digest(folder / name) == sha for name, sha in files.items()),
        "schematic changed during export",
    )
    controls = exercise(groups, want, folder, cli)
    return dict(
        kicad=version,
        pages=17,
        components=17,
        signals=len(want),
        pins=pins,
        verified_pdf_rows=count,
        erc_findings=0,
        scope="TSC only",
        project=files,
        ledger=ref.digest(index),
        native=expected_sha,
        controls=controls,
        release="BLOCKED",
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("index", "folder", "cli", "tdx"):
        ap.add_argument(name, type=Path)
    params = ap.parse_args()
    result = check(**vars(params))
    save(params.folder / "schematic.json", result)
    print(result["pins"], result["release"])
