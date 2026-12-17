"""Build a private, printable field book from verified local study drawings."""

import argparse
import html
from pathlib import Path
import struct
from . import ledger, reference as ref
from .geometry import require

BASE = ref.HERE / "evidence"
MODEL = ledger.read(BASE / "model12.json")
SOURCE = ledger.read(BASE / "reference.json")
LAYER = {r["id"]: r for r in MODEL["layers"]}


def fmt(value):
    return f"{value:,}"


def sheets():
    return [list(range(i, i + 4)) for i in range(1, 45, 4)]


def assets(folder):
    manifest = folder / "frames.json"
    require(manifest.is_file(), "missing picture inventory")
    data = ledger.read(manifest)
    names = {f"L{z:02}" for z in range(1, 45)} | {
        "R2",
        "R6",
        "gap",
        "return",
        "edge",
        "mask",
        "pci",
        "pair",
        "R12",
        "e99Off",
        "e99On",
        "viaStandard",
        "viaLayer",
        "terminal",
        "clock",
        "compare7",
        "compare8",
        "mdc9",
        "mdc10",
        "fragment",
        "feed1",
        "feed2",
        "bdFront",
        "bdRear",
        "bdKeep",
        "bdNearest",
    }
    require(
        data["boards"]
        == dict(
            R2=ledger.read(BASE / "native.json")["board_sha256"],
            R6=ledger.read(BASE / "model6.json")["source"],
            R12=MODEL["source"],
        )
        and set(data["pictures"]) == names,
        "wrong drawings",
    )
    for tag, r in data["pictures"].items():
        f = folder / (tag + ".png")
        require(
            ref.digest(f) == r["sha"] and (not tag.startswith("L") or int(tag[1:]) == r["layer"]),
            "swapped or changed frame",
        )
        with f.open("rb") as src:
            header = src.read(24)
        require(
            header.startswith(b"\x89PNG\r\n\x1a\n")
            and struct.unpack(">II", header[16:24]) == (r["width"], r["height"])
            and r["width"] > 1600
            and r["height"] > 1000,
            "wrong capture size",
        )
    require(
        ref.digest(folder / "body.png") == ledger.read(BASE / "solidview.json")["shots"]["start"],
        "wrong mechanical view",
    )
    return data


def fig(tag, caption):
    return f'<figure><img alt="{tag}" src="{tag}.png"><figcaption>{caption}</figcaption></figure>'


def table(head, rows):
    return (
        "<table><thead><tr>"
        + "".join(f"<th>{x}</th>" for x in head)
        + "</tr></thead><tbody>"
        + "".join("<tr>" + "".join(f"<td>{s}</td>" for s in row) + "</tr>" for row in rows)
        + "</tbody></table>"
    )


def cover():
    return (
        """<section class="cover"><div class="eyebrow">PCB AGENT　/　ICECUBE　 ·　SMB　　12</div>
      <h1>44 层交换主板<br>布线复核手册</h1>
      <p>从隔离题面到几何核对　·　Meta IceCube　/　TH6C</p>"""
        + fig("R12", "R12　　顶视投影　　　绿色为发送，蓝色为接收。完整坐标见离线审图页。")
        + """<div class="triplet"><div><b>44</b>有效铜层</div><div><b>1,024</b>高速差分对</div>
      <div><b>5,182</b>逐网连通的具名网</div></div>
      <div class="stamp">HOLD　　工程练习　 ·　 未签核　 ·　 禁止投产</div></section>"""
    )


def stack():
    def half(seq):
        return table(
            ["层号", "原始层名", "TSC 线数"],
            [
                (
                    f"L{z:02}",
                    SOURCE["layers"][z - 1]["layer"],
                    SOURCE["layers"][z - 1]["tsc_nets"] or "—",
                )
                for z in seq
            ],
        )

    return (
        """<p>孔表和讲义均支持 26 ＋ 18 的分段解释。每条高速线在一个内层完成主干，端部使用 L1–26 的信号孔。粗分层次可追溯，逐层压后介厚、材料参数和生产公差仍待确认。</p>
      <div class="duo strata">"""
        + half(range(1, 23))
        + half(range(23, 45))
        + """</div>
      <h3>如何读这张表</h3><p>发送分布在 L5、L7、L9、L11，接收分布在 L16、L18、L20、L22。
      每个信号层要对照上下两张参考面。表中的空项仅代表没有 TSC 主干，仍有电源、控制、引出或其他导体。</p>
      <aside>从 L26 到 L27 是两组加工跨度的分界。切勿把相邻两层的层号直接换算成背钻深度。</aside>"""
    )


def line_count(item):
    return sum(
        item.get(k, 0)
        for k in (
            "retained_lines",
            "guided_lines",
            "pcie_edits",
            "reinforcement_lines",
            "width_edits",
            "balance_edits",
            "feed_lines",
        )
    )


def atlas(group):
    boxes = []
    for i in group:
        item = LAYER[i]
        label = SOURCE["layers"][i - 1]["layer"]
        detail = f"铜区 {fmt(item['regions'])}　 开窗 {fmt(item['windows'])}"
        count = f"全部线段 {fmt(line_count(item))}　 重画主干 {fmt(item['guided_lines'])}"
        boxes.append(
            f"<article><h3><b>L{i:02}</b>　{label}</h3>"
            + fig(f"L{i:02}", detail + "<br>" + count)
            + "</article>"
        )
    return (
        """<p>顶视方向，44 个铜层使用同一坐标系。层名沿用参考版图。每幅图的孔只显示在所跨层上，边界与固定位置用于对齐。铜层共 836,054 段，另有 294 段板框和槽边轮廓。</p><div class="duo images">"""
        + "".join(boxes)
        + """</div><aside>图集用于定位。按层查看及量测请用原生练习文件。图上像素、颜色与显示比例不能作为制造尺寸或网络赋值。</aside>"""
    )


def two(a, b):
    return '<div class="duo">' + fig(*a) + fig(*b) + "</div>"


def trials():
    controls = ledger.read(BASE / "trials/controls.json")
    return (
        """<p>独立作答会话只拿到尺寸、层数、端口和功能需求。出题人已接触参考图，整项按已知参考的训练归档。缺真实球位时，先保留逻辑接口，不编造焊盘。</p>"""
        + two(("R2", "R2　逻辑边界与练习线对"), ("R6", "R6　对照后的实际器件与布线"))
        + """<h3>五组对照分离线距与过孔影响</h3>"""
        + table(
            ["试次", "中心距 / mm", "避空直径 / mm", "规则", "报告条数"],
            [
                (
                    label,
                    str(x["center_pitch_mm"]),
                    str(x["antipad_mm"]),
                    "默认" if x["case"] == "stock" else "练习",
                    fmt(x["total"]),
                )
                for label, x in zip(
                    ["原答卷", "只改避空", "只改线距", "同时修改", "原稿换规则"], controls, strict=True
                )
            ],
        )
        + """<p>在 0.15 mm 练习净距下，改避空没有减少报告条数。调整两根线的中心距才消除该组问题。默认规则另计线宽和环宽，不能拿两套规则下的报告数直接评优。</p>
        <h3>如何复测</h3><p>从仓库根运行 <code>python3 -m ice44.replay</code>。该入口核对初稿摘要、重新生成公开 R2、核对 4,096 个端点并重读对照日志。R1 到 R2 没有解封参考板原图。</p>
        <aside>R2 的高速走线分布在 16 个层。原板只占用 8 个高速层。题面的端口数足以推出线对数量，不能推出真实扇出、布线层或功能脚顺序。</aside>"""
    )


def lane():
    return (
        """<p>从网络 <code>TSC00_TD0P</code> 出发，在图纸中分别核对交换芯片端与线缆端，再用接触图独立走一遍。下图把重算主干叠在原有扇出上。</p>"""
        + fig("pair", "L5　·　高亮线对 TSC00_TD0。投影方向沿原 BRD，数据来自 R6。")
        + table(
            ["端点或对象", "核验动作", "对照结果"],
            [
                ("U1.EG113", "核对原理图功能脚", "TSC0_TD1P，与网名的索引不同"),
                ("V468118 → W1834127", "从焊盘进入信号孔", "L1 转至 L5，孔跨 L1–26"),
                ("W1834127 → V802806", "确认同网铜线接触", "保持在 L5，另一端回到 L1"),
                ("J17.A2", "核对线缆接口端子", "两端属于同一个具名网络"),
            ],
        )
        + """<aside>全板共有 512 对出现极性置换，922 对通道索引变化，768 对 TSC 编号变化。这三类会重叠。映射能否由芯片配置支持，需拿到固件与厂商约束后再判断。</aside>"""
    )


def repairs():
    return (
        """<p>只查重叠会漏掉过近的导线。R5 的 TSC05_TD1N 避开了过孔，却擦过 ME99.3 的接地焊盘。补入 158 个镀孔和镀槽端子的保守边界后，重算同一对的正、负线。</p>"""
        + two(("gap", "L5　橙色为旧位置，金色为改线位置。"), ("pci", "L11　保留的 PCIe 临界线对。"))
        + table(
            ["复核量", "结果", "口径"],
            [
                ("局部净距", "0.012565 → 0.582702 mm", "线心距扣去半线宽、盘半径"),
                ("同类端子最小间距", "0.102083 mm", "全部 TSC 与 158 个端子"),
                ("重算后的主干", "104.730828 m", "占高速平面线长 59.6056%"),
                ("对内长度差变化", "最大 0.003056 mm", "相对原件，有符号差值"),
                ("未动的差分对", "1,023 对", "按每一段坐标、宽度、顺序比对"),
            ],
        )
        + """<h3>六对原有 PCIe 走线</h3><p>同层异网扫描在 L5、L9、L11 各保留两对临界值。将圆弧弦高上限从 0.0005 mm 逐步降至 0.0000005 mm，五对趋近 0.0762 mm，一对仍约 0.076006 mm。六处均保留核查，不能用近似精度代替工艺公差。</p>
        <aside>线长只含平面路径。没有孔内电长度、材料频散、连接器和线缆模型，不能据此声称满足 212G PAM4。没有更改参考 PCIe 线宽或放宽练习阈值。</aside>"""
    )


def returns():
    return (
        """<p>先把信号线、回流平面和孔盘分开核对。就近地孔中心距为 0.572417–0.610617 mm，仅能定位回流候选，参考面的连续性需要额外检查。</p>"""
        + two(("return", "相邻 SG 面与引出线的投影。"), ("mask", "J1.GH2 内层避空的试算。"))
        + """<h3>为什么要保留退回版本</h3>"""
        + table(
            ["轮次", "发现", "处理"],
            [
                ("R3C", "12 处新增开窗投影、21 处同层问题", "补查原始铜区和相邻参考面"),
                ("R3E", "新增投影消除，同层仍余 21 处", "把铜区加入求解器障碍"),
                ("R3F", "两项增量归零", "继续核对完整孔盘与跨层对象"),
                ("R4", "剩 8 处孔心边界、10 处端子铜环问题", "逐处核查扩孔与避空解释"),
                ("R5 / R6", "保留原有 22 处推定开窗投影", "原有引出段待复核，无新增主干命中"),
            ],
        )
        + """<p>22 处分别落在 TSC46_RD3N、TSC46_RD6N、TSC60_TD3P、TSC60_TD5P、TSC60_TD7P 的邻层。按导线、信号参考层、对应孔位三者计数。同一孔在两侧投影时会记两次。</p>
        <aside>R4 由孔心推断单层避空，R5 局部调整 18 处并只移除 21,675 块新产生的无接触碎片。保留所有具名网络接触，仍需复核 845 个匿名无脚组及原生底片。</aside>"""
    )


def holes():
    rows = [
        ("L1–2", "1,565", "顶面短孔"),
        ("L1–3", "1,427", "顶面短孔"),
        ("L1–26", "27,567", "第一组加工跨度"),
        ("L27–44", "14,354", "第二组加工跨度"),
        ("L42–44", "877", "背面短孔"),
        ("L43–44", "1,395", "背面短孔"),
        ("L1–44", "8,799", "含未去重的端子、固定记录"),
    ]
    return (
        """<p>原板孔图包含七组层对，另有 21 张背钻表。起层、止层和禁止切到的信号层需要分别记录。图面的残桩要求见第 21 页，表内统计不能用于设定钻深。</p>"""
        + table(["层对", "原记录数", "读法"], rows)
        + """<h3>从记录数回到物理孔</h3><p>在 72,319 个孔类记录中排除 16,646 个非钻孔标记，余 55,673 根过孔。加 311 个端子或机械记录，再扣除 J 与 ME 共用的 64 处，得到 55,918 个圆孔和 2 个镀槽。</p>
       <div class="duo">"""
        + fig("edge", "ME103 板边地环。模型按 0.25 mm 退让。")
        + """<div><h3>621 对投影重叠</h3><p>其中 473 对来自 L1–26 和 L27–44。按本次解码，621 对都没有共同铜层。二维投影相交需要保留，须向板厂确认两组钻孔的偏移、压合和残桩公差。</p></div></div>
       <aside>90 处机械中心与 STEP 对齐，最大偏差 0.0001782 mm。STEP 为基板 04，BRD 为基板 05。两套文件版本不同，孔心一致不能保证整机装配通过。</aside>"""
    )


def via_detail():
    from .ringcheck import difference

    report = ledger.read(BASE / "ringcheck.json")
    pre = ledger.read(BASE / "runtime11.json")
    post = ledger.read(BASE / "runtime12.json")
    require(
        report["source"] == post["source"] == MODEL["source"]
        and pre["source"] == MODEL["predecessor"]
        and difference(pre, post) == report["coverage"]
        and report["excluded"] == 36506
        and report["normal"]["contacts"] == 829893,
        "missing runtime verification",
    )
    return (
        """<p>每根过孔都有起止层，孔身跨越某层不保证该层保留完整焊盘。逐层读取 17 个孔族，把孔壁、各层焊盘及平面开窗拆开检查。下图看同一孔在 L5 的变化。</p>"""
        + two(
            ("viaStandard", "R11　原生统一盘径作对照。"),
            ("viaLayer", "R12　按孔族去掉本层的独立铜环。"),
        )
        + table(
            ["检查量", "数量", "核对方法"],
            [
                ("孔跨层实例", "1,361,418", "55,673 根孔逐层展开"),
                ("可见焊盘", "1,267,058", "按孔族和有效层号查原型"),
                ("无盘层实例", "94,360", "涉及 9,436 根孔，其中 9,406 根属 SG"),
                ("少掉的对象接触", "10", "两套模型逐网比对，均为孔与孔"),
                ("地孔直接搭接", "12,288", "4,096 个候选各核对 L2 及信号两侧参考层"),
            ],
        )
        + """<h3>另存后，分层孔盘还在吗</h3><p>把过孔、器件焊盘和机械孔合计，逐层读取全部 90,054 个孔盘对象。R11 有 1,402,504 处铜形，R12 有 1,308,144 处。钻孔跨度保留，逐层和按层组读取的结果在另存前后一致。</p>
        <aside>如果完全忽略无环层孔壁与地铜的 36,506 处接触，余下 829,893 处接触仍使 5,182 个具名网络各自连通。载流能力、局部寄生、孔壁铜厚和加工工艺还需核查。</aside>"""
    )


def logic():
    return (
        """<p>按端子号关联原理图、版图和尚未签核的装配信息。先追一根高速线，再跨电阻和电容追时钟。不同器件两侧分别核对网名，保留元件带来的电气边界。</p>"""
        + two(("terminal", "U1.EG113　交换芯片端的高速引出。"), ("clock", "U25.3　参考时钟输出端。"))
        + table(
            ["KiCad 练习工程", "覆盖范围", "回读结果"],
            [
                ("S44", "17 页，2,048 条高速网", "4,096 引脚，ERC 无报告"),
                ("PinMap", "43 页，8,311 个带网位号", "34,292 引脚，655 条标签告警"),
                ("PLL", "16 对参考时钟，32 个分支", "96 条网，192 引脚，ERC 无报告"),
            ],
        )
        + """<h3>U25.3　→　R582　→　C2551　→　U1.DF100</h3>
        <p>对照参考原理图第 101、104、128 页。每路经过 0 Ω 电阻与 0.01 µF 电容，分成三条铜网。32 路的平面长度范围为 158.416–390.852 mm，最大对内差约 0.02548 mm。该量没有计入器件和封装延迟。</p>
        <p>PinMap 采用无源端子表示。655 条警告逐条对应单端匿名网，不能批量忽略。网络表核对能发现正负脚对调，单靠电气规则检查会漏掉这类错接。</p>
        <aside>这些工程只覆盖连接关系。查输入门限、供电顺序、时钟配置与端接时，应回到厂商资料和实际装配版本。</aside>"""
    )


def bridge():
    return (
        """<p>在 L1 上，U1.E99 的接地焊盘刚好搭住附近的 V1077872。两者缩小后会分离。将每个对象的边界向内收 0.0127 mm，观察端子可达性如何变化。</p>"""
        + two(
            ("e99Off", "R6　虚线为孔心与焊盘中心的连线。"), ("e99On", "R7　橙色标出补线，仍用同一颗孔。")
        )
        + table(
            ["比较项", "R6", "R7"],
            [
                ("接地球与孔盘之间", "靠边缘重合", "增加 0.1524 mm 宽短线"),
                ("局部有效弦宽 / mm", "0.099649", "0.152400"),
                ("新线平面长度 / mm", "—", "0.428788"),
                ("收缩后连通的具名网", "5,181", "5,182"),
            ],
        )
        + """<h3>同样的试验做两次</h3><p>统一孔盘模型和逐层孔盘模型都识别出 SG 网络上的薄弱位置。在短线与球、孔分别建立接触后，再从头计算每个网络。短线至最近异网的铜边距离约 0.567027 mm。</p>
        <aside>此处缩边是刻意放大的几何试验。应将其与原生编辑器的搭接检查分列，收缩距离不能直接当作板厂的蚀刻偏差。</aside>"""
    )


def differential():
    return (
        """<p>六对原有 PCIe 走线在弧形段附近接近练习阈值。锁定端点、过孔、换层、线宽和宽度变化点，微调中间顶点。图中标注的是局部最短距离。</p>"""
        + two(("compare7", "R7　固定几何，定位最窄处。"), ("compare8", "R8　重新寻找两侧轮廓的最近点。"))
        + table(
            ["核查项", "结果", "解释"],
            [
                ("修改范围", "4,732 段", "L5、L9、L11 各两对"),
                ("顶点位移上限", "约 2.54 µm", "以坐标差核对扰动"),
                ("两线直接最小净距", "0.080439541 mm", "以线段中心距扣除两个半宽"),
                ("相邻开窗对应关系", "48 组不变", "12 组局部投影面积增加"),
                ("固定开窗附近顶点的对照", "仍有 3 对不足", "保留失败对照，单独复核回流"),
            ],
        )
        + """<h3>为何同时保留两种测量</h3><p>离散多边形扫描给出 0.080440057 mm。圆头导线的直接计算略小，检查下限时取更保守的一个。两者的差距很小，无法替代生产公差。</p>
        <aside>开窗投影总面积约减少 0.00547 mm²，局部最大增加约 0.0000551 mm²。改变对间距还会改变差分阻抗。没有电磁仿真或眼图证据，不能据此确定新走线更适于量产。</aside>"""
    )


def width():
    rows = []
    lineage = ledger.read(BASE / "lineage7.json")
    report = ledger.read(BASE / "wcheck.json")
    for z, w in (("24", "0.09906"), ("28", "0.0762"), ("42", "0.0889")):
        a = report["widths"][z]
        rows.append(
            (
                "L" + z,
                w,
                fmt(lineage["below_raw"][w]),
                fmt(lineage["below_layers"][z]),
                a["paths"],
                a["min_mm"],
            )
        )
    return (
        """<p>先将编辑器中的 6,046 段细线反查到原始线和圆弧。一条弧可能变成数百个短弦。沿相同网络的连续路径合并之后，才能判断需要调整哪些控制线。</p>"""
        + table(["层", "宽 / mm", "原图元", "线段", "路径", "改后净距 / mm"], rows)
        + """<h3>选择改动范围</h3><p>2,401 个图元涉及 178 个网络、224 条路径。只在上述三层把小于 0.11 mm 的原有线加宽到 0.1143 mm，先保持每条中心线、端点和过孔不变。分别保存原宽与试算宽。</p>
        <h3>按功能检查受影响对象</h3>"""
        + table(
            ["核对对象", "处理方法"],
            [
                ("高速收发线", "核对不在本轮加宽清单中的主干与扇出"),
                ("PCIe 辅助控制线", "把中断、复位、唤醒与收发对分开判断"),
                ("管理总线", "按实际器件端点追踪时钟与数据路径"),
                ("邻层参考面", "按线段与窗口编号逐项比对，不仅看总面积"),
            ],
        )
        + """<h3>R9 的退回理由</h3><p>同层最小净距符合本次练习限制，但 L28 的一条管理时钟线在两侧参考面出现新的开窗投影。保留 R9，下一版只尝试移动该处的四个折点。</p>
        <aside>这里用统一线宽作对照试验。真实线宽应按网络功能、铜厚、工艺能力和阻抗预算确定。即使规则报告减少，也不能确认每条信号的电气性能。</aside>"""
    )


def balance():
    return (
        """<p>在 L28 找到 TH6_IPROC_G_MDC_7，让四个折点沿 X、Y 各减少 0.022606 mm。两端保持原位，斜段一端伸长，另一端等量缩短。下图投影到 L27。</p>"""
        + two(
            ("mdc9", "R9　加宽后在参考面碰到新的开窗。"), ("mdc10", "R10　平移四个折点，退出新增开窗。")
        )
        + table(
            ["核对值", "R9", "R10"],
            [
                ("对第一颗孔盘的净距 / mm", "0.125476", "0.148082"),
                ("对第二颗孔盘的净距 / mm", "0.170942", "0.148336"),
                ("该路径平面长度 / mm", "16.62006322", "16.62006322"),
                ("两侧新增开窗投影", "2", "0"),
            ],
        )
        + """<h3>保持长度也要复核路径</h3><p>原走线包含 10 段，变更其中 5 段。按原项目坐标网格的 89 步移动，复核各段方向。分别在 L27、L29 检查地面开窗以及两个孔盘的间距。</p>
        <aside>R10 消除了新增的两处命中。对原有开窗，L28 受影响路径仍增加约 6.72 mm² 投影。需按参考面的实际几何判断回流路径以及信号的边沿速度。</aside>"""
    )


def fragments():
    return (
        """<p>从 9 条铜区之间的搭接告警追溯到 207 组仅在点上相交的轮廓。按每个铜片的全部接触对象复核，保护任何仍有其他连接的导体。</p>"""
        + fig("fragment", "L27　DOT-1　黄色轮廓标出被移除的孤立铜片，交点可从审图页逐个定位。")
        + table(
            ["复核", "结果"],
            [
                ("无其他接触的铜片", "141 块，合计 12.030370227 mm²"),
                ("记录变化", "去掉 4,725 个顶点，最终保留 7,990 个铜区"),
                ("相邻走线的投影", "被移除的铜片未覆盖相邻路径或 TSC 主干"),
            ],
        )
        + """<aside>按对象关系判定比按面积一刀切更保守。练习模型仍有 845 个无端子组需要溯源。没有自动删除所有小面积导体。</aside>"""
    )


def feeds():
    return (
        """<p>另两条告警位于 L134.2 与 PR611.1。每个焊盘与同网铜区重合 0.6580632 mm²。即便缩边，仍各保留约 0.6174 mm²。用本板两网的局部切片检查编辑器怎样识别连接。</p>"""
        + two(("feed1", "L134.2　XP1R8V_PCIE_MUX"), ("feed2", "PR611.1　XP3R3V_SMB_BST_R"))
        + table(
            ["本板 15 件、18 脚", "搭接报告", "飞线", "读法"],
            [
                ("保留原表达", "2", "0", "先复现原始告警"),
                ("铜区内加连接段", "0", "0", "连接更明确，外轮廓不变"),
                ("切断接触", "0", "2", "用断开对照检验飞线检查"),
                ("切断后用线跨接", "0", "0", "恢复正确连通"),
            ],
        )
        + """<h3>回到整板</h3><p>R11 在各自铜区内增加一段长 1.016 mm、宽 0.381 mm 的同网线。两处都没有增加新铜面积。两段线在接触图中新建七个同网接触。重新测试逐层与统一外径模型。</p>
        <aside>连接段让导体拓扑更明确。电流是否能经过焊盘可靠地进入铜区，仍需结合实际铜厚、热焊盘、热循环与焊接工艺复核。</aside>"""
    )


def solid():
    return (
        """<p>R8 的板框和贯穿孔在后续四版保持不变。以标称厚度 5.62 mm 建立板体，按边界和实际孔型切除贯穿开口。装配版与板文件的固定孔尺寸单独列差。</p>"""
        + fig("body", "370 × 265 mm 板体　·　可在离线三维页旋转、翻面或查看 90 个机械中心。")
        + table(
            ["几何复核", "结果"],
            [
                ("贯穿空腔", "8,733 个圆孔、2 个镀槽与 1 个轮廓槽"),
                ("STEP 回读", "单一实体，体积 540,680.8834763 mm³，与解析计算相符"),
                ("GLB 回读", "678,436 个三角面，封闭网格，欧拉数 −17,470"),
                ("版本差异", "90 个中心对应，直径差的绝对值最大 0.0102 mm"),
            ],
        )
        + """<aside>该板体未建模 47,185 个非贯穿孔、孔壁金属、元件实体和冷板。板厚为标称值。不能将此模型用于装配干涉签核或导出加工指令。</aside>"""
    )


def talk():
    session = ledger.read(BASE / "session.json")
    source = ledger.read(ref.HERE / "sources.json")
    require(
        session["slides_sha256"] == source["talk_sha256"]
        and session["lecture"] == source["video_listing"],
        "wrong session",
    )
    timeline = []
    for entry in session["frames"]:
        sec = entry["second"]
        link = html.escape(f"{session['lecture']}&t={sec}s")
        timeline.append(
            (f'<a href="{link}">{sec // 60:02}:{sec % 60:02}</a>', entry["page"], entry["topic"])
        )
    return (
        """<p>在 OCP 2026 现场，Rongchun Zhou 与 Reza Niazmand 介绍了 IceCube 的系统和互连。下表时间可跳至公开视频。先读屏幕上的图例和单位，再用讲义、原理图和板文件交叉核对。</p>"""
        + table(["录像", "页码", "画面核对"], timeline)
        + """<h3>将系统需求落实到一块板上</h3><p>先在机箱图中分开主板、连接器、线束与前端载卡。对 64 个端口逐个分解发送和接收，每方向 8 对，得到 1,024 个单向差分对。主板端的 J17–J32 是本练习的结束边界。</p>"""
        + table(
            ["待核对的量", "本板如何取证"],
            [
                ("差分对数", "按 2,048 根单线逐对检查 P、N 和两端针脚"),
                ("机内线束", "按差分对的长度求和，单独核实连接器和机械版本"),
                ("板内布线", "按单根导体核平面长度，另计封装、焊盘、过孔和线缆"),
                ("散热与维护", "为冷板、压接和拆装留出空间，位置图不提供真实公差"),
            ],
        )
        + """<aside>录像可用于确认系统分区与设计选择。本次核读四处画面和带时间的字幕，术语冲突时采用讲义与投影原文。演讲没有提供该主板的逐点击绘制过程。</aside>"""
    )


def recess():
    proof = ledger.read(BASE / "backdrill.json")
    from .recess import study

    test = ledger.read(BASE / (study(12, MODEL) + ".json"))
    require(
        test["comparison"] == dict(unchanged=52999, changed=96, outside_band=1734), "changed envelope"
    )
    require(
        proof["source"] == test["source"] == MODEL["predecessor"]
        and test["input_marks"] == proof["marks"]
        and proof["residual_stub_mm"] is None
        and not test["machining_approved"],
        "stale recess study",
    )
    return (
        """<p>21 张表中，标出的起始层、停止层和禁止切到的信号层是三个不同的对象。以 TSC31_TD6P 的 V271716 为例，在第 26 层一侧观察，表中止层为 L6，保护 L5。</p>"""
        + two(
            ("bdKeep", "L5　受保护的信号层保留了该孔的走线。"),
            ("bdNearest", "L12　橙圈为推定外径，黄线标出净距。"),
        )
        + table(
            ["取证", "核查结果"],
            [
                ("起始面分组", "从 L26 方向匹配 4,258 根，L44 方向 54 根，L1 方向 18 根"),
                ("标记交叉验证", "4,330 根，其中 4,096 根为高速 TSC 信号孔"),
                ("推定涉及的层位置", "55,816 处，未发现接入其他同网走线的情况"),
                ("至其他铜的最近距离", "V271716 到 L12 铜区 A2571627_0，约 0.151915 mm"),
            ],
        )
        + """<h3>怎样复算</h3><p>用原始走线端点得到接入层。再查统一孔盘和逐层孔盘的接触图，核实保护层接入且推定经过范围没有接点。按表中外径，计算孔心至周边铜界的距离减半径。排除本孔自己的盘，保留其余同网和异网铜。</p>
        <aside>净距仅报告 0.25 mm 内的最近邻。由统一盘径切到逐层孔盘，1,734 处移出范围，96 处记录变化，最小值不变。尚不能确定实际钻深或残桩。</aside>"""
    )


def extra():
    return (
        """<p>原生编辑器按原孔径观察到 621 对投影交叠。再将表中外径沿各相关孔的整个跨度投影，得到 716 对。下图是保守投影新增的第一例，查 BD-1 可切换正反两侧。</p>"""
        + two(
            ("bdFront", "L26　金圈为 V165581 的扩大外径。"),
            ("bdRear", "L27　蓝圈为 V1350200 的原孔径。"),
        )
        + table(
            ["核对口径", "结果", "含义"],
            [
                ("按原始孔径", "621 对", "473 对分处 L26、L27 分界两侧"),
                ("其中有背钻标记", "73 对", "72 对涉及 TSC，均为异网组合"),
                ("扩大外径新增", "95 对", "均涉及 TSC，其中 78 对在分界两侧"),
                ("扩大后的合计", "716 对", "没有共同铜层，轴向公差仍未确定"),
            ],
        )
        + """<h3>可由表中数据得到什么</h3><p>保持同一个保护层，比较由 L26 与 L44 出发的最大深度条目。八组差值均为 96.9 mil。它们跨越多层。只凭这些差值不能得出 L26 和 L27 之间的压后介质厚度。</p>
        <aside>同一对孔在两层看到的实线与虚线互换。实线表示该层存在的孔，虚线表示另一组投影。应以板厂的钻尖形状、工序、层间对位、超深公差和残桩限制核算风险。</aside>"""
    )


def chart(name, row):
    points = row["profile"]
    peak = row["peak"]
    require(
        peak == max(range(len(points)), key=lambda i: abs(points[i][1]))
        and points[0][0] == 0
        and points[-1][0] > 0
        and all(abs(v) <= 0.9 for x, v in points),
        "invalid path scale",
    )

    # Shared signed vertical and horizontal scales across both examples.
    def pos(x, v):
        return 61 + x * 3.73, 140 - v * 104

    data = " ".join("%.3f,%.3f" % pos(*p) for p in points)
    x, y = pos(*points[peak])
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 330 284" role="img" aria-label="{html.escape(name, quote=True)} 的主干累计长度差" style="display:block;width:100%;font:12px 'DejaVu Sans Mono'">
        <rect width="330" height="284" fill="#eff6f4"/>
        <text x="15" y="24" fill="#112d32" font-weight="bold" font-size="15">{html.escape(name)} · L{row["z"]}</text>
        <text x="315" y="24" fill="#99551d" text-anchor="end">{points[peak][1]:+.3f} mm</text>
        <path d="M61 46 H304 M61 234 H304 M61 46 V234 M183 46 V234 M304 46 V234" stroke="#cbdcd7" fill="none" />
        <path d="M61 140 H304" stroke="#68928a" />
        <g fill="#496461"><text x="13" y="51">+0.90</text>
        <text x="43" y="144">0</text><text x="13" y="238">−0.90</text>
        <text x="57" y="254">0</text><text x="170" y="254">32.5</text><text x="296" y="254">65</text></g>
        <polyline points="{data}" fill="none" stroke="#076c61" stroke-width="2.4" stroke-linejoin="round"/>
        <circle cx="{x:.3f}" cy="{y:.3f}" r="4.7" fill="#b66a25" stroke="white" stroke-width="1.3"/>
        <text x="162" y="275" text-anchor="middle" fill="#076c61">0 – {points[-1][0]:.2f} mm</text></svg>"""


def longitudinal(path):
    from .tandem import read

    pairs = read(path, MODEL["source"])
    study = ledger.read(BASE / "tandem.json")
    names = ["TSC07_RD4", "TSC09_TD4"]
    rows = []
    for name in names:
        item = pairs[name]
        p = item["profile"]
        i = item["peak"]
        rows.append(
            (
                name,
                *(
                    f"{value:+.6f}"
                    for value in (p[0][1], p[i][1], p[-1][1], item["end_mm"], item["before_end_mm"])
                ),
            )
        )
    return (
        f"""<p>从 U1 一端的信号孔出发，分别累计 P、N 两根导线的平面长度，再取差值。即使是接收对，读图顺序也从 U1 开始。对 {fmt(study["count"])} 对主干的 {fmt(study["stations"])} 个对应位置检查后，{study["interior_peaks"]} 对的最大绝对值出现在主干内部。</p>"""
        + '<figure><div class="duo">'
        + "".join(chart(name, pairs[name]) for name in names)
        + "</div>"
        + """<figcaption>同一坐标尺度，单位为 mm。横轴为重画主干上两线的平均行程，纵轴为自孔心累计的 P − N。橙点标出绝对值最大处。左图位于接出处，右图位于主干内部。</figcaption></figure>"""
        + table(["网络对", "主干入口", "最大处", "主干出口", "全路径末端", "原板末端"], rows)
        + """<h3>看清差值来自哪一段</h3>
        <p>TSC07_RD4 进入主干之前已经累积了负差值。把两处接点投影回原板的直线，按圆弧的实际长度累加，得到 −0.696951 和 −0.838213 mm。原板在这里已有相近差值。保留的连接器侧走线抵消了其中一部分。</p>
        <p>以相同曲线参数在两条主干上配点，分段内线性插值。比较全部导体末端，最大绝对值为 0.228965 mm，出现在 TSC36_TD5。与原件相比，末端差值的最大改变量为 0.003056 mm。</p>
        <aside>在审图页搜索这两对线，展开“主干沿线”，拖动滑块检查对应位置。这里未计入垂直过孔、封装、介质差异或耦合效应。不能据此认定时延满足要求。</aside>"""
    )


def fabrication():
    source = ledger.read(BASE / "fabrication.json")
    parts = source["groups"]
    require(
        source["measured_mm"] is None
        and not source["metadata"]["stackup_verified"]
        and not source["machining_approved"]
        and len(source["entries"]) == 21
        and source["marks"] == ledger.read(BASE / "backdrill.json")["marks"]
        and sum(g["marked"] for g in parts.values()) == 4330,
        "different fabrication drawing",
    )
    rows = []
    for entry in ("26", "44", "1"):
        row = parts[entry]
        rows.append(
            (
                "L" + entry,
                row["tables"],
                fmt(row["marked"]),
                fmt(row["tsc"]),
                f"{row['nominal_mil']} ± {row['tolerance_mil']}",
                "–".join(f"{i:.4f}" for i in row["window_mm"]),
            )
        )
    return (
        """<p>自动背钻表的 MFG_STUB 栏为空。改读同一份 BRD 中的加工图注释 5，用起始层、止层和保护层配对，21 组逐一对应。以下均为图面目标，残桩未实测。</p>"""
        + table(["起始面", "组数", "孔数", "其中 TSC", "目标 / mil", "允许区间 / mm"], rows)
        + """<h3>用一根孔厘清公差</h3><p>搜索 V271716，先核对 L26 侧、止于 L6、保护 L5。按 4 ± 2 mil 换算，名义残桩为 0.1016 mm，区间是 0.0508–0.1524 mm。第 17 页的 0.151915 mm 描述平面净距，方向不同。残桩沿板厚测量。</p>
       <p>加工图另有一条未明确指向该孔组的放宽说明，不能套用。没有阻焊开窗的背钻孔要求钻后以树脂填塞。需要板厂回传实际层厚、钻尖与进给基准、切片和残桩分布。</p>
       <h3>按原图注释建立核对单</h3>"""
        + '<div class="fabrication">'
        + table(
            ["条目", "图面要求", "尚缺凭据"],
            [
                ("1a–b", "整板及电测按 2 级，镀层和环宽按 3 级", "电测追溯和切片"),
                (
                    "1e、1h",
                    "线宽及焊盘按 1 mil 与线宽 20% 取小值。镀通孔铜厚平均至少 1 mil，单点至少 0.8 mil",
                    "图形补偿与孔铜实测",
                ),
                ("3、6、10", "无另注时成品孔径 ±3 mil，压接孔 ±2 mil", "钻刀、孔铜和成品孔径"),
                (
                    "7、9",
                    "过程能力 Cpk ≥ 1.33。47.5 mm 及以上 BGA 区按丝印角对角测平面变化，要求 −6 至 +2 mil",
                    "能力数据与出货平整度",
                ),
                (
                    "8、11、12",
                    "实际各层残铜率，另按 Gerber 包查叠构和信号完整性约束",
                    "板厂报告及对应版本文件",
                ),
            ],
        )
        + """</div><aside>当前 BRD 解析器没有读到有序材料层表。内嵌 XML 中的绘图类别和默认材料厚度无法确定实际介质。未取得相匹配的加工包，不能从层号换算钻深或推算阻抗。</aside>"""
    )


def surface(layer, cells):
    # Group squares of the same shade in a single SVG path to reduce PDF size.
    bands = [[] for _ in range(21)]
    for j, values in enumerate(cells):
        for i, value in enumerate(values):
            bands[round(value / 5)].append(
                f"M{i * 10} {max(0, 255 - j * 10)}h10v{5 if j == 26 else 10}h-10z"
            )
    body = ""
    for part, paths in enumerate(bands):
        if paths:
            color = "#" + "".join(
                f"{round(a + (b - a) * part / 20):02x}" for a, b in zip((238, 246, 244), (6, 93, 79))
            )
            body += f'<path d="{"".join(paths)}" fill="{color}"/>'
    return f'<svg viewBox="0 0 370 265" shape-rendering="crispEdges" style="display:block;width:100%" role="img" aria-label="L{layer} 各格残铜率">{body}</svg>'


def ratio_table(layers):
    def half(seq):
        rows = []
        for layer in seq:
            v = layers[str(layer)]
            rows.append(
                (
                    f"L{layer:02}",
                    f"{v['area_mm2']:,.1f}",
                    f"{v['percent']:.3f}",
                    f"{v['lost_area_mm2']:,.1f}",
                )
            )
        return table(["层", "面积 mm²", "占比 %", "减量 mm²"], rows)

    return '<div class="duo strata ratios">' + half(range(1, 23)) + half(range(23, 45)) + "</div>"


def copper(tiles):
    from .density import load

    doc = ledger.read(BASE / "density.json")
    data = load(tiles, doc)
    require(
        doc["source"] == MODEL["source"] and doc["tiles"] == ref.digest(tiles), "stale copper estimate"
    )
    detail = "".join(
        f"<div>{surface(z, data['grid'][str(z)])}<figcaption>L{z}　{doc['layers'][str(z)]['percent']:.3f}%　{caption}</figcaption></div>"
        for z, caption in ((18, "最低"), (25, "最高"))
    )
    return (
        f"""<p>各层铜面取并集，再扣除穿过该层的名义孔。分母为圆角板框扣除轮廓槽后的 {doc["outline_mm2"]:,.2f} mm²。减量是 R11 到 R12 省去部分内层孔环后，平面铜面积的变化。</p>"""
        + ratio_table(doc["layers"])
        + f'<figure class="duo heat">{detail}</figure>'
        + f"""<figcaption>深色代表高覆盖。每层 37 × 27 格，左下为原点，顶行高 5 mm。检索 CU-18.19.14 可定位第 19 列第 14 行。正交积分复算，整层差最大 {doc["max_cross_pp"]:.5f} 个百分点，单格最大 {doc["max_tile_cross_pp"]:.3f} 个百分点。</figcaption>
       <aside>累计减铜 {doc["ring_saving_mm2"]:,.2f} mm²。孔、弧和铜边按模型近似。未计入扩孔、补铜、镀层与蚀刻，需另交实际残铜率。</aside>"""
    )


def decap_map(bank):
    def point(edge):
        x, y = edge["xy_mm"]
        require(166 < x < 204 and 117 < y < 148, "off map decoupling capacitor")
        return 2 * (x - 166), 2 * (148 - y)

    body = []
    notes = []
    for name, r in bank.items():
        x, y = point(r["supply"])
        u, v = point(r["ground"])
        special = not r["supply"]["direct"] or not r["ground"]["direct"]
        dot = "#ab4123" if special else "#00695b"
        style = f'stroke="{dot}" stroke-width="{0.36 if special else 0.18}"'
        body.append(
            f'<g><title>{html.escape(name)}</title><line x1="{x:g}" y1="{y:g}" x2="{u:g}" y2="{v:g}" {style}/>'
            f'<circle cx="{x:g}" cy="{y:g}" r=".37" fill="{dot}"/><circle cx="{u:g}" cy="{v:g}" r=".28" fill="white" {style}/></g>'
        )
        if special:
            ax, ay = {"C1762": (28, 7), "C1896": (61, 54), "C1799": (9, 10)}.get(name, (10, 10))
            a, b = (x + u) / 2, (y + v) / 2
            notes.append(
                f'<path d="M{ax} {ay}L{a} {b}" fill="none" stroke="#9d321d" stroke-width=".23"/>'
                f'<circle cx="{a}" cy="{b}" r="1.54" stroke="#a42e0b" fill="none" stroke-width=".25"/>'
                f'<rect x="{ax - 5.5}" y="{ay - 1.7}" width="11" height="3.5" fill="#9a351a"/>'
                f'<text x="{ax}" y="{ay + 0.69}" text-anchor="middle" font-size="2" fill="white">{html.escape(name)}</text>'
            )
    return (
        '<svg viewBox="0 0 76 62" shape-rendering="geometricPrecision" style="display:block;width:100%;font-family:DejaVu Sans Mono" role="img" aria-label="U1 背面核心去耦焊盘中心">'
        '<rect width="76" height="62" fill="#edf4f2"/>' + "".join(body + notes) + "</svg>"
    )


def supply_rail(data):
    checks = ledger.read(BASE / "powerdraw.json")
    require(
        checks["source"] == data["source"] == MODEL["source"]
        and checks["negative"]["rejected"]
        and checks["negative"]["erc_findings"] == checks["erc_findings"] == 0
        and checks["terminals"] == 1144,
        "power sheet unverified",
    )
    parts = {b["key"]: b for b in data["branches"]}
    rows = []
    for i in range(0, 32, 8):
        cells = []
        for key in data["series"][i : i + 8]:
            part = parts[key]
            cells.append(f"<div><b>{key}</b><br>{part['choke']}</div>")
        rows.append('<div class="powerRow">' + "".join(cells) + "</div>")
    return (
        """<p>在原图第 79 页找到 PU2978 的 16 路 PWM，第 80 至 95 页每路分成 A、B 两支。32 个四端电感的 1 脚接各自的开关节点，4 脚并入 XP0R8V_TH6_VDDC。另查 2、3 脚的网络，才看得到下面的跨页连接。</p>
        <h3>辅助连接从 PL3045.2 到 PL3224.2</h3><figure>"""
        + "".join(rows)
        + """<figcaption>每排从左向右，再转到下一排开头。框内为支路和电感位号。连接顺序由端子关系推算，不能用于推断绕向、相位或电流方向。</figcaption></figure>"""
        + table(
            ["检查点", "端子或网络", "核对方法"],
            [
                ("控制输出", "PU2978.55 → PR3213.1", "PWM16 同时到 A、B 两个串联电阻"),
                ("第 16 路 A 支路", "PR3213.2 → PU3217.28", "输入组为 VIN_0，保留六个输入脚"),
                ("开关侧", "PU3217.10–17 → PL3220.1", "同时接到标记不装的 RC 支路"),
                ("跨组节点", "PL3220.3 → PL3053.2", "VDD_CORE_S_16A1B 连到 1B"),
                ("输出侧", "PL3220.4 → 共同电源", "全部电感的输出端同网"),
            ],
        )
        + """<h3>对调两个引脚，ERC 能发现吗</h3>
        <p>按 5 页分图重建 165 个器件的局部连接。KiCad 导出 150 个网络和 1,144 个端子。对 32 组可选 RC，逐个查图上不装标记及两份物料表，64 个器件保留为 DNP。</p>
        <p>在临时副本中交换 PL3220.3 和 PL3221.3 的网络。正常版和错接版的 ERC 都为零，逐端子比对只拒绝了错接版。</p>
        <aside>在审图页输入 CORE-16A，再向后一步复核 1B。分图用中性引脚验证部分互连，未完整建模偏置、反馈、保护、控制器配置和负载。不能据此判断均流与环路稳定性。</aside>"""
    )


def supply_land(data):
    checks = ledger.read(BASE / "core.json")
    require(
        checks["both_direct"] == 557 and checks["output_pins"] == 1356 and len(data["paths"]) == 560,
        "power map mismatch",
    )
    rows = []
    for name in ("C1762", "C1799", "C1896"):
        for key in ("supply", "ground"):
            r = data["paths"][name][key]
            if not r["direct"]:
                rows.append(
                    (
                        r["pin"],
                        " → ".join(r["path"][1:-2]),
                        r["via"],
                        r["ball"],
                        f"{r['offset_mm']:.6f}",
                        r["alternatives"],
                    )
                )
    return (
        """<p>核心电源有 1,356 个端子，包括 U1 的 561 个球位、760 个电容端子、32 个电感端子和 3 个电阻端子。用原图第 146 页的 VDDC 序号核实球位，在背面按封装筛出下图的 560 个去耦位置。</p>
        <div class="duo"><figure>"""
        + decap_map(data["paths"])
        + """<figcaption>按版图原坐标从顶面方向看背面，未镜像。实心点为供电焊盘，空心点为地焊盘。短线仅表示两个焊盘属于同一器件。</figcaption></figure>
        <div><h3>看哪几处</h3><p>559 个供电端、557 个接地端可经一根过孔直接到达 U1 同网球位。两端都满足的有 557 颗。红色标出至少一端需要经过额外铜区或短线的位置。</p>
        <p>不能只筛 C 开头的位号。PC3226 位于这组焊盘内，C1163 在组外。也不能用附近电容推断每个球位都有专用孔。U1.AY102 与 U1.CJ103 没找到这种直接对应关系。</p></div></div>"""
        + table(["端子", "经过的铜对象", "候选孔", "球位", "偏移 mm", "候选数"], rows)
        + """<h3>由 C1762.1 追到 U1.BN109</h3><p>在 L44 经短线 W1588720 进入地铜区 A3632820。按接触步数最少、孔心到该焊盘中心的偏移最小，选出 V256841。在 L1 能找到同一根孔与 U1.BN109 的直接接触。</p>
        <aside>搜索 CAP-C1762 切到接地端。表内只统计经一根孔、最多两段附加铜对象的最少步数候选。面积、接触步数和投影距离都不能替代回路电感、阻抗或压降验证。</aside>"""
    )


def webs(proof):
    keys = {str(i) for i in range(1, 45)}
    require(
        proof["source"] == MODEL["source"]
        and proof["release"] == "BLOCKED"
        and proof["axial_gap_mm"] is None
        and not proof["manufacturing_signoff"]
        and all(proof[k].keys() == keys for k in ("closest", "foreign", "cuts"))
        and proof["holes"] == 55920
        and proof["cuts_count"] == 4330,
        "unconfirmed hole set",
    )
    curves = [
        '<svg width="100%" viewBox="0 0 680 213" aria-label="各层最小孔边距，单位毫米" xmlns="http://www.w3.org/2000/svg"><rect width="680" height="213" rx="6" fill="#f1f6f5"/>'
    ]
    for i in range(4, 9):
        line = 302 - 330 * (i / 20)
        curves.append(
            f'<path d="M53 {line - 111} H658" stroke="#cfdedb"/><text x="45" y="{line - 107}" text-anchor="end" font-size="12">{i / 20:.2f}</text>'
        )

    def x(z):
        return 55 + (z - 1) * 14

    for z in [1, 5, 10, 15, 20, 25, 30, 35, 40, 44]:
        curves.append(f'<text x="{x(z)}" y="174" font-size="12" text-anchor="middle">L{z}</text>')
    for label, hue, name, off in [
        ("全部孔", "#0a7766", "closest", 161),
        ("异网孔", "#b36225", "foreign", 365),
    ]:

        def point(z):
            gap = proof[name][str(z)]["gap_mm"]
            require(0.19 < gap < 0.41, "outside chart bounds")
            return 191 - 330 * gap

        points = " ".join(f"{x(z)},{point(z)}" for z in range(1, 45))
        bars = "".join(
            f'<circle cx="{x(z)}" cy="{point(z)}" r="2.5" fill="{hue}"/>' for z in range(1, 45)
        )
        curves.append(
            f'<polyline points="{points}" fill="none" stroke="{hue}" stroke-width="1.7"/>{bars}<path d="M{off} 195h25" stroke="{hue}" stroke-width="3"/><text font-size="13" x="{off + 33}" y="199">{label}最小边距 / mm</text>'
        )
    curves.append(
        '<path d="M412 30V158" stroke="#507071" stroke-dasharray="4 4"/><text x="419" y="26" font-size="12">L26 / L27</text></svg>'
    )
    breakdown = []
    for first, last in [(1, 2), (3, 5), (6, 26), (27, 44)]:

        def column(tag):
            vals = {proof[tag][str(z)]["gap_mm"] for z in range(first, last + 1)}
            require(len(vals) == 1, "mixed interval")
            return f"{vals.pop():.6f}"

        breakdown.append((f"L{first} – L{last}", column("closest"), column("foreign")))
    require(
        proof["closest"]["27"]["ids"] == ["V1428614", "V457646"]
        and proof["foreign"]["12"]["ids"] == ["V103359", "V211243"]
        and proof["enlarged_xy"]["interface_foreign"] == 330,
        "recheck hole examples",
    )
    return (
        """<p>按原始孔径，621 对孔仅在俯视图相交。再把背钻外径沿整个孔跨度投影，716 对中有 330 对分属不同网络，一端止于 L26，另一端始于 L27。需要根据实际层压和钻深另核这 330 对。</p>
    <h3>两孔都经过这一层，孔边相距多远</h3>
    <p>本图仅比较共用铜层的孔。只在推定的背钻经过层替换孔径，逐层查找最小孔边距。横坐标是铜层编号，曲线连起每层的最小值，涉及的孔对可能不同。</p>"""
        + "".join(curves)
        + table(["层号", "全部孔 / mm", "不同网络 / mm"], breakdown)
        + """<h3>在离线图中复测两个位置</h3>
    <p><b>WEB-27</b>　V1428614 与 V457646 间隔 0.203200 mm，同属一路供电。孔心距 0.4572 mm，减去两孔半径之和 0.2540 mm。</p>
    <p><b>WEB-X-12</b>　V103359 和 V211243 分别连接 TSC39_TD4 的正、负线。两孔心距 0.599948 mm，在 L12 按各 0.3048 mm 外径计，边距 0.295148 mm。</p>
    <aside>两只长槽单独遍历其他孔，最近边距分别为 2.095754 和 0.486664 mm。这里给出的是名义孔边距，不含钻偏和孔径公差。不能据此确认下钻安全。</aside>"""
    )


def rules(result):
    if result:
        items = []
        for number in range(4, 13):
            key = f"R{number}"
            require(isinstance(result.get(key), dict), "missing rule report")
            data = result[key]
            require(
                data["release"] == "BLOCKED" and data["total"] == sum(data["violations"].values()),
                "invalid rule report",
            )
            v = data["violations"]
            keys = ("broken net", "shorted nets", "pair hole", "thin copper")
            require(set(v) <= set(keys), "unknown finding class")
            items.append(
                (
                    key,
                    data["rats"],
                    len(data["shorted_pairs"]),
                    *(fmt(v.get(t, 0)) for t in keys),
                    fmt(data["total"]),
                )
            )
        detail = table(["版本", "飞线", "短接组合", "搭接", "净距", "孔投影", "线宽", "报告数"], items)
    else:
        detail = "<aside>工作稿　·　原生 DRC 仍在运行。本页不能用于验收。</aside>"
    return (
        """<p>原生编辑器的连通检查与设计规则检查分开记录。一个短路可以让多组网络互相导通，飞线为零也可能造成严重误判。R4 用于验证这条退回分支。</p>"""
        + detail
        + """<h3>练习规则的范围</h3><p>本次采用净距 0.0762 mm、最小线宽 0.11 mm、最小环宽 0.115 mm、最小孔径 0.12 mm 和收缩量 0.0254 mm。原件有 2,401 段普通走线低于这组统一线宽要求。原始圆弧离散化后可能形成多条报告。</p>
      <p>编辑器的网络检查每次查询可能只返回首个对象对。计数口径与几何对象对、原始记录条数不同。单一阈值缺少网络分类和板厂叠层数据，既不能证明原件设计不合格，也不能直接豁免。</p>
      <aside>接触图按网络、层跨度和物件相交建立。5,182 个具名网均内部连通，且未发现异网铜面相交。材料、公差、焊接可靠性和上电功能尚未核准。</aside>"""
    )


def gate():
    refs = ledger.read(ref.HERE / "sources.json")
    links = [
        ("spec", "OCP 设计规格 v1.0.0，页 6、8、14、19"),
        ("package", "设计包，SMB 原理图页 119–126、164–171，基板 05，单板清单 07 与总装清单 08"),
        ("talk", "Meta 102.4T Ethernet Switch，Zhou 与 Niazmand，讲义页 5、7"),
        ("recorded_content", "OCP 2026 议程，录像核对点见第 19 页"),
    ]
    return (
        """<p>解封后先确认同一料号、同一装配版本和同一封装，避免把参考设计中不同阶段的资料拼成一套可投产数据。</p>"""
        + table(
            ["项目", "核对发现", "需要的决定"],
            [
                (
                    "主芯片 U1",
                    "07 为 BCM78914B1KFRBG<br>08 为 BCM78914B0KFRBG",
                    "锁定芯片版本、配置和封装",
                ),
                ("SMB 清单", "各有 7,239 个位号，均指向 B0001-05", "核对替换件、预成型料和装配处理"),
                ("接插件", "J17–J32 不在两份单板物料表中", "核定线束与端口卡的装配责任"),
                ("八组线束", "F0801、F0808 分别存在 -02 和 -03", "核对机械方向及完整针序"),
                ("供电与冷却", "母排输入与冷板属整机接口", "电流、压降、时序和散热验证"),
            ],
        )
        + """<h3>待签核事项</h3><p>厂商引脚和映射、板厂叠构与残桩、回流与串扰、时序与眼图、电源完整性、热与机械干涉、装配和首板功能都应独立验证。本次没有工程师签字或实物测试。</p>
      <h3>可追溯来源</h3><ol>"""
        + "".join(f'<li><a href="{html.escape(refs[k])}">{s}</a></li>' for k, s in links)
        + """</ol><aside>本机审图时选择任一层，或搜索 U1.EG113、J17.A2、TSC05_TD1。可输入 DRC-1、DOT-1 或 U1.E99 定位。附录按铜层连续编号。</aside>
      <div class="digest">R12 SHA-256　"""
        + MODEL["source"]
        + "</div>"
    )


def document(folder, tandem, tiles, power, draft=False):
    from . import core

    data = core.checked(power)
    assets(folder)
    results = None if draft else ledger.read(BASE / "whole.json")
    body = [
        ("01　/　题面", "先用失败对照检验假设", trials()),
        ("02　/　层序", "先分清层对，再谈钻深", stack()),
        ("03　/　端点", "从 U1.EG113 追到 J17.A2", lane()),
        ("04　/　距离", "一对线为什么必须重画", repairs()),
        ("05　/　回流", "离地孔近，回流仍可能绕行", returns()),
        ("06　/　机械", "如何核对孔位与加工跨度", holes()),
        ("07　/　孔盘", "一根过孔在每层都有盘吗", via_detail()),
        ("08　/　原理图", "跨器件追一条时钟", logic()),
        ("09　/　接地", "缩边之后，哪一个端子先分离", bridge()),
        ("10　/　差分", "离开间距临界值之后", differential()),
        ("11　/　线宽", "从 6,046 条报告回到 224 条路径", width()),
        ("12　/　控制", "移动四个折点，保留路径长度", balance()),
        ("13　/　铜区", "只在一点相碰的铜片", fragments()),
        ("14　/　端子", "用断开与恢复对照检查搭接", feeds()),
        ("15　/　三维", "在实体中核对 8,736 个开口", solid()),
        ("16　/　背钻", "由表格追踪到每颗信号孔", recess()),
        ("17　/　层间", "同一对孔为何出现在两张图里", extra()),
        ("18　/　讲解", "四个现场画面，四项独立核对", talk()),
        ("19　/　沿线", "终点长度差能说明多少", longitudinal(tandem)),
        ("20　/　加工", "从孔表追回残桩公差", fabrication()),
        ("21　/　残铜", "逐层复算铜面覆盖率", copper(tiles)),
        ("22　/　供电", "把 16 路控制信号追到 32 条支路", supply_rail(data)),
        ("23　/　去耦", "沿焊盘和过孔回到芯片", supply_land(data)),
        ("24　/　孔距", "投影相交与同层孔距要分开量", webs(ledger.read(BASE / "webs.json"))),
        ("25　/　核验", "连通、间距与规则分开判定", rules(results)),
        ("26　/　审查", "签核前先冻结版本", gate()),
    ]
    for group in sheets():
        body.append(("附录　/　逐层图集", f"L{group[0]:02} – L{group[-1]:02}　铜层对照", atlas(group)))
    pages = cover()
    for i, (section, title, content) in enumerate(body, 2):
        pages += f"""<section><header><strong>ICECUBE　/　SMB</strong><span>{section}</span></header>
          <h2>{title}</h2><main>{content}</main><footer><span>PCB AGENT　　工程练习　·　未放行</span>
          <span>R12　 /　 {i:02}　—　{len(body) + 1}</span></footer></section>"""
    style = (ref.HERE / "reader/book.css").read_text()
    return f'<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>IceCube 44 层交换主板布线复核手册</title><style>{style}</style><body>{pages}</body></html>'


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("name", help="New HTML filename within the frame folder")
    p.add_argument("--tandem", type=Path, required=True)
    p.add_argument("--tiles", type=Path, required=True)
    p.add_argument("--power", type=Path, required=True)
    p.add_argument("--draft", action="store_true")
    args = p.parse_args()
    require(Path(args.name).name == args.name and args.name.endswith(".html"), "new HTML filename")
    text = document(args.folder, args.tandem, args.tiles, args.power, args.draft)
    with (args.folder / args.name).open("x") as output:
        output.write(text)
