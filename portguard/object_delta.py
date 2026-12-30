"""Review the same obstacle before and after a proposed, measured path."""
from typing import Literal
from pydantic import Field

from .audit import require
from .experience import Record


class Pair(Record):
    kind: Literal["copper","pour","hole","edge"]
    object: str=Field(pattern=r"^[A-Za-z][A-Za-z0-9_.-]{0,79}$")
    net: int=Field(ge=0)
    limit: float=Field(gt=0)
    original: float
    trial: float


class Comparison(Record):
    kind: Literal["object_delta"]
    pairs: list[Pair]=Field(max_length=10000)


def measure(raw):
    x=Comparison.model_validate(raw)
    seen=set()
    worst={}
    new,deeper,removed,residual=[],[],[],[]
    for row in x.pairs:
        key=row.kind+"/"+row.object
        require(key not in seen, "object repeated")
        seen.add(key)
        if row.trial<row.limit:
            residual.append(key)
            if row.original>=row.limit:
                new.append(key)
            elif row.trial<row.original:
                deeper.append(key)
        elif row.original<row.limit:
            removed.append(key)
        a,b=worst.get(row.kind,(0.,0.))
        worst[row.kind]=(min(a,round(row.original-row.limit,9)),
                         min(b,round(row.trial-row.limit,9)))
    adverse=len(new)+len(deeper)
    # Leaving earlier violations unchanged or improved is still a review.
    risk=adverse if adverse or (seen and not residual) else None
    return {"worsened":risk},dict(new=new,deeper=deeper,removed=removed,residual=residual,
        worst_decreased=any(b<a for a,b in worst.values()),pairs=len(seen),
        scope="supplied same-layer objects only",clearance_verified=False)
