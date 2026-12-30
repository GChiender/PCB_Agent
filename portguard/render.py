"""Package validated Windows evidence into the existing, self-contained comparison."""
from hashlib import sha256
import json
from pathlib import Path

from .replay import START, END, check, verify

HERE = Path(__file__).resolve().parent
WEB = HERE / "web"
DATA = '<script type="application/json" id="data">'
ORIGIN = "c1cc8c46e09e224e025225462bdb7d7502698aef8a4b102a1d1d13ad8a675965"
PROBES = {"current": "7119b2f6cb18986d098999e00e5c1f16924e6383b87de32a37c0f5f0063e0ebb",
          "original": "d6dd260cb20d6800848b517192694ba1d21a50339d1fc4bcef152c807a328be1"}


def pinned(path, expected):
    raw = path.read_bytes()
    check(sha256(raw).hexdigest() == expected, path.name)
    return json.loads(raw)


def prepare(report, snapshots, trials):
    data = json.loads(report.read_bytes())
    data["native"] = {}
    for side in ("current", "original"):
        snap = pinned(snapshots[side], data[side]["snapshot"])
        data["native"][side] = pinned(trials[side], PROBES[side])
        for n in data["nets"]:
            s = n[side]
            for track in s["items"]:
                # This page already has the track coordinates and uses the same 1-based index.
                track.pop("uid")
            if not s["isolation"]:
                continue
            s["markers"] = {}
            for key in s["isolation"]:
                if key.startswith("f"):
                    from shapely.geometry import Polygon
                    idx, island = map(int, key[1:].split("."))
                    zone = snap["filled"][idx-1]
                    check(island == len(zone["points"]) == 1 and zone["net"] == n["id"], key)
                    pt = Polygon(zone["points"][0]).representative_point()
                    s["markers"][key] = [zone["layer"], pt.x, pt.y]
                if key.startswith("v"):
                    via = snap["vias"][int(key[1:])-1]
                    check(via["net"] == n["id"], key)
                    s["markers"][key] = [via["layers"][0], *via["xy"]]
    verify(data)
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).replace("<", "\\u003c")


def render(baseline, payload):
    raw = baseline.read_bytes()
    check(sha256(raw).hexdigest() == ORIGIN, "comparison version")
    check(sha256(payload.encode()).hexdigest() ==
          (HERE / "evidence.sha256").read_text(encoding="ascii").strip(), "report digest")
    s = raw.decode("utf8")
    prev = s.split(DATA, 1)[1].split(END, 1)[0]
    boards = json.loads(prev)
    data = json.loads(payload)
    check(len(data["nets"]) == len(boards["nets"]), "table length")
    for side, board in zip(("original", "current"), boards["boards"], strict=True):
        indices = set()
        for n in data["nets"]:
            name = boards["nets"][n["id"] - 1]
            check(name["name"] == n["name"] and name["id"] == n["id"], "net name")
            for t in n[side]["items"]:
                index = int(t["key"][1:]) - 1
                check(index >= 0 and index not in indices, "track number")
                indices.add(index)
                check(board["ordered"][index] == [t["layer"], t["w"], *t["a"], *t["b"]],
                      side + " " + t["key"])
        check(len(indices) == len(board["ordered"]), "all items")
    for hook, new in [
        ("</style>", (WEB / "view.css").read_text(encoding="utf8") + "\n</style>"),
        ('<a href="#board">布线图</a><a href="#legacy">原版核对</a>',
         '<a href="#board">布线图</a><a href="#ports">接口分路</a><a href="#legacy">原版核对</a>'),
        ('<section id="legacy"', (WEB / "section.html").read_text(encoding="utf8") +
         '\n<section id="legacy"'),
        (DATA, START + payload + END + "\n" + DATA),
        ("legacy:'返回原版核对'", "legacy:'返回原版核对',ports:'返回分路审查'"),
        ('document.documentElement.dataset.loaded="yes";',
         (WEB / "view.js").read_text(encoding="utf8") +
         '\ndocument.documentElement.dataset.loaded="yes";')
    ]:
        check(s.count(hook) == 1, "missing or ambiguous " + hook)
        s = s.replace(hook, new, 1)
    check(prev == s.split(DATA, 1)[1].split(END, 1)[0], "original reports")
    return s.encode("utf8")
