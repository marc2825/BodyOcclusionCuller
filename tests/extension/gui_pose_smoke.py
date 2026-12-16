"""Generated pose checks for a disposable Blender window. Exits its own process."""
import json
from pathlib import Path
import sys
import traceback

import bpy

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "addon"))
sys.path.insert(0, str(Path(__file__).parent))
import underwhere
from underwhere import workflow, blender_adapter as adapter
from pose_cases import model, snapshot

OUT = ROOT / "outputs/underwhere"
OUT.mkdir(parents=True, exist_ok=True)
underwhere.register()
bpy.context.preferences.view.show_splash = False
checks = []
stage = 0
ticks = 0
before = None


def tick():
    global stage, ticks, before
    try:
        area = next(a for a in bpy.context.screen.areas if a.type == 'VIEW_3D')
        region = next(r for r in area.regions if r.type == 'WINDOW')
        with bpy.context.temp_override(area=area, region=region):
            if workflow.BUSY:
                ticks += 1
                assert ticks <= 150, "timeout"
                return .1
            s = bpy.context.scene.underwhere
            if stage == 0:
                model(extra=True, animated=True)
                s.ui_step = 'REVIEW'
                before = snapshot(s)
                bpy.ops.ed.undo_push(message="Mapped rig")
                assert bpy.ops.underwhere.test_poses('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
                s.cancel_requested = True
            elif stage == 1:
                assert snapshot(s) == before
                assert "fixed_pose_checks" not in workflow.read_report(s)
                checks.append("pose_cancel")
                s.poses.level = 'STRESS'
                bpy.ops.ed.undo_push(message="Stronger poses")
                assert bpy.ops.underwhere.test_poses('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
                bpy.ops.ed.undo()
                assert not workflow.BUSY
                checks.append("pose_undo_during_analysis")
            elif stage == 2:
                assert s.poses.level == 'NORMAL'
                assert bpy.ops.underwhere.test_poses('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
            elif stage == 3:
                report = workflow.read_report(s)
                assert len(report["fixed_pose_checks"]["rows"]) == 10, s.status
                assert snapshot(s) == before
                checks.append("pose_modal_preserves_animated_source")
                bpy.ops.ed.undo()
                assert "fixed_pose_checks" not in workflow.read_report(bpy.context.scene.underwhere)
                bpy.ops.ed.redo()
                assert "fixed_pose_checks" in workflow.read_report(bpy.context.scene.underwhere)
                checks.append("pose_undo_redo")
            elif stage == 4:
                assert bpy.ops.underwhere.pose_result(pose='RAISE') == {'FINISHED'}
                assert adapter.current_preview(bpy.context.scene)["underwhere_pose"] == 'RAISE'
                checks.append("pose_replay")
                area.spaces.active.show_region_ui = True
                bpy.ops.wm.call_panel(name="UNDERWHERE_PT_test_poses", keep_open=True)
                area.tag_redraw()
            elif stage == 5:
                checks.append("pose_panel_popup")
                # The requested pose comparison adds its own preview mesh and materials.
                assert snapshot(s)[:6] == before[:6]
                before = snapshot(s)
                bpy.ops.ed.undo_push(message="Before independent recheck")
                assert bpy.ops.underwhere.recheck('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
                s.cancel_requested = True
            elif stage == 6:
                assert "recheck" not in workflow.read_report(s)
                assert snapshot(s) == before
                checks.append("recheck_cancel")
                s.extended_recheck = True
                assert bpy.ops.underwhere.recheck('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
            elif stage == 7:
                assert workflow.read_report(s)["recheck"]["extended"]
                assert snapshot(s) == before
                checks.append("recheck_complete")
                import fixtures
                s = fixtures.square_grid()
                bpy.ops.underwhere.analyze()
                s.face_index = 5
                bpy.ops.underwhere.override(action='HIDE', selected=False)
                bpy.ops.ed.undo_push(message="Shared vertex")
                bpy.ops.underwhere.output_method(method='FACE')
                bpy.ops.ed.undo_push(message="Direct removal")
                bpy.ops.ed.undo()
                assert workflow.read_report(bpy.context.scene.underwhere)["output_plan"]["hidden_faces"] == []
                bpy.ops.ed.redo()
                s = bpy.context.scene.underwhere
                assert workflow.read_report(s)["output_plan"]["hidden_faces"] == [5]
                checks.append("method_undo_redo")
                bpy.ops.underwhere.health()
                bpy.ops.underwhere.crossings()
                bpy.ops.underwhere.apply(deleted=True)
                bpy.ops.underwhere.recheck(actual=True)
                assert workflow.read_report(s)["recheck"]["lost"] == [5]
                bpy.ops.underwhere.output_method(method='VERTEX')
                bpy.ops.underwhere.crossings()
                bpy.ops.underwhere.recheck()
                for language in ('ja_JP', 'en_US'):
                    bpy.context.preferences.view.language = language
                    bpy.context.preferences.view.use_translate_interface = True
                    for panel in ("health", "regions", "recheck", "occlusion", "results"):
                        bpy.ops.wm.call_panel(name="UNDERWHERE_PT_"+panel, keep_open=False)
                    checks.append("inspection_panels_"+language)
                area.tag_redraw()
            elif stage == 8:
                (OUT / "gui_pose_summary.json").write_text(json.dumps({
                    "status": "PASS", "blender": bpy.app.version_string, "checks": checks,
                    "human_review": False,
                }, indent=2))
                bpy.ops.wm.quit_blender()
                return None
            stage += 1
        return .2
    except Exception:
        (OUT / "gui_pose_summary.json").write_text(json.dumps({
            "status": "FAIL", "stage": stage, "checks": checks,
            "traceback": traceback.format_exc(),
        }, indent=2))
        traceback.print_exc()
        bpy.ops.wm.quit_blender()
        return None


bpy.app.timers.register(tick, first_interval=1)
