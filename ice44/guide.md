# S44 的 Agent 决策树和步骤

**本轮仅处理一块交换主板。** 如果你负责独立答题，请在拿到单独的题面后停止阅读本文件。下面包含复核结论。

[100 组正误与返修](cases/CATALOG.md) · [交互决策树](cases/index.html) · [案例检索和离线导出](cases/README.md) · [设备重绘](station.md) · [Windows 回传](windows-study.md) · [KiCad 分层](sections.md)

## 分开出题、答题和审图

1. 出题人在有仓库的机器上运行 `./pcb ice prompt`。标准输出仅含题目。另存到新目录时，先确认目录为空。不要把当前对话、仓库、审图包、索引或文件名交给答题者。
2. 独立答题会话只接收该文本，使用通用工具生成答案。没有器件资料的部分应提出缺项并声明假设。先按通道编号、方向、P/N、端子和层跨度逐项自查，再冻结原稿与校验和。本仓库只验已登记答卷，不会把一份新答案替换进旧记录。
3. 审图人在交卷后才可看原件、图册和索引。发给审图人的提示可用下文。先核实原稿，再看改稿，按物理对象定位并保留失败记录。

> 请按这次冻结的题面和交卷记录核对 S44。先指出哪些尺寸、器件、网络或工艺只是假设。对照时给出原件版次、页码、网络或对象编号。分别检查拓扑、铜层、几何、钻孔、装配和电源。任何一次改线都要写出旧值、新值和波及范围。报告 DRC 数据时分开列飞线、短接组合、告警类别与未决项。没有可复算证据的项目保持未确认。停止在审图阶段。

## 决策树

```mermaid
flowchart TD
    A[识别请求] -->|只出题| P[只核题面摘要并输出题面]
    A -->|交卷后| F[核对冻结原稿及证据清单]
    F -->|缺失或不符| X[RETURN 保留原文件]
    F -->|重画练习稿| D[仅新建 R2 逻辑边界图]
    F -->|异机重画| S[先核程序与几何输入，再重建主图和分图]
    S -->|工作站报告不符| X
    S -->|匹配| R
    F -->|复核| R[核版次、层序、网表及原生报告]
    F -->|有受控原件及本地工具| T[按固定步骤重建]
    T --> V{检查新文件和回读摘要}
    V -->|不符| X
    V -->|还有步骤| T
    V -->|完成| G[重新读取 297 个文件]
    G -->|匹配| H[HOLD 等待外部工程证据]
    G -->|不符| X
    R -->|中间版| W[REWORK 输出返修位置和根据]
    R -->|后继版已登记| R
    R -->|R12| C[核对接触、钻深、分图和检索成绩]
    C -->|审图| H
    C -->|自然语言| N[只返回候选出处或空结果]
    C -->|精确键| K{数据库及对象是否匹配}
    K -->|否| X
    K -->|是| E[带版次返回测量或接触链]
    F -->|案例复盘| I[核对来源和工序，保留正误两例]
    W --> I
    I --> J{观察与哪项相符}
    J -->|缺证据| H
    J -->|正确| Y[REVIEW 送人工复核]
    J -->|错误| B[保存错误及原因，按建议修复]
    B --> Q{同条件复测}
    Q -->|未复测或仍不符合| Z[REWORK 保留本次记录]
    Q -->|与参考相符| Y
    Y --> H
```

[状态图](flow.py)与[重建图](buildflow.py)共用一个执行器。装有 LangGraph 时按 [Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api) 编译节点和条件边。指定 `--engine langgraph` 会要求本机确实装有该包。没有该包时，自动模式用 Python 按同样的转移规则执行。禁用外部追踪，流程不启动模型，不给外部系统发命令。构建阶段只调用已列明的本机工具，资料卡不作为程序输入。

图中包括人工选取的后续步骤。`cases` 有[自己的状态图](cases/tree.py)，不会替操作者运行修复、测量或签核。受控证据需要另取。`station` 从几何输入出发重绘，`rebuild` 从同版原件出发，两者输入与核验范围见[复跑说明](reproduce.md)。

## 情景如何进入判断

1. 复盘整板时运行 `./pcb ice cases replay`。从 R4 的短接到 R12 的孔投影，每一版都保存原始问题和建议案例。若只有“过孔太近”这类表述，先分清走线对焊盘、孔间平面投影和真实钻深。查不到层号或孔号时先取证。
2. 按位号、问题或学习卡检索。`C035-E` 和 `C035-C` 都可以回查同一对。实测问题有原始记录，对照试验是故意改变条件，易错推断用来提醒审图人。说明适用范围，避免将假设写成实际故障。
3. 例如 R5 漏把 ME99.3 这类障碍算进净距。保留有问题的版本，把与信号有电气连接的镀孔、槽端子加入绕障，只调整相关的一对。对照 [R5](evidence/gaps5.json)、[修复](evidence/repair.json)、[R6](evidence/gaps6.json)。局部间距从 0.012565 mm 增至 0.582702 mm，另查邻线与原端点。不能用这个局部间距代表全板。
4. 先登记判断。缺证据停在 `HOLD`。选错例后，未复测或复测失败留在 `REWORK`。复测与参考相符才转 `REVIEW`。重复操作会保留先前失败。离线页导出的操作文件可逐步重算，复验结论仍需测量原件。
5. [Python 与 LangGraph 复算](evidence/cases.json)覆盖 100 组、500 条路径。两边分别产生 200 次返修、200 次送审和 100 次等待证据。检索误判可看 `cases misses`，重查建议保留在复核入口，不改变原始分数。

```bash
./pcb ice cases find 'ME99.3'
./pcb ice cases show C035
./pcb ice cases walk C035 wrong
./pcb ice cases walk C035 wrong --retest failed
./pcb ice --engine langgraph cases walk C035 wrong --retest matched
./pcb ice cases walk C086 unknown
./pcb ice cases verify S44-C035-review.json
```

## 步骤树

- **出题**。核对 `PROMPT.md`，输出后立即结束。不会从检索库回退补充知识。
- **公开练习**。核对初稿清单，检查版本、44 层顺序、4,096 个端点及五组对照日志。将改稿写入临时文件，比对摘要。仅当目标名未被占用时才创建最终文件。R2 的 `discrete_gap_mm` 是离散对象之间的测量，`via_plane_clearance_mm` 是信号孔的名义径向退让。两者不能混用。
- **整板复核**。按 [证据清单](proof.sha256) 检查已登记的学习资料和测量记录。对照顺序如下。每个版本用自己的另存文件和报告，后继版本不能代签前一版。
  - R4 → R5。零飞线时仍发现 6 组异网短接，处理孔盘避空和板边铜。
  - R5 → R6。定位 ME99.3 附近过近的差分对，调整后检查两条导体和邻线。
  - R6 → R7。独立检查窄接触。U1.E99 与 V1077872 在收缩试验中失联，补强 SG。
  - R7 → R8。检查六组 PCIe 的真实边距与弦高误差，再调整导体间隙。
  - R8 → R9。按原始线段的归属调整 6,046 段窄线，查相邻网络净距。
  - R9 → R10。对 L28 的控制线重新分配两侧净距，并验证端点保持不动。
  - R10 → R11。核对点接触与孤立铜，处理两个端子的引线。
  - R11 → R12。复核省略的铜环与实际孔跨度。按层去除可疑的孔壁路径后重算同网接触。
  - R12。按对象重新定位 621 条孔投影报告。没有实际钻深，不能放行。655 条悬空标签警告须与单脚匿名网逐条相符。
- **异机重绘**。核对 19 份几何输入，逐个登记 R6 到 R12 和四套原理图。先核对 [Windows 回执](evidence/win_station.json)和相对路径，再在支持全部铜层的编辑器里回读主图。两个 KiCad 分层视图同时用 `interface.tsv` 核对分界。若主图与投影视图混淆，保留误判并重新确认范围。
- **索引**。复算已保存的命中记录。命中卡片只能提示去哪里查。核对工作必须继续定位到对应版次、原件或测量。空结果和版本冲突均不得猜测补全。
- **重新绘制整板**。`rebuild` 用一套新的工作目录。从指定原件出发，按 72 条固定命令执行，分别生成几何、接触图、网表、编辑器回读与分图。每个出图和编辑器节点后核对已登记的版图或回读文件。最后独立重算文件集合并检查差异。这里复用按摘要对应的整板 DRC 记录。实际另跑整板 DRC 见[复核命令](reproduce.md#完整-drc孔距索引和图层浏览)。

## 实际入口

```bash
./pcb ice --engine python check --through 4
./pcb ice check
PRACTICE="$(mktemp -d)"
./pcb ice draw "$PRACTICE/S44-R2.lht"
./pcb ice find 'IceCube 09:55'
./pcb ice find 'L26 背钻残桩'
```

只有拿到受控版本后才运行下列命令。`REVIEW` 指解压后的审图包目录，`B` 为[重建目录](reproduce.md)。`lookup` 和 `trace` 只接受已登记的 R12 库。`net` 用 R6 的高速网对照库，结果明确标为 R6。

```bash
./pcb ice --engine langgraph check --board "$REVIEW/r12/S44-R12.lht"
./pcb ice lookup "$REVIEW/catalog12/SMB-R12.sqlite" SEG-1875495
./pcb ice lookup "$REVIEW/catalog12/SMB-R12.sqlite" DRC-621
./pcb ice trace "$B/strict12/contacts.sqlite" U1.EG113 J17.A2
./pcb ice net "$B/SMB-R6.sqlite" TSC05_TD1
```

补充文件与基础审图包分开保存。以下 `PACKAGES` 指已取回的标签表、匿名网索引和两个实机压缩包所在目录。`legend` 先查 PinMap 单脚网，再到原图按页定位。匿名网查询会返回现有焊盘、过孔、导线或铜区。保持 NC、DNU、无功能名和缺器件四种情况的差别。

```bash
./pcb ice legend "$PACKAGES/S44-PinMap-labels.json" U1.A151
python3 -m ice44.tools.anonymous find "$PACKAGES/S44-anonymous.json" U1.DL101
python3 -IB -X utf8 ice44/tools/audit_station.py "$PACKAGES"
```

运行 `./pcb ice rebuild --help` 查看本地工具参数。准备步骤见[完整重建](reproduce.md#从同版原件重建)。安装 LangGraph 1.3.2 的解释器可以与产出 SQLite 证据的解释器分开。下面的 `D`、`PY`、`K` 和 `EDA` 均沿用重建说明中准备好的环境。将 `--plan` 去掉才实际执行。只使用自己检查过的本机程序路径。若出错，先查看输出目录 `runs/` 中相应序号的日志，保留现场，改正后在新目录重跑。

```bash
./pcb ice --engine langgraph rebuild --plan --base "$(command -v python3)" \
  --ref "$D/ref" --reader "$D/reader" --talk "$D/talk.pdf" --geo "$PY" \
  --eda "$EDA" --kicad "$K" --objects "$D/objects/pcb44" \
  --masks "$D/masks/pcb44" "$D/graph-study"
```

除题面和帮助文字外，`./pcb ice` 的查询与复盘输出 JSON。返回码 0 表示所请求的检查、查找、计划或演练已经执行。检查用 `status` 区分 `REWORK` 与 `HOLD`，查找用 `REFERENCES`、`EVIDENCE` 或 `NO_HIT`。案例按上述分支单独返回结果。参数有误、文件被改动、工具失败和版本冲突时返回 2。`RETURN` 指向失败的节点。`release` 始终为 `BLOCKED`。本地摘要仅用于检出工作副本变化，不能充当数字签名或独立工程师签核。
