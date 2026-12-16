"""Small generated overhang and separate aperture quadrature for development tests."""
from itertools import product

import bpy
from mathutils import Vector

import fixtures as fx
from underwhere import blender_adapter as adapter, sightlines, workflow


def setup(radius):
    fx.reset()
    s = bpy.context.scene.underwhere
    # Weld a wall and two horizontal plates. Cancel opposing inner quads.
    x = [-radius-.01, -radius, -.002, 0, .002, radius]
    y = [-radius, -.002, 0, .002, radius]
    z = [-.01, 0., .09, .10]
    outside = {}
    for i, j, k in product(range(5), range(4), range(3)):
        if k == 1 and i:
            continue
        box = [(x[i+int(a>0)], y[j+int(b>0)], z[k+int(c>0)]) for a,b,c in fx.VERTICES]
        for loop in fx.POLYGONS:
            quad = [box[n] for n in loop]
            key = frozenset(quad)
            if key in outside:
                del outside[key]
            else:
                outside[key] = quad
    points, faces, floor, roof = {}, [], set(), set()
    for quad in outside.values():
        if all(c == 0 and max(abs(a), abs(b)) <= .002 for a,b,c in quad):
            floor.add(len(faces))
        if all(c == .10 for _,_,c in quad):
            roof.add(len(faces))
        faces.append([points.setdefault(p, len(points)) for p in quad])
    s.body = fx.mesh("Overhang", list(points), faces, fx.material("Surface"))
    outer = [tuple(.2*v for v in p) for p in fx.VERTICES]
    rim = [(a*.05, b*.05, .2) for a,b,_ in fx.VERTICES[4:]]
    ring = [(4, 5, 9, 8), (5, 6, 10, 9), (6, 7, 11, 10), (7, 4, 8, 11)]
    shell = fx.mesh("Aperture", outer+rim, [fx.POLYGONS[0], *fx.POLYGONS[2:], *ring], fx.material())
    s.occluders.add().object = shell
    s.preset = 'BALANCED'
    bpy.context.view_layer.update()
    workflow.run_sync(bpy.context, s)
    state, _ = adapter.snapshot(bpy.context, s)
    return s, state, floor, roof


def grid_check(state, removed):
    scene = sightlines.Comparison(state, removed)
    body = state["body"]
    rays = lost = behind = 0
    window = [Vector((i/100, j/100, .2)) for i,j in product(range(-4, 5), repeat=2)]
    for face, tri in body["triangles"]:
        if face in removed:
            a, b, c = (Vector(body["vertices"][i]) for i in tri)
            focus = .23*a + .36*b + .41*c
            for vertex in window:
                eye = vertex.lerp(focus, -1)
                old, new, _ = scene.trace(eye, focus-eye)
                rays += 1
                if old != new:
                    assert old in removed
                    lost += 1
                    behind += int(new >= 0)
    return rays, lost, behind
