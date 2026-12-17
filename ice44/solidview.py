"""Read a second parser's measurements and prepare an offline mechanical inspection."""

import argparse
import base64
import json
from math import isclose
from pathlib import Path
from . import ledger, reference as ref
from .geometry import require

BASE = ref.HERE / "evidence"
READER = ref.HERE / "reader"


def dimensions(actual, brd):
    w, h, t = brd
    require(
        len(actual) == 3
        and all(isclose(v, q, abs_tol=1e-4, rel_tol=0) for v, q in zip(actual, (w, t, h))),
        "incorrect axes or scale",
    )


def checked(path, expected):
    require(
        not path.is_symlink() and path.is_file() and ref.digest(path) == expected,
        "unverified asset " + path.name,
    )
    return path


def agree(body, solid, other):
    require(
        body["source"] == solid["source"] == ledger.read(BASE / "model8.json")["source"]
        and body["release"] == solid["release"] == "BLOCKED",
        "model or scope changed",
    )
    dimensions(other["bounds_mm"], body["bbox_mm"])
    holes = body["through_circles"] + body["plated_slots"] + body["profile_slot"]
    require(
        other["sha256"] == solid["sha256"]
        and other["body_count"] == body["readback"]["solids"] == 1
        and other["sealed"]
        and solid["closed"]
        and other["euler"] == solid["euler"] == 2 - 2 * holes
        and holes == solid["through_voids"],
        "disconnected or incomplete mesh",
    )
    require(
        solid["unit"] == "m"
        and abs(solid["volume_mm3"] - other["volume_mm3"]) < 0.01
        and abs(body["readback"]["volume_mm3"] - other["volume_mm3"]) < 50,
        "mesh volume mismatch",
    )
    return holes


def independent(glb):
    import trimesh

    path = checked(glb / "S44-R8-Through-Study.glb", ledger.read(BASE / "solid.json")["sha256"])
    mesh = trimesh.load(path, force="mesh", process=False)
    data = dict(
        sha256=ref.digest(path),
        trimesh=trimesh.__version__,
        sealed=bool(mesh.is_watertight and mesh.is_volume and mesh.is_winding_consistent),
        body_count=int(mesh.body_count),
        euler=int(mesh.euler_number),
        volume_mm3=round(float(mesh.volume * 1e9), 6),
        bounds_mm=(mesh.extents * 1000).round(6).tolist(),
    )
    agree(ledger.read(BASE / "body.json"), ledger.read(BASE / "solid.json"), data)
    with (glb / "import.json").open("x", encoding="utf-8") as f:
        f.write(json.dumps(data, indent=2) + "\n")
    return data


def build(glb, body, frames, output):
    def frozen(folder, name):
        return ledger.read(checked(folder / (name + ".json"), ref.digest(BASE / (name + ".json"))))

    m = frozen(body, "body")
    s = frozen(glb, "solid")
    other = frozen(glb, "import")
    voids = agree(m, s, other)
    mounts = ledger.read(checked(body / "mounts.json", m["points"]))
    images = ledger.read(frames / "frames.json")
    require(images["boards"]["R8"] == s["source"], "wrong drawings")

    def encoded(p, sha):
        return base64.b64encode(checked(p, sha).read_bytes()).decode("ascii")

    def face(layer):
        n = f"L{layer:02}"
        f = images["pictures"][n]
        require((f["layer"], f["width"], f["height"]) == (layer, 1820, 1330), "texture registration")
        return encoded(frames / (n + ".png"), f["sha"])

    data = dict(
        bbox=m["bbox_mm"],
        source=m["source"],
        solid=s,
        voids=voids,
        other=other,
        omitted=m["omitted_partial_depth"],
        mounts=sorted(mounts, key=lambda row: int(row["refdes"][2:])),
        front=face(1),
        back=face(44),
        mesh=encoded(glb / "S44-R8-Through-Study.glb", s["sha256"]),
    )

    def template(ext):
        return (READER / ("solid." + ext)).read_text(encoding="utf-8")

    text = (
        template("html")
        .replace("%%CSS%%", template("css"))
        .replace("%%JS%%", template("js"))
        .replace("%%DATA%%", json.dumps(data, separators=(",", ":")).replace("<", "\\u003c"))
    )
    with output.open("x", encoding="utf-8") as f:
        f.write(text)
    return dict(
        file=ref.digest(output),
        model=m["model"],
        source=m["source"],
        mesh=s["sha256"],
        through=voids,
        mounts=len(mounts),
        release="BLOCKED",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("glb", type=Path)
    parser.add_argument("--view", nargs=3, metavar=("BODY", "FRAMES", "OUTPUT"), type=Path)
    args = parser.parse_args()
    print(build(args.glb, *args.view) if args.view else independent(args.glb))
