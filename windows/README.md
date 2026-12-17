# Windows 绘图交接

本次准备的是[双灯板演练包](press-rehearsal.zip)。任务编号 `24efc285b3674606a08f652f1f73aa4a`。尚未连接 Windows，也未给远端 GPT 发消息。SSH 可用于传输文件。远端还需具有工作区访问能力的可用 GPT 或 Codex 才能实际接手。不能从 SSH 登录成功推断另一端的模型已经读过任务。

## 发起端

在 `pcb-agent/windows` 目录运行 `sha256sum -c SHA256SUMS` 核对已备好的 [Python 工具](handoff.py)和演练包。通过已确认的 SSH 目标向全新目录发送这两个文件及本文。不要发送账户、SSH 私钥、NAS 凭据、完整归档或其他项目。仅接收可核实来源的文件，原任务包须保留到复核结束。

如需发起新的任务，先取得本次绘图要求。新工程使用 [PCB Agent](../AGENTS.md) 的单页结构，已有 `design.json`、同名 KiCad 三个工程文件、两张库表及项目符号库。以一个新的文件名运行如下命令，`--brief` 指向这次确认过的 UTF-8 说明。

```bash
python3 -IB handoff.py pack ../output/press task.zip --brief task.txt
```

省略 `--brief` 时始终是演练。每次发起有不同编号。记录命令输出的任务编号和 SHA-256。发新包时须相应替换下面的文件名和摘要。只对同一引脚、元件值和单页结构的工程交接。改变功能或接线时先更新需求和输入，再作为新任务发出。

## Windows 端

需可用的 Python 3.10 或以上版本和 KiCad。优先使用与原工程一致的 9.0 及其封装库。脚本接受 9 或 10 的 CLI 版本。10 的库变量、保存格式和报告兼容性仍需实测，避免用新版覆盖旧版。以下命令在接收目录的 PowerShell 执行。摘要要与可信发起端给出的值核对。

```powershell
$tool = '1beca2f0c96fdeb9f6b4ba574628c780050d10c3b79ef159622e6b374a040286'
$task = '9372f209939576adae0f273fa90e83817a1f25366fee4a22dcc1c24309b02c00'
if ((Get-FileHash -LiteralPath .\handoff.py -Algorithm SHA256).Hash -ne $tool) { throw 'handoff.py 校验不符' }
py -3 -IB .\handoff.py receive .\press-rehearsal.zip .\edit --sha256 $task
if ($LASTEXITCODE -ne 0) { throw '任务包未通过校验' }
Get-Content -Raw -Encoding UTF8 .\edit\TASK.md
```

将下面一段交给已获准操作这台机器的 GPT，工作目录是刚才新建的 `edit`。

> 请先读取 TASK.md 和 design.json，确认任务编号及是否为演练。只在 edit 的副本工作。按任务说明用 KiCad 打开 press.kicad_pro，核对板框、两路限流电阻、LED 极性、按键状态、丝印和走线。若为演练，保持原电路。按要求另存并保留原文件名，保存后关闭编辑器。报告做过的具体动作、变动和仍待核实的问题。缺工具时准确说明，不要把已有图片或先前报告当作本次测量。

返回时将 `$cli` 设为本机可信 KiCad 的实际绝对路径。输入诚实的操作记录，不含凭据和私人路径。脚本仅在这一步调用 KiCad，对临时快照重新生成 ERC、含图板一致性的 DRC 及 XML 网表。

```powershell
$cli = 'C:\Program Files\KiCad\9.0\bin\kicad-cli.exe'
$note = Read-Host '实际完成的工作、改动和未测项'
py -3 -IB .\handoff.py finish .\press-rehearsal.zip .\edit .\reply.zip --cli $cli --sha256 $task --note $note
```

返回码 0 表示打包检查无违规且引脚和数值相符。1 表示生成了有待复核的回包，原始报告仍可查看。2 表示流程中止，不能把目录中的旧文件当成本次结果。请回传实际生成的 `reply.zip` 和本次输出的 SHA-256。摘要校验用于发现文件变化，不能单独证明发送者身份。

## 发起端复核

把接收端返回的摘要赋给 `REPLY_SHA256`，使用发起时保留的原包运行以下命令。

```bash
python3 -IB handoff.py verify press-rehearsal.zip reply.zip --sha256 "$REPLY_SHA256"
```

`verify` 只在内存读取回包，绝不执行包内程序。它核对原包指纹、任务编号、相对文件名、字节数、每项 SHA-256、报告来源、违规项及原网表约定，列出每个修改过的工程文件。只接受规定的文件名和总量不超过 32 MiB 的小型包。回包携带可编辑的工程原件、检查结果、相对路径化的网表和操作说明。操作系统及说明来自回传方，不能据此独立证明实际操作过程。工程几何、功能和额定值需要按任务另行复核。核验后再交给 NAS 归档流程。

## 本机演练

[本机记录](offline.json)对应 Linux 命令行演练，使用 KiCad 9.0.9。未连接 Windows，未操作 KiCad GUI，未运行 Windows 上的模型。测试从 `pcb-agent` 目录运行。

```bash
python3 -B -m unittest discover -s tests -p test_windows_handoff.py -v
```

从 `pcb-agent/windows` 目录执行以下命令可复现文件交接，演练结果只写入临时目录。

```bash
set -eu
d=$(mktemp -d)
task=$(sha256sum press-rehearsal.zip | cut -d' ' -f1)
python3 -IB handoff.py receive press-rehearsal.zip "$d/edit" --sha256 "$task"
python3 -IB handoff.py finish press-rehearsal.zip "$d/edit" "$d/reply.zip" --cli "$(realpath ../tools/kicad-cli)" --sha256 "$task" --note 'Linux CLI rehearsal, no GUI, no design changes'
reply=$(sha256sum "$d/reply.zip" | cut -d' ' -f1)
python3 -IB handoff.py verify press-rehearsal.zip "$d/reply.zip" --sha256 "$reply"
```
