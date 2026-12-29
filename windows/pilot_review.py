"""Linux verification of the winpilot trial, isolated from the Windows generator."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "tools/kicad-cli"
NAME = "winpilot"
PCB, SCH = NAME + ".kicad_pcb", NAME + ".kicad_sch"
PINS = {
    "J1": ("VCC", "GND"),
    "R1": ("VCC", "A1"),
    "D1": ("GND", "A1"),
    "SW1": ("VCC", "SW_OUT"),
    "R2": ("SW_OUT", "A2"),
    "D2": ("GND", "A2"),
}
VALUES = {"J1": "5V", "R1": "680", "D1": "RED", "SW1": "NO", "R2": "680", "D2": "RED"}
EXPECTED = sorted((ref, str(i), net) for ref, nets in PINS.items() for i, net in enumerate(nets, 1))


def check_netlist(raw):
    doc = ET.fromstring(raw)
    nodes = sorted(
        (n.attrib["ref"], n.attrib["pin"], net.attrib["name"])
        for net in doc.findall("./nets/net")
        for n in net.findall("node")
    )
    parts = [(c.attrib["ref"], c.findtext("value")) for c in doc.findall("./components/comp")]
    return dict(
        pins_checked=len(nodes),
        pins_match=nodes == EXPECTED,
        values_match=sorted(parts) == sorted(VALUES.items()),
    )


def geometry_ok(g):
    return (
        g["layers"] == ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"]
        and g["outline_mm"] == [50, 32]
        and g["holes_mm"] == [[85, 65, 3.2], [125, 87, 3.2]]
        and g["planes"] == {"In1.Cu": "GND", "In2.Cu": "VCC"}
        and g["filled"] == ["In1.Cu", "In2.Cu"]
        and g["pins_match"]
        and g["tracks"] > 0
    )


def inspect_and_refill():
    """Run only under the KiCad distribution's corresponding system Python."""
    import pcbnew as k

    b = k.LoadBoard(PCB)
    edges = [d for d in b.GetDrawings() if d.GetLayer() == k.Edge_Cuts]
    if len(edges) != 1 or edges[0].GetShape() != k.SHAPE_T_RECT:
        raise ValueError("预期一个矩形板框")
    start, end = edges[0].GetStart(), edges[0].GetEnd()
    outline = [k.ToMM(end.x - start.x), k.ToMM(end.y - start.y)]
    holes, pins = [], []
    for f in b.GetFootprints():
        for pad in f.Pads():
            if pad.GetAttribute() == k.PAD_ATTRIB_NPTH:
                if pad.GetDrillShape() != k.PAD_DRILL_SHAPE_CIRCLE or pad.GetNetCode() != 0:
                    raise ValueError("安装孔要求圆形非金属孔且无网络")
                pt = pad.GetPosition()
                holes.append([k.ToMM(pt.x), k.ToMM(pt.y), k.ToMM(pad.GetDrillSizeX())])
            else:
                pins.append((f.GetReference(), pad.GetNumber(), pad.GetNetname()))
    zones = list(b.Zones())
    planes = {b.GetLayerName(z.GetLayer()): z.GetNetname() for z in zones}
    if len(planes) != len(zones) or any(len(z.GetLayerSet().CuStack()) != 1 for z in zones):
        raise ValueError("每层只应有一个独立平面")

    def filled():
        return sorted(
            b.GetLayerName(z.GetLayer())
            for z in zones
            if z.HasFilledPolysForLayer(z.GetLayer()) and z.CalculateFilledArea() > 0
        )

    result = dict(
        layers=[b.GetLayerName(layer) for layer in b.GetEnabledLayers().CuStack()],
        outline_mm=outline,
        holes_mm=sorted(holes),
        planes=planes,
        filled=filled(),
        pins_match=sorted(pins) == EXPECTED,
        tracks=len(b.GetTracks()),
    )
    # Ignore the remote copper cache. On this diagnostic copy also remove redundant
    # supply traces, so unconnected pads cannot be masked by an external bypass.
    supply = [t for t in b.GetTracks() if t.GetNetname() in ("GND", "VCC")]
    for t in supply:
        b.Remove(t)
    result["supply_tracks_removed_in_copy"] = len(supply)
    b.BuildConnectivity()
    if not k.ZONE_FILLER(b).Fill(b.Zones()):
        raise ValueError("原生覆铜失败")
    result["refilled"] = filled()
    if not k.SaveBoard(PCB, b, True):
        raise ValueError("无法写入覆铜复核副本")
    Path("geometry.json").write_text(json.dumps(result, indent=2) + "\n")


def snapshot(src, work):
    from windows.handoff import read, project_files, index, parse, require

    require(src.is_dir() and not src.is_symlink(), "工程目录无效")
    files = {key: read(src / key) for key in sorted(project_files(NAME))}
    require(sum(map(len, files.values())) <= 8 * 1024 * 1024, "工程超出样例容量")
    pro = parse(files[NAME + ".kicad_pro"])
    require(
        pro["board"]["design_settings"]
        == {"rules": {"min_clearance": 0.2, "min_track_width": 0.2, "min_copper_edge_clearance": 0.5}},
        "规则与任务不符",
    )
    require(
        set(pro) == {"meta", "board", "net_settings", "sheets"}
        and set(pro["board"]) == {"design_settings"}
        and pro["net_settings"] == {"classes": [{"name": "Default", "clearance": 0.2, "track_width": 0.3}]},
        "不支持额外项目配置",
    )
    require(not re.search(rb"\(\s*sheet\s", files[SCH]), "仅接受单页原理图")

    # Only the stock libraries used by this fixed task can be loaded. Match the
    # complete table (including options), with Windows line endings normalized.
    def table(kind, entries):
        libs = "".join(
            f' (lib (name "{name}")(type "KiCad")(uri "{uri}")(options "")(descr ""))\n'
            for name, uri in entries
        )
        return f"({kind}_lib_table (version 7)\n{libs})\n"

    names = ["Button_Switch_THT", "Connector_PinHeader_2.54mm", "LED_THT", "Resistor_THT", "MountingHole"]
    fp = table("fp", [(name, "${KICAD9_FOOTPRINT_DIR}/" + name + ".pretty") for name in names])
    sym = table("sym", [("BoardAgent", "${KIPRJMOD}/BoardAgent.kicad_sym")])
    # The symbol table closes both forms on a single line.
    for kind, expected in [("fp", fp), ("sym", sym.replace(")\n)", "))"))]:
        require(files[kind + "-lib-table"].decode().replace("\r\n", "\n") == expected, "库表与试绘任务不符")
    models = re.findall(rb"\(\s*model\s+([^\s()]+)", files[PCB])
    require(
        len(models) == 6
        and all(
            re.fullmatch(rb'"\$\{KICAD9_3DMODEL_DIR\}/[\w.]+\.3dshapes/[\w.]+\.step"', model)
            for model in models
        ),
        "意外的三维模型引用",
    )
    for key, data in files.items():
        (work / key).write_bytes(data)
    return index(files)


def review(board_dir: Path, report_dir: Path) -> dict:
    report = Path(report_dir).absolute()
    report.mkdir(parents=True, exist_ok=False)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    with tempfile.TemporaryDirectory(prefix="pcb-review-") as tmp:
        work = Path(tmp)
        inventory = snapshot(Path(board_dir), work)

        def run(*args, env=None):
            with (report / "kicad.log").open("a") as f:
                print(*args, file=f, flush=True)
                p = subprocess.run(
                    args, cwd=work, env=env, capture_output=True, timeout=120, text=True, errors="replace"
                )
                print(p.stdout, p.stderr, "exit", p.returncode, file=f)
            if p.returncode:
                raise RuntimeError(f"KiCad 检查未完成 {args[1:3]}，详见 kicad.log")
            return p.stdout.strip()

        version = run(CLI, "version")

        def drc(filename):
            run(
                CLI,
                "pcb",
                "drc",
                "--format",
                "json",
                "--all-track-errors",
                "--severity-all",
                "--schematic-parity",
                "-o",
                report / filename,
                PCB,
            )
            return json.loads((report / filename).read_text())

        run(CLI, "sch", "erc", "--format", "json", "--severity-all", "-o", report / "erc.json", SCH)
        erc = json.loads((report / "erc.json").read_text())
        original = drc("drc.json")
        run(CLI, "sch", "export", "netlist", "--format", "kicadxml", "-o", report / "netlist.xml", SCH)
        pins = check_netlist((report / "netlist.xml").read_bytes())
        # Export every view before modifying the disposable copy.
        run(CLI, "sch", "export", "svg", "-o", ".", SCH)
        (report / "schematic.svg").write_bytes((work / (NAME + ".svg")).read_bytes())
        run(CLI, "sch", "export", "pdf", "-o", report / "schematic.pdf", SCH)
        run(
            CLI,
            "pcb",
            "export",
            "pdf",
            "--mode-multipage",
            "--layers",
            "F.Cu,In1.Cu,In2.Cu,B.Cu,F.Silkscreen",
            "--common-layers",
            "Edge.Cuts",
            "-o",
            ".",
            PCB,
        )
        (report / "layers.pdf").write_bytes((work / (NAME + ".pdf")).read_bytes())
        for name, layers in [("board", "F.Cu,B.Cu,F.Silkscreen"), ("gnd", "In1.Cu"), ("vcc", "In2.Cu")]:
            run(
                CLI,
                "pcb",
                "export",
                "svg",
                "--mode-single",
                "--page-size-mode",
                "2",
                "--exclude-drawing-sheet",
                "--layers",
                layers + ",Edge.Cuts",
                "-o",
                report / (name + ".svg"),
                PCB,
            )
        run(
            CLI,
            "pcb",
            "render",
            "--width",
            "1280",
            "--height",
            "880",
            "--quality",
            "high",
            "--rotate",
            "325,0,15",
            "--zoom",
            "0.9",
            "-o",
            report / "preview.png",
            PCB,
        )
        prefix = Path(os.getenv("PCB_AGENT_KICAD_ROOT", Path.home() / ".local/opt/pcb-agent-kicad")) / "usr"
        env = dict(
            os.environ,
            LD_LIBRARY_PATH=str(prefix / "lib/x86_64-linux-gnu"),
            PYTHONPATH=str(prefix / "lib/python3/dist-packages"),
            PYTHONNOUSERSITE="1",
        )
        run("/usr/bin/python3", "-B", str(Path(__file__).resolve()), "--inspect-copy", env=env)
        geometry = json.loads((work / "geometry.json").read_text())
        refilled = drc("drc-refilled.json")
        erc_items = [v for s in erc["sheets"] for v in s["violations"]]

        def issues(d):
            return d["violations"] + d["schematic_parity"] + d["unconnected_items"]

        defects = erc_items + issues(original)
        ok = (
            geometry_ok(geometry)
            and geometry["refilled"] == geometry["filled"]
            and pins["pins_match"]
            and pins["values_match"]
            and not defects
            and not issues(refilled)
        )
        data = dict(
            passed=ok,
            source=inventory,
            kicad=version,
            geometry=geometry,
            **pins,
            erc=len(erc_items),
            drc=len(original["violations"]),
            parity=len(original["schematic_parity"]),
            unconnected=len(original["unconnected_items"]),
            refill_issues=len(issues(refilled)),
            errors=sum(d["severity"] == "error" for d in defects),
            warnings=sum(d["severity"] == "warning" for d in defects),
        )
        (report / "review.json").write_text(json.dumps(data, indent=2) + "\n")
        return data


if __name__ == "__main__" and sys.argv[1:] == ["--inspect-copy"]:
    inspect_and_refill()
