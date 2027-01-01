# Portguard · 接口分路与 DRC 复核

[OrangeCrab 单页对比](../notes/Blind6/index.html) 首先展示第十稿的固定走线修订，按原版、第九稿、第十稿及修订稿核对 DRC。第八稿及更早版本的逐项复盘和下载入口保留在下方。主表使用 KiCad 9.0.9 严格规则，原档直开与兼容试验单列。只读回放不执行 CAD，不自动布线，不调用语言模型。原版和盲测稿都已封卷，禁止把本页、配置或复盘引脚表用于未交卷的独立盲测。

## 从 PCB Agent 运行

需要 Python 3.12 或更新版本。独立虚拟环境可运行 `python -m pip install -r portguard/requirements.txt`。从仓库根运行下列命令，Windows 可将 `./pcb` 换成 `python pcb`。

```sh
./pcb ports repair
./pcb ports repair --item T369
./pcb ports study --net RAM_D3
./pcb ports study --net RAM_CKE
./pcb ports lessons --find 峰
./pcb ports drc
./pcb ports replay --net GND
./pcb ports replay --net RAM_D3
./pcb ports lessons --find 直线
./pcb ports lessons --find 主线宽
./pcb ports replay --net RAM_CKE
./pcb ports lessons --find 折返
./pcb ports drc --eighth
./pcb ports replay --eighth --net RAM_D3
./pcb ports drc --seventh
./pcb ports replay --seventh --net GND
./pcb ports drc --sixth
./pcb ports replay --sixth --net VBATT
./pcb ports drc --item F468
./pcb ports drc --item S001
./pcb ports replay --net VBATT
./pcb ports replay --net PUSB_VBUS
./pcb ports replay --fifth --net VBATT
./pcb ports replay --historical --net VBATT
python -m unittest discover -s tests/ports -v
```

默认 `drc` 和 `replay` 复核第九稿。仅供审图，整板返回 3。用 `replay --net RAM_CKE` 查看第 380 区段，`replay --net RAM_CK+` 查看差分线，`replay --net RAM_D3` 查看物理分组和投影。历史版本用显式开关。各命令检查单页版本与所用证据块，失配时返回 2。

### 固定走线修复与逐项复核

[四版对照](../notes/Blind6/index.html#ocFix) · [过孔与孔铜明细](../notes/Blind6/index.html#fxLedger) · [按版查询原生标记](../notes/Blind6/index.html#fxArchive)

在 PCB Agent 根目录运行 `./pcb ports repair`。用 `./pcb ports repair --item T369` 查看相邻过孔反向测量的例子，`--item N001` 查看 J5 外框闭合后显出的冲突。Windows 可将 `./pcb` 换为 `python pcb`。原报告编号为 O、A、T、R 加三位序号，分别对应原版、第九稿、第十稿、修订稿。命令行按第十稿 T001 至 T640 及新增可检查位置 N001 至 N010 查询。其他编号可在同页的分版报告中查阅。

工作流先验证板和规则，再检查四份独立原生记录，复核所有孔环、钻边、端子、装配外框与丝印，最后按被测对象和测量方向关联报告。整板仍有未解决的问题，返回 3 且 `production=false`。无效输入或证据不一致返回 2。这个入口只读，不运行 KiCad。旧稿的 `compare`、`study`、`drc` 和 `replay` 各自保留原来的证据范围。

- **同一份规则**　KiCad 9.0.9 重载原版为 591 错 56 警，九稿 502 错 6 警，十稿 587 错 53 警，修订稿 502 错 5 警，均零未连。修订稿保存时为 500 错 5 警。孔距标记数会变化。原版以 r0.2.1 发布源清旧填充缓存后重铺，区别于早期兼容版。
- **逐项归属**　原版有 447 条报告项能直接对应，33 条同孔、同网、同层但线段不同，155 条仅几何对应，5 条没有对应问题。修前 640 项中 186 项修复、84 项恢复端子属性、370 项仍受限。J5 断口外延闭合后重现九稿已有的 10 组装配冲突，单独计数。相邻过孔必须区分铜边与孔壁的方向。
- **固定项**　4,131 段铜线、512 个孔槽、163 个器件位置和焊盘铜形均保持。逐个核对 441 个过孔后，只增大 247 个过孔的外圈铜。用最终外径重算净距，单孔试算仅供比较。未改孔中心、钻径、层对和严格规则。孔环不足仍有 194 处。745 组有向孔铜欠距的对象和距离都没变。
- **仍需核对**　剩余的装配、孔铜、板边以及单层接入过孔问题无法仅凭当前记录放行。J1 和 J2 的端子分类修正没有增加物理铜距。库关联通过也不证明 USB 座、电池座和 LED 的实物焊接适配。未验证加工公差、贴装、阻抗、完整时序和上电功能。

新增规则编号为 `EDGE_INTENT`、`MARKER_PROOF`、`BODY_GUARD`、`INK_GUARD`、`REPAIR_LOCK`。用 `./pcb ports lessons --find EDGE_INTENT` 检索。正反例包括误把内排镀孔标作半孔、第一轮放大丝印后出现开窗冲突，以及双孔同时扩环后的净距复核。新检查只用于封卷后的可追溯复核。

### 第十稿与两份参照逐网复盘

[三版同尺度对比](../notes/Blind6/index.html#ocTen) · [逐网查阅](../notes/Blind6/index.html#ocTenDirectory) · [原生 DRC](../notes/Blind6/index.html#ocTenRiskBlock)

在 PCB Agent 根目录运行 `./pcb ports compare`。加 `--net RAM_A4` 可看第七个 U 形弯，加 `--net VBATT` 可查分路与线宽。Windows 用 `python pcb ports compare --net RAM_A4`。这个入口会回读封存记录，复算三版共 170 网的线宽、折点、直线重合量、几何配长偏差和同孔距离。返回 3 表示有阻断项，返回 2 表示资料无效或网名不存在。不会改板、调用布线器或启动 KiCad。未指定版本的旧 `replay`、`drc` 仍保持第九稿语义。临摹记录继续用 `study`。

本轮以 [OrangeCrab r0.2.1 发布源](https://github.com/orangecrab-fpga/orangecrab-hardware/tree/c511d569fe2af39467041f888bc231020f40c6ac/hardware/orangecrab_r0.2.1) 的清线副本为输入。保留 163 个封装、441 个过孔与 71 个焊盘孔槽。各组在独立上下文中手选层、端点、线宽及每个弯的尺寸。工作站按手写指令逐笔录入，核实 4,131 段后封存。原板是已研读对象，本次不计入未见题成绩。封存后才引入参照几何。界面中，选定网络后可用“同孔对照”放大三版共同坐标。重合长度按同网、同层、共线区间取交集，内部分段不会重复得分。

- 走线按线段中心线长度累计。折点和换宽只统计同层恰有两段共端点之处。DDR 的测量止于芯片接收球，重复投影只计一次。原版 A6 有 0.225 mm 共线重叠，第九稿 D0 同孔相差 1 nm，BA1 的端点在焊盘内偏离中心 0.05 mm。孔筒、封装、传播延迟与实测时序另验。
- 线孔距离按走线铜边至异网钻孔壁测量。原版、第九稿和第十稿在 0.25 mm 以下的组合分别为 739、242 和 273，按网络、层和实物孔去重。772 个共同观察位置按三版并集取值。垂直过孔另按实际外径画出。标记总数会受 KiCad 同类报告计数和选取影响。
- 同一 KiCad 9.0.9 规则和封装库快照下，重载时原版为 591 错、56 警，第九稿为 502 错、6 警，第十稿为 587 错、53 警，均零未连。第十稿未通过严格 DRC。历史章节的兼容修订版调整过连接器属性和地铜优先级，第九稿另有 245 个过孔的外径变化。原始孔环、孔距和制造风险不得用“连通”替代签核。

[本次检查代码](readback_checks.py)以 `lessons --check` 接收以下四类输入。与历史 52 条共 58 组正反例。每组可用 `lessons --find` 按编号查询。不传必要的实测字段、传入重复键或单位错误时，请先核对输入。

| 检查 | 判据 | 经验编号 |
| --- | --- | --- |
| `pad_window` | 同时核对网络铜距、局部规则和开窗，FID2 附近的净距由 0.1645 增至 0.4745 mm | `LOCAL_MASK` |
| `tune_receipt` | 逐一核对手定峰数与实画峰数，并分别比较同组两根参考线 | `CREST_COUNT`、`ENDPOINT_BUDGET` |
| `island_receipt` | 分别量保存和独立重载后的连通分量。3.3 V 的两块铜须有实测通路 | `ISLAND_BRIDGE` |
| `drill_change` | 不用最差一项的改善掩盖邻孔退化，分开报告变差量与剩余欠距 | `DRILL_REGRESSION`、`DRILL_RESIDUAL` |

例如下列 FID2 反例应返回 3。将 gap 改为 0.4745 后本项返回 0，范围仅为所给窗口。

```sh
echo '{"kind":"pad_window","gap":0.1645,"clearance":0.0889,"pad":0.375,"opening":0.375}' | ./pcb ports lessons --check
```

### 封卷后如何照着原版练习

在[同页的原版临摹区](../notes/Blind6/index.html#ocLab)选网络。先从芯片球位和电路功能确认参照对象，展开「逐峰复算补长」或「端点与间距复算」。遇到折返，先量原线，再在图上对照拉直、等高或改变峰序的后果。图中的虚线只用于量距。历史设计稿和学习副本各自保留。

`study` 读取已冻结的教学记录。三次练习均用 Greg Davill 的 [OrangeCrab r0.2.1](https://github.com/orangecrab-fpga/orangecrab-hardware/tree/c511d569fe2af39467041f888bc231020f40c6ac/hardware/orangecrab_r0.2.1) 作参照，借助程序在隔离副本上落笔。第一遍按功能组记录坐标，第二遍按端点反向累计，第三遍用手算参数重建 10 个网的 406 段，并按量得的斜率与长度复现其余 6,874 段。禁止把学习记录用于独立盲测。命令不写板、不调用布线器、不重新运行 KiCad。

- `rounds[].trace` 保留 3 轮各 9 个操作节点。先锁定原版和清线题面，临摹后逐网核对。坐标、层、宽、条数或保护对象不符时，保留差异并停止。通过核对后在学习目录内单独落板，再由 KiCad 回读、按严格规则跑 DRC、复算异网孔铜欠距并封存。
- `focus.operations` 覆盖所选网络的同层同宽区段。符号段号引用同页 `v8Data.scene.tracks.O`，从 1 开始，负号表示反向。角点坐标和 `width` 用 nm，长度和间距用 mm。间距字段按余量、净距、适用限值、邻网号、对象号排列。对象号留空表示只知下界。直线假设仅改变所测区段，未验证完整拓扑、参考面及耦合。
- `trials` 分别返回原形、同层邻线净距、配长的判断。D3 六峰倒序后长度不变，最窄边距降到 0.080497 mm，低于 0.089 mm。取平均峰高后这两项数值筛查仍可通过，但原形有变化。参照[作者的说明](https://github.com/orangecrab-fpga/orangecrab-hardware/issues/46#issuecomment-947533468)和[折返串扰研究](https://doi.org/10.1109/96.475270)区分几何长度和传输时间。不能据此推出每一峰的唯一意图或实际时延。
- `ground` 对照 [Micron 1 Gb ×16 图 7](https://mm.digikey.com/Volume0/opasdata/d220001/medias/docus/6538/557_MT41K64M16TW_Datasheet.pdf#page=18)，保留未分网的 U4.G8。D3 要按低字节 F3/G3 确认选通，不可套用网名。组内长度按 [Lattice 表 16.1](https://www.latticesemi.com/api/document/download?id=50482#page=30) 筛查，止于接收点。未纳入封装、过孔延迟或端接支线。掩码仍需查控制器实现。
- `study` 校验页面和记录摘要，LangGraph 重新核对每段归属、实际折点、字节和配长。三次均复现 7,280 个铜段，严格 DRC 依次为 506、507、510 错，各 8 警、0 未连。仅孔到铜的标记数有变化。四份板各有 1,684 对异网孔铜欠距。整板预期返回 3（`BLOCK`）。输入错误返回 2，独立规则检查的 `REVIEW` 返回 4。均无生产授权。

#### 同一对象的间距变化

`objects` 与 `focus.operations[].comparison` 使用相同板层、线宽和规则，对照 731 个带弯区段的原中心线与首尾直线。先按空间范围筛选，再比较每个对象的前后净距。169,160 次局部比较含板边，同一对象可能出现在多个区段。逐项清单仅存任一情况下有欠距的 6,260 条记录。

只比较实体铜、铺铜、孔、板边这四类中最差的负余量，会得到 350 个恶化区段。按对象编号核对后，还有 7 个区段加重了原欠距。合计 357 个，含新增欠距的 331 个与加重原欠距的 167 个可重叠。几何值取到 0.000000001 mm，包含不足 1 nm 的微小差异。这些数字用于核对文件，无法表征加工精度。

`./pcb ports study --net FPGA_RESET` 可查 t653 所在的两段。至 v143 的间距增大，同时至 v53、v224 的欠距加重。`P1.35V` 的 t6319 是另一种情形，至 v200 仍欠距但有所改善。独立使用 `lessons --check` 时，`object_delta` 按 `kind` 与 `object` 配对，同一行提供 `net`、`limit`、`original` 与 `trial`，距离用 mm。新增或加重返回 3，仍有旧欠距或没有对象可核返回 4。通过只适用于所给对象。

### 从临摹复用六组经验

在第九稿的 46 对正反例上保留原有条目，并新增 `BYTE_ANCHOR`、`KEEP_DELAY`、`FOLD_NEIGHBOR`、`X16_RETURN`、`MASK_REVIEW` 和 `NEW_OBJECT`。可经 `lessons --check` 检查新的观测值。前两条命令演示正常地球和漏接地球，后两条演示 DQ3 原长度及拉直后的反例。预期退出码依次为 0、3、0、3。

```sh
echo '{"kind":"x16_return","ball":"P9","assigned":"GND","contacts":["GND"]}' | ./pcb ports lessons --check
echo '{"kind":"x16_return","ball":"G8","assigned":"","contacts":[]}' | ./pcb ports lessons --check
echo '{"kind":"x16_lane","ball":"F8","net":"RAM_D3","reference":["F3","G3"],"length":15.350080842,"partners":[15.395239316,15.350054692]}' | ./pcb ports lessons --check
echo '{"kind":"x16_lane","ball":"F8","net":"RAM_D3","reference":["F3","G3"],"length":10.487616434,"partners":[15.395239316,15.350054692]}' | ./pcb ports lessons --check
```

`x16_return` 只查分网和顶层接触，`x16_lane` 只适用于本版主料和已知映射。两条端点长度与 `reference` 顺序一致。`fold_window` 的坐标、宽度和间距为整数 nm，仅检查提供的同层异网走线，不包含焊盘或孔。缺邻线返回待复核。输入示例见 [test_apprentice.py](../tests/ports/test_apprentice.py)。

### 第九稿线宽与折返

以第八稿为底稿，对主线宽按累计长度小于原版的 143 网逐一复核。134 网改宽，9 网整体保留。手算表指定 2,071 个原段，其中 13 段在原线内增加 14 个严格共线的换宽点。锁定元件、512 个孔槽、894 个区段、2,222 个折点和换层顺序。未改孔、未移动中心线、未自动布线。原稿用于理解分组和核对结果，各处选宽用第八稿净距和制造说明推导。当前主宽有 52 网与原版相同，72 网增宽后仍较窄，17 网主宽不变，2 网高于原版。

- `focus.width_review.sections` 中的 `indexes` 按九稿物理行进顺序列出段号。人写的说明和 `centre_near` 使用八稿段号，`centre_revision=8` 和 `track_map` 给出旧直连试算及其九稿走线映射。试算使用八稿的焊盘中心。实际路径与端点直距之差另列在 `intent.excess`。只把对应的芯片间路径纳入长度预算。折返会改变耦合，几何长度不能代替传播延时。
- `focus.width_review.meander` 对 CKE 和原版 D3 单独标出一排蛇形的首尾。按该版本已有铜段求弧长，减去同高两点间的跨度，保留区外路径并对照本版本实际球位的时钟或选通信号。CKE 原版的 5 峰增加 2.634 mm，第八、九稿按第一臂与末臂同高处截取 4 峰，均增加 6.314 mm。原版 D3 的 6 峰增加 4.862 mm。各版本测量范围不同。相邻 U 弯会共用一臂，逐弯增量不能累加，整段端点差也不代表局部增量。假设拉平只做长度对照，未判断直线能否布通。
- `folds` 先合并同向共线段，再找反向臂。旧段号为 `a/b`，九稿对应段见 `ninth_ids`。145 组候选中 124 组铜边间隙变小。折返的作用只能依据端点、分组和障碍推断。使用 `paired.longest` 查看最长单对图元，`paired.continuous` 给连续平行投影，最终两列是九稿段号列表，`eighth_ids` 是对应旧段。RAM_CK 的连续长度保持 6.2084 mm，最长单对图元变为 4.2002 mm。
- `reference_projection` 以 mm 依次给出 L1、L3、L6 总长、在规定铺铜上有投影的长度、其中宽 0.121 mm 的总长和其投影有铜长度。L1 对 L2 地，L6 对 L5 地，L3 取 L2 地和 L4 电源铺铜的交集。其余层列入 `reference_check.other_layers`。缺失部分列入 `reference_check.gaps`，每行是九稿段号与未覆盖长度。旧 DDR 参考面测量保存在 `focus.memory.eighth_outside`。标称截面、参考面投影与实物阻抗分别判断。未测介电参数、封装延时、负载、温升或眼图。
- `previous` 是八稿，`current`、`refilled` 是九稿保存和重铺，各 170 网、50 次原生断开试验，各另查 3,609 组虚拟移除。1 号机 KiCad 9.0.9 保存、重铺、下载复测各为 500、504、498 错，均 3 警、0 未连。板文件摘要相同，变动只在孔铜标记数量。仍有 196 个孔环和 699 组孔铜欠距。不能据标记减少判定消缺，也不能投板。

### 第八稿对照

`drc --eighth` 和 `replay --eighth` 复核第八稿。与第七稿相比，45 个网络的 140 处手算改动包括 139 处整段居中和 1 处支路中段拉直。手工表由同一位 Windows 设计者填写，程序只负责抄录明确的几何数值。对照原稿时，先用同名网络核实功能和宽度分布。局部对照只按同网、同层、端点唯一且坐标相同的区段匹配。分叉、同坐标多焊盘或同名多中心分别标注。布线总长按每段中心线长度求和，不作传播延迟。

`replay --eighth` 的 `previous` 为第七稿，`current`、`refilled` 为第八稿保存和重铺稿。两份共复算 340 项逐网判断和 100 次原生断开记录。另将旧支路按手工表合组，比较移除每个组前后的焊盘分区。每版覆盖 3,609 组。原 512 个孔槽均保留。两次严格 DRC 各报 502 错、3 警、0 未连，复核实际下载工程报 504 错、3 警、0 未连。物理测量 699 组孔铜不足与上一稿逐对相同。不可制造或上电。

`focus.center_review` 按第七稿的区段编号列出实测净距、中心连线余量、局部铺铜规则、同网接点和折弯。中心连线按该段最大宽度进行静态复核，未考虑改动后的重铺结果。多档线宽、回流敏感处、差分对、端点未确定时绝不凭几何净空改线。中心对齐和净距分别判断。`focus.width_review` 的线宽单位为 mm，每行依次为宽度、段数、总长。主档取累计长度最长的宽度，平局或未布线为未知。差异提示复核，不是选宽依据。DDR 对照详见 `focus.memory.physical`，按 U4 球位重新分组，`class_estimate` 单列网类估计值，图上长度不含过孔和封装时延。

### 历史版本

`drc --seventh` 和 `replay --seventh` 复核第七稿。四个 U3 接地焊盘与过孔 v6 的中心在两个坐标轴上各相距 0.25 mm。第六稿左边两支各有两次折弯，改为单段 45° 线后每支从 0.41213 mm 缩至 0.35355 mm。左侧 0.089 mm 和右侧 0.124 mm 线宽保持原值。其余 3,279 段、孔槽、焊盘、布局和工程规则保留。

保存稿报 500 错、3 警、0 未连，重铺稿报 499 错、3 警、0 未连，浏览器下载后复核报 501 错、3 警、0 未连。三份 PCB 和工程规则的字节相同，报告中的孔到铜条数分别是 202、201 和 203。独立几何测量仍有 699 组孔铜超限。仅两组值改变，0.2244022 mm 变为 0.2242628 mm，均小于 0.25 mm。孔壁到固定焊盘边仅 0.15391 mm。不能因偏心量归零或原版也这样画就判定满足间距。

`replay --seventh` 返回 `current`、`refilled`、`previous`，分别对应第七稿、重铺和第六稿。`fanout` 给出每支的几何与风险，`nearby` 只统计 U3 下四个 GND 焊盘正中有同网孔的 15 处组合。不同接法不能按最近距离重连。每次移除一件铜对象并比较焊盘分组，除两支合段外，其他 3,755 项结果一致。新单段断开与原中段断开的影响相同。每个版本各 170 网和 57 次 KiCad 断开记录，原始报告与几何测量分开判断。

`drc --sixth` 校验整页及测量摘要，核对严格、重铺和原档的区别，再用 LangGraph 复算 441 个过孔的处理和各项结果。F001–F511 对应第五稿，S001–S504 对应保存的第六稿，Z001–Z505 对应独立重铺。以原生报告次序编号，可在页面链接尾部加 `#drc-F468` 打开一条记录。相同标记按类型、级别、描述、坐标和对象说明逐一配对。未列出不代表解决。等距孔对保存双向测量，不能用首个显示层推断报错层。

第六稿保存稿严格报告 501 错、3 警、0 未连，重铺副本 502 错、3 警、0 未连。第五稿的 511 项中，131 条孔环和 1 条装配重叠已解决。全量逐孔测量另查到 114 个已补足的铜环。仍有 196 个环宽不足和 699 组孔到异网铜距离不足。报告按类型限量，物理问题数量和报告净减少量不能混用。不要用兼容试算替代正常规则。

`replay --sixth` 将第六稿放在 `current`，同稿重铺放在 `refilled`，第五稿放在 `previous`。本轮两份各 170 网，合计 `revision_runs=340`。各 57 次原生断开记录，合计 `revision_trials=114`。当前报告和第五稿比较证据一并复核。即使 `focus.current.route_action=KEEP`，也仅表示可保留 VBATT 分路，整板结论仍为 `BLOCK`。指定 `--net` 只改变聚焦输出。另存完整网页后可把路径作为 `replay` 的位置参数。

`replay --fifth` 保留[第五稿分路对照](../notes/Blind6/index.html#vbatt)的四版复算，包括第三稿、原版、第五稿与第五稿重铺，共 680 次判定与 244 次断开记录。`--historical` 只核对最初封卷两版，共 340 次判定与 129 次断开记录。五个历史版本开关互斥。第五至八稿从当前版本校验过的整页提取历史数据。`--historical` 单独校验封卷证据块。`--seventh` 不能直接读旧七稿 HTML。

| 退出码 | 结果 | 接手动作 |
| --- | --- | --- |
| 0 | PASS | 当前筛查范围内通过，继续其余独立验证 |
| 2 | INVALID | 检查输入字段、版本和摘要，停止使用不匹配的材料 |
| 3 | BLOCK | 保留现场，核实硬性约束或整板 DRC |
| 4 | REVIEW | 补全资料并进行电气或人工复核 |

本版整板返回 3，所有结果均为 `production=false`。程序不会写板、改孔、重铺铜、生成走线或执行生产动作。标准输出为 JSON。输入配置错误和工程拦截分开处理。调用方要同时判断退出码和返回内容，不能只以进程正常结束推断通过。

## 对一组新测量运行决策图

`./pcb ports case` 从标准输入接收一个 JSON 对象。下例是合成的独立支路，命令 `./pcb ports case < portguard/example.json` 会返回 PASS。将 `shared` 改成 `[{"item":"t8","lost":["J1","J2"]}]` 会改走拦截路径。这里使用调用方提供的测量事实，不验证事实是否真来自一块板。未测项写入 `unknown`，并将 `complete` 置为 false。不得把未知项填成通过。

简单示例沿用基础图。包含 `inspection` 的记录进入详细图，要求列出 DRC 错误与警告、对象冲突、过孔环宽、孔距对、完全落入钻孔的线段、移除铺铜后的连通与专项测量。缺项、矛盾数据或重复引脚会阻止采用该版走线。`REWORK` 表示需退回，`HOLD` 表示依据不足，`OBSERVE` 只记录本次未授权修改的网络。图的输入是已测量对象，所有坐标和改线决定均由设计者给出。

- 长度和宽度均为 mm。`expected` 与 `pins` 分别是预期及实际的接口引脚，按连接器位号归组。`root` 是判定可达性的参照点集合，无电流方向假设。
- `cuts` 记录去除某接口同网焊盘区后失去连接的其他接口。`shared` 记录移除单段线或单一过孔后仍聚在同一失联分支的多个接口。`planes` 单列失去一整片铺铜后的依赖。绘图对象移除与物理断铜的影响可能不同。
- 信号按预期端点检查。独立分支不借其他接口焊盘，不允许单个共用线段同时截断多个接口。地与参考面、差分对、总线、开关节点和供电路径另行评估。对 VBATT、PUSB_VBUS 应用独立分路偏好属于本轮审查假设。
- 本次 VBATT 按原版同网峰值 0.200 mm 设练习上限。移除铺铜后从 U5.2 只到 J5.2，从 U5.3 只到 J1.1 的全部四个实体焊盘。两路不得共用线段或过孔。检查中心线时剔除整段落在钻孔内的绘图对象。总绘图长度仍计入所有段。历史全板宽线统计另用 0.250 mm，两个口径都不能作为通用载流规则。

## 线宽和层叠证据

下面的首例为原版和第八稿 RAM_D3 的 [线宽, 长度]，把每档实际走过的距离相加。第二例只是均匀铜截面下的假设输入，ρ 为 Ω·mm²/m，铜厚为 µm，电流为 A。预期得到 26.25 方、13.125 mV。如不计算压降，三个参数全部填 null。`claim` 缺省保持待核，`geometry` 只核几何，`electrical` 会指出输入不足，不能据此批准阻抗、温升或载流。完整公开输入见 [测试](../tests/ports/test_sweep.py)。

```sh
printf '%s\n' '{"kind":"profile","original":[[0.089,0.353553391],[0.121,14.996527452]],"observed":[[0.089,17.319996891]]}' | ./pcb ports lessons --check
printf '%s\n' '{"kind":"width","role":"supply","basis":"frozen","segments":[[0.4,9.5],[0.2,0.5]],"baseline":[0.4,0.2],"copper_um":35,"rho":0.0175,"amperes":1}' | ./pcb ports lessons --check
```

## 检查一条已画的焊盘到过孔引线

`./pcb ports lessons --check` 接收下例。坐标单位为 mm，按整数纳米比较。路径必须从焊盘中心按铜线次序到过孔中心。中心线偏差、端点偏差、折返和净距分别判断。直达线上的共线分段不算折弯。

```json
{"kind":"fanout","pad":[157.45,101.650001],"via":[157.7,101.900001],"points":[[157.45,101.650001],[157.7,101.900001]],"context":"open","copper_min":0.089,"copper_gap":0.15926279,"drill_min":0.25,"drill_gap":0.22426279}
```

上例是本次 U11 的实测。直线满足 `DIRECT_SPOKE`，孔距触发 `SPOKE_MARGIN`，整项返回 3。铜距筛查保守取本项目各网络类中最大的 0.089 mm，工程默认值 0.0889 mm。孔壁到铜按实际规则 0.25 mm。其他项目使用各自经核实的值。净距按实际铜宽计算，不能传入中心距。未知的间距填 `null`。只在已排除避障或等长等例外且明确直连意图时填 `open`。其他情况填 `keepout`、`length` 或 `unknown`，不据此要求拉直。判定器不生成路径。

## 第六稿测量入口

`./pcb ports drc --evaluate` 从标准输入读单个孔或封装的 JSON 实测记录。字段和输入反例见 `tests/ports/test_remedy.py`。单件最多返回待核对的 `PROPOSE` 或标称尺寸 `NOMINAL`。这些记录本身不能证明 CAD 文件已修改。规则、孔径、层数、封装或边界条件与已审模型不符时拒绝自动采用。

`./pcb ports drc --plan 目录` 只接受本题锁定的第五稿测量副本，需同时具备板、工程、SOT-563 库、几何快照和原生阻焊开窗记录。配置 `PORT_R5` 指向该目录才运行对应现场用例。按实际铜形核新接触，检查断开一件后的新旁路，即使零未连仍可拦截。外径 0.35 mm 只用于本题 0.15 mm 孔与 0.10 mm 环宽的候选。局部评估不能代替重铺、原生 DRC 和制造审查。

`tests/ports/probe_partitions.py` 接受两份同一设计的测量目录和新的 JSON 输出路径。比较移除单个走线段、过孔或填充铜对象后各物理焊盘的连通分组。复算不是对实际板施加故障，也不能代替 USB 供电和 VBATT 的 KiCad 独立断开记录。

## 让复核沿用上次的经验

八稿逐段复核读取 `v8Allow`。这里记录按焊盘原始图元、每对网络的间距要求和局部约束复算的结果。原版 GND 的 t463 靠近 U9.19，离散轮廓估算为 0.090927 mm，圆头复算只有 0.088237 mm，低于 0.0889 mm。原版 t145 实测为 0.088901 mm，满足两侧的 0.0889 mm。两例均作数值回归。外部输入只有多边形近似时，`spacing` 返回待核。有原生报错时，`LOCAL_CLEARANCE` 仍会拦截，避免误信轮廓近似值。无独立规则证据的 `span` 沿用 0.089 mm 的保守铜距筛查。

```bash
printf '%s\n' '{"kind":"spacing","gap":0.088237155,"limits":[0.0889,0.0889],"basis":"primitive","native_error":true}' | ./pcb ports lessons --check
```

`limits` 填双方适用的最小间距，可加第三项局部最小间距。只支持本例这种按最大值决策的约束。`edge_growth` 是单侧加宽量，单位为 mm，默认零。不能把限值当目标宽度，不要用工程预设线宽替代网类间距。

第九稿从 34 对增加至 46 对。新增路径与改宽权限、共用余量、折返桥接与耦合、标称截面与阻抗声明、缩颈和台阶、折返用途、孔口接触、参考面投影。原正反例保留。新测量通过 `lessons --check` 输入。以下三个示例依次检查折返、加宽余量用尽和参考面缺失，预期退出码 0、3、4。

```sh
echo '{"kind":"turn_context","path":1.1,"chord":0.3,"bends":2,"folds":1,"blockers":[],"length":1.1,"peers":[],"limit":null,"claim":"geometry","points_nm":[[0,0],[0,400000],[300000,400000],[300000,0]]}' | ./pcb ports lessons --check
echo '{"kind":"corridor","gap":0.121,"required":0.089,"before":[0.089,0.089],"after":[0.121,0.121]}' | ./pcb ports lessons --check
echo '{"kind":"plane","length":0.565686132,"covered":0}' | ./pcb ports lessons --check
```

固定走线按实测规则检查。决定加宽时，净距减去两侧各自增宽量的一半后必须仍有正余量。恰好到限时，`exhausted` 标出改宽拦截，`below_rule` 单独表示低于规则。这里未指定板厂加工公差。

第八稿在旧有 24 对正反例上增加 10 对，包括直线通道、实测净距、宽度冻结、选宽证据、物理字节配长、断开验证、铜环内接触、局部铺铜规则、主线宽变化和圆头焊盘净距。经验保存在本项目的 `portguard/experience.json`。每次运行从磁盘读版本，LangGraph 按指标选择保留、复核或拦截。它不改模型权重，也不会在后台采集聊天。独立盲测不得把此库、复盘材料或参考工程给答题者。

- `./pcb ports lessons --find 节距` 返回版本摘要、依据、正反例和修法。搜索 `v311` 可定位新旁路。多词按同时命中检索。默认 `replay` 检查连续区段、线宽、扇出和逐网分路，并复算第六稿的补铜、装配和逐项闭合。历史命令重放冻结时的判断。每个结果的 `production` 均为假。
- `case` 对多出口星形供电叠加线宽、断开、去铺铜和孔内短段的复核。按本网络已核准上限核对，未提供必要证据时不能凭偏好通过。线宽不能代替载流、温升或拓扑证据。`drc --evaluate` 和 `drc --plan` 保存相应经验的匹配结果。
- `lessons --check` 从标准输入读一个对象。支持 `span` 连续区段、`width` 同电流串联段、`profile` 线宽分布、`lane` 物理字节、`consequence` 分区变化、`fanout` 扇出、`design` 锁定与手算要求、`meander` 单排等形圆弯、`closure` 实际消缺条件和 `view` 定位校验。锁定场景 `design` 必须包含 `moved_drills`、`changed_drill_sizes`、`changed_via_spans`、`changed_pads`、`changed_tracks`、`moved_parts`、`weakened_rules`、`unassigned` 的非负计数，以及布尔值 `automatic`、`copied`、`early_reference`。缺少核对结果不能用零占位。合格只代表该项。示例为一排由直臂和相切圆弧组成的三个完整周期，单位 mm。输入容差只用于本次算例。转角、焊盘、邻线、延时和制造需另查。

```sh
echo '{"kind":"meander","heights":[0.73,0.73,0.73],"radii":[0.136,0.136,0.136],"width":0.127,"gap_min":0.127,"available":0.862,"extra":3.680,"extra_tolerance":0.003,"uniform_tolerance":0.008}' | ./pcb ports lessons --check
```

### 每次有新反馈或成对复测时

1. 维护者核实反馈范围、已做对的部分、失败原因和修法。归纳为可测的不利量，不能把单板尺寸直接定为全局上限。只录入已核实且可共享的内容。证据不足的放在本轮交接中待核，不将推测写成实测。
2. 检索同组指标并固定 `revision`。同一经验已覆盖时沿用原编号，复跑公开入口。新现象先跑失败示例，若缺测量字段，先按测试扩展白名单、采集与判定。`lessons --remember --expect <revision>` 是唯一增量写入口，从标准输入读取一条与检索结果中单条相同结构的 JSON。只追加到项目经验库，不改 PCB。
3. 每条包含唯一的 `id`、`group`、`metric`、`maximum`、`on_excess`（BLOCK 或 REVIEW）、`source`（preference、measurement 或 regression）、`keep`、`avoid`、`repair`，以及各带 `case` 和 `value` 的 `good` 与 `bad`。要求好例不超上限、反例超限并得到纠正动作。工作流重算已有正反例，核对版本后原子替换。顶层 `changed` 只标明文件是否改变。`effect_on_bad` 单独列出本条反例在其他指标取零时的新旧判断和是否改判。仅补充证据不能声称纠正行为，相同输入不重复记录。版本冲突、已发布记录缺失、冲突样例或未完成的写入均应先回读，禁止盲重发。
4. 用新进程验证原反例确实被拦下或转复核，邻近好例保留。复跑受影响的整板入口和测试。发布时核对经验库和测试，按已审条目数及其规范 JSON 摘要更新 `CORE_COUNT`、`CORE_SHA256`。对照 `test_experience.py` 可查更新、去重、保留旧例和版本冲突的测试。规则不能放宽原生 DRC，不能由程序擅自放行生产。

## 第五稿原件复算

在具备已核验输入的审查环境中，从代码根运行下列命令。摘要对应本次受控输入清单，使用其他数据需要重新核验来源。

```sh
python -m portguard recheck ../review-set.json --sha256 870ce5e988f37ea05c70b34ba260f8af7fdbf7008389bd4b3f77d661e5b16b47
```

`review-set.json` 绑定同级 `versions` 下的 `original`、`before`、`after` 和 `refilled` 四个目录。逐项核验板、工程规则、几何快照、严格 DRC 和回执、孔距、测量及原生断开记录。核对修订前后的手算点、铺铜与重铺副本，并按孔和异网对象的 UUID、层、间距逐对比较。没有本次受控原件时用 `replay --fifth`。复算复用已保存的 KiCad 回执，不能证明刚运行了 DRC。

`tests/ports/probe_split.py` 由 KiCad 9 的 Python 在内存中按同一物理焊盘逐一核实两条电源网。与下面的原生断开程序一样，参数依次是板、匹配快照和新的输出路径。配置 `PORT_RECHECK` 和 `PORT_RECHECK_SHA` 才执行第五稿现场回归。独立盲测禁止读这些数据。

## 历史封卷的原件核对

以下命令用于具备同一冻结版输入的审查环境。每侧工作目录都需要 `Check.kicad_pcb`、`Check.kicad_pro`、`DRC.json` 和 `DRC.proof.json`。在 KiCad 9 的 Python 中运行 `portguard/kicad_extract.py`，参数为只读板文件和一个尚不存在的 JSON 输出路径。只有原件、快照、严格 DRC 及其回执和已复核配置相符时，才能复算本次审查。不要为消除拒绝而替换摘要。

```sh
python -m portguard audit --policy portguard/orangecrab.json --current blind-full.json --current-dir standard-b --original reference-full.json --original-dir standard-o
```

历史命令 `audit` 从两份快照重新建立分层铜形接触图，逐网执行判断，返回完整 JSON。它核对原有严格 DRC 回执。正式入口按固定摘要确认本次配置。更换规则、变更引脚绑定或使用新板时需要独立复核配置与输入，当前入口不接受直接替换。仅导入新的几何快照不能证明 DRC 已重新执行。

单独的 `tests/ports/probe_kicad.py` 只适用于本版 91、107 号网络，按板文件、匹配的快照、新输出文件的顺序传参。它用独立 KiCad 进程在内存副本上逐件断开，不调用保存。现场测试读取 `PORT_BOARD`、`PORT_ORIGINAL`、`PORT_SNAPSHOT`、`PORT_REFERENCE`、`PORT_NATIVE` 和 `PORT_PRIOR_NATIVE`，分别对应两侧目录、几何快照与原生试验文件。未配置时跳过相应现场测试。其他测试使用合成铜形或页面内置记录。

`render.py` 仅用于从固定版本的旧页、测量结果与两份原生回执构建历史封卷单页。它先核对两版的所有走线、原有数据块及证据摘要，避免定位到别的版本。渲染不替代实测。

## 适用边界

本次规则检查不等于独立的电气隔离。共用铜段不能直接证明两个负载串联。峰值线宽不表示全路径承载能力。实际选宽和故障影响仍需电流、铜厚、温升、压降、保护电路、回流路径、阻抗或时序证据。设备未上电，未完成制造签核。
