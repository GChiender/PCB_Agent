"""Compare full R12 DRC from two independent observer builds against the unobserved run."""

import argparse
from pathlib import Path

from . import locate, ledger, reference as ref, whole
from .compare import save
from .geometry import require


def agree(plain, first, second):
    require(first != second, "observer log reused")
    groups = locate.same_output(plain, first)
    require(groups and groups == locate.same_output(plain, second), "changed object association")
    return len(groups)


def run(model, plain, tagged, rebuilt):
    locations = ledger.read(ref.HERE / "evidence/locations12.json")
    registered = ledger.read(ref.HERE / "evidence/whole.json")["R12"]
    require(
        locations["paired"]
        and registered["log_sha256"] == locations["tagged"]
        and registered["source"] == locations["source"],
        "missing R12 pairing",
    )
    folders = (plain, tagged, rebuilt)
    require(len({f.resolve() for f in folders}) == 3, "use three distinct runs")
    third = whole.evaluate(model, 12, rebuilt)
    require(third == dict(registered, log_sha256=third["log_sha256"]), "changed results")
    signatures = [locations["plain"], locations["tagged"], third["log_sha256"]]
    require(len(set(signatures)) == 3, "identical raw logs are not separate evidence")
    logs = []
    for folder, sig in zip(folders, signatures):
        path = folder / "whole.log"
        require(
            ref.digest(path) == sig
            and ref.digest(folder / "rats.lht") == registered["rats_sha256"]
            and ledger.read(folder / "findings.json") == dict(registered, log_sha256=sig),
            "stale native report",
        )
        logs.append(path.read_text())
    rows = agree(*logs)
    require(
        rows == locations["findings"] == registered["total"] == 621 and locations["objects"] == 2 * rows,
        "incomplete linking",
    )
    return dict(
        source=third["source"],
        plain=signatures[0],
        tagged=signatures[1],
        rebuilt=third,
        matched=rows,
        objects=2 * rows,
        positions=locations["index"],
        release="BLOCKED",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("model", "plain", "tagged", "rebuilt", "report"):
        p.add_argument(name, type=Path)
    args = p.parse_args()
    save(args.report, run(args.model, args.plain, args.tagged, args.rebuilt))
