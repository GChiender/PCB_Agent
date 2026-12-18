"""Read section files through the native KiCad 9.0.9 Python bindings, not our serializer."""

import argparse
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ice44.tools import kicad_sections as source
from ice44.geometry import require
from ice44.compare import save


def tag(kind, obj):
    raw = obj.m_Uuid.AsString()
    index = int(raw.rsplit("-", 1)[1], 16)
    require(raw == source.identifier(kind, index), "unexpected item type or UUID")
    return index


def xy(point):
    return point.x, point.y


def corners(chain):
    return [(p.x, p.y) for p in chain.CPoints()]


def contours(poly):
    require(poly.OutlineCount() == 1, "split outline")
    yield corners(poly.COutline(0))
    for j in range(poly.HoleCount(0)):
        yield corners(poly.CHole(0, j))


def part_name(f):
    # KiCad's UTF8 proxy stringifies to the item name, but repr embeds a memory address.
    code = str(f.GetFPID().GetLibItemName())
    require(f.GetValue() == code, "footprint value disagrees with item name")
    return code


def footprint(p, f, w, section):
    ref = f.GetReference()
    code = part_name(f)
    require(f.GetOrientationDegrees() == 0.0, "component mapping")
    ox, oy = xy(f.GetPosition())
    layer = f.GetLayer()
    require(layer in (p.F_Cu, p.B_Cu), "footprint side")
    w.add("part", tag("part", f), ref, code, ox, oy, int(layer == p.B_Cu))
    types = {p.PAD_ATTRIB_PTH: "thru_hole", p.PAD_ATTRIB_NPTH: "np_thru_hole", p.PAD_ATTRIB_SMD: "smd"}
    names = {
        p.PAD_SHAPE_CIRCLE: "circle",
        p.PAD_SHAPE_OVAL: "oval",
        p.PAD_SHAPE_CUSTOM: "custom",
        p.PAD_SHAPE_RECT: "rect",
    }
    for pad in f.Pads():
        number = pad.GetNumber()
        shape = names[pad.GetShape(layer)]
        kind = types[pad.GetAttribute()]
        smd = kind == "smd"
        active = list(pad.GetLayerSet().CuStack())
        if smd:
            require(active == [layer], "pad on wrong surface")
        else:
            require(
                all(
                    k in active
                    for k in (
                        p.F_Cu,
                        p.B_Cu,
                        *[section.layer_id(i) for i in range(section.low + 1, section.high)],
                    )
                ),
                "missing barrel",
            )
        copper = section.copper(section.low if layer == p.F_Cu else section.high) if smd else "*.Cu"
        sizes = tuple(xy(pad.GetSize(k)) for k in ([layer] if smd else [p.F_Cu, p.In1_Cu, p.B_Cu]))
        if not smd:
            for i in range(section.low + 1, section.high):
                k = section.layer_id(i)
                require(
                    sizes[1] == xy(pad.GetSize(k)) and names[pad.GetShape(k)] == shape,
                    "different inside layer on PTH",
                )
        pts = []
        if shape == "custom":
            merged = p.SHAPE_POLY_SET()
            pad.MergePrimitivesAsPolygon(layer, merged)
            require(merged.OutlineCount() == 1 and not merged.HoleCount(0), "split or perforated pad")
            pts = source.cycle(corners(merged.COutline(0)))
        w.add(
            "pin",
            tag("pin", pad),
            ref,
            number,
            pad.GetNetname(),
            kind,
            shape,
            copper,
            xy(pad.GetPosition()),
            sizes,
            xy(pad.GetDrillSize()),
            pts,
        )


def inspect(folder, section):
    import pcbnew as pcb

    base = source.verify(folder)
    expected = base["sections"][section.label]
    version = pcb.GetBuildVersion()
    require(version.split("-")[0] == "9.0.9", "different editor")
    b = pcb.LoadBoard(str(folder / section.board))
    require(
        b.GetCopperLayerCount() == section.count and b.GetNetCount() == 5851, "layer or net inventory"
    )
    layer = {section.layer_id(z): z for z in range(section.low, section.high + 1)}
    require([b.GetLayerName(k) for k in layer] == expected["layers"], "changed stack")
    print("Loaded", section.label, flush=True)
    w = source.Witness()
    # Separate board notes from the mechanical edges.
    notes = 0
    for obj in b.GetDrawings():
        if isinstance(obj, pcb.PCB_TEXT):
            require(obj.GetLayer() == pcb.Cmts_User, "warning not on comments layer")
            notes += 1
            continue
        require(obj.GetLayer() == pcb.Edge_Cuts and obj.GetShape() == pcb.SHAPE_T_SEGMENT, "non-edge")
        w.add("edge", tag("edge", obj), xy(obj.GetStart()), xy(obj.GetEnd()), obj.GetWidth())
    require(notes == 3, "missing inspection notes")
    for f in b.GetFootprints():
        footprint(pcb, f, w, section)
    print("Footprints", w.counts, flush=True)
    lines = [0] * section.count
    for obj in b.GetTracks():
        net = obj.GetNetname()
        if isinstance(obj, pcb.PCB_VIA):
            a = layer[obj.TopLayer()]
            stop = layer[obj.BottomLayer()]
            require(a < stop, "inverted span")
            profile = tuple(obj.GetWidth(section.layer_id(z)) for z in range(a, stop + 1))
            x, y = xy(obj.GetPosition())
            w.add("via", tag("via", obj), net, x, y, a, stop, obj.GetDrillValue(), profile)
        else:
            z = layer[obj.GetLayer()]
            lines[z - section.low] += 1
            w.add(
                "track", tag("track", obj), z, net, xy(obj.GetStart()), xy(obj.GetEnd()), obj.GetWidth()
            )
    require(lines == expected["line_count"], "different segment counts")
    print("Conductors", w.counts, flush=True)
    for zone in b.Zones():
        require(zone.IsLocked() and not zone.IsFilled(), "unexpected fill")
        w.zones(
            tag("zone", zone),
            layer[zone.GetLayer()],
            zone.GetNetname(),
            zone.GetZoneName(),
            contours(zone.Outline()),
        )
    seen = w.export()
    print("Reopened", seen, flush=True)
    for group in ("objects", "fingerprints"):
        problems = [k for k in expected[group] if expected[group][k] != seen[group].get(k)]
        require(seen[group] == expected[group], "changed " + group + " " + str(problems))
    return dict(
        seen,
        source=base["sha256"][section.board],
        version=version,
        release="BLOCKED",
        layers=expected["layers"],
        line_count=lines,
        notes=notes,
        signoff=False,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("first", type=int, choices=(1, 27))
    p.add_argument("report", type=Path)
    args = p.parse_args()
    (section,) = [s for s in source.SECTIONS if s.low == args.first]
    save(args.report, inspect(args.folder, section))
