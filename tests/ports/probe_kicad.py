"""KiCad read-only file verification. Counterfactual operations on disposable RAM boards only."""
import hashlib
import json
from pathlib import Path
import sys
import subprocess

import pcbnew as k


def fingerprint(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def check(file, net, remove):
    board = k.LoadBoard(str(file))
    items = [t for t in board.GetTracks() if t.GetNetCode() == net]
    items += [t for t in board.Zones() if t.GetNetCode() == net]
    if remove:
        targets = [x for x in items if x.m_Uuid.AsString() == remove]
        if len(targets) != 1:
            raise ValueError("missing or repeated test object")
        board.Remove(targets[0])
    board.BuildConnectivity()
    cn = board.GetConnectivity()
    cn.RecalculateRatsnest()
    pins = [p for f in board.GetFootprints() if f.GetReference() == "U5"
            for p in f.Pads() if p.GetNetCode() == net]
    if not pins:
        raise ValueError("no anchor")
    # GetConnectedPads and GetConnectedTracks return direct neighbours only.
    # These two rails have at most one filled island per zone and layer.
    def uid(x):
        return x.m_Uuid.AsString()
    lands = {uid(p): p for f in board.GetFootprints() for p in f.Pads() if p.GetNetCode() == net}
    objects = [i for i in items if uid(i) != remove] + list(lands.values())
    edges = {uid(i): set() for i in objects}
    for i in objects:
        if isinstance(i, k.ZONE) and i.GetFilledPolysList(i.GetLayer()).OutlineCount() != 1:
            raise ValueError("ambiguous native zone")
        for other in list(cn.GetConnectedPads(i)) + list(cn.GetConnectedTracks(i)):
            if uid(other) in edges:
                edges[uid(i)].add(uid(other))
                edges[uid(other)].add(uid(i))
    pending = [uid(t) for t in pins]
    seen = set()
    while pending:
        current = pending.pop()
        if current not in seen:
            seen.add(current)
            pending.extend(edges[current] - seen)
    reached = {p.GetParentFootprint().GetReference() + "." + p.GetNumber()
               for u, p in lands.items() if u in seen}
    return dict(missing_links=cn.GetUnconnectedCount(False),
                outlets=sorted(q for q in reached if q.startswith("J")), pins=sorted(reached))


def trial(file, net, remove):
    # Avoid carrying any SWIG ownership or connectivity cache between experiments.
    cmd = [sys.executable, "-IB", "-X", "utf8", __file__, "--one", str(file), str(net), remove or ""]
    p = subprocess.run(cmd, capture_output=True, check=False, timeout=20)
    if p.returncode or p.stderr:
        raise RuntimeError(str((net, remove, p.returncode, p.stderr[-280:])))
    return json.loads(p.stdout)


def run(boardfile, snapshot):
    old = fingerprint(boardfile)
    data = json.loads(snapshot.read_bytes())
    if data["sha256"] != old:
        raise ValueError("snapshot mismatch")
    results = {}
    for number in (91, 107):
        before = trial(boardfile, number, None)
        if len({x.split(".")[0] for x in before["outlets"]}) != 2 or before["missing_links"]:
            raise ValueError("native baseline incomplete " + str(before))
        cases = {}
        for group in ("tracks", "vias", "filled"):
            for i, item in enumerate(data[group], 1):
                if item["net"] == number:
                    key = group[0] + str(i)
                    cases[key] = trial(boardfile, number, item["uid"])
        results[number] = dict(start=before, cases=cases)
        lost = [k for k, r in cases.items() if not r["outlets"]]
        print(number, before["outlets"], len(cases), lost)
    if old != fingerprint(boardfile):
        raise ValueError("source changed")
    return dict(kicad=k.GetBuildVersion(), sha256=old, results=results)


if __name__ == "__main__":
    if sys.argv[1] == "--one":
        print(json.dumps(check(Path(sys.argv[2]), int(sys.argv[3]), sys.argv[4])))
        sys.exit(0)
    data = run(Path(sys.argv[1]), Path(sys.argv[2]))
    with Path(sys.argv[3]).open("x", encoding="utf-8") as f:
        json.dump(data, f, sort_keys=True)
