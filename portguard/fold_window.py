"""Measure a supplied fold against actual neighbouring traces, without changing it."""
from typing import Literal
from math import isfinite
from pydantic import Field
from shapely import LineString
from .audit import require
from .experience import Record


class Trace(Record):
    net: str=Field(min_length=1,max_length=144)
    layer: int=Field(ge=1,le=6)
    width_nm: int=Field(gt=0,le=2147483647)
    points_nm: list[list[int]]=Field(min_length=2,max_length=8193)


class Window(Trace):
    kind: Literal["fold_window"]
    minimum_nm: int=Field(gt=0,le=2147483647)
    neighbors: list[Trace]=Field(max_length=8192)


def line(trace):
    pts=trace.points_nm
    require(trace.net==trace.net.strip() and trace.net.isprintable(),"invalid net")
    require(all(len(p)==2 and max(map(abs,p))<=2147483647 for p in pts)
            and all(a!=b for a,b in zip(pts,pts[1:])),"invalid fold points")
    return LineString(pts)


def measure(raw):
    x=Window.model_validate(raw)
    path=line(x)
    gaps=[]
    for other in x.neighbors:
        y=line(other)
        if x.layer==other.layer and x.net!=other.net:
            # Distance between capsules, not a centre-centre or box distance.
            gaps.append((path.distance(y)-(x.width_nm+other.width_nm)/2,other.net))
    gap,name=min(gaps,default=(None,None))
    require(gap is None or isfinite(gap),"nonfinite spacing")
    return {"deficit_nm":None if gap is None else max(0,x.minimum_nm-gap)},dict(
        length_nm=round(path.length,6),gap_nm=None if gap is None else round(gap,6),
        net=x.net,nearest=name,screened=len(gaps),minimum_nm=x.minimum_nm,
        scope="provided same-layer foreign traces only",clearance_verified=False)
