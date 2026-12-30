# PCB Agent

## OrangeCrab 六层板接口分路

[原版与盲测稿单页对比](notes/Blind6/index.html#ports) · [可执行工作流](portguard/README.md)

打开完整 HTML 可逐网查看 LangGraph 执行路径和断开试验。运行 `./pcb ports replay --net VBATT` 可离线复算，Windows 使用 `python pcb ports replay --net VBATT`。当前整板返回 3，表示审查拦截。走线和孔位保持原样。

## 44 层交换主板练习

[100 组正误与返修索引](ice44/cases/CATALOG.md) · [离线决策树](ice44/cases/index.html) · [修复与复测示例](ice44/cases/README.md) · [Windows 实机交接](ice44/windows-study.md) · [KiCad 分层审图](ice44/sections.md)

[学习与版本对照](ice44/README.md) · [决策树、出题和重建](ice44/guide.md) · [公开练习稿](ice44/output/S44.lht) · [离线审图页](ice44/index.html)

本轮只练习 Meta IceCube 交换主板。独立会话依据题面绘制，R2 采用逻辑接口边界。对照原件后，在 R12 整板上验证了 1,024 对高速线的连接和 44 个铜层。保留 621 条孔投影报告、655 条引脚连接表警告及未签核事项。禁止投产。原厂工程和全板衍生图留在受控资料库。

**独立答题只转交 `./pcb ice prompt` 的标准输出。** 下面的内容留到交卷后。用 `./pcb ice check` 核对证据，`./pcb ice find 'IceCube 09:55'` 定位讲解画面。

在仓库根目录运行下列命令。先看 C035 遗漏镀孔和长槽的错误，再看改线、复测和退回条件。共 100 组正误情景，每组都保留两条分支、解决办法与出处。离线页下载后用浏览器打开，引用本地证据时保留仓库目录结构。

```bash
./pcb ice cases find 'ME99.3'
./pcb ice cases walk C035 wrong --retest failed
./pcb ice cases walk C035 wrong --retest matched
./pcb ice cases replay
```

[归档与取回复核](ice44/evidence/delivery.json)记录了受控工作站的结果。独立恢复 585 份文件后，从中复原了重建流程核对的全部 297 份输出。工作站缺少默认学习或案例索引时，按批次临时只读挂载，核验后卸载。公开仓库可以离线查阅案例，不需要工作站或 NAS 账户。

用 `./pcb ice cases misses` 查看 13 道误检的原排名、原因和补充检索词。使用这些提示词复查时，两种检索都能在首位找回目标。另留 24 道题的原始混合检索成绩仍为首位 15 道、前三 19 道。所有判断都保留生产阻断。

## 四层按键板的装配复核

[试板源码、复核步骤与结果](windows/pilot-review.md)说明如何从 12 个引脚一路核对到内层铺铜和三维干涉。电气检查未报错，STEP 回读却发现开关脚与板底孔口重叠。该练习未通过实物装配验证。

## 使用中文设计基础电路

用中文描述小电路，由 Codex 设计连接，本地工具生成可编辑的 KiCad 9 原理图和 PCB、自动放件与布线、导出物料表并检查。另有[开源项目与资源清单](RESOURCES.md)，列出 4 个自然语言入口、5 个工程工具和参考板。

[下载五套可编辑的 KiCad 工程](https://github.com/GChiender/PCB_Agent/raw/refs/heads/main/PCB-KiCad-examples.zip) · [设计输入](examples/press.json) · [测试报告](evidence/README.md) · [原厂手册及源码版本](cloud/SOURCES.md)

![5 V 双灯提示板的 3D 预览和交互式物料表](evidence/view.png)

解压示例后用浏览器打开 `output/press/index.html`，点选 `SW_OUT` 检查按键与 R2 的连接。预览可以离线使用。用 KiCad 打开同一目录的 `press.kicad_pro` 可编辑原理图和双层板。

## USB5806 六层集线器设计练习

[下载离线审图与 EDA 包](https://github.com/GChiender/PCB_Agent/raw/refs/heads/main/usb5806/USB5806-EDA.zip) · [只取 KiCad 工程](https://github.com/GChiender/PCB_Agent/raw/refs/heads/main/usb5806/output/USB5806-KiCad.zip) · [20 页研读手册](usb5806/USB5806-研读手册.pdf) · [50 条学习笔记](usb5806/USB5806设计与研读.md) · [工作流和验证](usb5806/README.md)

本例采用 USB5806/KD、一个 Type-B 上行、六个 Type-A 下行和外部三路供电。解压后打开 `usb5806/index.html`，可以追踪 21 对差分线、检查六层铜面、定位 74 组间距并复算复位裕量。运行 `./pcb-hub check` 核对文件，`./pcb-hub find USB35` 定位证据。

![USB5806 六层板的自建三维包络模型](usb5806/output/assembly.jpg)

这是已读参考资料的固定拓扑练习。该工程的 KiCad 原生规则、未连接和图板差异均为零。实际板厚与插座配合、部分间距、供电、热和高速链路仍待复核。仅有 Linux 回放记录，未获生产签核。通用中文快捷绘图仍适用于下方的小型双层板。

## 快速开始

Linux 需要 Python 3.10 以上、KiCad 9 和官方封装库。三维预览另需对应的 3D 模型，见[安装说明](tools/KICAD.md)。单独运行 `plan` 只需 Python。

```bash
git clone https://github.com/GChiender/PCB_Agent.git pcb-agent
cd pcb-agent
./pcb plan '5V 两路红色 LED 指示灯板 40×25mm'
tools/kicad-cli version
./pcb build examples/press.json --render
```

## 直接对话

在 Codex 打开本目录，或在现有对话里说“按 pcb-agent/AGENTS.md 用 PCB Agent 画板”，接着写需求。下面这句话对应[本机做过的例子](examples/press.md)。

> 给我做一块 45×30 毫米的 5V 提示板。用两针排针接电源，有一颗常亮红灯，按住常开按钮时再亮第二颗红灯，松开就灭。每颗灯都用独立的 680 欧限流电阻，出可编辑 KiCad 工程和 3D 图。

也可以要求它“找能生成 KiCad PCB 的开源项目，核对是否真的有铜线、还剩哪些未连接、需要哪些本地工具”。处理新器件时提供料号和原厂数据手册，会比只写功能更有帮助。

终端可从项目根进入交互式 Codex。此方式需已登录的 Codex CLI，使用当前账号及额度。已经在 Codex 聊天时直接发需求即可。

```bash
./pcb chat '画一块5V双灯提示板，45×30mm。一灯常亮，另一灯按住按钮才亮，两灯各串680欧。'
```

## 不调用额外模型的本地命令

下列命令都在 `pcb-agent` 目录运行。除 `chat` 外，生成与检查无需 API 密钥。已配置的本机环境为 Ubuntu 22.04、Python 3.10 以上和 [KiCad 9.0.9](tools/KICAD.md)。无需先打开 KiCad。

```bash
./pcb plan '5V 两路红色 LED 指示灯板 40×25mm'
./pcb draw '5V 两路红色 LED 指示灯板 40×25mm' --render
./pcb build examples/press.json --render
tools/open-project output/press/press.kicad_pro
```

`plan` 只打印连接表。`draw` 用下面四种快捷电路生成工程。`build` 读取[自定义 JSON](examples/press.json)，由 Codex 处理自由需求时调用。输出写入 `output/工程名-时间戳/`。可用 `-o 全新目录` 指定位置，已有路径会拒绝。失败时检查终端打印的诊断目录。`--render` 额外调用 KiCad 渲染 3D 静态图。

| 直接打开 | 输入或来源 | 电路约定 |
| --- | --- | --- |
| [双灯提示板](output/press/index.html) | [自由描述 → 按脚连接表](examples/press.json) | J1 的 1 脚接 5V、2 脚接地。D1 常亮，按下 SW1 后 D2 才有导通路径。 |
| [常亮指示灯](output/indicator/index.html) | `5V 两路红色 LED 指示灯板 40×25mm` | 一到四路，3.3V 默认 330 Ω，5V 默认 680 Ω，每路独立电阻。 |
| [上拉按键](output/button/index.html) | `3.3V 上拉按键板 40×26mm` | 10 kΩ 上拉，J1 脚序 VCC、OUT、GND。按下后 OUT 接地。 |
| [RC 低通](output/lowpass/index.html) | `RC 低通滤波板 40×26mm` | 1 kΩ 串联，100 nF 对地，J1 输入，J2 输出。 |
| [二分压](output/divider/index.html) | `5V 1:1 分压板 40×26mm` | 两只 10 kΩ 串联，输出取中点。带负载时需要重新计算。 |

以上尺寸和元件值为本次演示选取，未指定料号。快捷入口解析不了的要求会停止。自由设计支持 [8 类器件、脚号约定和尺寸范围](AGENTS.md)。符号已嵌入原理图，封装来自 [KiCad 官方库](https://www.kicad.org/libraries/download/)。本机只配了示例用的 6 个 STEP 模型，其他封装在 3D 图中可能缺失。

## 编辑与复核

打开 `.kicad_pro` 时保留整个目录。改图前另存一份。自动生成的预览和报告只对应当时的工程版本，手动编辑后需重新导出并检查。公开示例中的网表和日志已移除生成机器的临时路径。新生成的工程对外分享前也需检查路径及需求原文。工程通过相对路径和 KiCad 库定位资源。

- `index.html` 可离线切换外观、走线和原理图。走线高亮是辅助视图，原始几何以 `.kicad_pcb` 为准。
- `design.json` 按引脚号列连接。`bom.csv` 为元件、参数与封装清单，不含采购料号。`netlist.xml` 为 KiCad 从原理图导出的网表。
- `check.json` 汇总逐脚比对、ERC、DRC、未连接和图板差异。错误、未布通或图板差异会阻止正式输出，普通警告仍列出。另见 [原始报告](output/press/drc.json) 与 [验收记录](evidence/README.md)。

这是小型低压通孔板的设计草案工具。布线器在两层上搜索路径，只借通孔焊盘换层。所有符号引脚使用 passive，ERC 不能判断芯片供电、方向或输出冲突。图板一致也无法排除原始设计本身的接线错误。选型、器件极性与额定值、负载、机械配合、板厂工艺和上电表现需要另行验证。没有下单、投板或连接硬件。

## 资料归档与交接

- [源码与手册清单](cloud/SOURCES.md)记录十个项目的固定版本和两份芯片手册，仓库保留来源和校验值。外部参考工程原包、器件库和数据库分库不随仓库分发。
- [SQLite 分库与单文件恢复](cloud/README.md)可在本地演练。NAS 访问需要使用者自己的可信客户端，仓库不含服务器配置和登录信息。
- [Windows 交接](windows/README.md)包括按任务打包、核对原件、回收修改及检查报告的命令。现有演练在 Linux 运行，尚未实测 Windows。

[KiCad 库许可](tools/KICAD-LIBRARY-LICENSE.md)适用于相关库资源。第三方资源的授权和来源见[项目清单](RESOURCES.md)。
