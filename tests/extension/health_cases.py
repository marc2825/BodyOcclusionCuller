"""Current-frame inspection of generated meshes in a factory-startup Blender."""
import unittest
from unittest.mock import patch

import bpy
import bmesh

import fixtures as fx
import underwhere
from underwhere import blender_adapter as adapter, health, i18n, ui, workflow
from underwhere import health_ui
from underwhere.core.reports import shared_report


class BlenderHealth(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        underwhere.register()

    @classmethod
    def tearDownClass(cls):
        fx.reset()
        underwhere.unregister()

    def test_open_tube_and_reversed_normals(self):
        sides = list(fx.POLYGONS[2:])
        issues, loops = health.topology(fx.VERTICES, sides, 1e-5)
        self.assertEqual((issues, loops), ({"OPEN": [0, 1, 2, 3]}, 2))
        sides[0] = tuple(reversed(sides[0]))
        issues, loops = health.topology(fx.VERTICES, sides, 1e-5)
        self.assertEqual(loops, 2)
        self.assertEqual(issues["WINDING"], [0, 1, 3])
        issues, _ = health.topology(fx.VERTICES, [*fx.POLYGONS, fx.POLYGONS[0]], 1e-5)
        self.assertEqual(issues["DUPLICATE"], [0, 6])
        self.assertEqual(issues["NON_MANIFOLD"], [0, 2, 3, 4, 5, 6])

    def test_degenerate_warped_and_duplicate_disjoint_ids(self):
        verts = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (2, 0, 0), (0, 0, 0), (1, 1, .002)]
        issues, _ = health.topology(verts, [(0, 1, 3), (0, 4, 2), (0, 1, 5, 2)], .0001)
        self.assertEqual(issues["ZERO_AREA"], [0, 1])
        self.assertEqual(issues["COLLAPSED"], [1])
        self.assertEqual(issues["WARPED_QUAD"], [2])
        issues, loops = health.topology(verts[:3]*2, [(0, 1, 2), (5, 4, 3)], .0001)
        self.assertEqual(issues["DUPLICATE"], [0, 1])
        self.assertEqual(loops, 2)

    def test_vertex_join_and_nonadjacent_intersections(self):
        issues, loops = health.topology(fx.VERTICES, [(0, 1, 2), (0, 4, 5)], 1e-5)
        self.assertEqual(loops, 0)
        self.assertEqual(issues["SPLIT_FAN"], [0, 1])
        self.assertEqual(issues["BRANCHED_BOUNDARY"], [0, 1])
        _, _, s = fx.setup()
        s.body = fx.mesh("Cross", [(0, 0, 0), (.3, 0, 0), (0, .3, 0),
                                   (.1, .1, -.2), (.1, .1, .2), (.3, .1, .2)], [(0, 1, 2), (3, 4, 5)])
        bpy.context.view_layer.update()
        state, _ = adapter.snapshot(bpy.context, s)
        rows = health.inspect(state)["items"]
        self.assertEqual([r["faces"] for r in rows if r["kind"] == 'SELF_HIT'], [[0, 1]])
        self.assertFalse(health.inspect(state, max_pairs=0)["complete"])

    def test_diagnostic_does_not_change_output_select_clothing(self):
        body, shell, s = fx.setup("tube")
        before = workflow.run_sync(bpy.context, s)
        snapshot = adapter.snapshot(bpy.context, s)[1]
        self.assertEqual(bpy.ops.underwhere.health(), {'FINISHED'})
        after = workflow.read_report(s)
        self.assertEqual(before["output_plan"], after["output_plan"])
        self.assertEqual(before["faces"], after["faces"])
        self.assertEqual(adapter.snapshot(bpy.context, s)[1], snapshot)
        self.assertNotIn('health_checks', shared_report(after))
        items = after['health_checks']['items']
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["loops"], 2)
        self.assertEqual(items[0]["name"], shell.name)
        with self.assertRaises(RuntimeError):
            bpy.ops.underwhere.locate_health(item=0, revision="old")
        self.assertEqual(bpy.context.active_object, body)
        self.assertEqual(bpy.ops.underwhere.locate_health(item=0, revision=s.result_json), {'FINISHED'})
        self.assertEqual(bpy.context.edit_object, shell)
        self.assertEqual(len([f for f in bmesh.from_edit_mesh(shell.data).faces if f.select]), 4)
        bpy.ops.object.mode_set(mode='OBJECT')
        self.assertEqual(adapter.snapshot(bpy.context, s)[1], snapshot)
        shell.data.vertices[0].co.x += .001
        bpy.context.view_layer.update()
        with self.assertRaises(RuntimeError):
            bpy.ops.underwhere.locate_health(item=0, revision=s.result_json)
        self.assertEqual(bpy.context.mode, 'OBJECT')

    def test_multipart_local_face_mapping(self):
        body, _, s = fx.setup()
        extra = fx.cube("Part", .1, fx.POLYGONS[2:])
        extra.location.x = .4
        s.use_extra_bodies = True
        s.extra_bodies.add().object = extra
        bpy.context.view_layer.update()
        workflow.run_sync(bpy.context, s)
        bpy.ops.underwhere.health()
        items = workflow.read_report(s)['health_checks']['items']
        self.assertEqual([(i["name"], i["faces"]) for i in items], [(extra.name, [0, 1, 2, 3])])
        bpy.ops.underwhere.locate_health(item=0, revision=s.result_json)
        self.assertEqual([sum(f.select for f in bmesh.from_edit_mesh(o.data).faces)
                          for o in (body, extra)], [0, 4])
        bpy.ops.object.mode_set(mode='OBJECT')

    def test_solidify_indices_and_failure_recovery(self):
        body, shell, s = fx.setup("tube")
        solidify = shell.modifiers.new("Thickness", 'SOLIDIFY')
        solidify.thickness = .01
        shell.location.x = 1
        bpy.context.view_layer.update()
        workflow.run_sync(bpy.context, s)
        old = s.result_json
        with patch.object(health, 'inspect', side_effect=RuntimeError('diagnostic failure')):
            with self.assertRaises(RuntimeError):
                bpy.ops.underwhere.health()
        self.assertEqual(s.result_json, old)
        bpy.ops.underwhere.health()
        items = workflow.read_report(s)['health_checks']['items']
        hit = next(item for item in items if item['kind'] == 'CLOTH_HIT' and item['name'] == shell.name)
        self.assertEqual(hit['surface'], 'AFTER_SOLIDIFY')
        self.assertIn("focus", hit)
        self.assertTrue(any(i['kind'] == 'OPEN' and i['surface'] == 'BEFORE_SOLIDIFY' for i in items))
        self.assertTrue(any(i['kind'] == 'CLOTH_HIT' and i['name'] == body.name for i in items))
        self.assertTrue(solidify.show_render and solidify.show_viewport)
        self.assertTrue(set(health_ui.LABELS.values()) <= i18n.JA.keys())

    def test_opening_order_and_budget(self):
        from underwhere import analysis
        for count in (0, 1, 64, 65, 512):
            mesh = dict(name="Triangles", vertices=[(x, y, z) for x in range(count)
                        for y, z in ((0, 0), (1, 0), (0, 1))],
                        polygons=[(i, i+1, i+2) for i in range(0, count*3, 3)])
            targets, issues = analysis.opening_targets([mesh])
            self.assertEqual([point.x for point in targets], list(range(min(count, 64))))
            self.assertEqual(bool(issues), count > 64)
            if issues:
                self.assertEqual(issues[0]["reason_codes"], ["OPENING_BUDGET_EXCEEDED"])
