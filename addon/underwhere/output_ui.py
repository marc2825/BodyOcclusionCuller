"""Choose how the current Generate plan becomes a copy."""
from bpy.props import EnumProperty
from bpy.types import Operator

from . import blender_adapter as adapter, ui, workflow
from .i18n import CTX, t

DIRECT = "Direct removal cuts every requested face. Recheck for visible holes."
VERTEX = "Shared vertices can keep marked faces in both Mask and conservative copies."
JA = {
    "Choose output method": "出力方式を選択",
    "Evaluate on a disposable copy before updating the preview": "一時コピーで検証してからプレビューを更新します",
    "By vertex": "頂点単位",
    "By face": "面単位",
    "Removal by method": "方式ごとの削減量",
    "Direct removal requires a copy with faces removed.": "面単位では面を削除したコピーを作ってください。",
    "Face removal requires a new plan": "面単位は新しい出力の作成時に使用できます",
    "{method} · {faces} faces · {triangles} triangles": "{method}・{faces} 面・{triangles} 三角形",
    DIRECT: "指定した全ての面を削除します。穴が見えないか再検査してください。",
    VERTEX: "頂点を共有する面はマスク・削除のどちらでも残る場合があります。",
}


class UNDERWHERE_OT_method(ui.SafeOperator, Operator):
    bl_idname = "underwhere.output_method"
    bl_label = "Choose output method"
    bl_description = "Evaluate on a disposable copy before updating the preview"
    bl_options = {'UNDO'}
    method: EnumProperty(translation_context=CTX, items=[
        ('VERTEX', "By vertex", VERTEX), ('FACE', "By face", DIRECT)], options={'SKIP_SAVE'})

    def execute(self, context):
        try:
            self.available(context)
            if context.mode != 'OBJECT':
                raise adapter.InputError("OBJECT_MODE_REQUIRED")
            s = context.scene.underwhere
            report = workflow.fresh_report(context, s)
            if report["input"]["mode"] != "GENERATE":
                raise adapter.InputError("Face removal requires a new plan")
            updated = dict(report, output_mode=self.method)
            updated["output_verification"] = adapter.measure_plan(context, s, updated)
            workflow.save_report(s, updated)
            if ui.comparison_shown(context.scene) and s.preview_mode != 'OFF':
                try:
                    ui.draw_comparison(context, s, workflow.read_report(s))
                except Exception as exc:
                    adapter.clear_preview(context.scene)
                    self.report({'WARNING'}, ui.describe_message(str(exc)))
            return {'FINISHED'}
        except Exception as exc:
            return self.fail(context, exc)


def direct(report):
    return report.get("output_mode") == "FACE"


def draw(layout, context, report):
    if "removal_counts" not in report:
        return
    box = layout.box()
    box.label(text=t("Removal by method"), translate=False)
    for key, label in (("VERTEX", "By vertex"), ("FACE", "By face")):
        faces, tris = report["removal_counts"][key]
        text = t("{method} · {faces} faces · {triangles} triangles",
                 method=t(label), faces=f"{faces:,}", triangles=f"{tris:,}")
        row = box.row()
        row.enabled = context.mode == 'OBJECT'
        row.operator("underwhere.output_method", text=text, translate=False,
                     depress=key == report.get("output_mode", "VERTEX")).method = key
    if direct(report):
        ui.draw_warning(box, t(DIRECT))
    else:
        for line in ui.wrap(t(VERTEX)):
            box.label(text=line, translate=False)


CLASSES = (UNDERWHERE_OT_method,)
