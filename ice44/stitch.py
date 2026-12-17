"""One optional S44-R7 exercise change. Reinforce the observed U1.E99 SG overlap."""

import argparse
from contextlib import closing
from math import dist, sqrt
from pathlib import Path
import sqlite3

from . import assembly, continuity, guided, layout, ledger, native, necks, reference as ref
from . import refined, roundtrip, viafaces
from .compare import rows, save
from .geometry import require

PIN = "P225077"
VIA = "V1077872"
KEY = "W_R7_E99"
LINE = 2000001
WIDTH = 0.1524


def circles(a, b, d):
    require(a > 0 and b > 0 and abs(a - b) < d < a + b, "expected intersecting circles")
    offset = (d * d + a * a - b * b) / (2 * d)
    require(0 < offset < d, "overlap not at the neck")
    return dict(
        overlap_mm=round(a + b - d, 9), common_chord_mm=round(2 * sqrt(a * a - offset * offset), 9)
    )


def line(p, v):
    require(0 < dist(p, v) < 0.5, "unsupported length")
    x, y, u, w = map(layout.mm, (*p, *v))
    return (
        f"ha:line.{LINE} {{ x1={y}; y1={x}; x2={w}; y2={u}; thickness={layout.mm(WIDTH)}; "
        "clearance=0mm; ha:flags { clearline=0; } ha:attributes { s44_net=SG; s44_source=E99; } }\n"
    )


def apply(stream, extra):
    meta = placed = False
    for row in stream:
        start = roundtrip.START.search(row, 0, 120)
        require(not start or start[2] != str(LINE), "object id occupied")
        if row.startswith("ha:meta "):
            require(not meta and "title={S44-R6 |" in row, "unexpected predecessor")
            row = row.replace("S44-R6 |", "S44-R7 |")
            meta = True
        yield row
        if row.startswith("ha:Cu01_TOP {"):
            require(meta and not placed and "li:objects {" in row, "missing first copper")
            yield extra
            placed = True
    require(placed, "missing placement")


def sites(verified):
    folder = verified / "tables"
    (pad,) = [r for r in assembly.pins(folder) if "P" + r[0] == PIN]
    (hole,) = [r for r in assembly.holes(folder) if "V" + r[0] == VIA]
    key, part, n, label, xy, side, angle, code, *_ = pad
    k, net, x, y, a, b, d, w, *_ = hole
    require(
        n == net
        and label == "U1.E99"
        and not side
        and code[-3:] == (2, 1968, 1968)
        and (a, b, d, w) == (1, 26, 500, 1500),
        "unverified contact sizes",
    )
    p, v = [[round(t * ref.UNIT, 6) for t in pos] for pos in (xy, (x, y))]
    return p, v


def attach(mesh, p, v):
    import shapely as sh

    segment = sh.LineString([p, v])
    zone = segment.buffer(WIDTH / 2, quad_segs=16)
    owners = mesh.members[PIN][0]
    require(
        KEY not in mesh.members
        and mesh.names[owners] == "SG"
        and mesh.members[VIA][0] == owners
        and mesh.members[PIN][3] == "U1.E99",
        "not the intended SG path",
    )
    shapes = {k: g for k, g in mesh.faces[1]}
    require(shapes[PIN].covers(sh.Point(p)) and shapes[VIA].covers(sh.Point(v)), "missed centre")
    ids = list(shapes)
    index = sh.STRtree(list(shapes.values()))
    touches = {ids[i] for i in index.query(zone, predicate="intersects")}
    require(touches == {PIN, VIA}, "unexpected same or other net on patch")

    def nearest(candidates):
        return min((segment.distance(shapes[k]) - WIDTH / 2, k) for k in candidates)

    nearby = [
        ids[i] for i in index.query(segment.buffer(2).envelope) if mesh.members[ids[i]][0] != owners
    ]
    gap, k = nearest(nearby)
    require(gap > guided.RULES["bloat"] + 0.01 and gap < 1.9, "patch clearance")
    fast = ref.expected()
    signals = [k for k in nearby if mesh.names[mesh.members[k][0]] in fast]
    fgap = nearest(signals)[0] if signals else None
    check = circles(
        (shapes[PIN].bounds[2] - shapes[PIN].bounds[0]) / 2,
        (shapes[VIA].bounds[2] - shapes[VIA].bounds[0]) / 2,
        dist(p, v),
    )
    mesh.add(KEY, owners, 1, 1, zone)
    return dict(
        check,
        site="U1.E99",
        named_net="SG",
        via=VIA,
        layer=1,
        width_mm=WIDTH,
        common_chord_after_mm=max(WIDTH, check["common_chord_mm"]),
        added_length_mm=round(dist(p, v), 9),
        nearest_foreign_mm=round(gap, 9),
        closest_type=k[0],
        nearby_tsc_mm=round(fgap, 9) if fgap is not None else None,
    )


def prior(verified, graph, study, profile=False):
    record = ledger.read(ref.HERE / "evidence" / ("necks-profile.json" if profile else "necks.json"))
    path = study / "separated.json"
    require(
        record["graph"] == ref.digest(graph)
        and record["details"] == ref.digest(path)
        and record["markers_covered"] == 1595
        and record["markers_uncovered"] == 0,
        "wrong study",
    )
    results = ledger.read(path)
    require(
        set(results["pin_groups"]) == {"SG"}
        and results["pin_groups"]["SG"][PIN] == ["U1.E99"]
        and [PIN, VIA, 1] in results["removed"],
        "unexpected separation",
    )
    uri = graph.resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        require(
            db.execute("SELECT a,b,layer FROM joins WHERE a=? OR b=?", (PIN, PIN)).fetchall()
            == [(PIN, VIA, 1)],
            "not a single point of contact",
        )
    return record


def artwork(verified, source, output):
    ref.checked_tables(verified)
    info = ledger.read(ref.HERE / "evidence/model6.json")
    require(ref.digest(source) == info["source"], "only immutable R6")
    p, v = sites(verified)
    output.mkdir()
    target = output / "S44-R7.lht"
    with source.open(encoding="ascii") as f, target.open("x", encoding="ascii") as out:
        out.writelines(apply(f, line(p, v)))
    info.pop("roundtrip")
    info["layers"][0]["reinforcement_lines"] = 1
    info.update(predecessor=info["source"], source=ref.digest(target), revision="S44-R7")
    save(output / "model.json", info)
    return info


def editor(verified, output, eda, revision=7):
    require(revision in (7, 8, 9, 10, 11, 12), "unknown study")
    board = output / f"S44-R{revision}.lht"
    if revision in (8, 9, 10, 11, 12):
        require(
            ref.digest(board)
            == ledger.read(
                ref.HERE
                / (
                    "evidence/"
                    + {8: "pcie", 9: "widen", 10: "balance", 11: "islands", 12: "omissions"}[revision]
                    + ".json"
                )
            )["source"],
            "wrong experiment draft",
        )
    saved = output / "native"
    native.execute(eda, board, saved, None, 7200)
    report = roundtrip.check_context(verified, output, refined=True, candidate=True)
    expected = ledger.read(ref.HERE / "evidence/model6.json")["roundtrip"]
    for k in ("nets.tdx", "stackup.tdx"):
        require(report["roundtrip"]["evidence"][k] == expected["evidence"][k], "nets or stack changed")
    prototypes = roundtrip.check_prototypes(board, saved / "roundtrip.lht")
    require(
        prototypes["fingerprint"] == ledger.read(ref.HERE / "evidence/prototypes6.json")["fingerprint"],
        "changed prototype",
    )
    report["verified_prototypes"] = prototypes
    require(
        report["revision"] == f"S44-R{revision}" and report["source"] == ref.digest(board), "wrong draft"
    )
    save(output / f"model{revision}.json", report)
    return report


def same_edges(computed, stored):
    return [list(row) for row in computed] == stored


def check(verified, guide, faces, graph, study, board, output, profile=False):
    """Require an exact two-edge addition, including after eroding the updated drawing."""
    record = prior(verified, graph, study, profile)
    require(ledger.guide_check(guide) == "R6", "wrong TSC model")
    model = refined.model(verified, guide, faces, True)
    source = ledger.read(board / "model.json")
    require(
        source["revision"] == "S44-R7"
        and ref.digest(board / "S44-R7.lht") == source["source"]
        and source["predecessor"] == ledger.read(ref.HERE / "evidence/model6.json")["source"],
        "wrong R7 drawing",
    )
    p, v = sites(verified)
    with (board / "S44-R7.lht").open() as f:
        require(sum(1 for row in f if row == line(p, v)) == 1, "missing E99")
    mesh = continuity.read(verified, guide, model)
    if profile:
        marks = {
            k: (absent, x * ref.UNIT, y * ref.UNIT, d * ref.UNIT)
            for k, n, code, x, y, a, b, d, w, absent in viafaces.apertures(verified / "tables")
            if absent
        }
        require(viafaces.replace(mesh, marks) == 94360, "profile mismatch")
    local = attach(mesh, p, v)
    require(
        local["overlap_mm"] == 0.011647587 and local["common_chord_mm"] == 0.099648579,
        "wrong disk model",
    )
    mesh.solve()
    require(not mesh.conflicts, "new cross-net contact")
    old_uri = graph.resolve().as_uri() + "?mode=ro&immutable=1"
    extras = {(PIN, KEY, 1), (VIA, KEY, 1)}
    with closing(sqlite3.connect(old_uri, uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        before = set(db.execute("SELECT a,b,layer FROM joins"))
        require(
            before | extras == set(mesh.bridges) and before.isdisjoint(extras),
            "unexpected contact change",
        )
    output.mkdir()
    result = continuity.summary(mesh)
    require(result["joined"] == 5182 and result["tsc_joined"] == 2048, "missing original connection")
    dest = output / "contacts.sqlite"
    continuity.export(mesh, dest, candidate=True, corrected=True)
    with closing(sqlite3.connect(dest)) as db, db:
        db.execute("INSERT INTO sources VALUES (?,?)", ("S44-R7.lht", source["source"]))
    anchors = {"P" + k for k, code, *dims in rows(verified / "tables", "pads") if code == "S001X001-NSM"}
    reduced, delta = necks.offset(mesh, guided.RULES["shrink"] / 2, anchors=anchors)
    report, details = necks.findings(mesh, reduced, delta, dest)
    require(
        not report["separated_nets"]
        and report["markers_covered"] == 1595
        and report["summary"]["joined"] == 5182
        and not report["affected_tsc"]
        and report["removed"] == record["removed"]
        and extras <= set(reduced.bridges)
        and same_edges(details["removed"], ledger.read(study / "separated.json")["removed"]),
        "not robust in this test",
    )
    save(output / "separated.json", details)
    summary = dict(
        model="S44-R7",
        source=source["source"],
        basis=source["predecessor"],
        local=local,
        mode=record["mode"],
        added_joins=2,
        graph=ref.digest(dest),
        controlled_graph=record["graph"],
        details=ref.digest(output / "separated.json"),
        normal=result,
        inward_per_object_mm=record["inward_per_object_mm"],
        sensitivity=report,
        electrical_signoff=False,
        release="BLOCKED",
    )
    save(output / "stitch.json", summary)
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    sp = ap.add_subparsers(dest="action", required=True)
    for name, keys in (
        ("draw", "verified source output"),
        ("editor", "verified output eda"),
        ("check", "verified guide faces graph study board output"),
    ):
        p = sp.add_parser(name)
        for k in keys.split():
            p.add_argument(k, type=Path)
        if name == "editor":
            p.add_argument("--revision", type=int, choices=(7, 8, 9, 10, 11, 12), default=7)
        if name == "check":
            p.add_argument("--profile", action="store_true")
    args = vars(ap.parse_args())
    fn = {"draw": artwork, "editor": editor, "check": check}[args.pop("action")]
    print(fn(**args)["source"])
