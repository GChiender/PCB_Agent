# IceCube 正误决策树

打开[离线页](index.html)，默认进入 C035。也可按工序查看[可搜索的文字索引](CATALOG.md)与[完整步骤](../guide.md)。只有交卷后的审图人可以使用这份资料。若拿到压缩包，先完整解压，再打开 `cases/index.html`。本地链接可离线查证。带箭头的外部链接需要联网，设计包链接可能直接下载大文件。

## 如何复盘一次返修

搜索 `ME99.3`，对照 R5 的 `TSC05_TD1N`。若上一版只检查线段相交，选中红色的错误情景，依下方说明把有电气连接的镀孔和槽端子纳入绕障。只重算这一对，保持两端、线宽和其他线对不变。重测线与焊盘的实际间隙。选“仍不符合”会退回，选“与参考相符”可提交人工复核。缺原件或测量就选“证据不足”。

局部净距从 0.012565 mm 增至 0.582702 mm。整组高速线与这类端子的保守下界为 0.102083 mm。复核时同时读[重算前](../evidence/gaps5.json)、[局部修订](../evidence/repair.json)与[重算后](../evidence/gaps6.json)。这些值只适用于本板和相应版本。

- **正误决策树** 可按工序、错误现象、修复动作、测量对象和来源卡查找。每例都保留原错误、成因、正确动作、修复、复测、边界和依据。每例主动关联两项，另列反向引用。
- **版本复盘** 用整板检查结果选取对应案例。相邻版本的计数相同也会分别保留。R12 的 621 条报告仍需核实真实钻深和压合条件。图表中每次下降都需按原始检查类型解释。
- **误检复盘** 保留两个检索入口曾经排错首位的 13 道题，每题附原首条、目标排名、误判线索与建议重查词。点击重查会回到页内关键词搜索。页内搜索无需 SQLite 和语言模型，排序与命令行可能不同。复查提示不回写评分。
- **导出本次记录** 保存当前案例的判断和复测顺序。页面只在当前标签页内存中保留操作，刷新前请导出。没有操作时导出的文件只含资料。程序拒绝将空白记录解释为已经复测。

## 从命令行查询

以下从完整仓库根执行。下载的资料包只提供阅读材料。Obsidian 版索引使用本机绝对链接，应在已安装完整资料的工作站上生成，导出后保留原稿。`C035-E` 指错误情景，`C035-C` 指正确做法。输入任一编号都返回成对内容。`ICE35` 可反查原学习卡对应的案例。`--index` 可选，不指定时现场重建内存全文索引。建立索引要使用新路径。

```bash
./pcb ice cases list
./pcb ice cases show C035
./pcb ice cases find 'ME99.3'
./pcb ice cases find 'C077-E'
./pcb ice cases find '自动挂载'
./pcb ice cases build new-cases.sqlite
./pcb ice cases find 'V1077872' --index new-cases.sqlite
./pcb ice cases walk C035 wrong
./pcb ice cases walk C035 wrong --retest failed
./pcb ice --engine langgraph cases walk C035 wrong --retest matched
./pcb ice cases walk C035 right
./pcb ice cases walk C035 unknown
./pcb ice cases verify S44-C035-review.json
./pcb ice cases replay --through 9
./pcb ice cases misses
python3 -m ice44.cases.assess --engine python
python3 -m ice44.cases.assess --engine langgraph
python3 -m ice44.cases.render new-reader.html
python3 -m ice44.cases.catalogue new-catalog.md
python3 -m ice44.cases.catalogue --obsidian new-vault-note.md
```

`verify` 重算导出文件中的每次判断，逐项核对案例、分支、复测顺序和来源。它能拦截错误的转移与伪造的放行字段，无法证明填写者确实完成测量。`REWORK` 退回，`HOLD` 等待证据，`REVIEW` 只表示进入复核。任何状态都保留 `release=BLOCKED` 和 `signoff=false`。

## 证据与检索成绩

[案例数据](scenarios.json)中的 100 组分为三类。21 组实测问题的依据来自本次绘图、读取、交接或恢复中出现的现象。9 组对照试验含故意破坏的副本和边界试验。70 组易错推断描述可能出现的误判。错误分支是用于教学的概括，不能推断原厂图纸出现过对应故障。第 1–89 组关联冻结学习卡，第 90–100 组补充工程交接、匿名网、恢复和检索。合计 315 处引用，包含重复使用的证据。

[运行记录](../evidence/cases.json)保存两套执行器对同一批 500 条路径的核对和逐题排名。[界面检查](../evidence/case_reader.json)覆盖 12 种宽度。用每条原文的正、误、修复、复测四个字段回查，400 次均找回同一对，说明索引可回读。换成问题后结果如下。

| 题集 | 数量 | 全文首位 / 前三 | 工作站混合首位 / 前三 |
| --- | ---: | ---: | ---: |
| [调试题](questions.json) | 48 | 45 / 48 | 47 / 48 |
| [另留的题](reserve.json) | 24 | 14 / 17 | 15 / 19 |

两组目标案例没有重复。调试题在扩展工程同义词前，全文首位 36 道，前三 42 道。另留题由同一工作流程编写，未用来调本次排序，现已公开。复查时应另出新题。案例检索、原学习库检索、独立画板考试和实板性能要分别评估。本次没有修改原学习库成绩。

所有检查均为工程练习。需继续获取材料、逐层厚度、孔加工与装配数据，完成 SI/PI 分析、独立复核及首板验证。禁止以任何一条匹配记录作为生产许可。
