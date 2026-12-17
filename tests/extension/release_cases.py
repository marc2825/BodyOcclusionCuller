"""Generated fixtures for display-only edits, material assumptions and output checks."""
from math import cos, radians, sin
from pathlib import Path
import random
import unittest
from unittest.mock import patch

import bpy
from mathutils import Vector

import fixtures as fx
import pose_cases
import underwhere
from underwhere import analysis, blender_adapter as adapter, poses, preservation
from underwhere import recheck, sightlines, ui, workflow
from underwhere.core.reports import review_summary


class ReleaseChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        underwhere.register()

    @classmethod
    def tearDownClass(cls):
        fx.reset()
        underwhere.unregister()

    def test_undefined_and_quantized_normals_have_distinct_limits(self):
        up = Vector((0, 0, 1))
        zero = Vector()
        delta = radians(.135)
        rounded = Vector((sin(delta), 0, cos(delta)))
        stats = preservation.normal_diagnostics()
        preservation._check_directions([zero, up, rounded], [zero, zero, up], stats)
        self.assertEqual((stats["undefined"], stats["rounded"]), (2, 1))
        self.assertAlmostEqual(stats["max_degrees"], .135, places=3)
        self.assertEqual(len(list(ui.normal_warnings(dict(normal_check=stats)))), 2)
        for invalid in (zero, -up, Vector((float('nan'), 0, 1))):
            with self.assertRaisesRegex(ValueError, "normal"):
                preservation._check_directions([invalid], [up], stats)

    def test_custom_normal_reencoding_on_rough_grid(self):
        body, shell, s = fx.setup()
        shell.location.x = 4
        size = 12
        polys = [(a, a+1, a+size+1, a+size)
                 for a in range(size*(size-1)) if a % size < size-1]
        warnings = 0
        for seed in range(24):
            rng = random.Random(seed)
            mesh = body.data
            mesh.clear_geometry()
            mesh.from_pydata([(x*.01, y*.01, rng.uniform(-.02, .02))
                              for y in range(size) for x in range(size)], [], polys)
            for face in mesh.polygons:
                face.use_smooth = True
            mesh.update()
            normals = [Vector([rng.uniform(-1, 1) for _ in range(3)]).normalized() for v in mesh.vertices]
            mesh.normals_split_custom_set_from_vertices(normals)
            mesh.update()
            out = mesh.copy()
            try:
                stats = preservation.normal_diagnostics()
                preservation.delete_geometry(out, faces=rng.sample(range(len(polys)), 30),
                                             source=mesh, diagnostics=stats)
                self.assertEqual(len(out.polygons), len(polys)-30)
                self.assertLessEqual(stats['max_degrees'], 1)
                warnings += stats['rounded']
            finally:
                bpy.data.meshes.remove(out)
        if bpy.app.version in {(5, 2, 3), (5, 3, 1)}:
            self.assertGreater(warnings, 0)

    def test_editor_changes_do_not_change_verdict_inputs(self):
        _, shell, s = fx.setup()
        mod = shell.modifiers.new('Surface', 'SOLIDIFY')
        second = shell.modifiers.new('Other', 'SOLIDIFY')
        bpy.context.view_layer.update()
        material = shell.data.materials[0]
        node = material.node_tree.nodes['Principled BSDF']
        before = workflow.run_sync(bpy.context, s)
        mod.show_expanded = not mod.show_expanded
        mod.show_in_editmode = not mod.show_in_editmode
        shell.modifiers.active = mod if shell.modifiers.active == second else second
        node.select = not node.select
        node.location.x += 12
        node.hide = not node.hide
        material.preview_render_type = 'CUBE'
        material.diffuse_color = (.1, .4, .6, .3)
        material.roughness = .7
        material.pass_index = 9
        bpy.context.view_layer.update()
        self.assertEqual(workflow.fresh_report(bpy.context, s)["fingerprint"], before["fingerprint"])
        self.assertEqual(bpy.ops.underwhere.apply(), {'FINISHED'})
        node.inputs["Alpha"].default_value = .1
        bpy.context.view_layer.update()
        with self.assertRaisesRegex(adapter.InputError, "STALE"):
            workflow.fresh_report(bpy.context, s)

    def test_bundled_shading_nodes_and_shape_keys(self):
        body, shell, s = fx.setup()
        src = Path(bpy.utils.system_resource("DATAFILES")) / "assets/nodes/geometry_nodes_essentials.blend"
        with bpy.data.libraries.load(str(src)) as (_, targets):
            targets.node_groups = ["Smooth by Angle"]
        group = targets.node_groups[0]
        self.assertIsNotNone(group)
        try:
            for obj in (body, shell):
                mod = obj.modifiers.new("Renamed", 'NODES')
                mod.node_group = group
                self.assertTrue(adapter.shading_only(mod))
            body.shape_key_add(name="Basis")
            body.shape_key_add(name="Blink")
            bpy.context.view_layer.update()
            workflow.run_sync(bpy.context, s)
            for mode in ('VERTEX', 'FACE'):
                bpy.ops.underwhere.output_method(method=mode)
                bpy.ops.underwhere.apply(deleted=True)
                out = bpy.data.objects[workflow.read_report(s)["outputs"][-1]["object"]]
                self.assertEqual(out.modifiers[0].node_group, group)
                self.assertIsNotNone(out.data.shape_keys)
            group.nodes.new('GeometryNodeSetPosition')
            group.name = "Smooth by Angle"
            with self.assertRaisesRegex(adapter.InputError, 'MODIFIER_UNSUPPORTED'):
                adapter.inputs(bpy.context, s)
        finally:
            fx.reset()
            bpy.data.node_groups.remove(group)

    def test_assumed_blockers_compared_on_same_rays(self):
        _, shell, s = fx.setup(alpha=.3)
        shell.data.materials[0].underwhere_assume_opaque = True
        bpy.context.view_layer.update()
        workflow.run_sync(bpy.context, s)
        for actual in (False, True):
            if actual:
                bpy.ops.underwhere.apply(deleted=True)
            result = recheck.check(bpy.context, s, actual=actual)
            self.assertEqual(result["lost"], [])
            self.assertEqual(result["without_assumptions"], list(range(6)))
            self.assertEqual(result["assumption_only"], list(range(6)))
            self.assertTrue(result["frames"][0]["without_changes"])
            report = workflow.read_report(s)
            summary = review_summary(report)["review"]["last_recheck"]
            self.assertEqual((summary["lost_faces"], summary["lost_without_assumptions"]), (0, 6))
            self.assertTrue(any("Opaque" in w['text'] for w in ui.output_warnings(report, ui.output_feedback(report))))
        bpy.ops.underwhere.inspect_change(action="assumption_only", revision=s.result_json)
        self.assertEqual(bpy.context.mode, "EDIT_MESH")

    def test_seams_join_only_exact_opposite_edges_for_rim_queries(self):
        points = [fx.VERTICES[v] for face in fx.POLYGONS for v in face]
        polys = [list(range(i, i+4)) for i in range(0, 24, 4)]
        cloth = dict(name='Split', vertices=points, polygons=polys)
        self.assertEqual(analysis.opening_targets([cloth]), ([], []))
        self.assertEqual(sightlines.windows([cloth]), ([], False))
        self.assertEqual(len(set(i for poly in cloth["polygons"] for i in poly)), 24)
        points[:4] = [(x, y, z-1e-7) for x, y, z in points[:4]]
        self.assertTrue(analysis.opening_targets([cloth])[0])
        self.assertTrue(sightlines.windows([cloth])[0])

    def test_extended_sampling_increases_window_budget(self):
        _, _, s = fx.setup()
        state = adapter.snapshot(bpy.context, s)[0]
        cloth = state['occluders'][0]
        # Separate open square loops, all within the extended neighbor search.
        points = [(x+5*n, y, 2) for n in range(12) for x, y, _ in fx.VERTICES[4:]]
        cloth['opening_geometry'] = dict(vertices=points,
                                         polygons=[list(range(i, i+4)) for i in range(0, 48, 4)])
        standard = sightlines.scan(state, {0})
        extended = sightlines.scan(state, {0}, limit=1_048_576)
        self.assertTrue(standard["limited"])
        self.assertEqual(standard["windows"], 32)
        self.assertGreater(extended["windows"], standard["windows"])
        self.assertFalse(extended["limited"])

    def test_degenerate_face_is_not_a_resolution_error(self):
        body, _, s = fx.setup()
        body.data.clear_geometry()
        body.data.from_pydata([(0, 0, 0), (.01, 0, 0), (.02, 0, 0)], [], [(0, 1, 2)])
        body.data.update()
        bpy.context.view_layer.update()
        result = workflow.run_sync(bpy.context, s)
        self.assertEqual(result["faces"][0]["reason_codes"], ["DEGENERATE_TRIANGLE"])
        self.assertNotIn("Choose Fine", ui.reason_hint("DEGENERATE_TRIANGLE"))

    def test_inactive_pose_mode_rig_named_in_message(self):
        rig, body, _, s = pose_cases.model()
        bpy.context.view_layer.objects.active = rig
        bpy.ops.object.mode_set(mode='POSE')
        try:
            bpy.context.view_layer.objects.active = body
            self.assertEqual(bpy.context.mode, 'OBJECT')
            with self.assertRaisesRegex(adapter.InputError, 'RIG_MODE: ' + rig.name):
                poses.prepare(bpy.context)
        finally:
            bpy.context.view_layer.objects.active = rig
            bpy.ops.object.mode_set(mode='OBJECT')

    def test_review_entries_are_session_only_and_reused_between_edits(self):
        _, _, s = fx.setup(alpha=.5)
        workflow.run_sync(bpy.context, s)
        report = workflow.read_report(s)
        self.assertNotIn('issues', s)
        entries = bpy.context.window_manager.underwhere_lists[report["run_id"]]
        self.assertEqual(len(entries.issues), 6)
        s.issue_index = 4
        self.assertEqual(s.face_index, 4)
        first = ui.review_stats(report)
        bpy.ops.underwhere.override(action='KEEP', selected=False)
        second = workflow.read_report(s)
        self.assertIs(first, ui.review_stats(second))
        self.assertEqual(len(entries.issues), 6)
        self.assertEqual(s.face_index, 4)

    def test_choices_skip_unchanged_future_frames_copy_rejects_late_edit(self):
        _, shell, s = fx.setup()
        for frame in (1, 10):
            shell.keyframe_insert('location', frame=frame)
        s.scope, s.frames = 'EXPLICIT_FRAMES', '2,3,4,5,6,7,8,9,10'
        bpy.context.scene.frame_set(1)
        workflow.run_sync(bpy.context, s)
        with patch.object(adapter, 'snapshot', wraps=adapter.snapshot) as snapshot:
            bpy.ops.underwhere.override(action='KEEP', selected=False)
            self.assertLessEqual(snapshot.call_count, 1)
        ui.select_body_faces(bpy.context, s, [1])
        bpy.context.view_layer.update()
        with patch.object(adapter, 'snapshot', wraps=adapter.snapshot) as snapshot:
            bpy.ops.underwhere.override(action='KEEP', selected=True)
            self.assertLessEqual(snapshot.call_count, 1)
        bpy.ops.object.mode_set(mode='OBJECT')
        revision = s.result_json
        report = workflow.read_report(s)
        steps = workflow.verify_copy_steps(bpy.context, s, report, revision)
        next(steps)
        next(steps)
        steps.close()
        self.assertFalse(workflow.CHECKING_COPIES)
        self.assertEqual(bpy.context.scene.frame_current, 1)
        shell.location.x = 4
        shell.keyframe_insert("location", frame=10)
        bpy.context.scene.frame_set(1)
        with self.assertRaises(RuntimeError):
            bpy.ops.underwhere.verified_copy()
        self.assertIn("STALE: sampled frame", s.status)
        self.assertFalse(workflow.BUSY)
        self.assertEqual(s.result_json, revision)
        self.assertEqual(bpy.context.scene.frame_current, 1)
        self.assertEqual(workflow.read_report(s)["outputs"], [])
