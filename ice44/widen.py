"""R9 control-net exercise. Hold centre lines, widths outside scope and all layer transitions fixed."""

from collections import Counter, defaultdict
from pathlib import Path
import argparse

from . import guided, layout, locate, reference as ref, roundtrip
from .compare import save
from .geometry import require
from .pcie import evidence

NEW = 114300  # 4.5 mil, nanometres
SCOPE = {24: 99060, 28: 76200, 42: 88900}
THRESHOLD = round(guided.RULES["min_wid"] * 1e6)


def selected(rows):
    keep = {}
    chains = {}
    parents = defaultdict(set)
    expected = set()
    for row in rows:
        oid, raw, path, z, idx, n, width, name = row.rstrip("\n").split("\t")
        w = int(width)
        if w >= THRESHOLD:
            continue
        z = int(z)
        key = "W" + path
        parent = (raw, key)
        require(
            SCOPE.get(z) == w
            and name
            and not name.startswith(("TSC", "ANON_"))
            and (
                "PCIE" not in name
                or (z == 42 and name in ("TH6_PCIE_INTR_L", "TH6_PCIE_PERST_L", "TH6_PCIE_WAKE_L"))
            ),
            "unexpected signal or layer",
        )
        require(
            int(oid) not in keep and 0 < int(idx) <= int(n) and int(idx) not in parents[parent],
            "out-of-range or repeated chord",
        )
        require(chains.setdefault(key, (z, name)) == (z, name), "chain identity")
        keep[int(oid)] = (z, w, name)
        parents[parent].add(int(idx))
        expected.add((parent, int(n)))
    require(
        keep and len(expected) == len(parents) and all(len(parents[tag]) == n for tag, n in expected),
        "incomplete parent",
    )
    return keep, chains


def read(path):
    require(ref.digest(path) == evidence("lineage7")["mapping"], "parent map hash mismatch")
    with path.open() as f:
        edits, chains = selected(f)
    require(
        len(chains) == 224
        and len({n for z, n in chains.values()}) == 178
        and Counter(z for z, _, n in edits.values()) == {24: 424, 28: 4766, 42: 856},
        "width scope",
    )
    return edits, chains


def profile(route):
    result = []
    changed = False
    for points, w in route:
        if round(w * 1e6) < THRESHOLD:
            require(round(w * 1e6) in SCOPE.values(), "unsupported width")
            w = NEW / 1e6
            changed = True
        result.append((points, w))
    require(changed, "unchanged path")
    return result


def apply(stream, edits):
    title = False
    z = None
    pending = dict(edits)
    require(pending and THRESHOLD < NEW, "missing edits or invalid target")
    for line in stream:
        if line.startswith("ha:meta "):
            require(not title and "title={S44-R8 |" in line, "wrong title")
            title = True
            line = line.replace("S44-R8 |", "S44-R9 |")
        if m := locate.LAYER.match(line):
            z = int(m[1])
        if line.startswith("ha:line.") and z in SCOPE:
            attrs = dict(roundtrip.ATTR.findall(line))
            width = roundtrip.nm(attrs["thickness"])
            if width < THRESHOLD:
                idx = int(roundtrip.START.match(line)[2])
                require(
                    pending.pop(idx, None) == (z, width, attrs["s44_net"])
                    and width == SCOPE[z]
                    and attrs["s44_source"] == "BRD",
                    "thin object not in control study",
                )
                old = "thickness=" + attrs["thickness"] + ";"
                require(line.count(old) == 1 and line.count("s44_source=BRD;") == 1, "noncanonical line")
                line = line.replace(old, "thickness=" + layout.mm(NEW / 1e6) + ";").replace(
                    "s44_source=BRD;", "s44_source=WIDTH9;"
                )
        yield line
    require(title and not pending, "missing parent object")


def draw(parents, origin, output):
    model = evidence("model8")
    require(ref.digest(origin) == model["source"] and model["release"] == "BLOCKED", "wrong parent")
    edits, chains = read(parents)
    output.mkdir()
    path = output / "S44-R9.lht"
    with origin.open() as src, path.open("x") as file:
        file.writelines(apply(src, edits))
    report = dict(
        parent=model["source"],
        revision="S44-R9",
        source=ref.digest(path),
        target_mm=NEW / 1e6,
        threshold_mm=THRESHOLD / 1e6,
        parents=ref.digest(parents),
        layers=Counter(z for z, w, name in edits.values()),
        chains=len(chains),
        nets=len(set(n for z, n in chains.values())),
        edited=len(edits),
        release="BLOCKED",
        impedance_verified=False,
    )
    model.pop("roundtrip")
    model.pop("verified_prototypes")
    model.update(predecessor=model["source"], source=report["source"], revision=report["revision"])
    for layer in model["layers"]:
        if count := report["layers"][layer["id"]]:
            layer["width_edits"] = count
            layer["retained_lines"] -= count
            require(layer["retained_lines"] >= 0, "too many edits")
    save(output / "model.json", model)
    save(output / "widen.json", report)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("parents", "origin", "output"):
        p.add_argument(name, type=Path)
    print(draw(**vars(p.parse_args())))
