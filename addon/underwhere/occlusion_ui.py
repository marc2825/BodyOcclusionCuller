"""Explicit geometry experiment, isolated from output choices."""
from bpy.props import EnumProperty, StringProperty
from bpy.types import Operator

from . import blender_adapter as adapter, occlusion, regions_ui, selection, ui, workflow
from .i18n import CTX, t

REASONS = {
    "SCOPE": "Preview needs one pose, one Body, no keys or choices, and a new plan.",
    "MATERIAL": "Preview needs verified opaque, two-sided materials.",
    "GEOMETRY": "Check for open Body surfaces, intersections and winding first.",
    "LIMIT": "Budget reached. No preview.",
    "NONE": "No additional supported faces.",
    "DEPENDENCY": "A supporting face would disappear. No preview.",
    "REFUTED": "Independent rays found a loss. The proposal was rejected.",
}
JA = {
    "Inspect Body crossings": "身体を横切る光線を調べる",
    "Select experimental faces": "実験の面を選択",
    "Select crossings": "横断した光線の元の面を選択",
    "Select preview": "試行面を選択",
    "Select lost trial faces": "試行で消失した面を選択",
    "Preview only. This does not change verdicts or output.": "試行表示専用です。判定も出力も変わりません。",
    "Recorded exposure rays crossing the Body in this pose {count}": "現姿勢で身体を横切った記録済み露出光線は {count} 本です",
    "Additional rays {rays}, trial faces {count}": "追加光線 {rays} 本、試行 {count} 面",
    "{method} · extra {count}, lost {lost}, revealed {behind}, rays {rays}":
        "{method}・追加 {count} 面・消失 {lost} 面・新規露出 {behind} 面・{rays} 本",
    "Finite tests can miss visible skin. No automatic removal.": "有限本の試験では肌の露出を見逃し得ます。自動削除は行いません。",
    REASONS["SCOPE"]: "試行は単一姿勢・素体1つの新規出力に限ります。キー・手動指定などは対象外です。",
    REASONS["MATERIAL"]: "試行には不透明と確認できる両面素材が必要です。",
    REASONS["GEOMETRY"]: "素体の開口や交差、面の向きを確認してください。",
    REASONS["LIMIT"]: "検査上限に達したため試行表示を見送ります。",
    REASONS["NONE"]: "追加の試行対象はありません。",
    REASONS["DEPENDENCY"]: "支える面が消えるため試行表示を見送ります。",
    REASONS["REFUTED"]: "独立の光線で消失を検出したため候補を棄却しました。",
}


class UNDERWHERE_OT_crossings(ui.SafeOperator, Operator):
    bl_idname = "underwhere.crossings"
    bl_label = "Inspect Body crossings"
    bl_options = {'UNDO'}

    def execute(self, context):
        try:
            self.available(context)
            if context.mode != 'OBJECT':
                raise adapter.InputError("OBJECT_MODE_REQUIRED")
            settings = context.scene.underwhere
            report = workflow.fresh_report(context, settings)
            state, fingerprint = adapter.snapshot(context, settings)
            if fingerprint != report["fingerprint"]:
                raise adapter.InputError("STALE: inputs changed; Analyze again")
            result = occlusion.inspect(state, report)
            result["key"] = workflow.inspection_key(report)
            workflow.save_report(settings, dict(report, experiment=result))
            return {'FINISHED'}
        except Exception as exc:
            return self.fail(context, exc)


class UNDERWHERE_OT_experiment_selection(ui.SafeOperator, Operator):
    bl_idname = "underwhere.experiment_selection"
    bl_label = "Select experimental faces"
    bl_options = {'UNDO'}
    revision: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    kind: EnumProperty(translation_context=CTX, options={'SKIP_SAVE'}, items=[
        ('crossed', "Select crossings", ""), ('preview', "Select preview", ""),
        ('lost', "Select lost trial faces", "")])

    def execute(self, context):
        try:
            self.available(context)
            s = context.scene.underwhere
            with selection.restore_on_error(context, adapter.body_objects(s)) as save:
                report = workflow.fresh_report(context, s)
                if self.revision != s.result_json or "experiment" not in report:
                    raise adapter.InputError("Check changed. Choose the example again.")
                result = report["experiment"]
                faces = (_lost(result) if self.kind == "lost" else result[self.kind])
                selection.validate_faces(context, ui.body_layout(s), faces)
                save()
                ui.select_body_faces(context, s, faces)
                s.face_index = faces[0]
            return {'FINISHED'}
        except Exception as exc:
            return self.fail(context, exc)


def _lost(result):
    return sorted({i for row in result["trials"].values() for i in row["lost"]})


def draw(layout, context, report):
    line = regions_ui._lines
    line(layout, t("Preview only. This does not change verdicts or output."))
    if context.mode == 'OBJECT':
        layout.operator("underwhere.crossings")
    result = report.get("experiment")
    if not result:
        return

    def select(label, kind):
        op = layout.operator("underwhere.experiment_selection", text=t(label), translate=False)
        op.kind = kind
        op.revision = context.scene.underwhere.result_json

    line(layout, t("Recorded exposure rays crossing the Body in this pose {count}", count=len(result["crossed"])))
    if result["crossed"]:
        select("Select crossings", "crossed")
    line(layout, t("Additional rays {rays}, trial faces {count}", rays=result["rays"], count=len(result["dependencies"])))
    for method, row in result["trials"].items():
        line(layout, t("{method} · extra {count}, lost {lost}, revealed {behind}, rays {rays}",
                       method=t("By vertex" if method == 'VERTEX' else "By face"),
                       count=len(row["extra"]), lost=len(row["lost"]), behind=len(row["behind"]), rays=row["rays"]))
    if result["reason"]:
        line(layout, t(REASONS[result["reason"]]))
    if _lost(result):
        select("Select lost trial faces", "lost")
    if result["preview"]:
        line(layout, t("Finite tests can miss visible skin. No automatic removal."))
        select("Select preview", "preview")


CLASSES = (UNDERWHERE_OT_crossings, UNDERWHERE_OT_experiment_selection)
