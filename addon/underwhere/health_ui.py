"""On-demand current-pose diagnostics. Results live in the revision cache only."""
import bmesh
import bpy
from bpy.props import IntProperty, StringProperty
from bpy.types import Operator

from . import blender_adapter as adapter, health, selection, ui, workflow
from .i18n import t
from .inspection_job import InspectionJob

LABELS = {
    'OPEN': "Boundary loops",
    'BRANCHED_BOUNDARY': "Branched boundaries",
    'NON_MANIFOLD': "Edges shared by more than two faces",
    'SPLIT_FAN': "Faces joined only at a point",
    'WINDING': "Inconsistent winding",
    'DUPLICATE': "Coincident faces",
    'COLLAPSED': "Collapsed corners",
    'ZERO_AREA': "Zero area",
    'WARPED_QUAD': "Non-planar quads",
    'SELF_HIT': "Possible self-intersection",
    'CLOTH_HIT': "Body and clothing intersect",
}
OPEN_NOTE = "Openings can be intentional, e.g. sleeves."
HIT_NOTE = "Check the fit. An intersection alone does not establish visible poke-through."
SHAPE_NOTE = "Check the source mesh. Coverage or shading may be unreliable."
QUAD_NOTE = "Different triangulation may change the surface."

JA = {
    "Check this pose": "このポーズの形状を検査",
    "Check Body and clothing geometry at the current frame without changing verdicts":
        "現在のフレームで素体と衣装の形状を検査します。判定は変わりません",
    "Locate mesh issue": "該当箇所を見る",
    "Select affected faces on the source mesh or show a generated face":
        "元のメッシュで該当面を選びます。生成された面では視点を移動します",
    "Boundary loops": "開口部の境界ループ",
    "Branched boundaries": "境界の分岐",
    "Edges shared by more than two faces": "3 面以上が共有する辺",
    "Faces joined only at a point": "頂点だけでつながる面",
    "Inconsistent winding": "面の向きの不一致",
    "Coincident faces": "重複面",
    "Collapsed corners": "頂点が重なった面",
    "Zero area": "面積が 0 の面",
    "Non-planar quads": "平面でない四角形",
    "Possible self-intersection": "自己交差の可能性",
    "Select affected faces": "該当面を選択",
    "View first evaluated face": "評価後の先頭の該当面を見る",
    "Before Solidify": "厚み付け前",
    "After Solidify": "厚み付け後",
    "Affected faces: {count}": "該当する面は {count} 面です",
    "Inspected {count} meshes at frame {frame}. Verdicts stay unchanged.":
        "フレーム {frame} で {count} 個のメッシュを検査しました。判定は変わりません。",
    "No issues found in these checks.": "今回の検査で該当箇所はありませんでした。",
    "Intersection checks stopped at the pair limit. Results are incomplete.":
        "組み合わせの上限で交差の検査を中断しました。未検査の箇所があります。",
    "Return to Object Mode to inspect another location.": "別の箇所を見るにはオブジェクトモードに戻ります。",
    "Select the item again in the current result.": "現在の結果から項目を選び直してください。",
    "Make the object and all affected faces selectable first.":
        "オブジェクトと対象の面をすべて選択できるようにしてください。",
    "Open this tool in a 3D View.": "3D ビューでこの操作を実行してください。",
    OPEN_NOTE: "袖口など、意図した開口部も含みます。",
    HIT_NOTE: "形状を確認してください。交差しても突き抜けが見えるとは限りません。",
    SHAPE_NOTE: "元の形状を確認してください。遮蔽や陰影に影響する可能性があります。",
    QUAD_NOTE: "三角形への分け方で表面が変わる可能性があります。",
}


class UNDERWHERE_OT_health(InspectionJob, ui.SafeOperator, Operator):
    bl_idname = "underwhere.health"
    bl_label = "Check this pose"
    bl_description = "Check Body and clothing geometry at the current frame without changing verdicts"
    bl_options = {'UNDO'}

    def steps(self, context):
        self.available(context)
        if context.mode != 'OBJECT':
            raise adapter.InputError("OBJECT_MODE_REQUIRED")
        s = context.scene.underwhere
        report = workflow.fresh_report(context, s)
        state, fingerprint = adapter.snapshot(context, s)
        if fingerprint != report["fingerprint"]:
            raise adapter.InputError("STALE: inputs changed; Analyze again")
        self._revision = s.result_json
        return health.inspect(state, incremental=True)

    def complete(self, context, result):
        s = context.scene.underwhere
        report = workflow.read_report(s)
        if (context.scene != self._scene or s.result_json != self._revision
                or adapter.snapshot(context, s)[1] != report["fingerprint"]):
            raise adapter.InputError("STALE: inputs changed; Analyze again")
        workflow.save_report(s, dict(report, health_checks=result))


def _select(context, settings, report, target, issue):
    wanted = set(issue["faces"])
    if (not wanted or target not in context.selectable_objects or
            any(not 0 <= i < len(target.data.polygons) or target.data.polygons[i].hide for i in wanted)):
        raise adapter.InputError("Make the object and all affected faces selectable first.")
    if issue["role"] == 'BODY':
        objects = adapter.body_objects(settings)
        if (len({o.data for o in objects}) != len(objects)
                or any(o not in context.selectable_objects for o in objects)):
            raise adapter.InputError("Make the object and all affected faces selectable first.")
        offset = adapter.body_parts(report)[objects.index(target)]["face_offset"]
        ui.select_body_faces(context, settings, [offset + i for i in wanted])
        return
    for ob in context.selected_objects:
        ob.select_set(False)
    target.select_set(True)
    context.view_layer.objects.active = target
    context.tool_settings.mesh_select_mode = (False, False, True)
    bpy.ops.object.mode_set(mode='EDIT')
    mesh = bmesh.from_edit_mesh(target.data)
    for collection in (mesh.verts, mesh.edges, mesh.faces):
        for element in collection:
            element.select_set(False)
    for face in mesh.faces:
        if face.index in wanted:
            face.select_set(True)
    mesh.select_flush_mode()
    bmesh.update_edit_mesh(target.data, loop_triangles=False, destructive=False)


class UNDERWHERE_OT_locate_health(ui.SafeOperator, Operator):
    bl_idname = "underwhere.locate_health"
    bl_label = "Locate mesh issue"
    bl_description = "Select affected faces on the source mesh or show a generated face"
    bl_options = {'UNDO'}
    item: IntProperty(options={'HIDDEN', 'SKIP_SAVE'}, default=-1)
    revision: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def execute(self, context):
        try:
            self.available(context)
            if context.mode != 'OBJECT':
                raise adapter.InputError("OBJECT_MODE_REQUIRED")
            s = context.scene.underwhere
            report = workflow.fresh_report(context, s)
            items = report.get("health_checks", {}).get("items", [])
            if self.revision != s.result_json or not 0 <= self.item < len(items):
                raise adapter.InputError("Select the item again in the current result.")
            issue = items[self.item]
            if "focus" in issue:
                view = getattr(context.space_data, "region_3d", None)
                if not view:
                    raise adapter.InputError("Open this tool in a 3D View.")
                view.view_location = issue["focus"]
                view.view_distance = max(issue["span"] * 3, .01)
            else:
                candidates = (adapter.body_objects(s) if issue['role'] == 'BODY'
                              else [entry.object for entry in s.occluders])
                target = next((obj for obj in candidates if obj.name_full == issue["name"]), None)
                if target is None:
                    raise adapter.InputError("STALE: inputs changed; Analyze again")
                with selection.restore_on_error(context, candidates) as save_faces:
                    save_faces()
                    _select(context, s, report, target, issue)
            return {'FINISHED'}
        except Exception as exc:
            return self.fail(context, exc)


def _lines(layout, message):
    for line in ui.wrap(message):
        layout.label(text=line, translate=False)


def draw(layout, context, report):
    if context.mode != 'OBJECT':
        _lines(layout, t("Return to Object Mode to inspect another location."))
        return
    layout.operator("underwhere.health", icon='VIEWZOOM')
    checks = report.get("health_checks")
    if checks is None:
        return
    _lines(layout, t("Inspected {count} meshes at frame {frame}. Verdicts stay unchanged.",
                     count=checks["checked"], frame=f"{checks['frame'] + checks['subframe']:g}"))
    if not checks["complete"]:
        _lines(layout, t("Intersection checks stopped at the pair limit. Results are incomplete."))
    elif not checks["items"]:
        _lines(layout, t("No issues found in these checks."))
    for i, issue in enumerate(checks["items"]):
        box = layout.box().column(align=True)
        name = t("Body") if issue["role"] == 'BODY' else t("Clothing")
        _lines(box, f"{name} · {issue['name']}")
        if issue["surface"] != 'SOURCE':
            _lines(box, t("After Solidify") if "focus" in issue else t("Before Solidify"))
        kind = issue["kind"]
        title = t(LABELS[kind])
        if kind == 'OPEN':
            title += f" ({issue['loops']:,})"
        _lines(box, title)
        _lines(box, t("Affected faces: {count}", count=f"{len(issue['faces']):,}"))
        note = {'OPEN': OPEN_NOTE, 'SELF_HIT': HIT_NOTE, 'CLOTH_HIT': HIT_NOTE,
                'WARPED_QUAD': QUAD_NOTE}.get(kind, SHAPE_NOTE)
        _lines(box, t(note))
        label = t("View first evaluated face") if "focus" in issue else t("Select affected faces")
        op = box.operator("underwhere.locate_health", text=label, icon='VIEWZOOM', translate=False)
        op.item, op.revision = i, context.scene.underwhere.result_json


CLASSES = (UNDERWHERE_OT_health, UNDERWHERE_OT_locate_health)
