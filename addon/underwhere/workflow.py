"""Result lifecycle, live freshness checks and report export."""
import json
from pathlib import Path
import time
from collections import Counter, OrderedDict
from contextlib import contextmanager
import uuid

import bpy

from . import blender_adapter as adapter, regions
from .analysis import analyze_steps
from .timeline import temporary_frames
from .core.contracts import output_plan, removal_counts
from .core.contracts import aggregate, finding, CANDIDATE, KEEP, REVIEW
from .core.reports import review_summary, shared_report

LIVE_RUNS = set()
BUSY = set()
DIRTY = set()
REPORT_CACHE = OrderedDict()
LIVE_GUARDS = {}
REVIEW_STATS = {}
PREFLIGHT_GUARDS = {}
RETURN_PREVIEWS = {}
MODAL_OWNERS = {}
CHECKING_COPIES = {}
PENDING_STATES = set()
JOB_LABELS = {}
MAX_REPORT_REVISIONS = 64
REFERENCE_SCHEMA = "UNDERWHERE_SESSION_REPORT_REFERENCE_V1"


def scene_key(scene):
    return scene.as_pointer()


def read_report(settings):
    raw = settings.result_json
    if not raw:
        raise adapter.InputError("ANALYSIS_REQUIRED")
    if len(raw) > 256:
        raise adapter.InputError("STALE: legacy embedded report; Analyze again")
    try:
        reference = json.loads(raw)
        token = reference["token"] if reference["schema"] == REFERENCE_SCHEMA else None
    except (ValueError, KeyError, TypeError) as exc:
        raise adapter.InputError("STALE: invalid report reference; Analyze again") from exc
    if not isinstance(token, str) or token not in REPORT_CACHE:
        raise adapter.InputError("STALE: session report expired; Analyze again")
    REPORT_CACHE.move_to_end(token)
    return REPORT_CACHE[token]


def cache_report(token, report):
    REPORT_CACHE[token] = report
    REPORT_CACHE.move_to_end(token)
    while len(REPORT_CACHE) > MAX_REPORT_REVISIONS:
        REPORT_CACHE.popitem(last=False)
    runs = {value["run_id"] for value in REPORT_CACHE.values()}
    LIVE_RUNS.intersection_update(runs)
    PENDING_STATES.intersection_update(runs)
    for run_id in list(LIVE_GUARDS):
        if run_id not in runs:
            LIVE_GUARDS.pop(run_id)
            REVIEW_STATS.pop(run_id, None)
    # The UI list is transient. Keep it per run in the window manager so it
    # cannot turn into thousands of scene properties in a saved .blend.
    lists = bpy.context.window_manager.underwhere_lists
    for i in reversed(range(len(lists))):
        if lists[i].name not in runs:
            lists.remove(i)


def invalidate_edited_copy(scene, depsgraph=None):
    """Drop only the actual-copy inspection. Input verdicts stay reusable."""
    settings = scene.underwhere
    try:
        report = read_report(settings)
    except adapter.InputError:
        return
    if not report.get("recheck", {}).get("actual"):
        return
    output = report["outputs"][-1]
    objects = {scene.objects.get(name) for name in output["objects"]}
    changed = None in objects
    if not changed:
        changed = any(obj.type != 'MESH' or obj.get(adapter.OWNER) != "OUTPUT"
                      or obj.hide_render or obj.hide_viewport
                      or not obj.visible_camera or obj.is_holdout or obj.is_shadow_catcher
                      or any(m.show_viewport != m.show_render for m in obj.modifiers)
                      for obj in objects)
    if not changed and depsgraph is None and bpy.context.scene == scene:
        try:
            for obj in objects:
                adapter.check_visibility(bpy.context, obj)
        except adapter.InputError:
            changed = True
    if not changed and depsgraph is not None:
        # Frame navigation animates both source and copy. The original pose
        # will be verified on return. Direct edits at that pose expire the check.
        start = report["input"]
        if (scene.frame_current, scene.frame_subframe) == (start["frame"], start["subframe"]):
            data = {obj.data for obj in objects} | {obj.data.shape_keys for obj in objects}
            changed = any(update.id.original in data or (update.id.original in objects and
                          (update.is_updated_geometry or update.is_updated_transform))
                          for update in depsgraph.updates)
    if changed:
        # Do not write to RNA from a depsgraph handler.
        for token, cached in list(REPORT_CACHE.items()):
            if cached.get("recheck") is report["recheck"]:
                current = cached.copy()
                current.pop("recheck")
                REPORT_CACHE[token] = current


def topology_digest(report):
    """Identity of the analysed faces: choices carry over only while this matches."""
    return adapter.digest([report["source_polygons"], [part["name"] for part in adapter.body_parts(report)]])


def remember_choices(settings, report):
    """Keep the Keep / Hide choices in the .blend, since results are session-only."""
    if not report.get("topology_digest"):
        return
    overrides = report.get("overrides", {})
    settings.saved_choices = json.dumps({
        "topology": report["topology_digest"],
        "HIDE": sorted(int(face) for face, value in overrides.items() if value == "HIDE"),
        "KEEP": sorted(int(face) for face, value in overrides.items() if value == "KEEP"),
    }, separators=(",", ":"))


def restore_choices(settings, report):
    """Earlier choices for the same faces; returns how many were restored."""
    try:
        saved = json.loads(settings.saved_choices) if settings.saved_choices else None
    except ValueError:
        return 0
    if not isinstance(saved, dict) or saved.get("topology") != report["topology_digest"]:
        return 0
    count = len(report["faces"])
    report["overrides"] = {str(face): value for value in ("HIDE", "KEEP") for face in saved.get(value, [])
                           if isinstance(face, int) and 0 <= face < count}
    return len(report["overrides"])


def inspection_key(report):
    return adapter.digest([report["run_id"], report["output_verification"]["plan_digest"],
                           report["overrides"], len(report["outputs"])])


def save_report(settings, report):
    # Undo stores only a tiny immutable revision reference. Geometry/evidence
    # stays in bounded session memory; revisions share those immutable arrays.
    try:
        new_run = read_report(settings)["run_id"] != report["run_id"]
    except adapter.InputError:
        new_run = True
    stored = report.copy()
    stored["overrides"] = report.get("overrides", {}).copy()
    stored["outputs"] = list(report.get("outputs", []))
    stored["output_plan"] = output_plan(stored)
    stored["regions"] = regions.build(stored)
    if stored["input"]["mode"] == "GENERATE":
        stored["removal_counts"] = removal_counts(stored)
    for inspection in ("recheck", "experiment"):
        if inspection in stored and stored[inspection]["key"] != inspection_key(stored):
            del stored[inspection]
    token = uuid.uuid4().hex
    cache_report(token, stored)
    settings.result_json = json.dumps({"schema": REFERENCE_SCHEMA, "token": token}, separators=(",", ":"))
    remember_choices(settings, stored)
    settings.region_index = min(settings.region_index, max(1, len(stored["regions"])))
    settings.example_index = min(settings.example_index, max(1, len(stored.get("recheck", {}).get("examples", []))))
    if not new_run:
        return  # Findings are immutable for the lifetime of a run.
    entries = bpy.context.window_manager.underwhere_lists.add()
    entries.name = stored["run_id"]
    settings.issue_index = 0
    settings.face_index = 0
    settings.region_index = settings.example_index = 1
    for face in report["faces"]:
        if face["finding"] or face["verdict"] == REVIEW:
            item = entries.issues.add()
            item.face = face["face"]
            item.label = face["finding"] or face["verdict"]


def discard_legacy_report(settings):
    if "issues" in settings:
        del settings["issues"]
    if len(settings.result_json) > 256:
        settings.result_json = ""
        settings.status = "STALE: legacy embedded report removed; Analyze again"


def guard(context, settings):
    return (context.scene.frame_current, context.scene.frame_subframe,
            adapter.digest(adapter.settings_record(settings, context.scene)),
            tuple(obj.as_pointer() if obj else 0 for obj in adapter.body_objects(settings)),
            tuple(item.object.as_pointer() if item.object else 0 for item in settings.occluders),
            settings.existing_mask, adapter.visibility_signature(context, settings))


def session_report(context, settings):
    key = scene_key(context.scene)
    if key in BUSY:
        raise adapter.InputError("ANALYSIS_ALREADY_RUNNING")
    report = read_report(settings)
    if report["run_id"] not in LIVE_RUNS:
        settings.status = "STALE: re-analyze after loading or enabling"
        raise adapter.InputError(settings.status)
    return report


def choice_report(context, settings):
    """Only the current mesh and face mapping are needed to record a choice.
    Input edits during selection may invalidate other poses. Leave those
    checks pending until an operation actually consumes multi-pose evidence.
    """
    return fresh_report(context, settings, verify=False, choice=True)


def fresh_report(context, settings, *, verify=True, choice=False):
    report = session_report(context, settings)
    key = scene_key(context.scene)
    if (not verify and key not in DIRTY and (choice or report["run_id"] not in PENDING_STATES)
            and LIVE_GUARDS.get(report["run_id"]) == guard(context, settings)):
        return report
    BUSY.add(key)
    try:
        with object_mode(context, settings):
            _, fingerprint = adapter.snapshot(context, settings)
            # frame_set can reset unkeyed animation edits. Reject a changed
            # current input before touching the timeline.
            if fingerprint == report["fingerprint"]:
                if choice and len(report["sampled_states"]) > 1:
                    PENDING_STATES.add(report["run_id"])
                else:
                    validate_states(context, settings, report)
                    PENDING_STATES.discard(report["run_id"])
    except Exception:
        settings.status = "STALE: input is no longer supported"
        raise
    finally:
        BUSY.discard(key)
    if fingerprint != report["fingerprint"]:
        settings.status = "STALE: inputs changed; Analyze again"
        raise adapter.InputError(settings.status)
    settings.status = "READY"
    DIRTY.discard(key)
    LIVE_GUARDS[report["run_id"]] = guard(context, settings)
    return report


@contextmanager
def object_mode(context, settings):
    active = context.edit_object
    was_edit = context.mode == 'EDIT_MESH' and active is not None and (
        active in adapter.body_objects(settings) or adapter.is_preview(active))
    editing = set(context.objects_in_mode) if was_edit else set()
    if context.mode != 'OBJECT' and not was_edit:
        obj = context.edit_object or context.active_object
        code = "EDIT_MODE_ELSEWHERE" if context.mode.startswith('EDIT') else "OTHER_MODE_ELSEWHERE"
        raise adapter.InputError(f"{code}: {obj.name if obj else '?'}")
    try:
        if was_edit:
            bpy.ops.object.mode_set(mode='OBJECT')
        yield
    finally:
        if was_edit and context.mode == 'OBJECT':
            # Only objects in the original edit session should re-enter it.
            others = set(context.selected_objects) - editing
            for obj in others:
                obj.select_set(False)
            for obj in editing:
                obj.select_set(True)
            context.view_layer.objects.active = active
            bpy.ops.object.mode_set(mode='EDIT')
            for obj in others:
                obj.select_set(True)


def selected_frames(settings):
    if settings.scope == 'CURRENT_POSE_ONLY':
        return []
    try:
        frames = sorted({int(value.strip()) for value in settings.frames.split(',')})
    except ValueError as exc:
        raise adapter.InputError("FRAMES_REQUIRED: comma-separated integer frames") from exc
    if not frames or len(frames) > 32 or min(frames) < -1048574 or max(frames) > 1048574:
        raise adapter.InputError("FRAME_LIMIT: choose 1–32 valid frames")
    return frames


def validate_states(context, settings, report):
    """Future sampled-frame animation edits may leave the current pose unchanged."""
    states = [state for state in report.get('sampled_states', []) if 'fingerprint' in state]
    scene = context.scene
    original = scene.frame_current, scene.frame_subframe
    # Callers already compared the current snapshot.
    states = [s for s in states if (s['frame'], s['subframe']) != original]
    if not states:
        return
    with temporary_frames(context):
        for state in states:
            scene.frame_set(state['frame'], subframe=state['subframe'])
            if adapter.snapshot(context, settings)[1] != state['fingerprint']:
                raise adapter.InputError('STALE: sampled frame changed; Analyze again')


def verify_copy_steps(context, settings, report, revision):
    """Check every sampled frame, restoring the original pose before yielding.

    Watch for edits between slices. Synchronous frame evaluations trigger
    depsgraph callbacks too, so only watch while suspended in the event loop.
    """
    scene = context.scene
    key = scene_key(scene)
    baseline = LIVE_GUARDS.get(report["run_id"])
    states = report["sampled_states"]
    for n, state in enumerate(states):
        CHECKING_COPIES[key] = False
        try:
            yield n / len(states)
        finally:
            edited = CHECKING_COPIES.pop(key, False)
        if (edited or settings.result_json != revision or context.mode != 'OBJECT'
                or report["run_id"] not in LIVE_RUNS or guard(context, settings) != baseline):
            raise adapter.InputError("STALE: inputs changed; Analyze again")
        with temporary_frames(context, enabled=n > 0):
            if n:
                scene.frame_set(state["frame"], subframe=state["subframe"])
            if adapter.snapshot(context, settings)[1] != state["fingerprint"]:
                raise adapter.InputError("STALE: sampled frame changed; Analyze again")
    if len(states) > 1 and adapter.snapshot(context, settings)[1] != report["fingerprint"]:
        raise adapter.InputError("STALE: inputs changed; Analyze again")
    DIRTY.discard(key)
    PENDING_STATES.discard(report["run_id"])
    return report


def required_states(settings, base):
    current = (base["frame"], base["subframe"])
    return [current] + [(frame, 0.0) for frame in selected_frames(settings) if (frame, 0.0) != current]


def state_caption(report):
    return ", ".join(f"{state['frame'] + state['subframe']:g}" for state in report["sampled_states"])


def analyze_states(context, settings, base, fingerprint, states):
    scene = context.scene
    existing_hidden = set(base["existing_mask"]["hidden_faces"])
    merged = None
    sampled = []
    evidence = {}
    for number, (frame, subframe) in enumerate(states):
        if number == 0:
            state, state_fingerprint = base, fingerprint
        else:
            with temporary_frames(context):
                scene.frame_set(frame, subframe=subframe)
                state, state_fingerprint = adapter.snapshot(context, settings)
        if (state["body"]["polygons"] != base["body"]["polygons"] or
                state["existing_mask"]["hidden_faces"] != base["existing_mask"]["hidden_faces"]):
            raise adapter.InputError("STATE_TOPOLOGY_OR_MASK_CHANGED")
        iterator = analyze_steps(state, fingerprint)
        try:
            while True:
                try:
                    step = next(iterator)
                except StopIteration as done:
                    result = done.value
                    break
                yield {"stage": f"Frame {frame + subframe:g}: {step['stage']}",
                       "progress": (number + step['progress']) / len(states)}
        finally:
            iterator.close()
        regions.capture_state(evidence, result, number)
        for issue in result['occluder_issues']:
            issue['frame'] = frame
        sampled.append({"frame": frame, "subframe": subframe, "counts": result["counts"],
                        "is_current_pose": number == 0,
                        "fingerprint": state_fingerprint})
        if merged is None:
            merged = result
            # Per-state tallies for the Poses comparison; the verdict itself
            # stays the strict aggregate (exposed in any state means Keep).
            for face in merged["faces"]:
                face["hidden_states"] = int(face["verdict"] == CANDIDATE)
                face["exposed_states"] = int(face["verdict"] == KEEP)
        else:
            for face, other in zip(merged["faces"], result["faces"]):
                face["hidden_states"] += int(other["verdict"] == CANDIDATE)
                face["exposed_states"] += int(other["verdict"] == KEEP)
                label = aggregate([face["verdict"], other["verdict"]])
                if other["verdict"] == label and face["verdict"] != label:
                    face["witness"] = other["witness"]
                face["verdict"] = label
                face["finding"] = finding(label, face["face"] in existing_hidden)
                face["reason_codes"] = sorted(set(face["reason_codes"] + other["reason_codes"]))
                face["user_assumed_materials"] = sorted(set(face["user_assumed_materials"] + other["user_assumed_materials"]))
                for field in ("realized_probe_radius", "realized_max_leaf_edge"):
                    face[field] = max(face[field], other[field])
                face["rays"] += other["rays"]
            for field in merged["timings_seconds"]:
                merged["timings_seconds"][field] += result["timings_seconds"][field]
            merged["occluder_issues"].extend(result["occluder_issues"])
            merged["assumptions"]["opaque_materials"] = sorted(set(
                merged["assumptions"]["opaque_materials"] + result["assumptions"]["opaque_materials"]))
    merged["sampled_states"] = sampled
    merged["region_evidence"] = evidence
    merged['area_reference_state'] = {'frame': base['frame'], 'subframe': base['subframe']}
    merged['input']['frame'] = base['frame']
    merged['input']['subframe'] = base['subframe']
    merged["counts"] = dict(Counter(f["verdict"] for f in merged["faces"]))
    merged["findings"] = dict(Counter(f["finding"] for f in merged["faces"] if f["finding"]))
    merged["areas"] = {label: sum(f["area"] for f in merged["faces"] if f["verdict"] == label)
                       for label in (CANDIDATE, KEEP, REVIEW)}
    merged["resolution"]["rays"] = sum(f["rays"] for f in merged["faces"])
    merged["resolution"]["realized_max_probe_radius"] = max(f["realized_probe_radius"] for f in merged["faces"])
    merged["resolution"]["realized_max_leaf_edge"] = max(f["realized_max_leaf_edge"] for f in merged["faces"])
    merged["assumptions"]["dependent_candidate_faces"] = sum(
        f["verdict"] == CANDIDATE and bool(f["user_assumed_materials"]) for f in merged["faces"])
    # Comparison stays at the original scene state, not the last sampled frame.
    merged["preview_vertices"] = base["body"]["vertices"]
    body_vertices = base['body']['vertices']
    low = min(v[0] for v in body_vertices)
    high = max(v[0] for v in body_vertices)
    merged['preview_offset_x'] = max(
        high, *(v[0] for obj in base['occluders'] for v in obj['vertices'])) - low + max((high - low) * .25, .01)
    return merged


def start(context, settings):
    key = scene_key(context.scene)
    if key in BUSY:
        raise adapter.InputError("ANALYSIS_ALREADY_RUNNING")
    BUSY.add(key)
    began = time.perf_counter()
    try:
        state, fingerprint = adapter.snapshot(context, settings)
        settings.progress = 0.0
        settings.status = "Analyzing"
        states = required_states(settings, state)  # Current frame/subframe is mandatory.
        return analyze_states(context, settings, state, fingerprint, states), time.perf_counter() - began
    except Exception:
        BUSY.discard(key)
        raise


def finish(context, settings, report, snapshot_seconds):
    # Fail closed if a user edits inputs while the modal job is running.
    _, current = adapter.snapshot(context, settings)
    if current != report["fingerprint"]:
        raise adapter.InputError("INPUT_CHANGED_DURING_ANALYSIS")
    validate_states(context, settings, report)
    report["timings_seconds"]["snapshot"] = snapshot_seconds
    report["environment"]["platform"] = __import__("platform").platform()
    report["wire_vertices"] = sorted({
        part["vertex_offset"] + v
        for part, obj in zip(adapter.body_parts(report), adapter.body_objects(settings))
        for edge in obj.data.edges if edge.is_loose for v in edge.vertices
    })
    report["topology_digest"] = topology_digest(report)
    report["carried_choices"] = restore_choices(settings, report)
    report["output_plan"] = output_plan(report)
    began = time.perf_counter()
    report["output_verification"] = adapter.measure_plan(context, settings, report)
    report["timings_seconds"]["output_verification"] = time.perf_counter() - began
    LIVE_RUNS.add(report["run_id"])
    LIVE_GUARDS[report["run_id"]] = guard(context, settings)
    DIRTY.discard(scene_key(context.scene))
    save_report(settings, report)
    settings.status = "READY"
    settings.progress = 1.0
    adapter.clear_preview(context.scene)


def run_sync(context, settings):
    iterator, elapsed = start(context, settings)
    try:
        while True:
            try:
                step = next(iterator)
                settings.progress = step["progress"]
            except StopIteration as done:
                finish(context, settings, done.value, elapsed)
                return done.value
    finally:
        iterator.close()
        BUSY.discard(scene_key(context.scene))


def export_report(context, settings, path, *, private=False, aggregates=False):
    if private and aggregates:
        raise adapter.InputError("Choose either a review summary or full diagnostics.")
    report = fresh_report(context, settings)
    destination = Path(bpy.path.abspath(path)).resolve()
    if destination.suffix.lower() != ".json":
        raise adapter.InputError("Choose a .json report filename")
    package = Path(__file__).resolve().parent
    if destination.is_relative_to(package):
        raise adapter.InputError("Do not write reports inside the installed Extension")
    # File browser handles overwrite confirmation; serialize before opening.
    summarize = review_summary if aggregates else shared_report
    payload = json.dumps(report if private else summarize(report), ensure_ascii=False, indent=2, allow_nan=False)
    destination.write_text(payload, encoding="utf-8")
    return destination
