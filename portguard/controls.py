"""Reconcile reported DRC instances with physical objects and poured copies."""
from collections import Counter
from hashlib import sha256
import json

from shapely import union_all

from .audit import digest, read_pinned, require
from .copper import solid
from .signals import REVIEW


def zone_delta(a, b):
    changed = []
    for old, new in zip(a["filled"], b["filled"], strict=True):
        require(all(new[k] == old[k] for k in ("uid","layer","net","priority")),
                "zone or priority changed")
        if old["points"] == new["points"]:
            continue
        left, right = [union_all([solid(p) for p in item["points"]]) for item in (old, new)]
        delta = left.symmetric_difference(right)
        changed.append(dict(uid=new["uid"], net=new["net"], layer=new["layer"],
                            area=delta.area, bounds=[] if delta.is_empty else list(delta.bounds)))
    return changed


def physical(gaps):
    """One directed drill/copper UUID pair across its affected layers, plus annular rings."""
    objects = {}
    for hit in gaps["drills"]:
        key = (hit["drill"], hit["copper"])
        require(key not in objects, "duplicate drill identity")
        objects[key] = (hit["mm"], hit["layers"], hit["nets"], hit["xy"])
    for ring in gaps["rings"]:
        key = (ring["uid"],)
        require(key not in objects, "duplicate via identity")
        objects[key] = (ring["width"], ring["net"], ring["xy"])
    return objects


def pairs_delta(before, side):
    a, b = physical(before["gaps"]), physical(side["gaps"])
    def encode(pairs):
        return [[key, pairs[key]] for key in sorted(pairs)]

    added, missing = sorted(b.keys()-a.keys()), sorted(a.keys()-b.keys())
    changed = sorted(k for k in a.keys() & b.keys() if a[k] != b[k])
    # Keep multiplicity. Parallel KiCad checks may list different subsets.
    def reported(d):
        return Counter((q["type"], q["severity"], tuple(sorted(t["uuid"] for t in q["items"])))
                       for q in d["report"]["violations"])
    old, new = reported(before), reported(side)
    def diff(counts):
        return [dict(kind=k, severity=s, objects=names, rows=n)
                for (k,s,names),n in sorted(counts.items())]
    def key(data):
        return sha256(json.dumps(encode(data),separators=(",",":")).encode()).hexdigest()
    changes = sorted(set(added+missing+changed))
    return dict(drill_pairs=len(side["gaps"]["drills"]), rings=len(side["gaps"]["rings"]),
                before_digest=key(a), digest=key(b), extra=len(added), missing=len(missing),
                changed=len(changed), delta=[dict(objects=k, prior=a.get(k), current=b.get(k)) for k in changes],
                appeared=diff(new-old), disappeared=diff(old-new))


def validate_pour(source, refill):
    require(all(source[k] == refill[k] for k in ("version","schema","unit","layer_count","netnames",
                                                  "pads","vias")), "refill changed layout")
    # KiCad may serialize straight segments in a different order.
    def tracks(s):
        result = {t["uid"]:t for t in s["tracks"]}
        require(len(result)==len(s["tracks"]),"duplicate stroke")
        return result
    require(tracks(source) == tracks(refill), "refill changed traces")


def controls(folder, pins, boards, rows):
    def read(side, key):
        return read_pinned(folder/side/key, pins[side][key], side + " " + key)

    poured, saved = {}, {}
    for side in ("before", "after"):
        saved[side] = read(side, "snapshot.json")
        poured[side] = read(side, "refill.json")
        require(poured[side]["sha256"] == digest(folder/side/"Refilled.kicad_pcb"), "wrong poured board")
        validate_pour(saved[side], poured[side])
    require(poured["after"] == read("refilled","snapshot.json"), "different refill check")
    raw = read("after","scope.json")
    hand = read("after","hand.json")
    require(hand["candidate_sha256"] == saved["after"]["sha256"]
            and hand["source_sha256"] == raw["intermediate"], "wrong handoff")
    old = {t["uid"]:t for t in saved["before"]["tracks"]}
    new = {t["uid"]:t for t in saved["after"]["tracks"]}
    require(sorted(old.keys()-new.keys()) == raw["deleted"] and
            Counter(t["uid"] for t in raw["added"]) == Counter(new.keys()-old.keys()), "stale change record")
    for item in raw["added"]:
        require(all(item[k] == new[item["uid"]][k] for k in ("layer","w","a","b")), "incorrect vertex")
    delta = zone_delta(poured["before"],poured["after"])
    require(raw["controlChanges"] == zone_delta(saved["before"],poured["before"]) and
            raw["rebuildChanges"] == zone_delta(saved["after"],poured["after"]) and
            raw["differential"] == delta and raw["refill_open"] == poured["after"]["ratsnest"],
            "unverified zone change")
    for n in REVIEW:
        require(all(rows[n-1][side]["facts"]["inspection"]["study"] for side in pins), "review missing")
    objects = {side:pairs_delta(boards["before"], boards[side]) for side in ("after","refilled")}
    return dict(production=False, reviewed=REVIEW, differential=delta, objects=objects,
                control_board=poured["before"]["sha256"],
                filled_board=poured["after"]["sha256"], filled_open=poured["after"]["ratsnest"])
