"""Check the proposed geometry or map each evaluated copy back to source corners."""
from . import blender_adapter as adapter, selection, sightlines, workflow

CHANGED = "The evaluated copy no longer matches. Create a fresh copy."


def _retained(context, state, hidden, objects):
    body = state["body"]
    retained = []
    graph = context.evaluated_depsgraph_get()
    for part, obj in zip(body["parts"], objects, strict=True):
        start = part["face_offset"]
        ids = [i for i in range(start, start+part["face_count"]) if i not in hidden]
        evaluated = obj.evaluated_get(graph)
        mesh = evaluated.to_mesh()
        try:
            if mesh is None or len(mesh.polygons) != len(ids):
                raise adapter.InputError(CHANGED)
            mesh.calc_loop_triangles()
            vertices = [tuple(evaluated.matrix_world @ v.co) for v in mesh.vertices]
            corners = {}
            for i, face in zip(ids, mesh.polygons):
                original = body["polygons"][i]
                if len(original) != len(face.vertices):
                    raise adapter.InputError(CHANGED)
                for src, v in zip(original, face.vertices):
                    if (vertices[v] != body["vertices"][src] or corners.setdefault(v, src) != src):
                        raise adapter.InputError(CHANGED)
            retained.extend((ids[t.polygon_index], [corners[i] for i in t.vertices])
                            for t in mesh.loop_triangles)
        finally:
            evaluated.to_mesh_clear()
    return retained


def check(context, settings, *, actual=False):
    if context.mode != 'OBJECT':
        raise adapter.InputError("OBJECT_MODE_REQUIRED")
    report = workflow.fresh_report(context, settings)
    objects = selection.output_objects(context, report) if actual else None
    hidden = set(report["output_plan"]["hidden_faces"])
    original = context.scene.frame_current, context.scene.frame_subframe
    key = workflow.scene_key(context.scene)
    if key in workflow.BUSY:
        raise adapter.InputError("ANALYSIS_ALREADY_RUNNING")
    workflow.BUSY.add(key)
    frames, lost, behind, examples = [], set(), set(), []
    try:
        for n, sampled in enumerate(report["sampled_states"]):
            if n:
                context.scene.frame_set(sampled["frame"], subframe=sampled["subframe"])
            state, fingerprint = adapter.snapshot(context, settings)
            if fingerprint != sampled["fingerprint"]:
                raise adapter.InputError("STALE: sampled frame changed; Analyze again")
            retained = _retained(context, state, hidden, objects) if actual else None
            stats = sightlines.scan(state, hidden, retained)
            behind.update(stats.pop("behind"))
            hits = stats.pop("examples")
            lost.update(hits)
            for i, hit in sorted(hits.items()):
                examples.append(dict(hit, state=n, manual=report["overrides"].get(str(i)) == "HIDE"))
            frames.append(stats)
    finally:
        try:
            if (context.scene.frame_current, context.scene.frame_subframe) != original:
                context.scene.frame_set(original[0], subframe=original[1])
        finally:
            workflow.BUSY.discard(key)
    if len(frames) > 1 and adapter.snapshot(context, settings)[1] != report["fingerprint"]:
        raise adapter.InputError("STALE: inputs changed; Analyze again")
    result = dict(actual=actual, key=workflow.inspection_key(report), frames=frames,
                  lost=sorted(lost), behind=sorted(behind), examples=examples,
                  manual=sum(report["overrides"].get(str(i)) == "HIDE" for i in lost))
    workflow.save_report(settings, dict(report, recheck=result))
    return result
