"""Post-freeze review of three saved boards, with no CAD writes."""
from functools import lru_cache
import math
from collections import Counter
from typing import TypedDict
from langgraph.graph import START, END, StateGraph
from langsmith import tracing_context
from .audit import require
from .center import block
from .current import sealed
from .defects import PROJECT
from .experience import evaluate_check
from .trace_measure import centres, overlap

REPORT = "a8cf2d200fccd8a8506e90b6f1b306152dbe3f8c5a127db7db2a94bd4e09ac39"
BOARD = "cbadbdca496506a6fd83c49e3687185ebe63e8f98da896a5587060b5af1769f0"
FREEZE = "97fc978494a69df9c4c9c50c1589735a274c9d3caef0ed89b7b69c2b2e169e5b"
PUB = "4597f3ac08e21c09253b27ca1b9e26aaf3c3d3e2147b6c0d79c0dc6aa555e201"


class Review(TypedDict, total=False):
    record: dict
    requested: str | None
    focus: dict
    summary: dict
    screens: dict
    board_checks: dict
    exposure: dict
    path: list
    decision: dict


def check_seal(s):
    d=s["record"]
    require(d["phase"]=="frozen" and d["release"] is False and d["seal"]==FREEZE, "unsealed")
    require(d["editions"][2]["hash"]==BOARD and d["source"]["after"]==FREEZE and
            d["source"]["issued"]==PUB and d["source"]["shell_equal"] is True, "unverified drawing")
    require(d["source"]["removed_segments"]==7280 and d["source"]["removed_cache"]==127, "question")
    fixed=d["fixed"]["R10"]
    require(all(fixed[k]==0 for k in ("footprints","positions","attrs","pads","holes","drill_sequence","via","zones","edge")),
            "protected objects changed")
    require(len(d["vias"])==441 and len(d["pads"])==893 and sum(x[7]>0 for x in d["pads"])==71, "holes")
    require(sum(row[3]!=row[5] for row in d["vias"])==d["fixed"]["R9"]["via"]==245, "annulus comparison")
    require(len(d["editions"])==3 and len(d["nets"])==170 and
            [r["id"] for r in d["nets"]]==list(range(1,171)) and len({r["name"]for r in d["nets"]})==170,
            "incomplete net index")
    return dict(path=["seal","layout","terminals"])


def nm(v):
    require(type(v) in (float,int) and math.isfinite(v) and abs(v*1e6-round(v*1e6))<1e-5, "nanometre units")
    return round(v*1e6)

def audit_nets(s):
    record=s["record"]
    totals=[0,0,0]
    lengths=[[],[],[]]
    matched=0
    focus=None
    cells=0
    for row in record["nets"]:
        require(row["intent"] and row["review"] and row["risk"] and len(row["v"])==3,"missing review")
        legs=[]
        for i,v in enumerate(row["v"]):
            traces=[]
            for layer,w,x,y,u,t in v["t"]:
                require(type(layer)is int and 1<=layer<=6 and w>=.0889,"invalid layer or width")
                traces.append((layer,nm(w),nm(x),nm(y),nm(u),nm(t)))
            legs.append(traces)
            metrics=centres(traces)
            require((metrics["length"],metrics["turns"],metrics["steps"],metrics["layers"])==
                    (v["length"],v["turns"],v["steps"],v["stack"]), "geometry for "+row["name"])
            for key,source in (("primary","primary"),("min","minimum")):
                value=nm(v[key]) if v[key] is not None else None
                require(value==metrics[source],"width")
            require([[nm(w),n]for w,n in v["widths"]]==metrics["widths"], "length by width")
            lengths[i].append(metrics["length"])
            totals[i]+=len(traces)
        require(row["common"]==[overlap(legs[a],legs[b])for a,b in ((0,1),(0,2),(1,2))],"centreline mismatch")
        require(bool(legs[2])==(row["flag"]!="single"), "unconnected status")
        if legs[2]:matched+=1
        for x in row["cells"]:
            r=x["bevel"]
            extra=2*abs(x["height"])-(8-4*math.sqrt(2))*r
            require(r>0 and abs(x["height"])>2*r and x["pitch"]>4*r and x["d"] in ("E","W","S","N")
                    and abs(x["add"]-extra)<1e-9 and abs(x["inner_gap"]-(x["pitch"]-2*r-x["width"]))<1e-9,
                    "bend ledger")
            cells+=1
        if row["name"]==s.get("requested"):focus=row
    require(totals==[e["count"]for e in record["editions"]]==[7280,3147,4131] and matched==152 and cells==135,
            "incomplete geometry")
    require(all(abs(math.fsum(sums)-e["length"])<1e-8 for sums,e in zip(lengths,record["editions"])),"whole-board length")
    require(s.get("requested") is None or focus is not None,"unknown net name")
    return dict(focus=focus,summary=dict(net_count=170,routed=matched,cells=cells),
                path=s["path"]+["match_all_nets","measure_widths","check_turns"])


def apply_case(item):
    out=evaluate_check(item)
    return {n:out[n] for n in ("decision","keep","avoid","repair","measurement")}

def read_islands(raw,terminals):
    primary=raw.get("first") or {}
    reload=raw.get("reload") or {}
    for item in (primary,reload):
        if item:require(item.get("run") and item.get("pcb"),"unbound observation")
    if primary and reload:
        require(primary["run"]!=reload["run"] and primary["pcb"]==reload["pcb"],"same report or changed board")
    opens=[v.get("unc") for v in (primary,reload)]
    known=[k for k in opens if k is not None]
    observed=max(known) if known and (len(known)==2 or max(known)>0) else None
    return apply_case(dict(kind="island_receipt",terminals=terminals,first=primary.get("count"),
                           reload=reload.get("count"),unconnected=observed))


def measure_cases(d,checks,refs,a4,nets):
    raw=checks["readbacks"]
    fid=raw["fid"]
    require(fid["name"]=="FID2." and list(fid["xy"])==[145260000,94730000],"wrong local rule")
    base=dict(kind="pad_window",clearance=checks["clearance"],
              pad=fid["clear"]/1e6 if fid.get("clear") is not None else None,
              opening=fid["mask"]/1e6 if fid.get("mask") is not None else None)
    xform=dict(kind="tune_receipt",specified=checks["declared"],tolerance=a4["v"][2]["timing"]["limit"])
    pins={p[-1]for p in d["pads"] if p[0]==61}
    xhole=dict(kind="drill_change",floor=checks["drill"],before=checks["v185_before"])
    groups=raw["pairs"]
    for stage,n in [('002',2),('004',6)]:
        for i,name in enumerate(('first','reload')):
            report=groups[stage].get(name)
            if report:
                require(report['pcb']==d['rounds'][n+i]['board'] and len(report['native'])==64 and
                        report['run']==stage+'-'+name and report['unc']==d['rounds'][n+i]['open'],"stale rail measurement")
    examples=[
        ("pad",dict(base,gap=checks["earlier"]),dict(base,gap=checks["current"])),
        ("address",dict(xform,limits=checks["r3_legs"],observed=checks["earlier_fold"],length=checks["earlier_length"]),
                   dict(xform,limits=refs,observed=len(a4["cells"]),length=a4["v"][2]["timing"]["mm"])),
        ("drill",dict(xhole,after=checks["v185_bad"]),dict(xhole,after=checks["v185_before"]))
    ]
    screens={"power":dict(earlier=read_islands(groups["002"],len(pins)),selected=read_islands(groups["004"],len(pins)))}
    for key,fail,admit in examples:
        screens[key]=dict(earlier=apply_case(fail),selected=apply_case(admit))
    return screens


def measured(s):
    d=s["record"]
    checks=d["windows"];nets=d["nets"]
    indices=[{v['id']for v in nets if v['v'][i].get('timing')}for i in range(3)]
    require(indices[0]==indices[1]==indices[2] and len(indices[0])==50,"missing memory measurement")
    screen=Counter(q['v'][2]['timing']['status']for q in nets if q['id']in indices[2])
    require(set(d['screen'])=={"IN","EXCEED","UNKNOWN","REVIEW","NC","ASYNC"}
            and all(d['screen'][k]==screen[k] for k in d['screen'])and sum(screen.values())==50,"changed memory totals")
    a4=nets[21]
    require(a4["name"]=="RAM_A4" and len(a4["cells"])==7,"A4 bend count")
    refs=[nets[i-1]["v"][2]["timing"]["mm"] for i in (115,116)]
    require(checks["reference_legs"]==refs and checks["operated"]==d["editions"][2]["count"],"wrong clock reference")
    masks=[]
    for n in nets:
        for index,v in enumerate(n["v"]):
            timing=v["timing"]
            if not timing or timing["status"] in ("NC","ASYNC"):continue
            require(timing["status"]!="UNKNOWN","unmeasured link")
            observed=max(abs(timing["mm"]-nets[k-1]["v"][index]["timing"]["mm"]) for k in timing["reference"])
            require(abs(observed-timing["delta"])<1e-8,"different endpoint")
            mask=timing["stop"] in ("U4.E7","U4.D3")
            require(timing["status"]==("EXCEED" if observed>timing["limit"] else "REVIEW" if mask else "IN"),"reference budget")
            if mask and index==2:masks.append(n['name'])
    require(set(masks)=={"RAM_LDM","RAM_UDM"},"missing strobe group")
    screens=measure_cases(d,checks,refs,a4,nets)
    return dict(path=s["path"]+["endpoint_budgets","refill_links","pad_rules","review_drill"],screens=screens)


def drill_witness(h, traces):
    """Nearest same-layer centreline projection, in the saved viewer precision."""
    closest=None
    for layer,w,x,y,u,v in traces:
        if layer!=h["layer"]:continue
        dx=u-x;dy=v-y
        span=dx*dx+dy*dy
        require(span>0, "empty trace")
        t=min(1,max(0,((h["x"]-x)*dx+(h["y"]-y)*dy)/span))
        px=x+t*dx;py=y+t*dy
        gap=math.hypot(px-h["x"],py-h["y"])-h["r"]-w/2
        match=[round(gap,9),round(px,8),round(py,8),w]
        if closest is None or match<closest:closest=match
    return closest


def probe_windows(s):
    d=s["record"]
    total=0
    floor=d["windows"]["risk_limit"]
    require(floor==.25,"different drill floor")
    locations={name:(n,x,y,drill/2) for n,x,y,_,drill,_,name in d["vias"]}
    for n,_,x,y,_,_,shape,drill,label in d["pads"]:
        if label=="J3." and drill and shape=="c":
            locations[f"J3@{x},{y}"]=(n,x,y,drill/2)
    for row in d["nets"]:
        seen=set()
        for h in row["holes"]:
            key=h["hole"],h["layer"]
            require(key not in seen and h["net"]!=row["id"] and len(h["gaps"])==3 and
                    locations.get(h["hole"])==(h["net"],h["x"],h["y"],h["r"]),"probe identity")
            seen.add(key)
            total+=1
            for idx,part in enumerate(row["v"]):
                require(drill_witness(h,part["t"])==h["gaps"][idx],"different drill witness")
            require(any(g and g[0]<floor for g in h["gaps"]),"unrelated drill window")
        for i,m in enumerate(row["v"]):
            gaps=[h["gaps"][i][0] for h in row["holes"] if h["gaps"][i] and h["gaps"][i][0]<floor]
            require(len(gaps)==m["combinations"] and (not gaps and m["min_gap"]is None or
                    gaps and m["min_gap"]==min(gaps)),"hole window summary")
    require(total==772,"unmatched drill windows")
    return dict(path=s["path"]+["same_hole_positions"])


def projected(s):
    d=s["record"];sweep=d["sweep"]
    for i,e in enumerate(d["editions"]):
        for tag in ("saved","reload"):
            w=e[tag]
            require(w["input"]==e["hash"] and w["rules"]==PROJECT and w["tool"]=="9.0.9","different reporting scope")
            require(w['errors']+w['warnings']==sum(w['types'].values()) and w['open']==0,"report rollup")
        ring_count=sum((round(v[5 if i==1 else 3]*1e6)-round(v[4]*1e6))<200000 for v in d['vias'])
        require(ring_count==sweep[i]["rings_below"],"ring coverage")
        for field,total in [("events","drill_total"),("combinations","drill_groups")]:
            require(sum(n["v"][i][field]for n in d["nets"])==sweep[i][total],"hole coverage")
    counts=d["editions"][2]["reload"]
    critical=sum(counts["types"].get(k,0)for k in ("shorting_items","tracks_crossing","solder_mask_bridge","clearance"))
    require(critical==sweep[2]["copper"]==0,"not the completed exercise")
    require(len(d["rounds"])==8 and d["rounds"][-1]["board"]==BOARD,"missing revision")
    return dict(board_checks=counts,exposure=sweep[2],path=s["path"]+["native_receipts"])


def final(s):
    block_reason="hold" if s["board_checks"]["errors"] or s["board_checks"]["warnings"] or s["exposure"]["drill_total"] else "review"
    d=s["record"]
    return dict(decision=dict(**s["summary"],decision="BLOCK" if block_reason=="hold" else "REVIEW",
              comparison_state="frozen",engine="langgraph",production=False,timing_verified=False,
              tool_rerun=False,editions=d["editions"],sweep=d["sweep"],layout=d["fixed"]["R10"],
              screens=s["screens"],focus=s["focus"],path=s["path"]+[block_reason]))


@lru_cache(maxsize=1)
def pipeline():
    g=StateGraph(Review)
    last=START
    for fn in (check_seal,audit_nets,measured,probe_windows,projected):
        g.add_node(fn.__name__,fn);g.add_edge(last,fn.__name__)
        last=fn.__name__
    g.add_conditional_edges(last,lambda s:"hold" if s["board_checks"]["errors"] or s["board_checks"]["warnings"] or s["exposure"]["drill_total"] else "review",
                            {"hold":"hold","review":"review"})
    for end in ("hold","review"):
        g.add_node(end,final);g.add_edge(end,END)
    return g.compile()


def compare(page,net=None):
    sealed(page)
    record=block(page.read_bytes().replace(b"\r\n",b"\n"),"ocTenData",REPORT)
    with tracing_context(enabled=False,parent=False):
        return pipeline().invoke(dict(record=record,requested=net))["decision"]
