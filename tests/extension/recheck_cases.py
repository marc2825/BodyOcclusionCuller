"""Outside-in regression fixtures and output checks."""
import json
import unittest
from unittest.mock import patch

import bpy
import fixtures as fx
import underwhere
from underwhere import blender_adapter as adapter, recheck, sightlines, ui, workflow
from underwhere.core.reports import shared_report


class OutsideIn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        underwhere.register()

    @classmethod
    def tearDownClass(cls):
        fx.reset()
        underwhere.unregister()

    def test_slit_missed_by_original_probes(self):
        _, shell, s = fx.slit(.0002)
        for v in list(shell.data.vertices)[8:]:
            v.co.x += .173
        shell.data.update()
        bpy.context.view_layer.update()
        r = workflow.run_sync(bpy.context, s)
        self.assertEqual(r["output_plan"]["hidden_polygon_count"], 6)
        before = shared_report(r)
        self.assertEqual(bpy.ops.underwhere.recheck(), {'FINISHED'})
        after = workflow.read_report(s)
        result = after["recheck"]
        self.assertIn(1, result["lost"])
        self.assertGreater(result["frames"][0]["windows"], 0)
        self.assertEqual(result["manual"], 0)
        self.assertEqual(shared_report(after), before)
        json.dumps(after, allow_nan=False)
        self.assertTrue(any(step['level'] == 'attention' for step in ui.next_steps(after)))
        self.assertEqual(bpy.ops.underwhere.apply(deleted=True), {'FINISHED'})
        self.assertNotIn('recheck', workflow.read_report(s))
        self.assertIn(1, recheck.check(bpy.context, s, actual=True)["lost"])

    def test_no_removal_and_no_change(self):
        _, _, s = fx.setup("tube")
        workflow.run_sync(bpy.context, s)
        result = recheck.check(bpy.context, s)
        self.assertEqual(result["frames"][0]["rays"], 0)
        self.assertEqual(result["lost"], [])
        _, _, s = fx.setup()
        workflow.run_sync(bpy.context, s)
        result = recheck.check(bpy.context, s)
        self.assertGreater(result["frames"][0]["rays"], 0)
        self.assertEqual(result["lost"], [])

    def test_reveal_underlying_part_and_manual_provenance(self):
        s = fx.square_grid(2)
        s.extra_bodies[0].object.location = (-.3, 0, -.01)
        bpy.context.view_layer.update()
        workflow.run_sync(bpy.context, s)
        ui.select_body_faces(bpy.context, s, list(range(16)))
        bpy.ops.underwhere.override(action='HIDE')
        bpy.ops.object.mode_set(mode='OBJECT')
        for deleted in (False, True):
            bpy.ops.underwhere.apply(deleted=deleted)
            check = recheck.check(bpy.context, s, actual=True)
            self.assertEqual(check["lost"], list(range(16)))
            self.assertEqual(check["manual"], 16)
            self.assertTrue(check["behind"])
            self.assertGreaterEqual(min(check["behind"]), 16)
        bpy.ops.underwhere.inspect_change(action='lost', revision=s.result_json)
        bpy.ops.underwhere.override(action='RESET')
        self.assertNotIn("recheck", workflow.read_report(s))

    def test_reject_edited_copy(self):
        s = fx.square_grid()
        workflow.run_sync(bpy.context, s)
        bpy.ops.underwhere.apply(deleted=False)
        copy = bpy.data.objects[workflow.read_report(s)["outputs"][-1]["object"]]
        copy.data.vertices[1].co.z += .1
        copy.data.update()
        bpy.context.view_layer.update()
        with self.assertRaisesRegex(adapter.InputError, "evaluated copy"):
            recheck.check(bpy.context, s, actual=True)
        self.assertNotIn("recheck", workflow.read_report(s))

    def test_future_frame_restored_on_error_and_success(self):
        _, shell, s = fx.setup()
        s.scope, s.frames = "EXPLICIT_FRAMES", "4"
        bpy.context.scene.frame_set(1, subframe=.5)
        workflow.run_sync(bpy.context, s)
        prior = s.result_json
        with patch.object(sightlines, "scan", side_effect=[dict(behind=set(), examples={}), RuntimeError()]):
            with self.assertRaises(RuntimeError):
                recheck.check(bpy.context, s)
        self.assertEqual(s.result_json, prior)
        self.assertEqual(bpy.context.scene.frame_current_final, 1.5)
        self.assertFalse(workflow.BUSY)
        self.assertEqual(len(recheck.check(bpy.context, s)["frames"]), 2)
        self.assertEqual(bpy.context.scene.frame_current_final, 1.5)

    def test_cap_and_unverified_clothing(self):
        _, _, s = fx.setup(alpha=.5)
        state = adapter.snapshot(bpy.context, s)[0]
        check = sightlines.scan(state, set(range(6)), limit=3)
        self.assertTrue(check["limited"])
        self.assertEqual((check["rays"], check["ignored"]), (3, 12))
        self.assertGreater(check["changed"], 0)

    def test_same_cameras_and_redacted_optional_summary(self):
        from underwhere.core.reports import review_summary
        s = fx.square_grid()
        workflow.run_sync(bpy.context, s)
        for i in (0, 10):
            s.face_index = i
            bpy.ops.underwhere.override(action='HIDE', selected=False)
        first = recheck.check(bpy.context, s, extended=True)
        self.assertEqual(first["lost"], [0])
        report = workflow.read_report(s)
        self.assertEqual(shared_report(report)["schema_version"], "1.2.0")
        self.assertNotIn("review", shared_report(report))
        summary = review_summary(report)
        self.assertEqual(summary["schema_version"], "1.8.0")
        self.assertEqual(summary["review"]["affected_faces"], 1)
        self.assertEqual(summary["review"]["last_recheck"]["lost_faces"], 1)
        text = json.dumps(summary)
        for name in ("Grid", "Away", "witness", "point", "examples", "preview_vertices", "direction"):
            self.assertNotIn('"'+name+'"', text)
        bpy.ops.underwhere.output_method(method='FACE')
        second = recheck.check(bpy.context, s, extended=True)
        self.assertEqual(second["lost"], [0, 10])
        self.assertEqual(first["frames"][0]["rays"], second["frames"][0]["rays"])
        self.assertEqual(first["examples"][0], second["examples"][0])

    def test_edit_during_check_cannot_publish(self):
        _, shell, s = fx.setup()
        workflow.run_sync(bpy.context, s)
        revision = s.result_json
        steps = recheck.prepare(bpy.context, s, False, True, interactive=True)
        next(steps)
        shell.location.x += .1
        bpy.context.view_layer.update()
        with self.assertRaises(adapter.InputError):
            list(steps)
        self.assertEqual(revision, s.result_json)
        self.assertNotIn("recheck", workflow.read_report(s))
