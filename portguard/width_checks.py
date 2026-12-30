"""R0.2.1 width-only engineering screens. Never choose a width or generate a route."""
from decimal import Decimal
from math import dist, fsum, isfinite
from typing import Literal

from pydantic import Field

from .audit import require
from .experience import Record


class PathLock(Record):
    kind: Literal["pathlock"]
    # Ordered points and widths in integer nanometres. An old point is
    # mandatory even when it lies on the line between its neighbours.
    path: list[list[int]] = Field(min_length=2, max_length=8193)
    after: list[list[int]] = Field(min_length=2, max_length=16385)
    old: list[int]
    widths: list[int]
    declared: list[int]
    method: Literal["unchanged", "manual", "automatic", "reference"]
    target: bool


def map_path(path, points):
    """Map new legs to their old parent, exactly. No rounding or distance tolerance."""
    for line in (path,points):
        require(all(len(p)==2 and max(map(abs,p))<=2147483647 for p in line)
                and all(a!=b for a,b in zip(line,line[1:])), "invalid path")
    if path[0]!=points[0] or path[-1]!=points[-1]:
        return None
    parent=0
    owners=[]
    for p,q in zip(points,points[1:]):
        if parent+1>=len(path):
            return None
        a,b=path[parent:parent+2]
        u,v=b[0]-a[0],b[1]-a[1]
        x,y=q[0]-a[0],q[1]-a[1]
        if x*v!=y*u or x*u+y*v>u*u+v*v or (q[0]-p[0])*u+(q[1]-p[1])*v<=0:
            return None
        owners.append(parent)
        if q==b:
            parent+=1
    return owners if parent+1==len(path) else None


def pathlock(raw):
    d=PathLock.model_validate(raw)
    require(len(d.old)+1==len(d.path) and len(d.widths)+1==len(d.after) and
            all(0<w<=2147483647 for col in [d.old,d.widths,d.declared] for w in col),
            "missing or invalid widths")
    mapped=map_path(d.path,d.after)
    forbidden=d.widths!=d.declared or d.method in ("automatic","reference")
    if mapped is not None:
        changed=d.after!=d.path or d.old!=d.widths
        forbidden |= changed and (not d.target or d.method!="manual")
        forbidden |= any(w<d.old[k] for w,k in zip(d.widths,mapped,strict=True))
    length=lambda p: fsum(dist(a,b) for a,b in zip(p,p[1:]))
    return dict(path_delta=int(mapped is None),authority=int(forbidden)), dict(
        mapped=mapped,splits=None if mapped is None else len(d.after)-len(d.path),
        original_nm=length(d.path),observed_nm=length(d.after))


class Edges(Record):
    before: list[float] = Field(min_length=1,max_length=2)
    after: list[float] = Field(min_length=1,max_length=2)


class Corridor(Edges):
    kind: Literal["corridor"]
    gap: float | None
    required: float = Field(gt=0)


def number(value):
    return Decimal(str(value))


def finite(x):
    n=float(x)
    require(isfinite(n),"measurement out of range")
    return n


def growth(d):
    require(len(d.before)==len(d.after) and min(*d.before,*d.after)>0,"unpaired copper")
    return sum(number(z)-number(a) for a,z in zip(d.before,d.after,strict=True))/2


def corridor(raw):
    d=Corridor.model_validate(raw)
    amount=growth(d)
    if d.gap is None:
        return dict(shortfall=None),dict(margin=None,aggravated=None,exhausted=None,below_rule=None,growth=finite(amount))
    before=number(d.gap)-number(d.required)
    margin=before-amount
    # A newly consumed last nanometre must not be mistaken for a DRC error.
    # An unchanged feature at the rule is not an expansion proposal.
    spent=margin==0 and any(b>a for a,b in zip(d.before,d.after,strict=True))
    return dict(shortfall=int(margin<0 or spent)),dict(
        margin=finite(margin),growth=finite(amount),aggravated=margin<min(0,before),
        exhausted=spent,below_rule=margin<0)


class Fold(Edges):
    kind: Literal["fold"]
    pitch: float = Field(gt=0)
    overlap: float = Field(gt=0)


def fold(raw):
    d=Fold.model_validate(raw)
    require(len(d.before)==2,"both parallel legs required")
    growth(d)
    prior,now=[number(d.pitch)-sum(map(number,widths))/2 for widths in (d.before,d.after)]
    # There is no board-wide numerical self-coupling requirement. A narrower
    # gap warrants review, not a fictitious clearance or timing error.
    return dict(bridge=int(now<=0),coupling=int(now<prior)),dict(
        pitch=d.pitch,overlap=d.overlap,gap=finite(now),prior_gap=finite(prior),
        change=finite(now-prior),scope="parallel copper only, no delay model")


class Section(Record):
    kind: Literal["cross_section"]
    ohms: Literal[50,90,100]
    layer: int = Field(ge=1,le=6)
    widths: list[float]
    gap: float | None
    references: list[int]
    claim: Literal["nominal","verified"]


# OrangeCrab-fab-notes.txt lines 13-40, Production 20200718_203451.
# +/-10% applies to impedance, never to a manufactured width or a gap.
REFERENCES={1:[2],3:[2,4],6:[5]}
CROSS_SECTIONS={50:([1,3,6],.121,None),100:([3,6],.105,.15),90:([3],.130,.15)}


def cross_section(raw):
    d=Section.model_validate(raw)
    pair=d.ohms!=50
    require(len(d.widths)==1+int(pair) and min(d.widths)>0 and
            (d.gap is None or (pair and d.gap>=0)) and
            len(set(d.references))==len(d.references) and all(1<=i<=6 and i!=d.layer for i in d.references),
            "inconsistent drawing section")
    layers,nominal,spacing=CROSS_SECTIONS[d.ohms]
    known=d.layer in layers and sorted(d.references)==REFERENCES.get(d.layer)
    unknown=not d.references or (pair and d.gap is None)
    matches=known and all(x==nominal for x in d.widths) and d.gap==spacing
    mismatch=None if unknown and d.layer in layers else int(not matches)
    return dict(mismatch=mismatch,overclaim=int(d.claim=="verified")),dict(
        specified=d.layer in layers,nominal_mm=nominal if d.layer in layers else None,
        gap_mm=spacing if d.layer in layers else None,
        references=REFERENCES.get(d.layer) if d.layer in layers else None,
        nominal_match=matches,verified_impedance=False)


class Plane(Record):
    kind: Literal["plane"]
    length: float = Field(gt=0)
    covered: float | None


def plane(raw):
    """Measured projected length only. No continuity or impedance proof."""
    d=Plane.model_validate(raw)
    if d.covered is None:
        return dict(missing=None),dict(uncovered=None,return_verified=False)
    require(0<=d.covered<=d.length,"invalid plane coverage")
    gap=number(d.length)-number(d.covered)
    return dict(missing=int(gap>0)),dict(uncovered=finite(gap),return_verified=False)


class Neck(Record):
    kind: Literal["neck"]
    widths: list[float] = Field(min_length=1,max_length=8192)
    lengths: list[float]
    reasons: list[Literal["pin","via","obstacle","coupling","transition","main","unknown"]]


def neck(raw):
    d=Neck.model_validate(raw)
    require(len(d.widths)==len(d.lengths)==len(d.reasons) and min(d.lengths)>0 and
            min(d.widths)>0,"missing section lengths")
    # This input is one unbranched, ordered segment chain. Its maximum
    # width is a local comparator, not a target for the rest of the net.
    high=max(d.widths)
    runs=1+sum(a!=b for a,b in zip(d.widths,d.widths[1:]))
    parts=list(zip(d.widths,d.lengths,d.reasons,strict=True))
    unknown=sum(w<high and tag in ("main","unknown") for w,_,tag in parts)
    squares=fsum(l/w for w,l,_ in parts)
    require(isfinite(squares),"nonfinite square count")
    return dict(unexplained=unknown),dict(
        runs=runs,squares=round(squares,9),neck_length=round(fsum(l for w,l,_ in parts if w<high),9),
        scope="one series chain, not equivalent net resistance")



class Steps(Record):
    kind: Literal["steps"]
    widths: list[float] = Field(min_length=1,max_length=8192)
    lengths: list[float]
    # Single-side usable distance after accounting for other committed edits.
    margin: list[float | None]
    basis: list[Literal["main","obstacle","series","pair","unknown"]]


def steps(raw):
    d=Steps.model_validate(raw)
    n=len(d.widths)
    require(n==len(d.lengths)==len(d.margin)==len(d.basis) and
            min(d.lengths)>0 and min(d.widths)>0,"incomplete transition")
    edges=[0]+[i for i in range(1,n) if d.widths[i]!=d.widths[i-1]]+[n]
    returns=[]
    pending=0
    missing=False
    for cut,left,end in zip(edges,edges[1:],edges[2:-1]):
        # Collapse adjacent pieces of the same width, including the short
        # diagonals on a meander. Look in physical traversal order.
        outer=d.widths[cut]
        if outer!=d.widths[end]:
            continue
        mid=d.widths[left]
        needs=(number(outer)-number(mid))/2
        margin=d.margin[left:end]
        basis=d.basis[left:end]
        status="inspect"
        if all(x=="pair" for x in basis):
            status="pair"
        elif mid>outer and all(x=="series" for x in basis):
            status="series"
        elif mid<outer:
            if any(g is not None and number(g)<=needs for g in margin):
                status="limited"
            elif None in margin:
                status="unknown"
                missing=True
        pending+=int(status=="inspect")
        length=round(fsum(d.lengths[left:end]),9)
        require(isfinite(length),"nonfinite transition length")
        returns.append([left,end-1,length,status])
    return dict(unexplained=pending or (None if missing else 0)),dict(
        changes=len(edges)-2,returns=returns,scope="one unbranched chain in physical order")



def straight_runs(points):
    """Inclusive indices of maximal straight forward runs, in integer nm."""
    require(2<=len(points)<=16385 and all(len(p)==2 and max(map(abs,p))<=2147483647
            for p in points),"invalid geometry")
    groups=[]
    prev=None
    for i,(a,b) in enumerate(zip(points,points[1:])):
        u,v=b[0]-a[0],b[1]-a[1]
        require(u or v,"empty leg")
        if prev is not None and prev[0]*v==prev[1]*u and prev[0]*u+prev[1]*v>0:
            groups[-1][1]=i
        else:
            groups.append([i,i])
        prev=u,v
    return groups


def opposed(points):
    """Opposite arms after a one-sign turn. Detection window 0.1 deg, overlap >=1 nm."""
    from math import atan2, degrees, hypot
    runs=straight_runs(points)
    d=[]
    for i,j in runs:
        a,b=points[i],points[j+1]
        x,y=b[0]-a[0],b[1]-a[1]
        size=hypot(x,y)
        d.append((x/size,y/size,size))
    turns=[degrees(atan2(x*v-y*u,x*u+y*v))for (x,y,_),(u,v,_)in zip(d,d[1:])]
    arms=[]
    for s,(i,j) in enumerate(runs[:-2]):
        a=points[i]
        x,y,length=d[s]
        def project(p):
            return (p[0]-a[0])*x+(p[1]-a[1])*y
        total=0.0
        for t in range(s+1,len(runs)):
            angle=turns[t-1]
            if angle*total<0:
                break
            total+=angle
            if abs(total)<179.9:
                continue
            if abs(total)>180.1 or t==s+1:
                break
            k,l=runs[t]
            p,q=sorted([project(points[k]),project(points[l+1])])
            if min(length,q)-max(0.,p)>=1:
                arms.append([i,j,k,l])
            break
    return len(runs)-1,arms


class TurnContext(Record):
    kind: Literal["turn_context"]
    path: float = Field(gt=0)
    chord: float = Field(gt=0)
    bends: int = Field(ge=0)
    folds: int = Field(ge=0)
    blockers: list[Literal["copper","hole","edge","pour"]]
    length: float = Field(gt=0)
    peers: list[float]
    limit: float | None
    points_nm: list[list[int]] | None = None
    claim: Literal["geometry","proved_intent","verified_delay","straighten"]


def turn_context(raw):
    """Hold the rest of an observed path constant. This is not a routing operation."""
    d=TurnContext.model_validate(raw)
    require(d.length>=d.path>=d.chord and d.folds<=max(0,d.bends-1) and
            (not d.folds or d.path>d.chord) and (d.bends or d.path==d.chord) and len(d.blockers)==len(set(d.blockers)),
            "invalid folded section")
    require(all(x>0 for x in d.peers) and bool(d.peers)==(d.limit is not None) and
            (d.limit is None or d.limit>=0),"invalid length evidence")
    arms=None
    if d.points_nm is not None:
        points=d.points_nm
        count,arms=opposed(points)
        # Compare published distances at their 1e-9 mm display resolution.
        length=fsum(dist(a,b)for a,b in zip(points,points[1:]))
        require(count==d.bends and len(arms)==d.folds and
                abs(length/1e6-d.path)<=1e-9 and abs(dist(points[0],points[-1])/1e6-d.chord)<=1e-9,
                "unverified bend, length or arm count")
    extra=number(d.path)-number(d.chord)
    shorter=number(d.length)-extra
    actual=[number(d.length)-number(p) for p in d.peers]
    hypothetical=[shorter-number(p) for p in d.peers]
    def within(values):
        return all(abs(x)<=number(d.limit) for x in values) if values else None
    indications=[]
    if d.blockers:
        indications.append("obstacle")
    if d.folds:
        indications.append("opposed_arms")
    if within(actual) and within(hypothetical) is False:
        indications.append("length_budget")
    return dict(unsupported=int(d.claim!="geometry")),dict(
        excess=finite(extra),hypothetical=finite(shorter),indications=indications,
        delta=list(map(finite,actual)),chord_delta=list(map(finite,hypothetical)),
        within=within(actual),chord_within=within(hypothetical),
        delay_verified=False,author_verified=False,arms=arms)


class Mouth(Record):
    kind: Literal["mouth"]
    expected: int = Field(gt=0)
    checked: int = Field(ge=0)
    added: int = Field(ge=0)
    lost: int = Field(ge=0)
    partitions: int = Field(ge=0)


def mouth(raw):
    d=Mouth.model_validate(raw)
    require(d.partitions<=d.checked<=d.expected,"invalid removal count")
    changed=d.added+d.lost+d.partitions
    full=d.checked==d.expected
    return dict(drift=int(bool(changed)) if changed or full else None),dict(
        complete=full,added=d.added,lost=d.lost,partitions=d.partitions)


SCREENS={f.__name__:f for f in (pathlock,corridor,fold,cross_section,plane,neck,steps,turn_context,mouth)}
