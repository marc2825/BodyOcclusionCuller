"""Delete on a disposable mesh copy and verify data against the source domains."""
from array import array
from math import atan2, degrees, isfinite, radians

import bmesh
import bpy


def _require(condition, detail):
    if not condition:
        raise ValueError(f"OUTPUT_PRESERVATION_FAILED: {detail}")


def verify_bindings(body, duplicate):
    """Object-level data outside a Mesh, including object-linked material overrides."""
    def bindings(obj):
        return ([(s.link, s.material) for s in obj.material_slots],
                [(m.name, m.object, m.vertex_group, m.invert_vertex_group, m.show_viewport,
                  m.show_render, m.use_bone_envelopes, m.use_vertex_groups, m.use_multi_modifier,
                  m.use_deform_preserve_volume) for m in obj.modifiers if m.type == 'ARMATURE'])

    def groups(obj):
        return [(g.name, g.lock_weight) for g in obj.vertex_groups]

    _require(body.data != duplicate.data, "shared mesh")
    _require(not body.data.shape_keys or body.data.shape_keys != duplicate.data.shape_keys,
             "shared shape keys")
    _require(groups(body) == groups(duplicate)[:len(body.vertex_groups)], "vertex groups")
    _require(bindings(body) == bindings(duplicate), "materials or Armature")


def _buffer(items, field, code, size):
    values = array(code, [0]) * (len(items) * size)
    if values:
        items.foreach_get(field, values)
    return values


def _delete(mesh, removed, by_face):
    # Let Blender choose a collision-free name. Never attach IDs to the source.
    # BMesh treats differences between the mesh positions and Basis as
    # edits, propagating them to relative keys on export. Cut in Basis space,
    # then restore the copy's distinct positions before verifying every layer.
    positions = _buffer(mesh.vertices, 'co', 'f', 3) if mesh.shape_keys else None
    names = {}
    bm = bmesh.new()
    try:
        for domain in ('POINT', 'EDGE', 'FACE', 'CORNER'):
            layer = mesh.attributes.new("uw_source_" + domain, 'INT', domain)
            names[domain] = layer.name
            layer.data.foreach_set("value", array('i', range(len(layer.data))))
        bm.from_mesh(mesh, use_shape_key=positions is not None, shape_key_index=1)
        domain = bm.faces if by_face else bm.verts
        domain.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=[domain[i] for i in removed], context='FACES' if by_face else 'VERTS')
        bm.to_mesh(mesh)
        mesh.update()
        _require(all(name in mesh.attributes for name in names.values()), "element IDs")
        ids = {domain: _buffer(mesh.attributes[name].data, 'value', 'i', 1)
               for domain, name in names.items()}
        if positions is not None and ids['POINT']:
            restored = array('f')
            for _, src, count in _runs(ids['POINT']):
                restored.extend(positions[src * 3:(src + count) * 3])
            mesh.vertices.foreach_set('co', restored)
            mesh.update()
        return ids
    finally:
        bm.free()
        for name in names.values():
            if name in mesh.attributes:
                mesh.attributes.remove(mesh.attributes[name])


def _expected_removals(source, removed, by_face):
    if not by_face:
        return (removed, {e.index for e in source.edges if not removed.isdisjoint(e.vertices)},
                {f.index for f in source.polygons if not removed.isdisjoint(f.vertices)})

    # Remove only edges that lose their last incident face, then only
    # points that lose their last incident edge. Keep wires and isolated
    # vertices, including endpoints of wires attached to a deleted patch.
    cut_edges, other_edges = set(), set()
    for face in source.polygons:
        target = cut_edges if face.index in removed else other_edges
        target.update(source.loops[i].edge_index for i in face.loop_indices)
    cut_edges.difference_update(other_edges)
    cut_vertices, other_vertices = set(), set()
    for edge in source.edges:
        target = cut_vertices if edge.index in cut_edges else other_vertices
        target.update(edge.vertices)
    cut_vertices.difference_update(other_vertices)
    return cut_vertices, cut_edges, removed


def _check_topology(source, mesh, ids, removed, by_face):
    cuts = _expected_removals(source, removed, by_face)
    domains = (('POINT', source.vertices), ('EDGE', source.edges), ('FACE', source.polygons))
    for (domain, data), cut in zip(domains, cuts):
        expected = array('i', (i for i in range(len(data)) if i not in cut))
        _require(ids[domain] == expected, f"{domain} sequence")

    points, edges = ids['POINT'], ids['EDGE']
    for i, original in enumerate(edges):
        _require({points[v] for v in mesh.edges[i].vertices} == set(source.edges[original].vertices),
                 "edge endpoints")
    for i, original in enumerate(ids['FACE']):
        old, new = source.polygons[original], mesh.polygons[i]
        _require(len(old.loop_indices) == len(new.loop_indices), "face size")
        for before, after in zip(old.loop_indices, new.loop_indices):
            loop = mesh.loops[after]
            other = source.loops[before]
            _require(ids['CORNER'][after] == before and points[loop.vertex_index] == other.vertex_index
                     and edges[loop.edge_index] == other.edge_index, "face corners")


def _check_directions(actual, expected, diagnostics):
    # A zero source normal carries no direction. Blender generates a fallback
    # for that corner. A missing direction on a valid source still fails.
    for normal, wanted in zip(actual, expected, strict=True):
        _require(isfinite(wanted.length_squared) and isfinite(normal.length_squared),
                 "non-finite custom normal")
        if not wanted.length_squared:
            diagnostics["undefined"] += 1
            continue
        _require(normal.length_squared, "custom normal direction")
        # atan2 stays accurate for small angles with float32 mesh vectors.
        angle = atan2(normal.cross(wanted).length, normal.dot(wanted))
        _require(angle <= radians(1.0), "custom normal direction")
        if angle > radians(.1):
            diagnostics["rounded"] += 1
            diagnostics["max_degrees"] = max(diagnostics["max_degrees"], degrees(angle))


def normal_diagnostics():
    return dict(undefined=0, rounded=0, max_degrees=0.0)


def _restore_normals(source, mesh, corners, diagnostics):
    if not source.has_custom_normals or not corners:
        return
    source_layer = source.attributes.get("custom_normal")
    _require(source_layer and source_layer.domain == 'CORNER' and source_layer.data_type == 'INT16_2D',
             "unsupported normal storage")
    # Stored split normals are encoded in a fan-local basis. The same packed
    # numbers can represent very different directions after cutting a boundary.
    expected = [source.corner_normals[i].vector.copy() for i in corners]
    mesh.normals_split_custom_set(expected)
    mesh.update()
    _require(mesh.has_custom_normals and len(mesh.corner_normals) == len(expected), "custom normals")
    _check_directions((n.vector for n in mesh.corner_normals), expected, diagnostics)


def _runs(indices):
    """Contiguous runs of surviving IDs for comparing packed buffers, especially many shape keys."""
    start = 0
    for i in range(1, len(indices) + 1):
        if i == len(indices) or indices[i] != indices[i - 1] + 1:
            yield start, indices[start], i - start
            start = i


def _verify_values(before, after, runs, field, code, size, detail):
    expected = _buffer(before, field, code, size)
    actual = _buffer(after, field, code, size)
    _require(len(after) == sum(count for _, _, count in runs), detail)
    for dst, src, count in runs:
        _require(expected[src * size:(src + count) * size] == actual[dst * size:(dst + count) * size], detail)


def _verify_keys(source, mesh, runs):
    a, b = source.shape_keys, mesh.shape_keys
    if not a:
        _require(not b, "unexpected shape keys")
        return
    _require(b and b != a and len(a.key_blocks) == len(b.key_blocks)
             and (a.use_relative, a.eval_time) == (b.use_relative, b.eval_time), "shape keys")

    def settings(key):
        return (key.name, key.relative_key.name, key.value, key.mute, key.vertex_group, key.frame,
                key.interpolation, key.slider_min, key.slider_max)

    for left, right in zip(a.key_blocks, b.key_blocks):
        _require(settings(left) == settings(right), left.name)
        _verify_values(left.data, right.data, runs, 'co', 'f', 3, left.name)


# Geometry indices change on deletion. Selection bits are transient UI state.
# Compare the decoded normal directions, not the fan-relative integers.
_SPECIAL = {'.edge_verts', '.corner_vert', '.corner_edge', 'custom_normal',
            '.select_poly', '.select_edge', '.select_vert',
            '.uv_select_vert', '.uv_select_edge', '.uv_select_face'}


def _verify_attributes(source, mesh, ids):
    runs = {domain: list(_runs(mapping)) for domain, mapping in ids.items()}
    _verify_keys(source, mesh, runs['POINT'])
    for i, original in enumerate(ids['POINT']):
        _require([(g.group, g.weight) for g in source.vertices[original].groups] ==
                 [(g.group, g.weight) for g in mesh.vertices[i].groups], "vertex weights")
    # Re-encoding normals must not silently introduce sharp edges.
    for name in ('sharp_edge', 'sharp_face', 'uv_seam', 'material_index'):
        if name not in source.attributes and name in mesh.attributes:
            _require(not any(item.value for item in mesh.attributes[name].data), name)
    for layer in source.attributes:
        name = layer.name
        if name in _SPECIAL and (name != 'custom_normal' or source.has_custom_normals):
            continue
        target = mesh.attributes.get(name)
        # Blender may omit a built-in layer when every surviving value is zero.
        if target is None and name in {'sharp_edge', 'sharp_face', 'material_index', 'uv_seam'}:
            target = mesh.attributes.new(name, layer.data_type, layer.domain)
        _require(target and (layer.domain, layer.data_type) == (target.domain, target.data_type), name)
        if not layer.data:
            _require(not target.data, name)
            continue
        if layer.data_type == 'STRING':
            _require(all(target.data[i].value == layer.data[j].value
                         for i, j in enumerate(ids[layer.domain])), name)
            continue
        # Resolve the RNA layout so vector sizes, byte colours and matrices can
        # all use foreach_get. Unknown storage must fail before publishing a copy.
        fields = layer.data[0].bl_rna.properties
        field = next((key for key in ('value', 'vector', 'color') if key in fields), None)
        _require(field, name)
        prop = fields[field]
        code = {'BOOLEAN': 'b', 'FLOAT': 'f', 'INT': 'i'}.get(prop.type)
        _require(code, name)
        _verify_values(layer.data, target.data, runs[layer.domain], field, code,
                       max(1, prop.array_length), name)

    def uv_settings(data):
        return [(u.name, u.active, u.active_render, u.active_clone) for u in data.uv_layers]

    _require(tuple(source.materials) == tuple(mesh.materials), "material slots")
    _require(uv_settings(source) == uv_settings(mesh), "UV maps")
    for key in ("active_color_name", "default_color_name"):
        _require(getattr(source.color_attributes, key) == getattr(mesh.color_attributes, key), key)
    active = source.attributes.active
    if active and active.name in mesh.attributes:
        mesh.attributes.active = mesh.attributes[active.name]


def delete_geometry(mesh, *, vertices=None, faces=None, source=None, diagnostics=None):
    """Edit a dedicated output Mesh in place. Caller discards the entire copy on failure.

    Optional read-only source avoids an additional mesh copy. Returned domain
    maps give each output element's original local ID, without persistent layers.
    """
    _require(mesh != source and mesh.users <= 1 and not mesh.is_editmode, "mesh must be a copy")
    _require((faces is None) != (vertices is None), "choose either vertex IDs or face IDs")
    by_face = faces is not None
    removed = set(faces if by_face else vertices)
    count = len(mesh.polygons if by_face else mesh.vertices)
    _require(all(type(i) is int and 0 <= i < count for i in removed), "element ID")
    if not removed:
        return {domain: range(len(data)) for domain, data in (
            ('POINT', mesh.vertices), ('EDGE', mesh.edges), ('FACE', mesh.polygons),
            ('CORNER', mesh.loops))}
    if vertices is not None:
        # A wire can share an endpoint with a surface but have no faces of
        # its own. Refuse to delete that wire as a side effect of a vertex cut.
        _require(not any(e.is_loose and not removed.isdisjoint(e.vertices) for e in mesh.edges),
                 "wire edge attached to a removed vertex")
    original = mesh.copy() if source is None else source
    try:
        ids = _delete(mesh, removed, by_face)
        _check_topology(original, mesh, ids, removed, by_face)
        _restore_normals(original, mesh, ids['CORNER'],
                         normal_diagnostics() if diagnostics is None else diagnostics)
        _verify_attributes(original, mesh, ids)
        return ids
    except (IndexError, KeyError, RuntimeError, TypeError) as exc:
        raise ValueError(f"OUTPUT_PRESERVATION_FAILED: {exc}") from exc
    finally:
        if source is None:
            bpy.data.meshes.remove(original)
