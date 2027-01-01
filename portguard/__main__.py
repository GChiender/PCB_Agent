"""Machine-readable CLI. Exit 0 is a scoped screen only, never a fabrication release."""
import argparse
import json
import sys
from pathlib import Path

from .flow import decide

CODES = {"NOMINAL": 4, "PASS": 0, "INVALID": 2, "BLOCK": 3, "REVIEW": 4}


def unique(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate field " + k)
        out[k] = v
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description="Review PCB branch topology and track widths without editing boards")
    cmd = parser.add_subparsers(dest="action", required=True)
    cmd.add_parser("case", help="Read one measured case as JSON on stdin")
    board = cmd.add_parser("audit", help="Compare two pinned KiCad snapshots with their DRC receipts")
    for name in ("--current", "--current-dir", "--original", "--original-dir", "--policy"):
        board.add_argument(name, type=Path, required=True)
    recheck = cmd.add_parser("recheck", help="Measure the pinned revision bundle, including its native trials")
    recheck.add_argument("manifest", type=Path)
    recheck.add_argument("--sha256", required=True)
    drc = cmd.add_parser("drc", help="Review DRC evidence without editing the board")
    mode = drc.add_mutually_exclusive_group()
    mode.add_argument('--item', help='One sixth-revision marker such as F001, S001 or Z001')
    mode.add_argument("--eighth", action="store_true", help="Show the prior eighth-revision DRC")
    mode.add_argument("--seventh", action="store_true", help="Show the saved seventh-revision review")
    mode.add_argument("--sixth", action="store_true", help="Show the sixth-revision DRC as published")
    mode.add_argument("--evaluate", action="store_true", help="Read one measurement on stdin")
    mode.add_argument("--plan", type=Path, help="Evaluate all proposals on frozen measurements")
    lessons = cmd.add_parser("lessons", help="Apply or search PCB engineering lessons")
    choice = lessons.add_mutually_exclusive_group()
    choice.add_argument("--check", action="store_true", help="Evaluate one measured record on stdin, including turn_context, pathlock, fold, plane, neck, mouth and corridor")
    choice.add_argument("--find", help="Look up a term or evidence ID")
    choice.add_argument("--remember", action="store_true", help="Append one reviewed pair from stdin")
    lessons.add_argument("--expect", help="Current lesson revision for --remember")
    repair = cmd.add_parser("repair", help="Inspect the locked DRC repairs and all four measurements")
    repair.add_argument("--item", help="T001 through T640, or N001 through N010")
    compare = cmd.add_parser("compare", help="Audit the frozen manual redraft alongside the release and revision 9")
    compare.add_argument("--net", help="Include all three readings for an exact net name")
    study = cmd.add_parser("study", help="Replay the isolated post-freeze reference exercises")
    study.add_argument("--net", help="Focus on an exact original network name")
    replay_cmd = cmd.add_parser("replay", help="Re-run the graph over the sealed report without KiCad")
    default = Path(__file__).resolve().parents[1] / "notes" / "Blind6" / "index.html"
    replay_cmd.add_argument("page", type=Path, nargs="?", default=default)
    replay_cmd.add_argument("--net", help="Include both paths for an exact net name, retaining the board verdict")
    edition = replay_cmd.add_mutually_exclusive_group()
    edition.add_argument("--eighth", action="store_true", help="Show the eighth-revision comparison")
    edition.add_argument("--seventh", action="store_true", help="Show the seventh-revision comparison")
    edition.add_argument("--sixth", action="store_true", help="Show the sixth-revision comparison")
    edition.add_argument("--fifth", action="store_true", help="Reproduce the fifth-edition VBATT comparison")
    edition.add_argument("--historical", action="store_true", help="Replay the original frozen exercise only")
    args = parser.parse_args(argv)
    try:
        if args.action == "lessons":
            from .experience import evaluate_check, find
            if args.remember:
                from .learning import remember
                result = remember(json.load(sys.stdin, object_pairs_hook=unique), args.expect)
            elif args.expect is not None:
                raise ValueError("--expect requires --remember")
            else:
                result = evaluate_check(json.load(sys.stdin, object_pairs_hook=unique)) if args.check else find(args.find or "")
        elif args.action == "drc":
            from .remedy import evaluate
            from .experience import SOURCE, assess_plan, proposal
            if args.plan:
                from .annuli import propose
                result = propose(args.plan)
                result["experience"]=assess_plan(result,SOURCE.read_bytes())
            elif args.item is not None or args.sixth:
                from .defects import replay as drc_replay
                result = drc_replay(default, args.item)
                result["revision"]=6
            elif args.seventh:
                from .center import latest
                result = latest(default)["drc"]
            elif args.eighth:
                from .sweep import latest
                result = latest(default)["drc"]
            elif not args.evaluate:
                from .widthstudy import latest
                result = latest(default)["drc"]
            else:
                event=json.load(sys.stdin,object_pairs_hook=unique)
                result=proposal(event,evaluate(event))
        elif args.action == "repair":
            from .repair import review as repair_review
            result = repair_review(default, args.item)
        elif args.action == "compare":
            from .manual_review import compare as verify_tenth
            result = verify_tenth(default, args.net)
        elif args.action == "study":
            from .apprentice import replay as study_replay
            result = study_replay(default, args.net)
        elif args.action == "replay":
            from .replay import replay
            result = replay(args.page, args.net, historical=args.historical, fifth=args.fifth, sixth=args.sixth, seventh=args.seventh, eighth=args.eighth)
        elif args.action == "recheck":
            from .recheck import run
            result = run(args.manifest, args.sha256)
        elif args.action == "audit":
            from .audit import inspect
            result = inspect(args)
        else:
            from .experience import branch, protect, star
            case = json.load(sys.stdin, object_pairs_hook=unique)
            result = decide(case)
            if result["decision"] != "INVALID" and star(case):
                result = protect(result, [branch(case)])
    except (ValueError, OverflowError, OSError, KeyError, TypeError, IndexError, EOFError) as exc:
        result = {"decision": "INVALID", "path": ["input", "invalid"],
                  "error": str(exc)[:380], "production": False}
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
    return CODES[result["decision"]]


if __name__ == "__main__":
    sys.exit(main())
