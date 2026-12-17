"""Post-freeze comparison of one board. Raw data and derived artwork stay outside Git."""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import unicodedata
import xml.etree.ElementTree as ET
import zipfile

from . import reference as ref
from .geometry import require

REVISION = "f38fb8f48031eb78d654a78a79453e580b634f93"


def save(path, data):
    with path.open("x", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False, sort_keys=True, allow_nan=False)
        f.write("\n")


READER_DIGEST = "80543cd2a7535503b772cc77988ce3bac72a4e9cdc837c3055a6828517717ae8"


def reader_digest(repo):
    """Hash the actual include tree as well as the pinned parser's license."""
    root = repo / "src"
    require(root.is_dir() and not root.is_symlink(), "reader source directory")
    entries = sorted(root.rglob("*"))
    require(
        all(not p.is_symlink() and (p.is_dir() or p.is_file()) for p in entries),
        "unexpected reader source entry",
    )
    files = [repo / "LICENSE", *(p for p in entries if p.is_file())]
    rows = "".join(f"{ref.digest(p)}  {p.relative_to(repo).as_posix()}\n" for p in files)
    return hashlib.sha256(rows.encode()).hexdigest()


def adapter(src, repo, folder, reader):
    """Only invoke the experimental adapter on a verified SMB. No downloads."""
    require(ref.digest(src / "icesmb.brd") == ref.INPUTS["icesmb.brd"], "unknown BRD")

    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()

    require(reader_digest(repo) == READER_DIGEST, "changed brd_parser sources or license")
    if (repo / ".git").exists():
        require(
            git("rev-parse", "HEAD") == REVISION and not git("status", "--porcelain", "--", "src"),
            "use a clean checkout of pinned brd_parser",
        )
    require(reader in ("read_smb", "read_fab"), "unknown reader")
    exe = folder.resolve() / reader
    require(not exe.exists() and not exe.is_symlink(), "adapter already exists")
    sources = [
        "parser/parser",
        "printing/printers",
        "printing/utils",
        "structure/types",
        "structure/utils",
        "structure/cadence_fp",
    ]
    subprocess.run(
        [
            "g++",
            "-std=c++17",
            "-O1",
            "-I.",
            str(ref.HERE / "tools" / (reader + ".cpp")),
            *["lib/" + s + ".cpp" for s in sources],
            "-o",
            str(exe),
        ],
        check=True,
        cwd=repo / "src",
    )
    return exe


def extract(src, repo, folder):
    src = src.resolve()
    folder = folder.resolve()
    out = folder / "tables"
    out.mkdir()
    exe = adapter(src, repo, folder, "read_smb")
    subprocess.run([str(exe), str(src / "icesmb.brd"), str(out)], check=True, cwd=folder)
    return out


def board_bom(path):
    with zipfile.ZipFile(path) as z:
        labels = ["".join(r.itertext()) for r in ET.fromstring(z.read("xl/sharedStrings.xml"))]
        sheet = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
        rows = []
        for row in sheet.findall(".//{*}row"):
            d = {}
            for cell in row.findall("{*}c"):
                v = cell.findtext("{*}v")
                if v is not None:
                    d[re.sub(r"\d+$", "", cell.get("r"))] = labels[int(v)] if cell.get("t") == "s" else v
            if d.get("A") == "Assembly Number":
                require(d["B"] == "R4118-G0001-07", "wrong BOM")
            if d.get("A") == "1":
                rows.append([d.get(k, "") for k in "ABCDEFGHIJ"])
    return rows


def assembly_bom(path):
    import xlrd

    sheet = xlrd.open_workbook(str(path)).sheet_by_name("BOM")
    rows = []
    cables = {}
    parents = {}
    for i in range(9, sheet.nrows):
        row = sheet.row_values(i)
        if not row[0]:
            continue
        depth = int(row[0])
        parents[depth] = row[2]
        if depth == 3 and parents[2] == "R4118-G0001-08":
            rows.append(row)
        if depth == 2 and "ULTRAPASS XR" in row[6]:
            require("2X ULTRAPASS" in row[6] and float(row[4]) == 1, "unsupported assembly")
            cables[row[2]] = {"owner": parents[1], "row": i + 1}
    require(len(cables) == 8, "SMB harness count")
    return rows, cables


def component_list(rows):
    parts = {}
    for row in rows:
        refs = [s.strip() for s in row[5].split(",")]
        require(len(refs) == float(row[4]), "quantity mismatch " + row[2])
        for name in refs:
            require(name and name not in parts, "missing or duplicate reference")
            parts[name] = row[2]
    return parts


def compare_boms(src, placed, schematic, folder):
    first = board_bom(src / "icesmb.xlsx")
    second, cables = assembly_bom(src / "ice-tla.xls")
    a, b = component_list(first), component_list(second)
    dif = ref.variant_diff(a, b)
    require(
        a["PCB"] == b["PCB"] == "R4118-B0001-05"
        and all(
            any(r[5] == "PCB" and "265X370X5.62MM,44 LAY" in r[6] for r in group)
            for group in (first, second)
        ),
        "PCB revision mismatch",
    )
    chips = [next(r[9] for r in group if r[5] == "U1") for group in (first, second)]
    jrefs = {v["pads"][1].split(".")[0] for v in schematic.values()}
    require(len(jrefs) == 16 and jrefs <= placed, "connector footprints missing")
    labels = {v["harness"] for v in schematic.values()}
    save(
        folder / "bom-details.json",
        {
            "first": a,
            "second": b,
            "delta": dif,
            "assembly_cables": cables,
            "layout_only": sorted(placed - b.keys()),
            "TLA_only": sorted(b.keys() - placed),
        },
    )
    return {
        "PCB": a["PCB"],
        "U1_07_08": chips,
        "asm_number_07_08": [a["U1"], b["U1"]],
        "07_refs": len(a),
        "08_refs": len(b),
        "07_to_08": {k: len(v) for k, v in dif.items()},
        "08_refs_found_in_BRD": len(b.keys() & placed),
        "BRD_named": len(placed),
        "BRD_only_vs_08": len(placed - b.keys()),
        "08_only_vs_BRD": len(b.keys() - placed),
        "J17_J32_in_SMB_BOMs": [len(jrefs & set(reference_set)) for reference_set in (a, b)],
        "cable_assemblies": len(cables),
        "harness_exact_match": len(labels & set(cables)),
        "schematic_only": sorted(labels - cables.keys()),
        "TLA_only": sorted(cables.keys() - labels),
    }


def rows(folder, name):
    with (folder / (name + ".tsv")).open(encoding="utf-8", errors="strict") as f:
        for line in f:
            yield line.rstrip("\n").split("\t")


def segments(folder, name="traces"):
    for row in rows(folder, name):
        yield list(map(int, row[:11])) + list(map(float, row[11:]))


def drill_review(folder):
    charts = defaultdict(lambda: defaultdict(list))
    for layer, x, y, text in rows(folder, "charts"):
        charts[int(layer)][int(y)].append((int(x), text))
    back = []
    drill = []
    for i, chart in sorted(charts.items()):
        lines = [[t for _, t in sorted(v)] for _, v in sorted(chart.items(), reverse=True)]
        if not lines[0][0].startswith(("DRILL CHART:", "BACKDRILL:")):
            continue
        require(lines[1] == ["ALL UNITS ARE IN MILS"], "ambiguous drill units")
        title = lines[0][0]
        if title.startswith("BACKDRILL:"):
            require(
                lines[2][1:] == ["BD_SIZE", "MNC_LAYER", "MAX_DEPTH", "MFG_STUB", "QTY"],
                "unexpected backdrill chart",
            )
            start, stop = title.split(": ")[1].split(" to ")
            size, mnc, limit, stub, qty = lines[3]
            back.append(
                dict(
                    start=start,
                    stop=stop,
                    must_not_cut=mnc,
                    quantity=int(qty),
                    size_mil=float(size),
                    max_depth_mil=float(limit),
                    stub=stub,
                )
            )
        else:
            drill.append(dict(span=title.split(": ")[1], quantity=sum(int(r[-1]) for r in lines[3:])))
    require(len(drill) == 7 and len(back) == 21, "incomplete drill tables")
    return drill, back


def outline(folder):
    by_path = defaultdict(list)
    for s in segments(folder, "edges"):
        if s[2:4] == [1, 253]:
            by_path[s[0]].append(s)

    def profile(path):
        return (
            len(path) == 8
            and sum(s[10] != 0 for s in path) == 4
            and min(s[6] for s in path) == min(s[7] for s in path) == 0
            and all(a[8:10] == b[6:8] for a, b in zip(path, path[1:] + path[:1]))
        )

    (loop,) = [p for p in by_path.values() if profile(p)]
    dims = [round(max(s[i] for s in loop) * ref.UNIT, 3) for i in (6, 7, 13)]
    require(dims == [370.0, 265.0, 2.0], "BRD rotation, scale, or corner mismatch")
    return dims


def review_routes(folder, sch, work):
    nets = {int(i): name for i, name in rows(folder, "nets")}
    ids = {k for k, name in nets.items() if name in sch}
    require(
        len(ids) == 2048 and {nets[k] for k in ids} == ref.expected(), "missing or duplicated TSC nets"
    )
    tr = defaultdict(list)
    pins = defaultdict(list)
    vias = defaultdict(list)
    chains = set()
    width = Counter()
    total = Counter()
    arc = Counter()
    parts = list(rows(folder, "components"))
    names = {p[1] for p in parts if p[1]}
    n_pins = n_vias = n_bga = 0
    for k, c, n, pin, *data in rows(folder, "pins"):
        n_pins += 1
        n_bga += pin.startswith("U1.")
        if int(n) in ids:
            pins[int(n)].append([int(k), int(c), int(n), pin, *map(int, data)])
    for item in rows(folder, "vias"):
        n_vias += 1
        if int(item[1]) in ids:
            vias[int(item[1])].append([*map(int, item[:6]), item[6], *map(int, item[7:])])
    for s in segments(folder):
        chains.add(s[0])
        total[s[3] + 1] += 1
        if s[1] in ids:
            tr[s[1]].append(s)
            arc[s[10] != 0] += 1
            width[s[5]] += 1
    stack = list(rows(folder, "layers"))
    require([int(i) for i, n in stack] == list(range(44)), "BRD stack order")
    data = {}
    for k in sorted(ids):
        tag = nets[k]
        z = tr[k][0][3] + 1
        dist = ref.check_route(tag, tr[k], vias[k], pins[k], sch[tag]["pads"])
        data[tag] = {
            **sch[tag],
            "layer": z,
            "length_mm": dist,
            "pins": pins[k],
            "vias": vias[k],
            "lines": tr[k],
        }
    freq = Counter(record["layer"] for record in data.values())
    require(freq == dict.fromkeys(ref.TX + ref.RX, 256), "wrong lane allocation")
    drill, back = drill_review(folder)
    layers = []
    for i, name in stack:
        z = int(i) + 1
        item = {"id": z, "layer": name, "segments": total[z], "tsc_nets": freq[z]}
        if freq[z]:
            require(
                stack[z - 2][1].endswith("_GND") and stack[z][1].endswith("_GND"),
                "unexpected nominal reference",
            )
            (bd,) = [r for r in back if r["start"] == "L26_BOTTOM_N1" and r["must_not_cut"] == name]
            require(bd["stop"] == stack[z][1] and bd["quantity"] >= freq[z] * 2, "chart conflict")
            item.update(direction="TD" if z in ref.TX else "RD", chart_qty=bd["quantity"])
        layers.append(item)
    summary = {
        "BRD": {
            "xy_radius_mm": outline(folder),
            "net_records": len(nets),
            "named_nets": sum(bool(v) for v in nets.values()),
            "placements": len(parts),
            "placed_pin_records": n_pins,
            "U1_pin_records": n_bga,
            "x33_records_including_test_objects": n_vias,
            "all_trace_chains": len(chains),
            "all_trace_segments": sum(total.values()),
        },
        "layers": layers,
        "drill_charts": drill,
        "backdrill_charts": back,
        "TSC": signal_stats(data, arc, width),
    }
    save(work / "tsc.json", data)
    return summary, parts, names


def signal_stats(data, arc, width):
    differences = []
    swaps = remaps = groups = 0
    lengths = [v["length_mm"] for v in data.values()]
    for name, p in data.items():
        if name[-1] != "P":
            continue
        n = data[name[:-1] + "N"]
        f = p["function"]
        require(
            n["function"][:-1] == f[:-1]
            and n["function"][-1] != f[-1]
            and n["layer"] == p["layer"]
            and p["pads"][1].split(".")[0] == n["pads"][1].split(".")[0],
            "broken pair " + name,
        )
        swaps += f[-1] != name[-1]
        remaps += f[-2] != name[-2]
        groups += int(f.split("_")[0][3:]) != int(name[3:5])
        differences.append(abs(n["length_mm"] - p["length_mm"]))

    def span(nums):
        return [round(v, 6) for v in (min(nums), max(nums))]

    return {
        "compared_nets": len(data),
        "pin_matches": 2 * len(data),
        "one_chain_per_net": True,
        "signals_per_connector": dict(Counter(v["pads"][1].split(".")[0] for v in data.values())),
        "segments": sum(arc.values()),
        "arcs": arc[True],
        "width_raw_counts": dict(width),
        "xy_length_range_mm": span(lengths),
        "intrapair_xy_range_mm": span(differences),
        "polarity_permutations_pairs": swaps,
        "lane_index_changes_pairs": remaps,
        "tsc_number_changes_pairs": groups,
        "launches": 2 * len(data),
        "via_template": ref.PAD,
        "via_drawing_span": [1, 26],
        "calculated_electrical_delay": False,
    }


def register(features, centres):
    """Map Creo ECAD_SMB X,Z to Allegro X,Y. Radius classes guide correspondence."""
    require(len(features) == len(centres) > 0, "missing mechanical item")
    used = set()
    errors = []
    for x, z, r in features:
        dist, key = min((math.dist((185 + x, 132.5 - z), p[:2]), k) for k, p in centres.items())
        require(key not in used and dist < 0.001 and centres[key][2] == r, "axis or location mismatch")
        used.add(key)
        errors.append(dist)
    return {"matched": len(used), "max_xy_error_mm": round(max(errors), 7)}


def step_features(path):
    """Targeted STEP graph traversal. Use only the pinned SMB solid, excluding other boards."""
    import mmap

    with path.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as b:
        # The file is non-monotone. Keep only the block of local entity IDs for this product.
        block = {
            int(k): v.decode("ascii").replace("\r\n", "")
            for k, v in re.findall(rb"#(125(?:0[2-9]|1[0-2])\d{3})=([^;]+);", b)
        }

    def refs(k):
        return list(map(int, re.findall(r"#(\d+)", block[k])))

    def vector(k):
        return tuple(map(float, block[k].split("(")[-1].rstrip(")").split(",")))

    require(
        "R4118-B0001-04" in block[12512414]
        and refs(12512415) == [12512414, 12512407]
        and refs(12512408) == [12512407, 12512397]
        and 12511596 in refs(12512397)
        and "SI_UNIT(.MILLI.,.METRE.)" in block[12512385]
        and vector(refs(12511606)[0]) == (-185.0, 0.0, 132.5),
        "unrecognised STEP product",
    )
    group = set()
    todo = [12511596]
    while todo:
        k = todo.pop()
        if k not in group and k in block:
            group.add(k)
            todo.extend(refs(k))
    points = [vector(refs(k)[0]) for k in group if block[k].startswith("VERTEX_POINT")]
    require([round(max(v) - min(v), 5) for v in zip(*points)] == [370.0, 5.62, 265.0], "STEP envelope")
    cylinders = set()
    for k in group:
        if block[k].startswith("CYLINDRICAL_SURFACE"):
            loc, axis, _ = refs(refs(k)[0])
            x, y, z = vector(loc)
            require(abs(vector(axis)[1]) == 1, "tilted axis")
            cylinders.add((x, z, float(block[k].split(",")[-1][:-1])))
    return sorted(cylinders)


def mechanical(src, tables, placed, work):
    pages = ref.pdf_text(src / "assembly.pdf")
    drawing = " ".join(unicodedata.normalize("NFKC", pages[0]).split())
    require(
        len(pages) == 2 and "R4118-F1002-04" in drawing and "R4118-F1001-04-ME" in drawing,
        "ME drawing scope",
    )
    features = step_features(src / "assembly.stp")
    families = {
        "P_NUT_147CT244CB178_NPTH": 1.865,
        "P_NUT_166CT244CB315_MINERVA": 2.11,
        "MTH134C315N_V8": 1.7,
        "MTH287C394N_V8": 3.65,
    }
    centres = {
        name: (int(x) * ref.UNIT, int(y) * ref.UNIT, families[fp])
        for _, name, x, y, _, _, fp, *_ in placed
        if fp in families and name.startswith("ME")
    }
    selected = [p for p in features if p[-1] in families.values()]
    report = register(selected, centres)
    require(len(selected) == 90, "expected 90 named ME centres")
    # The obround is an independent four-part inner contour on the same profile subclass.
    arcs = sorted(
        (r[11] * ref.UNIT, r[12] * ref.UNIT, r[13] * ref.UNIT)
        for r in segments(tables, "edges")
        if r[2:4] == [1, 253] and r[10] and r[13] > 10000
    )
    slot = sorted((x + 185, 132.5 - z, r) for x, z, r in features if r == 2.65 and x < 0)
    require(
        len(arcs) == len(slot) == 2 and max(math.dist(a, b) for a, b in zip(arcs, slot)) < 0.001,
        "profile slot mismatch",
    )
    save(work / "mechanical.json", {"ME_by_ref": centres, "STEP_xzr": features, "BRD_slot": arcs})
    return dict(
        report,
        STEP="R4118-B0001-04",
        assembly="R4118-F1002-04",
        x_y_thickness_mm=[370.0, 265.0, 5.62],
        STEP_cylinder_locations=len(features),
        centre_counts_by_STEP_diameter_mm=dict(Counter(str(2 * p[2]) for p in selected)),
        slot_envelope_mm=[round(slot[1][0] - slot[0][0] + 2 * slot[0][2], 3), 5.3],
        same_revision=False,
        hardware_fit_signed=False,
    )


def run(src, repo, folder):
    ref.frozen()
    inputs = ref.sources(src)
    spec = ref.pdf_text(src / "ice.pdf")
    require(
        len(spec) == 34 and "N+M" in spec[5] and "512x212GPAM4" in spec[13].replace("\u200b", ""),
        "wrong specification",
    )
    schematic = ref.schematic(ref.pdf_text(src / "icesmb.pdf"))
    folder.mkdir()
    tables = extract(src, repo, folder)
    facts, placed, names = review_routes(tables, schematic, folder)
    facts.update(
        board="IceCube SMB",
        sources=inputs,
        reader=REVISION,
        mechanical=mechanical(src, tables, placed, folder),
        bom=compare_boms(src, names, schematic, folder),
        linked_snapshot=ref.FROZEN,
        release="BLOCKED",
    )
    save(folder / "reference.json", facts)
    return facts


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("sources", "reader", "output"):
        p.add_argument(key, type=lambda s: Path(s).resolve())
    args = p.parse_args()
    report = run(args.sources, args.reader, args.output)
    print(report["board"], report["TSC"]["compared_nets"], report["release"])
