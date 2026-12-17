"""Rerun guided geometry after disclosure. Uses the local wide pcb-rnd binary."""

import argparse
import json
from pathlib import Path

from . import reference as ref, native, redraw, reroute, review
from .compare import save
from .geometry import require

RULES = dict(bloat=0.0762, min_wid=0.11, min_ring=0.115, min_drill=0.12, shrink=0.0254)


def screen(overlaps):
    require(
        set(overlaps) == {"added", "removed", "mid", "same_layer"}
        and all(isinstance(x, list) for x in overlaps.values()),
        "missing geometry evidence",
    )
    types = {k: len(v) for k, v in overlaps.items()}
    types["same_layer_overlap"] = sum(g[-1] < 0.07493 for g in overlaps["same_layer"])
    return dict(types, decision="REROUTE" if any(types.values()) else "GEOMETRY_ONLY")


def log_check(log):
    markers = ("1/12 hole_overlap", "2/12 net_break", "3/12 net_short")
    require(
        native.verdict(log)
        and all("DRC: " + step in log for step in markers)
        and log.strip().endswith("DRC: 12/12 invalid_text_chars -1/-1"),
        "incomplete native run or violations",
    )
    return True


def evidence(folder):
    result = {}
    for n in ("trunks.json", "runs.json", "rejects.json", "S44-R3.lht"):
        result[n] = ref.digest(folder / n)
    for n in ("roundtrip.lht", "editor.stat", "stackup.tdx", "nets.tdx", "post.lht", "verify.log"):
        result["native/" + n] = ref.digest(folder / "native" / n)
    log_check((folder / "native/verify.log").read_text())
    with (folder / "native/post.lht").open("rb") as f:
        require(not any(b"ha:rat." in line for line in f), "open connection")
    return result


def result(folder):
    ev = evidence(folder)
    art, geometry, readback = (
        json.loads((folder / n).read_bytes()) for n in ("art.json", "geometry.json", "readback.json")
    )
    require(
        art["sha256"] == ev["S44-R3.lht"] == readback["source"]
        and readback["saved"] == ev["native/roundtrip.lht"]
        and art["traces"] == readback["reopened_lines"]
        and art["hole_records"] == readback["drills"],
        "mixed revision",
    )
    require(
        geometry["pairs"] == 1024
        and geometry["conductors"] == readback["nets"] == 2048
        and geometry["projections"]["new_section_intersections"] == 0
        and geometry["projections"]["added"] == geometry["projections"]["removed"] == 0
        and not geometry["same_layer"]["below_rule"],
        "invalid geometric screen",
    )
    return dict(
        revision="S44-R3F",
        art=art,
        geometry=geometry,
        readback=readback,
        evidence=ev,
        native_rules_mm=RULES,
        unrouted=0,
        native_result="GEOMETRY_ONLY",
        source_tables=ref.digest(ref.HERE / "evidence/tables.json"),
        release="BLOCKED",
    )


def run(verified, folder, eda):
    ref.checked_tables(verified)
    folder.mkdir()
    reroute.build_geometry(verified, folder)
    save(folder / "geometry.json", review.geometry(verified, folder))
    save(folder / "art.json", redraw.write(verified, folder))
    native.execute(eda, folder / "S44-R3.lht", folder / "native", RULES, 7200)
    save(folder / "readback.json", redraw.check_editor(verified, folder))
    report = result(folder)
    save(folder / "guided.json", report)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("verified", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("--eda", type=Path, required=True)
    args = p.parse_args()
    report = run(**vars(args))
    print(report["revision"], report["native_result"], report["release"])
