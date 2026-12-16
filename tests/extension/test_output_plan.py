"""Frozen, order-sensitive compatibility test for the conservative output."""
import hashlib
import itertools
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "addon"))
from underwhere.core import contracts as c


class Plans(unittest.TestCase):
    def test_small_grid_all_decisions_and_audit_policies(self):
        digest = hashlib.sha256()
        rows = 0
        report = dict(source_polygons=[(0, 1, 4, 3), (1, 2, 5, 4), (3, 4, 7, 6), (4, 5, 8, 7)])
        for mode, policy in (("GENERATE", None), ("AUDIT", c.RESTORE_EXPOSED),
                             ("AUDIT", c.RESTORE_UNRESOLVED), ("AUDIT", "unknown")):
            report.update(input=dict(mode=mode), repair_policy=policy,
                          existing_mask=dict(hidden_faces=[] if mode == "GENERATE" else [0, 1, 2]))
            for labels in itertools.product((c.KEEP, c.REVIEW, c.CANDIDATE), repeat=4):
                report["faces"] = [dict(face=i, verdict=v, area=(i+1)/11, triangles=2)
                                   for i, v in enumerate(labels)]
                for actions in itertools.product(("", "KEEP", "HIDE"), repeat=4):
                    report["overrides"] = {str(i): v for i, v in enumerate(actions) if v}
                    plan = c.output_plan(report)
                    digest.update((json.dumps(plan, separators=(",", ":")) + "\n").encode("ascii"))
                    rows += 1
                    hidden, requested = set(plan["hidden_faces"]), set(plan["requested_faces"])
                    manual = {i for i, a in enumerate(actions) if a == "HIDE"}
                    self.assertLessEqual(hidden, requested)
                    self.assertEqual(c.output_feedback(dict(report, output_plan=plan)), {
                        "manual_unrealized_faces": sorted(manual-hidden),
                        "auto_unrealized_count": len(requested-hidden-manual),
                        "realized_manual_risk_count": sum(labels[i] != c.CANDIDATE for i in manual & hidden),
                    })
        self.assertEqual(rows, 26244)
        # Full plan including key order, calculated from 1.2.0.
        self.assertEqual(digest.hexdigest(), "5a4561fe7a53cca27a7078f79b5809ca2e827812a2976f5f6b4ce3b35eecd0e8")

    def test_previous_copy_requires_identical_face_and_vertex_ids(self):
        plan = dict(hidden_faces=[4], removed_vertices=[6])
        report = dict(output_plan=plan, outputs=[])
        self.assertFalse(c.last_output_matches(report))
        report["outputs"].append(dict(plan=dict(plan, repair_policy="previous")))
        self.assertTrue(c.last_output_matches(report))
        for old in (dict(plan, hidden_faces=[5]), dict(plan, removed_vertices=[7]), {}, None):
            report["outputs"].append(dict(plan=old))
            self.assertFalse(c.last_output_matches(report))
