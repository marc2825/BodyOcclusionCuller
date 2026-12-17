"""Read-only experiment. No dependency here can add faces to an output plan."""
from collections import Counter, defaultdict
from math import radians

from mathutils import Vector
from mathutils.bvhtree import BVHTree

from . import analysis, health, sightlines
from .core.contracts import KEEP, output_plan

MAX_RAYS = 250_000
MAX_FACES = 8192


def crossings(state, report, tree):
    """Only recorded exposure rays in this pose. Intersection is geometric."""
    body = state["body"]
    eps = state["settings"]["touch_tolerance"]
    crossed = []
    for face in report["faces"]:
        ray = face.get("witness")
        if not ray or ray["material_verdict"] != "NO_BLOCKER_HIT":
            continue
        if (ray["frame"], ray["subframe"]) != (state["frame"], state["subframe"]):
            continue
        direction = Vector(ray["direction"])
        _, _, j, dist = tree.ray_cast(Vector(ray["point"])+eps*direction, direction)
        if j is not None and dist > eps and body["triangles"][j][0] != face["face"]:
            crossed.append(face["face"])
    return crossed


def _restriction(state, report):
    body = state["body"]
    if (len(report["sampled_states"]) != 1 or len(body["parts"]) != 1
            or state["settings"]["mode"] != "GENERATE" or report["overrides"]
            or body.get("shape_keys")):
        return "SCOPE"
    if len(body["polygons"]) > MAX_FACES:
        return "LIMIT"
    for obj in (body, *state["occluders"]):
        if obj.get("shape_keys") or obj.get("opening_geometry"):
            return "SCOPE"
        mats = obj["materials"]
        if any(i < 0 or i >= len(mats) or mats[i]["verdict"] != "CONSTANT_OPAQUE_PRINCIPLED"
               for i in set(obj["material_indices"])):
            return "MATERIAL"
    check = health.inspect(state)
    if not check["complete"]:
        return "LIMIT"
    objects = {obj["name"]: obj for obj in (body, *state["occluders"])}
    for row in check["items"]:
        if row["role"] == "CLOTHING" and row["kind"] == "OPEN":
            continue
        if row["kind"] != "WARPED_QUAD":
            return "GEOMETRY"
        # Mild curvature is advisory. Use Blender's actual tessellation and
        # still reject degenerate or folded pairs, even on a single quad.
        surface = objects[row["name"]]
        normals = {i: [] for i in row["faces"]}
        for face, tri in surface["triangles"]:
            if face in normals:
                a, b, c = (Vector(surface["vertices"][v]) for v in tri)
                normals[face].append((b-a).cross(c-a))
        if any(len(pair) != 2 or not pair[0].dot(pair[1]) > 0 for pair in normals.values()):
            return "GEOMETRY"
    # Require positive signed volume in this coordinate system.
    v = [Vector(p) for p in body["vertices"]]
    if sum(v[a].dot(v[b].cross(v[c])) for _, (a, b, c) in body["triangles"]) <= 0:
        return "GEOMETRY"
    return ""


def anchors(state, report, tree, clothing):
    """Choose keepers first. A normal ray must reach the exterior unblocked."""
    body = state["body"]
    kept = set()
    eps = state["settings"]["touch_tolerance"]
    for i, tri in body["triangles"]:
        if report["faces"][i]["verdict"] != KEEP or i in kept:
            continue
        a, b, c = (Vector(body["vertices"][v]) for v in tri)
        n = (b-a).cross(c-a).normalized()
        start = (a+b+c)/3 + 2*eps*n
        if (n.length_squared and tree.ray_cast(start, n)[2] is None
                and clothing.ray_cast(start, n)[2] is None):
            kept.add(i)
    return kept


def _keeper(hit, body, fixed, face, direction, eps):
    point, normal, j, depth = hit
    if j is None or depth <= eps or normal.dot(direction) <= 1e-5:
        return None
    keeper, tri = fixed[j]
    if not set(body["polygons"][keeper]).isdisjoint(body["polygons"][face]):
        return None
    for a, b in zip(tri, tri[1:] + tri[:1]):
        u, v = Vector(body["vertices"][a]), Vector(body["vertices"][b])
        if (point-u).cross(v-u).length <= eps*(v-u).length:
            return None
    return keeper


def screen(state, clothing, keepers, targets, budget):
    """Require all escapes to intersect the interior of a fixed non-neighbor."""
    body = state["body"]
    config = state["settings"]
    eps = config["touch_tolerance"]
    openings, issues = analysis.opening_targets(state["occluders"])
    if any("OPENING_BUDGET_EXCEEDED" in item["reason_codes"] for item in issues):
        return {}, {}, None
    fixed = [(f, tri) for f, tri in body["triangles"] if f in keepers]
    if not fixed:
        return {}, {}, 0
    support = BVHTree.FromPolygons(body["vertices"], [t for _, t in fixed], all_triangles=True)
    cover = analysis.hemisphere_cover(radians(config["epsilon_degrees"]), max_level=4)
    if cover.realized_max_edge > radians(config["epsilon_degrees"]) + 1e-12:
        return {}, {}, None
    if issues:
        return {}, {}, 0
    invalid = set()
    dependencies = defaultdict(set)
    escapes = Counter()
    rays = 0
    for face, tri in body["triangles"]:
        if face not in targets or face in keepers or face in invalid:
            continue
        points = [body["vertices"][v] for v in tri]
        samples = analysis.cover_triangle(*points, config["r"], max_depth=4)
        normal = analysis.geometric_normal(*points)
        if not samples.usable or normal is None:
            invalid.add(face)
            continue
        front = [Vector(d) for d in analysis.oriented_directions(cover, normal)]
        both = front + [-d for d in front if d.dot(Vector(normal)) > 1e-10]
        for sample in samples.probes:
            p = Vector(sample.position)
            if clothing.find_nearest(p)[3] <= eps:
                invalid.add(face)
                break
            for d in both + [(q-p).normalized() for q in openings]:
                if rays >= budget:
                    return {}, {}, None
                rays += 1
                if not d.length_squared:
                    invalid.add(face)
                    break
                if clothing.ray_cast(p, d)[2] is not None:
                    continue
                escapes[face] += 1
                keeper = _keeper(support.ray_cast(p, d), body, fixed, face, d, eps)
                if keeper is None:
                    invalid.add(face)
                    break
                dependencies[face].add(keeper)
            if face in invalid:
                break
    return {i: sorted(ids) for i, ids in dependencies.items() if i not in invalid}, dict(escapes), rays


def inspect(state, report, *, budget=MAX_RAYS):
    body = state["body"]
    tree = BVHTree.FromPolygons(body["vertices"], [t for _, t in body["triangles"]], all_triangles=True)
    result = dict(crossed=crossings(state, report, tree), reason=_restriction(state, report),
                  preview=[], dependencies={}, rays=0, trials={})
    if result["reason"]:
        return result
    points, tris = [], []
    for obj in state["occluders"]:
        offset = len(points)
        points.extend(obj["vertices"])
        tris.extend([offset+i for i in indices] for _, indices in obj["triangles"])
    cloth = BVHTree.FromPolygons(points, tris, all_triangles=True)
    locked = anchors(state, report, tree, cloth)
    targets = {row["face"] for row in report["faces"] if row["verdict"] == KEEP} - locked
    deps, escapes, count = screen(state, cloth, locked, targets, budget)
    if count is None:
        return dict(result, reason="LIMIT")
    result.update(rays=count, dependencies=deps, escapes=escapes, fixed=sorted(locked))
    if not deps:
        return dict(result, reason="NONE")
    # Compute both hypothetical outputs locally. Never store trial overrides.
    requested = {str(i): "HIDE" for i in deps}
    previous = None
    for method in ("VERTEX", "FACE"):
        plan = dict(report, output_mode=method)
        original = set(output_plan(plan)["hidden_faces"])
        trial = set(output_plan(dict(plan, overrides=requested))["hidden_faces"])
        extra = trial-original
        if not locked.isdisjoint(trial):
            return dict(result, reason="DEPENDENCY")
        # Check the full trial, including changes affecting the original plan.
        if trial != previous:
            stats = sightlines.scan(state, trial)
            previous = trial
        result["trials"][method] = dict(extra=sorted(extra), lost=sorted(stats["examples"]),
                                        behind=sorted(stats["behind"]), rays=stats["rays"],
                                        limited=stats["limited"], changed=stats["changed"])
    if any(row["lost"] for row in result["trials"].values()):
        return dict(result, reason="REFUTED")
    if any(row["limited"] for row in result["trials"].values()):
        return dict(result, reason="LIMIT")
    return dict(result, preview=sorted(deps))
