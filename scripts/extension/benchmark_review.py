"""Blender-only timings on a generated grid. Run with -b --factory-startup --offline-mode."""
from pathlib import Path
import statistics
import sys
import time

import bpy

if not bpy.app.background or bpy.data.filepath or '--factory-startup' not in sys.argv:
    raise RuntimeError("Use an empty background factory session")
root = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(root / p) for p in ('addon', 'tests/extension', 'scripts/extension')]
from benchmark_output_plan import patch
import fixtures as fx
import underwhere
from underwhere import workflow, recheck, blender_adapter as adapter


def measure(label, f):
    times = []
    for _ in range(3):
        start = time.perf_counter()
        result = f()
        times.append(time.perf_counter()-start)
    print(label, "median", round(statistics.median(times), 4), "seconds", flush=True)
    return result


def benchmark():
    ctx = bpy.context
    fx.reset()
    s = ctx.scene.underwhere
    n = 176
    points = [(.5*x/n-.25, .5*y/n-.25, 0) for y in range(n+1) for x in range(n+1)]
    s.body = fx.mesh("Grid", points, patch(n))
    s.occluders.add().object = fx.cube("Shell", mat=fx.material())
    ctx.view_layer.update()
    r = workflow.run_sync(ctx, s)
    assert len(r["output_plan"]["hidden_faces"]) == n*n
    check = measure("Recheck plan", lambda: recheck.check(ctx, s))
    assert not check["lost"]
    print(check["frames"])
    bpy.ops.underwhere.apply(deleted=True)
    copy = measure("Recheck copy", lambda: recheck.check(ctx, s, actual=True))
    assert check["frames"] == copy["frames"]
    measure("Evaluate face removal", lambda: bpy.ops.underwhere.output_method(method='FACE'))
    assert workflow.read_report(s)["output_plan"]["hidden_polygon_count"] == n*n
    assert adapter.snapshot(ctx, s)[1] == r["fingerprint"]
    measure("Body crossings (grid exceeds preview scope)", lambda: bpy.ops.underwhere.crossings())
    assert workflow.read_report(s)["experiment"]["reason"] == "LIMIT"
    import overhang
    from underwhere import occlusion
    for width in (.01, .035):
        s, state, floor, _ = overhang.setup(width)
        report = workflow.read_report(s)
        result = measure(f"Overhang {width}", lambda: occlusion.inspect(state, report))
        print(result["reason"], result["rays"], len(result["preview"]), overhang.grid_check(state, floor))


underwhere.register()
try:
    benchmark()
finally:
    underwhere.unregister()
