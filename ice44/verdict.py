"""Pinned, board-specific evidence checks for the S44 post-submission workflow."""

from . import reference as ref
from .geometry import require
from .ledger import read

# Frozen before introducing the agent. This is a reproducibility check,
# not a digital signature or a substitute for a trusted code checkout.
PROOF = "786aa05cb448f30a26908834c6a0a285f0eb18c9b2071fef7f3ff6c482a55c3a"


def seal(root):
    table = root / "proof.sha256"
    require(ref.digest(table) == PROOF, "changed assessment manifest")
    for line in table.read_text(encoding="ascii").splitlines():
        sha, key = line.split("  ")
        path = root / key
        require(path.resolve() == path and ref.digest(path) == sha, "changed evidence " + key)
    part = read(root / "evidence/reference.json")
    require(
        part["board"] == "IceCube SMB"
        and part["sources"] == ref.INPUTS
        and part["release"] == "BLOCKED",
        "different reference assembly",
    )
    return PROOF


def validate_revision(number, model, report):
    require(
        4 <= number <= 12
        and model["revision"] == report["revision"] == f"S44-R{number}"
        and model["source"] == report["source"]
        and model["roundtrip"]["evidence"]["roundtrip.lht"] == report["editor_input"],
        "wrong drawing for this DRC",
    )
    require(
        [r["id"] for r in model["layers"]] == list(range(1, 45))
        and all(row["name"].startswith(f"Cu{row['id']:02}_") for row in model["layers"])
        and sum(r["guided_lines"] for r in model["layers"]) == (659984 if number < 6 else 660076),
        "wrong layer stack or truncated drawing",
    )
    require(
        model["electrical_signoff"] is False
        and model["release"] == report["release"] == "BLOCKED"
        and not report["clear"]
        and report["rats"] == 0
        and sum(report["violations"].values()) == report["total"]
        and report["native_connected"] == (not report["shorted_pairs"] and not report["warnings"]),
        "native evidence or approval conflict",
    )


def diagnosis(number, report):
    """Choose the next editing operation from failure type and the current drawing."""
    issues = report["violations"]
    if report["shorted_pairs"]:
        return "ISOLATE_SHORTS"
    if issues.get("shorted nets"):
        # R6 has exhausted the guided-pair repair. Preserve the separate
        # return-path repair before allowing changes to the PCIe neighbors.
        return {5: "MOVE_PAIR", 6: "REINFORCE_RETURN", 7: "RESPACE_PCIE"}[number]
    if issues.get("thin copper"):
        return "RESIZE_CONTROL"
    if issues.get("broken net"):
        return "BALANCE_CONTROL" if number == 9 else "REMOVE_POINT_CONTACTS"
    require(set(issues) == {"pair hole"} and number in (11, 12), "unclassified finding")
    return "VERIFY_LAYER_RINGS" if number == 11 else "REVIEW_DRILL_DEPTH"


REASONS = {
    "ISOLATE_SHORTS": (
        "R4 无飞线但有异网短接。先核实孔盘避空与板边铜，随后重查异网重叠。",
        "continuity4",
        "revision",
    ),
    "MOVE_PAIR": (
        "L5 上 TSC05_TD1N 距 ME99.3 过近。移动同一差分对并复核两端及相邻走线。",
        "gaps5",
        "repair",
    ),
    "REINFORCE_RETURN": (
        "单看告警总数找不到窄接触。补强 U1.E99 与 V1077872 之间的接地，再重查相邻异网。",
        "necks",
        "stitch",
    ),
    "RESPACE_PCIE": (
        "分开检验六对 PCIe 的弦高误差和实际净距，调整两根导体，保留原端点。",
        "convergence",
        "pcie",
        "pcicheck-profile",
    ),
    "RESIZE_CONTROL": (
        "按原始线段归属复核 178 个网络的窄线，重查加宽后的相邻净距。",
        "widen",
        "wcheck-profile",
    ),
    "BALANCE_CONTROL": (
        "L28 的 MDC 两侧净距不均。保持端点移动折点，分开记录点接触告警。",
        "balance",
        "balanced-profile",
    ),
    "REMOVE_POINT_CONTACTS": (
        "核实 207 处点接触及两个端子。移除经核实的小铜区后重建同网接触图。",
        "islands",
        "finalcheck",
    ),
    "VERIFY_LAYER_RINGS": (
        "逐层核实 9,436 根孔的非功能环，排除没有铜环的层上的侧向接触。",
        "omissions",
        "runtime12",
        "ringcheck",
    ),
    "REVIEW_DRILL_DEPTH": (
        "两孔未共用铜层仍缺轴向间隙。逐对核实钻深、残桩、公差和板厂分层加工条件。",
        "locations12",
        "webs",
        "fabrication",
    ),
}


def inspect(root, number, history):
    def fact(name):
        return read(root / "evidence" / (name + ".json"))

    model = fact("model" + str(number))
    drc = fact("whole")[f"R{number}"]
    validate_revision(number, model, drc)
    if number >= 7:
        require(history[-1]["source"] == model["predecessor"], "wrong predecessor")
    if number >= 6:
        match = fact("locations" + str(number))
        require(
            match["source"] == model["source"]
            and match["findings"] == drc["total"]
            and not match["without_anchor"]
            and drc["log_sha256"] == match["plain" if number == 6 else "tagged"],
            "incorrect DRC associations",
        )
        if number in (6, 11, 12):
            require(
                match["paired"]
                and match["plain"]
                and match["tagged"]
                and match["plain"] != match["tagged"],
                "unverified observer",
            )
    decision = diagnosis(number, drc)
    reason, *keys = REASONS[decision]
    return dict(
        reason=reason,
        evidence=[f"evidence/{k}.json" for k in ("whole", *keys)],
        revision=number,
        source=model["source"],
        rats=drc["rats"],
        short_pairs=len(drc["shorted_pairs"]),
        total=drc["total"],
        issues=drc["violations"],
        decision=decision,
    )


def assess(root, source):
    def fact(name):
        return read(root / "evidence" / (name + ".json"))

    rings, model, holes, match, table, strict = [
        fact(name) for name in ("runtime12", "model12", "webs", "locations12", "catalog12", "ringcheck")
    ]
    counts = strict["normal"]
    require(
        source
        == model["source"]
        == table["sources"]["R12"]
        == strict["source"]
        == rings["source"]
        == holes["source"]
        == match["source"]
        and rings["saved"] == model["roundtrip"]["evidence"]["roundtrip.lht"]
        and rings["checked_twice"]
        and rings["group_and_layer"]
        and rings["omissions"] == strict["coverage"] == 94360,
        "wrong R12 face controls",
    )
    require(
        counts["named"] == counts["joined"] == 5182
        and counts["tsc_joined"] == strict["paths"] == 2048
        and counts["foreign_objects_by_net"] == counts["split"] == counts["tsc_foreign"] == 0
        and counts["release"] == "BLOCKED"
        and strict["electrical_signoff"] is False,
        "unconfirmed copper or pin pairs",
    )
    require(
        table["sources"]["contacts"] == strict["graph"]
        and table["sources"]["locations"] == match["index"]
        and table["sha256"] == fact("objects12")["index"]
        and table["findings"]
        == match["findings"]
        == match["matched_separate_spans"]
        == holes["nominal_xy"]["projected"]
        == 621
        and holes["enlarged_xy"]["projected"] == 621 + table["additional_projections"]
        and holes["manufacturing_signoff"] is False
        and holes["axial_gap_mm"] is None,
        "unverified projection, database or drill depth",
    )
    require(
        fact("borecheck")["sources"]["R12"] == source
        and fact("borecheck")["hardware_fit_signed"] is False
        and fact("clocks")["timing_signoff"] is False
        and fact("powerdraw")["electrical_signoff"] is False
        and fact("tandem")["timing_verified"] is False
        and fact("schematic")["pins"] == strict["pins"] == 4096
        and fact("pinmap")["pins"] == table["pins"] == 34292,
        "incorrect drawing scope",
    )
    warnings = fact("pinmap")["erc"]
    require(
        warnings["errors"] == 0
        and warnings["warnings"]
        == warnings["global_label_dangling"]
        == warnings["matched_ids"]
        == counts["single_contact_unnamed"]
        == 655,
        "unmatched single-pin warnings",
    )
    audit = fact("objects12")
    require(
        sum(audit["groups"].values()) == audit["total"] == 433789
        and audit["source"] == source
        and audit["groups"]["reports"] == match["findings"],
        "incomplete object lookup",
    )
    return dict(
        pin_map=warnings,
        outline=fact("borecheck")["outline"],
        coverage_keys=audit["total"],
        hole_reports=match["findings"],
        extended_projections=holes["enlarged_xy"]["projected"],
        copper=dict(
            excluded_contacts=strict["excluded"],
            joined=counts["joined"],
            uncontacted_groups=counts["uncontacted_groups"],
            pairs=strict["paths"] // 2,
        ),
        signoff=False,
        missing=[
            "revision_alignment",
            "drill_depth",
            "stackup",
            "SI_PI",
            "power_and_thermal",
            "mechanical_fit",
            "DFM",
            "engineer",
            "first_article",
        ],
    )
