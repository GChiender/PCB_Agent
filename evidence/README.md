# PCB Agent 验收记录

2026-12-16，Ubuntu 22.04。工程为当前目录上级 `pcb-agent/`。命令从该目录执行。

| 级别 | 结果与证据 |
| --- | --- |
| 自由需求 | 独立的 Codex 会话上下文读取 [Agent 入口](../AGENTS.md)，把[按键灯需求](../examples/press.md)转为 [press.json](../examples/press.json)。本地 build 产出 12 脚工程。终端 chat 只用替身检查参数转发，未从终端再次调用付费模型。 |
| 生成与检查 | [五个工程](examples.log)共 44 脚，KiCad 9.0.9 导出网表与目标一致。各自 ERC、DRC、图板差异、未连接、错误、警告均 0。完整命令在各项目 kicad.log 中。 |
| 反例 | 在临时副本删除一段铜线，检查捕获未连接。保持工程不变，仅交换期望网表的 D2 两脚，规则检查仍为 0，逐脚比对拒绝。见 [test_inspection.py](../tests/test_inspection.py)。 |
| 回归 | [Python 3.14.7](regression.log) 与 [系统 Python 3.10](python310.log) 各执行相同 17 项，均通过 17 项，失败、错误、跳过均为 0。包含真实 KiCad 文件导出。用 Ruff 0.12.12 对 Python 文件和 pcb 入口运行 check。 |
| 预览 | 本机 Chrome 使用 agent-browser 从文件打开，检查 [3D 图](view.png)、[原理图](schematic.png)、[网络高亮](net.png) 及 [390 像素宽界面](mobile.png)。选中 SW_OUT 对应 SW1.2 与 R2.1。 |
| 未测 | 未交互操控 KiCad GUI，未做电路仿真、生产工艺评审、实物通电或可靠性试验。上游项目按[资源清单](../RESOURCES.md)各自的核查范围解释。 |

发布副本另用 Python 3.10 和 3.14 复测完整的 54 项测试，包含 SQLite 分库、按需恢复、模拟 NAS 会话、来源校验及 Windows 交接的 Linux 演练。见 [3.10 结果](cloud-tests.log)和 [3.14 结果](release-tests.log)。原始测试目录、临时绝对路径及私有 NAS 客户端不随仓库分发。

## 复现

```bash
tools/kicad-cli version
python3 -B -m unittest discover -s tests -v
/usr/bin/python3 -B -m unittest discover -s tests -v
./pcb build examples/press.json --brief '5V 双灯提示板 · 一灯常亮，另一灯按下时亮' --render
./pcb draw '5V 两路红色 LED 指示灯板 40×25mm' --render
./pcb draw '3.3V 上拉按键板 40×26mm' --render
./pcb draw 'RC 低通滤波板 40×26mm' --render
./pcb draw '5V 1:1 分压板 40×26mm' --render
```

首次运行分别以 `-o output/press`、`-o output/indicator`、`-o output/button`、`-o output/lowpass`、`-o output/divider` 固定目录，复现时省略该参数以免覆盖。完整原始测试记录保存在本机 unit_tests/pcb/evidence 下。评审复现了供电数误作灯数、JSON 重复键、双开关封装重复标识、悬空符号链接输出、数值分隔符丢失和非法输入测试相互污染。现已修正并加入回归。

已在独立临时目录解压 [5 个示例工程](../PCB-KiCad-examples.zip)，逐一用 KiCad 重新导出网表并执行 ERC、DRC 与图板一致性检查，[结果](archive.log)和生成时相符。两份上游参考原包另行存放，未混入示例。
