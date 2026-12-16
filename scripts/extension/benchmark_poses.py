"""Measure motion checks on a skinned 30,976-face generated grid."""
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
import fixtures
from pose_cases import model, bind
import underwhere
from underwhere import workflow, blender_adapter as adapter


def measure():
    rig, _, _, s = model()
    n = 176
    positions = [(.04*x/n-.02, .04*y/n-.02, 0) for y in range(n+1) for x in range(n+1)]
    body = fixtures.mesh("Skinned grid", positions, patch(n))
    body.location = (.7, 0, .6)
    s.body = body
    bind(body, rig, "Forearm.L")
    s.preset = 'BALANCED'
    bpy.context.view_layer.update()
    report = workflow.run_sync(bpy.context, s)
    assert report["output_plan"]["hidden_polygon_count"] == n*n
    times = {"RAISE": [], "LIFT_R": []}
    for _ in range(3):
        for name, samples in times.items():
            s.poses.preset = name
            start = time.perf_counter()
            assert bpy.ops.underwhere.test_poses() == {'FINISHED'}
            samples.append(time.perf_counter()-start)
            row = workflow.read_report(s)["fixed_pose_checks"]["rows"][0]
            assert len(row["visible"]) == (n*n if name == 'RAISE' else 0)
            assert not row["unsure"]
            assert report["fingerprint"] == adapter.snapshot(bpy.context, s)[1]
            print(name, row["rays"], "rays", len(row["visible"]), "visible", flush=True)
    for name, samples in times.items():
        print(name, "median", statistics.median(samples), "seconds")


underwhere.register()
try:
    measure()
finally:
    underwhere.unregister()
