# 开源 PCB 源码与芯片资料

这批材料与[项目调研](../RESOURCES.md)对应。2026 年 12 月 16 日（本机日期）从上游取回并回读 10 份源码快照、2 份原厂 PDF，共 1,423,021,162 字节。该数字不含清单、另存的设计工程和元件库。此处只记录来源与校验结果，NAS 入库状态以独立的远端回读记录为准。

## 归档内容

提交号由 `git ls-remote` 查询仓库公开标签及分支，带注释的标签取其目标提交。Gordian 当次未见语义版本标签，使用 main 的固定提交。下表链接指向取样时的上游版本。

| 项目 | 版本 | 字节数 |
| --- | --- | ---: |
| [biosshot/kicad-copilot](https://github.com/biosshot/kicad-copilot/tree/7a27d6c32ee3c8297c82aa180e14313e2e94f199) | v0.1.2 | 6,127,226 |
| [Gordian-EDA/agent](https://github.com/Gordian-EDA/agent/tree/fb5364ba3b75c1c2fef9000aa0aace42828ff9dd) | main | 73,771,309 |
| [mixelpixx/KiCAD-MCP-Server](https://github.com/mixelpixx/KiCAD-MCP-Server/tree/069e08bf48f44dc8ff648841eb76273d059b7e5d) | v2.10.0 | 2,221,390 |
| [biosshot/easyeda-copilot](https://github.com/biosshot/easyeda-copilot/tree/7c8dfe521bb8330a2c0f73c17ad94ff5c1da7c89) | v1.3.3 | 27,151,201 |
| [circuit-synth/circuit-synth](https://github.com/circuit-synth/circuit-synth/tree/f52f491b57ff1b95d9acbcc48d3323f5be8ad96a) | v0.12.1 | 7,706,381 |
| [2AMLogic/kicad-tools](https://github.com/2AMLogic/kicad-tools/tree/8e42f6df3b7bfb2514a2e27f55cdd9c466fe6268) | v0.35.0 | 160,479,877 |
| [drandyhaas/KiCadRoutingTools](https://github.com/drandyhaas/KiCadRoutingTools/tree/e63874dfa7dd5845fb3fb1e4b51c823b40d36faf) | v0.24.18 | 37,830,076 |
| [freerouting/freerouting](https://github.com/freerouting/freerouting/tree/aa7d6c0a0dc8b2e861fe20a501839ac5a6a79519) | v2.6.0 | 1,061,540,406 |
| [tscircuit/tscircuit](https://github.com/tscircuit/tscircuit/tree/93be0cd272e2e1d8c65666f1a1ec2872350c2cf2) | v0.0.3366 | 922,637 |
| [uPesy/easyeda2kicad.py](https://github.com/uPesy/easyeda2kicad.py/tree/20c754d0fc1fec94e7fab2112b66ea576e8db369) | v1.0.1 | 853,650 |
| [ATmega328P](https://ww1.microchip.com/downloads/en/DeviceDoc/ATmega48A-PA-88A-PA-168A-PA-328-P-DS-DS40002061B.pdf) | DS40002061B | 33,319,446 |
| [RP2350](https://datasheets.raspberrypi.com/rp2350/rp2350-datasheet.pdf) | Release 9, f6dffdf503a8 | 11,097,563 |

ZIP 是所列提交的源代码树，保留其中的许可文件、示例和测试素材。范围不包括 Git 历史、外部依赖、其他版本和子模块的递归下载。Circuit-Synth 的 [.gitmodules](https://github.com/circuit-synth/circuit-synth/blob/f52f491b57ff1b95d9acbcc48d3323f5be8ad96a/.gitmodules) 列出了额外依赖。各包只做文件核验，未执行其中的构建和安装步骤。

[Microchip 手册](https://ww1.microchip.com/downloads/en/DeviceDoc/ATmega48A-PA-88A-PA-168A-PA-328-P-DS-DS40002061B.pdf)为含 ATmega328P 的系列数据表，共 653 页。[RP2350 手册](https://datasheets.raspberrypi.com/rp2350/rp2350-datasheet.pdf)为 Release 9，构建号 f6dffdf503a8，共 1,371 页。PDF 用本机 PDF 工具核对标题、版本和页数。后续同一下载地址可能指向新版，摘要变化时需先核实新版本并调整锁定值。

## 临时采集与复核

在 `pcb-agent` 目录用 Python 3.10 或更高版本运行。已有已核验材料时可直接复用专用临时目录。指定 `--verify-only` 时只读，不会补下载。

```bash
work=$(mktemp -d)
python3 -B cloud/sources.py --out "$work"
python3 -B cloud/sources.py --out "$work" --verify-only
python3 -B -m unittest discover -s tests -p test_sources.py -v
```

- [采集器](sources.py)固定每件原件的 URL、长度和 SHA-256。依次下载，按 1 MiB 读取。超时、短读或服务端暂时出错时，每件最多尝试三次。已完成件经复核后复用，未完成的单件从头取。
- 临时目录下 `archives/` 存放源码 ZIP，`datasheets/` 存放手册。若目录里有其他文件、软链接或同名内容冲突，程序拒绝继续。ZIP 检查提交标识与成员 CRC，PDF 检查文件头、结束标识。所有文件都按固定摘要复核。
- 全部通过后才写 `source-manifest.json`。本批次清单为 5,283 字节，SHA-256 为 `46df454dfe5b08ec3734c719ee23268929efc7740bad9a3e3e8ad86762afe911`。其中 `files` 按件列出类别、项目名、版本、提交、相对路径、来源、字节数和摘要。
- 本机临时目录只用于试跑和上传中转。采集器没有 NAS、SSH 或 Windows 主机访问逻辑，也不会清理已生成的原件。
