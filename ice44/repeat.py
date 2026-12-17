"""Verify a fresh reconstruction against the first run, using reproducible files only."""

import argparse
from pathlib import Path
import re

from . import ledger, reference as ref
from .compare import save
from .geometry import require
from .pack import safe


def pins():
    base = ref.HERE / "evidence"
    files = {}

    def data(name):
        return ledger.read(base / (name + ".json"))

    def record(key, name):
        files[key] = ref.digest(base / (name + ".json"))

    def group(path, expected):
        for key, val in expected.items():
            files[path + "/" + key] = val

    group("check", data("tables"))
    group("check/tables", data("model6")["supplemental"])
    group(
        "r3f",
        {
            k: v
            for k, v in data("guided")["evidence"].items()
            if not k.endswith(("verify.log", "editor.stat"))
        },
    )
    for name, folder, board in [
        ("context", "context", "Context"),
        ("model4", "r4", "R4"),
        ("model5", "r5", "R5"),
        ("model6", "r6", "R6"),
        ("model7", "r7", "R7"),
        *((f"model{n}", f"r{n}", f"R{n}") for n in range(8, 13)),
    ]:
        model = data(name)
        files[f"{folder}/S44-{board}.lht"] = model["source"]
        group(
            folder + "/native",
            {k: v for k, v in model["roundtrip"]["evidence"].items() if k != "editor.stat"},
        )
    for num in (0, 4, 5, 6):
        name = "continuity" + (str(num) if num else "")
        files[f"mesh{num}/contacts.sqlite"] = data(name)["graph"]
        record(f"mesh{num}/continuity.json", name)
    for n, key, ops in ((4, "surfaces", "masks"), (5, "revision", "changes")):
        group(f"faces{n}", {"surfaces.tsv": data(key)["geometry"], ops + ".tsv": data(key)[ops]})
        record(f"faces{n}/manifest.json", key)
    group("fix", data("repair")["evidence"])
    record("fix/repair.json", "repair")
    for name in ("gaps5", "gaps6"):
        files[name + "/proximity.tsv"] = data(name)["pairs"]
        if name == "gaps6":
            record(name + "/gaps.json", name)
    for name, path, key, log in [
        ("drills", "drills/pairs.json", "pairs_sha256", "drills/drills"),
        ("convergence", "margins/positions.json", "positions", "margins/convergence"),
        ("arcs", "analytic/nearest.json", "witnesses", "analytic/arcs"),
        ("returns", "returns/routes.json", "witnesses", "returns/returns"),
        ("viafaces", "layers/contacts.sqlite", "graph", "layers/viafaces"),
    ]:
        files[path] = data(name)[key]
        record(log + ".json", name)
    files["layers/via_faces.tsv"] = data("viafaces")["mapping"]
    files["layers/lost.json"] = data("viafaces")["removed"]
    files["SMB.sqlite"] = data("ledger")["sha256"]
    files["SMB-R6.sqlite"] = data("ledger6")["sha256"]
    record("closure.json", "closure")
    group("diagram", data("schematic")["project"])
    record("diagram/schematic.json", "schematic")
    for folder, report in (("map", "pinmap"), ("pll", "clocks")):
        group(folder, data(report)["project"])
        record(f"{folder}/{report}.json", report)
    files["pll/witness.json"] = data("clocks")["witnesses"]
    for name, folder, profile in (("neck1", "mesh7", ""), ("neck2", "profile7", "-profile")):
        files[name + "/separated.json"] = data("necks" + profile)["details"]
        record(name + "/necks.json", "necks" + profile)
        files[folder + "/separated.json"] = data("stitch" + profile)["details"]
        files[folder + "/contacts.sqlite"] = data("stitch" + profile)["graph"]
        record(folder + "/stitch.json", "stitch" + profile)
    for n in (6, 7):
        files[f"lines{n}/parents.tsv"] = data(f"lineage{n}")["mapping"]
        record(f"lines{n}/lineage.json", f"lineage{n}")
    files["r8/adjustment.json"] = data("pcie")["changes"]
    record("r8/pcie.json", "pcie")
    files["launch8/openings.json"] = data("launch")["witness"]
    record("launch8/launch.json", "launch")
    for folder, key in (("native8", "pcicheck"), ("layers8", "pcicheck-profile")):
        for file, tag in (
            ("contacts.sqlite", "graph"),
            ("windows.json", "windows"),
            ("near.json", "near"),
            ("separated.json", "details"),
        ):
            files[folder + "/" + file] = data(key)[tag]
        record(folder + "/pcicheck.json", key)
    files["body/S44-R8-Through-Study.step"] = data("body")["file"]
    files["body/mounts.json"] = data("body")["points"]
    files["glb/S44-R8-Through-Study.glb"] = data("solid")["sha256"]
    for name, folder in (("body", "body"), ("solid", "glb"), ("import", "glb")):
        record(f"{folder}/{name}.json", name)
    for n, edit, check in (
        (9, "widen", "wcheck"),
        (10, "balance", "balanced"),
        (11, "islands", "finalcheck"),
    ):
        record(f"r{n}/{edit}.json", edit)
        for folder, key in ((f"native{n}", check), (f"layers{n}", check + "-profile")):
            evidence = data(key)
            aux = "affected" if n == 11 else "controls"
            group(
                folder,
                {
                    "contacts.sqlite": evidence["graph"],
                    aux + ".json": evidence[aux],
                    "near.json": evidence["near"],
                    "separated.json": evidence["details"],
                },
            )
            record(f"{folder}/{check}.json", key)
    files["r11/points.json"] = data("islands")["markers"]
    record("pairs/padcase.json", "padcase")
    for name, case in data("padcase")["cases"].items():
        files["pairs/" + name + ".lht"] = case["board"]
        group("pairs/" + name, {"whole.log": case["log"], "rats.lht": case["saved"]})
    files["bd/marks.json"] = data("backdrill")["marks"]
    record("bd/backdrill.json", "backdrill")
    for name in ("expanded", "copper", "rays"):
        files["sweep/" + name + ".json"] = data("sweep")[name]
    record("sweep/sweep.json", "sweep")
    for n in (11, 12):
        group(f"runtime{n}", data(f"runtime{n}")["evidence"])
        record(f"runtime{n}/runtime.json", f"runtime{n}")
    record("r12/omissions.json", "omissions")
    group(
        "strict12",
        {
            "contacts.sqlite": data("ringcheck")["graph"],
            "routes.json": data("ringcheck")["returns"],
            "removed.json": data("ringcheck")["removed"],
        },
    )
    record("strict12/ringcheck.json", "ringcheck")
    for name in ("expanded", "copper", "rays"):
        files["reduced/" + name + ".json"] = data("sweep-profile")[name]
    record("reduced/sweep.json", "sweep-profile")
    files["tandem/details.json"] = data("tandem")["details"]
    record("tandem/tandem.json", "tandem")
    files["fill/tiles.json"] = data("density")["tiles"]
    record("fill/density.json", "density")
    record("fab/fabrication.json", "fabrication")
    files["core/detail.json"] = data("core")["details"]
    record("core/core.json", "core")
    group("power", data("powerdraw")["project"])
    record("power/powerdraw.json", "powerdraw")
    files["fab/notes.tsv"] = data("fabrication")["tsv"]
    record("webs.json", "webs")
    return files


def gap_metadata(first, second):
    require(
        "model" not in first and dict(first, model="S44-R5") == second, "unexpected R5 report change"
    )
    return True


def audit(root):
    result = verify(root, pins())
    before = ref.HERE / "evidence/gaps5.json"
    current = root / "gaps5/gaps.json"
    gap_metadata(ledger.read(before), ledger.read(current))
    require(
        ref.digest(current) == "a2b5d328f2f751414c2cf0dbd56265a663a97ec68ad56351f57ff4e4f01f14ae",
        "unknown R5 report",
    )
    result["metadata_only"] = {
        "gaps5/gaps.json": dict(
            original=ref.digest(before), replay=ref.digest(current), added={"model": "S44-R5"}
        )
    }
    return result


def verify(root, expected):
    size = 0
    require(expected, "no files selected")
    for k, h in sorted(expected.items()):
        safe(k)
        f = root / k
        require(
            f.is_file()
            and not f.is_symlink()
            and re.fullmatch("[a-f0-9]{64}", h)
            and ref.digest(f) == h,
            "reconstruction changed " + k,
        )
        size += f.stat().st_size
    return dict(matched=len(expected), bytes=size, sha256=expected, release="BLOCKED")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("report", type=Path)
    args = p.parse_args()
    result = audit(args.folder)
    save(args.report, result)
    print(result["matched"], result["bytes"])
