"""Private review aid for the 655 singletons. Read the printed symbol, never waive ERC."""

import argparse
from collections import Counter, defaultdict
import json
from dataclasses import dataclass
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET

from . import pinmap, reference as ref
from .compare import save
from .geometry import require


@dataclass(frozen=True)
class Word:
    page: int
    t: str
    x: float
    y: float
    x1: float
    y1: float

    def size(self, expected):
        return abs(self.y1 - self.y - expected) < 0.03


def words(pdf):
    require(ref.digest(pdf) == ref.INPUTS["icesmb.pdf"], "wrong schematic edition")
    body = subprocess.check_output(["pdftotext", "-bbox", str(pdf.resolve()), "-"], timeout=120)
    sheets = ET.fromstring(body).findall(".//{*}page")
    require(len(sheets) == 178, "missing sheets")
    return {
        n: [
            Word(n, w.text or "", *(float(w.get(k)) for k in ("xMin", "yMin", "xMax", "yMax")))
            for w in sheet.findall("{*}word")
        ]
        for n, sheet in enumerate(sheets, 1)
    }


def inside(page, number, side):
    """Filter on baseline, glyph size, and direction into the symbol. Units are PDF points."""
    require(side in ("left", "right"), "unknown pin direction")
    found = [
        w
        for w in page
        if number.page == w.page
        and w.size(4.315)
        and 0.1 < number.y - w.y < 1.4
        and 5.9 < (w.x - number.x1 if side == "left" else number.x - w.x1) < 8
    ]
    require(len(found) == 1, f"ambiguous legend on page {number.page}, pad {number.t}")
    return found[0]


def category(pin, text):
    if text is None:
        return "symbol"
    if text == pin:
        return "number"
    if re.fullmatch(r"N/?C|DNU\d+", text):
        return "explicit"
    return "legend"


# Edition-specific symbol templates. Part code, right column offsets in PDF points
# and depth from reference baseline. Left numbers align at their right edge.
WINDOWS = {
    "G227-00165-01": ((107, 117, 133), 309),
    "G241-10033-01": ((107, 117), 248),
    "R4118-CN001-01": ((34,), 272),
    "G222-10507-01": ((), 108),
    "G222-00253-01": ((107,), 99),
    "G221-10358-01": ((65.5,), 72),
    "G247-00199-01": ((76,), 192),
    "G247-00200-01": ((76,), 192),
    "G247-00152-01": ((55,), 155),
    "G222-10540-01": ((68,), 155),
    "G229-10069-01": ((50,), 15),
    "G350-00141-01": ((), 13),
    "G350-10136-01": ((), 13),
    "G200-10686-01": ((), 20),
}
SHEETS = {"U1": (128, 129, 130), "U2": (108, 109), "J1": (172, 174), "Q139": (8,)}


def identify(pages, names):
    by_name = defaultdict(list)
    for page, items in pages.items():
        keys = [a for a in items if a.t in WINDOWS and a.size(4.315)]
        for anchor in items:
            name = anchor.t
            if name not in names or page not in SHEETS.get(name, (page,)) or not anchor.size(4.315):
                continue
            if name == "Q139":
                # Two units on sheet 8. Only the second has pads 3, 4 and 5.
                if any(
                    w.t == "2" and abs(w.x - anchor.x - 14) < 0.4 and abs(w.y - anchor.y - 43) < 0.4
                    for w in items
                ) and any(
                    w.t == "DMN33D8LDW-7"
                    and abs(w.x - anchor.x + 4) < 0.4
                    and abs(w.y - anchor.y - 4) < 0.4
                    for w in items
                ):
                    by_name[name].append((anchor, None, items))
                continue
            for entry in keys:
                if abs(entry.x - anchor.x) < 0.25 and 5 < anchor.y - entry.y < 5.4:
                    by_name[name].append((anchor, entry.t, items))
    return by_name


def ports(anchor, code, items, pin):
    for w in items:
        if w.t != pin or not w.size(2.277):
            continue
        dy = w.y - anchor.y
        if code is None:
            dx, y = {"3": (43.4, 18.1), "4": (43.4, 41.5), "5": (-3.5, 28.4)}[pin]
            if abs(dy - y) < 0.35 and abs(w.x - anchor.x - dx) < 0.35:
                yield w, None
            continue
        offsets, depth = WINDOWS[code]
        if 6 < dy < depth:
            if abs(w.x1 - anchor.x + 8.8) < 0.5:
                yield w, "left"
            elif any(abs(w.x - anchor.x - dx) < 0.5 for dx in offsets):
                yield w, "right"


def pair(index, name, pin, footprint):
    if name.startswith("ANONPART"):
        require((footprint, pin) == ("FID040", "1"), "unknown placeholder")
        return dict(type="placeholder", page=None, point=None, text=None)
    hits = [
        (items, w, side)
        for anchor, code, items in index.get(name, ())
        for w, side in ports(anchor, code, items, pin)
    ]
    require(len(hits) == 1, f"ambiguous terminal {name}.{pin}")
    items, number, side = hits[0]
    text = inside(items, number, side).t if side else None
    require(text is None or (text and text[0] not in "=+-@"), "untrusted legend")
    return dict(
        type=category(pin, text),
        page=number.page,
        point=[round(number.x, 2), round(number.y, 2)],
        text=text,
    )


def check(pdf, index):
    pages = words(pdf)
    parts = pinmap.read(index)
    todo = {}
    for key, nodes in pinmap.expected(parts).items():
        if key.startswith("ANON_"):
            require(len(nodes) == 1, "not a singleton")
            (todo[key],) = nodes
    anchors = identify(pages, {name for name, pin in todo.values()})
    seen = set()
    result = {}
    for key, (name, pin) in todo.items():
        record = pair(anchors, name, pin, parts[name]["footprint"])
        if record["point"]:
            address = (record["page"], *record["point"])
            require(address not in seen, "reused printed pin number")
            seen.add(address)
        result[key] = dict(record, terminal=name + "." + pin, status="REVIEW")
    require(len(result) == 655 and len(seen) == 645, "different anonymous net coverage")
    return dict(
        labels=result,
        counts=dict(Counter(r["type"] for r in result.values())),
        schematic=ref.digest(pdf),
        ledger=ref.digest(index),
        release="BLOCKED",
    )


REGISTER = "377fc7de55130e166a45cda95bc2ad036b7e7c4cced42e01bfac0e71e04f58c4"


def registry(root=ref.HERE):
    path = root / "evidence/checklist.json"
    require(path.is_file() and ref.digest(path) == REGISTER, "no verified pin label register")
    return json.loads(path.read_bytes())


def read(path, root=ref.HERE):
    manifest = registry(root)
    survey = manifest["surveyed"]
    require(ref.digest(path) == survey["labels_sha256"], "unregistered pin label map")
    data = json.loads(path.read_bytes())
    require(
        data["schematic"] == survey["source"] == ref.INPUTS["icesmb.pdf"]
        and data["ledger"] == survey["ledger"]
        and data["release"] == "BLOCKED"
        and len(data["labels"]) == manifest["labels"],
        "different pin label source",
    )
    return data["labels"]


def lookup(path, term, root=ref.HERE):
    q = term.strip().upper()
    matches = [
        dict(row, net=k, release="BLOCKED")
        for k, row in read(path, root).items()
        if q in (k, row["terminal"])
    ]
    require(len(matches) == 1, "use an exact singleton terminal or ANON_ number")
    return matches[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("schematic", "ledger", "private_output"):
        parser.add_argument(k, type=Path)
    args = parser.parse_args()
    data = check(args.schematic, args.ledger)
    save(args.private_output, data)
    print(data["counts"])


if __name__ == "__main__":
    main()
