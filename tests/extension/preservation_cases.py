"""Mesh data checks for generated export copies, using only synthetic geometry."""
from math import degrees, sqrt
import unittest
from unittest.mock import patch

import bmesh
import bpy

import fixtures as fx
import underwhere
from underwhere import blender_adapter as adapter, preservation, workflow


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
