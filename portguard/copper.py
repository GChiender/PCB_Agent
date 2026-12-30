"""Per-net, layer-aware copper reachability. Every cut is in memory on immutable shapes."""
from collections import defaultdict
from itertools import combinations
import math

import networkx as nx
from shapely import LineString, Point, Polygon, STRtree, union_all


def polygons(g):
    if g.is_empty:
        return
    if g.geom_type == "Polygon":
        yield g
    elif hasattr(g, "geoms"):
        for child in g.geoms:
            yield from polygons(child)


def solid(points):
    if len(points) < 3 or not all(math.isfinite(v) for p in points for v in p):
        raise ValueError("invalid contour")
    shape = Polygon(points)
    # KiCad fractures holes with doubled edges. Split along those slits.
    if not shape.is_valid:
        shape = shape.buffer(0)
    if shape.is_empty or not shape.is_valid:
        raise ValueError("invalid copper")
    return shape


def pad_name(p):
    return p["ref"] + "." + p["pin"]


def drill_trees(snapshot):
    """Full stack of through-pad holes and actual layer spans for via bores."""
    by_layer = defaultdict(list)
    for pad in snapshot["pads"]:
        for ring in pad["hole"]:
            hole = solid(ring)
            for layer in range(1, snapshot["layer_count"] + 1):
                by_layer[layer].append(hole)
    for v in snapshot["vias"]:
        hole = Point(v["xy"]).buffer(v["drill"]/2, quad_segs=32)
        for layer in v["layers"]:
            by_layer[layer].append(hole)
    return {layer: STRtree(holes) for layer, holes in by_layer.items()}


def without_zones(layers, pins, bridges, roots, targets):
    """Walk the saved traces and barrels only. Never infer contact across a gap."""
    shapes = {n: [(k, g) for k, g in pieces if not k.startswith("f")]
              for n, pieces in layers.items()}
    graph, ports, _ = contacts(shapes, pins, bridges)
    result = dict(pads={p: sum(x == p for x in pins.values()) for p in sorted(targets)},
                  reached={}, tracks={}, vias={}, partial={}, joined=[])
    for root in sorted(roots):
        seen = from_root(graph, ports.get(root))
        keys = {graph.nodes[n]["key"] for n in seen}
        result["reached"][root] = sorted(t for t in targets if ports.get(t) and ports[t] <= seen)
        result["partial"][root] = sorted(t for t in targets if ports[t] & seen and ports[t] - seen)
        result["tracks"][root] = sorted(k for k in keys if k.startswith("t"))
        result["vias"][root] = sorted(k for k in keys if k.startswith("v"))
        result["joined"].extend([root, other] for other in sorted(roots)
                                if root < other and seen & ports[other])
    return result


def copper_parts(items, drills=None):
    layers = defaultdict(list)
    names, holes, bridges = {}, defaultdict(list), set()
    for i, p in enumerate(items["pads"]):
        key = "p" + str(i)
        names[key] = pad_name(p)
        if p["plated"]:
            if not p["hole"]:
                raise ValueError("missing plated drill")
            bridges.add(key)
        for layer in p["layers"]:
            if not p["copper"].get(str(layer)):
                raise ValueError("missing layer-specific land")
            for ring in p["copper"][str(layer)]:
                layers[layer].append((key, solid(ring)))
            holes[layer].extend(solid(r) for r in p["hole"])
    for via in items["vias"]:
        if not 0 < via["drill"] < via["d"] or not via["layers"]:
            raise ValueError("invalid via")
        bridges.add(via["key"])
        at = Point(via["xy"])
        rim = at.buffer(via["d"] / 2, quad_segs=32)
        drill = at.buffer(via["drill"] / 2, quad_segs=32)
        for layer in via["layers"]:
            layers[layer].append((via["key"], rim))
            holes[layer].append(drill)
    for t in items["tracks"]:
        if "mid" in t or not 0 < t["w"] < float("inf"):
            raise ValueError("unsupported track")
        layers[t["layer"]].append((t["key"], LineString([t["a"], t["b"]]).buffer(
            t["w"] / 2, quad_segs=32)))
    for z in items["filled"]:
        for idx, ring in enumerate(z["points"], 1):
            layers[z["layer"]].append((z["key"] + "." + str(idx), solid(ring)))
    for layer, pieces in layers.items():
        tree = drills.get(layer) if drills is not None else STRtree(holes[layer])
        if tree is None or not len(tree):
            continue
        for i, (key, geom) in enumerate(pieces):
            touched = tree.query(geom, predicate="intersects")
            if len(touched):
                pieces[i] = (key, geom.difference(union_all(tree.geometries.take(touched))))
    return layers, names, bridges


def contacts(layers, pins, bridges, remove=None):
    # Deleting a port must also cut a single unbroken segment crossing its land.
    graph = nx.Graph()
    objects, barrel, ports = defaultdict(set), defaultdict(list), defaultdict(set)
    removed = {k for k, name in pins.items() if name.split(".", 1)[0] == remove}
    for layer, pieces in layers.items():
        hole = union_all([g for k, g in pieces if k in removed]) if removed else None
        shapes, nodes = [], []
        for key, shape in pieces:
            if key in removed:
                continue
            if hole is not None and shape.intersects(hole):
                shape = shape.difference(hole)
            for part in polygons(shape):
                node = (layer, len(nodes))
                graph.add_node(node, key=key)
                objects[key].add(node)
                if key in bridges:
                    barrel[key].append(node)
                if key in pins:
                    ports[pins[key]].add(node)
                shapes.append(part)
                nodes.append(node)
        if not shapes:
            continue
        left, right = STRtree(shapes).query(shapes, predicate="intersects")
        for i, j in zip(left, right):
            if i < j:
                graph.add_edge(nodes[i], nodes[j])
    for key, group in barrel.items():
        if len({n[0] for n in group}) != len(group):
            raise ValueError("ambiguous disjoint copper on a plated barrel")
        graph.add_edges_from(combinations(group, 2))
    return graph, ports, objects


def from_root(graph, terminals):
    if not terminals:
        return set()
    return set(nx.multi_source_dijkstra_path_length(graph, list(terminals), weight=None))


def missing(ports, expected, reached):
    return sorted({x.split(".", 1)[0] for x in expected
                   if not ports.get(x) or not ports[x] <= reached})


def measure(parts, roots, targets, *, check_split=True, drills=None):
    layers, pins, bridges = copper_parts(parts, drills)
    graph, ports, objects = contacts(layers, pins, bridges)
    roots = set(roots)
    targets = set(targets)
    ends = {p.split(".", 1)[0] for p in targets}
    unknown = sorted((roots | targets) - set(ports))
    found = {u for k in roots for u in ports.get(k, ())}
    # Test all physical copies, even if repeated pins have a common pin number.
    actual = set().union(*ports.values())
    first = min(found or actual) if (found or actual) else None
    reached = from_root(graph, [first]) if first is not None else set()
    connected = bool(actual) and actual <= reached
    if any(k not in objects for k in pins):
        unknown.append("missing-land")
    cuts, shared, tests, planes, isolation = [], [], [], [], {}
    bored = [t["key"] for t in parts["tracks"] if t["key"] not in objects]
    if connected and found and len(ends) > 1 and check_split and not unknown:
        # A short drafting stroke can lie entirely inside a finished drill.
        # Its deletion has zero effect but remains a trial for that object.
        for key in bored:
            isolation[key] = sorted(targets)
        for ref in sorted(ends):
            sub, remaining, _ = contacts(layers, pins, bridges, ref)
            anchors = {u for r in roots for u in remaining.get(r, ())}
            others = {p for p in targets if p.split(".", 1)[0] != ref}
            if not anchors:
                unknown.append("root-under-" + ref)
                continue
            lost = missing(remaining, others, from_root(sub, anchors))
            tests.append({"via": ref, "lost": lost})
            if lost:
                cuts.append(tests[-1])
        # Remove the complete drawing object, without refilling neighbouring copper.
        # Count all stranded outlets, even when they split into separate components.
        for key, group in objects.items():
            if key in pins:
                continue
            sub = nx.subgraph_view(graph, filter_node=lambda x: x not in group)
            remaining = from_root(sub, found)
            isolation[key] = sorted(p for p in targets if ports[p] <= remaining)
            if key.startswith("f") and "." in key:
                if not isolation[key]:
                    planes.append(key)
                continue
            lost = missing(ports, targets, remaining)
            if len(lost) > 1:
                shared.append({"item": key, "lost": lost})
    bare = without_zones(layers, pins, bridges, roots, targets) if check_split and len(ends) > 1 else None
    return {"bare": bare, "complete": not unknown, "reach": connected, "unknown": unknown,
            "cuts": cuts, "shared": shared, "tested": tests, "planes": planes,
            "isolation": isolation, "bored": bored,
            "components": nx.number_connected_components(graph), "fragments": len(graph),
            "contacts": graph.number_of_edges(),
            "missing": sorted(p for p, points in ports.items() if not points <= reached)}
