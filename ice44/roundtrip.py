"""Verify every annotated shape, including region windows, after native load/save."""

from collections import Counter
import hashlib
import json
import re
import struct
from . import native, reference as ref, layout
from .compare import rows
from .geometry import require

# Deliberately restricted to S44-Context's writer and the pinned editor export.
START = re.compile(r"ha:(line|padstack_ref|polygon)\.(\d+) \{")
ATTR = re.compile(r"\b(s44_\w+|s44|proto|term|x1?|y1?|x2|y2|thickness)=([^; }\s]+)")
RING = re.compile(r"ta:(contour|hole) \{|\{ ([-.\w]+); ([-.\w]+) \}")
POINT = struct.Struct("<ii")


def nm(text):
    return round(native.number(text) * 1e6)


def fingerprint(lines, output, debug=None):
    """Editor may reorder objects, so compare SHA by ID and retain multiplicity."""
    sheet = ""
    objects = {}
    counts = Counter()

    def append(record):
        kind, idx, z, text = record
        if not any(token in text for token in ("s44_", "s44=")):
            return
        values = dict(ATTR.findall(text))
        signature = hashlib.sha256()
        attrs = sorted(
            (k, v) for k, v in values.items() if k.startswith("s44") or k in ("proto", "term")
        )
        fields = {
            "padstack_ref": ("x", "y"),
            "line": ("x1", "y1", "x2", "y2", "thickness"),
            "polygon": (),
        }[kind]
        pos = tuple(nm(values[k]) for k in fields)
        if kind == "padstack_ref":
            z = ""
        signature.update(repr((kind, z, attrs, pos)).encode("ascii"))
        if kind == "polygon":
            require(z.startswith("Cu") and "s44_region" in values, "unknown polygon")
            c = 0
            for ring, x, y in RING.findall(text):
                if ring:
                    if output:
                        require(ring == ("hole" if c else "contour"), "hole polarity")
                    signature.update(b"H" if c else b"S")
                    c += 1
                else:
                    signature.update(b"P" + POINT.pack(nm(x), nm(y)))
                    counts["vertices"] += 1
            require(c >= 1, "lost region contour")
            counts["windows"] += c - 1
        require(idx not in objects, "repeated object ID")
        objects[idx] = signature.digest()
        counts[kind] += 1

    pending = None
    chunks = []
    for row in lines:
        row = row.strip()
        if row.startswith(("ha:font {", "ha:netlists {", "ha:layer_stack {")):
            break
        if row.startswith(("ha:Cu", "ha:Outline ")):
            sheet = row.split()[0][3:]
        if not output:
            if "s44_" in row or "s44=" in row:
                found = START.search(row)
                if found:
                    append((*found.groups(), sheet, row))
            continue
        if row.startswith(("ha:line.", "ha:padstack_ref.", "ha:polygon.")):
            found = START.match(row)
            require(found is not None, "editor object syntax")
            pending = (*found.groups(), sheet)
            chunks = [row]
        elif row.startswith(("subc-role=", "ha:subc.", "ha:subc-aux ")):
            pending = None
        elif pending:
            if row.startswith(("x1=", "proto=", "term=", "s44", "ta:contour ", "ta:hole ", "{ ")):
                chunks.append(row)
            if row == "}" and any("s44" in r for r in chunks[-4:]):
                append((*pending, " ".join(chunks)))
                pending = None
    digest = hashlib.sha256()
    for idx in sorted(objects, key=int):
        digest.update(struct.pack("<I", int(idx)) + objects[idx])
    if debug is not None:
        debug.update(objects)
    return dict(counts=dict(counts), sha256=digest.hexdigest())


def check_context(verified, output, *, refined=False, candidate=False):
    ref.checked_tables(verified)
    model = json.loads((output / "model.json").read_bytes())
    reinforced = candidate and model.get("revision") in (
        "S44-R7",
        "S44-R8",
        "S44-R9",
        "S44-R10",
        "S44-R11",
        "S44-R12",
    )
    corrected = candidate and (reinforced or model.get("revision") == "S44-R6")
    board = output / (
        model["revision"] + ".lht"
        if reinforced
        else "S44-R6.lht"
        if corrected
        else "S44-R5.lht"
        if candidate
        else "S44-R4.lht"
        if refined
        else "S44-Context.lht"
    )
    require(model["source"] == ref.digest(board), "changed study file")
    native_dir = output / "native"

    def read(n):
        return (native_dir / n).read_text()

    require(all(native.quiet(read(n + ".log")) for n in ("load", "read", "stat")), "editor warning")
    layers = layout.stack_names(read("stackup.tdx"))
    stack = [
        f"Cu{int(i) + 1:02}_" + name.replace("/", "_") for i, name in rows(verified / "tables", "layers")
    ]
    require(layers == [layer["name"] for layer in model["layers"]] == stack, "changed layer assignment")
    stats = read("editor.stat")
    require(
        re.findall(r"name=\{(Cu\w+)\}\s+empty=(yes|no)", stats) == [(n, "no") for n in layers],
        "missing copper",
    )
    for k, v in dict(
        top_side=2451,
        bottom_side=5862,
        nets=5837,
        physical_copper_layers=44,
        terms=34292,
        holes_plated=55829 if refined else 55831,
        holes_unplated=89,
        slots=2 if refined else 0,
    ).items():
        check = re.findall(rf"(?m)^\s*{k}=(\d+)$", stats)
        require(check and all(int(n) == v for n in check), "editor statistic " + k)
    names = {k: v or "ANON_" + k for k, v in rows(verified / "tables", "nets")}
    parts = {k: name or "ANONPART" + k for k, name, *rest in rows(verified / "tables", "components")}
    expect = Counter(
        (names[n], parts[c], t.split(".")[1])
        for _, c, n, t, *_ in rows(verified / "tables", "pins")
        if n != "0"
    )
    actual = Counter(
        tuple(row.split()[1:])
        for row in read("nets.tdx").splitlines()
        if row.strip().startswith("conn ")
    )
    require(expect == actual, "terminal mismatch")
    with board.open() as f:
        before = fingerprint(f, False)
    print("context geometry", before, flush=True)
    with (native_dir / "roundtrip.lht").open() as f:
        after = fingerprint(f, True)
    require(before == after, "saved geometry differs")
    counts = dict(
        line=836345 + int(reinforced) if corrected else 836253,
        padstack_ref=90054,
        vertices=8537687,
        windows=94214,
        polygon=7990,
    )
    if candidate:
        counts.update(vertices=17325633, polygon=8131, windows=240225)
        if model["revision"] in {"S44-R11", "S44-R12"}:
            counts.update(vertices=17320908, polygon=7990, line=836348)
    elif refined:
        counts.update(vertices=17463742, polygon=29806, windows=240284)
    require(after["counts"] == counts, "coverage")
    hashes = {
        n: ref.digest(native_dir / n)
        for n in ("nets.tdx", "stackup.tdx", "editor.stat", "roundtrip.lht")
    }
    return dict(
        model, roundtrip=dict(after, connections=sum(actual.values()), active_copper=44, evidence=hashes)
    )


def prototypes(lines):
    """Read only this writer's padstack dialect. Preserve ownership, order and all lengths."""
    shapes = {}
    owner = "board"
    block = []
    depth = 0

    def number(name, val):
        return int(val) if name in ("htop", "hbottom", "hplated", "square") else nm(val)

    def properties(text):
        return sorted((k, number(k, s)) for k, s in re.findall(r"(\w+)\s*=\s*([^;\s}]+)", text))

    def single(expr, text):
        (hit,) = re.findall(expr, text)
        return hit

    def face(text):
        layers = single(r"ha:layer_mask\s*\{([^}]*)\}", text)
        sides = tuple(sorted(re.findall(r"(\w+)\s*=\s*1\b", layers)))
        require(sides, "empty shape mask")
        typ, body = single(r"(ps_circ|ps_line|ps_poly)\s*\{([^}]*)\}", text)
        if typ == "ps_poly":
            values = [nm(s) for s in body.replace(";", " ").split()]
            require(len(values) >= 6 and len(values) % 2 == 0, "bad custom polygon")
        else:
            values = properties(body)
        return (sides, typ, tuple(values))

    for row in lines:
        row = row.strip()
        if not block:
            if row.startswith(("ha:Cu", "ha:font ", "ha:layer_stack ")):
                break
            if row.startswith("ha:subc."):
                owner = single(r"ha:subc\.(\d+)", row)
            if row.startswith("li:padstack_prototypes { ha:ps_proto_v6."):
                row = row[len("li:padstack_prototypes { ") :]
            if not row.startswith("ha:ps_proto_v6."):
                continue
        block.append(row)
        depth += row.count("{") - row.count("}")
        if depth <= 0:
            require(depth >= -1, "prototype nesting")
            depth = 0
            header, *parts = " ".join(block).split("ha:ps_shape_v4")
            key = (owner, single(r"ha:ps_proto_v6\.(\d+)", header))
            require(key not in shapes and len(properties(header)) == 4, "pad prototype mismatch")
            shapes[key] = (properties(header), tuple(face(part) for part in parts))
            block = []
    require(not block and shapes, "missing or truncated prototypes")
    return shapes


def check_prototypes(src, dst):
    with src.open() as f:
        expected = prototypes(f)
    with dst.open() as f:
        found = prototypes(f)
    require(expected == found, "pad aperture or hole changed on native save")
    digest = hashlib.sha256()
    for key, signature in sorted(found.items()):
        digest.update(repr((key, signature)).encode("ascii"))
    return dict(prototypes=len(found), owners=len({k[0] for k in found}), fingerprint=digest.hexdigest())
