"""S44-R12. Preserve the through-plating span while removing only explicitly absent rings.
The pcb-rnd runtime witness probes both shape APIs on all 44 groups without CAM exports.
"""

import argparse
from collections import Counter
from pathlib import Path
import re
import subprocess

from . import assembly, ledger, native, reference as ref, viafaces
from .compare import save
from .geometry import require


def facts(name):
    return ledger.read(ref.HERE / "evidence" / (name + ".json"))


def bits(a, b):
    require(1 <= a <= b <= 44, "invalid copper interval")
    return (1 << b) - (1 << (a - 1))


def mask(a, b, omitted):
    full = bits(a, b)
    require(
        len(set(omitted)) == len(omitted) and all(a < z < b for z in omitted), "ambiguous plane omission"
    )
    return full ^ sum(1 << (z - 1) for z in omitted)


def annotate(row, omitted):
    require(row.count("li:thermal { }") == 1, "unexpected prior via properties")
    shapes = " ".join(f"li:{z - 1} {{ on; noshape; }}" for z in omitted)
    return row.replace("li:thermal { }", "li:thermal { " + shapes + " }")


def read_omissions(profile):
    require(
        ref.digest(profile) == facts("viafaces")["mapping"] == facts("omissions")["profile"],
        "unverified via table",
    )
    with profile.open() as src:
        next(src)
        rows = (r.rstrip("\n").split("\t") for r in src)
        result = {row[0]: tuple(map(int, row[-1].split(","))) for row in rows if row[-1]}
    require(len(result) == 9436 and sum(map(len, result.values())) == 94360, "ring coverage")
    return result


def design(verified, profile):
    ref.checked_tables(verified)
    for file, expected in facts("model11")["supplemental"].items():
        require(ref.digest(verified / "tables" / file) == expected, "pad data has changed")
    require(ref.digest(profile) == facts("viafaces")["mapping"], "unknown layer definitions")
    result = {}
    missing = {}
    with profile.open() as src:
        require(next(src).startswith("id\tnet\tprofile\t"), "bad table header")
        for row, source in zip(src, viafaces.apertures(verified / "tables"), strict=True):
            k, n, code, x, y, a, b, d, w, skip = source
            require(
                row.rstrip("\n").split("\t") == [*map(str, source[:-1]), ",".join(map(str, skip))],
                "layer map differs from BRD profile",
            )
            result[k] = (bits(a, b), mask(a, b, skip), 1, 0)
            if skip:
                missing[k] = skip
    for k, _, n, label, point, side, angle, profile_data, err, part, *_ in assembly.pins(
        verified / "tables"
    ):
        code, _, drill = profile_data[:3]
        if code == "MTH147C137N" and part.startswith("J"):
            continue
        through = bits(1, 44) if drill else 0
        pad = through if through else 1 << (43 * side)
        result["P" + k] = (through, pad if n != "0" else 0, int(n != "0"), int(profile_data[-3] == 12))
    require(
        len(result) == 90054 and len(missing) == 9436 and sum(map(len, missing.values())) == 94360,
        "wrong source coverage",
    )
    return result, missing


def transform(data, target, missing):
    updated = set()
    title = 0
    layers = []
    for row in data:
        if row.startswith("ha:meta "):
            require("title={S44-R11 |" in row and "DO NOT FAB" in row, "wrong source title")
            row = row.replace("title={S44-R11 |", "title={S44-R12 |")
            title += 1
        if row.startswith("ha:Cu"):
            pair = re.match(r"ha:Cu(\d\d)_\w+ \{ lid=(\d+);", row)
            require(pair, "unexpected layer header")
            layers.append(tuple(map(int, pair.groups())))
        if row.startswith("ha:padstack_ref.") and " s44_id=V" in row:
            hit = re.search(r" s44_id=(V\d+);", row)
            require(hit, "unknown via")
            key = hit[1]
            if key in missing:
                require(key not in updated, "duplicate via key")
                row = annotate(row, missing[key])
                updated.add(key)
        target.write(row)
    require(title == 1 and updated == missing.keys(), "repeated title or incomplete via mapping")
    require(layers == [(i + 1, i) for i in range(44)], "mask ID differs from copper number")


def build(verified, profile, base, output):
    info = facts("model11")
    board = base / "S44-R11.lht"
    require(ref.digest(board) == info["source"], "unexpected R11")
    _, missing = design(verified, profile)
    output.mkdir()
    path = output / "S44-R12.lht"
    with board.open() as src, path.open("x") as dst:
        transform(src, dst, missing)
    info.pop("verified_prototypes")
    info.pop("roundtrip")
    info.update(revision="S44-R12", predecessor=info["source"], source=ref.digest(path))
    info["omitted_rings"] = sum(len(s) for s in missing.values())
    save(output / "model.json", info)
    record = dict(
        source=info["source"],
        predecessor=info["predecessor"],
        model="S44-R12",
        profile=ref.digest(profile),
        vias=len(missing),
        omitted=info["omitted_rings"],
        by_layer=dict(Counter(z for skip in missing.values() for z in skip)),
        release="BLOCKED",
    )
    save(output / "omissions.json", record)
    return record


def compare(rows, expected):
    objects = set()
    ids = set()
    drills = lands = slots = 0
    for row in rows:
        cols = row.split()
        require(len(cols) == 8 and cols[0] == "S44_RUNTIME", "bad runtime row")
        _, key, idx, holes, pads, groups, plated, slot = cols
        require(
            key in expected and key not in objects and int(idx) > 0 and int(idx) not in ids,
            "unknown or duplicate pad",
        )
        require(
            all(re.fullmatch("[0-9a-f]{11}", s) for s in (holes, pads, groups)), "invalid copper mask"
        )
        require(pads == groups, "layer and group APIs disagree at " + key)
        observed = (int(holes, 16), int(pads, 16), int(plated), int(slot))
        require(
            observed == expected[key],
            f"incorrect physical coverage at {key}, got {observed}, expected {expected[key]}",
        )
        objects.add(key)
        ids.add(int(idx))
        slots += int(slot)
        drills += observed[0].bit_count()
        lands += observed[1].bit_count()
    require(objects == expected.keys(), "incomplete run")
    return dict(objects=len(ids), drill_faces=drills, copper_faces=lands, slot_references=slots)


def check(verified, profile, model, revision, output, eda=None):
    require(revision in (11, 12), "use baseline or profiled edit")
    expected, missing = design(verified, profile)
    want = facts(f"model{revision}")
    name = f"S44-R{revision}"
    inputs = {"direct": model / (name + ".lht"), "saved": model / "native/roundtrip.lht"}
    require(
        ref.digest(inputs["direct"]) == want["source"]
        and ref.digest(inputs["saved"]) == want["roundtrip"]["evidence"]["roundtrip.lht"],
        "untrusted board",
    )
    if revision == 11:
        for key in missing:
            d, _, plated, slot = expected[key]
            expected[key] = (d, d, plated, slot)
    if eda:
        output.mkdir()
    results = {}
    witness = {}
    for kind, board in inputs.items():
        log = output / (kind + ".log")
        if eda:
            with log.open("x") as f:
                subprocess.run(
                    [
                        str(eda.resolve(strict=True)),
                        "-x",
                        "stat",
                        "--outfile",
                        str((output / (kind + ".stat")).resolve()),
                        str(board.resolve()),
                    ],
                    cwd=output,
                    stdout=f,
                    stderr=subprocess.STDOUT,
                    check=True,
                    timeout=1800,
                )
        lines = log.read_text().splitlines()
        require(
            [s for s in lines if s.startswith("S44_LAYER ")]
            == [f"S44_LAYER {z + 1} {z} {item['name']}" for z, item in enumerate(want["layers"])],
            "editor copper layer IDs or order",
        )
        require(
            native.quiet(
                "\n".join(s for s in lines if not s.startswith(("S44_LAYER ", "S44_RUNTIME ")))
            ),
            "editor error",
        )
        results[kind] = compare((s for s in lines if s.startswith("S44_RUNTIME ")), expected)
        witness[log.name] = ref.digest(log)
    require(results["direct"] == results["saved"], "runtime coverage changed after editing")
    report = dict(
        results["saved"],
        model=name,
        source=want["source"],
        saved=ref.digest(inputs["saved"]),
        profile=ref.digest(profile),
        omissions=94360 if revision == 12 else 0,
        checked_twice=True,
        group_and_layer=True,
        evidence=witness,
        release="BLOCKED",
    )
    if eda:
        save(output / "runtime.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for action in ("build", "check"):
        p = commands.add_parser(action)
        for item in ("verified", "profile", "base" if action == "build" else "model", "output"):
            p.add_argument(item, type=Path)
        if action == "check":
            p.add_argument("--revision", choices=(11, 12), type=int, required=True)
            p.add_argument("--eda", type=Path)
    args = vars(parser.parse_args())
    print((build if args.pop("command") == "build" else check)(**args))
