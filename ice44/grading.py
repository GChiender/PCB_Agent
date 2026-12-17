"""Recount recorded hits without re-fitting or re-running the held-out questions."""

import json

from . import reference as ref, search
from .geometry import require
from .ledger import read


def load():
    return {
        name: read(ref.HERE / "evidence" / (name + ".json"))
        for name in ["retrieval", "rag", "sections", "phrasing", "coverage"]
    }


def score(record, keys, allowed=None):
    cases = record["cases"]
    require([r["target"] for r in cases] == keys and keys, "wrong answer key or order")
    ranks = []
    for row in cases:
        hits = row["hits"]
        require(
            isinstance(hits, list)
            and len(hits) <= 3
            and len(set(hits)) == len(hits)
            and (allowed is None or set(hits) <= allowed),
            "duplicate or out-of-scope result",
        )
        rank = hits.index(row["target"]) + 1 if row["target"] in hits else None
        require(row["rank"] == rank, "wrong rank")
        ranks.append(rank)
    counts = [ranks.count(1), len(ranks) - ranks.count(None), len(ranks)]
    require(counts == [record["top1"], record["top3"], record["total"]], "wrong totals")
    return counts


def verify(data):
    rag, fts, sections = data["rag"], data["retrieval"], data["sections"]
    cards = search.notes()
    keys = {c["id"] for c in cards}
    notes = ref.digest(search.SOURCE)
    questions = read(ref.HERE / "questions.json")
    original = ref.digest(ref.HERE / "questions.json")
    require(
        len(keys) == 89
        and set(questions) == keys
        and all(data[k]["notes"] == notes for k in ("retrieval", "phrasing", "sections", "coverage"))
        and fts["questions"] == sections["queries"] == original,
        "changed notes or questions",
    )
    references = sum(len(c["refs"]) for c in cards)
    require(
        references == rag["validated_refs"]
        and sections["cards"] == rag["index"]["source_sha256"]
        and rag["index"]["cards"] == 202
        and rag["blind"]["cards"] == 15
        and rag["blind"]["ice_cards"] == 0
        and rag["blind"]["source_sha256"] != sections["cards"],
        "wrong index, references or blind overlap",
    )
    require([c["question"] for c in rag["cases"]] == list(questions.values()), "wrong text")
    initial = score(dict(rag, total=rag["probes"]), list(questions))
    scoped = score(sections["ice44"], list(questions), keys)
    public = fts["public_fts"]
    require(set(public["cases"]) == keys, "incomplete FTS control")
    public_cases = [
        dict(target=k, hits=h, rank=h.index(k) + 1 if k in h else None)
        for k, h in public["cases"].items()
    ]
    fscore = score(dict(public, cases=public_cases, total=len(keys)), list(public["cases"]), keys)
    report = dict(
        status="LOOKUP_ONLY",
        references=references,
        blind_overlap=rag["blind"]["ice_cards"],
        direct=dict(local_e5=initial, scoped=scoped, public_fts=fscore),
    )
    for label, filename in [("phrasing", "paraphrases.json"), ("coverage", "coverage.json")]:
        path = ref.HERE / filename
        targets = [k for k, _ in read(path)]
        require(data[label]["questions"] == ref.digest(path) and set(targets) <= keys, "changed prompts")
        report[label] = {
            m: score(data[label][m], targets, keys if m == "public_fts" else None)
            for m in ("local_e5", "public_fts")
        }
        if label == "phrasing":
            require(sections["phrases"] == ref.digest(path), "changed scope questions")
            report[label]["scoped"] = score(sections[label], targets, keys)
    return report


def audit():
    return verify(load())


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2))
