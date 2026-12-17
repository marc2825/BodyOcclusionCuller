"""Protect pending animation edits across temporary frame evaluation."""
from contextlib import contextmanager

import bpy


def _channels(data):
    """Only channels bound to this ID's slot. Include stashed NLA actions."""
    if data is None:
        return
    yield from data.drivers
    bindings = [data]
    for track in data.nla_tracks:
        strips = list(track.strips)
        while strips:
            strip = strips.pop()
            strips.extend(strip.strips)
            bindings.append(strip)
    for binding in bindings:
        if not binding.action:
            continue
        for layer in binding.action.layers:
            for strip in layer.strips:
                for bag in getattr(strip, 'channelbags', ()):
                    if bag.slot_handle == binding.action_slot_handle:
                        yield from bag.fcurves


def _animated_ids(scene):
    blocks = {scene, scene.world, getattr(scene, "compositing_node_group", None)}
    for obj in scene.objects:
        blocks.update((obj, obj.data, getattr(obj.data, "shape_keys", None)))
        for slot in obj.material_slots:
            if slot.material:
                blocks.update((slot.material, slot.material.node_tree))
    for block in blocks:
        if block and block.is_editable and getattr(block, "animation_data", None):
            yield block


def _snapshot(scene):
    # Resolve paths via RNA only. Never execute an animation path as Python.
    for block in _animated_ids(scene):
        channels = {(curve.data_path, curve.array_index) for curve in _channels(block.animation_data)}
        for path, index in channels:
            try:
                value = block.path_resolve(path)
                if isinstance(value, (int, float, str)):
                    yield block, path, None, value
                elif isinstance(value[index], (int, float)):
                    yield block, path, index, value[index]
            except (ValueError, TypeError, IndexError, KeyError):
                continue  # Disconnected paths are common after an import.


def _restore(context, pending):
    changed = False
    for block, path, index, old in pending:
        value = block.path_resolve(path)
        if (value if index is None else value[index]) == old:
            continue
        if index is not None:
            value[index] = old
        elif path.endswith('"]'):
            parent, _, name = path.rpartition('["')
            owner = block.path_resolve(parent) if parent else block
            owner[bpy.utils.unescape_identifier(name[:-2])] = old
            block.update_tag()
        else:
            parent, _, name = path.rpartition('.')
            owner = block.path_resolve(parent) if parent else block
            setattr(owner, name, old)
        changed = True
    if changed:
        context.view_layer.update()


@contextmanager
def temporary_frames(context, *, enabled=True):
    if not enabled:
        yield
        return
    scene = context.scene
    frame, subframe = scene.frame_current, scene.frame_subframe
    pending = list(_snapshot(scene))
    try:
        yield
    finally:
        scene.frame_set(frame, subframe=subframe)
        _restore(context, pending)
