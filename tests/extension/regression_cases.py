"""Independent, generated reproducers for input, output and session regressions."""
import unittest
from unittest.mock import patch

import bpy
import fixtures as fx
import overhang
import underwhere
from underwhere import blender_adapter as adapter, health, occlusion, preservation
from underwhere import recheck, sightlines, ui, workflow


class Regressions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        underwhere.register()

    @classmethod
    def tearDownClass(cls):
        fx.reset()
        underwhere.unregister()

    def test_linked_body_parts_and_late_relink(self):
        body, _, s = fx.setup()
        other = body.copy()
        bpy.context.collection.objects.link(other)
        s.use_extra_bodies = True
        s.extra_bodies.add().object = other
        bpy.context.view_layer.update()
        with self.assertRaisesRegex(adapter.InputError, 'SHARED_BODY_MESH'):
            workflow.run_sync(bpy.context, s)
        other.data = body.data.copy()
        bpy.context.view_layer.update()
        workflow.run_sync(bpy.context, s)
        other.data = body.data
        with self.assertRaises(RuntimeError):
            bpy.ops.underwhere.override(action='HIDE', selected=True)
        self.assertFalse(workflow.read_report(s)['overrides'])

    def test_legacy_parts_order_and_enable_flag(self):
        for key in ('obma_beta', 'body_occlusion_mask'):
            body, shell, s = fx.setup()
            part = fx.cube("Second")
            scene = bpy.context.scene
            s.body = None
            s.occluders.clear()
            scene[key] = dict(body=body, use_extra_bodies=True, extra_bodies=[dict(object=part)],
                              occluders=[dict(object=shell)])
            ui.migrate_settings(scene)
            self.assertEqual(adapter.body_objects(s), [body, part])
            self.assertEqual(s.occluders[0].object, shell)
            self.assertNotIn(key, scene)

    def test_distinct_basis_and_relative_chain_survive_both_cuts(self):
        body, _, _ = fx.setup()
        base = body.shape_key_add(name='Basis')
        child = body.shape_key_add(name='Offset')
        last = body.shape_key_add(name='Relative')
        last.relative_key = child
        child.data[3].co.x += .15
        child.value = .3
        base.data[3].co.z += .012
        original = body.data
        self.assertNotEqual(base.data[3].co, original.vertices[3].co)
        for cut in (dict(vertices=[0]), dict(faces=[1])):
            mesh = original.copy()
            try:
                ids = preservation.delete_geometry(mesh, source=original, **cut)
                after = ids["POINT"].index(3)
                self.assertEqual(mesh.vertices[after].co, original.vertices[3].co)
                for a, b in zip(original.shape_keys.key_blocks, mesh.shape_keys.key_blocks):
                    self.assertEqual(a.data[3].co, b.data[after].co)
            finally:
                bpy.data.meshes.remove(mesh)

    def test_multi_part_many_keys_method_switch_and_verified_copies(self):
        s = fx.square_grid(2)
        sizes = (80, 32)
        for obj, count in zip(adapter.body_objects(s), sizes):
            base = obj.shape_key_add(name='Basis')
            for i in range(1, count):
                key = obj.shape_key_add(name=f"Key {i}", from_mix=False)
                key.data[12].co.z += .00001 * i
            key.value = .25
            base.data[12].co.x += .001
        bpy.context.view_layer.update()
        initial = adapter.snapshot(bpy.context, s)[1]
        workflow.run_sync(bpy.context, s)
        for i in (0, 16):
            s.face_index = i
            bpy.ops.underwhere.override(action='HIDE', selected=False)
        for method in ('VERTEX', 'FACE'):
            bpy.ops.underwhere.output_method(method=method)
            bpy.ops.underwhere.apply(deleted=True)
            output = workflow.read_report(s)['outputs'][-1]
            self.assertEqual(output['evaluated_remaining_polygons'], 30)
            for name, count in zip(output['objects'], sizes, strict=True):
                mesh = bpy.data.objects[name].data
                self.assertEqual(len(mesh.shape_keys.key_blocks), count)
            recheck.check(bpy.context, s, actual=True)
            self.assertEqual(adapter.snapshot(bpy.context, s)[1], initial)

    def test_deleted_copy_has_original_groups_and_active_index(self):
        body, _, s = fx.setup()
        body.vertex_groups.new(name="UnderWhere_Hide")
        body.vertex_groups.new(name="Other")
        body.vertex_groups.active_index = 0
        result = workflow.run_sync(bpy.context, s)
        out = adapter.apply_duplicate(bpy.context, s, result, deleted=True)
        copy = bpy.data.objects[out["object"]]
        self.assertEqual(list(copy.vertex_groups.keys()), list(body.vertex_groups.keys()))
        self.assertEqual(copy.vertex_groups.active_index, 0)
        self.assertIsNone(out["group"])

    def test_added_wire_invalidates_even_when_corners_match(self):
        body, _, s = fx.setup()
        workflow.run_sync(bpy.context, s)
        body.data.edges.add(1)
        body.data.edges[-1].vertices = (0, 6)
        body.data.update()
        bpy.context.view_layer.update()
        with self.assertRaisesRegex(adapter.InputError, 'STALE'):
            workflow.fresh_report(bpy.context, s)

    def test_curved_quad_does_not_disable_experiment(self):
        s, _, floor, _ = overhang.setup(.035)
        s.body.data.vertices[0].co.z += .001
        s.body.data.update()
        bpy.context.view_layer.update()
        report = workflow.run_sync(bpy.context, s)
        state = adapter.snapshot(bpy.context, s)[0]
        self.assertIn('WARPED_QUAD', {item["kind"] for item in health.inspect(state)["items"]})
        self.assertTrue(floor.issubset(occlusion.inspect(state, report)["preview"]))
        self.assertFalse(report["output_plan"]["hidden_faces"])

    def test_opening_overflow_precedes_empty_dependencies(self):
        s, state, _, _ = overhang.setup(.035)
        cloth = state["occluders"][0]
        for i in range(64):
            a = len(cloth["vertices"])
            cloth["vertices"].extend([(2+i, 0, 0), (2+i, 1, 0), (2+i, 0, 1)])
            cloth['triangles'].append((len(cloth["polygons"]), [a, a+1, a+2]))
            cloth['polygons'].append([a, a+1, a+2])
            cloth["material_indices"].append(0)
        with patch.object(occlusion, 'anchors', return_value=set()):
            self.assertEqual(occlusion.inspect(state, workflow.read_report(s))["reason"], "LIMIT")

    def test_world_directions_catch_oblique_slit_before_output(self):
        body, shell, s = fx.slit(.02)
        for v in list(shell.data.vertices)[8:]:
            v.co.x += 2**.5 - 1
        body.data.clear_geometry()
        body.data.from_pydata([(-.001, 0, 0), (.001, 0, 0), (0, .001, 0)], [], [(0, 1, 2)])
        body.data.update()
        shell.data.update()
        bpy.context.view_layer.update()
        report = workflow.run_sync(bpy.context, s)
        self.assertEqual(report["faces"][0]["verdict"], "KEEP_EXPOSED")
        direction = report["faces"][0]["witness"]["direction"]
        self.assertAlmostEqual(direction[0]/direction[2], 2**.5 - 1, places=4)
        self.assertFalse(report["output_plan"]["hidden_faces"])

    def test_thin_boundary_gets_finer_checks_before_direct_cut(self):
        body, shell, s = fx.slit(.02)
        for v in list(shell.data.vertices)[8:]:
            v.co.x += .199
        # Every corner of the centre triangle also touches an intersecting
        # neighbour. Only the finer check sees the tilted line through the slit.
        body.data.clear_geometry()
        body.data.from_pydata([(-.001, 0, 0), (.001, 0, 0), (0, .001, 0),
                               (0, -2, 0), (2, 2, 0), (-2, 2, 0)], [],
                              [(0, 1, 2), (1, 0, 3), (2, 1, 4), (0, 2, 5)])
        body.data.update()
        shell.data.update()
        bpy.context.view_layer.update()
        report = workflow.run_sync(bpy.context, s)
        self.assertEqual(report["resolution"]["boundary_faces_resampled"], 1)
        self.assertEqual(report["faces"][0]["verdict"], "KEEP_EXPOSED")
        self.assertNotIn(0, report["output_plan"]["requested_faces"])

    def test_subdivided_rim_and_unpaired_rim(self):
        points = [(x, i*.001, 0) for x in (-.01, .01) for i in range(101)]
        poly = list(range(101)) + list(range(201, 100, -1))
        targets, _ = sightlines.windows([dict(vertices=points, polygons=[poly])])
        self.assertTrue(any(abs(t.x) < 1e-6 and abs(t.y-.05) < 1e-6 for t in targets))
        self.assertEqual(sightlines.windows([dict(vertices=points, polygons=[[0, 100, 101]])]), ([], True))
        self.assertEqual(sightlines.windows([]), ([], False))

    def test_scan_keeps_unkeyed_edits_outside_inputs(self):
        _, _, s = fx.setup()
        other = fx.cube('Unrelated')
        other.keyframe_insert(data_path="location", frame=1)
        other.shape_key_add(name='Basis')
        key = other.shape_key_add(name='Raised')
        key.keyframe_insert(data_path='value', frame=1)
        bpy.context.scene.frame_set(1, subframe=.25)
        other.location.x = 5
        key.value = .75
        bpy.context.view_layer.update()
        s.scope, s.frames = 'EXPLICIT_FRAMES', '4, 10'
        for operation in (workflow.run_sync, workflow.fresh_report, recheck.check):
            operation(bpy.context, s)
            self.assertEqual((other.location.x, key.value, bpy.context.scene.frame_current_final), (5, .75, 1.25))

    def test_actual_copy_visibility_then_edits_invalidate_only_inspection(self):
        s = fx.square_grid()
        workflow.run_sync(bpy.context, s)
        bpy.ops.underwhere.apply(deleted=True)
        report = workflow.read_report(s)
        obj = bpy.data.objects[report['outputs'][-1]['object']]
        obj.hide_render = True
        with self.assertRaisesRegex(adapter.InputError, 'RENDER_HIDDEN'):
            recheck.check(bpy.context, s, actual=True)
        obj.hide_render = False
        bpy.context.view_layer.update()
        recheck.check(bpy.context, s, actual=True)
        self.assertIn("recheck", workflow.read_report(s))
        obj.data.vertices[0].co.z += .1
        obj.data.update()
        bpy.context.view_layer.update()
        self.assertNotIn("recheck", workflow.read_report(s))
        self.assertEqual(report["run_id"], workflow.fresh_report(bpy.context, s)["run_id"])

    def test_busy_ownership(self):
        _, _, s = fx.setup()
        bpy.ops.underwhere.analyze()
        key = workflow.scene_key(bpy.context.scene)
        workflow.BUSY.add(key)
        try:
            workflow.DIRTY.add(key)
            s.display_target = 'ON_BODY'
            with self.assertRaisesRegex(adapter.InputError, "ALREADY_RUNNING"):
                workflow.fresh_report(bpy.context, s)
            for op in (bpy.ops.underwhere.preflight, bpy.ops.underwhere.apply):
                with self.assertRaises(RuntimeError):
                    op()
                self.assertIn(key, workflow.BUSY)
        finally:
            workflow.BUSY.discard(key)

    def test_comparison_and_source_edit_session(self):
        body, _, s = fx.setup()
        bpy.ops.underwhere.analyze()
        view = adapter.current_preview(bpy.context.scene)
        view.select_set(True)
        body.select_set(True)
        bpy.context.view_layer.objects.active = view
        bpy.ops.object.mode_set(mode='EDIT')
        workflow.fresh_report(bpy.context, s)
        self.assertEqual(bpy.context.edit_object, view)
        self.assertEqual(set(bpy.context.objects_in_mode), {view, body})
        bpy.ops.object.mode_set(mode='OBJECT')

    def test_preflight_face_errors_indices_and_export(self):
        _, shell, s = fx.setup()
        bpy.ops.underwhere.preflight()
        self.assertTrue(s.notice)
        shell.hide_render = True
        ui.freshness_timer()
        self.assertFalse(s.notice)
        shell.hide_render = False
        s.face_index, s.region_index, s.example_index = 999, 50, 50
        workflow.run_sync(bpy.context, s)
        self.assertEqual((s.face_index, s.region_index, s.example_index), (0, 1, 1))
        s.status = "Face index out of range"
        self.assertEqual(ui.status_view(bpy.context, s, workflow.read_report(s))[0], "error")
        with self.assertRaisesRegex(adapter.InputError, "Choose either"):
            workflow.export_report(bpy.context, s, "", private=True, aggregates=True)
