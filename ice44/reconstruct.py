"""Replay the disclosed SMB study sequentially, after independent submission.

The reference inputs, two Python runtimes, three isolated pcb-rnd builds
and a KiCad CLI must already exist. No downloads, no hardware, no overwrite.
"""

import argparse
from dataclasses import dataclass, fields
import os
from pathlib import Path
import shlex
import subprocess
import sys
from time import monotonic

from . import ledger, reference as ref
from .geometry import require


@dataclass(frozen=True)
class Inputs:
    ref: Path
    reader: Path
    talk: Path
    eda: Path
    objects: Path
    masks: Path
    kicad: Path
    geo: Path


def steps(c, standard=None):
    """Keep all build outputs relative to the single new workspace."""

    def cmd(name, *args):
        return (str(standard or sys.executable), "-m", "ice44." + name, *map(str, args))

    def geom(name, *args):
        return (str(c.geo), *cmd(name, *args)[1:])

    v, g, h, a = "check", "r3f", "fix", "faces5"
    base, idx = "SMB.sqlite", "SMB-R6.sqlite"
    first = "mesh6/contacts.sqlite"
    via = "layers/via_faces.tsv"
    leads = "lines7/parents.tsv"
    marks = "bd/marks.json"
    holes = "drills/pairs.json"
    tdx = "r6/native/nets.tdx"

    yield geom("compare", c.ref, c.reader, v)
    yield geom("guided", v, g, "--eda", c.eda)
    yield geom("context", v, g, "context", "--eda", c.eda)
    yield geom("continuity", v, g, "mesh0")
    yield geom("relief", v, "faces4")
    for n, guide, faces in ((4, g, "faces4"), (5, g, a), (6, h, a)):
        extra = ("--candidate",) if n >= 5 else ()
        yield geom("refined", v, guide, faces, "mesh" + str(n), *extra)
        yield geom("refined", v, guide, faces, "r" + str(n), *extra, "--eda", c.eda)
        if n == 4:
            yield geom("revision", v, faces, "mesh4/contacts.sqlite", a)
            yield geom("drillcheck", v, "drills")
        else:
            yield geom("separation", v, guide, faces, "gaps" + str(n))
            if n == 5:
                yield geom("correct", v, g, "gaps5", h)
    yield geom("margins", v, "gaps5", "gaps6", "margins")
    yield geom("atlas", v, h, a, "r6", "R6.html", "--previous", g, "--distances", "margins")
    for guide, dest in ((g, base), (h, idx)):
        yield cmd("ledger", "build", v, guide, c.ref, c.talk, dest)
    yield cmd("closure", "mesh5/contacts.sqlite", first, base, idx, "closure.json")
    yield geom("viafaces", v, h, a, first, "layers")
    yield geom("curves", v, "gaps6/proximity.tsv", "analytic")
    yield cmd("return_paths", idx, first, "layers/contacts.sqlite", "returns")
    yield cmd("sheets", idx, "diagram", c.kicad, tdx)
    yield cmd("pinmap", idx, "map", c.kicad, tdx)
    yield cmd("clocks", idx, first, tdx, "pll", c.kicad)
    yield cmd(
        "inspection", "R6.html", idx, "layers", holes, "R6-review.html", "--model", "r6/S44-R6.lht"
    )

    yield cmd("stitch", "draw", v, "r6/S44-R6.lht", "r7")
    for source, throats, output, mode in (
        (first, "neck1", "mesh7", ()),
        ("layers/contacts.sqlite", "neck2", "profile7", ("--profile",)),
    ):
        yield geom("necks", v, h, a, source, throats, *mode)
        yield geom("stitch", "check", v, h, a, source, throats, "r7", output, *mode)
    for n in (6, 7):
        yield cmd("lineage", v, f"r{n}/S44-R{n}.lht", "lines" + str(n), "--revision", n)
    yield geom("pcie", v, leads, "gaps6/proximity.tsv", "r7/S44-R7.lht", "r8")
    yield geom("launch", v, a, "r8", "launch8")
    yield geom("body", v, "r8/S44-R8.lht", "body")
    yield geom("solid", v, "glb")
    yield geom("solidview", "glb")
    yield cmd("widen", leads, "r8/S44-R8.lht", "r9")
    yield cmd("balance", v, "r9/S44-R9.lht", "r10")
    yield geom("islands", v, h, a, first, "r10/S44-R10.lht", "r11")
    yield cmd("padcase", "r10/S44-R10.lht", c.objects, "pairs")
    for prefix, seventh, mode in (("native", "mesh7", ()), ("layers", "profile7", ("--profile",))):
        yield geom("pcicheck", v, h, a, seventh + "/contacts.sqlite", "r8", prefix + "8", *mode)
        for n in (9, 10):
            balanced = ("--balanced", "r10") if n == 10 else ()
            yield geom(
                "wcheck",
                v,
                h,
                a,
                prefix + "8/contacts.sqlite",
                "r8",
                leads,
                "r9",
                prefix + str(n),
                *mode,
                *balanced,
            )
        yield geom("finalcheck", v, h, a, prefix + "10", "r8", leads, prefix + "11", "r11", *mode)

    uniform = "native11/contacts.sqlite"
    profile = "layers11/contacts.sqlite"
    yield cmd("backdrill", v, uniform, profile, holes, "bd")
    yield geom("sweep", v, h, a, "r8", leads, "r11", uniform, holes, marks, "sweep")
    yield geom("masks", "build", v, via, "r11", "r12")
    yield geom(
        "sweep",
        v,
        h,
        a,
        "r8",
        leads,
        "r11",
        profile,
        holes,
        marks,
        "reduced",
        "--control",
        "sweep/copper.json",
    )
    yield geom("tandem", v, h, "r12/S44-R12.lht", "tandem")
    yield geom("fabrication", c.ref, c.reader, v, marks, "fab")
    yield geom("density", v, h, a, "r8", leads, "r11", uniform, via, "r12/S44-R12.lht", "fill")
    for n in range(7, 13):
        yield cmd("stitch", "editor", v, "r" + str(n), c.eda, "--revision", n)
    for n in (11, 12):
        yield geom(
            "masks", "check", v, via, "r" + str(n), "runtime" + str(n), "--revision", n, "--eda", c.masks
        )
    yield geom("ringcheck", v, via, profile, idx, "strict12")
    yield cmd(
        "core", c.ref / "icesmb.pdf", idx, "strict12/contacts.sqlite", "r12/native/nets.tdx", "core"
    )
    yield cmd("powerdraw", "core/detail.json", "power", c.kicad)
    yield geom("webs", v, "r12/S44-R12.lht", marks, holes, "reduced/expanded.json", "webs.json")
    yield cmd("repeat", ".", "repeat.json")


def prepare(c, dest):
    require(
        not dest.exists()
        and not dest.is_symlink()
        and not dest.resolve().is_relative_to(ref.HERE.parent),
        "choose a new private directory outside the repository",
    )
    ref.frozen()
    ref.sources(c.ref)
    require(ref.digest(c.talk) == ledger.TALK, "unknown lecture")
    require(
        c.reader.is_dir()
        and all(
            p.is_file() and os.access(p, os.X_OK) for p in (c.eda, c.objects, c.masks, c.kicad, c.geo)
        ),
        "missing local tools",
    )
    env = dict(os.environ, LC_ALL="C.UTF-8", PYTHONDONTWRITEBYTECODE="1")
    env["PYTHONPATH"] = os.pathsep.join(filter(None, (str(ref.HERE.parent), env.get("PYTHONPATH"))))
    return env


def run(c, dest):
    env = prepare(c, dest)
    dest.mkdir(mode=0o700)
    start = monotonic()
    for i, argv in enumerate(steps(c), 1):
        print(f"[{i} +{monotonic() - start:.1f}s] {shlex.join(argv)}", flush=True)
        subprocess.run(argv, check=True, env=env, cwd=dest)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for item in fields(Inputs):
        p.add_argument("--" + item.name, type=Path, required=True)
    p.add_argument("--plan", action="store_true", help="show commands only")
    p.add_argument("dest", type=Path)
    args = p.parse_args()
    cfg = Inputs(*(getattr(args, f.name).absolute() for f in fields(Inputs)))
    if args.plan:
        for command in steps(cfg):
            print(shlex.join(command))
    else:
        run(cfg, args.dest)
