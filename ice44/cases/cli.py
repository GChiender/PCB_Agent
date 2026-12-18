"""S44 正误案例检索、复盘与返修分支。仅供交卷后使用。"""

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
for key in ("LANGSMITH_API_KEY", "LANGCHAIN_API_KEY"):
    os.environ.pop(key, None)
os.environ.update(LANGSMITH_TRACING="false", LANGCHAIN_TRACING_V2="false")
from ice44.cases import tree  # noqa: E402


def main():
    parser = argparse.ArgumentParser(prog="pcb ice", description=__doc__, allow_abbrev=False)
    parser.add_argument("--engine", choices=("auto", "python", "langgraph"), default="auto")
    parser.add_argument("cases", choices=("cases",))
    subs = parser.add_subparsers(dest="action", required=True)
    subs.add_parser("list", help="按工序列出全部案例")
    subs.add_parser("misses", help="列出检索误判、原始排名和复查方法")
    verify = subs.add_parser("verify", help="复算离线页导出的观察记录，不核准自报的测量")
    verify.add_argument("file", type=Path)
    show = subs.add_parser("show", help="查看正误分支、纠正方法、复测和来源")
    show.add_argument("id")
    find = subs.add_parser("find", help="按现象、编号或纠正动作查两条分支")
    find.add_argument("query")
    find.add_argument("--index", type=Path)
    find.add_argument("--limit", type=int, default=5)
    build = subs.add_parser("build", help="生成单独的 FTS5 复盘库")
    build.add_argument("dest", type=Path)
    step = subs.add_parser("walk", help="选择现场观察，必要时记录复测结果")
    step.add_argument("id")
    step.add_argument("branch", choices=("right", "wrong", "unknown"))
    step.add_argument("--retest", choices=("matched", "failed"))
    replay = subs.add_parser("replay", help="按历史告警追踪 R4 至 R12 的返修决定")
    replay.add_argument("--through", type=int, choices=range(4, 13), default=12)
    args = parser.parse_args()
    try:
        bank = tree.load()
        result = dict(scope="after-submission", signoff=False, release="BLOCKED")
        if args.action == "list":
            result["cases"] = [
                {k: c[k] for k in ("id", "title", "stage", "kind", "card")} for c in bank.values()
            ]
        elif args.action == "verify":
            from ice44.cases import review

            result.update(review.verify(bank, args.file, args.engine))
        elif args.action == "misses":
            from ice44.cases import review

            result["misses"] = review.misses(bank)
        elif args.action == "show":
            result["scenario"] = bank[args.id.upper()]
        elif args.action == "find":
            with closing(tree.open_index(bank, args.index) if args.index else tree.memory(bank)) as db:
                result["results"] = tree.search(db, args.query, args.limit)
            result["status"] = "REFERENCES" if result["results"] else "NO_HIT"
        elif args.action == "build":
            result.update(tree.build(bank, args.dest))
        elif args.action == "replay":
            result.update(tree.replay(bank, args.through))
        else:
            result.update(tree.decide(bank, args.id.upper(), args.branch, args.retest, args.engine))
    except (ValueError, KeyError, OSError, ImportError, sqlite3.Error) as exc:
        parser.error(str(exc))
    sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


if __name__ == "__main__":
    main()
