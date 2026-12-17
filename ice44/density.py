"""Estimate planar copper coverage from the reconstructed study geometry.

Integrate polygon unions by strips. This estimates nominal artwork, not the
fabricator's finished copper report. Uses the R12 land mask and active bores.
"""

import argparse
import ctypes as ct
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from . import reference as ref
from .geometry import require


def engine():
    import numpy as np

    with TemporaryDirectory() as temp:
        so = Path(temp) / "area.so"
        subprocess.run(
            [
                "g++",
                "-O3",
                "-std=c++17",
                "-fPIC",
                "-shared",
                str(ref.HERE / "tools/coverage.cpp"),
                "-o",
                str(so),
            ],
            check=True,
        )
        fn = ct.CDLL(str(so)).measure
    i = ct.c_int
    ints = np.ctypeslib.ndpointer(dtype=np.int32, ndim=1, flags="C_CONTIGUOUS")
    floats = np.ctypeslib.ndpointer(dtype=np.float64, flags="C_CONTIGUOUS")
    fn.argtypes = [i, i, i, i, i, ints, ints, i, floats, floats]
    fn.restype = i
    return fn


def measure(worker, frame, positive, drill, disabled, nx, ny, step, swap, *, checked=False):
    import numpy as np
    import shapely as sh

    require(
        0.0005 <= step <= 10
        and swap in (0, 1)
        and 1 <= nx <= 256
        and 1 <= ny <= 256
        and bool(len(frame)),
        "grid parameters",
    )
    n = round(10 / step)
    require(abs(n * step - 10) < 1e-10, "tile boundaries must coincide with integration strips")
    groups = (frame, positive, drill, disabled)
    parts = np.concatenate([np.asarray(g, dtype=object) for g in groups])
    tags = np.repeat(np.arange(len(groups), dtype=np.int32), list(map(len, groups)))
    require(
        (sh.get_type_id(parts) == 3).all() and not sh.is_empty(parts).any(),
        "positive polygon area required",
    )
    if not checked:
        require(sh.is_valid(parts).all(), "invalid polygon")
    rings, idx = sh.get_rings(sh.orient_polygons(parts), return_index=True)
    sizes = sh.get_num_coordinates(rings)
    xy = sh.get_coordinates(rings)
    require(
        np.isfinite(xy).all()
        and np.max(np.abs(xy)) <= 2600
        and len(rings) < 2**30
        and len(xy) < 2**30
        and int(sizes.sum()) == len(xy)
        and xy.shape[1] == 2,
        "unexpected coordinate range",
    )
    dest = np.zeros((ny, nx, 7), np.float64)
    code = worker(nx, ny, n, int(swap), len(rings), tags[idx], sizes.astype(np.int32), len(xy), xy, dest)
    require(code == 0 and np.isfinite(dest).all() and dest.min() >= 0, "open polygon or unbalanced fill")
    return dest


def assess(z, area, holes, fine, check):
    import numpy as np
    from . import masks

    require(
        1 <= z <= 44 and fine.shape == check.shape and fine.ndim == 3 and fine.shape[2] == 7,
        "different sections",
    )
    omissions = masks.facts("omissions")["by_layer"].get(str(z), 0)
    for image in (fine, check):
        g, h, projected, cu, delta, overlap, _ = image.transpose(2, 0, 1)
        require(
            g.min() > 0
            and image.min() >= 0
            and np.all(cu <= projected + 1e-7)
            and np.all(cu + delta + h <= g + 1e-7)
            and np.all(overlap <= projected + 1e-7)
            and abs(g.sum() - area) < max(0.001, area * 0.000002)
            and abs(h.sum() - holes) < max(0.01, holes * 0.004)
            and (delta.sum() > 0) == bool(omissions),
            "profile, hole area or coverage out of bounds",
        )
    g, h, projection, cu, delta, overlap, outside = fine.sum(axis=(0, 1))
    fraction = fine[:, :, 3] * 100 / fine[:, :, 0]
    second = check[:, :, 3] * 100 / check[:, :, 0]
    error = abs(check[:, :, 3].sum() - cu) / area * 100
    require(
        error < 0.1
        and np.abs(fine.sum(axis=(0, 1)) - check.sum(axis=(0, 1))).max() < max(0.025, area * 0.002),
        "orthogonal strip integration disagrees",
    )
    result = dict(
        layer=z,
        percent=round(cu / area * 100, 6),
        previous_pct=round((cu + delta) / area * 100, 6),
        area_mm2=round(cu, 6),
        lost_area_mm2=round(delta, 6),
        drills_mm2=round(h, 6),
        tool_void_area_mm2=round(holes, 6),
        before_drilling_mm2=round(projection, 6),
        multi_cover_mm2=round(overlap, 6),
        outside_profile_mm2=round(outside, 6),
        omitted=omissions,
        cross_pp=round(error, 8),
        max_tile_cross_pp=round(np.max(np.abs(second - fraction)).item(), 7),
        low_tile_pct=round(float(fraction.min()), 3),
        high_tile_pct=round(float(fraction.max()), 3),
    )
    return result, fraction.round(3).tolist()


def footprint(verified):
    import shapely as sh
    from . import body, drillcheck

    dimensions, features, _ = body.subject(verified)
    w, h, r = dimensions
    slot = features[-1]
    require(slot.key == "Outline" and slot.h > 0 and not slot.v, "wrong cutout")
    outline = sh.box(r, r, w - r, h - r).buffer(r, quad_segs=128)
    aperture = sh.LineString(slot.axes()[i][:2] for i in (0, 1)).buffer(slot.r, quad_segs=128)
    gross = w * h - (4 - math.pi) * r * r - slot.area
    profile = outline - aperture
    require(abs(profile.area - gross) < 0.002 and profile.is_valid, "unexpected profile")
    all_drills = []
    for item in drillcheck.records(verified / "tables"):
        u = ref.UNIT
        x, y, d, v = item.x * u, item.y * u, item.diameter * u / 2, item.half_run * u
        axis = sh.LineString([(x, y - v), (x, y + v)]) if v else sh.Point(x, y)
        void = axis.buffer(d, quad_segs=16)
        all_drills.append((item.key, item.first, item.last, void, math.pi * d * d + 4 * v * d))
    require(len(all_drills) == 55920, "unexpected hole inventory")
    return [profile], gross, all_drills


def load(tiles, stats):
    from . import masks, ledger

    current = masks.facts("runtime12")
    layers = stats["layers"]
    keys = {str(i) for i in range(1, 45)}
    require(
        all(current[k] == stats[k] for k in ("source", "model", "drill_faces", "copper_faces"))
        and stats["release"] == "BLOCKED"
        and stats["measured"] is False
        and stats["process_copper"] is False
        and stats["tile_grid"] == [37, 27]
        and layers.keys() == keys
        and stats["tiles"] == ref.digest(tiles),
        "wrong scope or profile grid",
    )
    cells = ledger.read(tiles)
    require(
        cells.keys() == keys
        and all(
            v["layer"] == int(n)
            and 0 <= v["percent"] <= v["previous_pct"] <= 100
            and len(cells[n]) == 27
            and all(
                len(row) == 37 and all(type(c) in (int, float) and 0 <= c <= 100 for c in row)
                for row in cells[n]
            )
            for n, v in layers.items()
        ),
        "incorrect density grid",
    )
    return dict(grid=cells, layers=layers)


def run(verified, guide, faces, pcie, parents, board, graph, profile, layout, output):
    from . import compare, masks, sweep

    report = masks.facts("runtime12")
    require(
        ref.digest(layout) == report["source"] == masks.facts("model12")["source"]
        and report["checked_twice"]
        and report["group_and_layer"]
        and report["release"] == "BLOCKED",
        "unverified model",
    )
    missing = masks.read_omissions(profile)
    worker = engine()
    outline, area, drills = footprint(verified)
    mesh = sweep.copper(verified, guide, faces, pcie, parents, board, graph)
    output.mkdir()
    layers = {}
    tiles = {}
    pad_total = hole_total = 0
    for z in range(1, 45):
        objects = mesh.faces[z]
        live = []
        absent = []
        pads = 0
        for key, shape in objects:
            if z in missing.get(key, ()):
                absent.append(shape)
            else:
                live.append(shape)
                pads += key[0] in "PV"
        holes = [s for k, a, b, s, exact in drills if a <= z <= b]
        analytic = math.fsum(exact for k, a, b, s, exact in drills if a <= z <= b)
        require(
            len(absent) == masks.facts("omissions")["by_layer"].get(str(z), 0), "ring suppression count"
        )
        pad_total += pads
        hole_total += len(holes)
        args = worker, outline, live, holes, absent, 37, 27
        horizontal = measure(*args, 0.005, 0, checked=True)
        vertical = measure(*args, 0.0025, 1, checked=True)
        metrics, grid = assess(z, area, analytic, vertical, horizontal)
        row = dict(metrics, pad_faces=pads, bores=len(holes), positive_shapes=len(live))
        layers[str(z)] = row
        tiles[str(z)] = grid
        print(
            z,
            row["percent"],
            row["cross_pp"],
            row["max_tile_cross_pp"],
            row["outside_profile_mm2"],
            flush=True,
        )
    require(
        pad_total == report["copper_faces"]
        and hole_total == report["drill_faces"]
        and sum(v["omitted"] for v in layers.values()) == report["omissions"],
        "counts differ from live editor",
    )
    compare.save(output / "tiles.json", tiles)
    stats = dict(
        model=report["model"],
        source=report["source"],
        release="BLOCKED",
        measured=False,
        copper_faces=pad_total,
        drill_faces=hole_total,
        outline_mm2=round(area, 7),
        denominator="board outline minus routed slot, no drill subtraction",
        layers=layers,
        tiles=ref.digest(output / "tiles.json"),
        tile_grid=[37, 27],
        cell_mm=10,
        last_row_mm=round(265 - 260, 3),
        axes="BRD +X right, +Y up",
        horizontal_step_mm=0.005,
        vertical_step_mm=0.0025,
        curve_segments_per_quadrant=16,
        process_copper=False,
        max_cross_pp=max(row["cross_pp"] for row in layers.values()),
        max_tile_cross_pp=max(row["max_tile_cross_pp"] for row in layers.values()),
        ring_saving_mm2=round(math.fsum(row["lost_area_mm2"] for row in layers.values()), 6),
    )
    compare.save(output / "density.json", stats)
    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in (
        "verified",
        "guide",
        "faces",
        "pcie",
        "parents",
        "board",
        "graph",
        "profile",
        "layout",
        "output",
    ):
        parser.add_argument(key, type=Path)
    print(run(**vars(parser.parse_args()))["max_cross_pp"])
