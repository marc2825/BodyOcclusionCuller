"""Integration tests for the editing and copy selection contracts."""
import unittest

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

import fixtures as fx
import underwhere
from underwhere import workflow, ui, selection
from underwhere.core import contracts as c

ops = bpy.ops.underwhere


class OutputChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        underwhere.register()

    @classmethod
    def tearDownClass(cls):
        fx.reset()
        underwhere.unregister()

    def edit(self, s, ids, action="HIDE"):
        ui.select_body_faces(bpy.context, s, ids)
        self.assertEqual(ops.override(action=action, review_only=False), {'FINISHED'})
        bpy.ops.object.mode_set(mode='OBJECT')
        return c.output_feedback(workflow.read_report(s))

    def test_missed_hide_selection_and_both_copy_types(self):
        s = fx.square_grid()
        ops.analyze()
        self.assertEqual(self.edit(s, [5])["manual_unrealized_faces"], [5])
        report = workflow.read_report(s)
        self.assertEqual(report["output_plan"]["manual_risk_faces"], [5])
        self.assertEqual(report["output_plan"]["hidden_faces"], [])
        self.assertEqual(c.output_feedback(report)["realized_manual_risk_count"], 0)
        self.assertEqual([item["level"] for item in ui.next_steps(report)], ["attention"])
        self.assertEqual(ui.next_steps(report)[0]["actions"], [("select_unrealized",)])
        for deleted in (True, False):
            ops.apply(deleted=deleted)
            self.assertEqual(workflow.read_report(s)["outputs"][-1]["evaluated_remaining_polygons"], 16)
        s.preview_show = {'REVIEW'}
        ops.select_group(group='UNREALIZED_HIDE')
        bpy.ops.object.mode_set(mode='OBJECT')
        self.assertEqual([p.index for p in s.body.data.polygons if p.select], [5])
        self.assertEqual(workflow.read_report(s)["overrides"], {"5": "HIDE"})

    def test_adjacent_keep_reset_and_partial_hide(self):
        s = fx.square_grid()
        workflow.run_sync(bpy.context, s)
        self.assertEqual(self.edit(s, [5, 6, 9, 10])["realized_manual_risk_count"], 4)
        for action in ("KEEP", "RESET"):
            self.assertEqual(self.edit(s, [10], action)["manual_unrealized_faces"], [5, 6, 9])
        ops.clear_choices()
        self.assertEqual(self.edit(s, [0, 1, 2, 3, 9]),
                         dict(manual_unrealized_faces=[9], auto_unrealized_count=0, realized_manual_risk_count=4))
        ops.clear_choices()
        with self.assertRaises(RuntimeError):
            ops.select_group(group='UNREALIZED_HIDE')

    def test_multi_select_and_missing_copy_part(self):
        s = fx.square_grid(2)
        ops.analyze()
        self.edit(s, [21])
        ops.select_group(group='UNREALIZED_HIDE')
        bpy.ops.object.mode_set(mode='OBJECT')
        self.assertFalse(any(p.select for p in s.body.data.polygons))
        self.assertEqual([p.index for p in s.extra_bodies[0].object.data.polygons if p.select], [5])
        ops.apply()
        last = workflow.read_report(s)['outputs'][-1]
        bpy.data.objects[last['objects'][1]].name = "Changed"
        with self.assertRaises(RuntimeError):
            ops.select_output()
        self.assertIsNotNone(bpy.data.objects.get(last['objects'][0]))

    def test_visible_audit_repair_both_policies(self):
        s = fx.square_grid()
        fx.mask(s.body, weights=[int(i == 6) for i in range(25)])
        r = workflow.run_sync(bpy.context, s)
        self.assertEqual(r["existing_mask"]["hidden_faces"], [0, 1, 4, 5])
        self.edit(s, [5])
        for policy in (c.RESTORE_EXPOSED, c.RESTORE_UNRESOLVED):
            ops.repair_policy(policy=policy)
            current = workflow.read_report(s)
            self.assertEqual(c.output_feedback(current)["manual_unrealized_faces"], [5])
            self.assertEqual(current['output_plan']['restored_existing_faces'], [0, 1, 4, 5])

    def test_copy_stops_matching_only_after_a_physical_change(self):
        _, _, s = fx.setup()
        ops.analyze()
        ops.apply()
        old = selection.output_objects(bpy.context, workflow.read_report(s))[0]
        self.edit(s, [0])
        ops.select_output()
        self.assertEqual(bpy.context.active_object, old)
        self.edit(s, [0], "KEEP")
        with self.assertRaises(RuntimeError):
            ops.select_output()
        self.assertIsNotNone(bpy.data.objects.get(old.name))
        self.assertEqual(workflow.read_report(s)["output_plan"]["hidden_polygon_count"], 5)
        ops.apply()
        ops.select_output()
        self.assertNotEqual(bpy.context.active_object, old)

    def test_offset_slit_exposure_probe(self):
        for x in (0, .173):
            _, shell, s = fx.slit(.0002)
            s.preset = 'BALANCED'
            for v in list(shell.data.vertices)[8:]:
                v.co.x += x
            shell.data.update()
            bpy.context.view_layer.update()
            ray = BVHTree.FromPolygons([v.co for v in shell.data.vertices],
                                       [list(p.vertices) for p in shell.data.polygons])
            point = Vector((.024, .011, .1))
            self.assertIsNone(ray.ray_cast(point, Vector((x, 0, 1))-point)[2])
            r = workflow.run_sync(bpy.context, s)
            if x == 0:
                self.assertEqual(r["output_plan"]["hidden_faces"], [])
            print("Gap offset and actual hidden count", x, r["output_plan"]["hidden_polygon_count"])

    def test_missed_selection_checks_future_pose_and_keeps_comparison(self):
        s = fx.square_grid()
        shell = s.occluders[0].object
        shell.keyframe_insert("location", frame=1)
        shell.keyframe_insert("location", frame=10)
        s.scope, s.frames = 'EXPLICIT_FRAMES', '10'
        ops.analyze()
        self.edit(s, [5])
        r = workflow.read_report(s)
        shell.location.x = 0
        shell.keyframe_insert("location", frame=10)
        bpy.context.scene.frame_set(1)
        comparison = ui.adapter.current_preview(bpy.context.scene)
        ui.start_comparison_selection(bpy.context, comparison)
        with self.assertRaises(RuntimeError):
            ops.select_group(group="UNREALIZED_HIDE")
        self.assertEqual(bpy.context.edit_object, comparison)
        self.assertEqual(bpy.context.scene.frame_current, 1)
        self.assertEqual(workflow.read_report(s)["overrides"], r["overrides"])

    def test_audit_merge_preserves_state_evidence(self):
        body, shell, s = fx.setup()
        fx.mask(body)
        shell.keyframe_insert("location", frame=1)
        shell.location.x = 4
        shell.keyframe_insert("location", frame=10)
        bpy.context.scene.frame_set(1, subframe=.125)
        s.scope, s.frames = 'EXPLICIT_FRAMES', '10'
        r = workflow.run_sync(bpy.context, s)
        self.assertEqual(r["findings"], {c.UNSAFE: 6})
        self.assertEqual(r["output_plan"]["restored_existing_faces"], list(range(6)))
        self.assertTrue(all((face["hidden_states"], face["exposed_states"], face["witness"]["frame"])
                            == (1, 1, 10) for face in r["faces"]))
        self.assertEqual(bpy.context.scene.frame_subframe, .125)

    def test_animated_material_is_an_explicit_assumption(self):
        _, shell, s = fx.setup()
        material = shell.data.materials[0]
        shader = next(n for n in material.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
        shader.inputs["Alpha"].keyframe_insert("default_value", frame=1)
        self.assertEqual(workflow.run_sync(bpy.context, s)["counts"], {c.REVIEW: 6})
        material.underwhere_assume_opaque = True
        self.assertEqual(workflow.run_sync(bpy.context, s)["counts"], {c.CANDIDATE: 6})
        material.use_backface_culling = True
        self.assertEqual(workflow.run_sync(bpy.context, s)["counts"], {c.REVIEW: 6})
