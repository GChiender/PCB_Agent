"""Re-read the two full Linux checks of the actual R12 returned from Windows."""

from datetime import datetime
from hashlib import sha256
import re
from tempfile import TemporaryDirectory
from pathlib import Path

from .. import ledger, locate, pack, reference as ref, verdict
from ..geometry import require
from . import audit_station

NAME = "S44-return-drc.zip"
MEMBERS = (
    "reader/S44-R12.lht",
    "reader/model.json",
    "reader/model12.json",
    *(
        "reader/native/" + k
        for k in (
            "editor.stat",
            "read.log",
            "load.log",
            "stat.log",
            "roundtrip.lht",
            "nets.tdx",
            "stackup.tdx",
        )
    ),
    *(
        folder + "/" + k
        for folder in ("drc-plain", "drc-objects")
        for k in ("whole.log", "findings.json", "rats.lht")
    ),
    "locations/locations.json",
    "locations/positions.json",
)


def fact(name):
    return ledger.read(ref.HERE / "evidence" / (name + ".json"))


def normalized(stat):
    matches = list(re.finditer(rb"(?m)^\t\tdate=\{([0-9-]+ [0-9:]+ UTC)\}$", stat))
    require(len(matches) == 1, "unrecognized editor date")
    m = matches[0]
    datetime.strptime(m[1].decode("ascii"), "%Y-%m-%d %H:%M:%S UTC")
    return stat[: m.start(1)] + b"DATE" + stat[m.end(1) :]


def reader(root, windows, baseline):
    """Check provenance and model without discarding any other metadata."""
    verdict.seal(ref.HERE)
    win = fact("win_station")
    master = root / "reader"
    require(
        ref.digest(windows / "run.json") == win["receipt_sha256"]
        and audit_station.receipt(ledger.read(windows / "run.json")) == 78,
        "different Windows input",
    )
    fixed = fact("model12")
    require(
        ref.digest(windows / "S44-R12.lht")
        == ref.digest(master / "S44-R12.lht")
        == fixed["source"]
        == win["model"]
        == win["receipt"]["versions"]["R12"],
        "wrong return",
    )
    model = ledger.read(master / "model12.json")
    current = model["roundtrip"]["evidence"]
    before = fixed["roundtrip"]["evidence"]
    require(
        ref.digest(master / "model.json")
        == "60b11c84d6be2e3d82cae1607aed814de91a6a575d83363beeee6b2b60bce7a1"
        and ref.digest(baseline) == before["editor.stat"],
        "wrong model or baseline",
    )
    for name, want in current.items():
        require(name in before and ref.digest(master / "native" / name) == want, "changed native output")
    stat = master / "native/editor.stat"
    require(
        current["editor.stat"] != before["editor.stat"]
        and normalized(stat.read_bytes()) == normalized(baseline.read_bytes()),
        "unexplained editor change",
    )
    current["editor.stat"] = before["editor.stat"]
    require(
        fixed == model
        and all(not (master / "native" / (p + ".log")).read_bytes() for p in ("read", "load", "stat")),
        "editor returned different model",
    )
    return sha256(normalized(stat.read_bytes())).hexdigest()


def summarize(root, where):
    """The registered three logs and the two further checks have separate timing sequences."""
    old = fact("locations12")
    loc = ledger.read(where / "locations.json")
    plain, tagged = [ledger.read(root / k / "findings.json") for k in ("drc-plain", "drc-objects")]
    updated = dict(old, plain=plain["log_sha256"], tagged=tagged["log_sha256"])
    require(
        updated == loc and ref.digest(where / "positions.json") == old["index"], "different coordinates"
    )
    packet = dict(
        source=old["source"],
        where="Linux",
        windows_editor="NOT_RUN",
        windows_receipt=fact("win_station")["receipt_sha256"],
        terminal_checks=78,
        plain=plain,
        tagged=tagged,
        findings=loc["findings"],
        objects=loc["objects"],
        positions=loc["index"],
        matched_spans=loc["matched_separate_spans"],
        any_TSC=loc["any_TSC"]["pair hole"],
        proof=verdict.PROOF,
        status="HOLD",
        release="BLOCKED",
        signoff=False,
    )
    validate(packet)
    return packet


def validate(info):
    old = fact("locations12")
    base = fact("whole")["R12"]
    logs = {old["plain"], old["tagged"], fact("third12")["rebuilt"]["log_sha256"]}
    for key in ("plain", "tagged"):
        item = info[key]
        verdict.validate_revision(12, fact("model12"), item)
        require(item == dict(base, log_sha256=item["log_sha256"]), "new run differs from R12")
        logs.add(item["log_sha256"])
    win = fact("win_station")
    require(
        len(logs) == 5
        and info["positions"] == old["index"]
        and info["windows_receipt"] == win["receipt_sha256"]
        and info["source"] == old["source"] == win["model"]
        and info["windows_editor"] == win["receipt"]["pcb_rnd"] == "NOT_RUN"
        and info["where"] == "Linux"
        and info["proof"] == verdict.PROOF
        and info["terminal_checks"] == 78
        and info["release"] == "BLOCKED"
        and not info["signoff"]
        and info["status"] == "HOLD"
        and info["findings"] == info["matched_spans"] == 621
        and info["objects"] == 1242
        and info["any_TSC"] == 72,
        "return record mismatch",
    )


def analyze(root, windows, baseline, graph, drill, out):
    stat = reader(root, windows, baseline)
    locate.run(root / "reader", root / "drc-plain", root / "drc-objects", graph, drill, out, revision=12)
    return dict(summarize(root, out), stat_without_date=stat)


def saved():
    info = fact("returned_drc")
    validate(info)
    entries = info["archive"]["entries"]
    require(
        set(entries) == set(MEMBERS)
        and entries["reader/S44-R12.lht"]["sha256"] == info["source"]
        and entries["reader/native/roundtrip.lht"]["sha256"] == info["tagged"]["editor_input"]
        and entries["locations/positions.json"]["sha256"] == info["positions"],
        "unsafe packet",
    )
    for folder, run in (("drc-plain", "plain"), ("drc-objects", "tagged")):
        require(
            entries[folder + "/whole.log"]["sha256"] == info[run]["log_sha256"]
            and entries[folder + "/rats.lht"]["sha256"] == info[run]["rats_sha256"],
            "wrong native files",
        )
    return info


def verify(path):
    require(path.resolve() == path.absolute() and path.is_file(), "missing return archive")
    return pack.verify(path, saved()["archive"])


def restore(path, windows, baseline, graph, drill, scratch):
    """Read back every archived file and reconstruct the 621 object pairs from the two reports."""
    info = saved()
    with TemporaryDirectory(dir=scratch) as tmp:
        root = Path(tmp)
        outputs = {key: root / key for key in MEMBERS}
        for file in outputs.values():
            file.parent.mkdir(exist_ok=True, parents=True)
        pack.verify(path, info["archive"], outputs)
        result = analyze(root, windows, baseline, graph, drill, root / "repeat")
        require(
            dict(result, archive=info["archive"]) == info
            and all(
                ref.digest(root / "locations" / k) == ref.digest(root / "repeat" / k)
                for k in ("locations.json", "positions.json")
            ),
            "different DRC association",
        )
        return {
            k: result[k]
            for k in (
                "source",
                "where",
                "windows_editor",
                "objects",
                "positions",
                "findings",
                "matched_spans",
                "any_TSC",
                "status",
                "release",
                "signoff",
            )
        }
