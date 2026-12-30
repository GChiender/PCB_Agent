# Portguard · 接口分路审查

[OrangeCrab 单页对比](../notes/Blind6/index.html#vbatt) 可离线使用。左侧可切换第三稿、原版、第五稿的重铺副本，右侧固定为第五稿保存稿。默认突出 VBATT 去掉铺铜后的分路。单页保留历史盲测，并可定位四份 DRC 记录和下载这次保存的板与工程规则。原版和盲测稿都已封卷，禁止把本页、配置或复盘引脚表用于未交卷的独立盲测。

## 从 PCB Agent 运行

需要 Python 3.12 或更新版本。若环境未配齐，在独立虚拟环境中运行 `python -m pip install -r portguard/requirements.txt`。从仓库根执行下面的命令，Windows 可将 `./pcb` 换成 `python pcb`。

```sh
./pcb ports replay
./pcb ports replay --net VBATT
./pcb ports replay --net PUSB_VBUS
./pcb ports replay --historical --net VBATT
python -m unittest discover -s tests/ports -v
```

默认 `replay` 校验单页版本、两件 KiCad 文件、母板与改线范围，再用 LangGraph 逐网复算。前三版共 510 次判定、187 次断开记录。重铺副本单列 170 次判定、57 次断开记录。返回 `net_runs=680`、`trials=244`。只查看封卷时的两版请显式使用 `--historical`，对应 340 次判定、129 次断开。指定 `--net` 只聚焦输出，整板结论保持不变。另存单页时可以把 HTML 路径作为位置参数。重放不会启动 KiCad、执行页面脚本、复做物理断开或运行 DRC。

第五稿的 `focus.current.route_action=KEEP` 只表示可以保留 VBATT 的走线方案。严格 DRC 和固定孔位检查仍拦截它，结果为 `BLOCK`。重铺副本只用于检验，下载板是第五稿保存稿。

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

## 本轮原件复算

在具备已核验输入的审查环境中，从代码根运行下列命令。摘要对应本次受控输入清单，使用其他数据需要重新核验来源。

```sh
python -m portguard recheck ../review-set.json --sha256 870ce5e988f37ea05c70b34ba260f8af7fdbf7008389bd4b3f77d661e5b16b47
```

`review-set.json` 绑定同级 `versions` 下的 `original`、`before`、`after` 和 `refilled` 四个目录。逐项核验板、工程规则、几何快照、严格 DRC 和回执、孔距、测量及原生断开记录。核对修订前后的手算点、铺铜与重铺副本，并按孔和异网对象的 UUID、层、间距逐对比较。没有本次受控原件时用 `replay`。复算复用已保存的 KiCad 回执，不能证明刚运行了 DRC。

`tests/ports/probe_split.py` 由 KiCad 9 的 Python 在内存中按同一物理焊盘逐一核实两条电源网。与下面的原生断开程序一样，参数依次是板、匹配快照和新的输出路径。配置 `PORT_RECHECK` 和 `PORT_RECHECK_SHA` 才执行本轮现场回归。独立盲测禁止读这些数据。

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
