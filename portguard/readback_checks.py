"""Checks learned from the post-freeze readback. Dimensions are millimetres."""
from typing import Literal
from pydantic import Field
from .experience import Record


class PadWindow(Record):
    kind: Literal["pad_window"]
    gap: float
    clearance: float = Field(ge=0)
    pad: float | None = Field(ge=0)
    opening: float | None


class TuneReceipt(Record):
    kind: Literal["tune_receipt"]
    specified: int = Field(ge=0)
    observed: int = Field(ge=0)
    length: float = Field(gt=0)
    limits: list[float] = Field(min_length=2, max_length=2)
    tolerance: float = Field(ge=0)


class IslandReceipt(Record):
    kind: Literal["island_receipt"]
    terminals: int = Field(ge=2)
    first: int | None = Field(gt=0)
    reload: int | None = Field(gt=0)
    unconnected: int | None = Field(ge=0)


class DrillChange(Record):
    kind: Literal["drill_change"]
    before: float | None
    after: float | None
    floor: float = Field(gt=0)


def positive(d):
    return round(max(0.,d),9)


def pad_window(raw):
    v=PadWindow.model_validate(raw)
    known=[e for e in (v.clearance,v.pad,v.opening) if e is not None]
    target=max(known)
    short=positive(target-v.gap)
    if not short and len(known)<3:
        short=None
    return dict(shortfall=short),dict(known_limit=target,shortfall=short,all_known=len(known)==3)


def tune_receipt(raw):
    v=TuneReceipt.model_validate(raw)
    if min(v.limits)<=0:
        raise ValueError("both measured legs must be positive")
    offset=max(abs(v.length-q) for q in v.limits)
    over=positive(offset-v.tolerance)
    change=abs(v.observed-v.specified)
    return (dict(disagreement=change,outside=over),
            dict(delta=round(offset,9),excess=over,disagreement=change,timing_verified=False))


def island_receipt(raw):
    v=IslandReceipt.model_validate(raw)
    parts=[n for n in (v.first,v.reload) if n is not None]
    observed=max([p-1 for p in parts]+[v.unconnected or 0])
    if not observed and (len(parts)!=2 or v.unconnected is None):
        observed=None
    return dict(split=observed),dict(links_needed=observed,loaded=len(parts),terminals=v.terminals)


def drill_change(raw):
    v=DrillChange.model_validate(raw)
    delta=None if v.before is None or v.after is None else positive(min(v.floor,v.before)-v.after)
    residual=None if v.after is None else positive(v.floor-v.after)
    return dict(worsened=delta,remains=residual),dict(worsened=delta,residual=residual)


CHECKS={f.__name__:f for f in (pad_window,tune_receipt,island_receipt,drill_change)}
