"""Partition Body problems by part, evidence and shared source edges."""
from collections import defaultdict
from typing import NamedTuple

from .core.contracts import KEEP, REVIEW, UNCERTAIN, UNSAFE


class Evidence(NamedTuple):
    state: int
    verdict: str
    reasons: tuple
    sources: tuple
    area: float
    center: tuple
    witness: dict | None


def _center(report, face):
    points = [report["preview_vertices"][i] for i in report["source_polygons"][face]]
    return tuple(sum(axis) / len(points) for axis in zip(*points))


def capture_state(evidence, result, number):
    """Call before merging states. Retain only problems with a frame-specific cause."""
    # Reuse immutable classifications across neighboring faces. Static poses
    # can also share location and cause data without dropping frame identity.
    reasons_by_value, sources_by_value = {}, {}
    for face in result["faces"]:
        sources = face.pop("region_sources", ())
        if face["verdict"] == REVIEW or face["finding"]:
            i = face["face"]
            history = evidence.setdefault(i, [])
            reasons = tuple(sorted(face["reason_codes"]))
            sources = tuple(sorted(tuple(source) for source in sources))
            center = _center(result, i)
            if history:
                previous = history[-1]
                if reasons == previous.reasons:
                    reasons = previous.reasons
                if sources == previous.sources:
                    sources = previous.sources
                if center == previous.center:
                    center = previous.center
            history.append(Evidence(number, face["verdict"], reasons_by_value.setdefault(reasons, reasons),
                                    sources_by_value.setdefault(sources, sources), face["area"],
                                    center, face["witness"]))


def _signature(report, i, events, missed):
    face = report["faces"][i]
    history = tuple((event.state, event.verdict, event.reasons, event.sources) for event in events)
    # Absent contact/material metadata must not fuse unrelated garments.
    unknown = any(event.verdict == REVIEW and not event.sources and
                  set(event.reasons) - {"SPATIAL_COVER_INCOMPLETE", "DEGENERATE_TRIANGLE", "NO_COMPLETE_EVIDENCE"}
                  for event in events)
    # A manual Hide on an otherwise visible face may have no problem history.
    witness = face.get("witness") or {}
    seen = witness.get("frame"), witness.get("subframe")
    return (face["finding"], face["verdict"], i in missed, tuple(face["reason_codes"]),
            history, seen, i if unknown else None)


def _components(polygons, keys):
    """Only two-sided edges within one part and evidence class can join faces."""
    uses = defaultdict(list)
    for i, poly in enumerate(polygons):
        for a, b in zip(poly, poly[1:] + poly[:1]):
            if a != b:
                uses[(min(a, b), max(a, b))].append(i)
    parent = {i: i for i in keys}

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for ids in uses.values():
        if len(ids) == 2:
            a, b = ids
            if a in keys and keys[a] == keys.get(b):
                parent[root(a)] = root(b)
    groups = defaultdict(list)
    for i in keys:
        groups[root(i)].append(i)
    return groups.values()


def _representative(report, members, evidence):
    """Prefer the most affected sampled state, then the central face with a real witness."""
    first = report["faces"][members[0]]
    events = evidence.get(members[0], ())
    if first["finding"] == UNSAFE:
        choices = [j for j, event in enumerate(events) if event.verdict == KEEP]
    elif "SURFACE_INTERSECTION" in first["reason_codes"]:
        choices = [j for j, event in enumerate(events) if "SURFACE_INTERSECTION" in event.reasons]
    else:
        choices = list(range(len(events)))
    if choices:
        j = max(choices, key=lambda j: sum(evidence[i][j].area for i in members))
        positions = {i: evidence[i][j] for i in members}
        states = [events[k].state for k in choices]
    else:
        # Manual overrides have no independent pose. Use the recorded ray if present.
        witness = first.get("witness") or {}
        states = [next((n for n, state in enumerate(report["sampled_states"])
                        if (state["frame"], state["subframe"]) ==
                        (witness.get("frame"), witness.get("subframe"))), 0)]
        positions = {i: Evidence(states[0], first['verdict'], (), (), report["faces"][i]["area"],
                                 _center(report, i), report["faces"][i].get("witness"))
                     for i in members}
    # Centers use source polygon corners. Weight by evaluated area in this pose.
    total = sum(e.area for e in positions.values())
    center = [sum(e.center[axis] * (e.area if total else 1) for e in positions.values())
              / (total or len(positions)) for axis in range(3)]

    def score(i):
        record = positions[i]
        d2 = sum((a-b)**2 for a, b in zip(record.center, center))
        return record.witness is None, d2, i

    index = min(members, key=score)
    return index, positions[index], states


def _with_count(item, choices):
    count = sum(str(i) in choices for i in item["faces"])
    return item if count == item["chosen"] else dict(item, chosen=count)


def build(report):
    """One sorted list per report revision. No derived data goes into the output plan."""
    choices = report.get("overrides", {})
    missed = {i for i in report["output_plan"]["kept_at_shared_vertices"] if choices.get(str(i)) == "HIDE"}
    # The workflow copies reports within one run. State evidence and incidence
    # are immutable there. Only a change in unfulfilled Hide IDs can split or
    # join regions. Share all unchanged rows with earlier undo revisions.
    previous = report.get("regions")
    if previous is not None:
        old_missed = {i for item in previous if item["unrealized"] for i in item["faces"]}
        if old_missed == missed:
            return [_with_count(item, choices) for item in previous]
    prior = {r["faces"][0]: r for r in previous or ()}
    evidence = report.get("region_evidence", {})
    keys = {}
    for part in report["input"]["body_parts"]:
        start = part["face_offset"]
        for i in range(start, start + part["face_count"]):
            face = report["faces"][i]
            if (face["finding"] or face["verdict"] == REVIEW or i in missed
                    or "SURFACE_INTERSECTION" in face["reason_codes"]):
                keys[i] = (part["name"], _signature(report, i, evidence.get(i, ()), missed))
    if not keys:
        return []

    scale = report["input"]["settings"]["metres_per_world_unit"]
    items = []
    for members in _components(report["source_polygons"], keys):
        old = prior.get(members[0])
        if old and old["faces"] == members and old["unrealized"] == (members[0] in missed):
            items.append(_with_count(old, choices))
            continue
        first = report["faces"][members[0]]
        index, event, states = _representative(report, members, evidence)
        cut = "SURFACE_INTERSECTION" in first["reason_codes"]
        unrealized = index in missed
        finding = first["finding"]
        priority = (0 if finding == UNSAFE else 1 if unrealized else 2 if finding == UNCERTAIN
                    else 3 if cut else 4)
        sources = sorted({s for e in evidence.get(index, ()) for s in e.sources})
        items.append({
            "faces": members, "part": keys[index][0], "finding": finding, "priority": priority,
            "verdict": first["verdict"], "unrealized": unrealized, "reasons": first["reason_codes"],
            "area_cm2": sum(report["faces"][i]["area"] for i in members) * scale**2 * 10_000,
            "chosen": sum(str(i) in choices for i in members), "sources": sources,
            "representative": index, "center": event.center, "witness": event.witness,
            "state": event.state, "states": states,
        })
    return sorted(items, key=lambda r: (r["priority"], -r["area_cm2"], r["faces"][0]))
