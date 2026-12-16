"""Behavioral limits for optional self-occlusion diagnostics."""
import unittest

import bpy
import fixtures as fx
import overhang
import underwhere
from underwhere import blender_adapter as adapter, occlusion, sightlines, workflow
from underwhere.core.reports import shared_report


class SelfOcclusion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        underwhere.register()

    @classmethod
    def tearDownClass(cls):
        fx.reset()
        underwhere.unregister()

    def test_small_roof_false_positive_and_wide_control(self):
        for width, expected in ((.01, 340), (.035, 0)):
            with self.subTest(width=width):
                s, state, floor, roof = overhang.setup(width)
                original = workflow.read_report(s)
                self.assertEqual(len(floor), 4)
                self.assertEqual(original["output_plan"]["hidden_faces"], [])
                bpy.ops.underwhere.crossings()
                report = workflow.read_report(s)
                data = report["experiment"]
                self.assertEqual(shared_report(original), shared_report(report))
                self.assertEqual(report["output_plan"], original["output_plan"])
                self.assertEqual(set(data["fixed"]), roof)
                self.assertTrue(set(data["dependencies"]).isdisjoint(data["fixed"]))
                self.assertTrue(floor.issubset(data["dependencies"]))
                self.assertEqual(sum(data["escapes"][i] for i in floor), 16)
                for ids in data["dependencies"].values():
                    self.assertTrue(ids and set(ids) <= roof)
                self.assertEqual(overhang.grid_check(state, floor), (648, expected, expected))
                self.assertEqual(bool(sightlines.scan(state, floor)["changed"]), bool(expected))
                # Exercise the real output paths with explicit test-only choices.
                for mode, delete in (("VERTEX", False), ("VERTEX", True), ("FACE", True)):
                    trial = dict(original, overrides={str(i): "HIDE" for i in floor}, output_mode=mode)
                    copy = adapter.apply_duplicate(bpy.context, s, trial, deleted=delete)
                    self.assertEqual(set(copy["plan"]["hidden_faces"]), floor)
                    self.assertEqual(copy["evaluated_remaining_polygons"], len(original["faces"])-4)
                    adapter.remove_owned(bpy.data.objects[copy["object"]])
                self.assertEqual(data["reason"], "REFUTED" if expected else "")
                self.assertEqual(floor.intersection(data["preview"]), set() if expected else floor)
                self.assertTrue(data["crossed"])
                for row in data["trials"].values():
                    self.assertEqual(bool(row["behind"]), bool(expected))
                    self.assertFalse(row["limited"])
                bpy.ops.underwhere.experiment_selection(kind="lost" if expected else "preview",
                                                      revision=s.result_json)
                bpy.ops.object.mode_set(mode='OBJECT')
                self.assertEqual(workflow.read_report(s)["overrides"], {})
                self.assertEqual(adapter.snapshot(bpy.context, s)[1], original["fingerprint"])

    def test_change_invalidates_dependencies(self):
        s, _, _, roof = overhang.setup(.035)
        for action in ('KEEP', 'HIDE'):
            bpy.ops.underwhere.crossings()
            previous = s.result_json
            s.face_index = min(roof)
            bpy.ops.underwhere.override(action=action, selected=False)
            self.assertNotIn("experiment", workflow.read_report(s))
            with self.assertRaises(RuntimeError):
                bpy.ops.underwhere.experiment_selection(kind="preview", revision=previous)
            bpy.ops.underwhere.crossings()
            self.assertEqual(workflow.read_report(s)["experiment"]["reason"], "SCOPE")
            bpy.ops.underwhere.override(action="RESET", selected=False)
        bpy.ops.underwhere.crossings()
        bpy.ops.underwhere.output_method(method='FACE')
        self.assertNotIn("experiment", workflow.read_report(s))

    def test_incomplete_and_untrusted_do_not_offer_preview(self):
        s, state, _, _ = overhang.setup(.035)
        r = workflow.read_report(s)
        self.assertEqual(occlusion.inspect(state, r, budget=1)["reason"], "LIMIT")
        for verdict in ("BACKFACE_CULLING_UNTRUSTED", "USER_ASSUMED_OPAQUE",
                        "ALPHA_OR_TRANSMISSION_UNTRUSTED"):
            state["body"]["materials"][0]["verdict"] = verdict
            self.assertEqual(occlusion.inspect(state, r)["reason"], "MATERIAL")
        s.body.shape_key_add(name="Basis")
        bpy.context.view_layer.update()
        r = workflow.run_sync(bpy.context, s)
        self.assertEqual(occlusion.inspect(adapter.snapshot(bpy.context, s)[0], r)["reason"], "SCOPE")

    def test_scope_and_winding(self):
        s, state, _, _ = overhang.setup(.035)
        r = workflow.read_report(s)
        state["body"]["polygons"][0].reverse()
        self.assertEqual(occlusion.inspect(state, r)["reason"], "GEOMETRY")
        for parts in (1, 2):
            s = fx.square_grid(parts)
            if parts == 1:
                s.scope, s.frames = "EXPLICIT_FRAMES", "2"
            r = workflow.run_sync(bpy.context, s)
            self.assertEqual(occlusion.inspect(adapter.snapshot(bpy.context, s)[0], r)["reason"], "SCOPE")
        body, _, s = fx.setup()
        fx.mask(body)
        r = workflow.run_sync(bpy.context, s)
        self.assertEqual(occlusion.inspect(adapter.snapshot(bpy.context, s)[0], r)["reason"], "SCOPE")
