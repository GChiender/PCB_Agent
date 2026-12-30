# Portguard · 接口分路与 DRC 复核

[OrangeCrab 单页对比](../notes/Blind6/index.html) 首先展示第八稿，按同一比例对照原版和第七稿。第七稿及更早版本的逐项复盘和下载入口保留在下方。主表使用 KiCad 9.0.9 严格规则，原档直开与兼容试验单列。只读回放不执行 CAD，不自动布线，不调用语言模型。原版和盲测稿都已封卷，禁止把本页、配置或复盘引脚表用于未交卷的独立盲测。

## 从 PCB Agent 运行

需要 Python 3.12 或更新版本。独立虚拟环境可运行 `python -m pip install -r portguard/requirements.txt`。从仓库根运行下列命令，Windows 可将 `./pcb` 换成 `python pcb`。

```sh
./pcb ports drc
./pcb ports replay --net GND
./pcb ports replay --net RAM_D3
./pcb ports lessons --find 直线
./pcb ports lessons --find 主线宽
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

默认 `drc` 和 `replay` 复核第八稿。与第七稿相比，45 个网络的 140 处手算改动包括 139 处整段居中和 1 处支路中段拉直。手工表由同一位 Windows 设计者填写，程序只负责抄录明确的几何数值。对照原稿时，先用同名网络核实功能和宽度分布。局部对照只按同网、同层、端点唯一且坐标相同的区段匹配。分叉、同坐标多焊盘或同名多中心分别标注。布线总长按每段中心线长度求和，不作传播延迟。

`replay` 的 `previous` 为第七稿，`current`、`refilled` 为第八稿保存和重铺稿。两份共复算 340 项逐网判断和 100 次原生断开记录。另将旧支路按手工表合组，比较移除每个组前后的焊盘分区。每版覆盖 3,609 组。原 512 个孔槽均保留。两次严格 DRC 各报 502 错、3 警、0 未连，复核实际下载工程报 504 错、3 警、0 未连。物理测量 699 组孔铜不足与上一稿逐对相同。不可制造或上电。

`focus.center_review` 按第七稿的区段编号列出实测净距、中心连线余量、局部铺铜规则、同网接点和折弯。中心连线按该段最大宽度进行静态复核，未考虑改动后的重铺结果。多档线宽、回流敏感处、差分对、端点未确定时绝不凭几何净空改线。中心对齐和净距分别判断。`focus.width_review` 的线宽单位为 mm，每行依次为宽度、段数、总长。主档取累计长度最长的宽度，平局或未布线为未知。差异提示复核，不是选宽依据。DDR 对照详见 `focus.memory.physical`，按 U4 球位重新分组，`class_estimate` 单列网类估计值，图上长度不含过孔和封装时延。

### 历史版本

`drc --seventh` 和 `replay --seventh` 复核第七稿。四个 U3 接地焊盘与过孔 v6 的中心在两个坐标轴上各相距 0.25 mm。第六稿左边两支各有两次折弯，改为单段 45° 线后每支从 0.41213 mm 缩至 0.35355 mm。左侧 0.089 mm 和右侧 0.124 mm 线宽保持原值。其余 3,279 段、孔槽、焊盘、布局和工程规则保留。

保存稿报 500 错、3 警、0 未连，重铺稿报 499 错、3 警、0 未连，浏览器下载后复核报 501 错、3 警、0 未连。三份 PCB 和工程规则的字节相同，报告中的孔到铜条数分别是 202、201 和 203。独立几何测量仍有 699 组孔铜超限。仅两组值改变，0.2244022 mm 变为 0.2242628 mm，均小于 0.25 mm。孔壁到固定焊盘边仅 0.15391 mm。不能因偏心量归零或原版也这样画就判定满足间距。

`replay --seventh` 返回 `current`、`refilled`、`previous`，分别对应第七稿、重铺和第六稿。`fanout` 给出每支的几何与风险，`nearby` 只统计 U3 下四个 GND 焊盘正中有同网孔的 15 处组合。不同接法不能按最近距离重连。每次移除一件铜对象并比较焊盘分组，除两支合段外，其他 3,755 项结果一致。新单段断开与原中段断开的影响相同。每个版本各 170 网和 57 次 KiCad 断开记录，原始报告与几何测量分开判断。

`drc --sixth` 校验整页及测量摘要，核对严格、重铺和原档的区别，再用 LangGraph 复算 441 个过孔的处理和各项结果。F001–F511 对应第五稿，S001–S504 对应保存的第六稿，Z001–Z505 对应独立重铺。以原生报告次序编号，可在页面链接尾部加 `#drc-F468` 打开一条记录。相同标记按类型、级别、描述、坐标和对象说明逐一配对。未列出不代表解决。等距孔对保存双向测量，不能用首个显示层推断报错层。

第六稿保存稿严格报告 501 错、3 警、0 未连，重铺副本 502 错、3 警、0 未连。第五稿的 511 项中，131 条孔环和 1 条装配重叠已解决。全量逐孔测量另查到 114 个已补足的铜环。仍有 196 个环宽不足和 699 组孔到异网铜距离不足。报告按类型限量，物理问题数量和报告净减少量不能混用。不要用兼容试算替代正常规则。

`replay --sixth` 将第六稿放在 `current`，同稿重铺放在 `refilled`，第五稿放在 `previous`。本轮两份各 170 网，合计 `revision_runs=340`。各 57 次原生断开记录，合计 `revision_trials=114`。当前报告和第五稿比较证据一并复核。即使 `focus.current.route_action=KEEP`，也仅表示可保留 VBATT 分路，整板结论仍为 `BLOCK`。指定 `--net` 只改变聚焦输出。另存完整网页后可把路径作为 `replay` 的位置参数。

`replay --fifth` 保留[第五稿分路对照](../notes/Blind6/index.html#vbatt)的四版复算，包括第三稿、原版、第五稿与第五稿重铺，共 680 次判定与 244 次断开记录。`--historical` 只核对最初封卷两版，共 340 次判定与 129 次断开记录。四个历史版本开关互斥。第五至七稿从当前版本校验过的整页提取历史数据。`--historical` 单独校验封卷证据块。`--seventh` 不能直接读旧七稿 HTML。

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

下面的首例为原版和本次 RAM_D3 的 [线宽, 长度]，把每档实际走过的距离相加。第二例只是均匀铜截面下的假设输入，ρ 为 Ω·mm²/m，铜厚为 µm，电流为 A。预期得到 26.25 方、13.125 mV。如不计算压降，三个参数全部填 null。`claim` 缺省保持待核，`geometry` 只核几何，`electrical` 会指出输入不足，不能据此批准阻抗、温升或载流。完整公开输入见 [测试](../tests/ports/test_sweep.py)。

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

逐段复核读取 `v8Allow`。这里记录按焊盘原始图元、每对网络的间距要求和局部约束复算的结果。原版 GND 的 t463 靠近 U9.19，离散轮廓估算为 0.090927 mm，圆头复算只有 0.088237 mm，低于 0.0889 mm。原版 t145 实测为 0.088901 mm，满足两侧的 0.0889 mm。两例均作数值回归。外部输入只有多边形近似时，`spacing` 返回待核。有原生报错时，`LOCAL_CLEARANCE` 仍会拦截，避免误信轮廓近似值。无独立规则证据的 `span` 沿用 0.089 mm 的保守铜距筛查。

```bash
printf '%s\n' '{"kind":"spacing","gap":0.088237155,"limits":[0.0889,0.0889],"basis":"primitive","native_error":true}' | ./pcb ports lessons --check
```

`limits` 填双方适用的最小间距，可加第三项局部最小间距。只支持本例这种按最大值决策的约束。`edge_growth` 是单侧加宽量，单位为 mm，默认零。不能把限值当目标宽度，不要用工程预设线宽替代网类间距。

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
