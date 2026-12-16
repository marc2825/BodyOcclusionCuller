"""Generated armatures and small meshes for isolated pose checks."""
import math
import unittest
from unittest.mock import patch

import bpy
from mathutils import Vector

import fixtures as fx
import underwhere
from underwhere import blender_adapter as adapter, workflow, poses, poses_ui, i18n
from underwhere.core.reports import shared_report


def skeleton():
    armature = bpy.data.armatures.new("Rig")
    rig = bpy.data.objects.new("Rig", armature)
    context = bpy.context
    context.scene.collection.objects.link(rig)
    context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')

    def bone(name, start, end, parent=None, roll=0.0):
        b = armature.edit_bones.new(name)
        b.head, b.tail = start, end
        b.roll = roll
        b.parent = parent
        return b

    try:
        root = bone("Hips", (0, 0, -.1), (0, 0, 0))
        spine = bone("Spine", (0, 0, 0), (0, 0, .6), root, .57)
        for side, x in (("L", 1), ("R", -1)):
            upper = bone("UpperArm." + side, (.2*x, 0, .6), (.5*x, 0, .6), spine, 1.05*x)
            bone("Forearm." + side, (.5*x, 0, .6), (.8*x, 0, .6), upper, 1.6)
            leg = bone("Thigh." + side, (.1*x, 0, 0), (.1*x, 0, -.4), root, -.35)
            bone("Shin." + side, (.1*x, 0, -.4), (.1*x, 0, -.8), leg, 2.1)
    finally:
        bpy.ops.object.mode_set(mode='OBJECT')
    return rig


def bind(obj, rig, group):
    obj.vertex_groups.new(name=group).add(list(range(len(obj.data.vertices))), 1.0, 'REPLACE')
    mod = obj.modifiers.new("Rig", 'ARMATURE')
    mod.object = rig


def model(extra=False, animated=False):
    fx.reset()
    context = bpy.context
    rig = skeleton()
    body = fx.cube("Body", .02)
    body.location = (.7, 0, .6)
    bind(body, rig, "Forearm.L")
    shell = fx.cube("Sleeve", .08, mat=fx.material())
    shell.location = (.7, 0, .6)
    bind(shell, rig, "Hips")
    s = context.scene.underwhere
    s.body = body
    s.occluders.add().object = shell
    if extra:
        second = fx.cube("Part", .015)
        second.location = (.72, 0, .61)
        bind(second, rig, "Hips")
        s.use_extra_bodies = True
        s.extra_bodies.add().object = second
    if animated:
        upper = rig.pose.bones["UpperArm.L"]
        upper.rotation_mode = 'XYZ'
        upper.keyframe_insert(data_path="rotation_euler", frame=1)
        upper.rotation_euler.x = .005
        upper.keyframe_insert(data_path="rotation_euler", frame=20)
        context.scene.frame_set(1, subframe=.25)
        s.scope, s.frames = 'EXPLICIT_FRAMES', "5, 10"
    s.poses.level = 'NORMAL'
    s.poses.preset = 'ALL'
    for role in poses.ROLES:
        setattr(s.poses, role, "")
    rig.select_set(False)
    body.select_set(True)
    context.view_layer.objects.active = body
    context.view_layer.update()
    workflow.run_sync(context, s)
    bpy.ops.underwhere.map_pose()
    return rig, body, shell, s


def snapshot(s):
    context = bpy.context
    return (adapter.snapshot(context, s)[1], context.mode,
            context.scene.frame_current, context.scene.frame_subframe,
            context.active_object.name, sorted(obj.name for obj in context.selected_objects),
            *[sorted((obj.name, obj.users) for obj in collection)
              for collection in (bpy.data.objects, bpy.data.meshes, bpy.data.armatures, bpy.data.shape_keys,
                                 bpy.data.actions, bpy.data.materials)])


class PoseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        underwhere.register()

    @classmethod
    def tearDownClass(cls):
        underwhere.unregister()

    def test_map_and_test_both_sets_preserve_existing_frames_action_and_parts(self):
        rig, body, _, s = model(extra=True, animated=True)
        before = snapshot(s)
        source = workflow.read_report(s)
        self.assertEqual(len(source["sampled_states"]), 3)
        self.assertEqual(len(source["output_plan"]["hidden_faces"]), 12)
        self.assertEqual(s.poses.forearm_l, "Forearm.L")
        action = rig.animation_data.action
        for level in ('NORMAL', 'STRESS'):
            s.poses.level = level
            self.assertEqual(bpy.ops.underwhere.test_poses(), {'FINISHED'})
            report = workflow.read_report(s)
            self.assertEqual(report["output_plan"], source["output_plan"])
            self.assertEqual(report["faces"], source["faces"])
            self.assertEqual(report["sampled_states"], source["sampled_states"])
            self.assertNotIn("fixed_pose_checks", shared_report(report))
            self.assertEqual(rig.animation_data.action, action)
            rows = report["fixed_pose_checks"]["rows"]
            self.assertEqual([r["pose"] for r in rows], list(poses.PRESETS))
            self.assertEqual(rows[0]["visible"], list(range(6)))
            self.assertEqual(rows[0]["unsure"], [])
            self.assertEqual(next(r for r in rows if r["pose"] == "LIFT_L")["visible"], [])
            self.assertEqual(before, snapshot(s))


    def test_ambiguity_manual_mapping_and_wrong_roles(self):
        from types import SimpleNamespace
        guesses = poses.suggest([SimpleNamespace(name=n) for n in
                                 ("UpperArm.L", "LeftArm", "右腕", "mixamorig:LeftForeArm", "RightLeg")])
        self.assertNotIn("arm_l", guesses)
        self.assertEqual(guesses["arm_r"], "右腕")
        self.assertEqual(guesses["forearm_l"], "mixamorig:LeftForeArm")
        self.assertEqual(guesses["shin_r"], "RightLeg")
        rig, _, _, s = model()
        rig.data.bones["UpperArm.L"].name = "Wing"
        s.poses.arm_l = ""
        workflow.run_sync(bpy.context, s)
        bpy.ops.underwhere.map_pose()
        self.assertFalse(s.poses.arm_l)
        with self.assertRaises(adapter.InputError) as exc:
            poses.prepare(bpy.context)
        self.assertEqual(str(exc.exception), poses.MAPPING)
        s.poses.arm_l = "Wing"
        bpy.ops.underwhere.map_pose()
        self.assertEqual(s.poses.arm_l, "Wing")
        s.poses.preset = 'RAISE'
        self.assertEqual(bpy.ops.underwhere.test_poses(), {'FINISHED'})
        s.poses.arm_l, s.poses.arm_r = s.poses.arm_r, s.poses.arm_l
        with self.assertRaises(adapter.InputError) as exc:
            poses.prepare(bpy.context)
        self.assertEqual(str(exc.exception), poses.HIERARCHY)
        s.poses.arm_l = s.poses.arm_r
        with self.assertRaises(adapter.InputError) as exc:
            poses.prepare(bpy.context)
        self.assertEqual(str(exc.exception), poses.MAPPING)

    def test_replay_select_and_stale_plan(self):
        _, body, _, s = model()
        s.poses.preset = 'RAISE'
        original = adapter.snapshot(bpy.context, s)[1]
        bpy.ops.underwhere.test_poses()
        row = workflow.read_report(s)["fixed_pose_checks"]["rows"][0]
        self.assertEqual(len(row["visible"]), 6)
        self.assertEqual(bpy.ops.underwhere.pose_result(action='SHOW', pose='RAISE'), {'FINISHED'})
        copy = adapter.current_preview(bpy.context.scene)
        self.assertEqual(copy["underwhere_pose"], "RAISE")
        self.assertTrue(copy.hide_render)
        self.assertGreater(min(v.co.z for v in copy.data.vertices), .7)
        self.assertEqual(adapter.snapshot(bpy.context, s)[1], original)
        self.assertEqual(bpy.ops.underwhere.pose_result(action='VISIBLE', pose='RAISE'), {'FINISHED'})
        self.assertEqual(bpy.context.mode, 'EDIT_MESH')
        bpy.ops.object.mode_set(mode='OBJECT')
        self.assertEqual(sum(p.select for p in body.data.polygons), 6)
        s.poses.level = 'STRESS'
        with self.assertRaises(adapter.InputError):
            poses.replay(bpy.context, "RAISE")
        s.poses.level = 'NORMAL'
        s.face_index = 0
        bpy.ops.underwhere.override(action='KEEP', selected=False)
        with self.assertRaises(adapter.InputError):
            poses.replay(bpy.context, "RAISE")
        bpy.ops.underwhere.test_poses()
        self.assertEqual(workflow.read_report(s)["fixed_pose_checks"]["rows"][0]["visible"], [1, 2, 3, 4, 5])

    def test_rotated_scaled_parent_nla_and_static_shape_keys(self):
        rig, body, shell, s = model(animated=True)
        for obj in (body, shell):
            obj.parent = rig
        rig.rotation_euler = (.35, -.64, .28)
        rig.scale = (.75,) * 3
        body.shape_key_add(name='Basis')
        key = body.shape_key_add(name='Detail')
        key.data[0].co.z += .004
        key.value = .3
        action = rig.animation_data.action
        rig.animation_data.action = None
        track = rig.animation_data.nla_tracks.new()
        track.strips.new('Idle', 1, action)
        bpy.context.scene.frame_set(1, subframe=.25)
        s.poses.preset = "REACH"
        workflow.run_sync(bpy.context, s)
        original = snapshot(s)
        self.assertEqual(bpy.ops.underwhere.test_poses(), {'FINISHED'})
        self.assertEqual(len(workflow.read_report(s)["fixed_pose_checks"]["rows"][0]["visible"]), 6)
        self.assertEqual(track.strips[0].action, action)
        self.assertEqual(snapshot(s), original)
        self.assertAlmostEqual(key.value, .3)

    def test_unsupported_and_edit_mode_refusals(self):
        rig, body, shell, s = model()
        revision = s.result_json
        bpy.ops.object.mode_set(mode='EDIT')
        with self.assertRaises(adapter.InputError):
            poses.prepare(bpy.context)
        self.assertEqual(bpy.context.mode, 'EDIT_MESH')
        bpy.ops.object.mode_set(mode='OBJECT')
        constraint = rig.pose.bones["UpperArm.L"].constraints.new(type='LIMIT_ROTATION')
        with self.assertRaises(adapter.InputError) as exc:
            poses.prepare(bpy.context)
        self.assertEqual(str(exc.exception), poses.DYNAMIC)
        rig.pose.bones["UpperArm.L"].constraints.remove(constraint)
        body.driver_add("location", 0)
        with self.assertRaises(adapter.InputError) as exc:
            poses.prepare(bpy.context)
        self.assertEqual(str(exc.exception), poses.DYNAMIC)
        body.driver_remove("location", 0)
        rig.scale.x = -1
        bpy.context.view_layer.update()
        with self.assertRaises(adapter.InputError) as exc:
            poses.prepare(bpy.context)
        self.assertEqual(str(exc.exception), poses.TRANSFORM)
        rig.scale.x = 1
        bpy.context.view_layer.update()
        shell.modifiers[0].object = None
        with self.assertRaises(adapter.InputError) as exc:
            poses.prepare(bpy.context)
        self.assertEqual(str(exc.exception), poses.RIG)
        self.assertEqual(revision, s.result_json)

    def test_close_cancel_error_and_changed_frame(self):
        _, _, _, s = model(animated=True)
        before, revision = snapshot(s), s.result_json
        report, stamp = poses.prepare(bpy.context)
        gen = poses.inspect_steps(bpy.context, report, stamp)
        next(gen)
        self.assertEqual(before, snapshot(s))
        gen.close()
        self.assertEqual(before, snapshot(s))
        with patch.object(poses, "_apply", side_effect=RuntimeError("synthetic failure")):
            with self.assertRaises(RuntimeError):
                bpy.ops.underwhere.test_poses()
        self.assertEqual(before, snapshot(s))
        self.assertEqual(revision, s.result_json)
        self.assertNotIn(workflow.scene_key(bpy.context.scene), workflow.BUSY)
        self.assertNotIn(workflow.scene_key(bpy.context.scene), workflow.MODAL_OWNERS)

        gen = poses.inspect_steps(bpy.context, report, stamp)
        next(gen)
        s.poses.level = 'STRESS'
        with self.assertRaises(adapter.InputError):
            list(gen)
        self.assertEqual(before, snapshot(s))
        self.assertEqual(revision, s.result_json)
        s.poses.level = 'NORMAL'
        s.poses.preset = 'RAISE'
        bpy.ops.underwhere.test_poses()
        body = s.body
        body.keyframe_insert(data_path="location", frame=1)
        body.keyframe_insert(data_path="location", frame=2)
        body.location.x += 2
        body.keyframe_insert(data_path="location", frame=10)
        bpy.context.scene.frame_set(1, subframe=.25)
        with self.assertRaises(adapter.InputError):
            poses.replay(bpy.context, 'RAISE')
        self.assertEqual((bpy.context.scene.frame_current, bpy.context.scene.frame_subframe), (1, .25))

    def test_bilingual_fields_and_results(self):
        import re
        for key, value in poses_ui.JA.items():
            self.assertEqual(re.findall(r"{(\w+)}", key), re.findall(r"{(\w+)}", value), key)
        for name in [*poses.PRESETS.values(), *poses.ROLES.values(), "Fixed pose checks"]:
            self.assertIn((i18n.CTX, name), i18n.translations()["ja_JP"])
        _, _, _, s = model()
        s.poses.preset = 'REACH'
        bpy.ops.underwhere.test_poses()
        from types import SimpleNamespace
        calls = []

        class Layout:
            def label(self, text='', **kwargs):
                calls.append(text)

            def row(self, **kwargs):
                return self

            def box(self):
                return self

            def operator(self, name, **kwargs):
                calls.append(name)
                return SimpleNamespace()

            def prop(self, data, name, **kwargs):
                assert name in data.bl_rna.properties

            def prop_search(self, data, name, search_data, search_name, **kwargs):
                assert name in data.bl_rna.properties and search_name in search_data.bl_rna.properties

        pref = bpy.context.preferences.view
        languages = (pref.language, pref.use_translate_interface)
        try:
            for language in ('en_US', 'ja_JP'):
                pref.language, pref.use_translate_interface = language, True
                calls.clear()
                poses_ui.draw(Layout(), bpy.context, workflow.read_report(s))
                self.assertIn("underwhere.pose_result", calls)
                self.assertIn("腕を前に伸ばす" if language == 'ja_JP' else "Reach forward", calls)
        finally:
            pref.language, pref.use_translate_interface = languages


    def test_manual_unsure_and_pose_replay_refuse_changed_bones(self):
        rig, _, shell, s = model()
        shell.data.materials[0].node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = .5
        bpy.context.view_layer.update()
        workflow.run_sync(bpy.context, s)
        with self.assertRaises(adapter.InputError) as exc:
            poses.prepare(bpy.context)
        self.assertEqual(str(exc.exception), poses.NO_HIDES)
        from underwhere.ui import select_body_faces
        select_body_faces(bpy.context, s, list(range(6)))
        bpy.ops.underwhere.override(action='HIDE', review_only=True)
        bpy.ops.object.mode_set(mode='OBJECT')
        s.poses.preset = 'LIFT_L'
        bpy.ops.underwhere.test_poses()
        row = workflow.read_report(s)["fixed_pose_checks"]["rows"][0]
        self.assertEqual(row["unsure"], list(range(6)))
        self.assertEqual(row["visible"], [])
        self.assertEqual(bpy.ops.underwhere.pose_result(action='UNSURE', pose='LIFT_L'), {'FINISHED'})
        bpy.ops.object.mode_set(mode='OBJECT')
        rig.data.bones["Forearm.L"].use_deform = False
        bpy.context.view_layer.update()
        with self.assertRaises(adapter.InputError):
            poses.replay(bpy.context, 'LIFT_L')

    def test_basis_rotation_checks_directions_and_handles_skinned_cloth(self):
        rig, body, shell, s = model()
        shell.vertex_groups[0].name = "Forearm.L"
        bpy.context.view_layer.update()
        workflow.run_sync(bpy.context, s)
        axes = poses._frame(rig, poses._mapping(s))
        for level, angle in (("NORMAL", 35), ("STRESS", 75)):
            s.poses.level, s.poses.preset = level, 'RAISE'
            report, stamp = poses.prepare(bpy.context)
            state = poses.pose_snapshot(bpy.context, report, stamp, 'RAISE')
            average = sum((Vector(v) for v in state["body"]["vertices"]), Vector()) / 8
            expected = Vector((.2, 0, .6)) + .5 * (
                math.cos(math.radians(angle)) * axes[0] + math.sin(math.radians(angle)) * axes[2])
            self.assertLess((average - expected).length, 1e-5)
            bpy.ops.underwhere.test_poses()
            row = workflow.read_report(s)["fixed_pose_checks"]["rows"][0]
            self.assertEqual(row["visible"], [])
            self.assertEqual(row["unsure"], [])
            self.assertGreater(row["rays"], 0)

    def test_missing_rig_audit_and_unweighted_mesh_are_rejected(self):
        body, _, s = fx.setup()
        workflow.run_sync(bpy.context, s)
        with self.assertRaises(adapter.InputError) as exc:
            poses.prepare(bpy.context)
        self.assertEqual(str(exc.exception), poses.RIG)
        fx.mask(body)
        with self.assertRaises(adapter.InputError) as exc:
            poses.prepare(bpy.context)
        self.assertEqual(str(exc.exception), poses.GENERATE)
        _, body, _, s = model()
        body.vertex_groups[0].remove(list(range(8)))
        with self.assertRaises(adapter.InputError) as exc:
            poses.prepare(bpy.context)
        self.assertEqual(str(exc.exception), poses.DEFORM)

    def test_stale_animated_channel_preserves_unkeyed_edits(self):
        rig, _, _, s = model(animated=True)
        s.poses.preset = 'REACH'
        report, stamp = poses.prepare(bpy.context)
        gen = poses.inspect_steps(bpy.context, report, stamp)
        next(gen)
        channel = rig.pose.bones['UpperArm.L'].rotation_euler
        channel.x = 1.2
        bpy.context.view_layer.update()
        with self.assertRaises(adapter.InputError):
            list(gen)
        self.assertAlmostEqual(channel.x, 1.2)
        with self.assertRaises(adapter.InputError):
            poses.prepare(bpy.context)
        self.assertAlmostEqual(channel.x, 1.2)
        self.assertEqual((bpy.context.scene.frame_current, bpy.context.scene.frame_subframe), (1, .25))
