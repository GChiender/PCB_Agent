# 如何复核 S44

从仓库根运行。未见题只可交付 [PROMPT.md](PROMPT.md) 到没有本仓库及目标资料的独立会话。本文件、审图页、所有检索示例都含答案。以下步骤只供交卷后的复查。

## 不下载原件的检查

Python 3.10 以上，检索使用 SQLite FTS5。`replay` 重新量测、生成公开版，查验初始交卷的固定摘要，比较 R2 原生导出与端点、压缩日志和离线页的内容。缺失原件时只可复核已公开的证据。

```bash
python3 -m unittest discover -s tests -p 'test_ice44*.py'
python3 -m ice44.replay
python3 -m ice44.search find 'U1.EG113'
export D="$(mktemp -d)"
python3 -m ice44.search build "$D/study.sqlite"
python3 -m ice44.search find 'ME99.3' --index "$D/study.sqlite"
python3 -m ice44.view "$D/R2.html"
```

R2 回放的 `discrete_gap_mm` 是线、孔、焊盘等离散对象之间的最小净距，实测 0.24 mm。另按信号过孔的避空直径和盘径计算名义平面退让，(1.00 − 0.70) ÷ 2 = 0.15 mm。`minimum_gap_mm` 取两项的小值。没有据此推算实际蚀刻后的铜边距。

使用 [KiCad 9 PCB Editor](https://docs.kicad.org/9.0/en/pcbnew/pcbnew.html) 的 32 铜层上限无法保留本板，pcb-rnd 3.0.3 发行构建的内部层数也有限。这里使用隔离构建，`PCB_MAX_LAYER` 从 38 调为 96，并扩充显示色表。没有改变 DRC 算法。构建脚本用固定摘要验证 Ubuntu 的六个开发或运行包和一份上游源码。Linux x86_64 需有 Bash、curl、dpkg-deb、tar、bzip2、编译工具、make。可从第二个参数给出缓存目录。工具安装在新目录内，不触及系统设置。建议用只含英文和数字的短临时路径。

```bash
ice44/tools/build-wide "$D/eda"
export EDA="$D/eda/pcb44"
python3 -m ice44.replay --controls "$EDA" "$D/control"
python3 - <<'PY'
import os
from pathlib import Path
from ice44 import native
print(native.run(os.environ['EDA'],Path('ice44/output/S44.lht'),Path(os.environ['D'])/'native'))
PY
```

五组试验都应按 [controls.json](evidence/trials/controls.json) 各自的预期统计，不要把初稿故意保留的失败视作构建故障。R2 的板文件本身按字节复现。编辑器统计和执行时间随运行改变，另按实际形状、层序、网络和违规类别判断。

## 从同版原件重建

先取得 [sources.json](sources.json) 的 `package`、`spec` 和 `talk`，分别保存为 `$D/package.zip`、`$D/spec.pdf`、`$D/talk.pdf`。原始贡献的使用与再分发以相应权利条款为准。本仓库没有附上原板材料或衍生的整板图纸。只导出被选中的六个成员，加一份规格和一份讲义。

以这次工作台为例，Linux x86_64、g++ 11.4.0、Poppler 22.02.0 和 KiCad CLI 9.0.9。依赖包括 `pdftotext` 和能使用 SQLite FTS5 的 Python。记录用的两套 Python 分别是 3.14.7 / SQLite 3.53.2 和 3.12.14 / SQLite 3.53.4。前者创建逐网账本，后者运行几何模块，包括 Shapely 2.2.0、GEOS 3.14.1 和 Open CASCADE。SQLite 文件摘要对引擎、写入顺序和构建选项敏感。换版本后即使逻辑等价，也不能直接复用本轮证明。

每个完整编辑器进程实测峰值约 16 GiB。建议先串行运行。单次复算约需 20 GB 存放主要输出，另留原始资料、编译、过程文件、DRC 和系统所需空间。所有输出都用仓库之外的新目录。以下命令沿用上文的 `D` 和 `EDA`。

```bash
set -eu
python3.12 -m venv "$D/venv"
export PY="$D/venv/bin/python"
"$PY" -m pip install -r ice44/requirements-study.txt
"$PY" -m pip install --no-deps --require-hashes -r ice44/requirements-step.txt
git clone https://github.com/bernayigit/brd_parser.git "$D/reader"
git -C "$D/reader" checkout --detach f38fb8f48031eb78d654a78a79453e580b634f93
"$PY" -m ice44.bundle "$D/package.zip" "$D/spec.pdf" "$D/ref"
S44_OBSERVE=objects ice44/tools/build-wide "$D/objects" "$D/eda"
S44_OBSERVE=masks ice44/tools/build-wide "$D/masks" "$D/eda"
export B="$D/boards" K="$PWD/tools/kicad-cli"
"$K" version
python3 -m ice44.reconstruct --ref "$D/ref" --reader "$D/reader" \
  --talk "$D/talk.pdf" --geo "$PY" --eda "$EDA" --kicad "$K" \
  --objects "$D/objects/pcb44" --masks "$D/masks/pcb44" "$B" \
  >"$D/build.log" 2>&1
```

可先给 `reconstruct` 加 `--plan`，它只列出各步命令。执行时在新目录内依次调用 [重建脚本](reconstruct.py) 列出的模块，报错即停，不从旧文件补结果。完成后看 `$B/repeat.json`。比对范围在 [repeat.py](repeat.py)，已用[复算报告](evidence/repeat.json)记录 297 个可复现文件，19,771,496,743 字节。R5 的间距报告后来补了 `model` 字段，独立检查它的两个版本，未将该报告计入逐字节相同的文件。机器时间、工作目录和编辑器诊断中不稳定的字段不参与这项比较。

- `tools/read_smb.cpp` 和 `tools/read_fab.cpp` 为本版本编写，依赖 [brd_parser](https://github.com/bernayigit/brd_parser)。只接受指定摘要的 BRD。要从离线资料重建，应校验 `reader.tar` 的 SHA-256 为 `2c3896c88ff106081113c81b08694d369744e3dd739549777e5486992b80bc35`，使用其 `brd_parser` 子目录作为 `--reader`。程序同时核对源码树及许可证摘要。如果是 Git 工作树，还检查提交及源码修改。
- `r3f` 存放第一次通过对照的高速子集，`r4` 到 `r12` 存各版本原生图及回读。`SMB-R6.sqlite` 保存版图、图纸和物料的对照。`strict12/contacts.sqlite` 是省去未确认孔壁触点的接触图。`diagram`、`map`、`pll`、`power` 为四套 KiCad 分图。`body` 和 `glb` 为 R8 的贯穿开口模型。所有图纸均用于练习。
- `objects` 的编辑器在报告中标出对象 ID。`masks` 的编辑器探查实际生效的铜环与钻孔跨度。普通构建、标记构建和探查构建均从同版源码生成，分别保存。使用前查 [observer 修改](observe.py)。这些扩展只在隔离环境运行。
- 存在差异时保留日志和产物，定位首个分歧。不要将新建数据库登记成历史版本，不要调整摘要来通过测试。

## 完整 DRC、孔距索引和图层浏览

重建过程含编辑器重读和几何测试。下面另跑两次 R12 整板检查，分别验证无标记和带标记的报告。实测每次超过一小时。两次必须输入同一份另存后的设计。这些命令使用外部文件，不会改变公开的核验摘要。

```bash
python3 -m ice44.whole "$B/r12" 12 "$B/drc12" --eda "$EDA"
python3 -m ice44.whole "$B/r12" 12 "$B/tag12" --eda "$D/objects/pcb44"
python3 -m ice44.locate "$B/r12" "$B/drc12" "$B/tag12" \
  "$B/strict12/contacts.sqlite" "$B/drills/pairs.json" "$B/loc12" \
  --revision 12 --points "$B/r11/points.json"
python3 -m ice44.catalog build "$B/SMB-R6.sqlite" "$B/strict12/contacts.sqlite" \
  "$B/lines7/parents.tsv" "$B/pll/witness.json" "$B/loc12/positions.json" "$B/catalog12" \
  --revision 12 --adjustments "$B/r8/adjustment.json" --points "$B/r11/points.json" \
  --marks "$B/bd/marks.json" --sweep "$B/reduced" --profile "$B/layers/via_faces.tsv" \
  --tandem "$B/tandem/details.json" --tiles "$B/fill/tiles.json" --power "$B/core/detail.json"
"$PY" -m ice44.overlay "$B/R6-review.html" "$B/pll/witness.json" "$B/R12.html" \
  --revision 12 --experiment "$B/r8" --model "$B/r12" --points "$B/r11/points.json" \
  --marks "$B/bd/marks.json" --sweep "$B/reduced" --profile "$B/layers/via_faces.tsv" \
  --tandem "$B/tandem/details.json" --tiles "$B/fill/tiles.json" \
  --power "$B/core/detail.json" --locations "$B/loc12/positions.json"
python3 -m ice44.probe "$B/catalog12/SMB-R12.sqlite" "$B/objects12.json"
python3 -m ice44.catalog lookup "$B/catalog12/SMB-R12.sqlite" DRC-1
python3 -m ice44.catalog lookup "$B/catalog12/SMB-R12.sqlite" CORE-16A
python3 -m ice44.ledger net "$B/SMB-R6.sqlite" TSC05_TD1
python3 -m ice44.trace "$B/strict12/contacts.sqlite" U1.EG113 J17.A2
```

省去 `--eda` 只回放已有目录。要求其中的 `rats.lht` 与该版登记的另存板一致，`findings.json` 必须绑定原始 `whole.log`、输入和测量。缺文件或不匹配时保留现场，用新目录重跑。独立观察需另行运行，复制旧目录不会增加证据。计时刻度可以不同，图件和有序测量必须一致。

[whole](whole.py) 分开解析飞线、异网短接组合与各类规则报告。[locate](locate.py) 去掉标记后逐条比较两份原生报告，并独立匹配孔对。不能只检查进程退出码。[catalog](catalog.py) 绑定各文件的版本，旧板的对象编号不能用于定位新板。首次记录 R4 时工具还输出了逐网进度，重跑时以违规对象和类别为准。

在 `R12.html` 的输入框查询 `WEB-27`、`WEB-X-12`、`DRC-1`、`BD-1`、`TSC07_RD4`、`CORE-16A` 或 `CAP-C1762`。网页内层序图等距排列，不能直接测量实际钻深。图层用原板正视坐标，编辑器使用交换 x、y 轴后的坐标。输入 `WEB-27` 时，画面显示 L27 最窄的一对孔。切到别的层会重新选择该层的最小值。

图册的制作用 [capture.cjs](tools/capture.cjs) 实际渲染交互页面，另加 [R8 板体页回读截图](evidence/solidview.json)。[book.py](book.py) 对图像、表格、版本和页序作一致性检查，[print.cjs](tools/print.cjs) 用无头 Chromium 核实 38 页与 71 幅位图并排除正文溢出。字形、驱动、截图编码可能随环境改变，截图不是几何校验依据。


## 补充复核

对已确认的两版编辑文件和原始尺寸分别复算，不要按图面比例估计孔深。下面命令重新读取两版的孔型、孔实例、板框和实体几何。运行环境需要 [Open CASCADE](requirements-step.txt)。

```bash
"$PY" -m ice44.borecheck "$B/check" "$B/r8/S44-R8.lht" "$B/r12/S44-R12.lht" \
  "$B/body/S44-R8-Through-Study.step" "$B/borecheck.json"
python3 -m ice44.grading
```

已从受控归档按 [kit.json](evidence/kit.json) 的相对路径恢复 16 项时，可用 `python3 -m ice44.portable "$RECOVERED" "$D/Review"` 将它们复制到一个新目录。每个成员须通过摘要核对。另可在解压目录用 `sha256sum -c SHA256SUMS` 核对，或在配置好 Playwright 时运行 `node ice44/tools/check-start.cjs "$D/Review"` 检查所有本地链接和 9 种屏幕宽度。压缩实现的版本可能影响整包摘要，请分别比较成员和原版密封包。

## 实机交接与匿名网

交卷后的 [Windows 交接](station.md)用 19 个输入重建主板和四套原理图。[实机回传](windows-study.md)与 [KiCad 分层视图](sections.md)各有独立清单。Windows 的主文件由绘制程序生成。请在支持全部 44 个铜层的环境单独运行原生编辑器复核。两段视图不能代替这一步。

若需要在原工作站重新封装输入，以下命令从前面的重建目录读取。对照 `station-inputs.json` 同时核对整包与成员。压缩实现不同可能产生另一份文件，这时先保留新结果，使用已登记的原包重试。不要把新摘要写回发布清单。

```bash
"$PY" -c 'from ice44.station import prepare; from pathlib import Path; import sys; print(prepare(*map(Path,sys.argv[1:]))["sha256"])' "$B" "$D/inputs"
./pcb ice --engine python station "$D/inputs/S44-geometry.zip" "$D/station" --kicad "$K"
```

有受控回传包时，将 `PACKAGES` 指向同时包含 `S44-Windows-run.zip` 与 `S44-KiCad-sections.zip` 的目录。工具只在新目录解压，核对主图、各工程页、符号库、网表、报告及层分界。以下命令从原图和已核对的 Windows 回传建立 655 项单脚网与 845 个无端子铜区的定位索引。原图文字提取用 Poppler，坐标按 BRD 正面记录，几何单位为纳米。

```bash
python3 -m ice44.tools.audit_station "$PACKAGES" --extract "$D/handoff"
python3 -m ice44.pinlegend "$D/ref/icesmb.pdf" "$B/SMB-R6.sqlite" "$D/S44-PinMap-labels.json"
./pcb ice legend "$D/S44-PinMap-labels.json" U1.A151
python3 -m ice44.tools.anonymous build "$B/catalog12/SMB-R12.sqlite" "$B/strict12/contacts.sqlite" \
  "$B/SMB-R6.sqlite" "$D/S44-PinMap-labels.json" "$D/handoff/Windows" "$D/S44-anonymous.json"
python3 -m ice44.tools.anonymous find "$D/S44-anonymous.json" U1.DL101
python3 -m ice44.tools.anonymous find "$D/S44-anonymous.json" A1328295
"$PY" -m ice44.tools.anonymous_view "$D/S44-anonymous.json" "$D/S44-anonymous.html" \
  --master "$D/handoff/Windows/S44-R12.lht" --check-copper
```

## 核对案例分支

[正误决策树](cases/README.md)列出检索、返修和复测步骤。只需 Python 标准库与 SQLite FTS5 即可查看两侧。另装 LangGraph 后可以复算相同判断。浏览器检查需本机 Node.js、Playwright 和 Chromium，按需用 `CHROME` 指定浏览器路径。检查脚本以离线无界面方式运行。

```bash
./pcb ice cases replay
python3 -m ice44.cases.assess --engine python
python3 -m ice44.cases.assess --engine langgraph
python3 -m ice44.cases.booklet "$D/S44-decisions.zip"
node ice44/cases/check.cjs
```
