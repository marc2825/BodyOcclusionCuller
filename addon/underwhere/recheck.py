"""Check the proposed geometry or map each evaluated copy back to source corners."""
from . import blender_adapter as adapter, selection, sightlines, workflow

CHANGED = "The evaluated copy no longer matches. Create a fresh copy."


def _retained(context, state, hidden, objects):
    body = state["body"]
    retained = []
    graph = context.evaluated_depsgraph_get()
    for part, obj in zip(body["parts"], objects, strict=True):
        adapter.check_visibility(context, obj)
        if any(m.show_render != m.show_viewport for m in obj.modifiers):
            raise adapter.InputError(CHANGED)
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


def _geometry(context, settings, sampled, hidden, objects):
    """Do not leave a different frame on screen while a job is suspended."""
    scene = context.scene
    current = scene.frame_current, scene.frame_subframe
    point = sampled["frame"], sampled["subframe"]
    with workflow.temporary_frames(context, enabled=point != current):
        if point != current:
            scene.frame_set(point[0], subframe=point[1])
        state, fingerprint = adapter.snapshot(context, settings)
        if fingerprint != sampled["fingerprint"]:
            raise adapter.InputError("STALE: sampled frame changed; Analyze again")
        retained = _retained(context, state, hidden, objects) if objects else None
        return state, retained


def prepare(context, settings, actual, extended, *, interactive):
    if context.mode != 'OBJECT':
        raise adapter.InputError("OBJECT_MODE_REQUIRED")
    # _geometry validates the fingerprint of every pose, including the
    # current one. Do not repeat the entire scan before the first timer tick.
    report = workflow.session_report(context, settings)
    if actual:
        selection.output_objects(context, report)
    return _steps(context, settings, report, settings.result_json, actual, extended, interactive)


def _steps(context, settings, report, revision, actual, extended, interactive):
    plan = report["output_plan"]
    hidden, requested = set(plan["hidden_faces"]), set(plan["requested_faces"])
    states = report["sampled_states"]
    limit = max(sightlines.RAY_LIMIT, 1_048_576 // len(states)) if extended else sightlines.RAY_LIMIT
    frames, lost, behind, examples = [], set(), set(), []
    without = set()

    def guard():
        start = report["input"]
        if (context.mode != 'OBJECT' or settings.result_json != revision
                or (context.scene.frame_current, context.scene.frame_subframe) != (start["frame"], start["subframe"])
                or report["run_id"] not in workflow.LIVE_RUNS):
            raise adapter.InputError("STALE: inputs changed; Analyze again")
        return selection.output_objects(context, report) if actual else None

    for n, sampled in enumerate(states):
        if interactive:
            yield .8 * n / len(states)
        objects = guard()
        # Before advancing the timeline, catch any unkeyed changes made while
        # processing the previous frame. A frame_set could erase those edits.
        if n and interactive and adapter.snapshot(context, settings)[1] != report["fingerprint"]:
            raise adapter.InputError("STALE: inputs changed; Analyze again")
        state, retained = _geometry(context, settings, sampled, hidden, objects)
        if interactive:
            steps = sightlines.scan_steps(state, hidden, retained, limit, requested=requested)
            try:
                while True:
                    try:
                        yield .8 * (n+next(steps))/len(states)
                    except StopIteration as done:
                        stats = done.value
                        break
            finally:
                steps.close()
        else:
            stats = sightlines.scan(state, hidden, retained, limit, requested=requested)
        without.update(stats.pop("without_assumptions", ()))
        behind.update(stats.pop("behind"))
        hits = stats.pop("examples")
        lost.update(hits)
        for i, hit in sorted(hits.items()):
            examples.append(dict(hit, state=n, manual=report["overrides"].get(str(i)) == "HIDE"))
        frames.append(stats)
        del state, retained
    if interactive:
        # The user may have edited either the source or the output during sampling.
        for n, sampled in enumerate(states):
            yield .8 + .2 * n / len(states)
            _geometry(context, settings, sampled, hidden, guard())
    if len(states) > 1 and adapter.snapshot(context, settings)[1] != report["fingerprint"]:
        raise adapter.InputError("STALE: inputs changed; Analyze again")
    result = dict(actual=actual, extended=extended, key=workflow.inspection_key(report), frames=frames,
                  lost=sorted(lost), behind=sorted(behind), examples=examples,
                  uses_assumptions=any(row.get("assumed") for row in frames),
                  without_assumptions=sorted(without), assumption_only=sorted(without - lost),
                  manual=sum(report["overrides"].get(str(i)) == "HIDE" for i in lost))
    workflow.save_report(settings, dict(report, recheck=result))
    return result


def check(context, settings, *, actual=False, extended=False):
    key = workflow.scene_key(context.scene)
    if key in workflow.BUSY:
        raise adapter.InputError("ANALYSIS_ALREADY_RUNNING")
    steps = prepare(context, settings, actual, extended, interactive=False)
    workflow.BUSY.add(key)
    try:
        while True:
            try:
                next(steps)
            except StopIteration as done:
                return done.value
    finally:
        steps.close()
        workflow.BUSY.discard(key)
