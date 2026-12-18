"""Single-board, post-submission drawing replay for a second 64-bit workstation.

The compact inputs contain the settled curves, repaired planes and change data.
They contain neither an EDA drawing nor a renderer. No network or CAM operations.
"""

import hashlib
import math
import os
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import (
    balance,
    clocks,
    context,
    core,
    flow,
    islands,
    lands,
    layout,
    ledger,
    masks,
    native,
    pack,
    pcie,
    pinmap,
    powerdraw,
    reference as ref,
    refined,
    sheets,
    stitch,
    verdict,
    widen,
)
from .compare import rows, save
from .geometry import require

BUNDLE = "S44-geometry.zip"
RECORD = "station-inputs.json"
STAGED = ("pad_profiles.json", "signals.json")


def sources():
    verdict.seal(ref.HERE)
    pins = ledger.read(ref.HERE / "evidence/repeat.json")["sha256"]
    tables = "components layers nets pads pins poses traces vias".split()
    names = [f"check/tables/{k}.tsv" for k in tables]
    names += [
        "faces5/surfaces.tsv",
        "fix/trunks.json",
        "layers/via_faces.tsv",
        "lines7/parents.tsv",
        "r8/adjustment.json",
        "r10/balance.json",
        "r11/points.json",
        "core/detail.json",
        "pll/witness.json",
    ]
    return {key: pins[key] for key in names}


def prepare(run, dest):
    """Only the originating workstation needs GEOS, for validating pad definitions."""
    inputs = sources()
    for key, expected in inputs.items():
        require(ref.digest(run / key) == expected, "changed training input " + key)
    ref.checked_tables(run / "check")
    pads = lands.Catalog(run / "check/tables")
    sets = sheets.read_groups(run / "SMB-R6.sqlite")
    data = [r for sockets in sets.values() for items in sockets.values() for r in items]
    dest.mkdir()
    with TemporaryDirectory(dir=dest) as scratch:
        root = Path(scratch)
        for key in inputs:
            (root / key).parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(run / key, root / key)
        save(root / STAGED[0], dict(groups=pads.groups, outlines=pads.outlines))
        save(root / STAGED[1], data)
        inputs.update({key: ref.digest(root / key) for key in STAGED})
        result = pack.build(root, inputs, dest / BUNDLE)
    save(dest / RECORD, result)
    return result


INPUT_DIGEST = "b12fb0c09daa1e550cec1c68a842316011a483ede8e6bc0e04a443ca8ea76ebd"


def manifest():
    path = ref.HERE / "evidence" / RECORD
    require(ref.digest(path) == INPUT_DIGEST, "unregistered training data")
    data = ledger.read(path)
    source = sources()
    require(
        set(data["entries"]) == source.keys() | set(STAGED)
        and all(data["entries"][k]["sha256"] == h for k, h in source.items()),
        "mixed training inputs",
    )
    return data


def unpack(bundle, folder):
    data = manifest()
    targets = {k: folder / k for k in data["entries"]}
    for target in targets.values():
        target.parent.mkdir(parents=True, exist_ok=True)
    pack.verify(bundle, data, targets)


def rings(raw):
    """The frozen surface table contains only little-endian, simple, closed Polygon WKB."""
    require(len(raw) >= 9 and raw[:5] == b"\x01\x03\0\0\0", "not a 2D WKB polygon")
    count = struct.unpack_from("<I", raw, 5)[0]
    require(0 < count <= len(raw) // 68, "ring count")
    at = 9
    for i in range(count):
        require(at + 4 <= len(raw), "missing count")
        n = struct.unpack_from("<I", raw, at)[0]
        at += 4
        end = at + 16 * n
        require(n >= 4 and end <= len(raw), "truncated polygon")
        pts = list(struct.iter_unpack("<dd", memoryview(raw)[at:end]))
        at = end
        require(
            pts[0] == pts[-1] and all(0 <= x <= 370 and 0 <= y <= 265 for x, y in pts),
            "out of bounds or open ring",
        )
        x0, y0 = pts[0]
        area = math.fsum(
            (x - x0) * (v - y0) - (u - x0) * (y - y0) for (x, y), (u, v) in zip(pts, pts[1:])
        )
        require(area != 0, "empty contour")
        pts.pop()
        # Exterior and windows have opposite winding. Swap BRD X/Y for the editor.
        if (area > 0) != (i > 0):
            pts.reverse()
        yield [(y, x) for x, y in pts]
    require(at == len(raw), "trailing geometry")


class FrozenPads(lands.Catalog):
    def __init__(self, profile):
        self.groups = profile["groups"]
        self.outlines = profile["outlines"]
        require(len(self.outlines) == 8 and self.outlines.keys() <= self.groups.keys(), "pad families")


class Drawing(refined.Revised):
    def __init__(self, folder):
        context.Context.__init__(self, folder / "check/tables")
        self.catalog = FrozenPads(ledger.read(folder / STAGED[0]))
        self.faces = folder / "faces5"

    def fill(self):
        for layer, key, net, _, hex_wkb in rows(self.faces, "surfaces"):
            z = int(layer)
            boundaries = []
            for loop in rings(bytes.fromhex(hex_wkb)):
                boundaries.append(layout.contour(loop))
                self.vertex[z] += len(loop)
            self.traces[z].append(
                f"ha:polygon.{self.new()} {{ clearance=0; li:geometry {{ {' '.join(boundaries)} }} "
                f"ha:flags {{ }} ha:attributes {{ s44_net={self.names[net]}; s44_region=R{key}; }} }}"
            )
            self.areas[z] += 1
            self.windows[z] += len(boundaries) - 1


def base(root, signals, path):
    design = Drawing(root)
    design.terminals()
    design.barrels()
    design.wires(ledger.read(root / "fix/trunks.json"), {r["label"]: r for r in signals})
    design.fill()
    expected = masks.facts("model6")
    require(design.stack() == expected["layers"], "layer geometry count mismatch")
    with path.open("x", encoding="ascii", newline="\n") as out:
        out.write(design.text(title="S44-R6 | local practice changes", prototypes=design.prototypes))


def observed(lines, number, expected, history):
    state = hashlib.sha256()
    for row in lines:
        state.update(row.encode("ascii"))
        yield row
    require(state.hexdigest() == expected, f"R{number} geometry changed")
    history["R" + str(number)] = expected


def route(root, target):
    """Regenerate R6 from elements and apply the actual R7–12 edit functions in order."""
    parent = root / "parent.lht"
    base(root, ledger.read(root / STAGED[1]), parent)
    print("R6 geometry assembled", file=sys.stderr, flush=True)
    history = {}

    def checkpoint(lines, n):
        return observed(lines, n, masks.facts("model" + str(n))["source"], history)

    reinforcement = stitch.line(*stitch.sites(root / "check"))
    edits = ledger.read(root / "r8/adjustment.json")["edits"]
    widths, _ = widen.read(root / "lines7/parents.tsv")
    offset = ledger.read(root / "r10/balance.json")["proof"]
    drop = ledger.read(root / "r11/points.json")["drop"]
    omitted = masks.read_omissions(root / "layers/via_faces.tsv")
    with (
        parent.open(encoding="ascii", newline="") as src,
        target.open("x", encoding="ascii", newline="\n") as out,
    ):
        six = checkpoint(src, 6)
        seven = checkpoint(stitch.apply(six, reinforcement), 7)
        eight = checkpoint(pcie.apply(seven, edits), 8)
        nine = checkpoint(widen.apply(eight, widths), 9)
        ten = checkpoint(balance.apply(nine, offset), 10)
        eleven = checkpoint(islands.apply(ten, drop), 11)
        masks.transform(eleven, out, omitted)
    result = ref.digest(target)
    require(len(history) == 6 and result == masks.facts("model12")["source"], "changed final geometry")
    return dict(history, R12=result)


PROJECTS = {
    "S44": ("schematic", 17, 4096, 0),
    "PinMap": ("pinmap", 43, 34292, 655),
    "PLL": ("clocks", 1, 192, 0),
    "Core": ("powerdraw", 5, 1144, 0),
}


def parts(folder):
    nets = dict(rows(folder, "nets"))
    refs = {
        identifier: (name, footprint)
        for identifier, name, _, _, _, _, footprint, *_ in rows(folder, "components")
    }
    table = sorted(
        (int(c), int(p), *refs[c], pin, int(n), nets[n])
        for p, c, n, pin, *_ in rows(folder, "pins")
        if n != "0"
    )
    devices = pinmap.from_rows((c, name, code, pin, n, wire) for c, _, name, code, pin, n, wire in table)
    require(len(devices) == 8311, "pin reference count")
    return devices


def plot(root, output):
    cases = {}
    cases["S44"] = sheets.arrange(ledger.read(root / STAGED[1]))
    cases["PinMap"] = parts(root / "check/tables")
    timing = ledger.read(root / "pll/witness.json")
    cases["PLL"] = [clocks.Chain(**r) for r in timing["chains"]]
    cases["Core"] = [core.Branch(**b) for b in core.checked(root / "core/detail.json")["branches"]]
    generated = {
        "S44": sheets.emit(cases["S44"], output / "S44"),
        "PinMap": pinmap.emit(cases["PinMap"], output / "PinMap")["project"],
        "PLL": clocks.emit(cases["PLL"], timing["copper"], output / "PLL"),
        "Core": powerdraw.emit(cases["Core"], output / "Core"),
    }
    for name, group in generated.items():
        require(group == masks.facts(PROJECTS[name][0])["project"], "changed schematic " + name)
    return cases


def inspect(name, path, case):
    raw = (path / "net.xml").read_bytes()
    erc = ledger.read(path / "erc.json")
    require(
        erc["kicad_version"] == "9.0.9"
        and set(erc["included_severities"]) == {"warning", "error", "exclusion"},
        "different KiCad or incomplete ERC coverage",
    )
    errors = [v for s in erc["sheets"] for v in s["violations"] if v["severity"] != "warning"]
    require(not errors, "unexpected ERC severity")
    warnings = 0
    if name == "PinMap":
        pins = pinmap.verify_xml(raw, pinmap.expected(case))
        warnings = pinmap.check_erc(erc, case)
    elif name == "S44":
        pins = sheets.check_xml(raw, sheets.expected(case))
        require(not sheets.inspect(erc), "TSC warnings")
    elif name == "PLL":
        pins = clocks.verify_xml(raw, case)
        require(
            len(erc["sheets"]) == 1
            and erc["sheets"][0]["path"] == "/"
            and not erc["sheets"][0]["violations"],
            "PLL warnings",
        )
    else:
        require(name == "Core" and powerdraw.erc(path) == "9.0.9", "core power ERC")
        nets = core.endpoints(case)
        devices = {p.partition(".")[0] for group in nets.values() for p in group}
        powerdraw.flags(raw, devices, {n for b in case for n in (b.snubber_c, b.snubber_r)})
        pins = powerdraw.verify(raw, nets)
    report, pages, want, want_warnings = PROJECTS[name]
    require((len(erc["sheets"]), pins, warnings) == (pages, want, want_warnings), "different coverage")
    with (path / (name + ".pdf")).open("rb") as f:
        require(f.read(5) == b"%PDF-", "no KiCad PDF")
    for key, digest in masks.facts(report)["project"].items():
        require(ref.digest(path / key) == digest, "changed project file " + key)
    return dict(sheets=pages, terminals=pins, errors=0, warnings=warnings)


def external(cli, folder, *args):
    # No shell expansion. Never run code from the input ZIP.
    return subprocess.run(
        [cli, *args], cwd=folder, check=True, capture_output=True, stdin=subprocess.DEVNULL, timeout=1800
    ).stdout


def check_projects(cli, dest, cases):
    cli = cli.resolve(strict=True)
    require(
        cli.is_file() and external(cli, dest, "version").strip() == b"9.0.9", "requires KiCad CLI 9.0.9"
    )
    checks = {}
    for name, case in cases.items():
        folder = dest / name
        for out, args in [
            ("net.xml", ("export", "netlist", "--format", "kicadxml")),
            ("erc.json", ("erc", "--severity-all", "--format", "json")),
            (name + ".pdf", ("export", "pdf", "--exclude-pdf-property-popups")),
        ]:
            external(cli, folder, "sch", *args, "-o", out, name + ".kicad_sch")
        checks[name] = inspect(name, folder, case)
    return checks


EDGES = {
    "start": ("board",),
    "board": ("diagrams",),
    "diagrams": ("erc", "editor", "finish"),
    "erc": ("editor", "finish"),
    "editor": ("finish",),
    "finish": (),
}


def verify_products(dest, editor):
    count = 0
    require(
        ref.digest(dest / "S44-R12.lht") == masks.facts("model12")["source"], "different final drawing"
    )
    for name, (source, *_) in PROJECTS.items():
        for key, expected in masks.facts(source)["project"].items():
            require(ref.digest(dest / name / key) == expected, "changed sheet " + key)
            count += 1
    require(count == 78, "incomplete project list")
    if editor:
        expected = masks.facts("model12")["roundtrip"]["evidence"]
        for key in ("roundtrip.lht", "stackup.tdx", "nets.tdx"):
            require(ref.digest(dest / "native" / key) == expected[key], "different PCB readback " + key)
    return count


def draw(bundle, dest, *, engine="auto", kicad=None, eda=None):
    """Publish a report only after primaries, optional readbacks and final hashes agree."""
    if os.path.lexists(dest):
        raise FileExistsError(dest)
    require(sys.maxsize > 2**32, "64-bit Python required")
    engine = flow.select(engine)
    data = manifest()
    require(
        bundle.stat().st_size == data["bytes"] and ref.digest(bundle) == data["sha256"],
        "unregistered geometry package",
    )
    for cli in (kicad, eda):
        if cli is not None:
            require(cli.is_file(), "explicit tool path is not a file")
    dest.mkdir(mode=0o700)
    with TemporaryDirectory(dir=dest) as scratch:
        root = Path(scratch)
        cases = {}

        def advance(stage, state):
            result = dict(state["report"], signoff=False, steps=[*state["report"]["steps"], stage])
            next_stage = "end"
            try:
                if stage == "start":
                    result.update(
                        host=platform.system(),
                        python=platform.python_version(),
                        input=data["sha256"],
                        kicad="NOT_RUN",
                        pcb_rnd="NOT_RUN",
                        whole_drc="HISTORICAL_MATCH_ONLY",
                        training="GUIDED",
                    )
                    unpack(bundle, root)
                    next_stage = "board"
                elif stage == "board":
                    result["versions"] = route(root, dest / "S44-R12.lht")
                    next_stage = "diagrams"
                elif stage == "diagrams":
                    cases.update(plot(root, dest))
                    next_stage = "erc" if kicad else ("editor" if eda else "finish")
                elif stage == "erc":
                    result.update(reports=check_projects(kicad, dest, cases), kicad="9.0.9")
                    next_stage = "editor" if eda else "finish"
                elif stage == "editor":
                    board = dest / "S44-R12.lht"
                    verify_products(dest, False)
                    native.execute(eda, board, dest / "native", None, 7200)
                    verify_products(dest, True)
                    result["pcb_rnd"] = "CHECKED"
                    next_stage = "finish"
                else:
                    require(stage == "finish" and set(cases) == PROJECTS.keys(), "missing stage")
                    count = verify_products(dest, eda is not None)
                    require(
                        (kicad is not None) == (result["kicad"] == "9.0.9")
                        and (eda is not None) == (result["pcb_rnd"] == "CHECKED"),
                        "missing readback",
                    )
                    result.update(status="HOLD", project_files=count, layers=44)
                require(next_stage == "end" or next_stage in EDGES[stage], "invalid transition")
            except (
                ValueError,
                KeyError,
                IndexError,
                TypeError,
                OSError,
                subprocess.SubprocessError,
            ) as err:
                message = str(err) if isinstance(err, ValueError) else type(err).__name__
                result.update(status="RETURN", failed_at=stage, error=message)
                next_stage = "end"
            return flow.State(report=result, route=next_stage)

        record = flow.drive("station", engine, EDGES, advance, 12)
    save(dest / "run.json", record)
    return record


def options(sub):
    item = sub.add_parser("station", help="在新目录从受控几何和网络数据重绘 S44，按需调用本机 EDA")
    item.add_argument("bundle", type=Path, metavar=BUNDLE)
    item.add_argument("dest", type=Path, metavar="NEW_FOLDER")
    item.add_argument("--kicad", type=Path, help="KiCad 9.0.9 命令行程序的路径。指定后检查全部分图")
    item.add_argument("--eda", type=Path, help="支持本工程 44 层的 pcb-rnd。指定后检查原生版图回读")
