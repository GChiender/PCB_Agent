"""Compare the 500 cases and trial outcomes against the frozen paired run."""

import argparse
from collections import Counter
from hashlib import sha256
import json

from ..geometry import require
from . import tree, review
from .index import encode


def exercise(engine):
    bank = tree.load()
    expected = review.evidence()["paths"]
    data = []
    for key in bank:
        for choice, retest in (
            ("wrong", None),
            ("wrong", "failed"),
            ("wrong", "matched"),
            ("right", None),
            ("unknown", None),
        ):
            actual = tree.decide(bank, key, choice, retest, engine)
            require(
                actual.pop("engine") == engine
                and actual["release"] == "BLOCKED"
                and not actual["signoff"],
                "case execution not registered",
            )
            data.append(actual)
    results = dict(
        engine=engine,
        paths=len(data),
        results=Counter(r["status"] for r in data),
        sha256=sha256(encode(data).encode()).hexdigest(),
    )
    require(
        all(expected[k] == results[k] for k in ("paths", "results", "sha256")), "state machine drift"
    )
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--engine", choices=("langgraph", "python"), default="python")
    print(json.dumps(exercise(p.parse_args().engine), indent=2))
