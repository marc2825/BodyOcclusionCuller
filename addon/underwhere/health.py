"""Current-pose mesh diagnostics. No result here changes a visibility verdict."""
from collections import defaultdict


def _edge(a, b):
    return (a, b) if a < b else (b, a)


def _disconnected(faces, links):
    """Detect vertex-only joins, including two closed shells meeting at one vertex."""
    if len(faces) <= 1:
        return False
    graph = defaultdict(list)
    for a, b in links:
        graph[a].append(b)
        graph[b].append(a)
    unseen = set(faces)
    stack = [unseen.pop()]
    while stack:
        for neighbor in graph[stack.pop()]:
            if neighbor in unseen:
                unseen.remove(neighbor)
                stack.append(neighbor)
    return bool(unseen)


def _area_check(vertices, polygon, tolerance):
    """Exact collinearity; for quads also test distance to the first triangle's plane."""
    if len(polygon) < 3:
        return 'ZERO_AREA'
    a, b = vertices[polygon[0]], vertices[polygon[1]]
    x, y, z = b[0]-a[0], b[1]-a[1], b[2]-a[2]
    for idx in polygon[2:]:
        c = vertices[idx]
        u, v, w = c[0]-a[0], c[1]-a[1], c[2]-a[2]
        nx, ny, nz = y*w-z*v, z*u-x*w, x*v-y*u
        squared = nx*nx + ny*ny + nz*nz
        if squared:
            if len(polygon) == 4:
                d = vertices[polygon[3]]
                offset = nx*(d[0]-a[0]) + ny*(d[1]-a[1]) + nz*(d[2]-a[2])
                if offset*offset > tolerance*tolerance*squared:
                    return 'WARPED_QUAD'
            return None
        if x == y == z == 0:
            x, y, z = u, v, w
    return 'ZERO_AREA'


def topology(vertices, polygons, tolerance):
    """Return affected source face IDs. Incidence always uses mesh IDs, never proximity."""
    positions = {}
    same_point = [positions.setdefault(tuple(point), i) for i, point in enumerate(vertices)]
    duplicates, edges = {}, defaultdict(list)
    incident, links = defaultdict(list), defaultdict(list)
    affected = defaultdict(set)
    boundary = defaultdict(list)
    for i, polygon in enumerate(polygons):
        coords = [same_point[v] for v in polygon]
        if len(set(coords)) < len(coords) or len(coords) < 3:
            affected['COLLAPSED'].add(i)
        kind = _area_check(vertices, polygon, tolerance)
        if kind:
            affected[kind].add(i)
        # Also find coincident polygons with split point IDs or reversed winding.
        key = frozenset(_edge(a, b) for a, b in zip(coords, coords[1:] + coords[:1]))
        original = duplicates.setdefault(key, i)
        if original != i:
            affected['DUPLICATE'].update((original, i))
        for a, b in zip(polygon, polygon[1:] + polygon[:1]):
            incident[a].append(i)
            edges[_edge(a, b)].append((i, a < b))

    for (a, b), uses in edges.items():
        first, direction = uses[0]
        if len(uses) == 1:
            boundary[a].append(b)
            boundary[b].append(a)
        else:
            if len(uses) > 2:
                affected['NON_MANIFOLD'].update(f for f, _ in uses)
            elif direction == uses[1][1]:
                affected['WINDING'].update((first, uses[1][0]))
            for other, _ in uses[1:]:
                links[a].append((first, other))
                links[b].append((first, other))
    for vertex, faces in incident.items():
        if _disconnected(faces, links.get(vertex, ())):
            affected['SPLIT_FAN'].update(faces)
    # A simple boundary loop is information. Branches are a separate warning.
    seen = set()
    loops = 0
    for start in boundary:
        if start in seen:
            continue
        stack, faces = [start], set()
        regular = True
        while stack:
            v = stack.pop()
            if v in seen:
                continue
            seen.add(v)
            if len(boundary[v]) != 2:
                regular = False
            for w in boundary[v]:
                faces.add(edges[_edge(v, w)][0][0])
                if w not in seen:
                    stack.append(w)
        if regular:
            loops += 1
        affected['OPEN' if regular else 'BRANCHED_BOUNDARY'].update(faces)
    return {key: sorted(ids) for key, ids in affected.items()}, loops


def _contacts(state, max_pairs):
    """Collect nonadjacent self hits and Body/clothing hits on evaluated triangles.

    Query in batches to bound allocations even with many coincident surfaces.
    These geometric overlaps cannot tell intentional contact from poke-through.
    """
    from mathutils.bvhtree import BVHTree

    vertices, triangles, objects = [], [], []
    body = state["body"]
    for part in body["parts"]:
        objects.extend([part["name"]] * part["face_count"])
    for f, tri in body["triangles"]:
        part = objects[f]
        triangles.append((part, True, f, tuple(tri)))
    vertices.extend(body['vertices'])
    for cloth in state["occluders"]:
        offset = len(vertices)
        vertices.extend(cloth["vertices"])
        for f, tri in cloth["triangles"]:
            triangles.append((cloth["name"], False, f, tuple(v+offset for v in tri)))
    hits = defaultdict(lambda: defaultdict(set))
    if not triangles:
        return hits, True
    tree = BVHTree.FromPolygons(vertices, [t[3] for t in triangles], all_triangles=True)
    step = max(1, min(2048, 1_000_000 // len(triangles)))
    # Yield between BVH queries without exposing the temporary trees to RNA.
    interval = max(1, 512 // step)
    for batch, start in enumerate(range(0, len(triangles), step)):
        if batch % interval == 0:
            yield .1 + .6 * start / len(triangles)
        chunk = triangles[start:start+step]
        # Local point numbering avoids copying the entire mesh for every batch.
        points = [vertices[v] for *_, tri in chunk for v in tri]
        indices = [(a, a+1, a+2) for a in range(0, len(points), 3)]
        other = BVHTree.FromPolygons(points, indices, all_triangles=True)
        pairs = other.overlap(tree)
        max_pairs -= len(pairs)
        if max_pairs < 0:
            return hits, False
        for i, j in pairs:
            if start+i >= j:
                continue
            a, a_body, f, left = chunk[i]
            b, b_body, g, right = triangles[j]
            if a == b:
                if f == g or any(v in right for v in left):
                    continue
                kind = 'SELF_HIT'
            elif a_body != b_body:
                kind = 'CLOTH_HIT'
            else:
                continue
            hits[a][kind].add(f)
            hits[b][kind].add(g)
    return hits, True


def inspect(state, *, max_pairs=2_000_000, incremental=False):
    steps = _inspect_steps(state, max_pairs)
    if incremental:
        return steps
    while True:
        try:
            next(steps)
        except StopIteration as done:
            return done.value


def _inspect_steps(state, max_pairs):
    """Report issues per part, in each object's local polygon numbering."""
    body = state["body"]
    yield 0.0
    contacts, complete = yield from _contacts(state, max_pairs)
    yield .7
    items = []

    def inspect_part(name, role, vertices, polygons, start=0, evaluated=None):
        issues, loops = topology(vertices, polygons, state["settings"]["touch_tolerance"])
        for kind, ids in issues.items():
            items.append(dict(name=name, role=role, kind=kind, faces=ids, loops=loops,
                              surface='BEFORE_SOLIDIFY' if evaluated else 'SOURCE'))
        for kind, ids in contacts[name].items():
            entry = dict(name=name, role=role, kind=kind, faces=sorted(i-start for i in ids),
                         surface='AFTER_SOLIDIFY' if evaluated else 'SOURCE')
            if evaluated:
                # The modifier may generate rim faces with no source counterpart.
                first = evaluated["polygons"][entry["faces"][0]]
                points = [evaluated["vertices"][v] for v in first]
                entry["focus"] = [sum(axis)/len(points) for axis in zip(*points)]
                entry["span"] = max(max(axis)-min(axis) for axis in zip(*points))
            items.append(entry)

    count = len(body["parts"]) + len(state["occluders"])
    for n, p in enumerate(body["parts"]):
        yield .7 + .3 * n / count
        v, f = p["vertex_offset"], p["face_offset"]
        polygons = body["polygons"][f:f+p["face_count"]]
        inspect_part(p["name"], 'BODY', body["vertices"][v:v+p["vertex_count"]],
                     [[i-v for i in poly] for poly in polygons], f)
    for n, cloth in enumerate(state["occluders"], len(body["parts"])):
        yield .7 + .3 * n / count
        source = cloth.get("opening_geometry", cloth)
        inspect_part(cloth["name"], 'CLOTHING', source["vertices"], source["polygons"],
                     evaluated=cloth if source is not cloth else None)
    items.sort(key=lambda item: (item["kind"] == 'OPEN', item["name"], item["kind"]))
    return dict(items=items, complete=complete, frame=state["frame"], subframe=state["subframe"],
                checked=len(body["parts"]) + len(state["occluders"]))
