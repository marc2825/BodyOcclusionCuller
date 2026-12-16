"""Region grouping, representative pose and guarded batch edits."""
from copy import deepcopy
import json
import unittest

import bmesh
import bpy
import fixtures as fx
import underwhere
from underwhere import blender_adapter as adapter, i18n, regions, ui, workflow
from underwhere import regions_ui
from underwhere.core.contracts import KEEP, REVIEW, UNSAFE, output_plan
from underwhere.core.reports import shared_report


def _patch():
    polygons = [(v, v+1, v+6, v+5) for y in range(4) for v in range(y*5, y*5+4)]
    points = [(x*.04, y*.04, 0) for y in range(5) for x in range(5)]
    data = {
        "input": {"mode": "GENERATE", "settings": {"metres_per_world_unit": 1.0},
                  "body_parts": [{"name": "Body", "face_offset": 0, "face_count": 16}]},
        "faces": [{"face": i, "area": .0016, "triangles": 2, "verdict": KEEP, "finding": "",
                   "reason_codes": ["EXPOSURE_WITNESS"], "witness": None} for i in range(16)],
        "existing_mask": {"hidden_faces": []}, "overrides": {},
        "source_polygons": polygons, "preview_vertices": points,
        "sampled_states": [{"frame": 1, "subframe": 0.0}, {"frame": 7, "subframe": .1}],
        "region_evidence": {},
    }
    data["output_plan"] = output_plan(data)
    return data


class RegionRules(unittest.TestCase):
    def test_point_contact_state_material_and_cause_boundaries(self):
        r = _patch()
        for number in (0, 1):
            current = _patch()
            for group, reason, slot in (([0, 1, 4, 5], "SURFACE_INTERSECTION", 0),
                                        ([10, 11, 14, 15], "SURFACE_INTERSECTION", 0),
                                        ([2, 3], "CONTACT_OR_DEPTH_TIE", 0),
                                        ([8, 12], "SURFACE_INTERSECTION", 0),
                                        ([9, 13], "SURFACE_INTERSECTION", 1)):
                if (group[0] in {8, 9}) != bool(number):
                    continue
                for i in group:
                    current["faces"][i].update(verdict=REVIEW, reason_codes=[reason],
                                              region_sources=[("Sleeve", slot)])
                    r["faces"][i].update(verdict=REVIEW, reason_codes=[reason])
            regions.capture_state(r["region_evidence"], current, number)
        items = regions.build(r)
        self.assertEqual([item["faces"] for item in items],
                         [[0, 1, 4, 5], [10, 11, 14, 15], [8, 12], [9, 13], [2, 3]])
        self.assertEqual([item["state"] for item in items], [0, 0, 1, 1, 0])
        self.assertAlmostEqual(items[0]["area_cm2"], 64)
        self.assertEqual(items[3]["sources"], [("Sleeve", 1)])
        self.assertEqual(items[1]["representative"], 10)

    def test_nonmanifold_edge_and_missing_evidence(self):
        # The third, fully visible face must still prevent the first two from joining.
        polygons = [(0, 1, 2), (1, 0, 3), (0, 1, 4)]
        self.assertEqual(list(regions._components(polygons, {0: 'A', 1: 'A'})), [[0], [1]])
        r = _patch()
        for i in [0, 1]:
            r['faces'][i].update(verdict=REVIEW, reason_codes=['CONTACT_OR_DEPTH_TIE'])
        regions.capture_state(r['region_evidence'], r, 0)
        self.assertEqual([x['faces'] for x in regions.build(r)], [[0], [1]])

    def test_representative_uses_largest_affected_pose(self):
        r = _patch()
        for i in [0, 1, 2]:
            r['faces'][i].update(verdict=REVIEW, reason_codes=['MISSING_MATERIAL'])
        for n in [0, 1]:
            current = deepcopy(r)
            for i in [0, 1, 2]:
                current['faces'][i].update(area=1+n, region_sources=[("Sleeve", 0)])
            current['faces'][0]['witness'] = dict(frame=n+1)
            regions.capture_state(r['region_evidence'], current, n)
        only, = regions.build(r)
        self.assertEqual((only['state'], only['representative'], only['witness']), (1, 0, {"frame": 2}))


class BlenderRegions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        underwhere.register()

    @classmethod
    def tearDownClass(cls):
        fx.reset()
        underwhere.unregister()

    def setUp(self):
        s = bpy.context.scene.underwhere
        s.override_review_only = True
        s.region_index = 1

    @staticmethod
    def _args(s):
        return dict(index=s.region_index-1, revision=s.result_json)

    def test_region_selection_and_all_choices(self):
        body, cloth, s = fx.setup(alpha=.4)
        workflow.run_sync(bpy.context, s)
        old = workflow.read_report(s)
        region, = old['regions']
        self.assertEqual(region['sources'], [(cloth.name, 0)])
        self.assertEqual(region['faces'], list(range(6)))
        self.assertNotIn("region_sources", old['faces'][0])
        self.assertNotIn("regions", shared_report(old))
        self.assertNotIn("region_evidence", shared_report(old))
        json.dumps(old, allow_nan=False)
        self.assertTrue(set(regions_ui.JA) <= i18n.JA.keys())
        snapshot = adapter.snapshot(bpy.context, s)[1]
        for action, count in [('HIDE', 6), ('RESET', 0), ('KEEP', 0)]:
            choose = 'MARKED' if action == 'RESET' else 'SELECT'
            bpy.ops.underwhere.region(action=choose, **self._args(s))
            chosen = {f.index for f in bmesh.from_edit_mesh(body.data).faces if f.select}
            self.assertEqual(chosen, set(range(6)))
            expected = regions_ui._preview(workflow.read_report(s), chosen, action)
            result = bpy.ops.underwhere.region_choice(action=action, **self._args(s))
            self.assertEqual(result, {'FINISHED'})
            new = workflow.read_report(s)
            self.assertEqual(new['output_plan'], expected)
            self.assertEqual(new['output_plan']['hidden_polygon_count'], count)
            self.assertEqual(new['faces'], old['faces'])
            self.assertEqual(new['output_verification']['plan_digest'], adapter.digest(expected))
        bpy.ops.object.mode_set(mode='OBJECT')
        self.assertEqual(adapter.snapshot(bpy.context, s)[1], snapshot)

    def test_selection_mismatch_stale_button_and_earlier_choices(self):
        body, _, s = fx.setup(alpha=.3)
        workflow.run_sync(bpy.context, s)
        prior = self._args(s)
        s.face_index = 0
        bpy.ops.underwhere.override(selected=False, action='KEEP')
        with self.assertRaises(RuntimeError):
            bpy.ops.underwhere.region(action='SELECT', **prior)
        bpy.ops.underwhere.region(action='SELECT', **self._args(s))
        self.assertEqual({f.index for f in bmesh.from_edit_mesh(body.data).faces if f.select},
                         {1, 2, 3, 4, 5})
        bpy.ops.mesh.select_all(action='SELECT')
        with self.assertRaises(RuntimeError):
            bpy.ops.underwhere.region_choice(action='HIDE', **self._args(s))
        self.assertEqual(workflow.read_report(s)['overrides'], {"0": "KEEP"})
        bpy.ops.underwhere.region(action='SELECT', **self._args(s))
        bpy.ops.underwhere.region_choice(action='HIDE', **self._args(s))
        self.assertEqual(workflow.read_report(s)['overrides']['0'], 'KEEP')
        self.assertEqual(workflow.read_report(s)['output_plan']['hidden_polygon_count'], 5)

    def test_intersection_in_another_frame_is_not_the_visibility_ray(self):
        _, cloth, s = fx.setup()
        s.scope, s.frames = 'EXPLICIT_FRAMES', '9'
        cloth.location.x = 3
        cloth.keyframe_insert('location', frame=1)
        cloth.location.x = 1
        cloth.keyframe_insert('location', frame=9)
        bpy.context.scene.frame_set(1)
        workflow.run_sync(bpy.context, s)
        report = workflow.read_report(s)
        region = report['regions'][0]
        self.assertEqual(region['state'], 1)
        self.assertEqual(region['sources'], [(cloth.name, 0)])
        self.assertIsNone(region['witness'])
        self.assertEqual(region['verdict'], KEEP)
        self.assertIn('SURFACE_INTERSECTION', region['reasons'])
        with bpy.context.temp_override(area=next(a for a in bpy.context.screen.areas if a.type == 'VIEW_3D')):
            bpy.ops.underwhere.region(action='VIEW', **self._args(s))
            self.assertEqual(bpy.context.scene.frame_current, 9)
            bpy.ops.underwhere.region(action='BACK', **self._args(s))
            self.assertEqual(bpy.context.scene.frame_current, 1)
        bpy.ops.underwhere.region(action='SELECT', **self._args(s))
        with self.assertRaises(RuntimeError):
            bpy.ops.underwhere.region_choice(action='HIDE', **self._args(s))
        self.assertEqual(workflow.read_report(s)["overrides"], {})

    def test_mask_issue_and_manual_residual(self):
        body, _, s = fx.setup("tube")
        fx.mask(body)
        workflow.run_sync(bpy.context, s)
        issue, = workflow.read_report(s)["regions"]
        self.assertEqual(issue['finding'], UNSAFE)
        self.assertEqual(issue['priority'], 0)
        self.assertTrue(issue['witness'])
        s.face_index = 0
        bpy.ops.underwhere.override(selected=False, action='HIDE')
        regions_now = workflow.read_report(s)["regions"]
        missed = [r for r in regions_now if r["unrealized"]]
        self.assertEqual([r["faces"] for r in missed], [[0]])
        self.assertEqual(missed[0]["chosen"], 1)

    def test_multi_part_no_merge_across_objects(self):
        body, _, s = fx.setup(alpha=.3)
        other = fx.cube("Other", .1)
        other.location.x = .3
        s.use_extra_bodies = True
        s.extra_bodies.add().object = other
        bpy.context.view_layer.update()
        workflow.run_sync(bpy.context, s)
        items = workflow.read_report(s)['regions']
        self.assertEqual({item['part'] for item in items}, {body.name, other.name})
        s.region_index = 1 + next(i for i, r in enumerate(items) if r['part'] == other.name)
        bpy.ops.underwhere.region(action='SELECT', **self._args(s))
        bpy.ops.underwhere.region_choice(action='HIDE', **self._args(s))
        self.assertEqual(workflow.read_report(s)['output_plan']['hidden_faces'], list(range(6, 12)))
