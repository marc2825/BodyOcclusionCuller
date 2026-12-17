"""Browse groups of source faces and apply choices through the regular editor."""
import bmesh
import bpy
from bpy.props import EnumProperty, IntProperty, StringProperty
from bpy.types import Operator
from mathutils import Vector

from . import blender_adapter as adapter, selection, ui, workflow
from .core.contracts import output_plan
from .i18n import CTX, t

AGAIN = "The region changed. Select it again."
SELECT_FIRST = "Select the indicated region first. Use the regular controls for a custom selection."
REVIEW_ONLY = "No unsure faces in the selection. Turn off Only change unsure faces to change others."
NOTE_HIT = "An intersection alone does not show visible poke-through."
NOTE_HIDE = "Hide can remove visible skin or leave marked faces in the output."
ONLY_UNMARKED = "Region Keep and Hide skip your earlier choices."

JA = {
    "Region": "領域",
    "Browse region": "領域を見る",
    "Inspect the recorded pose or select this region on the Body":
        "記録したポーズを見るか、素体上でこの領域を選びます",
    "Decide region": "領域の指定",
    "Check the selection and output change before applying this choice":
        "指定を適用する前に選択範囲と出力の変化を確認します",
    "Select unmarked": "未指定の面を選択",
    "Select marked": "指定済みの面を選択",
    "Show example": "代表箇所を見る",
    "Return to frame {frame}": "フレーム {frame} に戻る",
    "Region {index} of {total}": "領域 {index} / {total}",
    "No problem regions found.": "該当する問題領域はありません。",
    "Sorted by priority, then area.": "重要度順、次に面積順です。",
    "Unfulfilled Hide choices": "隠す指定で残る面",
    "Representative frame {frame}": "代表フレーム {frame}",
    "Other matching poses: {count}": "ほかの該当ポーズは {count} 件です",
    "Clothing {object} · Slot {slot}": "衣装 {object}・スロット {slot}",
    "Normalized area": "正規化した面積",
    "Area at the initial pose": "開始ポーズの面積",
    "Region faces: {count}": "領域内の面は {count} 面です",
    "Already marked: {count}": "指定済みは {count} 面です",
    "Changing {count} of {total} faces": "全 {total} 面のうち {count} 面を変更します",
    "Output faces hidden: {before} → {after}": "出力で隠れる面は {before} → {after} 面です",
    "Use the 3D View to look at this region.": "領域の表示には 3D ビューを使ってください。",
    SELECT_FIRST: "先に対象の領域を選んでください。独自の範囲には通常の操作を使います。",
    AGAIN: "領域が変わりました。選び直してください。",
    NOTE_HIT: "交差だけでは、突き抜けが見えるかは分かりません。",
    NOTE_HIDE: "見える肌が消える場合や、指定した面が出力に残る場合があります。",
    ONLY_UNMARKED: "領域の「残す」「隠す」は指定済みの面を除きます。",
}


def _current(settings, report):
    return min(settings.region_index, len(report["regions"])) - 1


def _checked(settings, index, revision):
    report = workflow.read_report(settings)
    if settings.result_json != revision or index < 0 or index != _current(settings, report):
        raise adapter.InputError(AGAIN)
    return report, report["regions"][index]


def _members(report, region, chosen):
    return [i for i in region["faces"] if (str(i) in report["overrides"]) == chosen]


def _back(context, settings, report):
    start = report["input"]
    scene = context.scene
    if (scene.frame_current, scene.frame_subframe) != (start["frame"], start["subframe"]):
        scene.frame_set(start["frame"], subframe=start["subframe"])
    current = workflow.fresh_report(context, settings)
    if workflow.RETURN_PREVIEWS.pop(workflow.scene_key(scene), None) == current["run_id"]:
        ui.draw_comparison(context, settings, current)


def _view(context, report, region):
    view = getattr(context.space_data, "region_3d", None)
    if not view:
        raise adapter.InputError("Use the 3D View to look at this region.")
    state = report['sampled_states'][region["state"]]
    scene = context.scene
    if (scene.frame_current, scene.frame_subframe) != (state["frame"], state["subframe"]):
        if ui.comparison_shown(scene):
            workflow.RETURN_PREVIEWS[workflow.scene_key(scene)] = report["run_id"]
            adapter.clear_preview(scene)
        scene.frame_set(state["frame"], subframe=state["subframe"])
    ray = region["witness"]
    if ray:
        view.view_location = Vector(ray["point"])
        view.view_rotation = Vector(ray["direction"]).to_track_quat('Z', 'Y')
        view.view_perspective = 'ORTHO'
    else:
        view.view_location = Vector(region["center"])
    view.view_distance = max(report["input"]["settings"]["r"] * 10, .1)


class UNDERWHERE_OT_region(ui.SafeOperator, Operator):
    bl_idname = "underwhere.region"
    bl_label = "Browse region"
    bl_description = "Inspect the recorded pose or select this region on the Body"
    bl_options = {'UNDO'}
    index: IntProperty(default=-1, options={'HIDDEN', 'SKIP_SAVE'})
    revision: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    action: EnumProperty(translation_context=CTX, items=[
        ('SELECT', "Select unmarked", ""), ('MARKED', "Select marked", ""),
        ('VIEW', "Show example", ""), ('BACK', "Return to frame {frame}", "")])

    def execute(self, context):
        try:
            self.available(context)
            s = context.scene.underwhere
            report, region = _checked(s, self.index, self.revision)
            if self.action == 'BACK':
                if context.mode != 'OBJECT':
                    raise adapter.InputError("OBJECT_MODE_REQUIRED")
                _back(context, s, report)
                return {'FINISHED'}
            if self.action == 'VIEW':
                if context.mode != 'OBJECT':
                    raise adapter.InputError("OBJECT_MODE_REQUIRED")
                workflow.fresh_report(context, s)
                _view(context, report, region)
            else:
                with selection.restore_on_error(context, adapter.body_objects(s)) as save_faces:
                    workflow.fresh_report(context, s)
                    indices = _members(report, region, self.action == 'MARKED')
                    selection.validate_faces(context, ui.body_layout(s), indices)
                    save_faces()
                    ui.select_body_faces(context, s, indices)
            s.face_index = region["representative"]
            return {'FINISHED'}
        except Exception as exc:
            return self.fail(context, exc)


def _targets(context, settings, report, region, action):
    """Refuse accidental partial changes and selection edits during a dialog."""
    if not ui.editing_body(context, settings):
        raise adapter.InputError(SELECT_FIRST)
    expected = _members(report, region, action == 'RESET')
    active = set(context.objects_in_mode)
    layout = ui.body_layout(settings)
    if not expected or active != {obj for obj, _ in layout}:
        raise adapter.InputError(SELECT_FIRST)
    selected = {offset + f.index for obj, offset in layout
                for f in bmesh.from_edit_mesh(obj.data).faces if f.select}
    if selected != set(expected):
        raise adapter.InputError(SELECT_FIRST)
    if settings.override_review_only and action != 'RESET':
        expected = ui.review_faces_only(report, expected)
        if not expected:
            raise adapter.InputError(REVIEW_ONLY)
    return expected


def _preview(report, targets, action):
    choices = report["overrides"].copy()
    for i in targets:
        if action == 'RESET':
            choices.pop(str(i), None)
        else:
            choices[str(i)] = action
    return output_plan(dict(report, overrides=choices))


class UNDERWHERE_OT_region_choice(ui.SafeOperator, Operator):
    bl_idname = "underwhere.region_choice"
    bl_label = "Decide region"
    bl_description = "Check the selection and output change before applying this choice"
    bl_options = {'UNDO'}
    index: IntProperty(default=-1, options={'HIDDEN', 'SKIP_SAVE'})
    revision: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    action: EnumProperty(translation_context=CTX, items=[
        ('KEEP', "Keep", ""), ('HIDE', "Hide", ""), ('RESET', "Clear choice", "")])

    def _checked_targets(self, context):
        self.available(context)
        s = context.scene.underwhere
        report, region = _checked(s, self.index, self.revision)
        return report, region, _targets(context, s, report, region, self.action)

    def invoke(self, context, event):
        try:
            report, region, targets = self._checked_targets(context)
            workflow.choice_report(context, context.scene.underwhere)
            self._confirmed = (self.action, targets)
            after = _preview(report, targets, self.action)
            self._summary = [
                t("Changing {count} of {total} faces", count=f"{len(targets):,}",
                  total=f"{len(region['faces']):,}"),
                t("Already marked: {count}", count=f"{region['chosen']:,}"),
                t("Output faces hidden: {before} → {after}",
                  before=f"{report['output_plan']['hidden_polygon_count']:,}",
                  after=f"{after['hidden_polygon_count']:,}"),
            ]
            if self.action == 'HIDE':
                self._summary.append(t(NOTE_HIDE))
            return context.window_manager.invoke_props_dialog(self, width=440,
                title=t(ui.ACTION_CAPTIONS[self.action]))
        except Exception as exc:
            return self.fail(context, exc)

    def draw(self, context):
        for text in self._summary:
            _lines(self.layout, text)

    def execute(self, context):
        try:
            _, _, targets = self._checked_targets(context)
            if hasattr(self, "_confirmed") and self._confirmed != (self.action, targets):
                raise adapter.InputError(AGAIN)
            # The regular editor checks freshness, evaluates a temporary copy,
            # commits the new revision, redraws the comparison and issues warnings.
            s = context.scene.underwhere
            return bpy.ops.underwhere.override('EXEC_DEFAULT', selected=True, action=self.action,
                                              review_only=s.override_review_only)
        except Exception as exc:
            status = context.scene.underwhere.status
            if status.startswith("STALE"):
                exc = adapter.InputError(status)
            return self.fail(context, exc)


def _lines(layout, text):
    for line in ui.wrap(text):
        layout.label(text=line, translate=False)


def draw(layout, context, report):
    s = context.scene.underwhere
    items = report.get("regions", [])
    if not items:
        _lines(layout, t("No problem regions found."))
        return
    index = _current(s, report)
    item = items[index]

    def button(row, label, action, choice=False):
        op = row.operator("underwhere.region_choice" if choice else "underwhere.region",
                          text=label, translate=False)
        op.index, op.revision, op.action = index, s.result_json, action

    start = report["input"]
    if (context.scene.frame_current, context.scene.frame_subframe) != (start["frame"], start["subframe"]):
        button(layout, t("Return to frame {frame}", frame=f"{start['frame']+start['subframe']:g}"), 'BACK')
        return
    layout = ui.stale_guard(layout, s)
    layout.prop(s, "region_index", text=t("Region"), translate=False)
    _lines(layout, t("Region {index} of {total}", index=index + 1, total=f"{len(items):,}"))
    _lines(layout, t("Sorted by priority, then area."))
    box = layout.box().column(align=True)
    _lines(box, item["part"])
    if item["unrealized"]:
        _lines(box, t("Unfulfilled Hide choices"))
    _lines(box, ui.reason_label(item["finding"] or item["verdict"]))
    for reason in item["reasons"]:
        if reason not in ui.INFORMATIONAL_REASONS:
            _lines(box, ui.reason_label(reason))
    if "SURFACE_INTERSECTION" in item["reasons"]:
        _lines(box, t(NOTE_HIT))
    for name, slot in item["sources"]:
        _lines(box, t("Clothing {object} · Slot {slot}", object=name, slot=slot+1))
    _lines(box, t("Region faces: {count}", count=f"{len(item['faces']):,}"))
    normalized = report["input"]["settings"].get("scale_normalization", 1) != 1
    area = t("Normalized area") if normalized else t("Area at the initial pose")
    _lines(box, f"{area} {item['area_cm2']:.4g} cm²")
    _lines(box, ui.face_caption(report, item["representative"]))
    state = report["sampled_states"][item["state"]]
    _lines(box, t("Representative frame {frame}", frame=f"{state['frame']+state['subframe']:g}"))
    if len(item["states"]) > 1:
        _lines(box, t("Other matching poses: {count}", count=len(item["states"]) - 1))
    if context.mode == 'OBJECT':
        button(box, t("View ray") if item["witness"] else t("Show example"), 'VIEW')
    _lines(layout, t("Already marked: {count}", count=f"{item['chosen']:,}"))
    if item["chosen"] < len(item["faces"]):
        _lines(layout, t(ONLY_UNMARKED))
        button(layout, t("Select unmarked"), 'SELECT')
        if ui.editing_body(context, s):
            layout.prop(s, "override_review_only")
            row = layout.row(align=True)
            button(row, t("Keep"), 'KEEP', True)
            button(row, t("Hide"), 'HIDE', True)
    if item["chosen"]:
        button(layout, t("Select marked"), 'MARKED')
        if ui.editing_body(context, s):
            button(layout, t("Clear choice"), 'RESET', True)


CLASSES = (UNDERWHERE_OT_region, UNDERWHERE_OT_region_choice)
