"""Optional review of the last outside-in comparison."""
from bpy.props import BoolProperty, EnumProperty, StringProperty
from bpy.types import Operator

from . import blender_adapter as adapter, recheck, regions_ui, selection, ui, workflow
from .i18n import CTX, t

JA = {
    recheck.CHANGED: "コピーの形状や位置が一致しません。もう一度コピーを作ってください。",
    "Recheck plan": "出力予定を再検査",
    "Recheck latest copy": "最新のコピーを再検査",
    "Compare first hits from outside the clothed Body": "衣装を着た素体を外側から見て、最初に当たる面を比較します",
    "Inspect change": "変化を確認",
    "Select lost faces": "消失面を選択",
    "Select newly visible faces": "新たに見えた面を選択",
    "Last check of the copy": "コピーの前回検査",
    "Last check of the plan": "出力予定の前回検査",
    "Compare with the entire unmasked Body in all sampled frames.": "検査した全フレームで、マスクなしの素体全体と比較します。",
    "Rays {rays}, changed {changed}, frames {frames}": "光線 {rays} 本、変化 {changed} 本、{frames} フレーム",
    "Removed triangles sampled {seen} / {total}": "調べた削除三角形は延べ {seen} / {total} 個です",
    "Lost {lost} faces, including {manual} manual hides": "消失 {lost} 面、うち手動の隠す指定 {manual} 面",
    "Newly visible Body faces {count}": "新たに見えた素体は {count} 面です",
    "Budget reached. Coverage is partial.": "検査上限に達しました。一部のみの検査です。",
    "Unverified clothing materials were ignored.": "不透明と確認できない衣装を除いて調べました。",
    "Finite rays, two-sided geometry only. Repeat after editing a copy.": "有限本の光線で両面の形状だけを調べます。コピー編集後は再検査してください。",
    "Manual Hide": "手動の隠す指定",
    "Example {index} of {total} at frame {frame}": "例 {index} / {total}、フレーム {frame}",
    "Reveals {face}": "新たに見える面は {face} です",
    "Check changed. Choose the example again.": "検査が更新されました。例を選び直してください。",
}


class UNDERWHERE_OT_recheck(ui.SafeOperator, Operator):
    bl_idname = "underwhere.recheck"
    bl_label = "Recheck plan"
    bl_description = "Compare first hits from outside the clothed Body"
    bl_options = {'UNDO'}
    actual: BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'})

    def execute(self, context):
        try:
            self.available(context)
            s = context.scene.underwhere
            result = recheck.check(context, s, actual=self.actual)
            s.example_index = 1
            self.report({'WARNING' if result["lost"] else 'INFO'},
                        t("Lost {lost} faces, including {manual} manual hides",
                          lost=len(result["lost"]), manual=result["manual"]))
            return {'FINISHED'}
        except Exception as exc:
            return self.fail(context, exc)


class UNDERWHERE_OT_change(ui.SafeOperator, Operator):
    bl_idname = "underwhere.inspect_change"
    bl_label = "Inspect change"
    bl_options = {'UNDO'}
    revision: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    action: EnumProperty(translation_context=CTX, items=[
        ('lost', "Select lost faces", ""), ('behind', "Select newly visible faces", ""),
        ('VIEW', "View ray", ""), ('BACK', "Return to frame {frame}", "")])

    def execute(self, context):
        try:
            self.available(context)
            s = context.scene.underwhere
            r = workflow.read_report(s)
            if self.revision != s.result_json or "recheck" not in r:
                raise adapter.InputError("Check changed. Choose the example again.")
            check = r["recheck"]
            if self.action in {'VIEW', 'BACK'}:
                if context.mode != 'OBJECT':
                    raise adapter.InputError("OBJECT_MODE_REQUIRED")
                if self.action == 'BACK':
                    start = r["input"]
                    context.scene.frame_set(start["frame"], subframe=start["subframe"])
                    workflow.fresh_report(context, s)
                else:
                    workflow.fresh_report(context, s)
                    event = _event(s, check)
                    regions_ui._view(context, r, dict(state=event["state"], witness=event))
                    s.face_index = event["face"]
            else:
                with selection.restore_on_error(context, adapter.body_objects(s)) as save:
                    workflow.fresh_report(context, s)
                    ids = check[self.action]
                    selection.validate_faces(context, ui.body_layout(s), ids)
                    save()
                    ui.select_body_faces(context, s, ids)
            return {'FINISHED'}
        except Exception as exc:
            return self.fail(context, exc)


def _event(s, result):
    return result["examples"][min(s.example_index, len(result["examples"])) - 1]


def buttons(layout, report):
    layout.operator("underwhere.recheck").actual = False
    if report["outputs"]:
        layout.operator("underwhere.recheck", text=t("Recheck latest copy"), translate=False).actual = True


def draw(layout, context, report):
    s = context.scene.underwhere
    result = report.get("recheck")
    start = report["input"]

    def inspect(label, action):
        op = layout.operator("underwhere.inspect_change", text=label, translate=False)
        op.action, op.revision = action, s.result_json

    if result and (context.scene.frame_current, context.scene.frame_subframe) != (start["frame"], start["subframe"]):
        inspect(t("Return to frame {frame}", frame=f"{start['frame']+start['subframe']:g}"), 'BACK')
        return
    layout = ui.stale_guard(layout, s)
    line = regions_ui._lines
    line(layout, t("Compare with the entire unmasked Body in all sampled frames."))
    line(layout, t("Finite rays, two-sided geometry only. Repeat after editing a copy."))
    if context.mode == 'OBJECT':
        buttons(layout, report)
    if not result:
        return
    line(layout, t("Last check of the copy" if result["actual"] else "Last check of the plan"))
    frames = result["frames"]

    def count(field):
        return f"{sum(row[field] for row in frames):,}"

    line(layout, t("Rays {rays}, changed {changed}, frames {frames}",
                   rays=count("rays"), changed=count("changed"), frames=len(frames)))
    line(layout, t("Removed triangles sampled {seen} / {total}", seen=count("sampled"), total=count("triangles")))
    if any(row["limited"] for row in frames):
        ui.draw_warning(layout, t("Budget reached. Coverage is partial."))
    if any(row["ignored"] for row in frames):
        ui.draw_warning(layout, t("Unverified clothing materials were ignored."))
    line(layout, t("Lost {lost} faces, including {manual} manual hides",
                   lost=len(result["lost"]), manual=result["manual"]))
    line(layout, t("Newly visible Body faces {count}", count=len(result["behind"])))
    if result["lost"]:
        inspect(t("Select lost faces"), 'lost')
        if result["behind"]:
            inspect(t("Select newly visible faces"), 'behind')
        layout.prop(s, "example_index")
        item = _event(s, result)
        state = report["sampled_states"][item["state"]]
        n = len(result["examples"])
        line(layout, t("Example {index} of {total} at frame {frame}", index=min(n, s.example_index),
                       total=n, frame=f"{state['frame']+state['subframe']:g}"))
        line(layout, ui.face_caption(report, item["face"]))
        if item["manual"]:
            line(layout, t("Manual Hide"))
        if item["new"] >= 0:
            line(layout, t("Reveals {face}", face=ui.face_caption(report, item["new"])))
        if context.mode == 'OBJECT':
            inspect(t("View ray"), 'VIEW')


CLASSES = (UNDERWHERE_OT_recheck, UNDERWHERE_OT_change)
