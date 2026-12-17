"""Create a self-contained private engineering-review folder from verified study results."""

import argparse
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from . import ledger, pack, reference as ref
from .compare import save
from .geometry import require

DRAWINGS = [
    ("高速通道", "U1 至 J17–J32，4,096 个定向端点", "17", "schematic2/S44.pdf", "TSC"),
    ("引脚连接表", "34,292 个端子，采用被动引脚", "43", "map1/PinMap.pdf", "PinMap"),
    ("参考时钟", "R6 · PLL0 的 16 对时钟支路", "1", "clk3/PLL.pdf", "PLL"),
    ("核心供电", "R12 · 32 条功率支路，含选装标记", "5", "amps2/Core.pdf", "Core"),
]
BOARD = "r12/S44-R12.lht"
CATALOG = "catalog12/SMB-R12.sqlite"
FRONT = "viewer/R12-h.html"
GUIDE = "viewer/IceCube-S44.pdf"
IMAGE = "frames14/R12.png"
SOLIDS = ["viewer/S44-body-2.html", "body1/S44-R8-Through-Study.step", "glb1/S44-R8-Through-Study.glb"]
ZIP = "IceCube-S44-review.zip"


def project(name):
    return f"viewer/S44-{name}-KiCad.zip"


def files():
    evidence = ref.HERE / "evidence"
    rows = ledger.read(evidence / "kit.json")
    allowed = {BOARD, CATALOG, FRONT, GUIDE, IMAGE, *SOLIDS}
    for _, _, _, pdf, name in DRAWINGS:
        allowed.update([pdf, project(name)])
    require(set(rows) == allowed, "wrong private packet scope")
    viewer = ledger.read(evidence / "deliverables.json")
    require(
        viewer["model"] == rows[BOARD] == ledger.read(evidence / "model12.json")["source"]
        and rows[CATALOG] == ledger.read(evidence / "catalog12.json")["sha256"]
        and all(rows[k] == viewer["items"][k] for k in (FRONT, GUIDE, IMAGE))
        and rows[SOLIDS[0]] == ledger.read(evidence / "solidview.json")["file"]
        and rows[SOLIDS[1]] == ledger.read(evidence / "body.json")["file"]
        and rows[SOLIDS[2]] == ledger.read(evidence / "solid.json")["sha256"],
        "wrong revision",
    )
    return rows


def start(records):
    rows = "".join(
        f"<li><div><h3>{title}</h3><p>{note}</p></div>"
        f'<div class="actions"><a href="{pdf}">PDF · {pages} 页</a>'
        f'<a href="{project(tag)}" download>KiCad 工程</a></div></li>'
        for title, note, pages, pdf, tag in DRAWINGS
    )
    css = (ref.HERE / "desk.css").read_text(encoding="utf-8")
    return f"""<!doctype html>
<html lang="zh-CN"><head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src 'self' file:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>IceCube · 交换主板审图资料</title><style>{css}</style></head><body>
<header><strong><i aria-hidden="true"></i> IceCube <span>/</span> SMB</strong><b>工程练习 · 禁止投产</b></header>
<main>
<section class="cover">
<div>
<div class="code">S44 &nbsp; / &nbsp; REV 12</div>
<h1>交换主板审图</h1>
<p>从交换芯片追到线缆接口。可按网络、孔位与报告编号定位，比较原始线路和重绘路径。</p>
<div class="lead"><a href="{FRONT}">打开分层版图 <span>↗</span></a><a href="{GUIDE}">审图册 · 38 页</a></div>
<dl><div><dt>铜层</dt><dd>44</dd></div><div><dt>高速差分对</dt><dd>1,024</dd></div><div><dt>整板孔投影报告</dt><dd>621</dd></div></dl>
</div>
<a class="plot" href="{FRONT}" aria-label="在审图页查看全部高速通道"><img src="{IMAGE}" width="1820" height="1330" alt="R12 交换主板的高速线路与端口位置"></a>
</section>
<div class="details">
<section><h2>原理图 <small>KiCad 9</small></h2><ul>{rows}</ul>
<p class="note">分图用于核对连接，未覆盖全部电路功能。编辑前请将相应的工程 ZIP 单独解压。</p></section>
<div><section><h2>可编辑版图 <small>R12</small></h2>
<p>需要能保留 44 个铜层的 pcb-rnd 扩展构建。打开副本后先核对层数。普通版本可能截断层组。</p>
<div class="actions"><a href="{BOARD}" download>版图 · LHT</a><a href="{CATALOG}" download>对象索引 · SQLite</a></div>
</section>
<section><h2>三维板体 <small>R8</small></h2>
<p>板厚取名义值 5.62 mm。模型只保留贯通孔和槽，不包含局部深度孔、镀层或电子元件。</p>
<div class="actions"><a href="{SOLIDS[0]}">三维审图</a><a href="{SOLIDS[1]}" download>STEP</a><a href="{SOLIDS[2]}" download>GLB</a></div></section>
</div></div>
<aside><h2>建议先查三处</h2>
<ol><li><code>TSC07_RD4</code>比较线对中途和终点的累计长度差。</li>
<li><code>DRC-1</code>核对两孔的实际层跨度，分开判断平面投影与钻深。</li>
<li><code>CORE-16A</code>沿控制器、功率级和电感检查支路。</li></ol>
<p>仍须核实物料版本、钻深、叠层、SI/PI、板厂工艺和首板功能。没有工程师放行记录。</p></aside>
</main>
<footer><span>R12 &nbsp;·&nbsp; SHA-256 &nbsp; {records[BOARD][:16]}…</span><a href="SHA256SUMS">查看完整校验值</a></footer>
</body></html>
"""


def assemble(src, dest, items, html):
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(dest)
    src = src.resolve(strict=True)
    with TemporaryDirectory(dir=dest.parent) as temp:
        root = Path(temp) / "review"
        root.mkdir(mode=0o700)
        for key, sha in items.items():
            pack.safe(key)
            path = src / key
            require(
                path.resolve() == path and path.is_file() and ref.digest(path) == sha,
                "unexpected review input " + key,
            )
            target = root / key
            target.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(path, target)
        (root / "Start.html").write_bytes(html.encode("utf-8"))
        plan = dict(items, **{"Start.html": ref.digest(root / "Start.html")})
        sums = root / "SHA256SUMS"
        sums.write_bytes("".join(f"{sha}  {k}\n" for k, sha in sorted(plan.items())).encode("utf-8"))
        plan["SHA256SUMS"] = ref.digest(sums)
        report = pack.build(root, plan, root / ZIP)
        save(root / "review.json", report)
        root.rename(dest)
        return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source", type=Path)
    ap.add_argument("new_folder", type=Path)
    a = ap.parse_args()
    record = files()
    print(assemble(a.source, a.new_folder, record, start(record))["sha256"])
