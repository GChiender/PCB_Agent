# Portguard · 接口分路审查

[OrangeCrab 单页对比](../notes/Blind6/index.html#ports) 内置了这批测量结果和可交互的执行路径。下载完整 HTML 即可离线使用。默认展示盲测稿 VBATT 的共用线段。原版和盲测稿都已封卷，禁止把本页、配置或复盘引脚表用于未交卷的独立盲测。

## 从 PCB Agent 运行

需要 Python 3.12 或更新版本。若环境未配齐，在独立虚拟环境中运行 `python -m pip install -r portguard/requirements.txt`。从仓库根执行下面的命令，Windows 可将 `./pcb` 换成 `python pcb`。

```sh
./pcb ports replay
./pcb ports replay --net VBATT
./pcb ports replay --net PUSB_VBUS
python -m unittest discover -s tests/ports -v
```

`replay` 仅解析封存的证据块，用真实 LangGraph 逐网重算，校验路径、判断、两侧的接口统计和历史断开试验的连通引脚。它不打开 KiCad，不执行页面脚本，不重新运行试验或 DRC。若工作区另存了页面，可把 HTML 路径作为其位置参数。指定网名只聚焦输出，整板结论保持不变。

| 退出码 | 结果 | 接手动作 |
| --- | --- | --- |
| 0 | PASS | 当前筛查范围内通过，继续其余独立验证 |
| 2 | INVALID | 检查输入字段、版本和摘要，停止使用不匹配的材料 |
| 3 | BLOCK | 保留现场，核实硬性约束或整板 DRC |
| 4 | REVIEW | 补全资料并进行电气或人工复核 |

本版整板返回 3，所有结果均为 `production=false`。程序不会写板、改孔、重铺铜、生成走线或执行生产动作。标准输出为 JSON。输入配置错误和工程拦截分开处理。调用方要同时判断退出码和返回内容，不能只以进程正常结束推断通过。

## 对一组新测量运行决策图

`./pcb ports case` 从标准输入接收一个 JSON 对象。下例是合成的独立支路，命令 `./pcb ports case < portguard/example.json` 会返回 PASS。将 `shared` 改成 `[{"item":"t8","lost":["J1","J2"]}]` 会改走拦截路径。这里使用调用方提供的测量事实，不验证事实是否真来自一块板。未测项写入 `unknown`，并将 `complete` 置为 false。不得把未知项填成通过。

- 长度和宽度均为 mm。`expected` 与 `pins` 分别是预期及实际的接口引脚，按连接器位号归组。`root` 是判定可达性的参照点集合，无电流方向假设。
- `cuts` 记录去除某接口同网焊盘区后失去连接的其他接口。`shared` 记录移除单段线或单一过孔后仍聚在同一失联分支的多个接口。`planes` 单列失去一整片铺铜后的依赖。绘图对象移除与物理断铜的影响可能不同。
- 信号按预期端点检查。独立分支不借其他接口焊盘，不允许单个共用线段同时截断多个接口。地与参考面、差分对、总线、开关节点和供电路径另行评估。对 VBATT、PUSB_VBUS 应用独立分路偏好属于本轮审查假设。
- `ref_max` 比较原版同网峰值。`min_mm` 和存在时的 `limit_mm` 才是线宽硬约束。页面以原版全板的 0.250 mm 做宽线统计。不得据此统一改细电源或参考地。

## 1 号机上的原件核对

以下命令用于具备同一冻结版输入的审查环境。每侧工作目录都需要 `Check.kicad_pcb`、`Check.kicad_pro`、`DRC.json` 和 `DRC.proof.json`。在 KiCad 9 的 Python 中运行 `portguard/kicad_extract.py`，参数为只读板文件和一个尚不存在的 JSON 输出路径。只有原件、快照、严格 DRC 及其回执和已复核配置相符时，才能复算本次审查。不要为消除拒绝而替换摘要。

```sh
python -m portguard audit --policy portguard/orangecrab.json --current blind-full.json --current-dir standard-b --original reference-full.json --original-dir standard-o
```

`audit` 从两份快照重新建立分层铜形接触图，逐网执行判断，返回完整 JSON。它核对原有严格 DRC 回执。正式入口按固定摘要确认本次配置。更换规则、变更引脚绑定或使用新板时需要独立复核配置与输入，当前入口不接受直接替换。仅导入新的几何快照不能证明 DRC 已重新执行。

单独的 `tests/ports/probe_kicad.py` 只适用于本版 91、107 号网络，按板文件、匹配的快照、新输出文件的顺序传参。它用独立 KiCad 进程在内存副本上逐件断开，不调用保存。现场测试读取 `PORT_BOARD`、`PORT_ORIGINAL`、`PORT_SNAPSHOT`、`PORT_REFERENCE`、`PORT_NATIVE` 和 `PORT_PRIOR_NATIVE`，分别对应两侧目录、几何快照与原生试验文件。未配置时跳过相应现场测试。其他测试使用合成铜形或页面内置记录。

`render.py` 仅用于从固定版本的旧页、测量结果与两份原生回执构建现有单页。它先核对两版的所有走线、原有数据块及证据摘要，避免定位到别的版本。渲染不替代实测。

## 适用边界

本次规则检查不等于独立的电气隔离。共用铜段不能直接证明两个负载串联。峰值线宽不表示全路径承载能力。实际选宽和故障影响仍需电流、铜厚、温升、压降、保护电路、回流路径、阻抗或时序证据。设备未上电，未完成制造签核。
