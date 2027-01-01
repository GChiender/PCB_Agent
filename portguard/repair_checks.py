"""Measured constraints for a no-rerouting repair. Dimensions in millimetres."""
from typing import Literal
from pydantic import Field
from .experience import Record


def decision(known, observed, **facts):
    # Any known defect beats a missing observation.
    failed = any(v is False for v in observed)
    value = 1 if failed else (0 if known and all(v is True for v in observed) else None)
    return dict(reject=value), facts


class EdgeRole(Record):
    kind: Literal["edge_role"]
    role: Literal["castellated", "contact"]
    intent: bool | None
    bore: float | None = Field(ge=0)
    edge_distance: float | None
    outer: bool | None
    exposed: bool | None
    paste: bool | None


def edge_role(raw):
    p = EdgeRole.model_validate(raw)
    known = None not in p.model_dump().values()
    agrees = None
    if p.role == "castellated":
        if p.bore is not None and p.bore <= 0:
            agrees = False
        elif p.bore is not None and p.edge_distance is not None:
            agrees = abs(p.edge_distance) < p.bore / 2
    else:
        # Solid exposed terminal. Signed value is the copper edge relative
        # to the cut; a complete pad inside the boundary is not eligible.
        if (p.bore is not None and p.bore != 0) or p.paste is True:
            agrees = False
        elif p.edge_distance is not None:
            agrees = p.edge_distance <= 0
    return decision(known, [p.intent, p.exposed, p.outer, agrees],
                    geometry=agrees, kind=p.role, physical_improvement=False)


class MarkerProof(Record):
    kind: Literal["marker_proof"]
    gap: float | None
    limit: float = Field(gt=0)
    listed: bool | None
    reloaded: bool | None
    same_object: bool | None


def marker_proof(raw):
    r = MarkerProof.model_validate(raw)
    meets = None if r.gap is None else r.gap >= r.limit
    return decision(None not in r.model_dump().values(),
                    [r.same_object, r.listed is not True, r.reloaded is not True, meets],
                    meets_limit=meets, residual=None if meets is None else max(0, r.limit-r.gap))


class GuardBody(Record):
    kind: Literal["guard_body"]
    body_before: float | None
    body_after: float | None
    pad_before: float | None
    pad_after: float | None
    required: float = Field(gt=0)
    closed: bool | None


def guard_body(raw):
    b = GuardBody.model_validate(raw)
    body = max(b.required, b.body_before if b.body_before is not None else b.required)
    land = max(b.required, b.pad_before if b.pad_before is not None else b.required)
    return decision(None not in b.model_dump().values(),
                    [b.closed, b.body_after is None or b.body_after >= body,
                     b.pad_after is None or b.pad_after >= land],
                    body_floor=body, land_floor=land)


class Legend(Record):
    kind: Literal["ink_window"]
    height: float | None = Field(gt=0)
    stroke: float | None = Field(gt=0)
    height_min: float = Field(gt=0)
    stroke_min: float = Field(gt=0)
    text_preserved: bool | None
    other_hits: int | None = Field(ge=0)
    pad_hits: int | None = Field(ge=0)


def ink_window(raw):
    t = Legend.model_validate(raw)
    return decision(None not in t.model_dump().values(),
                    [t.text_preserved, t.height is None or t.height >= t.height_min,
                     t.stroke is None or t.stroke >= t.stroke_min, not t.other_hits, not t.pad_hits],
                    ink_contacts=t.other_hits, mask_contacts=t.pad_hits)


class Protected(Record):
    kind: Literal["locked_repair"]
    traces: int | None = Field(ge=0)
    drills: int | None = Field(ge=0)
    positions: int | None = Field(ge=0)
    pads: int | None = Field(ge=0)
    class_changes: int | None = Field(ge=0)
    changed_rules: int | None = Field(ge=0)
    exclusions: int | None = Field(ge=0)
    missing: int | None = Field(ge=0)


def locked_repair(raw):
    counts = Protected.model_validate(raw).model_dump(exclude={"kind"})
    return decision(None not in counts.values(), [not any(counts.values())],
                    failures=[k for k, n in counts.items() if n])


REPAIR_CHECKS = {f.__name__: f for f in
                 (edge_role, marker_proof, guard_body, ink_window, locked_repair)}
