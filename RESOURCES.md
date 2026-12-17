# 用中文需求画 PCB，先试哪些开源项目

已有 Codex，想在本地生成可编辑的 KiCad 工程，优先试 **KiCad Copilot**。想自己开发从需求到布线的独立 Agent，优先读 **Gordian** 的网表、布局和检查代码。只想把现有板上的飞线连完，直接比较 **KiCadRoutingTools** 和 **Freerouting** 即可。

2026-12-16 核对上游仓库、源码与文档。这里列的是外部候选和用法，未在本机逐个安装或跑板。许可证指所列仓库，模型服务、依赖、器件数据和工程示例需分别看各自条款。

## 四个能接收自然语言的入口

| 入口及许可证 | 如何从需求走到板子 | 选择前要看 |
| --- | --- | --- |
| [KiCad Copilot](https://github.com/biosshot/kicad-copilot) · MIT | Codex 等客户端通过 MCP 调工具，生成原理图、同步 PCB、按约束放件，再用 [本地路由器](https://github.com/biosshot/eda-copilot-router) 布线。直接修改已保存的 KiCad 文件。 | KiCad 9/10、[Node.js ≥20.19](https://raw.githubusercontent.com/biosshot/kicad-copilot/main/package.json)、Python 3。元件查询和首次下载需联网。[路由文档](https://github.com/biosshot/kicad-copilot/blob/main/docs/pcb-routing/instructions.md)说明原生验证失败时仍可能写入候选板。先复制整个工程，改完独立复查。 |
| [Gordian](https://github.com/Gordian-EDA/agent) · Apache-2.0 | 独立命令行 Agent。模型生成器件、引脚网表和布局树，[PCB 引擎](https://raw.githubusercontent.com/Gordian-EDA/agent/main/crates/pcb-auto/src/pipeline.rs)放件、铺地、调用 Freerouting，再做 KiCad DRC。 | 需 Rust ≥1.85、KiCad 10+、Java 25 及[模型配置](https://raw.githubusercontent.com/Gordian-EDA/agent/main/config.example.toml)。[检查源码](https://raw.githubusercontent.com/Gordian-EDA/agent/main/crates/pcb-auto/src/checks.rs)的 `IGNORED` 会过滤库封装问题、封装不匹配和未解析的变量，仍应查原始报告。 |
| [KiCAD MCP Server](https://github.com/mixelpixx/KiCAD-MCP-Server) · MIT | 给已有 AI 客户端添加原理图编辑、器件放置、嘉立创选件和 ERC/DRC 工具，通过 Java 或 Docker 调 Freerouting。 | 适合已有 KiCad 9/10 和 Python 接口的环境。优先核对仓库的 `stable` 分支。仓库另推的 Konnect-EDA 是闭源产品。 |
| [EasyEDA Copilot](https://github.com/biosshot/easyeda-copilot) · MIT | 嘉立创 EDA / EasyEDA Pro 路线。通过 MCP 和桌面扩展生成原理图、放件、布线并调用原生 DRC。 | 需专业版桌面客户端并启用外部交互。上游允许保留部分布线成果，务必查剩余未连接项。 |

## 做自己的 Agent，可直接参考的模块

| 要解决的问题 | 项目和可复用入口 | 布线范围 |
| --- | --- | --- |
| 用 Python 批量画相似电路 | [Circuit-Synth](https://github.com/circuit-synth/circuit-synth) · MIT。看 `cs-new-project` 的 ESP32-C6 示例，研究分层电路和 KiCad 文件导入导出。 | 上游示例把后续布局和走线交给 KiCad。 |
| 在脚本里读写板子并尝试自动走线 | [2AMLogic/kicad-tools](https://github.com/2AMLogic/kicad-tools) · MIT。[Python ≥3.10](https://raw.githubusercontent.com/2AMLogic/kicad-tools/main/pyproject.toml)，可用 `kct`、Python API 或 MCP。 | 有自动布线器，先看 `Autorouter.route_all` 的最小调用。 |
| 直接处理已布局的 KiCad 文件 | [KiCadRoutingTools](https://github.com/drandyhaas/KiCadRoutingTools) · MIT。KiCad 9/10 插件及命令行，支持按网络选择。 | 使用 A* 多层布线和过孔，适合保留关键走线后处理其余网络。 |
| 给不同 EDA 共用一个布线器 | [Freerouting](https://github.com/freerouting/freerouting) · GPL-3.0。把布局导出为 Specctra `.dsn`，路由后将 `.ses` 会话导回 EDA。 | 从已布局设计自动走线。导回后再查连通性。 |
| 在浏览器预览并复用电路代码 | [tscircuit](https://github.com/tscircuit/tscircuit) · MIT。用 TypeScript / React 描述元件与连接，能预览原理图、PCB 和 3D，导出 Gerber、坐标和物料表。 | 有自动布线。若交付要求 KiCad 双向编辑，另验文件往返。 |

## 从哪里找元件与参考板

- **查元件**　从 [KiCad 官方库](https://www.kicad.org/libraries/download/)对应版本的符号、封装、3D 模型与模板开始。官方库采用 [CC BY-SA 4.0 及项目使用例外](https://www.kicad.org/libraries/license/)，单独再分发库集合时要留意例外范围。有立创料号时可用 [EasyEDA2KiCad](https://github.com/uPesy/easyeda2kicad.py)（AGPL-3.0）转入符号、封装和模型，再对原厂数据手册核对引脚、极性和焊盘尺寸。
- **读懂小板**　[KiCad 中文入门](https://docs.kicad.org/9.0/zh/getting_started_in_kicad/getting_started_in_kicad.html)用电池、限流电阻和 LED 讲解从原理图到 PCB 的过程。可以对照本项目的指示灯示例检查网络与极性。
- **学分层和布局**　KiCad Copilot 的 [ATmega328P 工程](https://github.com/biosshot/kicad-copilot/blob/main/examples/atmega328p_dev.zip)展示时钟、复位、电源和调试接口分层。[RP2350 工程](https://github.com/biosshot/kicad-copilot/blob/main/examples/rp2350_debug.zip)展示布局脚本和可编辑 PCB。下节给出对原包的实查结果。
- **对照独立硬件设计**　[Raspberry Pi Press 的 RP2040 KiCad 教学工程](https://github.com/raspberrypipress/raspberry-pi-pico-with-kicad)（CERN-OHL-P-2.0）提供 `eg` 和 `figures`。自行写生成器时查 [KiCad 文件格式规范](https://dev-docs.kicad.org/en/file-formats/)。

## 本机核对的两份上游工程

2026-12-16 对原始 ZIP 做校验，读取主图的子图引用，逐项统计板文件。未执行包内脚本。上游使用 [MIT 许可证](https://raw.githubusercontent.com/biosshot/kicad-copilot/main/LICENSE)（© 2026 biosshot），两个压缩包中未见单独的模型或库授权说明。原包仅留在本机 `references/` 供复核，不随本项目分发。原包目录使用反斜杠，在 Linux 解压副本时要保留层级。

| 原包与上游来源 | 实际内容 | 可参考的部分 |
| --- | --- | --- |
| [atmega328p_dev.zip](https://raw.githubusercontent.com/biosshot/kicad-copilot/main/examples/atmega328p_dev.zip) | 主原理图和 3 个子图，21 个封装库文件，**没有 PCB 文件**。 | 看 `mcu_core`、`usb_uart_power`、`nano_headers_debug` 的功能拆分和连接。 |
| [rp2350_debug.zip](https://raw.githubusercontent.com/biosshot/kicad-copilot/main/examples/rp2350_debug.zip) | 主原理图和 5 个子图，1 块四层板。38 个封装有放置坐标，200 个焊盘，258 段走线、29 个过孔，**仅部分布线**。 | 可看电源、时钟、Flash、USB/调试和 GPIO 分层，以及器件摆放和换层路径。不能据此直接投板。 |

RP2350 的焊盘涉及 54 个具名网络，其中 13 个没有同名走线或过孔，包括 GND、RUN 和 6 个 QSPI 网络。板上 47 个焊盘标为 GND，未发现铺铜区。以上统计来自 `rp2350_debug.kicad_pcb` 文本，不能当作未连接项数量。板文件标记 KiCad 10.0（格式 20260206）。用本机 KiCad 9.0.9 对临时副本运行 `tools/kicad-cli pcb drc --format json --exit-code-violations -o review.json rp2350_debug.kicad_pcb` 时退出码为 3，提示“电路板加载失败”，没有生成 DRC 报告。要获取未连接项清单，需在兼容版本中重跑。

自行从上游取回原包并放在 references/ 后，在项目根执行 `(cd references && sha256sum -c SHA256SUMS)` 可核对本地两包。上游主分支会变化，本次读取的 SHA-256 如下。

```text
647fe420ceb132e2004c54b48c633c2ea68a5c9a3c991ad8ed64d99aa273c603  atmega328p_dev.zip
221b2924c63b2ad9e90ec59e2f71362b8f74c0c1083655a621bc9c6dc6b4abd7  rp2350_debug.zip
```

## 用同一块板比较工具

给每个候选相同的输入，分别保存工程和原始报告。

> 帮我画一块5V供电、两路红色LED指示灯板，尺寸40x25mm

以两针电源输入、两路常亮为比较条件。先查两条从电源经各自限流电阻、LED 回地的支路，两个中间网络应互相独立。核对板框尺寸、元件封装、极性和实际铜线。再在保存的工程目录运行以下命令，示例文件名前缀为 `indicator`。如果使用本项目的独立 KiCad 环境，将命令开头的 `kicad-cli` 换成 `项目根目录下的 tools/kicad-cli`。

```bash
kicad-cli sch erc --format json --exit-code-violations -o erc-review.json indicator.kicad_sch
kicad-cli pcb drc --schematic-parity --format json --exit-code-violations -o drc-review.json indicator.kicad_pcb
```

[KiCad 9 命令手册](https://docs.kicad.org/9.0/en/cli/cli.html)和 [KiCad 10 命令手册](https://docs.kicad.org/10.0/en/cli/cli.html)说明，`--schematic-parity` 会核对板图和原理图，`--exit-code-violations` 让违规返回退出码 5。逐项查看错误、警告、未连接项和图板差异。比较时还要记录哪些地方需要人工修正。规则检查无法证明实板的亮度、功耗或可靠性。
