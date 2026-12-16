"""Reproducible generated workload. Use Python -I for plans and Blender for operators.

python3 -I scripts/extension/benchmark_output_plan.py --repeats 5
blender -b --factory-startup --offline-mode --python-exit-code 1 \
  --python scripts/extension/benchmark_output_plan.py -- --repeats 3

Pass --root to measure an unmodified source export using the same harness.
Each JSON line contains samples in seconds and a stable output checksum.
"""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import statistics
import sys
import time


def patch(n):
    return [(i, i + 1, i + n + 2, i + n + 1)
            for y in range(n) for x in range(n) for i in (x + (n + 1) * y,)]


def emit(action, timings, data, **dimensions):
    signature = json.dumps(data, separators=(",", ":"), sort_keys=True)
    print("BENCH", json.dumps(dict(action=action, samples=timings, median=statistics.median(timings),
                                   sha256=hashlib.sha256(signature.encode()).hexdigest(), **dimensions)),
          flush=True)


def measure(func, repeats):
    elapsed = []
    for _ in range(repeats):
        start = time.perf_counter()
        value = func()
        elapsed.append(time.perf_counter() - start)
    return elapsed, value


def plans(repeats, quick):
    from underwhere.core import contracts as c

    def run(n, percent, count):
        report = dict(input={"mode": "GENERATE"}, source_polygons=patch(n),
                      existing_mask={"hidden_faces": []}, overrides={},
                      faces=[dict(face=i, triangles=2, area=(i % 7 + 1) / 11,
                                  verdict=c.CANDIDATE if i < n*n*percent//100 else c.KEEP)
                             for i in range(n*n)])
        return measure(lambda: c.output_plan(report), count)

    run(16, 50, 2)
    for n in ([176] if quick else [32, 64, 128, 176]):
        for p in ([100] if quick else [0, 10, 50, 100]):
            samples, result = run(n, p, repeats)
            emit("plan", samples, result, faces=n*n, percent=p)

    ids = list(range(0, 176*176, 2))

    def membership(index):
        existing = index(ids)
        return [c.finding(c.KEEP, i in existing) for i in range(176*176)]

    for index in ([set] if quick else [list, set]):
        times, labels = measure(lambda: membership(index), repeats)
        emit("membership-" + index.__name__, times, labels, faces=176*176)


def operators(repeats, quick):
    import bpy
    import fixtures as fx
    import underwhere
    from underwhere import ui, workflow, blender_adapter as adapter
    ctx = bpy.context

    def workload(n, frames, count, audit=False):
        samples, results = {}, {}
        for _ in range(count):
            fx.reset()
            s = ctx.scene.underwhere
            s.preset = 'BALANCED'
            if frames > 1:
                s.scope = 'EXPLICIT_FRAMES'
                s.frames = '10' if audit else '10,20,30'
            points = [(.5*x/n-.25, .5*y/n-.25, 0) for y in range(n+1) for x in range(n+1)]
            body = fx.mesh("Body", points, patch(n))
            shell = fx.cube("Coat", mat=fx.material())
            s.body = body
            s.occluders.add().object = shell
            body.select_set(True)
            ctx.view_layer.objects.active = body
            if audit:
                shell.keyframe_insert('location', frame=1)
                shell.location.x = 4
                shell.keyframe_insert('location', frame=10)
                ctx.scene.frame_set(1)
                fx.mask(body, weights=[int(i % (n+1) < n//2) for i in range(len(points))])
            ctx.view_layer.update()
            for action in (["audit"] if audit else ["analyze", "KEEP", "HIDE"]):
                if action in ("KEEP", "HIDE"):
                    ui.select_body_faces(ctx, s, [n*n//2 + n//2])
                start = time.perf_counter()
                if audit:
                    workflow.run_sync(ctx, s)
                elif action == "analyze":
                    assert bpy.ops.underwhere.analyze() == {'FINISHED'}
                else:
                    assert bpy.ops.underwhere.override(action=action, review_only=False) == {'FINISHED'}
                samples.setdefault(action, []).append(time.perf_counter() - start)
                r = workflow.read_report(s)
                plan = r['output_plan']
                assert adapter.digest(plan) == r['output_verification']['plan_digest']
                assert len(r['sampled_states']) == frames
                if audit:
                    assert r['counts'] == {'KEEP_EXPOSED': n*n} and r['findings']['UNSAFE_EXISTING_MASK'] == n*n//2
                else:
                    assert r['counts'] == {'HIDE_CANDIDATE': n*n}
                    assert plan['hidden_polygon_count'] == n*n - int(action == "KEEP")
                evidence = adapter.digest([r['faces'], plan, r['output_verification']])
                assert results.setdefault(action, evidence) == evidence
        for action, times in samples.items():
            emit(action, times, results[action], faces=n*n, states=frames,
                 rays=r['resolution']['rays'], sampling=r['timings_seconds']['sampling'])

    underwhere.register()
    try:
        workload(12, 1, 1)
        for size, frames in ([(176, 1)] if quick else [(64, 1), (64, 4), (128, 1), (176, 1)]):
            workload(size, frames, repeats)
        if not quick:
            workload(128, 2, repeats, audit=True)
    finally:
        if ctx.mode == 'EDIT_MESH':
            bpy.ops.object.mode_set(mode='OBJECT')
        underwhere.unregister()


if __name__ == "__main__":
    in_blender = "bpy" in sys.modules
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--repeats", type=int, default=3 if in_blender else 5)
    parser.add_argument("--quick", action="store_true")
    if in_blender:
        import bpy
        if not bpy.app.background or bpy.data.filepath or '--factory-startup' not in sys.argv:
            parser.error('Use an empty background factory session')
    args = parser.parse_args((sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
                             if in_blender else None)
    if args.repeats < 1:
        parser.error("Positive repeat count required")
    sys.path[:0] = [str(args.root / p) for p in ('addon', 'tests/extension')]
    import underwhere
    print('ENV', underwhere.VERSION, platform.system(), platform.machine(), platform.python_version(),
          bpy.app.version_string if in_blender else 'Python', flush=True)
    (operators if in_blender else plans)(args.repeats, args.quick)
