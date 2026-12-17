"""Project additional private evidence onto the registered R6 to R12 inspection view."""

import argparse
from collections import Counter
from math import dist
from pathlib import Path

from . import ledger, reference as ref, stitch, view
from .geometry import require


def promote(data, record):
    """The reinforcement is present only on L1, independent of high-speed display mode."""
    local = record["local"]
    name = local["site"]
    candidates = [i for i, x in enumerate(data["drillInfo"]) if x[0] == local["via"] and x[1] == "SG"]
    require(
        data["mode"] == "R6"
        and record["release"] == "BLOCKED"
        and record["basis"] == data["hash"]
        and name == "U1.E99"
        and local["named_net"] == "SG"
        and local["via"] == stitch.VIA
        and local["layer"] == 1
        and record["added_joins"] == 2
        and local["width_mm"] == stitch.WIDTH
        and len(candidates) == 1,
        "unverified patch",
    )
    i = candidates[0]
    land = data["terminals"][name]
    via = data["barrels"][i]
    a, b = land[1:3], via[:2]
    require(
        land[0] == "SG"
        and land[3] == 1
        and via[2:4] == [1, 26]
        and 1 not in data["drillInfo"][i][3]
        and abs(dist(a, b) - local["added_length_mm"]) < 1e-8
        and data["tapSummary"] == [866607, 866597, 830091],
        "wrong attachment or plane",
    )
    data.update(
        mode="R7",
        hash=record["source"],
        patch=dict(local, a=a, b=b),
        tapSummary=[n + 2 for n in data["tapSummary"]],
    )
    data.pop("drc", None)
    data.pop("alerts", None)


def results(data, record):
    require(
        data["hash"] == record["source"]
        and record["release"] == "BLOCKED"
        and sum(record["violations"].values()) == record["total"],
        "stale native scope",
    )
    data["drc"] = {k: record[k] for k in ("rats", "total", "violations")}


def registration(data, record):
    from . import maplink

    base = dict(data)
    if "drc" in base:
        check = {"hash": base["hash"]}
        results(check, record)
        require(base.pop("drc") == check["drc"], "inconsistent native R6 findings")
    return maplink.fingerprint(base)


def clocks(data, path):
    proof = ledger.read(ref.HERE / "evidence/clocks.json")
    require(
        ref.digest(path) == proof["witnesses"] and proof["timing_signoff"] is False,
        "clock study changed",
    )
    witness = ledger.read(path)
    index = {}
    for row in witness["chains"]:
        pins = [
            row["driver"] + "." + row["source"],
            row["resistor"] + ".1",
            row["resistor"] + ".2",
            row["capacitor"] + ".1",
            row["capacitor"] + ".2",
            "U1." + row["target"],
        ]
        for i, name in enumerate(row["names"]):
            item = witness["copper"][name]
            require(
                {item["first"], item["last"]} == set(pins[2 * i : 2 * i + 2])
                and name not in index
                and all(data["terminals"][p][0] == name for p in pins[2 * i : 2 * i + 2]),
                "clock endpoint mismatch",
            )
            index[name] = dict(pins=pins, part=i, length=item["xy_mm"], layers=item["wire_layers"])
    require(len(index) == 96, "incomplete reference clocks")
    data["clockIndex"] = index


def alerts(data, report, path):
    require(
        ref.digest(path) == report["index"] and data["hash"] == report["source"], "wrong finding map"
    )
    info = ledger.read(path)
    markers = []
    for row in info["findings"]:
        objects = [info["objects"][str(x)] for group in row["sides"] for x in group]
        require(
            row["uid"] == len(markers) + 1 and objects and row["at"] and 1 <= row["layer"] <= 44,
            "missing anchor or objects",
        )
        items = [
            [
                o["net"],
                o.get("pin") or o.get("key") or str(o["id"]),
                o["origin"],
                o.get("width"),
                o.get("ends"),
            ]
            for o in objects
        ]
        markers.append([row["kind"], row["at"], row["layer"], items])
    require(
        Counter(r[0] for r in markers) == data["drc"]["violations"]
        and len(markers) == report["findings"],
        "missing findings",
    )
    data["alerts"] = markers


def sections(pair, item):
    # SVG paths use 10 nm rounding. Never integrate those for the length plot.
    profile = item["profile"]
    peak = item["peak"]
    require(
        pair["z"] == item["z"] and len(profile) >= 2 and 0 <= peak < len(profile), "pair scope changed"
    )
    for i, key in enumerate("pn"):
        side = pair[key]
        coords = list(map(float, side["fit"][1:].split()))
        require(
            len(coords) == 2 * len(profile)
            and abs(side["length"] - item["path_mm"][i]) < 1e-6
            and dist(coords[peak * 2 : peak * 2 + 2], item["peak_" + key]) < 8e-6,
            "different fitted samples",
        )
        pts = list(zip(coords[::2], coords[1::2]))
        for a, b, (x, y), (x2, y2) in zip(pts[:-1], pts[1:], profile[:-1], profile[1:], strict=True):
            d = x2 - x + (y2 - y) * (0.5 if i == 0 else -0.5)
            require(x2 > x and abs(dist(a, b) - d) < 0.000015, "incorrect plot registration")
    pair["delta"] = item


def write(
    base,
    clock,
    output,
    patch=False,
    locations=None,
    experiment=None,
    revision=8,
    model=None,
    marks=None,
    sweep=None,
    points=None,
    profile=None,
    tandem=None,
    tiles=None,
    power=None,
):
    from . import pciview

    require(
        (bool(points), bool(profile)) == (revision == 12, revision == 12),
        "R12 requires the point and layer maps",
    )
    data = view.unpack(base)

    def evidence(key):
        return ledger.read(ref.HERE / "evidence" / (key + ".json"))

    require(
        data["mode"] == "R6"
        and data["hash"] == evidence("model6")["source"]
        and len(data["terminals"]) == 34292
        and data["pinMapPages"] == 43,
        "need full R6 overlay",
    )
    require(
        registration(data, evidence("whole")["R6"])
        == "655256919ffc603bc3e8847d49eaf5c43a6fa8e79cb7a8171f8d87313c7eeea6",
        "changed R6 registration",
    )
    clocks(data, clock)
    if patch or experiment:
        promote(data, evidence("stitch"))
    if experiment:
        pciview.promote(data, experiment)
    if revision > 8 or model:
        from . import later

        require(model and experiment and revision in (9, 10, 11, 12), "missing latest model")
        later.promote(data, experiment, model, revision, points, profile)
    if (ref.HERE / "evidence/whole.json").is_file():
        obj = evidence("whole").get(data["mode"])
        if obj:
            results(data, obj)
    if locations is not None:
        report = evidence("locations" + data["mode"][1:])
        alerts(data, report, locations)
    if marks or sweep or data["mode"] in ("R11", "R12"):
        from . import recess

        require(
            marks and sweep and data["mode"] in ("R11", "R12"),
            "use R11 or R12 with matching recess study",
        )
        recess.attach(data, *recess.read(marks, sweep, revision))
    if revision == 12:
        from . import webs

        webs.attach(data, evidence("webs"))
    if power:
        from . import core

        data["power"] = core.checked(power)
        require(data["power"]["source"] == data["hash"], "wrong core geometry")
        db = core.endpoints([core.Branch(**b) for b in data["power"]["branches"]])
        for net, labels in db.items():
            require(all(data["terminals"][pin][0] == net for pin in labels), "wrong core pin")
        for details in data["power"]["paths"].values():
            for role, net in (("supply", core.RAIL), ("ground", "SG")):
                contact = details[role]
                require(
                    all(data["terminals"][contact[k]][0] == net for k in ("ball", "pin")), "wrong bypass"
                )
    if tiles:
        from . import density

        require(
            data["mode"] == "R12" and data["hash"] == evidence("density")["source"],
            "different density study",
        )
        data["fill"] = density.load(tiles, evidence("density"))
    if tandem:
        from .tandem import read

        require(data["mode"] == "R12", "use profiles with R12")
        study = read(tandem, data["hash"])
        require({p["id"] for p in data["pairs"]} == set(study), "missing trace")
        for pair in data["pairs"]:
            sections(pair, study[pair["id"]])
    view.write(data, output)
    require(view.unpack(output) == data, "overlay changed in transit")
    return data["mode"]


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for key in ("base", "clock", "output"):
        ap.add_argument(key, type=Path)
    ap.add_argument("--patch", action="store_true")
    ap.add_argument("--locations", type=Path)
    ap.add_argument("--experiment", type=Path)
    ap.add_argument("--model", type=Path)
    ap.add_argument("--revision", type=int, choices=(8, 9, 10, 11, 12), default=8)
    ap.add_argument("--marks", type=Path)
    ap.add_argument("--sweep", type=Path)
    ap.add_argument("--profile", type=Path)
    ap.add_argument("--points", type=Path)
    ap.add_argument("--tandem", type=Path)
    ap.add_argument("--tiles", type=Path)
    ap.add_argument("--power", type=Path)
    print(write(**vars(ap.parse_args())))
