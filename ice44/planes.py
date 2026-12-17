"""SG projection screen for the ten planes adjacent to these TSC groups."""

from collections import defaultdict
from itertools import groupby
from .geometry import require
from .trunk import section
from .compare import rows, segments
from . import reference as ref


def contour(chain, tolerance=0.0005):
    require(
        chain and all(a[8:10] == b[6:8] for a, b in zip(chain, chain[1:] + chain[:1])),
        "open or disconnected plane contour",
    )
    require(all(s[5] == 0 for s in chain), "unexpected stroked contour")
    points = [p for row in chain for p in section(row, tolerance)[0][:-1]]
    require(len(points) > 2, "missing contour")
    return points + [points[0]]


def read(folder):
    import shapely as sh

    target = {z + d for z in ref.TX + ref.RX for d in (-1, 1)}
    (sg,) = [int(k) for k, name in rows(folder, "nets") if name == "SG"]
    data = defaultdict(dict)
    for file in ("regions", "cutouts"):
        for key, group in groupby(segments(folder, file), key=lambda s: s[0]):
            first = next(group)
            z = first[3] + 1
            if z not in target or first[1] != sg:
                continue
            path = contour([first, *group])
            shape = sh.Polygon(path)
            require(shape.is_valid and shape.area > 0, f"invalid SG contour {key}")
            if file == "regions":
                require(not data[z], "ambiguous SG region")
                data[z] = dict(id=key, shell=shape, windows=[], keys=[])
            else:
                require(
                    data[z]["id"] == first[2] and data[z]["shell"].covers(shape),
                    "SG parent or registration",
                )
                data[z]["windows"].append(shape)
                data[z]["keys"].append(key)
    require(set(data) == target, "missing adjacent SG layer")
    for entry in data.values():
        entry["tree"] = sh.STRtree(entry["windows"])
    return data


def assert_overlap(previous, current, midpoints):
    require(previous == current and not midpoints, "route moved over SG cutout")


def screen(verified, table, paths, runs):
    """Retain identities of launch windows. Use the larger trace radius on both widths."""
    import shapely as sh
    from .reroute import flatten, ordered

    planes = read(verified / "tables")
    old, current, new = [set() for _ in range(3)]
    for name, path in paths.items():
        record = table[name]
        run = runs[name[:-1]]
        locus = run["starts"]["PN".index(name[-1])] + 1
        middle = path[locus][0]
        require(len(middle) * 2 == run["points"], "cut interval changed")
        geometry = [
            (old, sh.LineString(flatten(ordered(record)))),
            (current, sh.LineString(flatten(path))),
            (new, sh.LineString(middle)),
        ]
        z = record["layer"]
        for idx in (z - 1, z + 1):
            plane = planes[idx]
            for found, shape in geometry:
                require(plane["shell"].covers(shape), "outside SG reference")
                for h in plane["tree"].query(shape, predicate="dwithin", distance=0.0755):
                    found.add((name, idx, plane["keys"][h]))
    return old, current, new


def report(verified, table, paths, runs):
    from collections import Counter

    old, current, new = screen(verified, table, paths, runs)
    assert_overlap(old, current, new)
    require(
        Counter(n for n, z, w in old) == dict.fromkeys(ref.expected(), 4),
        "launch overlap count does not agree",
    )
    return dict(
        source_launch_intersections=len(old),
        after_intersections=len(current),
        overlay_radius_mm=0.0755,
        added=len(current - old),
        removed=len(old - current),
        new_section_intersections=len(new),
        field_margin_mm=0.05,
    )


def copper(folder, layers=ref.TX + ref.RX):
    """Net-linked conductive regions, including unnamed islands, keyed by BRD object."""
    import shapely as sh

    sheets = {z: {} for z in layers}
    for filename in ("regions", "cutouts"):
        for k, group in groupby(segments(folder, filename), key=lambda s: s[0]):
            start = next(group)
            z = start[3] + 1
            if z not in sheets:
                continue
            chain = contour([start, *group])
            if filename == "regions":
                sheets[z][k] = dict(net=start[1], shell=chain, windows=[])
            else:
                sheets[z][start[2]]["windows"].append(chain)
    for z, sheet in sheets.items():
        for key, item in sheet.items():
            area = sh.Polygon(item["shell"], item["windows"])
            require(area.is_valid and area.area > 0, f"invalid copper area on L{z} #{key}")
            item["area"] = area
    return sheets


def copper_screen(folder, table, paths):
    import shapely as sh
    from .reroute import flatten

    sheets = copper(folder)
    minimum = float("inf")
    crossings = []
    for layer, sheet in sheets.items():
        tree = sh.STRtree([item["area"] for item in sheet.values()])
        keys = list(sheet)
        for k, record in table.items():
            if record["layer"] != layer:
                continue
            geometry = sh.LineString(flatten(paths[k]))
            nearest = tree.nearest(geometry)
            # Conservatively use the larger half width for the entire chain.
            minimum = min(minimum, tree.geometries[nearest].distance(geometry) - 0.07493)
            for i in tree.query(geometry, predicate="dwithin", distance=0.07493 + 0.0762):
                crossings.append([k, layer, keys[i], sheet[keys[i]]["net"]])
    return dict(
        region_count=sum(map(len, sheets.values())),
        min_gap_lower_bound_mm=round(minimum, 6),
        below_rule=crossings,
    )


def adaptive(chains):
    """Validate at editor precision. Re-sample arcs only, never heal or cut copper."""
    import shapely as sh

    for tolerance in (0.0005, 0.0001, 0.00001):
        loops = [
            [(round(p[0], 6), round(p[1], 6)) for p in contour(chain, tolerance)] for chain in chains
        ]
        shape = sh.Polygon(loops[0], loops[1:])
        if shape.area > 0 and shape.is_valid:
            return shape, tolerance
    raise ValueError("invalid region " + str(chains[0][0][0]))


def artwork(folder):
    """All decoded net-linked copper areas. Iterate in source order, keep cutouts grouped."""
    cuts = defaultdict(list)
    for k, group in groupby(segments(folder, "cutouts"), key=lambda r: r[0]):
        chain = list(group)
        cuts[chain[0][2]].append(chain)
    seen = set()
    for k, group in groupby(segments(folder, "regions"), key=lambda r: r[0]):
        chain = list(group)
        n, z = chain[0][1], chain[0][3] + 1
        windows = cuts.pop(k, [])
        require(
            k not in seen and 1 <= z <= 44 and all(c[0][1] == n and c[0][3] + 1 == z for c in windows),
            "copper ownership",
        )
        seen.add(k)
        area, step = adaptive([chain, *windows])
        yield z, k, n, area, step
    require(not cuts and len(seen) == 7990, "unlinked window or missing copper body")
