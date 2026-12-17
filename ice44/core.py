"""Trace the VDDC controller fan-out and winding chain from the pinned SMB drawings.

Drawing coordinates below use PDF points and apply only to the identified issue.
Connections are evidence of topology. They are not a claim about a populated board,
controller settings, winding polarity, load sharing, loop response or rated current.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass
import re
import subprocess
import xml.etree.ElementTree as ET

from . import reference as ref
from .geometry import require

RAIL = "XP0R8V_TH6_VDDC"
PREFIX = "VDD_CORE_S_"
VIN = "XP12R0V_" + RAIL + "_VIN_"
FIRST = PREFIX + "LC1A"
LAST = PREFIX + "16BLC"
CTRL = "PU2978"


@dataclass(frozen=True)
class Branch:
    key: str
    source: str
    resistor: str
    stage: str
    choke: str
    snubber_c: str
    snubber_r: str
    input_link: str
    output_link: str

    @property
    def number(self):
        return int(self.key[:-1])

    @property
    def bank(self):
        return int(self.key[-1] == "B")

    @property
    def pwm(self):
        return RAIL + "_PWM" + str(self.number)

    @property
    def leg(self):
        return self.pwm + "_" + self.key[-1]

    @property
    def phase(self):
        return RAIL + "_PHASE" + self.key

    @property
    def feed(self):
        return VIN + str(self.bank)


def words(pdf, page):
    data = subprocess.run(
        ["/usr/bin/pdftotext", "-f", str(page), "-l", str(page), "-bbox", pdf, "-"],
        check=True,
        capture_output=True,
        timeout=30,
    ).stdout
    return [
        (w.text, float(w.get("xMin")), float(w.get("yMin")))
        for w in ET.fromstring(data).iter()
        if w.tag.endswith("}word")
    ]


def one(rows, key):
    rows = list(rows)
    require(len(rows) == 1, f"ambiguous or missing {key} ({len(rows)})")
    return rows[0]


def supply(entries, expected):
    balls = [v for v in entries if re.fullmatch(r"[A-Z]{2}[1-9]\d{0,2}", v[0])]
    result = {}
    for label, x, y in entries:
        if m := re.fullmatch("VDDC_([1-9][0-9]*)", label):
            n = int(m[1])
            require(n not in result, "duplicate supply name")
            offset = -13 if n <= 100 or 201 <= n <= 300 or 401 <= n <= 481 else 26
            result[n] = one(
                (b for b, u, v in balls if abs(u - x - offset) < 2 and abs(v - y - 1) < 1.1), label
            )
    require(
        result.keys() == expected and len(set(result.values())) == len(result),
        "supply terminals changed",
    )
    return result


def output(entries, n):
    role = "PWM" + str(n)
    _, x, y = one((w for w in entries if w[0] == role), role)
    pin = one(
        (t for t, u, v in entries if 594 < u < 597 and abs(v - y) < 2 and t.isdecimal()), role + " pin"
    )
    require(
        1 <= n <= 16 and x < 594 and pin == str(15 - n if n <= 14 else 71 - n),
        "unexpected PWM assignment",
    )
    one(
        (t for t, u, v in entries if 598 < u < 605 and abs(v - y) < 1 and t == RAIL + "_" + role),
        role + " rail",
    )
    return pin


def unstuffed(entries, sw_y):
    result = []
    for pattern, dy, pitch in ((r"P?C\d+", 18, 3.3), (r"P?R\d+", 70, 11.1)):
        name, x, y = one(
            (
                w
                for w in entries
                if re.fullmatch(pattern, w[0]) and 400 < w[1] < 520 and abs(w[2] - sw_y - dy) < 4
            ),
            f"snubber {pattern} at {sw_y}",
        )
        one(
            (
                t
                for t, u, v in entries
                if t == "NO_ASSY=TRUE" and 6 < x - u < 14 and abs(y - v - pitch) < 1.8
            ),
            name,
        )
        result.append(name)
    return tuple(result)


def order(parts, first=FIRST, last=LAST):
    by_start = {b.input_link: b for b in parts}
    require(
        len(parts) == len(by_start) == len({b.key for b in parts}) == len({b.output_link for b in parts})
        and last not in by_start
        and first != last,
        "duplicate coupling node",
    )
    walk = []
    while first != last:
        require(first in by_start, "disconnected or cyclic chain")
        b = by_start.pop(first)
        walk.append(b.key)
        first = b.output_link
    require(not by_start, "unreached winding")
    return walk


def endpoints(legs):
    """Explicit pin projection. Include the two series-chain ends. No hidden internal nets."""
    wanted = defaultdict(set)

    def put(name, part, pins):
        wanted[name].update(part + "." + str(p) for p in pins)

    for r in legs:
        put(r.pwm, CTRL, [r.source])
        put(r.pwm, r.resistor, [1])
        put(r.leg, r.resistor, [2])
        put(r.leg, r.stage, [28])
        put(r.feed, r.stage, [2, 3, 4, 23, 24, 25])
        put("SG", r.stage, [6, 7, 8, 9, 18, 19, 20, 21, 22, 33])
        switch = r.phase + "_SW"
        aux = r.phase + "_SNB"
        put(switch, r.stage, range(10, 18))
        put(switch, r.choke, [1])
        put(switch, r.snubber_c, [1])
        put(aux, r.snubber_c, [2])
        put(aux, r.snubber_r, [1])
        put("SG", r.snubber_r, [2])
        put(r.input_link, r.choke, [2])
        put(r.output_link, r.choke, [3])
        put(RAIL, r.choke, [4])
    for name, part in [(FIRST, "PL3045"), (LAST, "PL3224")]:
        put(name, part, [2])
        put("SG", part, [1])
    for bank, part in enumerate(("PL3037", "PL1560")):
        put("XP12R0V", part, [1])
        put(VIN + str(bank), part, [2])
    require(
        len(set.union(*wanted.values())) == sum(map(len, wanted.values())), "terminal on multiple nets"
    )
    return dict(wanted)


def match(wanted, found):
    shared = {"SG", RAIL, "XP12R0V", VIN + "0", VIN + "1"}
    for net, pins in wanted.items():
        require(
            net in found and (pins <= found[net] if net in shared else pins == found[net]),
            "incorrect net " + net,
        )


def phase(words, number, bank, src):
    k = str(number) + bank
    name = RAIL + "_PWM" + str(number)

    def token(key):
        return one((w for w in words if w[0] == key), key)[1:]

    pwm_x, pwm_y = token(name + "_" + bank)
    sw_x, sw_y = token(RAIL + "_PHASE" + k + "_SW")

    def pick(pattern, x0, x1, y, tol):
        return one(
            (w for w in words if re.fullmatch(pattern, w[0]) and x0 < w[1] < x1 and abs(w[2] - y) < tol),
            k + " " + pattern,
        )

    pick(name, 60, pwm_x - 45, pwm_y, 1.5)
    resistor = pick(r"PR\d+", pwm_x - 70, pwm_x - 28, pwm_y, 2)[0]
    pick("0OHM", pwm_x - 32, pwm_x, pwm_y, 2)
    stage = pick(r"PU\d+", sw_x - 120, sw_x, sw_y - 31.5, 3)[0]
    pick(VIN + str(int(bank == "B")), 15, sw_x, sw_y - 15, 6)
    choke, cx, cy = pick(r"PL\d+", 520, 630, sw_y - 7, 6)
    pick(RAIL, 690, 800, sw_y - 20, 16)
    left = pick(PREFIX + r"\w+", cx - 95, cx, cy + 22, 5)[0]
    right = pick(PREFIX + r"\w+", cx, cx + 105, cy + 22, 5)[0]
    cap, res = unstuffed(words, sw_y)
    return Branch(k, src, resistor, stage, choke, cap, res, left, right)


def read(pdf):
    require(ref.digest(pdf) == ref.INPUTS["icesmb.pdf"], "wrong drawing")
    data = words(pdf, 146)
    require(
        sum(t == RAIL for t, _, _ in data) == 6 and any(t == "U1" for t, _, _ in data), "wrong U1 rail"
    )
    sites = supply(data, set(range(1, 562)))
    ctrl = words(pdf, 79)
    require(any(t == CTRL for t, _, _ in ctrl), "wrong controller")
    branches = []
    for number in range(1, 17):
        pin = output(ctrl, number)
        items = words(pdf, 79 + number)
        for bank in "AB":
            branches.append(phase(items, number, bank, pin))
        if number in (1, 16):
            for part in ["PL3045", "PL3037", "PL1560"] if number == 1 else ["PL3224"]:
                one((t for t, _, _ in items if t == part), part)
    require(
        len({p for b in branches for p in (b.choke, b.stage, b.resistor, b.snubber_r, b.snubber_c)})
        == 160,
        "merged branches",
    )
    order(branches)
    return branches, sites


def assembly(leg, bills):
    for component, code in [
        (leg.stage, "G222-10507-01"),
        (leg.choke, "G310-00111-01"),
        (leg.resistor, "G155-100R0-J0"),
    ]:
        require(bills.get(component) == (code, code), "power BOM revision conflict " + component)
    require(leg.snubber_c not in bills and leg.snubber_r not in bills, "assembly exception in BOM")


def native(projected, lines):
    wanted = {pin: name for name, group in projected.items() for pin in group}
    counts = Counter()
    wired = defaultdict(set)
    for line in lines:
        parts = line.split()
        if not parts or parts[0] != "conn":
            continue
        _, net, part, pin = parts
        key = part + "." + pin
        if key in wanted:
            require(wanted[key] == net, "pin attached to wrong net")
            counts[key] += 1
        if net in projected:
            wired[net].add(key)
    require(counts == Counter(wanted.keys()), "native export misses or repeats terminal")
    match(projected, wired)
    return wired


def bypass(edges, owners, xy, balls, caps):
    """Search bottom-side pads, local lines and planes, then one via to a top ball.

    Prefer a pad-to-via touch over any route via a plane. Rank equally short paths
    by XY offset. This is a contact witness, not a path length or a current model.
    """
    from math import dist

    underside = defaultdict(set)
    topside = defaultdict(set)
    for a, b, layer in edges:
        require(a != b and owners[a] == owners[b] and layer in (1, 44), "wrong rail or face")
        if layer == 44:
            underside[a].add(b)
            underside[b].add(a)
        else:
            if a.startswith("V") and b in balls:
                topside[a].add(b)
            if b.startswith("V") and a in balls:
                topside[b].add(a)
    proof = {}
    for pad in caps:
        queue = {pad: [pad]}
        seen = {pad}
        for _ in range(3):
            hits = []
            nxt = {}
            for here, steps in sorted(queue.items()):
                for other in sorted(underside[here] - seen):
                    if other.startswith("V"):
                        for ball in sorted(topside[other]):
                            hits.append((dist(xy[pad], xy[other]), other, ball, steps + [other, ball]))
                    elif other.startswith(("A", "W")):
                        nxt.setdefault(other, steps + [other])
            if hits:
                gap, via, ball, path = min(hits)
                proof[pad] = dict(
                    direct=len(path) == 3,
                    path=path,
                    offset_mm=round(gap, 9),
                    alternatives=len(hits),
                    ball=balls[ball],
                    via=via,
                )
                break
            seen.update(nxt)
            queue = nxt
        require(pad in proof, "no bottom-to-ball witness " + pad)
    return proof


def bypasses(db, graph, labels, bom):
    """Independent of the signal traces. Bind the bottom parts by land pattern, not prefix."""
    from . import reference as ref

    owners = {}
    top = {}
    pins = {}
    ids = {n for (n,) in db.execute("SELECT id FROM nets WHERE name IN(?, 'SG')", (RAIL,))}
    require(len(ids) == 2, "unresolved ground or supply")
    for k, net, lo, hi, pin in graph.execute(
        "SELECT k,net,first,last,pin FROM node WHERE net IN (?,?)", tuple(sorted(ids))
    ):
        owners[k] = int(net)
        if pin:
            if pin.startswith("U1."):
                require(lo == hi == 1, "wrong ball side")
                top[k] = pin
            pins[pin] = k
    edges = [
        (a, b, z)
        for a, b, z in graph.execute("SELECT a,b,layer FROM joins WHERE layer IN (1,44)")
        if a in owners or b in owners
    ]
    contacts = {}
    xy = {}
    for (
        part,
        k,
        leg,
        name,
        x,
        y,
        side,
    ) in db.execute("""SELECT c.refdes, p.id,p.label,n.name,q.x_mm,q.y_mm,q.side
       FROM pins p JOIN components c ON p.part=c.id JOIN pin_xy q ON q.id=p.id JOIN nets n ON n.id=p.net
       WHERE c.footprint='C0402_BGA_MOONSTONE' ORDER BY p.id"""):
        if part in labels:
            key = "P" + str(k)
            require(
                side == 1
                and pins.get(leg) == key
                and name in (RAIL, "SG")
                and name not in contacts.get(part, {}),
                "unexpected core capacitor land",
            )
            contacts.setdefault(part, {})[name] = [leg, key]
            xy[key] = (x, y)
    require(len(contacts) == 560 and len(xy) == 1120, "wrong decoupling bank")
    starts = list(xy)
    for i, x, y in db.execute("SELECT id,x,y FROM vias"):
        key = "V" + str(i)
        if key in owners:
            xy[key] = (x * ref.UNIT, y * ref.UNIT)
    paths = bypass(edges, owners, xy, top, starts)
    detail = {}
    for part, fields in sorted(contacts.items()):
        entry = {}
        for net, (pin, k) in fields.items():
            require(pins[paths[k]["ball"]] == paths[k]["path"][-1], "wrong ball")
            entry[net] = dict(paths[k], pin=pin, xy_mm=list(xy[k]))
        detail[part] = dict(supply=entry[RAIL], ground=entry["SG"], part=bom[part][0])
    return detail


def validate_chain(seq):
    expected = [f"{i}{side}" for side in "AB" for start in (1, 2) for i in range(start, 17, 2)]
    require(seq == expected, "coupling order changed")
    return [seq[i - 1] + "–" + seq[i] for i in (8, 16, 24)]


def check_output(sites, caps, chokes, probes, supply_pins, ground):
    want = {"U1." + ball for ball in sites.values()}
    want.update(part + ".4" for part in chokes)
    want.update(part + ".1" for part in probes)
    for name, side in caps.items():
        want.add(f"{name}.{side}")
        require(side in (1, 2) and f"{name}.{3 - side}" in ground, "wrong capacitor return " + name)
    require(
        want == supply_pins and len(want) == sum(map(len, (sites, chokes, probes, caps))),
        "load rail mismatch",
    )


def capacitors(db, bills, wired):
    parts = {p.split(".")[0]: int(p[-1]) for p in wired if re.fullmatch(r"P?C\d+\.[12]", p)}
    require(
        len(parts) == 760
        and all(p in bills and bills[p][0] == bills[p][1] and bills[p][0] for p in parts),
        "supply capacitor BOM or count",
    )
    sources = {}
    for page, body in db.execute("SELECT page,body FROM pages WHERE doc='icesmb.pdf' ORDER BY page"):
        found = set(re.findall(r"\bP?C[0-9]+\b", body)) & parts.keys()
        if found:
            require(not found.intersection(sources), "repeated supply cap")
            sources.update({p: page for p in sorted(found)})
        if page == 79:
            require(
                all(key in re.findall(r"\bPR[0-9]+\b", body) for key in ("PR2980", "PR2982", "PR2939")),
                "unaccounted supply tap",
            )
    require(
        sources.keys() == parts.keys()
        and Counter(sources.values())
        == {**dict.fromkeys(range(80, 95), 10), 95: 50, 151: 320, 152: 240},
        "supply page or count changed",
    )
    return parts, sources


def crosscheck(db, graph, tdx, legs, sites):
    raw = endpoints(legs)
    require(len(raw) == 150 and sum(map(len, raw.values())) == 1144, "changed stage pin projection")
    bills = {name: (a, b) for name, a, b in db.execute("SELECT * FROM bom")}
    for b in legs:
        assembly(b, bills)
    for part, code in [
        (CTRL, "R4118-H0015-02"),
        ("PL3045", "G190-00245-01"),
        ("PL3224", "G190-00245-01"),
        ("PL3037", "G190-10433-01"),
        ("PL1560", "G190-10433-01"),
    ]:
        require(bills.get(part) == (code, code), "wrong choke or controller option")
    found = native(raw, tdx.read_text().splitlines())
    audited = defaultdict(set)
    for name, part in db.execute(
        "SELECT n.name,p.label FROM pins p JOIN nets n ON p.net=n.id ORDER BY p.id"
    ):
        if name in raw:
            audited[name].add(part)
    match(raw, audited)
    # Native names can disambiguate shared J/ME objects. Verify all projected
    # contacts, then demand an exact set on the entire output.
    measured = defaultdict(set)
    for name, pin, groups, other in graph.execute("""SELECT n.name,b.pin,n.groups_with_pins,n.other
         FROM node b JOIN nets n ON b.net=n.id WHERE b.k LIKE 'P%'"""):
        if name in raw:
            require(groups == 1 and not other, "disconnected copper " + name)
            measured[name].add(pin)
    match(raw, measured)
    caps, source = capacitors(db, bills, audited[RAIL])
    chokes = {b.choke for b in legs}
    for pins in [audited, measured, found]:
        check_output(sites, caps, chokes, {"PR2939", "PR2980", "PR2982"}, pins[RAIL], pins["SG"])
    paths = bypasses(db, graph, caps, bills)
    for name, v in paths.items():
        v["page"] = source[name]
    return paths, source, Counter(bills[k][0] for k in caps)


def analyze(pdf, index, contacts, tdx, dest):
    from contextlib import closing
    from dataclasses import asdict
    import sqlite3
    from . import trace, ledger
    from .compare import save

    proof = trace.record(12)
    model = ledger.read(ref.HERE / "evidence/model12.json")
    require(
        proof["source"] == model["source"]
        and ref.digest(tdx) == model["roundtrip"]["evidence"]["nets.tdx"],
        "unregistered power model",
    )
    _, uri = ledger.registered(index, "R6")
    legs, sites = read(pdf)
    sequence = order(legs)
    transitions = validate_chain(sequence)
    with (
        closing(sqlite3.connect(uri, uri=True)) as db,
        closing(sqlite3.connect(trace.checked(contacts, 12), uri=True)) as graph,
    ):
        db.execute("PRAGMA trusted_schema=OFF")
        graph.execute("PRAGMA trusted_schema=OFF")
        paths, source, codes = crosscheck(db, graph, tdx, legs, sites)
    dest.mkdir()
    save(
        dest / "detail.json",
        dict(
            sites=sites,
            branches=[asdict(r) for r in legs],
            series=sequence,
            paths=paths,
            source=model["source"],
            capacitors=source,
            release="BLOCKED",
        ),
    )
    direct = {k: sum(v[k]["direct"] for v in paths.values()) for k in ("supply", "ground")}
    missing = {
        k: {name: r[name]["path"] for name in direct if not r[name]["direct"]}
        for k, r in paths.items()
        if not all(r[name]["direct"] for name in direct)
    }
    two = len(paths) - len(missing)
    shared = {p["supply"]["ball"] for p in paths.values() if p["supply"]["direct"]}
    unchecked = sorted({"U1." + v for v in sites.values()} - shared)
    result = dict(
        model=model["revision"],
        source=model["source"],
        ledger=ref.digest(index),
        native=ref.digest(tdx),
        graph=proof["graph"],
        schematic=ref.INPUTS["icesmb.pdf"],
        drawing_pages=[*range(79, 96), 146, 151, 152],
        rail=RAIL,
        controller=CTRL,
        control_outputs=16,
        branches=len(legs),
        chokes=len(legs),
        links=len(legs) + 1,
        checkpoints=transitions,
        excluded_snubber_parts=2 * len(legs),
        projection_nets=len(endpoints(legs)),
        projection_pins=sum(map(len, endpoints(legs).values())),
        output_pins=len(sites) + len(legs) + len(source) + 3,
        balls=len(sites),
        capacitors=len(source),
        cap_codes=dict(codes),
        under_bga=len(paths),
        direct=direct,
        both_direct=two,
        indirect=missing,
        without_direct_cap=unchecked,
        details=ref.digest(dest / "detail.json"),
        electrical_signoff=False,
        population_verified=False,
        release="BLOCKED",
    )
    save(dest / "core.json", result)
    return result


def checked(path):
    from . import ledger

    proof = ledger.read(ref.HERE / "evidence/core.json")
    model = ledger.read(ref.HERE / "evidence/model12.json")
    require(
        ref.digest(path) == proof["details"]
        and model["source"] == proof["source"]
        and proof["release"] == "BLOCKED"
        and not proof["electrical_signoff"]
        and not proof["population_verified"],
        "unverified core paths",
    )
    data = ledger.read(path)
    require(
        data["release"] == "BLOCKED"
        and data["source"] == proof["source"]
        and len(data["branches"]) == 32
        and len(data["sites"]) == 561
        and len(data["paths"]) == 560,
        "invalid power diagram",
    )
    require(data["series"] == order([Branch(**r) for r in data["branches"]]), "wrong sequence")
    validate_chain(data["series"])
    return data


if __name__ == "__main__":
    from pathlib import Path
    import argparse

    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("pdf", "index", "contacts", "tdx", "dest"):
        ap.add_argument(name, type=Path)
    print(analyze(**vars(ap.parse_args())))
