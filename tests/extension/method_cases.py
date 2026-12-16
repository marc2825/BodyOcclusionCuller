"""Exact face removal through the sidebar's undoable operators."""
import unittest
from unittest.mock import patch

import bpy
import fixtures as fx
import underwhere
from underwhere import blender_adapter as adapter, preservation, recheck, selection, ui, workflow


class OutputMethod(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        underwhere.register()

    @classmethod
    def tearDownClass(cls):
        fx.reset()
        underwhere.unregister()

    def test_single_face_and_actual_copy(self):
        ctx = bpy.context
        s = fx.square_grid()
        fingerprint = adapter.snapshot(ctx, s)[1]
        workflow.run_sync(ctx, s)
        s.face_index = 5
        bpy.ops.underwhere.override(action='HIDE', selected=False)
        old = workflow.read_report(s)
        self.assertEqual(old["removal_counts"], {"VERTEX": (0, 0), "FACE": (1, 2)})
        s.preview_mode = 'OUTPUT'
        self.assertEqual(len(ui.draw_comparison(ctx, s, old).data.polygons), 16)
        bpy.ops.underwhere.output_method(method='FACE')
        r = workflow.read_report(s)
        self.assertEqual(len(adapter.current_preview(ctx.scene).data.polygons), 15)
        self.assertEqual(r["output_plan"]["hidden_faces"], [5])
        self.assertEqual(r["output_verification"]["plan_digest"], adapter.digest(r["output_plan"]))
        self.assertFalse(r["regions"])
        with self.assertRaises(adapter.InputError):
            adapter.apply_duplicate(ctx, s, r, deleted=False)
        self.assertEqual(bpy.ops.underwhere.apply(deleted=True), {'FINISHED'})
        obj, = selection.output_objects(ctx, workflow.read_report(s))
        self.assertEqual((len(obj.data.vertices), len(obj.data.polygons)), (25, 15))
        self.assertEqual(len(obj.modifiers), 0)
        self.assertEqual(recheck.check(ctx, s, actual=True)["lost"], [5])
        bpy.ops.underwhere.output_method(method='VERTEX')
        reverted = workflow.read_report(s)
        self.assertNotIn("recheck", reverted)
        self.assertEqual(reverted["output_plan"], old["output_plan"])
        with self.assertRaisesRegex(adapter.InputError, 'COPY_OUTDATED'):
            selection.output_objects(ctx, reverted)
        self.assertEqual(adapter.snapshot(ctx, s)[1], fingerprint)

    def test_multi_part_and_override_recompute(self):
        ctx = bpy.context
        s = fx.square_grid(2)
        workflow.run_sync(ctx, s)
        bpy.ops.underwhere.output_method(method='FACE')
        for i in (3, 21):
            s.face_index = i
            bpy.ops.underwhere.override(action='HIDE', selected=False)
        self.assertEqual(workflow.read_report(s)["removal_counts"]["FACE"], (2, 4))
        bpy.ops.underwhere.apply(deleted=True)
        self.assertEqual(recheck.check(ctx, s, actual=True)["lost"], [3, 21])
        bpy.ops.underwhere.override(action='KEEP', selected=False)
        self.assertEqual(workflow.read_report(s)["output_plan"]["hidden_faces"], [3])
        workflow.run_sync(ctx, s)
        self.assertNotIn("output_mode", workflow.read_report(s)["output_plan"])

    def test_audit_refusal_and_transaction_failure(self):
        ctx = bpy.context
        body, _, s = fx.setup()
        fx.mask(body)
        workflow.run_sync(ctx, s)
        saved = s.result_json
        with self.assertRaises(RuntimeError):
            bpy.ops.underwhere.output_method(method='FACE')
        self.assertEqual(saved, s.result_json)
        _, _, s = fx.setup()
        workflow.run_sync(ctx, s)
        saved, objects = s.result_json, len(bpy.data.objects)
        with patch.object(preservation, 'delete_geometry', side_effect=ValueError("failure")):
            with self.assertRaises(RuntimeError):
                bpy.ops.underwhere.output_method(method='FACE')
        self.assertEqual(saved, s.result_json)
        self.assertEqual(objects, len(bpy.data.objects))

    def test_equivalent_masks_still_distinguish_output_method(self):
        _, _, s = fx.setup()
        workflow.run_sync(bpy.context, s)
        bpy.ops.underwhere.apply(deleted=False)
        bpy.ops.underwhere.output_method(method='FACE')
        with self.assertRaisesRegex(adapter.InputError, 'COPY_OUTDATED'):
            selection.output_objects(bpy.context, workflow.read_report(s))
