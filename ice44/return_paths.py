"""Confirm candidate SG via contacts on the surface reference and both adjacent planes."""

import argparse
from collections import Counter
from contextlib import closing
from math import dist
from pathlib import Path
import sqlite3

from . import ledger, reference as ref, trace
from .compare import save
from .geometry import require


def shared(z, left, right):
    require(z in ref.TX + ref.RX, "unexpected high-speed layer")
    regions = []
    for layer in (2, z - 1, z + 1):
        require(
            layer in left
            and layer in right
            and left[layer].startswith("A")
            and left[layer] == right[layer],
            "no common SG region on layer " + str(layer),
        )
        regions.append(left[layer])
    require(len(set(regions)) == 3, "same area identifier on distinct layers")
    return tuple(regions)


def registration(signal, candidate, expected_mm):
    require(
        signal[2:] == candidate[2:] == (1, 26)
        and expected_mm > 0
        and round(dist(signal[:2], candidate[:2]) * ref.UNIT, 6) == expected_mm,
        "via coordinates or span",
    )


def masked(db):
    data = ledger.read(ref.HERE / "evidence/viafaces.json")
    require(
        ref.digest(db) == data["graph"] and data["model"] == "S44-R6", "wrong per-layer contact graph"
    )
    return db.resolve().as_uri() + "?mode=ro&immutable=1"


def verify(db):
    planes = {n + 1 for n, k in db.execute("SELECT idx,name FROM layout.layers") if k.endswith("_GND")}
    coords = {
        k: (x, y, a, b)
        for k, x, y, a, b in db.execute("""SELECT 'V'||s.id,v.x,v.y,s.first_layer,s.last_layer
             FROM layout.via_span s JOIN layout.vias v ON v.id=s.id""")
    }
    named = dict(
        db.execute("SELECT v.k,n.name FROM node v JOIN main.nets n ON n.id=v.net WHERE v.k LIKE 'V%'")
    )
    require(coords.keys() == named.keys() and len(coords) == 55673, "via IDs or numbers")
    require(
        db.execute("SELECT groups_with_pins,other FROM main.nets WHERE name='SG'").fetchall()
        == [(1, 0)],
        "SG not joined",
    )
    evidence = {}
    for label, z, a, b, r, s, x, y in db.execute("""SELECT label,layer,'V'||via_a,'V'||via_b,
        'V'||sg_a,'V'||sg_b,sg_a_mm,sg_b_mm FROM layout.route ORDER BY label"""):
        levels = (2, z - 1, z + 1)
        require(planes.issuperset(levels), "reference layer name")
        require(named[a] == named[b] == label and named[r] == named[s] == "SG" and r != s, "via net")
        registration(coords[a], coords[r], x)
        registration(coords[b], coords[s], y)
        ends = []
        for k in (r, s):
            taps = db.execute(
                """SELECT j.layer,j.a FROM joins j JOIN node v ON v.k=j.b
                JOIN node region ON j.a=region.k AND region.net=v.net AND region.first=j.layer AND region.last=j.layer
                WHERE j.b=? AND j.a LIKE 'A%' AND j.layer IN (?,?,?)""",
                (k, *levels),
            ).fetchall()
            require(len(taps) == 3, "ambiguous or omitted return contact")
            ends.append(dict(taps))
        common = shared(z, *ends)
        evidence[label] = dict(
            levels=levels, regions=common, signal=[a, b], candidates=[r, s], distance_mm=[x, y]
        )
    require(set(evidence) == ref.expected(), "coverage")
    return evidence


def run(index, model, profile, output):
    _, uri = ledger.registered(index, "R6")

    def query(path):
        with closing(sqlite3.connect(path, uri=True)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("ATTACH DATABASE ? AS layout", (uri,))
            return verify(db)

    result = query(masked(profile))
    require(
        query(trace.checked(model, 6)) == result, "different candidate SG contacts in native envelope"
    )
    candidates = [k for r in result.values() for k in r["candidates"]]
    require(len(set(candidates)) == len(candidates) == 4096, "candidate reused")
    by_layer = Counter(z for r in result.values() for z in r["levels"])
    output.mkdir()
    save(output / "routes.json", result)
    sides = {}
    for i, label in enumerate(["asic", "socket"]):
        d = [r["distance_mm"][i] for r in result.values()]
        sides[label] = [min(d), max(d)]
    return dict(
        model="S44-R6",
        conductors=len(result),
        candidates=len(candidates),
        direct_taps=sum(by_layer.values()) * 2,
        same_region_pairs=dict(by_layer),
        distance_mm=sides,
        checked_both_models=True,
        witnesses=ref.digest(output / "routes.json"),
        native=ref.digest(model),
        resolved=ref.digest(profile),
        index=ref.digest(index),
        si_signoff=False,
        release="BLOCKED",
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for key in ("index", "model", "profile", "output"):
        ap.add_argument(key, type=Path)
    args = ap.parse_args()
    result = run(**vars(args))
    save(args.output / "returns.json", result)
    print(result["direct_taps"], result["release"])
