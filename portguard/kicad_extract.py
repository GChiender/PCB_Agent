"""Run with KiCad 9's Python. Read saved copper only; never save or refill the board."""
import argparse
import hashlib
import json
from pathlib import Path

import pcbnew as k


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def xy(p):
    return [p.x / 1e6, p.y / 1e6]


def uid(item):
    return item.m_Uuid.AsString()


def rings(poly):
    out = []
    for i in range(poly.OutlineCount()):
        if poly.HoleCount(i):
            raise ValueError("explicit interior rings unsupported; need fractured export")
        ring = poly.Outline(i)
        out.append([xy(ring.CPoint(j)) for j in range(ring.PointCount())])
    return out


def pad_record(fp, pad, stack):
    copper = {}
    for number, layer in enumerate(stack, 1):
        if not pad.IsOnLayer(layer):
            continue
        shape = k.SHAPE_POLY_SET()
        pad.TransformShapeToPolygon(shape, layer, 0, 100, k.ERROR_INSIDE)
        copper[str(number)] = rings(shape)
    hole = k.SHAPE_POLY_SET()
    if pad.HasHole():
        pad.TransformHoleToPolygon(hole, 0, 100, k.ERROR_OUTSIDE)
    return dict(uid=uid(pad), ref=fp.GetReference(), pin=pad.GetNumber(), xy=xy(pad.GetPosition()),
                net=max(0, pad.GetNetCode()), layers=list(map(int, copper)),
                plated=pad.GetAttribute() == k.PAD_ATTRIB_PTH, drill=xy(pad.GetDrillSize()),
                hole=rings(hole), copper=copper)


def capture(file):
    old = digest(file)
    board = k.LoadBoard(str(file.resolve()))
    if not board or not k.GetBuildVersion().startswith("9."):
        raise ValueError("a readable KiCad 9 PCB is required")
    board.BuildConnectivity()
    cn = board.GetConnectivity()
    cn.RecalculateRatsnest()
    stack = list(board.GetEnabledLayers().CuStack())
    pads = [pad_record(fp, p, stack) for fp in board.GetFootprints() for p in fp.Pads()]
    tracks, vias, filled = [], [], []
    for item in board.GetTracks():
        row = dict(uid=uid(item), net=item.GetNetCode())
        if isinstance(item, k.PCB_VIA):
            ls = [i+1 for i, layer in enumerate(stack) if item.IsOnLayer(layer)]
            widths = set(item.GetWidth(stack[i-1]) for i in ls)
            if len(widths) != 1:
                raise ValueError("variable via diameter unsupported")
            vias.append(dict(row, xy=xy(item.GetPosition()), layers=ls,
                             d=widths.pop()/1e6, drill=item.GetDrillValue()/1e6))
        elif isinstance(item, k.PCB_ARC):
            raise ValueError("copper arc unsupported; do not flatten it to a line")
        else:
            tracks.append(dict(row, layer=stack.index(item.GetLayer())+1,
                               a=xy(item.GetStart()), b=xy(item.GetEnd()), w=item.GetWidth()/1e6))
    for zone in board.Zones():
        if zone.GetIsRuleArea():
            continue
        for i, layer in enumerate(stack, 1):
            if zone.IsOnLayer(layer):
                shape = zone.GetFilledPolysList(layer)
                filled.append(dict(uid=uid(zone), layer=i, net=zone.GetNetCode(),
                                   points=rings(shape), priority=zone.GetAssignedPriority()))
    if digest(file) != old:
        raise ValueError("board changed during export")
    return dict(sha256=old, version=k.GetBuildVersion(), unit="mm", schema=1,
                netnames={str(i): cn.GetNetNameForNetCode(i) for i in range(1, cn.GetNetCount())},
                layer_count=len(stack), ratsnest=cn.GetUnconnectedCount(False), pads=pads,
                tracks=tracks, vias=vias, filled=filled)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("board", type=Path)
    ap.add_argument("output", type=Path)
    args = ap.parse_args()
    if args.board.suffix != ".kicad_pcb" or args.output.suffix != ".json":
        ap.error("expected .kicad_pcb input and a new .json output")
    data = capture(args.board)
    buf = json.dumps(data, separators=(",", ":"), allow_nan=False).encode()
    with args.output.open("xb") as f:
        f.write(buf)
    if args.output.read_bytes() != buf:
        raise OSError("export readback mismatch")
    print(digest(args.output), len(data["tracks"]), len(data["pads"]), data["ratsnest"])
