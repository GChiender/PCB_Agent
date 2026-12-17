# 本机 KiCad 9.0.9

在 `pcb-agent` 目录运行 `tools/kicad-cli version` 检查命令行版本。用 `tools/open-project 路径/工程名.kicad_pro` 在 KiCad 工程管理器中打开项目。GUI 入口和命令行共用同一份脚本，启动时根据文件名选择程序。命令选项见 [KiCad 9.0 CLI 手册](https://docs.kicad.org/9.0/en/cli/cli.html)。

本机为 Ubuntu 22.04 amd64，程序、符号和封装库已解包到 `~/.local/opt/pcb-agent-kicad`，约 609 MiB。项目专用配置默认在 `~/.config/pcb-agent/kicad`。未添加 APT 源或安装系统包。包装器优先查找 `PCB_AGENT_KICAD_ROOT` 指定的解包目录或上述默认目录，再查找 PATH 中的 KiCad。使用系统版时按其原有方式管理库和配置。

## 来源与校验

- [KiCad 9.0 PPA 包索引](https://ppa.launchpadcontent.net/kicad/kicad-9.0-releases/ubuntu/dists/jammy/main/binary-amd64/) 提供程序、库和部分依赖。已用 [Launchpad 的密钥指纹](https://api.launchpad.net/1.0/~kicad/+archive/ubuntu/kicad-9.0-releases) `FDA854F61C4D0D9572BB95E5245D5502FAD7A805` 核对 InRelease 签名，Packages.gz 的 SHA-256 与该签名索引一致。其余依赖来自本机 Ubuntu 软件包索引和 [Ubuntu 归档](https://archive.ubuntu.com/ubuntu/)。
- [20 个软件包的下载地址和 SHA-256](ubuntu22.04-amd64.lock) 均已核对。清单仅覆盖此工作站需要补充的依赖。其他机器若缺 GTK、Python 3.10 等基础库，可用发行版支持的 [KiCad 安装方式](https://www.kicad.org/download/linux-distros/)。
- [六个 STEP 模型](models.lock) 取自 [KiCad 9.0.9 模型库](https://gitlab.com/kicad/libraries/kicad-packages3D/-/tree/9.0.9)，覆盖直插电阻、LED、两种排针、瓷片电容、轻触开关。仅这六个模型随本地环境就绪。其他元件的 3D 图可能留空。安装时记录了文件摘要。KiCad 9 在 Linux 上默认从编译时的绝对路径加载 3D 插件，故按 [路径实现](https://gitlab.com/kicad/code/kicad/-/blob/9.0.9/common/paths.cpp) 在本地目录建立相对链接并启用 `KICAD_RUN_FROM_BUILD_DIR`。

## 复现

本机已配置，无需再次执行。若要在具有同样基础依赖的 Ubuntu 22.04 amd64 机器上重建，从 `pcb-agent` 目录用 Bash 运行下列命令。目标目录已存在时停止，避免覆盖。下载链接可能随软件源更新而失效，校验失败时应先重新核对上游软件包。

```bash
(
set -eu
root="${PCB_AGENT_KICAD_ROOT:-$HOME/.local/opt/pcb-agent-kicad}"
[ ! -e "$root" ] || { echo "已存在 $root" >&2; exit 1; }
mkdir -p "$(dirname "$root")"
stage=$(mktemp -d "$(dirname "$root")/.pcb-agent.XXXXXXXX")
trap 'rm -r -- "$stage"' EXIT
while read -r name url hash; do
    curl -fsSL --retry 2 "$url" -o "$stage/$name.deb"
    printf '%s  %s\n' "$hash" "$stage/$name.deb" | sha256sum -c -
    dpkg-deb -x "$stage/$name.deb" "$stage/root"
done < tools/ubuntu22.04-amd64.lock
prefix="$stage/root/usr"
while read -r rel url hash; do
    dest="$prefix/share/kicad/3dmodels/$rel"
    curl --create-dirs -fsSL --retry 2 "$url" -o "$dest"
    printf '%s  %s\n' "$hash" "$dest" | sha256sum -c -
done < tools/models.lock
ln -s lib/x86_64-linux-gnu/kicad/plugins "$prefix/plugins"
for f in schemas resources internat scripting; do
    ln -s "share/kicad/$f" "$prefix/$f"
done
for f in pcbnew eeschema cvpcb pl_editor gerbview pcb_calculator kipython; do
    ln -s bin "$prefix/$f"
done
mv -T "$stage/root" "$root"
config="${XDG_CONFIG_HOME:-$HOME/.config}/pcb-agent/kicad/9.0"
mkdir -p "$config"
cp -n "$root"/usr/share/kicad/template/{fp,sym}-lib-table "$config/"
PCB_AGENT_KICAD_ROOT="$root" tools/kicad-cli version
)
```

## 本机实测

在 2026-12-16 用 [官方示例包](https://ppa.launchpadcontent.net/kicad/kicad-9.0-releases/ubuntu/pool/main/k/kicad/kicad-demos_9.0.9~ubuntu22.04.1_all.deb) 的 `ecc83/ecc83-pp` 检查以下命令。示例只用于工具验证，未纳入本项目工程。ERC 报告为零项，DRC 报告中有两条丝印告警和六条原理图一致性告警，未连接项为零。网表 XML 和两张 SVG 均能回读。在独立临时目录用已下载的包和模型回放上面的复现命令，版本、ERC 和三维渲染均能运行。另在官方示例的临时副本中替换六个模型路径，通过实际 PNG 和加载路径确认六个 STEP 均能显示，此项只验证渲染能力。GUI 仅检查了程序和库依赖，未打开窗口。生成板的验收以各自工程中的报告为准。

```bash
tools/kicad-cli sch erc --format json -o erc.json "$sample.kicad_sch"
tools/kicad-cli pcb drc --format json --schematic-parity -o drc.json "$sample.kicad_pcb"
tools/kicad-cli sch export netlist --format kicadxml -o net.xml "$sample.kicad_sch"
tools/kicad-cli sch export svg -o svg "$sample.kicad_sch"
tools/kicad-cli pcb export svg --layers F.Cu,Edge.Cuts --mode-single --page-size-mode 2 -o board.svg "$sample.kicad_pcb"
```
