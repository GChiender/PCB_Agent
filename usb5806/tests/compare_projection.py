"""Compare analytical open capsule clipping against a finely tessellated GEOS buffer."""
from pathlib import Path
import random, sys, json
import shapely
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from exposure import intervals, union_length
seed, count, sides = 5806, 2500, 512
rng = random.Random(seed)
point = lambda: (rng.uniform(-1, 1), rng.uniform(-1, 1))
errors = []
for _ in range(count):
    a, b, c, d = [point() for _ in range(4)]
    r = rng.uniform(.15, .85)
    clip, parallel = intervals(a,b,c,d,r)
    x = union_length(clip)
    ref = shapely.LineString([a,b]).intersection(shapely.LineString([c,d]).buffer(r,quad_segs=sides))
    errors.append(abs(x-ref.length))
    if x+1e-9 < union_length(parallel) or errors[-1] > .0002:
        raise AssertionError((a,b,c,d,r,x,ref.length))
print(json.dumps(dict(seed=seed,n=count,quad_segs=sides,geos=shapely.geos_version_string,
                       shapely=shapely.__version__,max_absolute_delta_mm=max(errors),
                       geometric_check_only=True),indent=2))
