"""Dispatch the fixed 72-step disclosed reconstruction, never commands from notes or questions."""

from dataclasses import fields
import os
from pathlib import Path
import subprocess
import sys

from . import compare, flow, ledger, reconstruct, reference as ref, repeat, verdict
from .geometry import require

EDGES = {"start": ("tool",), "tool": ("inspect",), "inspect": ("tool", "finish"), "finish": ()}


def expected_revision(cmd):
    if cmd[2] == "ice44.refined" and "--eda" in cmd:
        return int(cmd[6].removeprefix("r"))
    if cmd[2:4] in (("ice44.stitch", "draw"), ("ice44.masks", "build")):
        return int(cmd[-1].removeprefix("r"))
    return {"ice44.pcie": 8, "ice44.widen": 9, "ice44.balance": 10, "ice44.islands": 11}.get(cmd[2])


def check_output(dest, cmd, history, expected):
    keys = []
    if number := expected_revision(cmd):
        require(number == 4 + len(history), "unexpected candidate order")
        event = verdict.inspect(ref.HERE, number, history)
        key = f"r{number}/S44-R{number}.lht"
        require(
            ref.digest(dest / key) == event["source"] == expected[key],
            "drawing differs from historical DRC input",
        )
        history = [*history, event]
        keys.append(key)
    if cmd[2] == "ice44.guided":
        keys.append("r3f/S44-R3.lht")
    if cmd[2:4] == ("ice44.stitch", "editor") or (cmd[2] == "ice44.refined" and "--eda" in cmd):
        folder = cmd[5] if cmd[2] == "ice44.stitch" else cmd[6]
        keys.extend(f"{folder}/native/{f}" for f in ("roundtrip.lht", "nets.tdx", "stackup.tdx"))
    for key in keys:
        require(ref.digest(dest / key) == expected[key], "changed editor return " + key)
    return history, keys


def execute(dest, commands, env, engine):
    """Internal runner. The CLI always derives commands from reconstruct.steps."""
    engine = flow.select(engine)
    require(commands, "empty build")
    dest.mkdir(mode=0o700)
    logs = dest / "runs"
    logs.mkdir()
    pins = repeat.pins()

    def step(stage, state):
        result = dict(state["report"])
        i = len(result["steps"])
        route = "end"
        try:
            if stage == "start":
                result.update(history=[], checked=[])
                route = "tool"
            elif stage == "tool":
                args = commands[i]
                print(f"Step {i + 1}/{len(commands)} {args[2]}", file=sys.stderr, flush=True)
                with (logs / f"{i + 1:03}.log").open("xb") as log:
                    subprocess.run(
                        args,
                        cwd=dest,
                        env=env,
                        check=True,
                        stdin=subprocess.DEVNULL,
                        stdout=log,
                        stderr=subprocess.STDOUT,
                    )
                route = "inspect"
            elif stage == "inspect":
                args = commands[i]
                history, keys = check_output(dest, args, result["history"], pins)
                result.update(
                    history=history,
                    checked=[*result["checked"], *keys],
                    steps=[*result["steps"], args[2]],
                )
                event = dict(
                    number=i + 1,
                    task=args[2],
                    checked=keys,
                    candidate=history[-1]["revision"] if history else None,
                )
                compare.save(logs / f"{i + 1:03}.json", event)
                route = "tool" if i + 1 < len(commands) else "finish"
            else:
                require(
                    stage == "finish" and i == len(commands) == 72 and len(result["history"]) == 9,
                    "incomplete reconstruction",
                )
                inspected = repeat.audit(dest)
                require(
                    inspected
                    == ledger.read(dest / "repeat.json")
                    == ledger.read(ref.HERE / "evidence/repeat.json"),
                    "rebuild proof differs",
                )
                verdict.seal(ref.HERE)
                result.update(verdict.assess(ref.HERE, result["history"][-1]["source"]))
                result.update(
                    status="HOLD",
                    verified=inspected["matched"],
                    bytes=inspected["bytes"],
                    full_board="REBUILT",
                    whole_drc="HISTORICAL_MATCH_ONLY",
                )
            require(route == "end" or route in EDGES[stage], "unknown transition")
        except (OSError, KeyError, IndexError, ValueError, subprocess.CalledProcessError) as exc:
            why = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
            result.update(
                status="RETURN", failed_at=stage, failed_step=min(i + 1, len(commands)), error=why
            )
            route = "end"
        return flow.State(report=result, route=route)

    report = flow.drive("rebuild", engine, EDGES, step, 2 * len(commands) + 5)
    compare.save(dest / "run.json", report)
    return report


def run(cfg, standard, dest, *, engine="auto"):
    env = reconstruct.prepare(cfg, dest)
    require(standard.is_file() and os.access(standard, os.X_OK), "missing standard Python")
    require(
        compare.reader_digest(cfg.reader) == compare.READER_DIGEST, "reader sources or license changed"
    )
    verdict.seal(ref.HERE)
    version = subprocess.check_output(
        [standard, "-IB", "-c", "import sqlite3;print(sqlite3.sqlite_version)"], text=True, timeout=30
    ).strip()
    require(
        version == "3.53.2", "to match the byte-pinned database give --base a Python using SQLite 3.53.2"
    )
    commands = list(reconstruct.steps(cfg, standard=standard))
    return execute(dest, commands, env, engine)


def options(sub):
    p = sub.add_parser("rebuild", help="交卷后由本机 EDA 从受控原件顺序重建整板")
    for item in fields(reconstruct.Inputs):
        p.add_argument("--" + item.name, type=Path, required=True)
    p.add_argument(
        "--base", type=Path, default=Path(sys.executable), help="使用 SQLite 3.53.2 的 Python"
    )
    p.add_argument("--plan", action="store_true", help="只列步骤，不创建文件")
    p.add_argument("dest", type=Path, help="仓库外不存在的私有目录")


def dispatch(args):
    cfg = reconstruct.Inputs(*(getattr(args, f.name).absolute() for f in fields(reconstruct.Inputs)))
    base = args.base.absolute()
    if args.plan:
        rows = [
            dict(tool=cmd[2], revision=expected_revision(cmd))
            for cmd in reconstruct.steps(cfg, standard=base)
        ]
        return dict(status="PLAN", steps=rows, release="BLOCKED")
    return run(cfg, base, args.dest.absolute(), engine=args.engine)
