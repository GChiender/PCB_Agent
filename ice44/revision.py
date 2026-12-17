"""R5 design proposal. Only this alternative edits the R4 copper. Never CAM output."""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
import sqlite3

from . import lands, ledger, redraw, reference as ref, refined, relief
from .compare import save
from .geometry import require


def modify(area, x, y, kind, w, h, anti_w, anti_h):
    import shapely as sh

    pad = relief.opening(kind, w, h, x, y)
    require(area.intersects(pad), "patch outside a recorded conflict")
    # Prefer the registered per-layer opening when it already clears this land.
    basis = "pad definition"
    if min(anti_w - w, anti_h - h) < 2 * 0.1016:
        basis = "study enlargement"
        anti_w, anti_h = w + 2 * 0.1016, h + 2 * 0.1016
    cut = relief.opening(kind, anti_w, anti_h, x, y)
    result = sh.difference(area, cut, grid_size=0.000001)
    gap = result.distance(pad)
    require(
        result.geom_type == "Polygon"
        and result.is_valid
        and not result.is_empty
        and gap >= 0.0762
        and area.area > result.area,
        "review different topology or insufficient clearance",
    )
    return result, dict(
        basis=basis,
        before_gap_mm=0.0,
        after_gap_mm=round(gap, 6),
        before_overlap_mm2=round(area.intersection(pad).area, 6),
        land_mm=[round(w, 6), round(h, 6)],
        suggested_opening_mm=[round(anti_w, 6), round(anti_h, 6)],
    )


def contacts(path):
    """Exclude only anonymous-free, newly isolated fragments with no touching vertex."""
    evidence = ledger.read(ref.HERE / "evidence/continuity4.json")
    require(ref.digest(path) == evidence["graph"], "wrong physical graph")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        holes = defaultdict(list)
        for region, key, z in db.execute("SELECT a,b,layer FROM foreign_overlap ORDER BY a,b,layer"):
            require(region[0] == "A" and key[0] in "PV", "unclassified cross-net contact")
            holes[region[1:]].append((key, z))
        loose = {
            r[0]
            for r in db.execute("""SELECT MIN(k) FROM node n JOIN nets v ON v.id=n.net
            WHERE v.name<>'' GROUP BY n.root HAVING COUNT(n.pin)=0 AND COUNT(*)=1""")
        }
        require(
            len(loose) == 21675
            and all(k[0] == "A" and "_" in k for k in loose)
            and not loose.intersection("A" + k for k in holes),
            "do not discard connected copper",
        )
    return {k[1:] for k in loose}, holes


def trim(shape, profile):
    import shapely as sh

    proposal = sh.intersection(shape, profile.buffer(-0.25, quad_segs=32), grid_size=0.000001)
    require(
        proposal.geom_type == "Polygon"
        and proposal.is_valid
        and not proposal.is_empty
        and profile.covers(proposal)
        and proposal.distance(profile.boundary) >= 0.249
        and shape.area > proposal.area,
        "review proposed edge trim",
    )
    return proposal


def prepare(verified, faces, graph, dest):
    ref.checked_tables(verified)
    import shapely as sh

    tables = verified / "tables"
    old = refined.verify_masks(faces)
    loose, conflicts = contacts(graph)
    ids = {key for items in conflicts.values() for key, z in items}
    holes = {
        k: (a, group, x, y)
        for k, n, a, group, x, y in relief.padstacks(tables, lands.Catalog(tables))
        if k in ids
    }
    require(len(ids) == len(holes) == 8, "unrecognized contact set")
    edges = {str(v["region"]) for v in ledger.read(ref.HERE / "evidence/context.json")["edge_findings"]}
    outline, slot = redraw.profiles()
    profile = sh.Polygon([(y, x) for x, y in outline], [[(y, x) for x, y in slot]])
    sh.prepare(profile)
    dest.mkdir()
    islands = Counter()
    edits = []
    trim_log = []
    stats = defaultdict(Counter)
    max_area = total = 0.0
    with (dest / "surfaces.tsv").open("x") as out, (dest / "changes.tsv").open("x") as log:
        for z, k, n, area, step in relief.surfaces(faces):
            if k in loose:
                require(area.area < 0.034, "unexpected large isolated region")
                max_area = max(max_area, area.area)
                total += area.area
                islands[z] += 1
                log.write(f"{z}\t{k}\tisolated\t{area.area:.12f}\n")
                loose.remove(k)
                continue
            if k in edges:
                edges.remove(k)
                cut = trim(area, profile)
                trim_log.append(
                    dict(
                        layer=z,
                        region=k,
                        removed_mm2=round(area.area - cut.area, 6),
                        after_edge_gap_mm=round(cut.distance(profile.boundary), 6),
                    )
                )
                log.write(f"{z}\t{k}\tedge\t{area.area - cut.area:.12f}\n")
                area = cut
            for key, layer in conflicts.pop(k, []):
                start, g, x, y = holes[key]
                require(layer == z and start <= z < start + len(g), "wrong opening layer")
                anti, aw, ah, kind, w, h = g[z - start][4:10]
                require(kind == anti, "unexpected antipad family")
                area, record = modify(
                    area, x, y, kind, w * ref.UNIT, h * ref.UNIT, aw * ref.UNIT, ah * ref.UNIT
                )
                edits.append(dict(record, region=k, layer=z, object=key))
                log.write(f"{z}\t{k}\t{key}\t{record['basis']}\n")
            require(profile.covers(area), "unexpected board edge")
            stats[z]["bodies"] += 1
            stats[z]["points"] += int(sh.get_num_coordinates(area)) - 1 - len(area.interiors)
            stats[z]["windows"] += len(area.interiors)
            out.write(f"{z}\t{k}\t{n}\t{step}\t{sh.to_wkb(area, hex=True)}\n")
    require(
        not loose and not conflicts and not edges and len(edits) == 18 and len(stats) == 44,
        "unresolved R4 review item",
    )
    findings = dict(
        isolated_fragments=sum(islands.values()),
        isolated_mm2=round(total, 6),
        largest_island_mm2=round(max_area, 8),
        removed_by_layer=dict(islands),
        edge_changes=trim_log,
        relief_changes=edits,
        signoff=False,
    )
    data = dict(
        layers=[dict(stats[z], layer=z) for z in sorted(stats)],
        study_only=findings,
        source=old["geometry"],
        contacts=ref.digest(graph),
        geometry=ref.digest(dest / "surfaces.tsv"),
        changes=ref.digest(dest / "changes.tsv"),
    )
    save(dest / "manifest.json", data)
    return findings


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("verified", "faces", "graph", "dest"):
        p.add_argument(key, type=Path)
    stats = prepare(**vars(p.parse_args()))
    print(stats["isolated_fragments"], len(stats["relief_changes"]), len(stats["edge_changes"]))
