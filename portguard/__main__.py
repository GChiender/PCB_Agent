"""Machine-readable CLI. Exit 0 is a scoped screen only, never a fabrication release."""
import argparse
import json
import sys
from pathlib import Path

from .flow import decide

CODES = {"PASS": 0, "INVALID": 2, "BLOCK": 3, "REVIEW": 4}


def unique(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate field " + k)
        out[k] = v
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description="Review PCB branch topology and track widths, read only")
    cmd = parser.add_subparsers(dest="action", required=True)
    cmd.add_parser("case", help="Read one measured case as JSON on stdin")
    board = cmd.add_parser("audit", help="Compare two pinned KiCad snapshots with their DRC receipts")
    for name in ("--current", "--current-dir", "--original", "--original-dir", "--policy"):
        board.add_argument(name, type=Path, required=True)
    recheck = cmd.add_parser("recheck", help="Measure the pinned revision bundle, including its native trials")
    recheck.add_argument("manifest", type=Path)
    recheck.add_argument("--sha256", required=True)
    replay_cmd = cmd.add_parser("replay", help="Re-run the graph over the sealed report without KiCad")
    default = Path(__file__).resolve().parents[1] / "notes" / "Blind6" / "index.html"
    replay_cmd.add_argument("page", type=Path, nargs="?", default=default)
    replay_cmd.add_argument("--net", help="Include both paths for an exact net name, retaining the board verdict")
    replay_cmd.add_argument("--historical", action="store_true", help="Replay the original frozen exercise only")
    args = parser.parse_args(argv)
    try:
        if args.action == "replay":
            from .replay import replay
            result = replay(args.page, args.net, historical=args.historical)
        elif args.action == "recheck":
            from .recheck import run
            result = run(args.manifest, args.sha256)
        elif args.action == "audit":
            from .audit import inspect
            result = inspect(args)
        else:
            result = decide(json.load(sys.stdin, object_pairs_hook=unique))
    except (ValueError, OSError, KeyError, TypeError, IndexError, EOFError) as exc:
        result = {"decision": "INVALID", "path": ["input", "invalid"],
                  "error": str(exc)[:380], "production": False}
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
    return CODES[result["decision"]]


if __name__ == "__main__":
    sys.exit(main())
