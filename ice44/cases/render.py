"""Rebuild the offline decision reader with embedded, verified practice transitions."""

import json
from pathlib import Path
import sys

from ..geometry import require
from . import tree, review


def packet():
    bank = tree.load()
    # One trace per observation, independent of text. The UI supplies no gate logic.
    states = {}
    for choice, t in (
        ("wrong", None),
        ("wrong", "failed"),
        ("wrong", "matched"),
        ("right", None),
        ("unknown", None),
    ):
        r = tree.decide(bank, "C035", choice, t, "python")
        states[t or choice] = {
            k: r[k] for k in ("steps", "status", "branch", "retest", "release", "signoff", "claim")
        }
    history = tree.replay(bank)["history"]
    return dict(
        bank=bank,
        types=tree.KINDS,
        history=history,
        misreads=review.misses(bank),
        states=states,
        sha=tree.DATA,
        summary=review.evidence()["kinds"],
    )


def html():
    def read(name):
        return (tree.HERE / name).read_text(encoding="utf-8")

    data = json.dumps(
        packet(), ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False
    )
    data = data.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    template = read("template.html")
    for token, value in (
        ("%%STYLE%%", read("style.css")),
        ("%%CODE%%", read("ui.js")),
        ("%%BANK%%", data),
    ):
        require(template.count(token) == 1, "missing reader block")
        template = template.replace(token, value)
    return template


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("python3 -m ice44.cases.render NEW.html")
    with Path(sys.argv[1]).open("xb") as out:
        out.write(html().encode("utf-8"))
