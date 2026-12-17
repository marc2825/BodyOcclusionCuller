"""Additional finite pose checks on disposable objects. Original rigs are read-only."""
from contextlib import contextmanager
from math import cos, radians, sin
import re
from types import SimpleNamespace

import bpy
from mathutils import Quaternion

from . import analysis, blender_adapter as adapter, workflow
from .core.contracts import CANDIDATE, KEEP, REVIEW


# Explicit identifiers keep saved maps and result rows independent of UI language.
ROLES = {
    "spine": "Spine",
    "arm_l": "Left upper arm", "arm_r": "Right upper arm",
    "forearm_l": "Left forearm", "forearm_r": "Right forearm",
    "thigh_l": "Left thigh", "thigh_r": "Right thigh",
    "shin_l": "Left shin", "shin_r": "Right shin",
}
PRESETS = {
    "RAISE": "Arms up", "REACH": "Reach forward", "FLEX": "Bend elbows and knees",
    "SQUAT": "Squat", "SIT": "Seated", "LIFT_L": "Raise left leg", "LIFT_R": "Raise right leg",
    "TWIST_L": "Turn left", "TWIST_R": "Turn right", "COMBINE": "Reach, step and turn",
}
MODE = "Finish editing and switch to Object Mode to test poses."
GENERATE = "Fixed poses require Find hideable faces. Use listed frames to check a mask."
NO_HIDES = "There are no hidden output faces to test."
RIG = "Use one enabled Armature modifier on every Body and clothing mesh, all linked to the same rig."
DYNAMIC = "Constraints, drivers, physics or animated mesh data require listed frames."
TRANSFORM = "Use a local, unmirrored rig with uniform scale and a simple parent setup."
DEFORM = "Use ordinary deform bones and vertex groups in Pose Position."
MAPPING = "Choose a different bone for each role. Check missing or ambiguous names."
HIERARCHY = "Check the spine, arm and leg chains and their rest directions. Use a T or A rest pose."
CHANGED = "The pose settings or input changed. Run the pose tests again."
UNSUPPORTED = "This rig cannot reproduce the requested directions. Use listed frames."
EMPTY = "No matching pose faces. Check the pose results."
SELECT = "Some Body parts share mesh data or cannot be selected."


def _canonical(name):
    name = re.split('[:|]', name)[-1].casefold()
    return re.sub(r'^(mixamorig|def)', '', re.sub(r'[. _-]', '', name))


def suggest(bones):
    """Exact aliases only. Ambiguous pairs are deliberately left for the author."""
    names = {"spine": {"spine", "上半身"}}
    for suffix, prefix, jp in (("l", "left", "左"), ("r", "right", "右")):
        for part, en, ja in (
            ("arm", ("upperarm", "arm"), ("腕",)),
            ("forearm", ("forearm", "lowerarm"), ("肘", "ひじ")),
            ("thigh", ("thigh", "upleg", "upperleg"), ("足",)),
            ("shin", ("shin", "calf", "lowerleg", "leg"), ("膝", "ひざ")),
        ):
            names[f"{part}_{suffix}"] = {s + a for s in (suffix, prefix) for a in en} | {
                a + s for s in (suffix, prefix) for a in en} | {jp + a for a in ja}
    normalized = [(b.name, _canonical(b.name)) for b in bones]
    choices = {}
    for role, aliases in names.items():
        matches = [name for name, key in normalized if key in aliases]
        if len(matches) == 1:
            choices[role] = matches[0]
    return choices


def armature(settings):
    """Cheap lookup for the name picker. Execution checks the whole setup."""
    if not settings.body:
        return None
    return next((mod.object for mod in settings.body.modifiers if mod.type == 'ARMATURE'), None)


def _validate(context, settings):
    if context.mode != 'OBJECT':
        raise adapter.InputError(MODE)
    if settings.mode != 'GENERATE':
        raise adapter.InputError(GENERATE)
    bodies, clothes, _ = adapter.inputs(context, settings)
    rig = armature(settings)
    if rig is None:
        raise adapter.InputError(RIG)
    if rig.mode != 'OBJECT':
        raise adapter.InputError(f"RIG_MODE: {rig.name}")
    if rig.library or rig.data.library or rig.override_library or rig.data.override_library:
        raise adapter.InputError(TRANSFORM)
    axes = rig.matrix_world.to_3x3()
    scale = max(v.length for v in axes.col)
    if (axes.determinant() <= 0 or scale <= 1e-10 or
            any(abs(v.length / scale - 1) > 1e-5 for v in axes.col) or
            abs(axes.determinant() / scale**3 - 1) > 1e-5):
        raise adapter.InputError(TRANSFORM)
    for obj in [rig, *bodies, *clothes]:
        if (obj.parent and obj.parent_type != 'OBJECT') or obj.rigid_body or obj.mode != 'OBJECT':
            raise adapter.InputError(TRANSFORM)
        if (obj.constraints or "drivers" in adapter.animation_sources(obj)
                or adapter.animation_sources(obj.data)):
            raise adapter.InputError(DYNAMIC)
    if any(b.constraints for b in rig.pose.bones):
        raise adapter.InputError(DYNAMIC)
    if rig.data.pose_position != 'POSE' or any(b.bbone_segments > 1 for b in rig.data.bones):
        raise adapter.InputError(DEFORM)
    deform = {b.name for b in rig.data.bones if b.use_deform}
    for obj in bodies + clothes:
        deformers = [m for m in obj.modifiers if not adapter.shading_only(m)]
        if len(deformers) != 1:
            raise adapter.InputError(RIG)
        mod = deformers[0]
        if mod.type != 'ARMATURE' or mod.object != rig or not mod.show_viewport:
            raise adapter.InputError(RIG)
        groups = {g.index for g in obj.vertex_groups if g.name in deform}
        if (not mod.use_vertex_groups or mod.use_bone_envelopes or mod.vertex_group or not groups
                or not any(g.group in groups and g.weight > 0 for v in obj.data.vertices for g in v.groups)):
            raise adapter.InputError(DEFORM)
        if adapter.animation_sources(obj.data.shape_keys):
            raise adapter.InputError(DYNAMIC)
    return bodies, clothes, rig


def _frame(rig, mapping):
    """Body axes in armature space, independent of object rotation and bone roll."""
    data = rig.data.bones
    if len(set(mapping.values())) != len(ROLES) or any(v not in data for v in mapping.values()):
        raise adapter.InputError(MAPPING)
    bones = {role: data[name] for role, name in mapping.items()}
    for side in ('l', 'r'):
        arm, thigh = bones['arm_' + side], bones['thigh_' + side]
        if (bones["spine"] not in arm.parent_recursive or bones["spine"] in thigh.parent_recursive or
                arm not in bones["forearm_" + side].parent_recursive or
                thigh not in bones["shin_" + side].parent_recursive):
            raise adapter.InputError(HIERARCHY)
    left_arm, right_arm = bones["arm_l"].head_local, bones["arm_r"].head_local
    left_leg, right_leg = bones["thigh_l"].head_local, bones["thigh_r"].head_local
    left = (left_arm - right_arm).normalized()
    vertical = left_arm + right_arm - left_leg - right_leg
    up = (vertical - left.dot(vertical) * left).normalized()
    forward = left.cross(up)
    if forward.length < .99 or (left_leg - right_leg).normalized().dot(left) < .6:
        raise adapter.InputError(HIERARCHY)
    for role, bone in bones.items():
        if not bone.use_deform:
            raise adapter.InputError(DEFORM)
        direction = (bone.tail_local - bone.head_local).normalized()
        test = up if role == "spine" else -up
        if "arm" in role:
            test = left if role.endswith('_l') else -left
        if direction.dot(test) < (.25 if "arm" in role else .6):
            raise adapter.InputError(HIERARCHY)
    return left, forward, up


def _targets(axes, pose, stress):
    """Absolute limb directions and relative spine rotation in the rest body frame."""
    left, forward, up = axes
    targets = {}

    def angle(regular, intense):
        return radians(intense if stress else regular)

    def sagittal(a):
        return -cos(a) * up + sin(a) * forward

    twist = Quaternion()
    if pose.startswith("TWIST") or pose == "COMBINE":
        twist = Quaternion(up, angle(25, 45) * (-1 if pose == "TWIST_R" else 1))
    if pose == "SQUAT":
        twist = Quaternion(left, angle(15, 30))
    for side, outward in (('l', left), ('r', -left)):
        arm, forearm = 'arm_' + side, 'forearm_' + side
        thigh, shin = 'thigh_' + side, 'shin_' + side
        if pose in ("RAISE", "REACH"):
            a = angle(35, 75) if pose == "RAISE" else angle(70, 90)
            target = up if pose == "RAISE" else forward
            targets[arm] = targets[forearm] = cos(a) * outward + sin(a) * target
        elif pose == "FLEX":
            targets[arm] = sagittal(angle(15, 25))
            targets[forearm] = sagittal(angle(90, 140))
            targets[thigh] = sagittal(angle(15, 25))
            targets[shin] = sagittal(angle(-35, -80))
        elif pose in ("SQUAT", "SIT"):
            squat = pose == "SQUAT"
            targets[arm] = targets[forearm] = sagittal(angle(65, 90) if squat else angle(25, 40))
            targets[thigh] = sagittal(angle(45, 75) if squat else angle(80, 95))
            targets[shin] = sagittal(angle(-35, -55) if squat else 0)
        elif pose == 'LIFT_' + side.upper():
            targets[thigh] = sagittal(angle(55, 85))
            targets[shin] = sagittal(angle(40, 60))
        elif pose == "COMBINE":
            if side == 'r':
                targets[arm] = targets[forearm] = twist @ sagittal(angle(80, 105))
            else:
                targets[thigh] = sagittal(angle(45, 80))
                targets[shin] = sagittal(angle(5, 15))
    return twist, targets


def _apply(rig, mapping, axes, pose, stress):
    # Convert a rotation in rest-body coordinates into a channel rotation. The
    # parent's change of frame also applies to descendants through helper bones.
    twist, targets = _targets(axes, pose, stress)
    rotations = {}
    for role in ROLES:
        pb = rig.pose.bones[mapping[role]]
        rest = pb.bone.matrix_local.to_quaternion()
        parent = Quaternion()
        if role == 'spine':
            delta = twist
        elif role in targets:
            parent = next((rotations[b.name] for b in pb.parent_recursive if b.name in rotations), Quaternion())
            current = parent @ (pb.bone.tail_local - pb.bone.head_local).normalized()
            delta = parent.inverted() @ current.rotation_difference(targets[role]) @ parent
        else:
            continue
        pb.rotation_mode = 'QUATERNION'
        pb.rotation_quaternion = rest.inverted() @ delta @ rest
        rotations[pb.name] = parent @ delta
    return rotations


@contextmanager
def _copies(context, rig, sources):
    """Create and dispose of every temporary ID before control returns to Blender."""
    objects, meshes = [], []
    bones = rig.data.copy()
    try:
        bones.animation_data_clear()
        temp_rig = bpy.data.objects.new("UnderWhere_TestRig", bones)
        objects.append(temp_rig)
        context.scene.collection.objects.link(temp_rig)
        temp_rig.matrix_world = rig.matrix_world
        for obj in sources:
            duplicate = obj.copy()
            objects.append(duplicate)
            duplicate.animation_data_clear()
            mesh = obj.data.copy()
            meshes.append(mesh)
            mesh.animation_data_clear()
            duplicate.data = mesh
            duplicate.parent = None
            duplicate.matrix_world = obj.matrix_world
            next(m for m in duplicate.modifiers if m.type == 'ARMATURE').object = temp_rig
            context.scene.collection.objects.link(duplicate)
        context.view_layer.update()
        yield temp_rig, objects[1:]
    finally:
        for obj in reversed(objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        for mesh in meshes:
            if not mesh.users:
                bpy.data.meshes.remove(mesh)
        if not bones.users:
            bpy.data.armatures.remove(bones)
        context.view_layer.update()


class _PoseInput:
    def __init__(self, settings, bodies, clothes):
        self.original = settings
        self.body = bodies[0]
        self.extra_bodies = [SimpleNamespace(object=obj) for obj in bodies[1:]]
        self.occluders = [SimpleNamespace(object=obj) for obj in clothes]

    def __getattr__(self, name):
        return getattr(self.original, name)


def _mapping(settings):
    return {role: getattr(settings.poses, role) for role in ROLES}


def request_key(settings, report):
    return (report["run_id"], report["output_verification"]["plan_digest"],
            settings.poses.level, settings.poses.preset, tuple(_mapping(settings).values()))


def _rig_key(rig):
    return adapter.digest([rig.name, rig.data.name, [list(row) for row in rig.matrix_world], [
        (b.name, b.parent.name if b.parent else None, list(b.head_local), list(b.tail_local),
         [list(row) for row in b.matrix_local], b.use_deform, b.use_inherit_rotation, b.inherit_scale)
        for b in rig.data.bones]])


def prepare(context):
    """Check the actual rig and all chosen frames before starting or replaying a test."""
    s = context.scene.underwhere
    if workflow.scene_key(context.scene) in workflow.BUSY:
        raise adapter.InputError("Wait for the analysis to finish, or cancel it.")
    _validate(context, s)
    report = workflow.fresh_report(context, s, verify=True)
    if not report["output_plan"]["hidden_faces"]:
        raise adapter.InputError(NO_HIDES)
    rig = armature(s)
    _frame(rig, _mapping(s))
    return report, _rig_key(rig)


def pose_snapshot(context, report, stamp, name):
    s = context.scene.underwhere
    bodies, clothes, rig = _validate(context, s)
    if _rig_key(rig) != stamp or adapter.snapshot(context, s)[1] != report["fingerprint"]:
        raise adapter.InputError(CHANGED)
    mapping = _mapping(s)
    axes = _frame(rig, mapping)
    sources = bodies + clothes
    with _copies(context, rig, sources) as (temp_rig, objects):
        rotations = _apply(temp_rig, mapping, axes, name, s.poses.level == 'STRESS')
        context.view_layer.update()
        for bone, rotation in rotations.items():
            pb = temp_rig.pose.bones[bone]
            actual = pb.matrix.to_quaternion() @ pb.bone.matrix_local.to_quaternion().inverted()
            if abs(actual.dot(rotation)) < .99999:
                raise adapter.InputError(UNSUPPORTED)
        for original, duplicate in zip(sources, objects):
            if any(abs(x - y) > 1e-6 * max(abs(x), 1.0)
                   for a, b in zip(original.matrix_world, duplicate.matrix_world) for x, y in zip(a, b)):
                raise adapter.InputError(TRANSFORM)
        proxy = _PoseInput(s, objects[:len(bodies)], objects[len(bodies):])
        state, _ = adapter.snapshot(context, proxy)
    if state["body"]["polygons"] != report["source_polygons"]:
        raise adapter.InputError(CHANGED)
    state["settings"] = report["input"]["settings"].copy()
    return state


def _geometry_key(state):
    # Ignore Blender's auto-numbered names on the disposable clones.
    return adapter.digest([(o["vertices"], o["polygons"], o["triangles"])
                           for o in [state["body"], *state["occluders"]]])


def _subset(state, ids):
    """Only the currently removed faces can be lost. Keep all clothing intact."""
    body = state["body"]
    compact = {source: index for index, source in enumerate(ids)}
    return dict(state, body=dict(
        body, polygons=[body["polygons"][i] for i in ids], parts=[],
        triangles=[(compact[i], tri) for i, tri in body["triangles"] if i in compact]))


def inspect_steps(context, report, stamp, started=None):
    """Yield progress only when there are no temporary Blender objects left."""
    s = context.scene.underwhere
    key, revision = started or (request_key(s, report), s.result_json)
    presets = list(PRESETS) if s.poses.preset == 'ALL' else [s.poses.preset]
    hidden = report["output_plan"]["hidden_faces"]
    rows = []
    for i, name in enumerate(presets):
        if s.result_json != revision or request_key(s, report) != key:
            raise adapter.InputError(CHANGED)
        state = pose_snapshot(context, report, stamp, name)
        digest = _geometry_key(state)
        iterator = analysis.analyze_steps(_subset(state, hidden), digest)
        try:
            while True:
                try:
                    step = next(iterator)
                except StopIteration as done:
                    tested = done.value
                    break
                yield (i + step["progress"]) / len(presets)
        finally:
            iterator.close()
        rows.append({
            "pose": name, "geometry": digest, "rays": tested["resolution"]["rays"],
            "visible": [hidden[f["face"]] for f in tested["faces"] if f["verdict"] == KEEP],
            "unsure": [hidden[f["face"]] for f in tested["faces"] if f["verdict"] == REVIEW],
        })
        del tested, state
    _validate(context, s)
    # Leave unkeyed edits untouched. Replaying frames before testing the
    # current pose can reset channels driven by the user's animation.
    if (s.result_json != revision or request_key(s, report) != key
            or report["run_id"] not in workflow.LIVE_RUNS or _rig_key(armature(s)) != stamp
            or adapter.snapshot(context, s)[1] != report["fingerprint"]):
        raise adapter.InputError(CHANGED)
    workflow.validate_states(context, s, report)
    return {"key": key, "rig": stamp, "rows": rows}


def replay(context, name):
    """Revalidate the plan, frame set, bone map and posed geometry before using face IDs."""
    report, stamp = prepare(context)
    result = report.get("fixed_pose_checks")
    s = context.scene.underwhere
    if not result or result["key"] != request_key(s, report) or stamp != result["rig"]:
        raise adapter.InputError(CHANGED)
    row = next((r for r in result["rows"] if r["pose"] == name), None)
    if row is None:
        raise adapter.InputError(CHANGED)
    state = pose_snapshot(context, report, stamp, name)
    if _geometry_key(state) != row["geometry"]:
        raise adapter.InputError(CHANGED)
    return report, row, state


def preview(context, report, row, state):
    """Use the existing comparison and source-face map, with pose-specific colours."""
    visible, unsure = set(row["visible"]), set(row["unsure"])
    tested = set(report["output_plan"]["hidden_faces"])
    faces = []
    for face in report["faces"]:
        i = face["face"]
        label = KEEP if i in visible else REVIEW if i in unsure else (
            CANDIDATE if i in tested else "ORIGINAL")
        faces.append(dict(face, finding=label))
    vertices = state["body"]["vertices"]
    offset = report["preview_offset_x"] - min(v[0] for v in vertices) + min(
        v[0] for v in report["preview_vertices"])
    copy = adapter.preview(context, dict(report, faces=faces, overrides={}, preview_vertices=vertices,
                                         preview_offset_x=offset), 'CLASSIFY')
    copy["underwhere_pose"] = row["pose"]
    copy["underwhere_pose_level"] = context.scene.underwhere.poses.level
    return copy
