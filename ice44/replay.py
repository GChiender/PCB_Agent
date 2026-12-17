"""Audit published evidence without loading private artwork or trusting summary counts."""

from collections import Counter
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from . import guided, layout, ledger, native, reference as ref, view
from .geometry import require

TRIALS = {"baseline": 2048, "hole": 2048, "pitch": 0, "pitch-hole": 0, "stock": 20480}


def raw(path, sha, *, archive=False):
    require(path.is_file() and not path.is_symlink(), "missing native evidence " + path.name)
    packed = path.read_bytes()
    data = gzip.decompress(packed)
    require(
        hashlib.sha256(packed if archive else data).hexdigest() == sha,
        "mismatched evidence " + path.name,
    )
    return data.decode("utf-8")


def hits(text):
    require(
        not re.search(r"(?m)^\s*[EW]:", text) and "DRC: 12/12 invalid_text_chars -1/-1" in text,
        "interrupted or warned",
    )
    return dict(Counter(re.findall(r"(?m)^\d+: ([^:\n]+):", text)))


def controls(root):
    base = root / "evidence/trials"
    data = ledger.read(base / "controls.json")
    require([v["case"] for v in data] == list(TRIALS), "missing control")
    for trial in data:
        tag = trial["case"]
        measured = hits(raw(base / (tag + ".log.gz"), trial["log_sha256"], archive=True))
        require(
            measured == trial["violations"]
            and sum(measured.values()) == trial["total"] == TRIALS[tag]
            and trial["center_pitch_mm"] == (0.35 if "pitch" in tag else 0.25)
            and trial["antipad_mm"] == (1.10 if "hole" in tag else 1.0)
            and trial["rules"] == ("defaults" if tag == "stock" else "exercise"),
            "incorrect control " + tag,
        )
    return dict(TRIALS)


def iterations(root):
    base = root / "evidence/trials"
    table = ledger.read(base / "iterations.json")
    want = {"r3c": (12, 21, 19), "r3e": (0, 21, 19), "r3f": (0, 0, 0)}
    require(set(table) == set(want), "missing independent screen")
    actions = []
    for tag, (added, short, overlap) in want.items():
        d = table[tag]
        log = raw(base / (tag + ".log.gz"), d["evidence"]["native/verify.log"])
        guided.log_check(log)
        decision = "REROUTE" if added or short else "GEOMETRY_ONLY"
        require(
            d["screen"]
            == dict(
                mid=added,
                added=added,
                removed=0,
                same_layer=short,
                same_layer_overlap=overlap,
                decision=decision,
            ),
            "incorrect comparison " + tag,
        )
        actions.append(decision)
    return actions


def pinout(text):
    require(
        text.startswith("tEDAx v1\nbegin netlist v1 ") and text.strip().endswith("end netlist"),
        "bad native netlist",
    )
    observed = Counter(
        tuple(line.split()[1:]) for line in text.splitlines() if line.strip().startswith("conn ")
    )
    expected = Counter()
    for pair in layout.attempt()["pairs"]:
        for sign in "PN":
            tag = pair["id"] + "_" + sign
            for end in (pair["asic_boundary"], pair["connector"]):
                expected[tag, end, tag] += 1
    require(sum(expected.values()) == 4096 and observed == expected, "wrong terminals")
    return True


def draw(dest):
    ref.frozen()
    expected = ledger.read(ref.HERE / "evidence/native.json")
    result = layout.write(layout.revised(layout.attempt()), dest)
    require(ref.digest(dest) == expected["board_sha256"], "changed practice drawing")
    return result


def r2(root):
    ref.frozen(root)
    base = root / "evidence"
    saved = ledger.read(base / "native.json")
    require(
        saved["revision"] == "S44-R2"
        and saved["rules_mm"] == native.RULES
        and saved["release"] == "BLOCKED"
        and ref.digest(root / "output/S44.lht") == saved["board_sha256"],
        "wrong R2",
    )
    for key in ("editor.stat", "stackup.tdx", "nets.tdx"):
        require(ref.digest(base / key) == saved["evidence"][key], "changed " + key)
    layers = layout.stack_names((base / "stackup.tdx").read_text())
    require(layers == ["Cu" + r["name"][1:] for r in layout.attempt()["layers"]], "R2 stack order")
    pinout((base / "nets.tdx").read_text())
    guided.log_check(raw(base / "verify.log.gz", saved["evidence"]["verify.log"]))
    with TemporaryDirectory() as d:
        return draw(Path(d) / "S44.lht")


def public(root):
    data = view.unpack(root / "index.html")
    require(data == json.loads(json.dumps(view.public())), "viewer and published R2 disagree")
    return dict(mode=data["mode"], pairs=len(data["pairs"]), layers=len(data["layers"]))


def editor_controls(eda, folder):
    """Native replay in an empty destination. The R1 file is intentionally invalid."""
    ref.frozen()
    folder.mkdir()
    for key in TRIALS:
        board = layout.attempt()
        if "pitch" in key:
            board = layout.revised(board)
        if "hole" in key:
            for p in board["pairs"]:
                for sign in "PN":
                    for via in p[sign]["vias"]:
                        via["antipad"] = 1.10
        art = layout.Artwork()
        art.draw(board)
        path = folder / (key + ".lht")
        path.write_text(art.text())
        flags = (
            []
            if key == "stock"
            else [x for k, v in native.RULES.items() for x in ("-c", f"design/{k}={v}mm")]
        )
        result = subprocess.run(
            [eda.resolve(strict=True), "--gui", "batch", *flags, path.resolve()],
            cwd=folder,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            input="DRC(simple)\nQuit()\n",
            check=True,
            timeout=900,
        )
        (folder / (key + ".log")).write_text(result.stdout)
        got = hits(result.stdout)
        require(sum(got.values()) == TRIALS[key], "wrong control result " + key)
        print(key, got)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--controls", type=Path, nargs=2, metavar=("EDA", "NEW_OUTPUT"))
    args = p.parse_args()
    if args.controls:
        editor_controls(*args.controls)
    else:
        root = ref.HERE
        print(
            json.dumps(
                dict(
                    drawing=r2(root),
                    viewer=public(root),
                    controls=controls(root),
                    iterations=iterations(root),
                ),
                indent=2,
            )
        )
