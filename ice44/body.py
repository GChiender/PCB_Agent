"""Single SMB mechanical study. B0001-05 axes, nominal thickness, through bores only."""

import argparse
from collections import Counter
from dataclasses import dataclass
from math import pi, cos, sin, hypot
from pathlib import Path
import re

from . import assembly, drillcheck, ledger, reference as ref
from .compare import save, segments
from .geometry import require


@dataclass(frozen=True)
class Cut:
    key: str
    x: float
    y: float
    r: float
    h: float = 0.0
    v: float = 0.0

    def __post_init__(self):
        require(
            self.r > 0 and self.h >= 0 and self.v >= 0 and not (self.h and self.v),
            "invalid circular or slotted hole",
        )

    @property
    def area(self):
        return pi * self.r**2 + 4 * self.r * (self.h + self.v)

    def axes(self):
        if not (self.h or self.v):
            return [(self.x, self.y, self.r)]
        return [(self.x + sign * self.h, self.y + sign * self.v, self.r) for sign in (-1, 1)]


def clearance(dims, cuts):
    """Exact analytic web thickness between axes, including capsule ends and rounded corners."""
    import numpy as np

    w, h, r = dims
    require(
        len(cuts) >= 2 and len({c.key for c in cuts}) == len(cuts) and 2 * r < min(w, h),
        "missing or duplicate hole",
    )

    def margin(cut):
        def point(x, y, t):
            dx = abs(x - w / 2) - w / 2 + r
            dy = abs(y - h / 2) - h / 2 + r
            return r - t - hypot(max(dx, 0), max(dy, 0)) - min(0, max(dx, dy))

        return min(point(*p) for p in cut.axes())

    rim, key = min((margin(c), c.key) for c in cuts)
    x, y, radius, u, v = np.array([(p.x, p.y, p.r, p.h, p.v) for p in cuts]).T
    bound = float("inf")
    for i in range(0, len(x), 64):
        ids = np.arange(i, min(i + 64, len(x)))
        k = ids[:, None]
        dx = np.maximum(abs(x[k] - x) - (u[k] + u), 0.0)
        dy = np.maximum(abs(y[k] - y) - (v[k] + v), 0.0)
        gap = np.sqrt(dx * dx + dy * dy) - radius[k] - radius
        gap[ids - i, ids] = np.inf
        if gap.min() < bound:
            a, b = np.unravel_index(gap.argmin(), gap.shape)
            bound = float(gap[a, b])
            closest = [cuts[i + a].key, cuts[b].key]
    require(bound > 0 and rim > 0, "touching bores or clipped by board edge")
    return dict(between_mm=round(bound, 9), pair=closest, edge_mm=round(rim, 9), edge_object=key)


def volume(dims, cuts, depth):
    w, h, r = dims
    require(depth > 0 and min(w, h) > 2 * r > 0, "invalid envelope")
    return depth * (w * h - (4 - pi) * r * r - sum(c.area for c in cuts))


def frame(dims):
    w, h, r = dims
    return [(w - r, h - r, r), (r, h - r, r), (r, r, r), (w - r, r, r)]


def emit(path, dims, cuts, depth):
    from OCP.gp import gp_Pnt, gp_Dir, gp_Ax2, gp_Circ, gp_Pln, gp_Vec
    from OCP.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge as Edge,
        BRepBuilderAPI_MakeFace as Face,
        BRepBuilderAPI_MakeWire as Wire,
    )
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCP.TopoDS import TopoDS
    from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs
    from OCP.IFSelect import IFSelect_RetDone

    require(
        not path.exists() and not path.is_symlink() and volume(dims, cuts, depth) > 0,
        "occupied or invalid target",
    )
    z = gp_Dir(0, 0, 1)

    def circle(x, y, r):
        return gp_Circ(gp_Ax2(gp_Pnt(x, y, 0), z, gp_Dir(1, 0, 0)), r)

    def closed(axes, start):
        wire = Wire()
        step = 2 * pi / len(axes)
        for i, (x, y, r) in enumerate(axes):
            a, b = start + i * step, start + (i + 1) * step
            if len(axes) == 1:
                wire.Add(Edge(circle(x, y, r)).Edge())
                continue
            wire.Add(Edge(circle(x, y, r), a, b).Edge())
            u, v, t = axes[(i + 1) % len(axes)]
            wire.Add(
                Edge(
                    gp_Pnt(x + r * cos(b), y + r * sin(b), 0), gp_Pnt(u + t * cos(b), v + t * sin(b), 0)
                ).Edge()
            )
        require(wire.IsDone() and wire.Wire().Closed(), "open boundary")
        return wire.Wire()

    plate = Face(gp_Pln(gp_Pnt(0, 0, 0), z), closed(frame(dims), 0), True)
    for c in cuts:
        # Counter-clockwise circular ends and straight sides. Inner wires run clockwise.
        hole = closed(c.axes(), pi / 2 if c.h else pi if c.v else 0)
        plate.Add(TopoDS.Wire_s(hole.Reversed()))
    require(plate.IsDone(), "invalid face")
    solid = BRepPrimAPI_MakePrism(plate.Face(), gp_Vec(0, 0, depth), False, True).Shape()
    writer = STEPControl_Writer()
    require(writer.Transfer(solid, STEPControl_AsIs) == IFSelect_RetDone, "cannot export body")
    require(writer.Write(str(path)) == IFSelect_RetDone, "write failed")
    # Use a fixed, non-identifying header. The STEP payload is kept intact.
    raw = path.read_bytes()
    head, sep, geometry = raw.partition(b"ENDSEC;")
    require(sep and b"FILE_NAME" in head, "not a STEP stream")
    head = re.sub(
        rb"FILE_NAME\s*\(.*?;",
        b"FILE_NAME('S44_REFERENCE_ONLY','2026-12-17T00:00:00',('PCB Agent'),('SMB'),'OCCT','S44 R8 study','NOT FOR FABRICATION');",
        head,
        flags=re.S,
    )
    path.write_bytes(head + sep + geometry)


def inspect(path, dims, cuts, depth):
    from OCP.STEPControl import STEPControl_Reader
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopAbs import TopAbs_FACE, TopAbs_SHELL, TopAbs_SOLID
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
    from OCP.TopoDS import TopoDS
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    reader = STEPControl_Reader()
    require(
        reader.ReadFile(str(path)) == IFSelect_RetDone and reader.TransferRoots() == 1, "STEP reload"
    )
    model = reader.OneShape()

    def walk(kind):
        e = TopExp_Explorer(model, kind)
        while e.More():
            yield e.Current()
            e.Next()

    require(
        len(list(walk(TopAbs_SHELL))) == len(list(walk(TopAbs_SOLID))) == 1, "not a single board solid"
    )

    def key(x, y, r):
        return round(x, 6), round(y, 6), round(r, 6)

    expected = Counter(key(*pt) for c in cuts for pt in c.axes())
    expected.update(key(*pt) for pt in frame(dims))
    axes = Counter()
    planes = 0
    levels = []
    for face in walk(TopAbs_FACE):
        surface = BRepAdaptor_Surface(TopoDS.Face_s(face))
        if surface.GetType() == GeomAbs_Cylinder:
            cyl = surface.Cylinder()
            pt = cyl.Location()
            require(abs(cyl.Axis().Direction().Z()) > 0.99999999, "tilted hole")
            axes[key(pt.X(), pt.Y(), cyl.Radius())] += 1
        else:
            require(surface.GetType() == GeomAbs_Plane, "unexpected surface type")
            planes += 1
            plane = surface.Plane()
            if abs(plane.Axis().Direction().Z()) > 0.99999999:
                levels.append(round(plane.Location().Z(), 6))
    require(axes == expected and sorted(levels) == [0.0, depth], "missing or displaced bores")
    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(model, g)
    calc = volume(dims, cuts, depth)
    require(abs(g.Mass() - calc) < max(1e-7, calc * 1e-8), "volume mismatch")
    return dict(
        cylinder_axes=sum(axes.values()),
        flat_faces=planes,
        solids=1,
        shells=1,
        volume_mm3=round(g.Mass(), 7),
        analytic_mm3=round(calc, 7),
        levels=sorted(levels),
    )


def subject(verified):
    ref.checked_tables(verified)
    folder = verified / "tables"
    unit = ref.UNIT
    mech = ledger.read(verified / "mechanical.json")
    outline = [m for m in segments(folder, "edges") if m[2:4] == [1, 253]]
    require(len(outline) == 12, "different board profile")
    corners = [s[11:] for s in outline if s[10] == -1]
    require(len(corners) == 4 and {p[2] for p in corners} == {7874.0}, "profile radii")
    dims = tuple(
        round(t * unit, 6)
        for t in (max(r[6] for r in outline), max(r[7] for r in outline), corners[0][2])
    )
    require(
        all(
            any(max(abs(x * unit - a), abs(y * unit - b)) < 1e-7 for x, y, _ in corners)
            for a, b, _ in frame(dims)
        ),
        "unexpected corner",
    )
    ((x, y, r), (u, v, s)) = sorted([q[11:] for q in outline if q[10] == 1])
    require(y == v and r == s and u > x, "wrong internal cutout")
    slots = [Cut("Outline", (x + u) * unit / 2, y * unit, r * unit, (u - x) * unit / 2)]
    raw = list(drillcheck.records(folder))
    require(len(raw) == 55920, "incomplete hole table")
    cuts = {
        p.key: Cut(p.key, p.x * unit, p.y * unit, p.diameter * unit / 2, 0, p.half_run * unit)
        for p in raw
        if p.first == 1 and p.last == 44
    }
    mounts = []
    other_clearances = 0
    for k, _, net, label, p, side, angle, profile, other, name, *rest in assembly.pins(folder):
        key = "P" + k
        if key not in cuts:
            continue
        hole = cuts[key]
        if name not in mech["ME_by_ref"]:
            other_clearances += int(net == "0")
            continue
        a, b, c = mech["ME_by_ref"][name]
        if hypot(hole.x - a, hole.y - b) > 0.001:
            continue
        mounts.append(
            dict(
                refdes=name,
                key=key,
                axis=[round(a, 6), round(b, 6)],
                connected=net != "0",
                step_dia_mm=round(2 * c, 6),
                brd_dia_mm=round(2 * hole.r, 6),
                delta_mm=round(2 * (hole.r - c), 6),
            )
        )
    require(
        len({c["refdes"] for c in mounts}) == len(mounts) == 90
        and sum(h["connected"] for h in mounts) == 8
        and other_clearances == 7,
        "unexpected mounting centres",
    )
    require(len(cuts) == 8735 and sum(bool(h.v) for h in cuts.values()) == 2, "through feature scope")
    return dims, list(cuts.values()) + slots, mounts


def run(verified, board, output):
    import OCP

    m = ledger.read(ref.HERE / "evidence/model8.json")
    require(ref.digest(board) == m["source"] and m["release"] == "BLOCKED", "wrong model scope")
    dims, cuts, points = subject(verified)
    web = clearance(dims, cuts)
    output.mkdir()
    depth = 5.62
    save(output / "mounts.json", points)
    step = output / "S44-R8-Through-Study.step"
    print("profile", dims, len(cuts), web, flush=True)
    emit(step, dims, cuts, depth)
    print("export", step.stat().st_size, flush=True)
    audit = inspect(step, dims, cuts, depth)
    result = dict(
        source=m["source"],
        ocp=OCP.__version__,
        model="S44-R8",
        board="B0001-05",
        assembly_reference="B0001-04",
        bbox_mm=[*dims[:2], depth],
        corner_mm=dims[-1],
        thickness="nominal",
        through_circles=8733,
        plated_slots=2,
        profile_slot=1,
        named_me=90,
        connected_me=8,
        other_npth=7,
        omitted_partial_depth=47185,
        file=ref.digest(step),
        points=ref.digest(output / "mounts.json"),
        web=web,
        readback=audit,
        diameter_delta_mm=Counter(str(p["delta_mm"]) for p in points),
        electronic_parts=False,
        plating_model=False,
        release="BLOCKED",
        hardware_fit_signed=False,
    )
    save(output / "body.json", result)
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for key in ("verified", "board", "output"):
        ap.add_argument(key, type=Path)
    print(run(**vars(ap.parse_args())))
