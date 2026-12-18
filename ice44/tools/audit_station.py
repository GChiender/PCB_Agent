"""Check the document and editor packages from the Windows run without executing either package."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ice44 import pack, reference as ref, station, ledger
from ice44.geometry import require
from ice44.tools import kicad_sections as sections

WINDOWS = "S44-Windows-run.zip"
SECTIONS = "S44-KiCad-sections.zip"


def serialized(data, line_end="\n"):
    body = json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True, allow_nan=False)
    return (body + "\n").replace("\n", line_end).encode("utf-8")


def receipt(record):
    """This is the observed workflow and scope, not a claim that a host field authenticates a run."""
    observed = station.masks.facts("station")["langgraph"]
    expected = dict(
        observed,
        host="Windows",
        python="3.14.6",
        engine="python",
        steps=["start", "board", "diagrams", "erc", "finish"],
        pcb_rnd="NOT_RUN",
    )
    require(serialized(record) == serialized(expected), "different Windows task")
    require(record["input"] == station.manifest()["sha256"], "different station data")
    require(
        record["versions"]
        == {"R" + str(n): station.masks.facts(f"model{n}")["source"] for n in range(6, 13)},
        "revision chain",
    )
    for name, (_, pages, terms, warnings) in station.PROJECTS.items():
        require(
            record["reports"][name] == dict(sheets=pages, terminals=terms, errors=0, warnings=warnings),
            "different report scope",
        )
    return record["project_files"]


def expected_windows(saved):
    require("receipt" in saved and receipt(saved["receipt"]) == 78, "missing Windows evidence")
    require(
        saved["receipt_sha256"] == hashlib.sha256(serialized(saved["receipt"], "\r\n")).hexdigest()
        and saved["model"] == saved["receipt"]["versions"]["R12"]
        and saved["retrieved"] == 2 + saved["receipt"]["project_files"] + 3 * len(station.PROJECTS)
        and saved["input_files"] == len(station.manifest()["entries"])
        and saved["tool_files"] == len(station.masks.facts("runner")["entries"]),
        "unmatched Windows inventory",
    )
    expected = {
        "README.md": ref.digest(ref.HERE / "windows-study.md"),
        "run.json": saved["receipt_sha256"],
        "S44-R12.lht": station.masks.facts("model12")["source"],
    }
    for name, (group, *_) in station.PROJECTS.items():
        for key, digest in station.masks.facts(group)["project"].items():
            expected[name + "/" + key] = digest
        for key in ("net.xml", "erc.json", name + ".pdf"):
            expected[name + "/" + key] = saved["outputs"][name][key]
    return expected


def scope(filename, packet, record):
    if filename == WINDOWS:
        approved = expected_windows(record)
    elif filename == SECTIONS:
        saved = record["layout"]
        sections.validate(saved)
        require(saved["signoff"] is False, "invalid disposition")
        approved = {
            **saved["sha256"],
            "README.md": ref.digest(ref.HERE / "sections.md"),
            "sections.json": hashlib.sha256(serialized(saved)).hexdigest(),
        }
        require(
            set(approved)
            == {s.board for s in sections.SECTIONS}
            | {"README.md", "anchors.tsv", "sections.json", "interface.tsv"},
            "unexpected drawing set",
        )
        for s in sections.SECTIONS:
            native = record["native"][s.label]
            require(
                native["source"] == saved["sha256"][s.board]
                and native["release"] == "BLOCKED"
                and native["signoff"] is False
                and all(
                    native[k] == saved["sections"][s.label][k]
                    for k in ("objects", "fingerprints", "layers", "line_count")
                ),
                "editor observations changed",
            )
    else:
        raise ValueError("unknown companion")
    require(
        set(packet["entries"]) == set(approved)
        and record["signoff"] is False
        and record["release"] == "BLOCKED",
        "unexpected return set",
    )
    for key, want in approved.items():
        pack.safe(key)
        require(
            re.fullmatch(r"[0-9a-f]{64}", want) and packet["entries"][key]["sha256"] == want,
            "changed source " + key,
        )


def registered():
    selected = {}
    for name, kind in ((WINDOWS, "win_station"), (SECTIONS, "ki_sections")):
        saved = station.masks.facts(kind)
        scope(name, saved["packet"], saved)
        selected[name] = saved["packet"]
    return selected


def check_libraries(name, xml):
    group = station.PROJECTS[name][0]
    files = station.masks.facts(group)["project"]
    expected = Counter(k for k in files if k.endswith(".kicad_sch"))
    expected[name + ".kicad_sch"] += 1
    symbols = sorted(k for k in files if k.endswith(".kicad_sym"))
    root = ET.fromstring(xml)
    require(
        root.tag == "export"
        and Counter(node.text for node in root.iter("source")) == expected
        and [node.text for node in root.iter("uri")] == symbols == [name + ".kicad_sym"],
        "unexpected sheet or symbol path in netlist",
    )


def audit(folder, dest=None):
    if dest is not None:
        if dest.exists() or dest.is_symlink():
            raise FileExistsError(dest)
        dest.mkdir()
    for name, packet in registered().items():
        path = folder / name
        require(path.is_file() and path.resolve() == path.absolute(), "missing package")
        targets = {}
        if dest is not None:
            out = dest / ("Windows" if name == WINDOWS else "KiCad")
            out.mkdir()
            for key in packet["entries"]:
                pack.safe(key)
                targets[key] = out / key
                targets[key].parent.mkdir(exist_ok=True, parents=True)
        pack.verify(path, packet, targets)
    saved = station.masks.facts("win_station")
    if dest is not None:
        require(station.verify_products(dest / "Windows", False) == 78, "missing Windows primaries")
        require(ledger.read(dest / "Windows/run.json") == saved["receipt"], "receipt content changed")
        indexed = sections.verify(dest / "KiCad")
        require(indexed == station.masks.facts("ki_sections")["layout"], "different projection metadata")
        for name in station.PROJECTS:
            xml = (dest / "Windows" / name / "net.xml").read_bytes()
            check_libraries(name, xml)
    return dict(
        status="HOLD",
        release="BLOCKED",
        signoff=False,
        source=saved["model"],
        projects=78,
        interface=8735,
        extracted=dest is not None,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packages", type=Path)
    parser.add_argument("--extract", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.packages, args.extract), indent=2))
