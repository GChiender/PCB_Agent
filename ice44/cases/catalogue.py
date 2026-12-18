"""Render a portable Markdown or Obsidian catalogue from exactly the verified case set."""

import argparse
from collections import defaultdict
from pathlib import Path

from . import tree, review


def markdown(vault=False):
    bank = tree.load()
    errors = review.misses(bank)
    stages = defaultdict(list)
    for key, c in bank.items():
        stages[c["stage"]].append(key)
    prefix = tree.HERE.as_uri() + "/" if vault else ""
    source = tree.HERE.parent.as_uri() + "/" if vault else "../"

    def link(key, title=None):
        title = title or key
        if vault:
            return f"[[#{key}|{title}]]"
        return f"[{title}](#{key.lower()})"

    def evidence(r):
        url = r["url"]
        if r["kind"] == "lab":
            url = source + url.removeprefix("../ice44/")
        return f"[{r['label']}]({url})"

    lines = ["# S44 正误与返修索引", ""]
    if vault:
        lines.extend(
            [
                "[[00-PCB工作台|工作台]] · [[08-IceCube交换主板|整板与实机记录]] · [[04-真人画板与RAG|学习库]]",
                "",
            ]
        )
    lines.extend(
        [
            f"[交互决策树]({prefix}index.html) · [复盘与导出]({prefix}README.md) · [步骤与提示词]({source}guide.md) · [原始排名]({source}evidence/cases.json)",
            "",
            f"交卷后使用。{len(stages)} 个工序，{len(bank)} 组正误情景。实测问题按当前图件或运行记录复查。对照试验记录故意改动的条件。易错推断提示可能的误判。缺证据要停下，复测相符只送人工复核，禁止投产。",
            "",
            "从 "
            + link("C035", "ME99.3 的间距")
            + "、"
            + link("C047", "U1.E99 的窄接触")
            + "、"
            + link("C086", "孔投影与实际钻深")
            + " 或 "
            + link("C099", "NAS 未挂载")
            + " 开始。搜索编号、位号、错误现象或解决动作。点击案例标题可在本地打开对应的交互页。",
            "",
            "## 按工序查找",
            "",
        ]
    )
    for stage, keys in stages.items():
        lines.append(f"- **{link(stage)}**　" + " · ".join(link(k) for k in keys))
    lines.extend(
        ["", f"**另有 {len(errors)} 道误检题**　" + " · ".join(link(k) for k in sorted(errors))]
    )
    for stage, keys in stages.items():
        lines.extend(["", "## " + stage])
        for key in keys:
            c = bank[key]
            info = tree.KINDS[c["kind"]]
            if c["card"]:
                info += " · " + c["card"]
            lines.extend(
                [
                    "",
                    "### " + key,
                    "",
                    f"**[{c['title']}]({prefix}index.html#{key})**　{info}",
                    "",
                    f"- **错误 {key}-E**　{c['wrong']}",
                    f"- **原因**　{c['cause']}",
                    f"- **正确 {key}-C**　{c['right']}",
                    f"- **修复**　{c['repair']}",
                    f"- **复验**　{c['test']}",
                    f"- **限制**　{c['limit']}",
                    "",
                    "**依据**　" + c["evidence"],
                    "",
                    " · ".join(evidence(r) for r in c["refs"]),
                    "",
                ]
            )
            if key in errors:
                item = errors[key]
                lines.extend(
                    [
                        f"> **检索误判**　{item['question']}",
                        ">",
                        "> 全文首位 "
                        + link(item["tracks"]["fts"]["top"])
                        + "，混合首位 "
                        + link(item["tracks"]["hybrid"]["top"])
                        + "。"
                        + item["cause"],
                        ">",
                        f"> {item['solution']}　重查 `{item['retry']}`。",
                        "",
                    ]
                )
            lines.append(
                "另查 "
                + " · ".join(link(k) for k in c["related"])
                + "　返回"
                + link("按工序查找", "工序目录")
            )
    return "\n".join(lines) + "\n"


def write(path, vault=False):
    raw = markdown(vault).encode()
    with path.open("xb") as stream:
        stream.write(raw)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--obsidian", action="store_true")
    p.add_argument("new_file", type=Path)
    args = p.parse_args()
    write(args.new_file, args.obsidian)
