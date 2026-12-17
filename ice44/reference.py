"""IceCube v1.0.0 SMB only. Never treat drill charts as executable jobs."""

import hashlib
import math
import re
import subprocess
from pathlib import Path

from .geometry import require

HERE = Path(__file__).resolve().parent
PROMPT = "803e489e8bb9504784c350223f54f94b9d55d2180248cbd4d81661d8f8fa6e4a"
FROZEN = "eb815f1a01f53c130e19e19ef9e2051da5002703da2dd296b3e0eab07dcec3d8"
INPUTS = {
    "ice-tla.xls": "47b37d39d6689eb4226b53f2f6bb89ab51a488ecac9fe74a5ca28b4ce0cc026d",
    "assembly.stp": "ff4bd13885718f2ebc519e042b96dfa25d2d92b2dc910b8b7a7cbaa150e96001",
    "assembly.pdf": "7c0697c190340cd0d21cdaba411ca54f9a1d4f0d1a2fb83e0ab5224931b25bc7",
    "ice.pdf": "53729ba91dbaee29d698835e8fec04c286213ad9ff67289118ce089f26f2d5a2",
    "icesmb.brd": "cfcd265881eef64772251e2d67f44f81c9eea7b9242ccb12b347ae78748b0c6d",
    "icesmb.pdf": "fbaa563636fc12615af34b50a86778a640c3a0032ce1d79a6336a452398bb116",
    "icesmb.xlsx": "84503fd65bc503cf5c497dfc35ff0e2a926faf577aebef98006a2ae6a45d65f3",
}
UNIT = 0.000254  # raw coordinates to mm, independently checked against the board envelope
TX = (5, 7, 9, 11)
RX = (16, 18, 20, 22)
PAD = "V006C016P_ANTI24_1-26NSM"


def digest(path):
    sha = hashlib.sha256()
    require(path.is_file() and not path.is_symlink(), f"invalid file {path.name}")
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def frozen(root=HERE):
    base = root / "attempt"
    sums = base / "SHA256SUMS"
    require(digest(root / "PROMPT.md") == PROMPT, "question changed")
    require(digest(sums) == FROZEN, "initial snapshot changed")
    for line in sums.read_text().splitlines():
        expected, name = line.split("  ")
        require(digest(base / name) == expected, f"frozen answer changed: {name}")
    return True


def sources(root):
    for name, sha in INPUTS.items():
        require(digest(root / name) == sha, f"wrong release or damaged source: {name}")
    return dict(INPUTS)


def length(row):
    """xy only. Angles in the BRD frame, before mirroring Y for the screen."""
    x1, y1, x2, y2, t, x, y, r = row[6:]
    if not t:
        return UNIT * math.hypot(x2 - x1, y2 - y1)
    a, b, c, d = x1 - x, y1 - y, x2 - x, y2 - y
    require(
        t in (-1, 1) and r > 0 and max(abs(math.hypot(a, b) - r), abs(math.hypot(c, d) - r)) < 0.0001,
        "bad arc radius",
    )
    theta = (-t * math.atan2(a * d - b * c, a * c + b * d)) % math.tau
    require(0 < theta < math.radians(91), "unexpected sweep on this TSC chain")
    return UNIT * r * theta


def check_route(name, lines, via, terminals, pdf):
    require(lines and len(via) == len(terminals) == 2, f"{name} missing objects")
    chain, net, sub, z = lines[0][:4]
    require(net and sub == 6 and z + 1 in (TX if "_TD" in name else RX), f"{name} layer")
    require(
        all(r[:4] == [chain, net, sub, z] and r[5] in (470, 590) for r in lines),
        f"{name} chain split or wrong trace type",
    )
    require(all(a[8:10] == b[6:8] for a, b in zip(lines, lines[1:])), f"{name} discontinuity")
    ends = {tuple(lines[0][6:8]), tuple(lines[-1][8:10])}
    require(len(ends) == 2 and ends == {tuple(v[2:4]) for v in via}, f"{name} missed launch")
    # The wrapper value is an observed correlation for these TSC nets, not a file spec.
    for v in via:
        require(v[1] == net and v[6:] == [PAD, 26, (26 - (z + 1)) * 256, 600], f"{name} via mismatch")
    require({p[3] for p in terminals} == set(pdf) and len(set(pdf)) == 2, f"{name} wrong pins")
    found = set()
    for p in terminals:
        covered = [(x, y) for x, y in ends if p[4] <= x <= p[6] and p[5] <= y <= p[7]]
        require(len(covered) == 1 and p[2] == net and p[8] == 0, f"{name} terminal box")
        found.update(covered)
    require(found == ends, f"{name} launches do not cover both terminal boxes")
    return math.fsum(map(length, lines))


def connector(text):
    """Parse two connectors per page. Pin name/number columns must agree."""
    parts = re.findall(r"\bJ\d+\b", text)
    require(len(set(parts)) == len(parts) == 2, "duplicate or missing connector")
    pins = {}
    pending = []
    for line in text.splitlines():
        nets = re.findall(r"\bTSC\d\d_[RT]D\d[PN]\b", line)
        cols = [s for s in line.split() if re.fullmatch(r"[A-H]\d+", s)]
        if not (nets or pending):
            continue
        if pending:
            require(not nets, "missing wrapped row")
            nets, pending = pending, []
        elif not cols:
            pending = nets
            continue
        require(len(nets) == 4 and len(cols) == 8 and cols[::2] == cols[1::2], "malformed pin row")
        for i, (net, pin) in enumerate(zip(nets, cols[::2])):
            require(net not in pins, "duplicate cable net")
            pins[net] = parts[i // 2] + "." + pin
    require(not pending and len(set(pins.values())) == len(pins), "incomplete connector")
    return pins


def variant_diff(a, b):
    return {
        "first_only": sorted(a.keys() - b.keys()),
        "second_only": sorted(b.keys() - a.keys()),
        "changed": sorted(k for k in a.keys() & b.keys() if a[k] != b[k]),
    }


def pdf_text(path):
    raw = subprocess.check_output(["pdftotext", "-layout", "-enc", "UTF-8", str(path.resolve()), "-"])
    return raw.decode().strip("\f").split("\f")


def expected():
    return {
        f"TSC{i:02}_{d}D{lane}{pol}"
        for i in range(64)
        for d in "RT"
        for lane in range(8)
        for pol in "PN"
    }


def schematic(pages):
    require(
        len(pages) == 178 and all("R4118-G0041-08" in p and "R4118-G0001-08-SC" in p for p in pages),
        "incorrect schematic title block",
    )
    end = {}
    for page in range(119, 127):
        s = pages[page - 1]
        require(re.search(r"\bU1\b", s), "missing ASIC")
        cable = pages[page + 44]
        j = connector(cable)
        assemblies = set(re.findall(r"\bR4118-F\d+-\d+\b", cable))
        require(len(assemblies) == 1, "unknown cable assembly")
        # Separate the pin FUNCTION from the NET printed outside the symbol.
        # Two labels on p.119 line-wrap one row up in pdftotext -layout.
        if page == 119:
            require(re.search(r"TSC7_RD1P\s+TSC7_TD1P\s+H\s+164G7>", s), "unexpected PDF text order")
            s, count = re.subn(
                r"TSC06_RD1P\s+DJ183\s+DK202\s+TSC06_TD5P",
                "TSC06_RD1P DJ183 TSC7_RD1P TSC7_TD1P DK202 TSC06_TD5P",
                s,
            )
            require(count == 1, "ambiguous wrapped ball")
        rd = re.findall(r"\b(TSC\d\d_RD\d[NP])\s+([A-Z]{1,2}\d+)\s+(TSC\d+_RD\d[NP])\b", s)
        td = re.findall(r"\b(TSC\d+_TD\d[NP])\s+([A-Z]{1,2}\d+)\s+(TSC\d\d_TD\d[NP])\b", s)
        require(len(rd) == len(td) == 128 and len(j) == 256, "missing schematic labels")
        for net, ball, func in rd + [t[::-1] for t in td]:
            require(net not in end and net in j, "duplicate/missing cable net")
            end[net] = {
                "pads": ("U1." + ball, j[net]),
                "function": func,
                "sheets": [page, page + 45],
                "harness": next(iter(assemblies)),
            }
    require(
        set(end) == expected()
        and len({v["function"] for v in end.values()}) == 2048
        and len({p for v in end.values() for p in v["pads"]}) == 4096,
        "endpoint alias",
    )
    return end


def checked_tables(folder):
    """Bind every derived input to the public comparison, including orientations."""
    import json

    frozen()
    manifest = json.loads((HERE / "evidence/tables.json").read_bytes())
    require(
        len(manifest) == 16 and manifest["reference.json"] == digest(HERE / "evidence/reference.json"),
        "incomplete evidence registry",
    )
    for name, sha in manifest.items():
        require(digest(folder / name) == sha, "unverified comparison input: " + name)
    return manifest
