"""Portable, watertight glTF view of the through-only body. No component shapes."""

import argparse
from math import acos, ceil, pi
from pathlib import Path
import json
import struct

from . import body, ledger, reference as ref
from .compare import save
from .geometry import require


def audit(vertices, faces, holes, target):
    import numpy as np

    require(
        vertices.ndim == faces.ndim == 2
        and faces.shape[1] == vertices.shape[1] == 3
        and 0 <= faces.min() <= faces.max() < len(vertices)
        and np.isfinite(vertices).all(),
        "invalid triangles",
    )
    a, b, c = vertices[faces].astype("float64").transpose(1, 0, 2)
    normals = np.cross(b - a, c - a)
    require((np.linalg.norm(normals, axis=1) > 1e-17).all(), "degenerate face")
    volume = float(np.einsum("ij,ij->", normals, a)) * 1e9 / 6
    require(abs(volume - target) < target * 0.001, "incorrect scale or orientation")
    # Every directed edge appears once and has exactly one reversed edge.
    n = len(vertices)
    src = faces.reshape(-1).astype("int64")
    dst = faces[:, [1, 2, 0]].reshape(-1).astype("int64")
    ordered = np.sort(src * n + dst)
    require(
        (np.diff(ordered) > 0).all()
        and len(np.unique(src)) == n
        and np.array_equal(ordered, np.sort(dst * n + src)),
        "open skin or incorrect winding",
    )
    euler = int(n + len(faces) - len(src) // 2)
    require(euler == 2 - 2 * holes, "lost holes or components")
    return dict(euler=euler, vertices=n, triangles=len(faces), closed=True, volume_mm3=round(volume, 6))


def extrude(dims, cuts, depth):
    import numpy as np
    import shapely as sh
    from scipy.spatial import Delaunay

    w, h, r = dims

    def resolution(radius):
        return max(4, ceil(pi / (4 * acos(1 - min(0.002 / radius, 1.0)))))

    contour = sh.box(r, r, w - r, h - r).buffer(r, quad_segs=resolution(r)).exterior
    loops = [contour]
    for hole in cuts:
        coords = [a[:2] for a in hole.axes()]
        center = sh.Point(coords[0]) if len(coords) == 1 else sh.LineString(coords)
        loops.append(center.buffer(hole.r, quad_segs=resolution(hole.r)).exterior)
    section = sh.Polygon(loops[0], holes=loops[1:])
    require(section.is_valid, "invalid tessellation")
    # These contours are all convex and disjoint. Accept unconstrained Delaunay
    # only when the oriented shells below prove every boundary edge is present.
    parts = []
    for i, loop in enumerate(loops):
        pts = sh.get_coordinates(loop)[:-1]
        parts.append(pts if loop.is_ccw == (i == 0) else pts[::-1])
    pts = np.vstack(parts)
    sizes = np.asarray(list(map(len, parts)))
    owner = np.repeat(np.arange(len(sizes)), sizes)
    triangles = Delaunay(pts).simplices
    group = owner[triangles]
    top = triangles[(group.max(axis=1) != group.min(axis=1)) | (group.max(axis=1) == 0)]
    n = len(pts)
    start = np.arange(n)
    end = start + 1
    end[np.cumsum(sizes) - 1] -= sizes
    f = np.vstack(
        [
            top,
            top[:, ::-1] + n,
            np.column_stack([end, start, start + n]),
            np.column_stack([end, start + n, end + n]),
        ]
    ).astype("<u4")

    def verts(y):
        return np.column_stack([pts[:, 0] - w / 2, np.full(n, y), h / 2 - pts[:, 1]])

    v = (np.vstack([verts(depth / 2), verts(-depth / 2)]) * 0.001).astype("<f4")
    info = audit(v, f, len(cuts), body.volume(dims, cuts, depth))
    require(
        abs(info["volume_mm3"] - section.area * depth) < max(1e-5, info["volume_mm3"] * 1e-6),
        "tessellated volume disagrees with section",
    )
    return v, f, info


def encode(path, v, f):
    """glTF uses metres and a right-handed frame with +Y up."""
    size = v.nbytes + f.nbytes
    document = dict(
        asset=dict(version="2.0", generator="S44 board-body exercise"),
        scene=0,
        scenes=[dict(nodes=[0])],
        nodes=[dict(mesh=0, name="S44-R8 through-only, not for fabrication")],
        meshes=[dict(primitives=[dict(attributes=dict(POSITION=0), indices=1, material=0, mode=4)])],
        materials=[
            dict(
                name="Illustrative solder mask",
                pbrMetallicRoughness=dict(
                    baseColorFactor=[0.021, 0.19, 0.137, 1], metallicFactor=0.06, roughnessFactor=0.52
                ),
            )
        ],
        buffers=[dict(byteLength=size)],
        bufferViews=[
            dict(buffer=0, byteOffset=0, byteLength=v.nbytes, target=34962),
            dict(buffer=0, byteOffset=v.nbytes, byteLength=f.nbytes, target=34963),
        ],
        accessors=[
            dict(
                bufferView=0,
                componentType=5126,
                count=len(v),
                type="VEC3",
                min=v.min(axis=0).tolist(),
                max=v.max(axis=0).tolist(),
            ),
            dict(bufferView=1, componentType=5125, count=f.size, type="SCALAR"),
        ],
    )
    head = json.dumps(document, separators=(",", ":")).encode()
    head += b" " * (-len(head) % 4)
    with path.open("xb") as out:
        out.write(struct.pack("<4sIII4s", b"glTF", 2, 28 + len(head) + size, len(head), b"JSON"))
        out.write(head)
        out.write(struct.pack("<I4s", size, b"BIN\0"))
        out.write(v.tobytes())
        out.write(f.tobytes())


def verify(path, holes, target):
    import numpy as np

    contents = path.read_bytes()
    require(len(contents) > 28, "empty GLB")
    magic, version, size, n, kind = struct.unpack_from("<4sIII4s", contents)
    require(
        (magic, version, size, kind) == (b"glTF", 2, len(contents), b"JSON") and 28 + n < size,
        "short file",
    )
    data = json.loads(contents[20 : 20 + n])
    length, code = struct.unpack_from("<I4s", contents, 20 + n)
    require(
        code == b"BIN\0" and size == 28 + n + length == 28 + n + data["buffers"][0]["byteLength"],
        "missing buffer",
    )
    vertex, index = data["accessors"]
    require(
        (vertex["componentType"], index["componentType"]) == (5126, 5125)
        and vertex["count"] * 12 + index["count"] * 4 == length,
        "unexpected format",
    )
    v = np.frombuffer(contents, dtype="<f4", offset=28 + n, count=3 * vertex["count"]).reshape(-1, 3)
    f = np.frombuffer(contents, dtype="<u4", offset=28 + n + v.nbytes).reshape(-1, 3)
    return audit(v, f, holes, target)


def build(verified, output):
    import scipy

    dims, cuts, _ = body.subject(verified)
    depth = 5.62
    output.mkdir()
    dest = output / "S44-R8-Through-Study.glb"
    v, f, info = extrude(dims, cuts, depth)
    encode(dest, v, f)
    require(verify(dest, len(cuts), body.volume(dims, cuts, depth)) == info, "GLB readback")
    report = dict(
        info,
        through_voids=len(cuts),
        model="S44-R8",
        source=ledger.read(ref.HERE / "evidence/model8.json")["source"],
        max_sagitta_mm=0.002,
        scipy=scipy.__version__,
        unit="m",
        sha256=ref.digest(dest),
        release="BLOCKED",
    )
    save(output / "solid.json", report)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("verified", type=Path)
    p.add_argument("output", type=Path)
    print(build(**vars(p.parse_args())))
