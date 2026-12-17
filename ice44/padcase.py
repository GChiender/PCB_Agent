"""A two-net excerpt of this switch motherboard only. Compare overlap and true disconnection."""

import argparse
from pathlib import Path
import re
from . import guided, islands, observe, reference as ref, whole, widen
from .geometry import require
from .compare import save


def excerpt(board):
    names = {v[2] for v in islands.FEEDS.values()}
    parts = set()
    terminals = []

    def wanted(line):
        return any(line.startswith("ha:" + n + " { li:conn {") for n in names)

    with board.open() as source:
        for line in source:
            if wanted(line):
                entries = re.findall(r" (\w+)-(\w+);", line)
                parts.update(a for a, b in entries)
                terminals.extend(entries)
    require(len(parts) == 15 and len(terminals) == len(set(terminals)) == 18, "changed network")
    omit = copper = nets = False
    with board.open() as source:
        for row in source:
            if row.startswith("ha:netlists"):
                nets = True
            if nets and row.startswith("ha:") and "li:conn" in row and not wanted(row):
                continue
            if row.startswith("ha:subc."):
                block = row
                omit = True
                continue
            if (
                row.startswith(" ha:attributes {refdes=")
                and re.search("refdes=([^;]+)", row)[1] in parts
            ):
                yield block
                omit = False
            if omit:
                if row == "}\n":
                    omit = False
                continue
            if row.startswith("ha:Cu01_TOP "):
                copper = True
            if row.startswith(("ha:Outline ", "ha:layer_stack")):
                copper = False
            via = row.startswith("ha:padstack_ref.") and "s44_id=" in row
            if via or (copper and row.startswith(("ha:line.", "ha:polygon."))):
                if not any("s44_net=" + n + ";" in row[-360:] for n in names):
                    continue
            yield row


def altered(text, feeds, disconnect):
    if disconnect:
        replacements = [
            ("{ 249.7582mm; 164.4142mm }", "{ 250.8504mm; 164.4142mm }"),
            (
                "{ 250.7742mm; 165.0238mm } { 250.6218mm; 165.1762mm } { 249.7582mm; 165.1762mm }",
                "{ 250.8504mm; 165.0238mm }",
            ),
            (
                "{ 249.193558mm; 32.998156mm } { 249.320558mm; 33.125156mm } { 249.320558mm; 33.988756mm } { 248.558558mm; 33.988756mm }",
                "{ 249.193558mm; 32.871156mm } { 248.558558mm; 32.871156mm }",
            ),
        ]
        for old, new in replacements:
            require(text.count(old) == 1, "control cut moved")
            text = text.replace(old, new)
    if feeds:
        marker = "ha:polygon.963256"
        require(text.count(marker) == 1, "feed target moved")
        text = text.replace(marker, "".join(islands.feeds()) + marker)
    return text


def check(case, text, rats):
    clear = "The layout is complete and has no shorted nets." in text
    require(
        text.count("--- netlist check ---") == 1
        and "DRC: 12/12 invalid_text_chars -1/-1" in text
        and not re.search(r"(?m)^[EW]:", text),
        "editor error",
    )
    want = {"unmodified": (0, 2), "inside": (0, 0), "open": (2, 0), "bridged": (0, 0)}
    n = len(whole.HEAD.findall(text))
    require(
        case in want
        and want[case] == (rats, n)
        and clear == (rats == 0)
        and ("2 rat lines remaining" in text) == (rats == 2),
        "wrong control verdict",
    )
    if n:
        require(
            observe.groups(text)
            == [(1, "broken net", ((963256,), (60614,))), (2, "broken net", ((963371,), (6729,)))],
            "unexpected joint reports",
        )
    return rats, n


def run(board, eda, output):
    root = widen.evidence("model10")["source"]
    require(ref.digest(board) == root, "wrong parent")
    output.mkdir()
    original = "".join(excerpt(board))
    cases = {}
    for name, feed, cut in [
        ("unmodified", False, False),
        ("inside", True, False),
        ("open", False, True),
        ("bridged", True, True),
    ]:
        path = output / (name + ".lht")
        with path.open("x") as f:
            f.write(altered(original, feed, cut))
        folder = (output / name).resolve()
        whole.execute(eda, path, folder)
        log = folder / "whole.log"
        saved = folder / "rats.lht"
        rats, n = check(name, log.read_text(), saved.read_bytes().count(b"ha:rat."))
        cases[name] = dict(
            feed=feed,
            cut=cut,
            board=ref.digest(path),
            log=ref.digest(log),
            saved=ref.digest(saved),
            rats=rats,
            broken=n,
        )
    report = dict(
        source=root,
        networks=2,
        contacts=18,
        parts=15,
        rules_mm=guided.RULES,
        cases=cases,
        release="BLOCKED",
    )
    save(output / "padcase.json", report)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("board", "eda", "output"):
        p.add_argument(key, type=Path)
    print(run(**vars(p.parse_args())))
