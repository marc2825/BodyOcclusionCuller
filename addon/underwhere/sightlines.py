"""Outside-in, two-sided geometric comparison independent of classification rays."""
from collections import Counter
import math

from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

from .analysis import rim_surface

CLOTHING = -1
BACKGROUND = -2
RAY_LIMIT = 32768
WINDOW_LIMIT = 32


def _index(vertices, triangles):
    if not triangles:
        return None, ()
    ids, corners = zip(*triangles)
    return BVHTree.FromPolygons(vertices, corners, all_triangles=True), ids


def _hit(index, eye, direction):
    tree, ids = index
    if tree is not None:
        point, _, i, _ = tree.ray_cast(eye, direction)
        if i is not None:
            return ids[i], point
    return BACKGROUND, None


class Comparison:
    """Compare first visible source IDs, including skin newly seen through a hole."""

    def __init__(self, state, hidden, retained=None):
        body = state["body"]
        vertices = list(body["vertices"])
        before = list(body["triangles"])
        after = ([(i, corners) for i, corners in before if i not in hidden]
                 if retained is None else list(retained))
        self.ignored = 0
        assumed = []
        for obj in state["occluders"]:
            offset = len(vertices)
            vertices.extend(obj["vertices"])
            mats = obj["materials"]
            for i, tri in obj["triangles"]:
                slot = obj["material_indices"][i]
                mat = mats[slot] if 0 <= slot < len(mats) else {}
                entry = (CLOTHING, tuple(offset + v for v in tri))
                if (mat.get("verdict") == "CONSTANT_OPAQUE_PRINCIPLED" or
                        mat.get("automatic_verdict") == "CONSTANT_OPAQUE_PRINCIPLED"):
                    before.append(entry)
                    after.append(entry)
                elif mat.get("verdict") == "USER_ASSUMED_OPAQUE":
                    assumed.append(entry)
                else:
                    self.ignored += 1
        self.assumed = BVHTree.FromPolygons(vertices, [tri for _, tri in assumed],
                                             all_triangles=True) if assumed else None
        self.before = _index(vertices, before)
        self.after = _index(vertices, after)
        # From any probe in the scene this distance places the eye outside.
        self.distance = 2 * Vector([max(axis) - min(axis) for axis in zip(*vertices)]).length

    def compare(self, eye, direction, hidden):
        """Run both opacity policies on exactly the same camera ray."""
        first, point = _hit(self.before, eye, direction)
        if first not in hidden:
            return None
        new, behind = _hit(self.after, eye, direction)
        if new == first:
            return None
        if self.assumed is not None:
            hit = self.assumed.ray_cast(eye, direction)[0]
            if hit is not None:
                depth = (hit-eye).length_squared
                if depth < (point-eye).length_squared:
                    return first, None, point  # lost only if assumptions are ignored
                if behind is None or depth < (behind-eye).length_squared:
                    new = CLOTHING
        return first, new, point

    def trace(self, eye, direction):
        lost, point = _hit(self.before, eye, direction)
        new, _ = _hit(self.after, eye, direction)
        return lost, new, point


def _spread(items, count):
    if count >= len(items):
        return items
    return [items[j * len(items) // count] for j in range(count)]


def _rim_segments(geo):
    """Join consecutive straight rim edges before looking for an opposite rim."""
    incidence = Counter(tuple(sorted((a, b))) for poly in geo["polygons"]
                        for a, b in zip(poly, poly[1:] + poly[:1]))
    boundary = {edge for edge, n in incidence.items() if n == 1}
    adjacent = {}
    for a, b in boundary:
        adjacent.setdefault(a, []).append(b)
        adjacent.setdefault(b, []).append(a)
    points = {v: Vector(geo["vertices"][v]) for v in adjacent}

    def extend(a, b):
        axis = (points[b] - points[a]).normalized()
        while len(adjacent[b]) == 2:
            u, v = adjacent[b]
            c = u if v == a else v
            edge = (min(b, c), max(b, c))
            if edge not in boundary or axis.dot((points[c]-points[b]).normalized()) < .999999:
                break
            boundary.remove(edge)
            a, b = b, c
        return points[b]

    for a, b in sorted(boundary):
        if (a, b) in boundary:
            boundary.remove((a, b))
            yield extend(b, a), extend(a, b)


def windows(objects, limit=WINDOW_LIMIT):
    """Aim between nearby rim edges, even on separate boundary components."""
    edges = []
    limited = False
    for obj in objects:
        for p, q in _rim_segments(rim_surface(obj.get("opening_geometry", obj))):
            if p == q:
                limited = True
            else:
                edges.append(((p+q)*.5, q-p))
    if len(edges) < 2 or limit <= 0:
        return [], limited or bool(edges)
    index = KDTree(len(edges))
    for i, (mid, _) in enumerate(edges):
        index.insert(mid, i)
    index.balance()
    pairs = {}
    neighbors = min(max(32, min(limit, 128)), len(edges))
    limited |= neighbors < len(edges)
    for i, (mid, tangent) in enumerate(edges):
        for _, j, gap in index.find_n(mid, neighbors):
            if i == j or not gap:
                continue
            other, axis = edges[j]
            length = min(axis.length, tangent.length)
            if abs(axis.dot(tangent)) < .95 * axis.length * tangent.length:
                continue
            if abs((other-mid).dot(tangent)) > .4 * gap * tangent.length:
                continue
            # Sides meeting at a common endpoint form a wedge, not a slit.
            if any((mid-other + a*tangent + b*axis).length <= 1e-6*length
                   for a in (-.5, .5) for b in (-.5, .5)):
                continue
            pairs[min(i, j), max(i, j)] = (gap/length, (mid+other)*.5, tangent.normalized()*length)
    ranked = sorted(pairs.values(), key=lambda row: row[0])
    # Visit multiple openings before spending the budget along a single slit.
    targets = [mid + t*axis for t in (0, -.36, .36) for _, mid, axis in ranked[:limit]]
    return targets[:limit], limited or not targets or len(targets) > limit


def _directions():
    # A shifted spiral over the full sphere. No hemisphere grid or source witness.
    for k in range(18):
        z = 1 - 2*(k+.5)/18
        r = math.sqrt(1-z*z)
        a = .371 + k*math.pi*(3-math.sqrt(5))
        yield Vector((r*math.cos(a), r*math.sin(a), z))


def scan(state, hidden, retained=None, limit=RAY_LIMIT, *, requested=None):
    iterator = scan_steps(state, hidden, retained, limit, requested=requested)
    while True:
        try:
            next(iterator)
        except StopIteration as done:
            return done.value


def scan_steps(state, hidden, retained=None, limit=RAY_LIMIT, *, requested=None):
    body = state["body"]
    # Use the same cameras across methods for an unchanged set of requests.
    targets = hidden if requested is None else requested
    triangles = [(i, tri) for i, tri in body["triangles"] if i in targets] if hidden else []
    stats = dict(triangles=len(triangles), sampled=0, rays=0, changed=0, windows=0,
                 ignored=0, limited=False, examples={}, behind=set(), assumed=False,
                 without_assumptions=set(), without_changes=0)
    if not triangles:
        return stats
    yield 0.0
    scene = Comparison(state, hidden, retained)
    yield 0.0
    directions = list(_directions())
    window_limit = WINDOW_LIMIT
    if limit > RAY_LIMIT:
        window_limit = min(1024, max(WINDOW_LIMIT, limit // len(triangles) - len(directions)))
    openings, capped = windows(state["occluders"], window_limit)
    stats["assumed"] = scene.assumed is not None
    stats["window_limit"] = window_limit
    per = max(1, min(len(openings)+len(directions), limit // len(triangles)))
    probes = _spread(triangles, limit)
    stats.update(sampled=len(probes), ignored=scene.ignored, windows=len(openings),
                 limited=capped or len(probes) < len(triangles) or per < len(openings)+len(directions))
    for k, (_, tri) in enumerate(probes):
        if k % max(1, min(64, 1024 // per)) == 0:
            yield k/len(probes)
        a, b, c = (Vector(body["vertices"][i]) for i in tri)
        point = .23*a + .36*b + .41*c
        targets = [(p-point).normalized() for p in openings]
        # Rotate across triangles when the budget is tight.
        rays = []
        for i in range(max(len(targets), len(directions))):
            if i < len(targets):
                rays.append(targets[(k+i) % len(targets)])
            if i < len(directions):
                rays.append(directions[(k+i) % len(directions)])
        if per == 1 and targets and k % 2:
            rays[0] = directions[k % len(directions)]
        for ray in rays[:per]:
            if not ray.length_squared:
                stats["limited"] = True
                continue
            change = scene.compare(point+scene.distance*ray, -ray, hidden)
            stats["rays"] += 1
            if change is None:
                continue
            first, new, hit = change
            stats["without_assumptions"].add(first)
            stats["without_changes"] += 1
            if new is None:
                continue
            stats["changed"] += 1
            if new >= 0:
                stats["behind"].add(new)
            examples = stats["examples"]
            if first not in examples or (examples[first]["new"] < 0 <= new):
                examples[first] = dict(face=first, new=new, point=tuple(hit), direction=tuple(ray))
    return stats
