"""Match every retained native line to its BRD parent, distinguishing chord counts."""

import argparse
from collections import Counter, defaultdict
from itertools import pairwise
from pathlib import Path
from typing import NamedTuple

from . import guided, ledger, locate, redraw, reference as ref, roundtrip
from .compare import rows, save, segments
from .geometry import require
from .trunk import section


class Chord(NamedTuple):
    chain: int
    source: int
    index: int
    count: int
    a: tuple
    b: tuple
    layer: int
    width: int
    name: str
    arc: bool


def split(records, names, exceptions):
    """Objects on each copper layer retain their original source order."""
    seen = set()
    groups = defaultdict(list)
    for row in records:
        net = str(row[1])
        name = names[net] or "ANON_" + net
        if name in exceptions:
            continue
        require(row[4] not in seen, "duplicate primitive in BRD")
        seen.add(row[4])
        points, width = section(row)
        z = row[3] + 1
        pts = [tuple(round(v * 1e6) for v in redraw.project(p)) for p in points]
        for n, (p, q) in enumerate(pairwise(pts), 1):
            groups[z].append(
                Chord(row[0], row[4], n, len(pts) - 1, p, q, z, round(width * 1e6), name, bool(row[10]))
            )
    return groups


def match(lines, groups):
    offsets = Counter()
    z = None
    ids = set()
    for row in lines:
        if m := locate.LAYER.match(row):
            z = int(m[1])
        if not row.startswith("ha:line.") or "s44_source=BRD" not in row:
            continue
        obj = int(roundtrip.START.match(row)[2])
        attrs = dict(roundtrip.ATTR.findall(row))
        require(
            obj not in ids and z in groups and offsets[z] < len(groups[z]), "unexpected retained line"
        )
        ids.add(obj)
        old = groups[z][offsets[z]]
        offsets[z] += 1
        points = tuple(roundtrip.nm(attrs[k]) for k in ("x1", "y1", "x2", "y2", "thickness"))
        require(
            attrs["s44_net"] == old.name
            and attrs["s44_source"] == "BRD"
            and points == (*old.a, *old.b, old.width),
            "endpoints, order, width or ownership changed",
        )
        yield obj, old
    require(offsets == {k: len(v) for k, v in groups.items()}, "missing retained chords")


def run(verified, board, out, revision=7):
    ref.checked_tables(verified)
    want = ledger.read(ref.HERE / "evidence" / f"model{revision}.json")
    require(ref.digest(board) == want["source"], "different native board")
    folder = verified / "tables"
    groups = split(segments(folder), dict(rows(folder, "nets")), ref.expected())
    threshold = round(guided.RULES["min_wid"] * 1e6)
    source = Counter()
    emitted = Counter()
    width_source = Counter()
    width_eda = Counter()
    layers = Counter()
    nets = set()
    chains = set()
    thin = set()
    out.mkdir()
    stream = out / "parents.tsv"
    with board.open() as f, stream.open("x") as t:
        for obj, c in match(f, groups):
            t.write(
                f"{obj}\t{c.source}\t{c.chain}\t{c.layer}\t{c.index}\t{c.count}\t{c.width}\t{c.name}\n"
            )
            key = "arc" if c.arc else "line"
            emitted[key] += 1
            if c.index == 1:
                source[key] += 1
            if c.width < threshold:
                thin.add(obj)
                nets.add(c.name)
                chains.add(c.chain)
                layers[c.layer] += 1
                key = str(c.width / 1e6)
                width_eda[key] += 1
                if c.index == 1:
                    width_source[key] += 1
    require(
        sum(source.values()) == want["counts"]["retained_raw_segments"]
        and sum(emitted.values()) == sum(o["retained_lines"] for o in want["layers"]),
        "retained scope",
    )
    require(
        width_source == ledger.read(ref.HERE / "evidence/gaps6.json")["raw_thin_segments"],
        "unmatched source widths",
    )
    result = dict(
        revision=want["revision"],
        source=want["source"],
        mapping=ref.digest(stream),
        raw=source,
        editor=emitted,
        threshold_mm=threshold / 1e6,
        below_raw=width_source,
        below_editor=width_eda,
        below_nets=len(nets),
        below_chains=len(chains),
        below_layers=layers,
        below_lines=len(thin),
        release="BLOCKED",
    )
    save(out / "lineage.json", result)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("verified", "board", "out"):
        p.add_argument(name, type=Path)
    p.add_argument("--revision", type=int, choices=(6, 7), default=7)
    print(run(**vars(p.parse_args())))
