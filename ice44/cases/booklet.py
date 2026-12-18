"""Portable case reader and direct local sources, without the production artwork."""

import argparse
from pathlib import Path
from urllib.parse import urlsplit

from .. import reference as ref, pack, ledger
from ..geometry import require
from . import tree, render, catalogue

NAME = "S44-decisions.zip"


def members():
    bank = tree.load()
    require(
        (tree.HERE / "index.html").read_bytes() == render.html().encode("utf-8"), "reader out of date"
    )
    require(
        (tree.HERE / "CATALOG.md").read_bytes() == catalogue.markdown().encode("utf-8"),
        "outdated decision catalogue",
    )
    # Include all local references in the accompanying guides. These are reading copies.
    paths = {
        "guide.md",
        "station.md",
        "sections.md",
        "windows-study.md",
        "flow.py",
        "buildflow.py",
        "cases/tree.py",
        "proof.sha256",
        "sources.json",
        "repeat.py",
        "observe.py",
        "whole.py",
        "catalog.py",
        "tools/capture.cjs",
        "evidence/solidview.json",
        "book.py",
        "tools/print.cjs",
        "requirements-step.txt",
        "evidence/kit.json",
        "cases/CATALOG.md",
        "cases/index.html",
        "cases/README.md",
        "cases/scenarios.json",
        "cases/questions.json",
        "cases/reserve.json",
        "evidence/cases.json",
        "evidence/case_reader.json",
    }
    for c in bank.values():
        paths.update(
            urlsplit(r["url"]).path.removeprefix("../ice44/") for r in c["refs"] if r["kind"] == "lab"
        )
    for row in tree.replay(bank)["history"]:
        paths.update(row["evidence"])
    for key in paths:
        pack.safe(key)
        require(
            Path(key).suffix in {".json", ".py", ".html", ".md", ".cjs", ".sha256", ".txt"},
            "outside review material",
        )
    return {k: ref.digest(ref.HERE / k) for k in sorted(paths)}


def make(dest):
    return pack.build(ref.HERE, members(), dest)


def inspect(path):
    manifest = ledger.read(ref.HERE / "evidence/casebook.json")
    require(
        members() == {k: v["sha256"] for k, v in manifest["entries"].items()}, "different local sources"
    )
    return pack.verify(path, manifest)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    package = make(p.parse_args().out)
    print(package["sha256"], len(package["entries"]))
