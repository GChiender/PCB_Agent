"""Run or replay one native full-board check on R4 to R12. Keep raw output private."""

import argparse
from collections import Counter
from pathlib import Path
import re
import subprocess

from . import guided, ledger, reference as ref
from .compare import save
from .geometry import require

HEAD = re.compile(r"^(\d+): ([^:\n]+): [^\n]+$", re.M)
SHORT = re.compile(r'^W: SHORT: net "([^"]+)" is shorted to "([^"]+)"', re.M)


def scope(model):
    """pcb-rnd enumerates the part and its origin, X and Y marks too."""
    numbers = model["roundtrip"]["counts"]
    return (
        sum(numbers[k] for k in ("line", "padstack_ref", "polygon"))
        + 4 * model["counts"]["pin_bearing_parts"]
    )


def detailed(text, object_count=None):
    """Validate progress and the entire printed finding block, including multiples."""
    rows = list(HEAD.finditer(text))
    reports = []
    cleaned = re.sub(r"(?m)^S44_OBJECTS [^\n]*\n", "", text)
    blocks = list(HEAD.finditer(cleaned))
    require(len(rows) == len(blocks), "mismatched observer records")
    for i, match in enumerate(blocks, 1):
        num, kind = match.groups()
        require(int(num) == i, "unsafe finding sequence")
        chunk = cleaned[match.end() + 1 : blocks[i].start() if i < len(blocks) else None]
        lines = chunk.strip().splitlines()
        require(
            chunk.endswith("\n\n")
            and len(lines) >= 2
            and lines[0].startswith("within (")
            and not lines[-1].startswith(("within ", "at ", "required value ", "measured value ")),
            "incomplete DRC record",
        )
        reports.append((int(num), kind, chunk))
    limits = {
        "hole_overlap": (1, 55918, ("pair hole", "overlapping holes")),
        "net_break": (2, 5837, ("broken net",)),
        "net_short": (3, 5837, ("shorted nets",)),
    }
    seen = Counter(kind for n, kind, _ in reports)
    stage = 0
    prior = None
    events = list(re.finditer(r"(?m)^DRC: (\d+)/12 (\w+) (-?\d+)/(-?\d+)(?: Violations: (\d+))?$", text))
    comparing_holes = False
    for match in events:
        step, key, value, total, violations = match.groups()
        s, current, group = int(step), int(value), int(total)
        require(stage <= s <= 12 and (s, key, current, group) != prior, "inconsistent DRC progress")
        prior = (s, key, current, group)
        stage = s
        # drc_query.conf: "let A" filters all objects for PSTK with a
        # positive circular bore. Only the following assertion compares A/B.
        # A once-per-second log tick may land in either iterator.
        if key == "hole_overlap":
            if object_count is not None and group == object_count:
                require(
                    s == 1 and not comparing_holes and 0 < current < group and violations == "0",
                    "unexpected hole selection progress",
                )
                continue
            comparing_holes = True
        elif key == "invalid_polygons" and object_count is not None:
            require(
                s == 10 and group == object_count and 0 <= current <= group, "wrong polygon query scope"
            )
        if key in limits:
            pos, want, classes = limits[key]
            require(
                s == pos
                and group == want
                and 0 <= current <= want
                and int(violations or 0) <= sum(seen[k] for k in classes),
                "wrong scope or missing reports",
            )
    require(events and comparing_holes, "no hole comparison progress")
    require(
        events[-1].groups()[:4] == ("12", "invalid_text_chars", "-1", "-1")
        and len(events) == len(re.findall(r"(?m)^DRC:", text))
        and (not rows or events[-1].end() < rows[0].start()),
        "no terminal progress",
    )
    return reports


def parse(text, rats, object_count=None):
    require(
        text.count("--- netlist check ---") == 1 and rats >= 0 and not re.search(r"(?m)^\s*E:", text),
        "native input error",
    )
    progress = [
        r"1/12 hole_overlap \d+/55918",
        r"2/12 net_break \d+/5837",
        r"3/12 net_short \d+/5837",
        r"12/12 invalid_text_chars -1/-1",
    ]
    pos = 0
    for step in progress:
        event = re.search("(?m)^DRC: " + step, text[pos:])
        require(event, "missing stage or incorrect scope " + step)
        pos += event.end()
    pairs = sorted({tuple(sorted(match)) for match in SHORT.findall(text)})
    warnings = len(re.findall("(?m)^W:", text))
    clean = "The layout is complete and has no shorted nets." in text
    found = [(n, k) for n, k, _ in detailed(text, object_count)]
    require(
        len({n for n, k in found}) == len(found) and text.endswith("\n\n" if found else "\n"),
        "duplicate or truncated findings",
    )
    totals = Counter(k for n, k in found)
    counts = [int(n) for n in re.findall(r"Violations: (\d+)", text)]
    require(max(counts, default=0) <= len(found), "missing results")
    connected = clean and not warnings and not rats
    return dict(
        rats=rats,
        warnings=warnings,
        shorted_pairs=[list(p) for p in pairs],
        native_connected=connected,
        violations=dict(totals),
        total=len(found),
        clear=connected and not found,
        release="BLOCKED",
    )


def verify(model, revision):
    require(revision in (4, 5, 6, 7, 8, 9, 10, 11, 12), "choose R4 to R12")
    want = ledger.read(ref.HERE / "evidence" / f"model{revision}.json")
    src = model / "native/roundtrip.lht"
    require(
        want.get("revision") == f"S44-R{revision}"
        and ref.digest(model / f"S44-R{revision}.lht") == want["source"]
        and ref.digest(src) == want["roundtrip"]["evidence"]["roundtrip.lht"],
        "unfamiliar editor input",
    )
    return src, want


def execute(eda, src, dest):
    require(not re.search(r"[,()\r\n\x00]", str(dest)), "invalid output path")
    dest.mkdir()
    flags = [arg for k, v in guided.RULES.items() for arg in ("-c", f"design/{k}={v}mm")]
    cmd = f"AddRats(AllRats)\nSaveTo(LayoutAs,{dest}/rats.lht,lihata)\nDRC(simple)\nQuit()\n"
    with (dest / "whole.log").open("x") as log:
        subprocess.run(
            [eda.resolve(strict=True), "--gui", "batch", *flags, src.resolve()],
            cwd=dest,
            input=cmd,
            stdout=log,
            stderr=subprocess.STDOUT,
            text=True,
            check=True,
            timeout=32400,
        )


def evaluate(model, revision, output, eda=None):
    from . import verdict

    verdict.seal(ref.HERE)
    src, want = verify(model, revision)
    registered = ledger.read(ref.HERE / "evidence/whole.json")[f"R{revision}"]
    output = output.resolve()
    if eda:
        execute(eda, src, output)
    saved = output / "rats.lht"
    log = output / "whole.log"
    saved_sha = ref.digest(saved)
    require(saved_sha == registered["rats_sha256"], "wrong or truncated editor return")
    with saved.open("rb") as f:
        require(f.readline().startswith(b"ha:pcb-rnd-board-v8"), "unknown save format")
        rats = sum(line.count(b"ha:rat.") for line in f)
    text = log.read_text()
    data = parse(text, rats, scope(want))
    traced = len(re.findall("(?m)^S44_BEGIN ", text))
    if traced:
        require(
            re.findall(r"(?m)^S44_BEGIN (.+)$", text) == re.findall(r"(?m)^S44_END (.+)$", text)
            and traced == 5837,
            "incomplete telemetry",
        )
    result = dict(
        data,
        revision=want["revision"],
        source=want["source"],
        progress_nets=traced,
        rules_mm=guided.RULES,
        editor_input=want["roundtrip"]["evidence"]["roundtrip.lht"],
        rats_sha256=saved_sha,
        log_sha256=ref.digest(log),
    )
    # Progress times (and optional per-net telemetry) depend on the local build.
    # Exact saved board bytes, measurements and import provenance must still agree.
    expected = dict(registered, log_sha256=result["log_sha256"], progress_nets=traced)
    require(result == expected, "native measurement differs from registered revision")
    if not eda:
        receipt = output / "findings.json"
        require(
            receipt.is_file() and not receipt.is_symlink() and ledger.read(receipt) == result,
            "missing or stale native run receipt",
        )
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("model", type=Path)
    p.add_argument("revision", type=int, choices=(4, 5, 6, 7, 8, 9, 10, 11, 12))
    p.add_argument("output", type=Path)
    p.add_argument("--eda", type=Path, help="omit only to score existing logs")
    args = p.parse_args()
    result = evaluate(**vars(args))
    if args.eda:
        save(args.output / "findings.json", result)
    print(result)
