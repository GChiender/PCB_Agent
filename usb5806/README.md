# USB5806 六口集线器设计与研读

[离线审图](index.html) · [20 页中文手册](USB5806-研读手册.pdf) · [50 张知识卡与引用](USB5806设计与研读.md) · [KiCad 工程包](output/USB5806-KiCad.zip) · [原理图](output/USB5806_Lab.pdf) · [STEP 装配](output/USB5806_Lab.step)

![一上六下的集线器试绘工程，KiCad 渲染](output/assembly.jpg)

本例按 **USB5806/KD、一个 Type-B 上行、六个 Type-A 下行、六层自供电** 设计。已读原厂评估板，属于固定拓扑参考学习。板框 128 × 130 mm，板厚暂取 1.20 mm。J8 接端口电源，J9 接芯片电源，均依赖外部稳压、限流及上电顺序控制。主机 VBUS 只用于检测。未设计板载稳压、Type-C、PD 或充电功能。六个下行口共用上行带宽。

**只供研究与审图，未放行生产。** 未做实物装配、通电、USB 互操作或合规测试。尚缺独立工程师签核和板厂确认。不能依此下单或直接接电。PCB 复核和数值模型的适用范围见下文。

## 先复查三个地方

1. 将工程完整解压，用浏览器打开本目录的 `index.html`。在引脚框输入 83，核实两段 NC 之间的核心电源。切到上行 TX，沿 U1.96、C100、D1 到 J1.5 核对插座针序。查阅[逐脚表](output/pin-review.csv)和[物料表](output/bom.csv)。
2. 在间距页选择第 1 和第 26 项。前者最小铜边距为 0.120 mm。后者两根受检导体在目标间距内的平行段相加为 3.88 mm。参看[全表](output/spacing-review.csv)与[对内平行段统计](output/pair-coverage.csv)。两者只统计走线，焊盘、过孔及器件另审。
3. 在电源页将 1.20 V 电源容差从 ±1% 调到 ±3%。保守估计的复位释放余量从 +18.3 mV 降到 −5.7 mV。对照[供电模型](output/plane-dc.json)、[门限计算](output/electrical.json)和[上电场景](output/spice.json)。

要改图，请把 `output/USB5806-KiCad.zip` 单独解压到空目录，用 KiCad 9 打开其中的 `USB5806_Lab.kicad_pro`，保留同目录内的库表、15 个封装和 14 个模型。原件也在 [output](output/USB5806_Lab.kicad_pro)。只要手动编辑过，旧检查报告就不再代表新工程。线束另有 [SVG 图](output/harness.svg)、[WireViz 输入](output/harness.yml)和[线号清单](output/leads.csv)。线长待定。

## 核查结果

| 内容 | 这版已核验 | 适用范围 |
| --- | --- | --- |
| 器件与文档 | [三份引脚表](data/variants.json)的 100 个主功能、复位栏对齐。独立提取 [42 个 USB 功能脚](data/portmap.csv) | 21、22、24 脚旧 GPIO 别名已移除。硅步进与勘误另核 |
| 图板一致 | 156 个位号含 4 孔，504 个逻辑脚、523 个电气焊盘、99 个网络。[ERC](output/erc.json)、[DRC、未布线和图板差异](output/drc.json)均为 0，无规则排除 | 另有 36 个钢网窗。图板错误一致也能通过原生规则 |
| 铜线与地 | [1040 段、21 对、每对平面铜长差小于 0.001 mm](output/audit.json)。14 对 SS 顶层直达，7 对 D 每根线换层一次。扣除自身端点和换层孔局部区域后，相邻实铺地覆盖铜带 | 过孔、封装、连接器、电容和线缆的延时及损耗未计 |
| 局部间距 | [74 组有向记录](output/exposure.json)，含 16 组地线、21 组电源、3 组控制和 34 组邻近数据线。按每条受检铜线合并投影区间后累加，平行投影不含圆端 | 目标按 AN26.2 初筛，HS 0.48 mm、SS 0.80 mm。18.8 mm 方区只用于分组。片外没有其他非地走线命中，区内仍须复审 |
| 阻抗与电源 | [二维截面](output/field.json)细网格差分估值 90.254 Ω。J8 焊盘 5.10 V ±1%、每口 0.9 A 的指定低压工况下，最低口端焊盘约 4.907 V | 只适用于所列输入、材料、截面及负载假设。需按实叠层复算、测 TDR、眼图、满载温升和插拔瞬态 |
| 电路模型 | [ngspice 输入](output/supply.cir)运行 16 个直流组合及 12 个端口启动场景。[故障分流](output/bench.json)覆盖 19 种启动条件及 6 种脉冲情形 | 仅无源网络及行为模型，未模拟芯片内部逻辑和 USB 协议栈 |
| 孔槽、装配 | [358 个孔槽特征](output/screen.json)含 253 个过孔、77 个电镀圆孔、24 个长槽和 4 个非金属化孔。36 个热孔已计入过孔。[FreeCAD 回读](output/mechanical.json)含 787 个有效实体，101 个焊尾对位，代理模型之间未见体积干涉 | A 座焊尾与 1.20 mm 板厚、B 座推荐 1.6 mm、EP 填孔盖铜、工艺温度与机壳实配待确认 |
| 反例 | 拒绝了 [33 份变异数据和 2 个几何反例](output/negative.json)。另在 [4 份临时 KiCad 工程](output/native-controls.json)复现错误 | 图板同步把三只 200 kΩ 配置电阻改成 10 kΩ 时，原生检查仍全零。独立阻值核对发现问题 |

[19 项首板核查表](output/bench-template.csv)均保留“未测”。报告中的 19 个启动场景为脚本输入，两份记录各有用途。

## 决策树与步骤树

```mermaid
flowchart TD
  A[确认型号、证据和本例拓扑] --> B{本次用哪一端重绘}
  B -->|本地| C[隔离进程生成]
  B -->|显式指定 Windows| D[复用已认证的 SSH 连接]
  D --> E{23 份填铜前文件逐一同摘要}
  C --> E
  E -->|通过| F[KiCad 填铜、导出网表、ERC 与 DRC]
  E -->|失败| H[停止并保留失败节点]
  F --> G[连接、孔槽、间距与地参考]
  G --> I[供电、阻抗与故障场景]
  I --> J[装配包络与两束接线]
  J --> K[错误注入及变更检查]
  K --> L{证据完整}
  L -->|是| M[只完成本次学习]
  L -->|否| H
  N[任一步骤异常] --> H
```

[真实 LangGraph 图](output/workflow.mmd)和[运行回执](output/flow.json)保留所有失败分支。此版使用 Linux。独立进程回传的 [23 个摘要](output/station.json)覆盖填铜前的源工程。填铜后的 UUID、导出时间、STEP 记录顺序和渲染采样可能变化，复查请比较网表、实测几何和规则结果。Windows 分支只在指定主机上用 Python 临时重绘源文件，后续 KiCad、仿真和装配仍在本地运行。本例没有 Windows 原生运行或远端 GPT 独立审图记录。

## 命令行复核

从解压根运行。以下前三项用 Python 3.10 以上即可，Linux 也可以用 `python3 -IB usb5806/hub.py` 代替 `./pcb-hub`。`check` 离线核对随包摘要、证据引用及状态，不能验证文件签发者。Windows 可用 `py.exe -3 -X utf8 -IB usb5806/hub.py check`。

```bash
./pcb-hub plan
./pcb-hub check
./pcb-hub find '2805 5805'
python3 -IB usb5806/tests/reopen.py
```

`tests/reopen.py` 在临时目录解压精简包，重新做原生检查、导出网表与 STEP，重填铜再比较几何和规则。需与下表相符的 Linux KiCad 9 及配套 Python。结果见[重开记录](checks/reopen.json)。只需尝试源图生成时可另用 `python3 -B usb5806/draw.py 新空目录`，此路径没有填铜和装配，不能拿来替代完整验证。

### 完整回放所用的 Linux 环境

| 入口 | 已用版本或约定 |
| --- | --- |
| `HUB_PY` | Python 3.12.14，LangGraph 1.3.2。设为解释器绝对路径，默认使用 python3 或工作站已有的工作流环境 |
| `PCB_AGENT_KICAD_ROOT` | 指向包含 usr 的前缀，默认 `~/.local/opt/pcb-agent-kicad`。Ubuntu 22.04、KiCad 9.0.9，`/usr/bin/python3` 与 pcbnew 绑定须匹配。若系统已安装在 /usr，可将前缀设为 / |
| `HUB_SCI_PY` | 独立 Python 3.11，NumPy 1.26.0、SciPy 1.15.3、Shapely 2.1.2。若使用额外依赖目录，放在 `$HUB_STATE/packages` |
| `HUB_MODEL_PY` | CadQuery 2.6.1、cadquery-ocp 7.8.1.1.post1、WireViz 0.4.1、PyYAML 6.0.5。wireviz 与解释器在同一 bin 内，PATH 可找到 Graphviz dot |
| `HUB_FREECAD_PY` | FreeCAD 1.1.4 配套的 usr/bin/python，能从同级前缀的 lib 导入 FreeCAD 和 Part |
| `HUB_NGSPICE` | ngspice 36 的可执行文件。脚本优先读取该变量，然后查 PATH 和 `$HUB_STATE/spice/app/usr/bin/ngspice` |
| `HUB_STATE` | 默认 `~/.local/state/pcb-agent/usb5806`。使用自己的解释器时可直接设好上面各变量，无需下载原厂文档或录像 |

```bash
"$HUB_PY" -B -m unittest discover -s usb5806/tests
./pcb-hub replay ./hub-run-01
```

回放目录必须不存在。默认从已复核的 [100 脚表](data/pins.csv) 和 [控制线拐点](data/controls.json) 重绘。高速通道由 [pairs.py](pairs.py) 定义，控制线搜索原型见 [route.py](route.py) 与 [search.cpp](search.cpp)。常规回放不重新搜索，不烧写配置，不连接电源或打开 GUI。仅在有授权的 Windows 主机已接通、装有 Python 3.10 以上，且已配置 `PCB_WIN_TARGET` 与本人私有的 `PCB_WIN_CONTROL` 共享套接字时，使用 `./pcb-hub replay ./hub-run-win --windows`。失败后不转用本地冒充远端完成。

## 资料和检索验收

- [USB5806](https://www.microchip.com/en-us/product/usb5806) 已不推荐用于新设计。[USB5806C](https://www.microchip.com/en-us/product/usb5806c) 是另一个型号。采购前重查当前状态，核对订货码和勘误。
- [22 份文件的地址与摘要](data/sources.json)、[修订索引](data/catalog.json)、[网页清单](data/web.json)及 [2 场 FOSDEM 讲座的抽帧时间](data/videos.json)。依据实际章节、图表、讲义、视频片段和局部字幕研读。没有逐页转录或逐秒听录音。包中保留自己的笔记和证据链接，原片及第三方原文不随包分发。
- 离线页和 `find` 用文字筛选 [50 张引用卡](data/cards.json)。综合知识库使用 FTS5/BM25、E5 和 RRF，共 113 条。随包只包含本专题及检索评估，不包含工作站的向量模型或综合数据库。盲测参考库的 15 条记录与本例隔离。
- [首次 50 道定位题](checks/hub-first.json)首位 48、前三 49，6 道无关题中 5 道拒答。[追加 12 题首轮](checks/hub-full.json)首位 10、前三 11。[修正后的回归](checks/hub-final.json)分别为 50/50、12/12 和 6/6。另做[定版后的 20 道口语复述题](checks/frozen.json)，首位 14、前三 18，两道漏检可按 [USB28](index.html#USB28) 和 [USB44](index.html#USB44) 查回。全是自拟检索题，不代表未知需求绘图成功率。
- 独立几何对照见 [2500 组线段检验](checks/projection.json)。浏览器检查覆盖 [6 种宽度和交互操作](checks/ui.json)。手册检查包含 [分页、图像和锚点](checks/manual.json)。只在副本内重建资料，`viewer/build.py` 汇总回读数据，`viewer/manual.py` 生成手册源页与笔记。`viewer/browser.cjs`、`viewer/art.cjs` 和 `viewer/print.cjs` 需 Node.js、Playwright、Chromium 及中文字体，在本目录执行。可用 `HUB_CHROMIUM` 指定无头浏览器。
