"""Inspect a measured single-layer pad-to-via path in mm. No path construction."""
from decimal import Decimal
from math import hypot

from pydantic import Field
from typing import Literal

from .audit import require
from .experience import Record


class Fanout(Record):
    kind: Literal["fanout"]
    pad: list[float] = Field(min_length=2,max_length=2)
    via: list[float] = Field(min_length=2,max_length=2)
    points: list[list[float]] = Field(min_length=2,max_length=129)
    context: Literal["open","keepout","length","unknown"]
    copper_min: float = Field(gt=0)
    drill_min: float = Field(gt=0)
    copper_gap: float | None
    drill_gap: float | None


def nm(xy):
    require(len(xy)==2 and max(map(abs,xy))<=2000, "2D coordinates in mm required")
    coords=[Decimal(str(v))*1000000 for v in xy]
    require(all(x==int(x) for x in coords),"expected integer-nm precision")
    return tuple(map(int,coords))


def delta(a,b):
    return b[0]-a[0],b[1]-a[1]


def measure(payload):
    spec=Fanout.model_validate(payload)
    p,q=nm(spec.pad),nm(spec.via)
    points=[nm(xy) for xy in spec.points]
    u,v=delta(p,q)
    norm=hypot(u,v)
    require(norm>0,"coincident centres")
    edges=[delta(a,b) for a,b in zip(points,points[1:])]
    require(all(x or y for x,y in edges),"zero length segment")
    # End-centering, transverse deviation and reversal use independent tests.
    ends=max(hypot(*delta(p,points[0])),hypot(*delta(q,points[-1])))
    lateral=max(abs(u*y-v*x) for x,y in (delta(p,t) for t in points))/norm
    reverse=sum(max(0,-(x*u+y*v)) for x,y in edges)/norm
    turns=sum(bool(a*d-b*c or a*c+b*d<=0) for (a,b),(c,d) in zip(edges,edges[1:]))
    total=sum(hypot(x,y) for x,y in edges)
    error=max(lateral,ends,reverse)
    allowed=(u==0 or v==0 or abs(u)==abs(v))
    clear=(spec.copper_gap is not None and spec.copper_gap>=spec.copper_min and
           spec.drill_gap is not None and spec.drill_gap>=spec.drill_min)
    free=spec.context=="open" and allowed and clear
    observed=dict(offset=round(lateral/1e6,12), endpoint=round(ends/1e6,12),bends=turns,
                  segments=len(edges),direct=round(norm/1e6,12),length=round(total/1e6,12),
                  centered=not error,straight_corridor=free)
    # The straightness check can recognize a straight line even if it fails
    # a separate spacing test. A blocked corridor never mandates a shortcut.
    detour=(error/1e6 if free or not error else None)
    unknown=spec.copper_gap is None or spec.drill_gap is None
    deficits=[threshold-value for value,threshold in
              ((spec.copper_gap,spec.copper_min),(spec.drill_gap,spec.drill_min))
              if value is not None and value<threshold]
    deficit=max(deficits) if deficits else (None if unknown else 0)
    if not free and not error and (not allowed or spec.context!="open"):
        detour=None
    return dict(detour=detour,margin_deficit=deficit),observed
