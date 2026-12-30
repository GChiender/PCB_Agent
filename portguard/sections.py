"""Read-only centre, clearance and series-width screens. Dimensions in mm."""
from typing import Literal
from pydantic import Field

from .audit import require
from .experience import Record
from .fanout import measure


class Span(Record):
    kind: Literal["span"]
    ends: list[list[float]] = Field(min_length=2,max_length=2)
    points: list[list[float]] = Field(min_length=2,max_length=129)
    widths: list[float] = Field(min_length=1,max_length=128)
    context: Literal["open","matched","power_loop","ambiguous","junction","topology","unknown"]
    contacts: int | None = Field(ge=0)
    # Actual path and its full-width centre chord, in this order:
    # other solid copper, foreign hole wall, other pour, edge.
    actual: list[float | None] = Field(min_length=4,max_length=4)
    direct: list[float | None] = Field(min_length=4,max_length=4)
    zone_limits: list[float] = Field(min_length=2,max_length=2)


LIMITS=(.089,.25,.089,.5)


def deficit(distances, copper=.089):
    deficits=[low-value for low,value in zip((copper,*LIMITS[1:]),distances,strict=True)
              if value is not None and value<low]
    return max(deficits) if deficits else None if None in distances else 0


def span(raw):
    d=Span.model_validate(raw)
    require(len(d.widths)+1==len(d.points) and min(d.widths)>0,"segment width required")
    _,m=measure(dict(kind="fanout",pad=d.ends[0],via=d.ends[1],points=d.points,
                     context="unknown",copper_min=LIMITS[0],drill_min=LIMITS[1],
                     copper_gap=d.actual[0],drill_gap=d.actual[1]))
    m.pop("straight_corridor")
    return assess_span(m,d.widths,d.context,d.contacts,d.actual,d.direct,d.zone_limits)


def assess_span(m,widths,context,contacts,actual,direct,zone_limits,solid_limits=(.089,.089)):
    single=len(set(widths))==1
    centered=m["centered"]
    require(len(zone_limits)==2 and min(zone_limits)>=0,"two nonnegative zone rules")
    zone=[None if g[2] is None else max(0,low-g[2])
          for g,low in zip((actual,direct),zone_limits,strict=True)]
    def combined(x,y):
        if x or y:
            return max(x or 0,y or 0)
        return None if x is None or y is None else 0
    require(len(solid_limits)==2 and min(solid_limits)>=.0889,"pinned local copper rules")
    actual_gap=deficit(actual,solid_limits[0])
    a,b=combined(actual_gap,zone[0]),combined(deficit(direct,solid_limits[1]),zone[1])
    if centered and single:
        require(contacts in (0,None) and actual==direct and zone_limits[0]==zone_limits[1] and solid_limits[0]==solid_limits[1],"same line with different evidence")
    reasons=[]
    if context!="open":
        reasons.append(context)
    if contacts is None or contacts:
        reasons.append("contacts_unknown" if contacts is None else "contacts_change")
    if not single:
        reasons.append("width_transition")
    if b!=0:
        reasons.append("unmeasured" if b is None else "direct_gap")
    if a is None:
        reasons.append("actual_unknown")
    if centered:
        action="KEEP" if a==0 and not reasons else "HOLD"
    else:
        action="HOLD" if reasons else "REVIEW_JOG"
    avoidable=0 if centered and action=="KEEP" else 1 if action=="REVIEW_JOG" else None
    return {"avoidable":avoidable,"clearance":actual_gap,"zone":zone[0]},dict(m,action=action,reasons=reasons,
                                        deficit=a,direct_deficit=b)


# The screen never infers a current, target impedance, or stack dimension.
# A series path has no branch, parallel plane or via barrel contribution.
class Width(Record):
    kind: Literal["width"]
    role: Literal["supply","ground","data","differential","analog","control","unknown"]
    segments: list[list[float]] = Field(min_length=1,max_length=500)
    baseline: list[float] = Field(min_length=1,max_length=500)
    basis: Literal["frozen","class_only","reference_only","automatic","unknown"]
    claim: Literal["geometry","electrical","pending"] = "pending"
    copper_um: float | None = Field(gt=0)
    rho: float | None = Field(gt=0)
    amperes: float | None = Field(ge=0)


def needs(role):
    if role in ("supply","ground"):
        return ["current_path","finished_copper","drop_budget","thermal_limit","return_loop"]
    if role in ("differential","data"):
        return ["stackup","reference_path","timing","impedance"]+(
            ["pair_gap","symmetry"] if role=="differential" else [])
    if role=="analog":
        return ["source_impedance","coupling","return_loop"]
    return ["function","load","edge_rate","return_loop"]


def assess_width(role,widths,baseline,basis,claim='pending'):
    require(len(widths)==len(baseline) and min(*widths,*baseline)>0,"width correspondence")
    unapproved=int(widths!=baseline or basis in ("class_only","reference_only","automatic"))
    if not unapproved and basis=="unknown":
        unapproved=None
    # Unknown always requests engineering review. A DC estimate by itself
    # never validates an electrical or thermal budget.
    missing={"pending":None,"geometry":0,"electrical":1}[claim]
    return dict(unapproved=unapproved,missing_context=missing),needs(role)


def width(raw):
    import math
    d=Width.model_validate(raw)
    require(all(len(pair)==2 and min(pair)>0 for pair in d.segments),"positive [width,length] required")
    widths,lengths=zip(*d.segments,strict=True)
    metrics,missing=assess_width(d.role,list(widths),d.baseline,d.basis,d.claim)
    squares=math.fsum(length/w for w,length in d.segments)
    optional=(d.copper_um,d.rho,d.amperes)
    v=None
    if any(x is not None for x in optional):
        require(d.role in ("supply","ground") and None not in optional,"series DC case only")
        # rho in ohm mm^2/m, copper in um, geometry in mm, result in mV.
        v=round(1000*d.rho*squares*d.amperes/d.copper_um,9)
    peak=max(widths)/min(widths)
    require(all(math.isfinite(q)for q in (squares,v or 0,peak)),"nonfinite series case")
    return metrics,dict(squares=round(squares,9),drop_mv=v,relative_peak=round(peak,9),
                        thinnest=min(widths),thin_length=round(math.fsum(
                          l for w,l in d.segments if w==min(widths)),9),
                        claim=d.claim,needs=missing,scope="uniform-material series geometry only")


class Lane(Record):
    """Physical x16 FBGA byte-lane precheck, never a timing model."""
    kind: Literal["lane"]
    component: Literal["MT41K64M16TW","MT41K256M16TW"]
    ball: str
    length: float = Field(gt=0,le=2000)
    reference: dict[str,float] = Field(min_length=1,max_length=6)


# Micron 1Gb / 4Gb DDR3L x16 (96-ball), Fig. 7. The source's U4.F3 and
# U4.C7 carry the opposite logical prefixes. Do not join on a net prefix.
DQS={"lower":("F3","G3"),"upper":("C7","B7"),"clock":("J7","K7")}
DATA={"lower":"E3 F7 F2 F8 H3 H8 G2 H7 E7".split(),
      "upper":"D7 C3 C8 C2 A7 A2 B8 A3 D3".split(),"clock":[]}


def lane(raw):
    d=Lane.model_validate(raw)
    group=next((key for key,pair in DQS.items()if d.ball in pair or d.ball in DATA[key]),None)
    require(group is not None,"not a DQ, DM, DQS or CK ball")
    peers=[x for x in DQS[group] if x!=d.ball]
    refs=d.reference
    require(set(peers)<=refs.keys() and refs.keys()<=set(sum(DQS.values(),())) and
            all(0<q<=2000 for q in refs.values()) and refs.get(d.ball,d.length)==d.length,
            "missing or contradictory physical strobe length")
    # FPGA-TN-02038-2.1 checklist 9.2, 9.7 and 9.11, mil to mm.
    limit=1.27 if len(peers)==2 else .254
    diff=[round(d.length-refs[x],9)for x in peers]
    over=max(0,round(max(map(abs,diff))-limit,9))
    return {"beyond":over},dict(lane=group,compare=peers,delta=diff,limit=limit,
                               scope="planar length, excluding barrel and package delays")


class Consequence(Record):
    kind: Literal["consequence"]
    expected: int = Field(ge=0)
    executed: int = Field(ge=0)
    nominal: int = Field(ge=0)
    displaced: int = Field(ge=0)
    outside: int = Field(ge=0)
    land_only: int = Field(ge=0)


def consequence(raw):
    d=Consequence.model_validate(raw)
    require(d.displaced<=d.executed<=d.expected,"invalid number of cuts")
    full=bool(d.expected and d.executed==d.expected)
    delta=d.displaced+d.nominal+d.outside
    return dict(cut_or_merge=delta if delta or full else None,
                land_change=d.land_only),dict(tested=d.executed,complete=full)


class Profile(Record):
    """Same net across revisions. Pairs give finished drawing width and planar length in mm."""
    kind: Literal["profile"]
    original: list[list[float]] = Field(max_length=8192)
    observed: list[list[float]] = Field(max_length=8192)


def dominant(rows):
    from math import fsum, isfinite
    by_width={}
    for pair in rows:
        require(len(pair)==2 and min(pair)>0,"positive [width,length] required")
        w,l=pair
        by_width.setdefault(w,[]).append(l)
    totals={w:round(fsum(legs),9) for w,legs in by_width.items()}
    require(all(isfinite(v) and v>0 for v in totals.values()),"nonfinite or sub-resolution length")
    modes=[w for w,m in totals.items()if m==max(totals.values())]
    return modes[0] if len(modes)==1 else None


def profile(raw):
    d=Profile.model_validate(raw)
    a,b=dominant(d.original),dominant(d.observed)
    return {"mode_shift":int(a!=b) if None not in (a,b) else None},dict(
        reference=a,current=b,scope="width with the greatest total centreline length, not a target")


class Spacing(Record):
    kind: Literal["spacing"]
    gap: float | None
    limits: list[float] = Field(min_length=2, max_length=3)
    basis: Literal["polygon", "primitive", "uncertain"]
    native_error: bool
    edge_growth: float = Field(default=0.0, ge=0)


def local_check(margin, trusted, native_error=False):
    # Neither a polygon approximation of round copper nor an absent native
    # marker proves clearance. A known native fail can never be overridden.
    violation=1 if native_error else None if not trusted or margin is None else int(margin<0)
    return {"violation":violation}


def spacing(raw):
    from decimal import Decimal
    from math import isfinite
    c=Spacing.model_validate(raw)
    require(min(c.limits)>=0 and max(c.limits)>0,"two relevant class limits plus optional local minimum")
    needed=max(c.limits)
    margin=None
    if c.gap is not None:
        margin=float(Decimal(str(c.gap))-Decimal(str(needed))-Decimal(str(c.edge_growth)))
        require(isfinite(margin),"unrepresentable spacing")
    flags=local_check(margin,c.basis=="primitive",c.native_error)
    return flags,dict(gap=c.gap,required=needed,margin=margin,edge_growth=c.edge_growth,
                      qualified=flags["violation"] is not None,native_error=c.native_error)
