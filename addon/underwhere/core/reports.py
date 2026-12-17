"""Allowlisted diagnostics suitable for public issues; never include source geometry."""
from collections import Counter


def shared_report(report):
    return {
        "schema_version": report["schema_version"], "report_kind": "SHAREABLE_SUMMARY",
        "extension_version": report["extension_version"], "method": report["method"],
        "environment": {"blender": report["environment"]["blender"]},
        "scope": report["input"]["settings"].get("scope", "CURRENT_POSE_ONLY"),
        "sampled_state_count": len(report.get("sampled_states", [None])),
        "sampled_states": [{"frame": state["frame"], "subframe": state["subframe"]}
                           for state in report.get("sampled_states", [])],
        "current_pose_always_included": report["input"]["settings"].get("current_pose_always_included", False),
        "counts": report["counts"], "findings": report["findings"],
        "reason_counts": dict(Counter(code for f in report["faces"] for code in f["reason_codes"])),
        "output": {key: report["output_plan"][key] for key in
                   ("hidden_polygon_count", "hidden_triangle_count")},
        "repair_policy": report["output_plan"].get("repair_policy"),
        "retained_uncertain_count": len(report["output_plan"].get("retained_uncertain_faces", [])),
        "existing_mask_hidden_count": len(report.get("existing_mask", {}).get("hidden_faces", [])),
        "user_assumed_opaque_material_count": len(report.get("assumptions", {}).get("opaque_materials", [])),
        "assumption_dependent_candidate_count": report.get("assumptions", {}).get("dependent_candidate_faces", 0),
        "occluder_issue_counts": dict(Counter(code for issue in report.get("occluder_issues", [])
                                             for code in issue["reason_codes"])),
        "timings_seconds": report["timings_seconds"], "limitations": report["limitations"],
        "warnings": report["warnings"],
    }


def review_summary(report):
    """An explicitly selected, versioned extension. Only aggregate counts leave the session."""
    summary = shared_report(report)
    plan = report["output_plan"]
    regions = report.get("regions", ())
    review = {
        "body_faces": len(report["faces"]),
        "requested_faces": len(plan["requested_faces"]),
        "shared_vertex_residuals": len(plan["kept_at_shared_vertices"]),
        "manual_residuals": sum(report["overrides"].get(str(i)) == "HIDE"
                                for i in plan["kept_at_shared_vertices"]),
        "regions": len(regions),
        "intersection_regions": sum("SURFACE_INTERSECTION" in r["reasons"] for r in regions),
        "affected_faces": sum(len(r["faces"]) for r in regions),
        "direct_removal": plan.get("output_mode") == "FACE",
    }
    if check := report.get("recheck"):
        review["last_recheck"] = {
            "copy": bool(check["actual"]), "limited": any(f["limited"] for f in check["frames"]),
            "rays": sum(f["rays"] for f in check["frames"]),
            "changed_rays": sum(f["changed"] for f in check["frames"]),
            "lost_faces": len(check["lost"]), "revealed_faces": len(check["behind"]),
        }
        if check.get("uses_assumptions"):
            review["last_recheck"]["lost_without_assumptions"] = len(check["without_assumptions"])
    summary.update(schema_version="1.8.0", review=review)
    return summary
