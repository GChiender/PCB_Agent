"""KiCad 9. Read-only direct neighbour cross-check for the two OrangeCrab rails."""
from collections import defaultdict
import json
import hashlib
from pathlib import Path
import sys

import pcbnew as k


def uid(x):
    return x.m_Uuid.AsString()


def walk(edges, start, omitted):
    seen, todo = set(), list(start)
    while todo:
        u = todo.pop()
        if u not in seen and u not in omitted:
            seen.add(u)
            todo.extend(edges[u] - seen - omitted)
    return seen


def read_rail(board, cn, snapshot, net):
    keys = {p["uid"]: f"{field[0]}{i}" for field in ("tracks", "vias", "filled")
            for i, p in enumerate(snapshot[field], 1) if p["net"] == net}
    parts = [p for p in board.GetTracks() if p.GetNetCode() == net]
    zones = [p for p in board.Zones() if p.GetNetCode() == net]
    if any(z.GetFilledPolysList(z.GetLayer()).OutlineCount() != 1 for z in zones):
        raise ValueError("native trial expects one island per zone")
    if {uid(p) for p in parts + zones} != set(keys):
        raise ValueError("unpaired objects")
    roots, targets = defaultdict(set), defaultdict(set)
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetNetCode() != net:
                continue
            parts.append(pad)
            ref = fp.GetReference()
            name = ref + "." + pad.GetNumber()
            if ref == "U5":
                roots[name].add(uid(pad))
            if ref.startswith("J"):
                targets[name].add(uid(pad))
    edges = {uid(p): set() for p in parts + zones}
    for p in parts + zones:
        for q in list(cn.GetConnectedTracks(p)) + list(cn.GetConnectedPads(p)):
            if uid(q) in edges:
                edges[uid(p)].add(uid(q))
                edges[uid(q)].add(uid(p))
    def reached(nodes):
        return sorted(t for t, pads in targets.items() if pads <= nodes)

    all_roots = set().union(*roots.values())
    if not all_roots or not targets or reached(walk(edges, all_roots, set())) != sorted(targets):
        raise ValueError("incomplete KiCad baseline")
    cuts = {key: reached(walk(edges, all_roots, {u})) for u, key in keys.items()}
    result = dict(pads={p: len(v) for p, v in targets.items()},
                  reached={}, tracks={}, vias={}, partial={}, joined=[])
    for name in sorted(roots):
        seen = walk(edges, roots[name], {uid(z) for z in zones})
        result["reached"][name] = reached(seen)
        result["partial"][name] = sorted(t for t, pads in targets.items() if pads & seen and pads - seen)
        for kind in ("tracks", "vias"):
            result[kind][name] = sorted(keys[u] for u in seen if u in keys and keys[u][0] == kind[0])
        result["joined"].extend([name, r] for r in sorted(roots) if r > name and seen & roots[r])
    return dict(bare=result, cuts=cuts)


def run(path, export):
    source = hashlib.sha256(path.read_bytes()).hexdigest()
    s = json.loads(export.read_bytes())
    if s["sha256"] != source or s["version"] != k.GetBuildVersion():
        raise ValueError("source changed")
    board = k.LoadBoard(str(path.resolve()))
    board.BuildConnectivity()
    cn = board.GetConnectivity()
    cn.RecalculateRatsnest()
    results = {str(n): read_rail(board, cn, s, n) for n in (91,107)}
    if hashlib.sha256(path.read_bytes()).hexdigest() != source:
        raise ValueError("source changed in probe")
    return dict(board=source, version=k.GetBuildVersion(), ratsnest=cn.GetUnconnectedCount(False),
                results=results)


if __name__ == "__main__":
    result = run(Path(sys.argv[1]), Path(sys.argv[2]))
    with Path(sys.argv[3]).open("x", encoding="utf-8") as f:
        json.dump(result, f, sort_keys=True)
    print(result["ratsnest"], result["results"]["107"]["bare"])
