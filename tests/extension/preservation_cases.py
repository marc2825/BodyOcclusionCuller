"""Mesh data checks for generated export copies, using only synthetic geometry."""
from math import degrees, sqrt
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import bmesh
import bpy

import fixtures as fx
import underwhere
from underwhere import blender_adapter as adapter, preservation, workflow
from underwhere.core.contracts import output_plan


def _surface(name):
    # A repeating ridge, a free-standing edge and an isolated point. Cutting
    # the upper-left block changes the smooth fan at the ends of the cut.
    mesh = bpy.data.meshes.new(name)
    points = [(x / 8, y / 8, ((x - y) % 3) / 80) for y in range(5) for x in range(5)]
    points.extend([(1, 0, 0), (1, 1, 0), (1, 1, 1)])
    faces = [(a, a + 1, a + 6, a + 5) for a in range(20) if a % 5 != 4]
    mesh.from_pydata(points, [(25, 26)], faces, shade_flat=False)
    mesh.normals_split_custom_set([(0.3, -0.4, sqrt(0.75))] * len(mesh.loops))
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    return obj


def _decorate(obj):
    mesh = obj.data
    for name in ('Red', 'White'):
        mesh.materials.append(fx.material(name))
    for p in mesh.polygons:
        p.material_index = p.index // 2 % 2
    mesh.edges[-1].use_seam = True
    for name in ('Texture', 'Detail'):
        uv = mesh.uv_layers.new(name=name)
        for i, entry in enumerate(uv.data):
            entry.uv = (i / 80, (i + len(name)) / 90)
    mesh.uv_layers.active_index = 1
    for domain in ('POINT', 'EDGE', 'FACE', 'CORNER'):
        # Also exercise name collisions with the temporary bookkeeping layers.
        attr = mesh.attributes.new("uw_source_" + domain, 'INT', domain)
        for i, item in enumerate(attr.data):
            item.value = 1000 + i
    for domain, kind in [('POINT', 'FLOAT_COLOR'), ('CORNER', 'BYTE_COLOR')]:
        attr = mesh.color_attributes.new(kind, kind, domain)
        for i, item in enumerate(attr.data):
            item.color = (i / 90, 0.25, 0.1, 0.5)
    mesh.attributes.active = mesh.attributes['uw_source_FACE']

    obj.shape_key_add(name='Basis')
    lift = obj.shape_key_add(name='Lift', from_mix=False)
    reach = obj.shape_key_add(name='Reach', from_mix=False)
    reach.relative_key = lift
    for i in range(len(mesh.vertices)):
        lift.data[i].co.z += (i + 1) / 1000
        reach.data[i].co.x -= (i + 1) / 500
    lift.value, reach.value = 0.25, 0.5
    for name in ('Bone', 'DetailWeight'):
        group = obj.vertex_groups.new(name=name)
        for i in range(len(mesh.vertices)):
            group.add([i], (i + 1) / 30, 'REPLACE')
    obj.vertex_groups['DetailWeight'].lock_weight = True
    rig = bpy.data.objects.new('Rig', bpy.data.armatures.new('Rig'))
    bpy.context.collection.objects.link(rig)
    obj.modifiers.new("Rig", 'ARMATURE').object = rig


def _scene():
    fx.reset()
    s = bpy.context.scene.underwhere
    s.body = _surface("Patch")
    shell = fx.cube("Away", mat=fx.material())
    shell.location.z = -5
    s.occluders.add().object = shell
    bpy.context.view_layer.update()
    return s


class PreservationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        underwhere.register()

    @classmethod
    def tearDownClass(cls):
        underwhere.unregister()

    def test_custom_normals_after_vertex_cut(self):
        s = _scene()
        _decorate(s.body)
        bpy.context.view_layer.update()
        before = adapter.snapshot(bpy.context, s)[1]
        report = workflow.run_sync(bpy.context, s)
        report = dict(report, overrides={str(i): 'HIDE' for i in (0, 1, 4, 5)})
        output = adapter.apply_duplicate(bpy.context, s, report, deleted=True)
        copy = bpy.data.objects[output['object']]
        self.assertEqual(output['plan']['removed_vertices'], [0, 1, 5, 6])
        self._check_data(s.body, copy, {0, 1, 4, 5})
        self.assertEqual(adapter.snapshot(bpy.context, s)[1], before)

        # Confirm that this grid actually exhibits the fan-basis problem on
        # the tested Blender build. Future Blender versions may fix it upstream.
        if bpy.app.version == (5, 2, 3):
            raw = s.body.data.copy()
            bm = bmesh.new()
            try:
                bm.from_mesh(raw)
                bm.verts.ensure_lookup_table()
                bmesh.ops.delete(bm, geom=[bm.verts[i] for i in (0, 1, 5, 6)], context='VERTS')
                bm.to_mesh(raw)
                raw.update()
                self.assertAlmostEqual(self._max_angle(s.body.data, raw), 50.72, delta=0.1)
            finally:
                bm.free()
                bpy.data.meshes.remove(raw)

    @staticmethod
    def _max_angle(source, mesh):
        original = source.corner_normals
        mapping = mesh.attributes['uw_source_CORNER'].data
        return max(degrees(original[old.value - 1000].vector.angle(dst.vector))
                   for dst, old in zip(mesh.corner_normals, mapping))

    def _check_data(self, body, copy, removed):
        source, mesh = body.data, copy.data
        ids = {d: [entry.value - 1000 for entry in mesh.attributes['uw_source_' + d].data]
               for d in ('POINT', 'EDGE', 'FACE', 'CORNER')}
        self.assertEqual(set(ids['FACE']), set(range(16)) - removed)
        self.assertFalse(any(a.name.startswith("uw_source_") and '.' in a.name for a in mesh.attributes))
        self.assertEqual(mesh.attributes.active.name, 'uw_source_FACE')
        self.assertEqual(mesh.uv_layers.active.name, 'Detail')
        self.assertEqual(copy.modifiers['Rig'].object, body.modifiers['Rig'].object)
        self.assertTrue(copy.vertex_groups['DetailWeight'].lock_weight)
        self.assertNotEqual(source.shape_keys, mesh.shape_keys)
        self.assertEqual(mesh.shape_keys.key_blocks['Reach'].relative_key.name, 'Lift')
        self.assertEqual(ids['POINT'][-3:], [25, 26, 27])
        self.assertIn({25, 26}, [{ids['POINT'][v] for v in edge.vertices} for edge in mesh.edges])
        for i, old in enumerate(ids['POINT']):
            for key in source.shape_keys.key_blocks:
                other = mesh.shape_keys.key_blocks[key.name]
                self.assertEqual(other.value, key.value)
                self.assertEqual(tuple(other.data[i].co), tuple(key.data[old].co))
            for group in body.vertex_groups:
                self.assertEqual(group.weight(old), copy.vertex_groups[group.name].weight(i))
        for i, old in enumerate(ids['EDGE']):
            self.assertEqual(mesh.edges[i].use_seam, source.edges[old].use_seam)
            self.assertEqual(mesh.edges[i].use_edge_sharp, source.edges[old].use_edge_sharp)
        for i, old in enumerate(ids['FACE']):
            p, prev = mesh.polygons[i], source.polygons[old]
            self.assertEqual(p.use_smooth, prev.use_smooth)
            self.assertEqual(mesh.materials[p.material_index], source.materials[prev.material_index])
            self.assertEqual([ids['POINT'][v] for v in p.vertices], list(prev.vertices))
        for i, old in enumerate(ids['CORNER']):
            for uv in source.uv_layers:
                self.assertEqual(tuple(mesh.uv_layers[uv.name].data[i].uv), tuple(uv.data[old].uv))
        for attr in source.color_attributes:
            for i, old in enumerate(ids[attr.domain]):
                self.assertEqual(tuple(mesh.attributes[attr.name].data[i].color), tuple(attr.data[old].color))
        self.assertTrue(mesh.has_custom_normals)
        self.assertLess(self._max_angle(source, mesh), 0.1)

    def test_flat_faces_sharp_edges_and_no_custom_normals(self):
        _scene()
        mesh = fx.cube("Cube").data
        mesh.polygons[4].use_smooth = True
        for edge in mesh.edges:
            edge.use_edge_sharp = 0 not in edge.vertices
        out = mesh.copy()
        try:
            ids = preservation.delete_geometry(out, vertices=[0])
            self.assertFalse(out.has_custom_normals)
            self.assertEqual([e.use_edge_sharp for e in out.edges],
                             [mesh.edges[i].use_edge_sharp for i in ids['EDGE']])
            self.assertEqual([p.use_smooth for p in out.polygons],
                             [mesh.polygons[i].use_smooth for i in ids['FACE']])
        finally:
            bpy.data.meshes.remove(out)

    def test_changed_attribute_or_key_is_rejected(self):
        s = _scene()
        _decorate(s.body)
        for layer in ('BYTE_COLOR', 'Reach'):
            with self.subTest(layer=layer):
                mesh = s.body.data.copy()
                try:
                    if layer == 'Reach':
                        mesh.shape_keys.key_blocks[layer].data[-1].co.x += 1
                    else:
                        mesh.attributes[layer].data[-1].color = (1, 0, 0, 1)
                    with self.assertRaisesRegex(ValueError, layer):
                        preservation.delete_geometry(mesh, vertices=[0], source=s.body.data)
                finally:
                    bpy.data.meshes.remove(mesh)

    def test_missing_uv_layer_rejects_and_discards_the_copy(self):
        s = _scene()
        _decorate(s.body)
        report = workflow.run_sync(bpy.context, s)
        before = len(bpy.data.objects), len(bpy.data.meshes)
        delete = preservation._delete

        def damaged(mesh, *args, **kwargs):
            ids = delete(mesh, *args, **kwargs)
            mesh.uv_layers.remove(mesh.uv_layers['Detail'])
            return ids

        with patch.object(preservation, '_delete', damaged):
            with self.assertRaisesRegex(ValueError, 'Detail'):
                adapter.apply_duplicate(bpy.context, s, dict(report, overrides={'0': 'HIDE'}), deleted=True)
        self.assertEqual((len(bpy.data.objects), len(bpy.data.meshes)), before)
        self.assertIn('Detail', s.body.data.uv_layers)

    def test_multi_body_failure_rolls_back_all_parts(self):
        s = _scene()
        s.use_extra_bodies = True
        s.extra_bodies.add().object = _surface('Other')
        bpy.context.view_layer.update()
        report = workflow.run_sync(bpy.context, s)
        report = dict(report, overrides={'0': 'HIDE', '16': 'HIDE'})
        before = len(bpy.data.objects), len(bpy.data.meshes)
        with patch.object(preservation, '_verify_attributes',
                          side_effect=[None, ValueError("mismatch")]) as verify:
            with self.assertRaisesRegex(ValueError, 'mismatch'):
                adapter.apply_duplicate(bpy.context, s, report, deleted=True)
            self.assertEqual(verify.call_count, 2)
        self.assertEqual((len(bpy.data.objects), len(bpy.data.meshes)), before)
        self.assertEqual(len(s.body.data.polygons), 16)
        self.assertFalse(any(a.name.startswith('uw_source_') for a in s.body.data.attributes))

    def test_vertex_cut_refuses_attached_wire(self):
        mesh = bpy.data.meshes.new("WithWire")
        try:
            mesh.from_pydata([(0, 0, 0), (0, 1, 0), (1, 0, 0), (-1, 0, 0)],
                             [(0, 3)], [(0, 1, 2)])
            mesh.update()
            with self.assertRaisesRegex(ValueError, "wire edge"):
                preservation.delete_geometry(mesh, vertices=[0])
            self.assertEqual((len(mesh.vertices), len(mesh.edges), len(mesh.polygons)), (4, 4, 1))
        finally:
            bpy.data.meshes.remove(mesh)

    def test_empty_and_invalid_deletions(self):
        s = _scene()
        out = s.body.data.copy()
        try:
            self.assertEqual(list(preservation.delete_geometry(out, vertices=[])['FACE']), list(range(16)))
            for index in [-1, 28]:
                with self.assertRaisesRegex(ValueError, 'ID'):
                    preservation.delete_geometry(out, vertices=[index])
            ids = preservation.delete_geometry(out, vertices=range(25))
            self.assertFalse(out.polygons)
            self.assertEqual(list(ids['POINT']), [25, 26, 27])
            self.assertEqual(len(out.edges), 1)
        finally:
            bpy.data.meshes.remove(out)

    def test_face_cut_keeps_wire_endpoints(self):
        mesh = bpy.data.meshes.new("Pinned")
        mesh.from_pydata([(0, 0, 0), (1, 0, 0), (1, 1, 0), (-1, 0, 0), (0, 2, 0)],
                         [(0, 3)], [(0, 1, 2)])
        mesh.update()
        try:
            for args in ({}, {'vertices': [], 'faces': []}, {'faces': [-1]}, {'faces': [1]}):
                with self.assertRaisesRegex(ValueError, 'OUTPUT_PRESERVATION_FAILED'):
                    preservation.delete_geometry(mesh, **args)
            ids = preservation.delete_geometry(mesh, faces=[0])
            self.assertEqual(list(ids['POINT']), [0, 3, 4])
            self.assertEqual(tuple(mesh.edges[0].vertices), (0, 1))
            self.assertFalse(mesh.polygons)
        finally:
            bpy.data.meshes.remove(mesh)

    def test_exact_face_copy_removes_only_requested_polygons(self):
        s = _scene()
        _decorate(s.body)
        bpy.context.view_layer.update()
        before = adapter.snapshot(bpy.context, s)[1]
        report = workflow.run_sync(bpy.context, s)
        for removed in ({5}, {0, 1, 4, 5}, {0, 1, 4}):
            with self.subTest(removed=removed):
                choices = {str(i): 'HIDE' for i in removed}
                choices['6'] = 'KEEP'
                trial = dict(report, overrides=choices, output_mode='FACE')
                trial['output_plan'] = output_plan(trial)
                result = adapter.apply_duplicate(bpy.context, s, trial, deleted=True)
                self.assertEqual(result['plan']['hidden_faces'], sorted(removed))
                copy = bpy.data.objects[result['object']]
                self._check_data(s.body, copy, removed)
                self.assertEqual(adapter.snapshot(bpy.context, s)[1], before)

    def _reimport(self, obj, rig):
        bpy.ops.object.select_all(action='DESELECT')
        rig.select_set(True)
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        with TemporaryDirectory() as directory:
            path = str(Path(directory) / "sample.fbx")
            self.assertEqual(bpy.ops.export_scene.fbx(
                filepath=path, use_selection=True, use_mesh_modifiers=False, bake_anim=False,
                add_leaf_bones=False), {'FINISHED'})
            before = set(bpy.data.objects)
            self.assertEqual(bpy.ops.import_scene.fbx(filepath=path), {'FINISHED'})
        loaded = set(bpy.data.objects) - before
        target = next(item for item in loaded if item.type == 'MESH')
        skeleton = next(item for item in loaded if item.type == 'ARMATURE')
        self.assertIn('Bone', skeleton.data.bones)
        self.assertTrue(any(mod.type == 'ARMATURE' and mod.object == skeleton for mod in target.modifiers))
        return target

    def test_face_copy_fbx_against_unedited_control(self):
        s = _scene()
        body = s.body
        _decorate(body)
        rig = body.modifiers['Rig'].object
        rig.select_set(True)
        bpy.context.view_layer.objects.active = rig
        bpy.ops.object.mode_set(mode='EDIT')
        try:
            bone = rig.data.edit_bones.new('Bone')
            bone.head, bone.tail = (0, 0, 0), (0, 0, 1)
        finally:
            bpy.ops.object.mode_set(mode='OBJECT')
        bpy.context.view_layer.update()
        trial = dict(workflow.run_sync(bpy.context, s), overrides={'5': 'HIDE'}, output_mode='FACE')
        trial['output_plan'] = output_plan(trial)
        result = adapter.apply_duplicate(bpy.context, s, trial, deleted=True)
        copy = bpy.data.objects[result['object']]

        # This interior cut keeps all vertices. Compare the same surviving
        # vertex cycles in both round trips. FBX may omit custom ID layers.
        full, cut = self._reimport(body, rig), self._reimport(copy, rig)
        self.assertEqual(len(full.data.polygons), 16)
        self.assertEqual(len(cut.data.polygons), 15)
        self.assertEqual(len(cut.data.vertices), len(full.data.vertices))
        self.assertEqual(len(cut.data.uv_layers), 2)
        self.assertEqual(len(cut.data.materials), 2)
        self.assertTrue(full.data.has_custom_normals and cut.data.has_custom_normals)
        for i in range(len(cut.data.vertices)):
            self.assertAlmostEqual(full.vertex_groups['Bone'].weight(i), cut.vertex_groups['Bone'].weight(i))
            for name in ('Basis', 'Lift', 'Reach'):
                a, b = (o.data.shape_keys.key_blocks[name] for o in (full, cut))
                self.assertAlmostEqual(a.value, b.value)
                self.assertLess((a.data[i].co - b.data[i].co).length, 1e-6)
        control = {tuple(f.vertices): f for f in full.data.polygons}
        control.pop(tuple(body.data.polygons[5].vertices))
        self.assertEqual(set(control), {tuple(f.vertices) for f in cut.data.polygons})
        for face in cut.data.polygons:
            reference = control[tuple(face.vertices)]
            self.assertEqual(face.material_index, reference.material_index)
            for i, j in zip(face.loop_indices, reference.loop_indices):
                angle = cut.data.corner_normals[i].vector.angle(full.data.corner_normals[j].vector)
                self.assertLess(degrees(angle), 0.1)
                for layer in full.data.uv_layers:
                    self.assertLess((layer.data[j].uv - cut.data.uv_layers[layer.name].data[i].uv).length, 1e-6)
