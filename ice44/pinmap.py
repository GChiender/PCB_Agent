"""R6 KiCad terminal map. Connectivity only. No physical edits or inferred pin roles."""

import argparse
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import xml.etree.ElementTree as ET

from . import ledger, reference as ref
from .compare import save
from .geometry import require
from .sheets import HEAD, STROKE, at, mm, note, prop, uid

LIMIT = 132
WIDTH = 8
PRIORITY = "U J PJ PU PL PQ Q SW DS Y L C PC PR R ME TP PTP ANONPART".split()


def ordered(key):
    return tuple((0, int(v)) if v.isdigit() else (1, len(v), v) for v in re.findall(r"\d+|\D+", key))


def from_rows(rows):
    parts = {}
    owners = {}
    nets = {}
    anonymous = set()
    for cid, label, code, key, nid, name in rows:
        part = label or "ANONPART" + str(cid)
        pin = key.partition(".")[2]
        require(
            re.fullmatch("[A-Z]+[0-9]+", part)
            and re.fullmatch("[A-Za-z0-9_-]+", code)
            and key == (label or "?") + "." + pin
            and re.fullmatch("[A-Za-z0-9_]+", pin)
            and nid > 0
            and re.fullmatch("[A-Za-z0-9_-]*", name),
            "invalid terminal",
        )
        require(bool(name) or nid not in anonymous, "reused anonymous signal")
        if not name:
            anonymous.add(nid)
        wire = name or f"ANON_{nid}"
        require(
            nets.setdefault(nid, wire) == wire and owners.setdefault(cid, part) == part,
            "inconsistent assignment",
        )
        obj = parts.setdefault(part, dict(id=cid, footprint=code, pins={}))
        require(
            obj["id"] == cid and obj["footprint"] == code and pin not in obj["pins"],
            "conflicting identity",
        )
        obj["pins"][pin] = wire
    require(len(nets) == len(set(nets.values())) and parts, "duplicate or missing labels")
    return parts


def read(index):
    _, uri = ledger.registered(index, "R6")
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        parts = from_rows(
            db.execute("""
        SELECT c.id,c.refdes,c.footprint,p.label,p.net,n.name FROM pins p
          JOIN components c ON p.part=c.id JOIN nets n ON p.net=n.id
          WHERE p.net!=0 ORDER BY c.id,p.id""")
        )
        require(
            db.execute("SELECT count(*) FROM pins WHERE net=0").fetchone() == (153,),
            "unexpected no-net pads",
        )
    want = expected(parts)
    require(
        len(parts) == 8311
        and len(want) == 5837
        and len(parts["U1"]["pins"]) == 11253
        and sum(map(len, want.values())) == 34292
        and sum(k.startswith("ANON_") for k in want) == 655,
        "pin count",
    )
    return parts


def expected(parts):
    nets = defaultdict(set)
    for part, device in parts.items():
        for pin, name in device["pins"].items():
            nets[name].add((part, pin))
    return dict(nets)


def check_tdx(text, want):
    found = defaultdict(set)
    require(
        text.startswith("tEDAx v1\nbegin netlist v1 ") and text.strip().endswith("end netlist"),
        "bad tEDAx",
    )
    for row in text.splitlines():
        if row.strip().startswith("conn "):
            _, net, part, pin = row.split()
            require((part, pin) not in found[net], "duplicate tEDAx pin")
            found[net].add((part, pin))
    require(found == want, "R6 editor and ledger disagree")
    return sum(map(len, found.values()))


def verify_xml(xml, want):
    root = ET.fromstring(xml)
    components = [x.get("ref") for x in root.findall("./components/comp")]
    required = {k for group in want.values() for k, pin in group}
    require(len(components) == len(required) and set(components) == required, "component mismatch")
    found = {}
    for net in root.findall("./nets/net"):
        name = net.get("name")
        nodes = net.findall("node")
        require(
            name in want and name not in found and all(n.get("pintype") == "passive" for n in nodes),
            f"unexpected net or pin type {name}",
        )
        pairs = {(n.get("ref"), n.get("pin")) for n in nodes}
        require(pairs == want[name] and len(pairs) == len(nodes), f"wrong terminals {name}")
        found[name] = pairs
    require(found == want, "incomplete network set")
    return sum(map(len, found.values()))


@dataclass(frozen=True)
class Card:
    refdes: str
    unit: int
    pins: tuple
    x: int
    y: int


def units(part):
    ordered_pins = sorted(part["pins"], key=ordered)
    return [tuple(ordered_pins[n : n + LIMIT]) for n in range(0, len(ordered_pins), LIMIT)]


def paginate(parts):
    def rank(key):
        prefix = re.match("[A-Z]+", key)[0]
        return PRIORITY.index(prefix), ordered(key)

    sheets = [[]]
    col, y = 0, 26
    for part in sorted(parts, key=rank):
        for unit, pins in enumerate(units(parts[part]), 1):
            if y + 3 * (len(pins) - 1) > 424:
                y = 26
                col += 1
            if col == WIDTH:
                sheets.append([])
                col = 0
            sheets[-1].append(Card(part, unit, pins, 19 + 80 * col, y))
            y += 3 * len(pins) + 3
    return sheets


def properties(device, name, x, y):
    return " ".join(
        [
            prop("Reference", device, x, y - 3),
            prop("Value", name, x, y, True),
            prop("Footprint", "", x, y, True),
            prop("Datasheet", "", x, y, True),
        ]
    )


def library(name, blocks):
    body = [f'(symbol "{name}" (pin_names hide) (in_bom no) (on_board no)', properties("U", name, 0, 0)]
    for unit, pins in enumerate(blocks, 1):
        body.extend(
            [
                f'(symbol "{name}_{unit}_1"',
                f"(rectangle (start {mm(-6)} {mm(1.25)}) (end {mm(6)} {mm(-1.25 - 3 * (len(pins) - 1))}) {STROKE} (fill (type background)))",
            ]
        )
        for j, pin in enumerate(pins):
            body.append(
                f'(pin passive line {at(14, -j * 3, 180)} (length 10.16) (name "~" (effects (font (size 1 1)))) (number "{pin}" (effects (font (size 1.1 1.1)))))'
            )
        body.append(")")
    return "\n".join(body) + ")"


def terminal(card, part, name, sheet):
    c = card
    key = "map/" + c.refdes + "/" + str(c.unit)
    body = [
        f'(symbol (lib_id "PinMap:{name}") {at(c.x, c.y)} (unit {c.unit}) (in_bom no) (on_board no) (dnp no) (uuid "{uid(key)}")',
        properties(c.refdes, name, c.x, c.y),
    ]
    for pin in c.pins:
        body.append(f'(pin "{pin}" (uuid "{uid(key + "/" + pin)}"))')
    hierarchy = "/" + uid("map") + "/" + uid("map/sheet/" + sheet)
    body.append(
        f'(instances (project "PinMap" (path "{hierarchy}" (reference "{c.refdes}") (unit {c.unit})))))'
    )
    body.append(note(key, c.x + 12, c.y - 3, part["footprint"], 1.1))
    for row, pin in enumerate(c.pins):
        name = part["pins"][pin]
        y = c.y + 3 * row
        body.append(
            f'(wire (pts (xy {mm(c.x + 14)} {mm(y)}) (xy {mm(c.x + 22)} {mm(y)})) {STROKE} (uuid "{uid(key + "/wire/" + pin)}"))'
        )
        body.append(
            f'(global_label "{name}" (shape passive) {at(c.x + 22, y)} (effects (font (size 1.1 1.1)) (justify left)) (uuid "{uid(key + "/net/" + pin)}"))'
        )
    return "\n".join(body)


def header(key):
    return [
        HEAD,
        f'(uuid "{uid(key)}") (paper "A1")',
        '(title_block (title "IceCube SMB  /  R6 terminal map") (rev "R6") (company "S44    STUDY ONLY") (comment 1 "Connectivity only   /   No hardware synchronisation"))',
    ]


def coverage(cards):
    def end(c, pin):
        return f"{c.refdes}.{pin}"

    return (
        end(cards[0], cards[0].pins[0]) + "   -   " + end(cards[-1], cards[-1].pins[-1]),
        sum(len(c.pins) for c in cards),
    )


def content(key, cards, parts, types, library):
    zone, count = coverage(cards)
    body = header("map/file/" + key)
    body.append("(lib_symbols")
    for k in sorted({types[c.refdes] for c in cards}):
        body.append(library[k].replace('(symbol "' + k + '"', '(symbol "PinMap:' + k + '"', 1))
    body += [
        ")",
        note(key + "a", 13, 13, "S44    /    " + key.upper(), 3.4),
        note(key + "b", 113, 13, zone, 2.55),
        note(key + "c", 340, 13, str(count) + "   TERMINALS", 2.25),
        note(key + "d", 513, 13, "R6     /     NO FUNCTIONAL SIGNOFF", 2.15),
    ]
    for card in cards:
        body.append(terminal(card, parts[card.refdes], types[card.refdes], key))
    body += [
        note(
            key + "e",
            13,
            436,
            "Reference and source land pattern above each group. Global labels connect matching names on all pages. Pin numbers follow the R6 board.",
            1.72,
        ),
        note(
            key + "f",
            13,
            443,
            "Pin types are neutral proxies. ANON labels retain individual unnamed nets. Excludes pads with no network, component values and manufacturing footprints.",
            1.72,
        ),
    ]
    return "\n".join(body) + "\n)\n"


def root(pages, parts):
    require(len(pages) <= 45, "index sheet capacity")
    body = header("map")
    body += [
        "(lib_symbols)",
        note("map-a", 14, 18, "S44     /     Complete terminal map", 4.8),
        note(
            "map-b",
            322,
            18,
            f"{len(parts):,} DEVICES        /        {len(expected(parts)):,} NETS        /        R6",
            3.35,
        ),
        note(
            "map-c",
            14,
            32,
            "Select a sheet below. Ranges are shown in reading order, by device group and pin number. Use Find for any wire name or reference.",
            2.24,
        ),
    ]
    for i, (key, cards) in enumerate(pages.items()):
        x, y = 15 + 127 * (i % 5), 51 + 40 * (i // 5)
        zone, count = coverage(cards)
        body += [
            f'(sheet (at {mm(x)} {mm(y)}) (size {mm(119)} {mm(26)}) {STROKE} (fill (color 0 0 0 0.0000)) (uuid "{uid("map/sheet/" + key)}") '
            + prop("Sheetname", key, x + 1, y - 2)
            + " "
            + prop("Sheetfile", key + ".kicad_sch", x + 1, y + 28)
            + f' (instances (project "PinMap" (path "/{uid("map")}" (page "{i + 2}")))))',
            note(key + "i", x + 5, y + 8, f"{i + 2:02}     /     {zone}", 2.03),
            note(key + "j", x + 5, y + 18, f"{count:,} pins     /     {len(cards)} symbol units", 1.75),
        ]
    body += [
        note(
            "map-d",
            15,
            416,
            "This is an editable index of conductor names and pin numbers extracted from board artwork. It does not specify behaviour, pin direction or a production BOM.",
            2.05,
        ),
        note(
            "map-e",
            15,
            426,
            "Check power domains, voltage limits, resets and timing against the device specifications. Use the separate signal book to inspect high-speed polarity and length.",
            2.05,
        ),
        note(
            "map-f",
            15,
            436,
            "ANONPART retains the original ID where a designator was missing. Unnamed nets are preserved separately, without assigning a function.",
            2.05,
        ),
        '(sheet_instances (path "/" (page "1")))',
    ]
    return "\n".join(body) + "\n)\n"


def emit(parts, folder):
    folder.mkdir()
    pages = {f"Map{i:02}": cards for i, cards in enumerate(paginate(parts), 1)}
    lib, bank, types = {}, {}, {}
    for device, part in sorted(parts.items()):
        patterns = tuple(units(part))
        if patterns not in bank:
            name = f"Group_{len(bank) + 1:03}"
            bank[patterns] = name
            lib[name] = library(name, patterns)
        types[device] = bank[patterns]
    files = {}

    def write(key, text):
        path = folder / key
        with path.open("x", encoding="utf-8", newline="\n") as f:
            f.write(text)
        files[key] = ref.digest(path)

    info = dict(
        meta=dict(filename="PinMap.kicad_pro", version=1),
        sheets=[[uid("map"), "Root"]] + [[uid("map/sheet/" + k), k] for k in pages],
    )
    write("PinMap.kicad_pro", json.dumps(info, indent=2) + "\n")
    write(
        "sym-lib-table",
        '(sym_lib_table (version 7) (lib (name "PinMap")(type "KiCad")(uri "$'
        + '{KIPRJMOD}/PinMap.kicad_sym")(options "")(descr "Passive pin map only")))\n',
    )
    write(
        "PinMap.kicad_sym",
        '(kicad_symbol_lib (version 20231120) (generator "S44")\n' + "\n".join(lib.values()) + "\n)\n",
    )
    write("PinMap.kicad_sch", root(pages, parts))
    for k, cards in pages.items():
        write(k + ".kicad_sch", content(k, cards, parts, types, lib))
    return dict(
        project=files, pages=len(pages) + 1, patterns=len(lib), units=sum(map(len, pages.values()))
    )


def check_erc(report, parts):
    pages = paginate(parts)
    paths = {"/"} | {f"/Map{i:02}/" for i in range(1, len(pages) + 1)}
    require(
        len(report["sheets"]) == len(paths)
        and {s["path"] for s in report["sheets"]} == paths
        and set(report["included_severities"]) == {"error", "warning", "exclusion"},
        "ERC scope",
    )
    expected_ids = {
        uid(f"map/{c.refdes}/{c.unit}/net/{pin}")
        for page in pages
        for c in page
        for pin in c.pins
        if parts[c.refdes]["pins"][pin].startswith("ANON_")
    }
    seen = set()
    for page in report["sheets"]:
        for v in page["violations"]:
            require(
                v["severity"] == "warning"
                and v["type"] == "global_label_dangling"
                and len(v["items"]) == 1,
                "unexpected ERC issue",
            )
            key = v["items"][0]["uuid"]
            require(key in expected_ids and key not in seen, "unexpected dangling label")
            seen.add(key)
    require(seen == expected_ids, "missing expected floating labels")
    return len(seen)


def fields(words):
    # KiCad plots 50 mil as 3.6 pt. Pin numbers are centred over their lines.
    result = defaultdict(list)
    for value, xc, top, left, right in words:
        if right - left < 80:
            result["pin", round(xc / 3.6) - 10, round((top + 3.84) / 3.6)].append(value)
        result["net", round((left - 1.17) / 3.6) - 22, round((top + 0.69) / 3.6)].append(value)
    return result


def legend(index, x, y, pin, net):
    require(
        index.get(("pin", x, y)) == [pin] and index.get(("net", x, y)) == [net],
        f"missing, switched or doubled PDF label at {x} {y} / {pin} {net}",
    )
    return True


def pdf_rows(pdf, parts):
    payload = subprocess.check_output(["pdftotext", "-bbox", pdf, "-"], timeout=300)
    output = ET.fromstring(payload)
    pages = output.findall(".//{*}page")
    plan = paginate(parts)
    require(len(pages) == 1 + len(plan), "missing PDF sheets")
    count = 0
    for page, cards in zip(pages[1:], plan, strict=True):

        def read(word):
            left = float(word.get("xMin"))
            right = float(word.get("xMax"))
            return word.text, (left + right) / 2, float(word.get("yMin")), left, right

        table = fields(read(w) for w in page.findall(".//{*}word"))
        for card in cards:
            for i, pin in enumerate(card.pins):
                count += legend(table, card.x, card.y + i * 3, pin, parts[card.refdes]["pins"][pin])
    return count


def validate(index, folder, tdx, parts, files):
    want = expected(parts)
    reference = ledger.read(ref.HERE / "evidence/model6.json")["roundtrip"]["evidence"]["nets.tdx"]
    require(
        ref.digest(tdx) == reference
        and all(ref.digest(folder / key) == sha for key, sha in files["project"].items()),
        "stale map or native connections",
    )
    size = check_tdx(tdx.read_text(), want)
    require(verify_xml((folder / "net.xml").read_bytes(), want) == size, "pin count mismatch")
    checks = ledger.read(folder / "erc.json")
    unassigned = check_erc(checks, parts)
    require(pdf_rows(folder / "PinMap.pdf", parts) == size, "unreadable pin legends")
    return dict(
        files,
        kicad=checks["kicad_version"],
        ledger=ref.digest(index),
        native=reference,
        scope="connectivity only, passive proxy pins, no functional ERC",
        devices=len(parts),
        nets=len(want),
        pins=size,
        verified_pdf_rows=size,
        excluded_no_net=153,
        unnamed_devices=sum(k.startswith("ANONPART") for k in parts),
        erc=dict(
            errors=0, warnings=unassigned, global_label_dangling=unassigned, matched_ids=unassigned
        ),
        release="BLOCKED",
    )


def check(index, folder, cli, tdx):
    parts = read(index)
    files = emit(parts, folder)
    cli = cli.resolve(strict=True)
    for key, args in [
        ("net.xml", ("export", "netlist", "--format", "kicadxml")),
        ("erc.json", ("erc", "--severity-all", "--format", "json")),
        ("PinMap.pdf", ("export", "pdf", "--exclude-pdf-property-popups")),
    ]:
        subprocess.run(
            [cli, "sch", *args, "-o", key, "PinMap.kicad_sch"], check=True, timeout=1800, cwd=folder
        )
    return validate(index, folder, tdx, parts, files)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for key in ("index", "folder", "cli", "tdx"):
        ap.add_argument(key, type=Path)
    args = ap.parse_args()
    result = check(**vars(args))
    save(args.folder / "pinmap.json", result)
    print(result["pages"], result["pins"], result["erc"])
