# NAS · PCB 数据库

数据库由一个 SQLite 目录库与多个 SQLite 原件库组成，按版本追加，适合资料检索和按需恢复。没有启用远端 SQL 服务。不要在网络共享上直接以写模式打开这些数据库。

## 归档范围

- [10 份源码快照和 2 份芯片手册](SOURCES.md)及来源清单。取指定提交的源码，不含 Git 历史或额外下载的子模块。
- 工作站 KiCad 9.0.9 符号、封装、仿真库文件、随示例安装的 6 个 STEP 模型、库许可和安装记录。没有下载其他未安装的 3D 库。
- PCB Agent 源码、工具、上游校验值、五套设计工程、物料表、原理图、测试和验收记录、Windows 交接工具与演练包。仅现有工程数据，不含未来 Windows 文件。
- 不采集个人家目录、聊天、SSH 设置、DSM 凭据、Obsidian 编辑器状态、程序缓存和其他项目。归档结束不自动删除现有试验工程。

## 启动与续传

从仓库根目录运行。使用 Linux 和 Python 3.10 以上。`rehearse` 依赖按 [KiCad 环境说明](../tools/KICAD.md) 在默认目录解包的 KiCad 9.0.9、包内许可和已校验的[上游原件](SOURCES.md)，无需群晖。采集上游原件约需 1.42 GB 的临时空间。

`probe` 和 `upload` 专用于另行配置的群晖环境。公开仓库不提供私有客户端，默认拒绝连接。只有另备自己审核的 `~/.config/pcb-agent/dsm.py` 并将独立确认的 SHA-256 固定到 `PCB_AGENT_DSM_SHA256` 时才可启用。该模块需要实现 [传输适配器](transport.py) 使用的证书校验、授权目录检查、只新增与回读接口。不要加载来源未知的脚本。

```bash
python3 -B cloud/sources.py --out "/tmp/pcb-nas-sources-$(id -u)/verified"
/usr/bin/python3 -IB cloud/archive.py rehearse
# 仅在配置独立 NAS 客户端后执行以下两行
/usr/bin/python3 -IB cloud/archive.py probe
/usr/bin/python3 -IB cloud/archive.py upload
```

rehearse 仅在临时目录生成分库并核验，每次最多一个原件分库与一个目录库。probe 只连接并检查证书。upload 在交互终端核对目标、接受本机登录。每份原件分库最多含 64 MiB 的原始字节，另有 SQLite 开销，文件较大时按偏移分段。安装环境、输入和日期相同即可重复执行，跨天用 `--date YYYY-MM-DD` 指定原批次日期。已回读的同名同内容分库会复用，任何冲突停止。版本内容改变会产生新目录。不得把演练当成远端回执。

归档在已有团队目录下，路径形如 `日期/图像/PCB-Agent-版本前缀/`。只有远端分库和最后的 `catalog.sqlite` 逐件完整下载、字节数和 SHA-256 都相符，`~/.local/state/pcb-agent/upload-日期-版本前缀.json` 的 verified 才为 true。上传失败可核对 objects 里已回读的部分。回执保存在本机，避免归档自引用。

## 只恢复所需文件

在 NAS 中取该版本的 catalog.sqlite，先用 sha256sum 核对回执中的 catalog_sha256。下面的查询列出文件和所需分库。只将命中的 part-*.sqlite 下载到同一临时目录。恢复工具先验证分库摘要、偏移和原件摘要，再写入一个不存在的新文件。输出为私有非可执行文件。

```bash
python3 -IB cloud/restore.py catalog.sqlite --list press
python3 -IB cloud/restore.py catalog.sqlite --file pcb-agent/output/press/press.kicad_pcb --out press-copy.kicad_pcb
```

目录库可离线查询 files、spans 和 parts。原件在 chunks 的 data 列中，按 file_id 和原始 offset 排序。Windows 接收端只取所需的[任务包和交接工具](../windows/README.md)，不要把数据库登录信息随任务转发。
