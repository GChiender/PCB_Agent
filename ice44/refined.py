"""S44-R4. Source custom lands, slots and candidate antipads, not manufacturing data."""

from pathlib import Path
import argparse

from . import assembly, context, continuity, lands, ledger, native, reference as ref, relief, roundtrip
from .compare import save
from .geometry import require
from .layout import mm


def pin_proto(index, group, side, d):
    require(
        len(group) == 44
        and side in (0, 1)
        and all(g[7] == 2 and g[8] == g[9] > d for g in group)
        and len({g[8] for g in group[1:-1]}) == 1,
        "plated pin dimensions",
    )
    top, bottom = (group[-1], group[0]) if side else (group[0], group[-1])
    shapes = []
    for layer, row in [("top", top), ("intern", group[1]), ("bottom", bottom)]:
        shapes.append(
            "ha:ps_shape_v4 { ha:combining { } ha:ps_circ { x=0; y=0; dia="
            + mm(row[8] * ref.UNIT)
            + "; } ha:layer_mask { copper=1; "
            + layer
            + "=1; } clearance=0; }"
        )
    return (
        f"ha:ps_proto_v6.{index} {{ hdia={mm(d * ref.UNIT)}; hplated=1; htop=0; hbottom=0; "
        f"li:shape {{ {' '.join(shapes)} }} }}"
    )


def capsule(centre, w, h):
    return relief.opening(12, w, h, *centre)


def retained(data):
    return data["source"] == data["guided"] and not any(data[n] for n in ("added", "removed", "new_run"))


def verify_masks(folder, candidate=False):
    if candidate:
        data = ledger.read(ref.HERE / "evidence/revision.json")
        for key, name in [("geometry", "surfaces.tsv"), ("changes", "changes.tsv")]:
            require(ref.digest(folder / name) == data[key], "unverified R5 edits")
        require(data == ledger.read(folder / "manifest.json"), "R5 registry changed")
        return data
    data = ledger.read(ref.HERE / "evidence/surfaces.json")
    for key, name in [("geometry", "surfaces.tsv"), ("masks", "masks.tsv")]:
        require(ref.digest(folder / name) == data[key], "unverified extra windows")
    require(data == ledger.read(folder / "manifest.json"), "profile or GEOS version changed")
    return data


class Revised(context.Context):
    def __init__(self, folder, faces, candidate=False):
        super().__init__(folder)
        self.catalog = lands.Catalog(folder)
        self.faces = faces
        self.bodies = sum(
            v["bodies"] + v.get("extra_bodies", 0) for v in verify_masks(faces, candidate)["layers"]
        )

    def sheets(self):
        for z, key, n, area, tol in relief.surfaces(self.faces):
            yield z, int(key) if key.isdigit() else key, n, area, tol

    def land_key(self, profile, side, angle, plated):
        return (*super().land_key(profile, side, angle, plated), profile[0])

    def pin_proto(self, idx, kind, w, h, side, angle, d, plated, code):
        if kind == 22:
            return self.catalog.shape(idx, code, side, angle)
        if kind == 12:
            return self.catalog.plated(idx, code, angle)
        if d and plated:
            return pin_proto(idx, self.catalog.groups[code], side, d)
        return context.terminal(idx, kind, w, h, side, angle, d, plated)

    def mesh_pin(self, mesh, k, n, a, b, centre, side, angle, profile, label):
        import shapely as sh

        xy = [p * ref.UNIT for p in centre]
        code = profile[0]
        kind, w, h = profile[-3:]
        sides = None
        if kind == 22:
            area = sh.Polygon(self.catalog.copper(code, side, angle, xy))
        elif kind == 12:
            require(angle == 0, "unexpected slot direction")
            area = capsule(xy, w * ref.UNIT, h * ref.UNIT)
        elif profile[2]:
            group = self.catalog.groups[code][:: (-1 if side else 1)]

            def face(i):
                return sh.Point(*xy).buffer(group[i][8] * ref.UNIT / 2, quad_segs=16)

            sides = (face(0), face(-1))
            area = face(1)
        else:
            area = continuity.land(centre, angle, profile)
        mesh.add("P" + k, n, a, b, area, label, sides)


def model_id(rev, candidate):
    require(rev == "R3F" or (rev == "R6" and candidate), "R6 requires R5 copper")
    return "S44-R6" if rev == "R6" else ("S44-R5" if candidate else "S44-R4")


def model(verified, guide, faces, candidate=False):
    ref.checked_tables(verified)
    rev = model_id(ledger.guide_check(guide), candidate)
    result = Revised(verified / "tables", faces, candidate)
    result.revision = rev
    return result


def artwork(verified, guide, faces, output, candidate=False):
    board = model(verified, guide, faces, candidate)
    output.mkdir()
    board.terminals()
    board.barrels()
    board.wires(ledger.read(guide / "trunks.json"), ledger.read(verified / "tsc.json"))
    print("mapped", dict(board.count), flush=True)
    board.fill()
    layers = board.stack()
    board.count["custom_from_contour"] = board.count.pop("custom_envelopes")
    board.count["plated_slots"] = board.count.pop("obround_proxies")
    board.count["plated_round_pins"] = board.count.pop("plated_pin_holes") - board.count["plated_slots"]
    rev = board.revision
    dest = output / (rev + ".lht")
    with dest.open("x", encoding="ascii") as f:
        f.write(
            board.text(
                title=rev + " | local practice changes"
                if candidate
                else "S44 R4 | experimental plane clearances",
                prototypes=board.prototypes,
            )
        )
    result = dict(
        assembly=assembly.assess(verified),
        counts=dict(board.count),
        layers=layers,
        refined_sagitta_mm=board.refined,
        edge_findings=board.overhangs,
        source=ref.digest(dest),
        revision=rev,
        release="BLOCKED",
        electrical_signoff=False,
        supplemental=lands.SUPPLEMENT,
        surfaces=ref.digest(ref.HERE / "evidence" / ("revision.json" if candidate else "surfaces.json")),
    )
    save(output / "model.json", result)
    return result


def graph(verified, guide, faces, dest, candidate=False):
    board = model(verified, guide, faces, candidate)
    mesh = continuity.read(verified, guide, board)
    mesh.solve(verbose=True)
    data = continuity.summary(mesh)
    dest.mkdir()
    db = dest / "contacts.sqlite"
    continuity.export(mesh, db, candidate=candidate, corrected=board.revision == "S44-R6")
    data["graph"] = ref.digest(db)
    data["model"] = board.revision
    data["surfaces"] = ref.digest(
        ref.HERE / "evidence" / ("revision.json" if candidate else "surfaces.json")
    )
    save(dest / "continuity.json", data)
    return data


def run(verified, guide, faces, output, eda, candidate=False):
    art = artwork(verified, guide, faces, output, candidate)
    print("drawn", art["source"], flush=True)
    native.execute(eda, output / (art["revision"] + ".lht"), output / "native", None, 7200)
    result = roundtrip.check_context(verified, output, refined=True, candidate=candidate)
    save(output / ("model" + art["revision"][-1] + ".json"), result)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("verified", "guide", "faces", "output"):
        p.add_argument(key, type=Path)
    p.add_argument("--eda", type=Path)
    p.add_argument("--candidate", action="store_true", help="R5 copper with R3F or R6 routes")
    args = p.parse_args()
    if args.eda:
        print(run(**vars(args))["roundtrip"])
    else:
        print(graph(args.verified, args.guide, args.faces, args.output, args.candidate))
