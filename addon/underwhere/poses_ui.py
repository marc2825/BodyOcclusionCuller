"""Optional fixed-pose checks in Review. All operators leave the source rig alone."""

import bpy
from bpy.props import BoolProperty, EnumProperty, StringProperty
from bpy.types import Operator, PropertyGroup

from .inspection_job import InspectionJob
from . import poses, workflow, blender_adapter as adapter
from .i18n import CTX, t


JA = {
    "Fixed pose checks": "固定ポーズの検査",
    "Spine": "背骨",
    "Left upper arm": "左上腕", "Right upper arm": "右上腕",
    "Left forearm": "左前腕", "Right forearm": "右前腕",
    "Left thigh": "左もも", "Right thigh": "右もも",
    "Left shin": "左すね", "Right shin": "右すね",
    "Arms up": "腕上げ", "Reach forward": "腕を前に伸ばす", "Bend elbows and knees": "肘・膝を曲げる",
    "Squat": "しゃがむ", "Seated": "座る", "Raise left leg": "左脚を上げる", "Raise right leg": "右脚を上げる",
    "Turn left": "体を左にひねる", "Turn right": "体を右にひねる", "Reach, step and turn": "腕・脚・ひねりの組み合わせ",
    poses.MODE: "編集を終え、オブジェクトモードでポーズを調べてください。",
    poses.GENERATE: "固定ポーズは「隠せる面を探す」で使えます。マスクの検査にはフレームを指定してください。",
    poses.NO_HIDES: "出力で隠れる面がないため、ポーズの検査は不要です。",
    poses.RIG: "素体と全衣装に、同じリグを使う有効なアーマチュアモディファイアが各1個必要です。",
    poses.DYNAMIC: "制約、ドライバー、物理、メッシュデータのアニメーションがある場合はフレーム指定を使ってください。",
    poses.TRANSFORM: "ローカルで反転がなく、スケールが均一で、親子関係が単純なリグが必要です。",
    poses.DEFORM: "ポーズ位置で、通常の変形ボーンと頂点グループを使用してください。",
    poses.MAPPING: "空欄や重複を確認し、部位ごとに別々のボーンを指定してください。",
    poses.HIERARCHY: "背骨・腕・脚の親子関係と向きを確認してください。レストはTポーズかAポーズにします。",
    poses.CHANGED: "ポーズの設定か入力が変わりました。もう一度ポーズを調べてください。",
    poses.UNSUPPORTED: "このリグで指定の向きを再現できません。フレーム指定を使ってください。",
    poses.EMPTY: "該当する面がありません。ポーズの結果を確認してください。",
    poses.SELECT: "素体の一部が同じメッシュを共有しているか、選択できません。",
    "Bone map": "ボーンの対応",
    "Fill missing names": "空欄を自動入力",
    "Fill empty slots only when a bone name matches unambiguously": "候補が一つに決まる名前だけを空欄に入れます",
    "Check all nine bone names before testing.": "検査前に9個のボーンの対応を確認してください。",
    "Pose set": "ポーズの強さ", "Moderate": "標準", "Stress": "強め",
    "Test pose": "検査ポーズ", "All ten poses": "10ポーズすべて",
    "Test fixed poses": "固定ポーズを調べる",
    "Test the current output on temporary copies. Press Esc or Cancel to stop":
        "一時コピーで現在の出力を調べます。Esc または中止で止めます",
    "Testing poses leaves the verdicts and output unchanged.": "検査後も元の判定と出力は変わりません。",
    "Starts from rest on copies. No physics or in-between motion.": "コピーをレストから動かします。物理や途中の動きは調べません。",
    "No issues found in these pose samples.": "今回のポーズ標本で問題は検出されませんでした。",
    "Check {count} of {total} poses under Fixed pose checks.":
        "「固定ポーズの検査」で、確認が必要な {count} ポーズ（全 {total} ポーズ）を見てください。",
    "Inspect pose result": "ポーズの結果を見る",
    "Check the posed Body beside the original or select the affected faces on the original Body":
        "ポーズを付けた素体を横に表示するか、該当する面を元の素体で選びます",
    "Show pose": "ポーズを表示", "Select visible": "見える面を選ぶ", "Select unsure": "要確認を選ぶ",
    "Output faces tested per pose: {count}": "各ポーズで調べた非表示面 {count} 面",
    "Visible {seen} / Unsure {unsure}": "見える {seen} 面 ／ 要確認 {unsure} 面",
    "Pose preview: {pose} ({level})": "ポーズ表示中　{pose}（{level}）",
    "Blue may show through. Yellow is unsure. Green was covered in these samples. Grey was skipped.":
        "青は見える可能性、黄は要確認、緑は今回の標本で隠れた面、灰色は検査対象外です。",
    "Restore comparison": "通常の比較に戻す",
    "Only the Body is previewed.": "ポーズの表示は素体のみです。",
    "Check the bone map and run the pose tests again.": "ボーンの対応を確認し、ポーズを調べ直してください。",
    "Additional samples only. Verify the actual motion before export.": "追加の標本です。書き出す前に実際の動きも確認してください。",
}


class PoseSettings(PropertyGroup):
    show_map: BoolProperty(name="Bone map", translation_context=CTX, default=False)
    level: EnumProperty(name="Pose set", translation_context=CTX, items=[
        ('NORMAL', "Moderate", ""), ('STRESS', "Stress", "")])
    preset: EnumProperty(name="Test pose", translation_context=CTX, items=[
        ('ALL', "All ten poses", ""), *((name, label, "") for name, label in poses.PRESETS.items())])
    for role, label in poses.ROLES.items():
        __annotations__[role] = StringProperty(name=label, translation_context=CTX)


class _PoseOperator:
    bl_translation_context = CTX
    bl_options = {'REGISTER', 'UNDO'}

    def fail(self, context, exc):
        from .ui import describe_message
        context.scene.underwhere.status = str(exc)
        self.report({'ERROR'}, describe_message(str(exc)))
        return {'CANCELLED'}


class UNDERWHERE_OT_map_pose(_PoseOperator, Operator):
    bl_idname = "underwhere.map_pose"
    bl_label = "Fill missing names"
    bl_description = "Fill empty slots only when a bone name matches unambiguously"

    def execute(self, context):
        try:
            s = context.scene.underwhere
            rig = poses.armature(s)
            if workflow.scene_key(context.scene) in workflow.BUSY:
                raise adapter.InputError("Wait for the analysis to finish, or cancel it.")
            if not rig:
                raise adapter.InputError(poses.RIG)
            for role, name in poses.suggest(rig.data.bones).items():
                if not getattr(s.poses, role):
                    setattr(s.poses, role, name)
            s.poses.show_map = True
            self.report({'INFO'}, t("Check all nine bone names before testing."))
            return {'FINISHED'}
        except Exception as exc:
            return self.fail(context, exc)


class UNDERWHERE_OT_test_poses(InspectionJob, _PoseOperator, Operator):
    bl_idname = "underwhere.test_poses"
    bl_label = "Test fixed poses"
    bl_description = "Test the current output on temporary copies. Press Esc or Cancel to stop"

    def steps(self, context):
        self._report, stamp = poses.prepare(context)
        s = context.scene.underwhere
        started = poses.request_key(s, self._report), s.result_json
        return poses.inspect_steps(context, self._report, stamp, started)

    def complete(self, context, result):
        previous = adapter.current_preview(context.scene)
        if previous and previous.get("underwhere_pose"):
            adapter.clear_preview(context.scene)
        workflow.save_report(context.scene.underwhere, dict(self._report, fixed_pose_checks=result))
        rows = result["rows"]
        flagged = sum(bool(row["visible"] or row["unsure"]) for row in rows)
        if flagged:
            self.report({'WARNING'}, t("Check {count} of {total} poses under Fixed pose checks.",
                                       count=flagged, total=len(rows)))
        else:
            self.report({'INFO'}, t("No issues found in these pose samples."))


class UNDERWHERE_OT_pose_result(_PoseOperator, Operator):
    bl_idname = "underwhere.pose_result"
    bl_label = "Inspect pose result"
    bl_description = "Check the posed Body beside the original or select the affected faces on the original Body"
    pose: StringProperty(options={'HIDDEN'})
    action: EnumProperty(translation_context=CTX, items=[
        ('SHOW', "Show pose", ""), ('VISIBLE', "Select visible", ""), ('UNSURE', "Select unsure", "")])

    def execute(self, context):
        from .ui import select_body_faces, body_layout
        from . import selection
        try:
            report, row, state = poses.replay(context, self.pose)
            if self.action == 'SHOW':
                poses.preview(context, report, row, state)
            else:
                ids = row[self.action.lower()]
                if not ids:
                    raise adapter.InputError(poses.EMPTY)
                bodies = adapter.body_objects(context.scene.underwhere)
                if len({obj.data for obj in bodies}) != len(bodies) or any(obj.hide_select for obj in bodies):
                    raise adapter.InputError(poses.SELECT)
                with selection.restore_on_error(context, bodies) as save:
                    selection.validate_faces(context, body_layout(context.scene.underwhere), ids)
                    save()
                    select_body_faces(context, context.scene.underwhere, ids)
            return {'FINISHED'}
        except Exception as exc:
            return self.fail(context, exc)


CLASSES = (PoseSettings, UNDERWHERE_OT_map_pose, UNDERWHERE_OT_test_poses, UNDERWHERE_OT_pose_result)


def draw(layout, context, report):
    from .ui import wrap

    def note(message):
        for line in wrap(t(message)):
            layout.label(text=line, translate=False)

    s = context.scene.underwhere
    settings = s.poses
    if s.mode != 'GENERATE':
        note(poses.GENERATE)
        return
    if not report["output_plan"]["hidden_faces"]:
        note(poses.NO_HIDES)
        return
    rig = poses.armature(s)
    if not rig:
        note(poses.RIG)
        return
    if context.mode != 'OBJECT':
        note(poses.MODE)
        return
    note("Testing poses leaves the verdicts and output unchanged.")
    note("Starts from rest on copies. No physics or in-between motion.")
    row = layout.row(align=True)
    row.prop(settings, "show_map", toggle=True)
    row.operator("underwhere.map_pose")
    if settings.show_map:
        for role, label in poses.ROLES.items():
            layout.prop_search(settings, role, rig.data, "bones", text=t(label), translate=False)
    layout.prop(settings, "level")
    layout.prop(settings, "preset")
    ready = all(getattr(settings, role) for role in poses.ROLES)
    if not ready:
        note("Check all nine bone names before testing.")
    row = layout.row()
    row.enabled = ready
    row.operator("underwhere.test_poses", icon='ARMATURE_DATA')

    preview = adapter.current_preview(context.scene)
    if preview and preview.get("underwhere_pose") in poses.PRESETS:
        label = t(poses.PRESETS[preview["underwhere_pose"]])
        level = t("Stress") if preview.get("underwhere_pose_level") == 'STRESS' else t("Moderate")
        for line in wrap(t("Pose preview: {pose} ({level})", pose=label, level=level)):
            layout.label(text=line, icon='INFO', translate=False)
        note("Only the Body is previewed.")
        note("Blue may show through. Yellow is unsure. Green was covered in these samples. Grey was skipped.")
        layout.operator("underwhere.preview", text=t("Restore comparison"), translate=False)

    result = report.get("fixed_pose_checks")
    if not result:
        return
    if (s.status.startswith(("STALE", "CHECK")) or workflow.scene_key(context.scene) in workflow.DIRTY
            or result["key"] != poses.request_key(s, report)):
        note("Check the bone map and run the pose tests again.")
        return
    for line in wrap(t("Output faces tested per pose: {count}",
                       count=f"{len(report['output_plan']['hidden_faces']):,}")):
        layout.label(text=line, translate=False)
    note("Additional samples only. Verify the actual motion before export.")
    for item in result["rows"]:
        box = layout.box()
        box.label(text=t(poses.PRESETS[item["pose"]]), translate=False)
        counts = t("Visible {seen} / Unsure {unsure}", seen=f"{len(item['visible']):,}",
                   unsure=f"{len(item['unsure']):,}")
        for line in wrap(counts):
            box.label(text=line, icon='ERROR' if item['visible'] or item['unsure'] else 'INFO', translate=False)
        op = box.operator("underwhere.pose_result", text=t("Show pose"), translate=False)
        op.pose = item["pose"]
        for action, caption in (("VISIBLE", "Select visible"), ("UNSURE", "Select unsure")):
            if item[action.lower()]:
                op = box.operator("underwhere.pose_result", text=t(caption), translate=False)
                op.action, op.pose = action, item["pose"]
