"""Guarded selection of original faces and the last output in the current view layer."""
from contextlib import contextmanager

import bpy

from . import blender_adapter as adapter
from .core.contracts import last_output_matches


def selectable(context, obj):
    return (obj is not None and obj.type == 'MESH' and not obj.hide_select
            and context.view_layer.objects.get(obj.name) == obj
            and obj.visible_get(view_layer=context.view_layer))


def output_objects(context, report):
    if not report.get("outputs"):
        raise adapter.InputError("The copy no longer exists.")
    if not last_output_matches(report):
        raise adapter.InputError("COPY_OUTDATED")
    output = report["outputs"][-1]
    names = output.get("objects", [output.get("object")])
    objects = [bpy.data.objects.get(name) for name in names or [] if name]
    if (not objects or len(objects) != len(adapter.body_parts(report))
            or len(objects) != len(names) or len(set(objects)) != len(objects)
            or any(not selectable(context, obj) or obj.get(adapter.OWNER) != "OUTPUT"
                   for obj in objects)):
        raise adapter.InputError("COPY_UNAVAILABLE")
    return objects


def validate_faces(context, layout, indices):
    """Reject hidden faces and ambiguous selection on a shared Mesh."""
    import bmesh
    wanted = set(indices)
    if not wanted:
        raise adapter.InputError("No matching faces")
    if len({obj.data for obj, _ in layout}) != len(layout):
        raise adapter.InputError("FACE_SELECTION_UNAVAILABLE")
    found = 0
    for obj, offset in layout:
        if not selectable(context, obj):
            raise adapter.InputError("FACE_SELECTION_UNAVAILABLE")
        mesh = obj.data
        faces = bmesh.from_edit_mesh(mesh).faces if mesh.is_editmode else mesh.polygons
        for face in faces:
            if face.index + offset in wanted:
                if face.hide:
                    raise adapter.InputError("FACE_SELECTION_UNAVAILABLE")
                found += 1
    if found != len(wanted):
        raise adapter.InputError("FACE_SELECTION_UNAVAILABLE")


@contextmanager
def restore_on_error(context, bodies=()):
    """Validation can leave comparison edit mode. Restore it even on refusal."""
    active = context.view_layer.objects.active
    selected = list(context.selected_objects)
    mode = context.mode
    if mode not in {'OBJECT', 'EDIT_MESH'} or (
            mode == 'EDIT_MESH' and active not in bodies and not adapter.is_preview(active)):
        # Other editors must never be forced out of their current mode.
        raise adapter.InputError("EDIT_MODE_ELSEWHERE: " + (active.name if active else "?"))
    selection_mode = tuple(context.tool_settings.mesh_select_mode)
    snapshots = []

    def save_faces():
        import bmesh
        for obj in bodies:
            mesh = obj.data
            if mesh.is_editmode:
                bm = bmesh.from_edit_mesh(mesh)
                groups = bm.verts, bm.edges, bm.faces
            else:
                groups = mesh.vertices, mesh.edges, mesh.polygons
            snapshots.append((mesh, [bytes(e.select for e in group) for group in groups]))
    try:
        yield save_faces
    except Exception:
        try:
            if context.mode == 'EDIT_MESH':
                bpy.ops.object.mode_set(mode='OBJECT')
            for mesh, masks in snapshots:
                for group, mask in zip((mesh.vertices, mesh.edges, mesh.polygons), masks):
                    for element, state in zip(group, mask):
                        element.select = bool(state)
            for obj in context.selected_objects:
                obj.select_set(False)
            for obj in selected:
                obj.select_set(True)
            context.view_layer.objects.active = active
            context.tool_settings.mesh_select_mode = selection_mode
            if mode == 'EDIT_MESH':
                bpy.ops.object.mode_set(mode='EDIT')
        except (ReferenceError, RuntimeError):
            pass  # An object was removed while the inputs were being validated.
        raise
