"""Match diagnostic findings to the saved R6 through R12 models, without changing the rules."""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from functools import cache
from pathlib import Path
import re
import sqlite3

from . import guided, ledger, observe, reference as ref, roundtrip, trace, whole, stitch
from .geometry import require
from .compare import save

LAYER = re.compile(r"ha:Cu(\d\d)_")


def same_output(plain, instrumented):
    """Ignore variable progress only. The full, ordered report must stay identical."""

    def payload(text):
        marker = re.search(r"(?m)^DRC: 12/12 invalid_text_chars -1/-1[^\n]*\n", text)
        require(marker is not None, "report incomplete")
        return text[marker.end() :]

    emitted = re.sub("(?m)^S44_OBJECTS [^\n]*\n", "", payload(instrumented))
    require(payload(plain) == emitted, "observer changed native results")
    return observe.groups(instrumented)


def single_output(text):
    require(re.search(r"(?m)^DRC: 12/12 invalid_text_chars -1/-1", text), "incomplete observer run")
    return observe.groups(text)


@cache
def adjusted_pairs():
    return {
        (p["layer"], name)
        for p in ledger.read(ref.HERE / "evidence/pcie.json")["pairs"]
        for name in p["names"]
    }


def decode(lines, wanted, parts, revision=6):
    """Work on the matching *input* ID, previously proven stable on native save."""
    from . import later

    layer = None
    found = {}
    thin = set()

    def point(attr, suffix=""):
        return [roundtrip.nm(attr[k + suffix]) / 1e6 for k in "yx"]

    for row in lines:
        if row.startswith(("ha:font {", "ha:netlists {", "ha:layer_stack {")):
            break
        if match := LAYER.match(row):
            layer = int(match[1])
        if row.startswith("ha:Outline "):
            layer = None
        record = roundtrip.START.search(row, 0, 120)
        if not record:
            continue
        kind, id_str = record.groups()
        idx = int(id_str)
        if kind == "line" and layer:
            attrs = dict(roundtrip.ATTR.findall(row))
            width = roundtrip.nm(attrs["thickness"]) / 1e6
            if width < guided.RULES["min_wid"]:
                thin.add(idx)
        if idx not in wanted:
            continue
        require(idx not in found, "duplicate object")
        if kind == "line":
            require(
                layer is not None
                and (
                    attrs.get("s44_source") in ("BRD", "GUIDED")
                    or (revision >= 9 and later.known(attrs, row, layer, revision))
                    or (
                        attrs.get("s44_source") == "PCIE8"
                        and (layer, attrs.get("s44_net")) in adjusted_pairs()
                        and width in (0.1397, 0.16764)
                    )
                    or (
                        attrs.get("s44_source") == "E99"
                        and idx == stitch.LINE
                        and layer == 1
                        and width == stitch.WIDTH
                        and attrs.get("s44_net") == "SG"
                    )
                ),
                "unknown line",
            )
            a, b = point(attrs, "1"), point(attrs, "2")
            meta = dict(
                origin=attrs["s44_source"],
                span=[layer, layer],
                net=attrs["s44_net"],
                width=width,
                ends=[a, b],
                at=[(p + q) / 2 for p, q in zip(a, b)],
            )
        else:
            attrs = dict(roundtrip.ATTR.findall(row[-400:]))
            if kind == "polygon":
                key = "A" + attrs["s44_region"][1:]
            else:
                key = attrs.get("s44_pin") or attrs["s44_id"]
            require(key in parts, "missing object " + key)
            net, start, stop, pin = parts[key]
            require(
                net == attrs.get("s44_net", net) and (kind != "polygon" or start == layer == stop),
                "object ownership changed",
            )
            meta = dict(
                origin={"A": "area", "V": "via", "P": "terminal"}[key[0]],
                key=key,
                span=[start, stop],
                net=net,
                pin=pin,
                at=point(attrs) if kind != "polygon" else None,
            )
        found[idx] = dict(meta, id=idx)
    require(found.keys() == wanted, "object missing from board")
    return found, thin


def holes(groups, projections):
    expected = {}
    for row in projections:
        a, b = row["a"], row["b"]
        key = tuple(sorted((a, b)))
        require(a != b and key not in expected and not row["shared_layer"], "duplicate/shared layer")
        expected[key] = row["layers"]
    for group in groups:
        require(len(group) == 2, "hole arity")
        ids = tuple(sorted(v["key"] for v in group))
        spans = sorted(v["span"] for v in group)
        require(
            spans[0][1] < spans[1][0] and expected.pop(ids, None) == spans, "different drill evidence"
        )
    require(not expected, "missing projected collision")
    return len(groups)


def target(group):
    """A navigation hint, not a measured location on the intersecting boundaries."""
    centres = [o for o in group if o["at"]]

    def size(o):
        if "ends" not in o:
            return 0.0
        return sum((p - q) ** 2 for p, q in zip(*o["ends"]))

    point = min(centres, key=size)["at"] if centres else None
    lo = max(o["span"][0] for o in group)
    hi = min(o["span"][1] for o in group)
    return point, lo if lo <= hi else group[0]["span"][0]


def resolve(plain, instrumented, board, db, projections, revision=6):
    rows = same_output(plain, instrumented) if plain is not None else single_output(instrumented)
    ids = {obj for _, _, sides in rows for side in sides for obj in side}
    parts = {
        k: (name or "ANON_" + net, a, b, pin)
        for k, net, a, b, pin, name in db.execute(
            "SELECT k,net,first,last,pin,name FROM node JOIN nets ON nets.id=node.net"
        )
    }
    with board.open() as f:
        objects, narrow = decode(f, ids, parts, revision)
    result = []
    groups = defaultdict(list)
    origins = defaultdict(Counter)
    signal, guided_rows = Counter(), Counter()
    widths = Counter()
    seen_thin = []
    tsc = ref.expected()
    for uid, kind, sides in rows:
        group = [objects[k] for side in sides for k in side]
        groups[kind].append(group)
        origins[kind]["+".join(sorted(o["origin"] for o in group))] += 1
        if any(o["net"] in tsc for o in group):
            signal[kind] += 1
        if any(o["origin"] == "GUIDED" for o in group):
            guided_rows[kind] += 1
        if kind == "thin copper":
            (line,) = group
            widths[str(line["width"])] += 1
            seen_thin.append(line["id"])
        at, z = target(group)
        result.append(dict(uid=uid, kind=kind, at=at, layer=z, sides=sides))
    require(
        set(seen_thin) == narrow and len(seen_thin) == len(narrow), "widths differ from the entire board"
    )
    pairs = holes(groups["pair hole"], projections)
    summary = dict(
        objects=len(objects),
        findings=len(rows),
        origins=dict(origins),
        any_TSC=dict(signal),
        guided_lines=dict(guided_rows),
        matched_separate_spans=pairs,
        width_mm=dict(widths),
        without_anchor=sum(row["at"] is None for row in result),
        release="BLOCKED",
    )
    return summary, dict(objects=objects, findings=result)


def run(model, plain, tagged, graph, drill, out, revision=6, points=None):
    want = ledger.read(ref.HERE / "evidence/drills.json")
    require(ref.digest(drill) == want["pairs_sha256"], "unverified hole check")
    require(revision in (6, 7, 8, 9, 10, 11, 12), "wrong candidate")
    single = plain.resolve() == tagged.resolve()
    require(not single or revision >= 7, "R6 requires the independent observer comparison")
    after = whole.evaluate(model, revision, tagged)
    before = after if single else whole.evaluate(model, revision, plain)

    def content(data):
        return {k: v for k, v in data.items() if k not in ("rats_sha256", "log_sha256")}

    require(content(before) == content(after), "native verdict changed")
    with closing(sqlite3.connect(trace.checked(graph, revision), uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        summary, rows = resolve(
            None if single else (plain / "whole.log").read_text(),
            (tagged / "whole.log").read_text(),
            model / f"S44-R{revision}.lht",
            db,
            ledger.read(drill),
            revision,
        )
    if summary["without_anchor"]:
        from . import islands

        require(
            points and ref.digest(points) == ledger.read(ref.HERE / "evidence/islands.json")["markers"],
            "need matching point witnesses",
        )
        summary["point_navigation"] = islands.focus(rows, ledger.read(points)["points"])
        summary["without_anchor"] -= summary["point_navigation"]
        require(summary["without_anchor"] == 0, "unresolved diagnostic")
    out.mkdir()
    save(out / "positions.json", rows)
    summary.update(
        source=before["source"],
        plain=None if single else before["log_sha256"],
        paired=not single,
        tagged=after["log_sha256"],
        index=ref.digest(out / "positions.json"),
    )
    save(out / "locations.json", summary)
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("model", "plain", "tagged", "graph", "drill", "out"):
        ap.add_argument(name, type=Path)
    ap.add_argument("--revision", type=int, choices=range(6, 13), default=6)
    ap.add_argument("--points", type=Path)
    print(run(**vars(ap.parse_args())))
