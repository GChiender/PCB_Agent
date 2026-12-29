"""Export the verified winpilot result on Linux and independently inspect the STEP files."""

from pathlib import Path
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "tools/kicad-cli"
PCB = "winpilot.kicad_pcb"
EXPORTS = {"winpilot-assembly.step": [], "winpilot-board.step": ["--board-only"]}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def measure(lib):
    sys.path.insert(0, lib)
    import FreeCAD
    import Part

    def box(solid):
        b = solid.optimalBoundingBox(False, False)
        return dict(
            xyz_mm=[round(x, 6) for x in (b.XLength, b.YLength, b.ZLength)],
            min_mm=[round(x, 6) for x in (b.XMin, b.YMin, b.ZMin)],
            max_mm=[round(x, 6) for x in (b.XMax, b.YMax, b.ZMax)],
        )

    def holes(solid):
        found = []
        for face in solid.Faces:
            cylinder = face.Surface
            if isinstance(cylinder, Part.Cylinder) and abs(cylinder.Axis.z) == 1:
                u0, u1, v0, v1 = face.ParameterRange
                if round(u1 - u0, 6) == 6.283185 and round(v1 - v0, 6) == box(solid)["xyz_mm"][2]:
                    found.append(
                        [round(n, 6) for n in (cylinder.Center.x, cylinder.Center.y, cylinder.Radius * 2)]
                    )
        return sorted(found)

    assembly = Part.read("winpilot-assembly.step")
    board = Part.read("winpilot-board.step")
    require(
        all(s.isValid() and all(p.isValid() and p.Volume > 0 for p in s.Solids) for s in (board, assembly)),
        "无效 STEP 几何",
    )
    require(len(board.Solids) == 1 and len(assembly.Solids) == 7, "装配实体数量不符")
    # Identify solids from independent physical points within their bounds, not STEP index order.
    anchors = {
        "J1": (9, -12),
        "SW1": (7, -22),
        "R1": (19, -10),
        "D1": (36, -10),
        "R2": (19, -22),
        "D2": (36, -22),
    }
    parts = {}
    for solid in assembly.Solids:
        bounds = box(solid)
        if bounds == box(board):
            parts["PCB"] = solid
            continue
        candidates = [
            key
            for key, (x, y) in anchors.items()
            if bounds["min_mm"][0] <= x <= bounds["max_mm"][0]
            and bounds["min_mm"][1] <= y <= bounds["max_mm"][1]
        ]
        require(len(candidates) == 1, "无法按坐标识别器件")
        parts[candidates[0]] = solid
    require(set(parts) == set(anchors) | {"PCB"}, "缺少装配部件")
    require(box(board)["xyz_mm"][:2] == [50, 32], "板框不符")
    through = holes(board)
    mounting = [h for h in through if h[2] == 3.2]
    require(
        through == holes(parts["PCB"]) and len(through) == 14 and mounting == [[5, -5, 3.2], [45, -27, 3.2]],
        "STEP 孔位检查不符",
    )
    overlaps = []
    comparisons = 0
    for i, (ref, p) in enumerate(parts.items()):
        for other, q in list(parts.items())[i + 1 :]:
            comparisons += 1
            intersection = p.common(q)
            if intersection.Volume > 0:
                overlaps.append(
                    dict(
                        pair=[ref, other],
                        volume_mm3=round(intersection.Volume, 9),
                        fragments=[box(x) for x in intersection.Solids],
                    )
                )
    return dict(
        freecad=".".join(FreeCAD.Version()[:3]),
        occt=Part.OCC_VERSION,
        board=dict(
            **box(board), valid=True, solids=1, through_holes_xy_d_mm=through, mounting_xy_d_mm=mounting
        ),
        assembly=dict(
            **box(assembly),
            valid=True,
            solids=7,
            missing_refs=[],
            bodies={r: box(s) for r, s in parts.items()},
        ),
        pairs_checked=comparisons,
        overlaps=overlaps,
    )


def export(run):
    receipt = json.loads((run / "windows-receipt.json").read_text())
    review = json.loads((run / "reports/review.json").read_text())
    out = run / "model"
    require(not out.exists(), "模型目录已存在，请保留原版并在新目录复核")
    inputs = {name: run / "result" / name for name in [PCB, "winpilot.kicad_pro"]}
    expected = {name: receipt["outputs"][name] for name in inputs}
    require(
        review["passed"] and all(review["source"][name]["sha256"] == expected[name] for name in inputs),
        "未通过原始回执复核",
    )
    with tempfile.TemporaryDirectory(prefix="pcb-step-read-") as tmp:
        tmp = Path(tmp)
        for name, path in inputs.items():
            (tmp / name).write_bytes(path.read_bytes())
            require(sha(tmp / name) == expected[name], "工程摘要变化")
        text = (tmp / PCB).read_text()
        models = [Path(s).stem for s in re.findall(r'\(model "([^"]+)"', text)]
        nominal = float(re.search(r"\(general \(thickness ([\d.]+)\)", text)[1])
        version = subprocess.check_output([CLI, "version"], cwd=tmp, text=True).strip()
        log = []
        for name, options in EXPORTS.items():
            args = ["pcb", "export", "step", "--user-origin", "80x60mm", *options, "-o", name, PCB]
            completed = subprocess.run(
                [CLI, *args], cwd=tmp, capture_output=True, check=True, text=True, timeout=90
            )
            log.extend(["kicad-cli " + " ".join(args), completed.stdout, completed.stderr])
        step = (tmp / "winpilot-assembly.step").read_text()
        products = re.findall(r"= PRODUCT\('([^']+)'", step)
        require(
            len(models) == 6
            and all(m in products for m in models)
            and "winpilot_PCB" in products
            and step.count("NEXT_ASSEMBLY_USAGE_OCCURRENCE(") == 7,
            "装配中未找到全部预期产品",
        )
        prefix = Path(os.getenv("PCB_FREECAD_USR", Path.home() / ".local/opt/FreeCAD/FreeCAD-1.1.4/usr"))
        cmd = [prefix / "bin/python", "-IB", Path(__file__).resolve(), "--measure", prefix / "lib"]
        verified = json.loads(subprocess.check_output(cmd, cwd=tmp, timeout=90, text=True))
        require(all(sha(path) == expected[name] for name, path in inputs.items()), "源文件已变化")
        report = dict(
            job=run.name,
            linux_export=True,
            source_sha256=expected,
            source_unchanged=True,
            nominal_mm=nominal,
            kicad=version,
            coordinate_frame="板框左上角为 XY 原点，X 向右，Y 向上，Z 从板体底面起。尺寸单位为 mm。",
            step_products=products,
            assembly_instances=7,
            files={name: dict(sha256=sha(tmp / name), bytes=(tmp / name).stat().st_size) for name in EXPORTS},
            **verified,
            geometry_readback=True,
            mechanical_clearance="review" if verified["overlaps"] else "not_certified",
            scope="STEP 为实体交换模型，无原生特征树。未导出铜、阻焊、丝印和紧固件。未验证 Windows 软件导入、实物配合及制造公差。",
        )
        out.mkdir()
        for name in EXPORTS:
            (out / name).write_bytes((tmp / name).read_bytes())
            require(sha(out / name) == report["files"][name]["sha256"], "写入后摘要不符")
        (out / "export.log").write_text("\n".join(log))
        (out / "check.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        return report


if __name__ == "__main__":
    if sys.argv[1] == "--measure":
        print(json.dumps(measure(sys.argv[2])))
    else:
        print(json.dumps(export(Path(sys.argv[1]).resolve()), ensure_ascii=False, indent=2))
