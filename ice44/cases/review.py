"""After evaluation only. Preserve the original ranking and how to disambiguate a miss."""

import json

from ..geometry import require
from .. import reference as ref
from . import tree

REPORT = "c14a9296b9963386e05481955c45e9b6837b4d6e01f3151854bcb90e902a6a7c"
# These hints are only available to the reviewer. They do not rerank search results.
RETRY = {
    "C004": (
        "题面 冻结 隔离",
        "答题前和回读后都要核版本，关键词容易引向旧索引。",
        "先确认是否已经交卷。只出题就转到隔离流程，禁止带检索记录。",
    ),
    "C009": (
        "TX RX 收发层",
        "高速路径数量与每一方向占用的信号层混在了一起。",
        "把收发方向写成 TX、RX，按方向核层号及两侧参考面。",
    ),
    "C010": (
        "过孔名 反面孔",
        "名称一词误导到了通道映射，漏掉孔从哪一侧进入。",
        "先核孔的起止层，再找反面标记及同网引出线作证。",
    ),
    "C014": (
        "参考面 跨分割 R3C",
        "地孔和窗口都涉及回流，但两项量测对象不同。",
        "指定参考面开窗和版本，复算新线段在相邻铜层上的投影。",
    ),
    "C016": (
        "重布 比例 拟合",
        "末版整板计数不能说明多少导线是自主改画。",
        "按保留段与重布中段拆分，只计算两者在平面内的长度。",
    ),
    "C023": (
        "BCM78914 R345",
        "分图和匿名网也有原理图记录，缺少版本信息时容易先命中它们。",
        "补上交换芯片的料号，用两个版本各自装配的电阻交叉核验。",
    ),
    "C024": (
        "F0801 F0808",
        "物料表缺项也可能发生在吸收支路，需要先分清器件类别。",
        "限定连接器与预成型料，比较同一版本的装配清单和总装清单。",
    ),
    "C025": (
        "讲解 证据边界",
        "全程一词命中了导线沿程的测量，误把问题当成走线分析。",
        "查讲者、讲义和对应帧，分别记下画面能支持的结论和未演示的操作。",
    ),
    "C028": (
        "J1 镀覆长槽",
        "贯穿开口包括圆孔与槽，汇总不能回答端子形状是否错误。",
        "限定端子和镀覆长槽，比较特殊焊盘轮廓和同层邻铜。",
    ),
    "C037": (
        "PCIe 弦高收敛",
        "焊盘到线的净距和差分线两根导体之间的净距都含间距一词。",
        "指定 PCIe，逐步减小弦高，对照原始圆弧与折线的间距极限。",
    ),
    "C039": (
        "版本错配 旧索引",
        "数据库文件差异与图纸改版都能造成摘要变化。",
        "先验对象是否来自当前版图，再决定是否排查 SQLite 版本差异。",
    ),
    "C065": (
        "TSC07_RD4",
        "终点长度差与中途峰值都属于偏斜，问句没有指定测量截面。",
        "指定主干和行进方向，沿程记录累计差，单列最大差和终点差。",
    ),
    "C072": (
        "残铜率 L18 L25",
        "哪一层也会命中背钻层号，铜最多缺少明确的统计量。",
        "先按整层残铜率排序，再把局部密度分区单列。",
    ),
}


def evidence():
    path = ref.HERE / "evidence/cases.json"
    require(path.resolve() == path and ref.digest(path) == REPORT, "case evaluation changed")
    data = json.loads(path.read_bytes())
    require(
        data["bank"] == tree.DATA and data["release"] == "BLOCKED" and not data["signoff"],
        "wrong case snapshot",
    )
    return data


def misses(bank):
    data = evidence()
    out = {}
    for tag in ("development", "reserve"):
        block = data[tag]
        path = tree.HERE / block["file"]
        require(path.resolve() == path and ref.digest(path) == block["sha256"], "changed questions")
        questions = json.loads(path.read_bytes())
        for i, (key, question) in enumerate(questions):
            tracks = {}
            for name in ("fts", "hybrid"):
                expected, hits = block[name]["results"][i]
                require(
                    expected == key and key in bank and hits and set(hits) <= bank.keys(),
                    "changed results",
                )
                tracks[name] = dict(
                    top=hits[0], rank=hits.index(key) + 1 if key in hits else None, hits=hits
                )
            if any(v["rank"] != 1 for v in tracks.values()):
                query, cause, solution = RETRY[key]
                out[key] = dict(
                    group=tag,
                    question=question,
                    tracks=tracks,
                    retry=query,
                    cause=cause,
                    solution=solution,
                    case_id=key,
                )
    require(out.keys() == RETRY.keys(), "missing follow-up")
    return out


def verify(bank, path, engine="auto"):
    """Re-run every claimed branch of a browser export. Observations remain self-reported."""
    from hashlib import sha256
    from .index import encode

    def unique(pairs):
        data = dict(pairs)
        require(len(data) == len(pairs), "duplicate export field")
        return data

    require(
        path.is_file() and not path.is_symlink() and path.stat().st_size <= 2 * 1024 * 1024,
        "missing or oversized practice export",
    )
    raw = path.read_bytes()
    record = json.loads(raw, object_pairs_hook=unique)
    require(isinstance(record, dict) and isinstance(record.get("scenario"), dict), "missing case")
    key = record["scenario"].get("id")
    require(type(key) is str and key in bank, "unknown case")
    version = record.get("revision")
    if version is not None:
        require(key == tree.replay(bank, version)["history"][-1]["cases"][0], "wrong revision")
    recovery = record.get("retrieval")
    if recovery is not None:
        require(version is None and key in misses(bank), "no matching retrieval example")
        recovery = misses(bank)[key]
    events = record.get("events")
    require(isinstance(events, list) and 0 < len(events) <= 2048, "empty or excessive history")
    envelope = dict(
        scenario=bank[key],
        scope="after-submission",
        release="BLOCKED",
        signoff=False,
        source=tree.DATA,
        claim="PRACTICE_ONLY",
        revision=version,
        observation="self-reported",
        retrieval=recovery,
        events=events,
    )
    require(encode(envelope) == encode(record), "case, scope or evidence modified")
    history = []
    cache = {}
    previous = None
    for event in events:
        require(isinstance(event, dict), "invalid event")
        branch, retest = event.get("branch"), event.get("retest")
        require(retest is None or previous == "wrong", "unexpected retest")
        require(
            isinstance(branch, str) and (retest is None or isinstance(retest, str)),
            "invalid observation",
        )
        identity = (branch, retest)
        if identity not in cache:
            run = tree.decide(bank, key, branch, retest, engine)
            cache[identity] = {
                k: run[k] for k in ("steps", "status", "branch", "retest", "release", "signoff", "claim")
            }
        require(encode(cache[identity]) == encode(event), "event differs from registered transition")
        history.append(event["status"])
        previous = branch
    return dict(
        scope="after-submission",
        observation="self-reported",
        claim="PRACTICE_ONLY",
        case_id=key,
        status=history[-1],
        engine=tree.flow.select(engine),
        branch_history=history,
        sha256=sha256(raw).hexdigest(),
        release="BLOCKED",
        signoff=False,
    )
