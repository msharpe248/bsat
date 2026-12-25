"""Recheck the third evaluation and exercise its separation and scoring rules."""
from collections import Counter
import json
import unittest

from calysto_study import cases
from check_release import RESULTS, audit, audit_host
import holdout3
from release import PROTOCOL, THIRD, files, score


class ThirdReleaseTests(unittest.TestCase):
    def test_selection(self):
        rows = files(THIRD)
        self.assertEqual(Counter((c["family"], c["expected"]) for c in rows),
                         {("Crafted", "unsat"): 10, ("Crafted", "sat"): 2,
                          ("Engler", "sat"): 10, ("Calysto", "sat"): 10, ("Calysto", "unsat"): 10})
        self.assertEqual({c["license"] for c in rows}, {"unspecified"})
        self.assertEqual({k for k in PROTOCOL if PROTOCOL[k] != THIRD[k]}, {"suite", "manifest", "sources"})
        old = holdout3.retired()
        for field in ("sha256", "normalized"):
            for other in (old[0], old[-1]):
                spec = json.loads(holdout3.MANIFEST.read_text())
                spec["files"][0][field] = other[field]
                with self.assertRaises(ValueError):
                    holdout3.validate(spec)
        spec = json.loads(holdout3.MANIFEST.read_text())
        spec["files"].reverse()
        with self.assertRaises(ValueError):
            holdout3.validate(spec)

    def test_reject_changed_evidence(self):
        path = RESULTS / "holdout-3-ai01.json"
        data = json.loads(path.read_text())
        with self.assertRaises(ValueError):
            score(data)
        with self.assertRaises(ValueError):
            audit_host("ai01", RESULTS / "timed-2-ai02.json", data, protocol=THIRD)
        key = next(iter(data["rows"]))
        trial = data["rows"][key][0]
        trial["runs"]["simplify"] = dict(outcome="unsupported", exit=1, wall_s=0.1, cpu_s=0.1,
                                          rss_kib=512, output_bytes=0)
        self.assertIn([key, 0, "simplify", "unsupported"], score(data, protocol=THIRD)["failures"])
        data = json.loads(path.read_text())
        data["rows"][key].pop()
        with self.assertRaises(ValueError):
            score(data, protocol=THIRD)

    def test_comparison(self):
        result = audit(protocol=THIRD)
        self.assertFalse(result["both_hosts_pass"])
        self.assertEqual(len(result["consistent_pairwise_wins"]["bitwuzla"]), 8)
        for host, count in (("ai01", 34), ("ai02", 33)):
            report = result["hosts"][host]
            self.assertFalse(report["performance_gate"])
            self.assertEqual(report["failures"], [])
            self.assertEqual(report["proofs"], {"drat-trim": 18})
            self.assertEqual(report["matches_per_case"]["simplify"], {5: count, 0: 42 - count})
            groups = report["groups"]
            ref = groups["all"]["bitwuzla"]
            self.assertEqual(ref["match"], 210)
            for name, stat in groups["all"].items():
                self.assertEqual(stat["match"] + stat["timeout"], 210)
                self.assertEqual(stat["timeout"], groups["Calysto"][name]["timeout"])
            candidate = groups["all"]["simplify"]
            self.assertLess(100 * candidate["match"], THIRD["min_solved_pct"] * ref["match"])
            self.assertGreater(100 * candidate["cost_ns"], THIRD["max_par2_pct"] * ref["cost_ns"])
            for i in range(1, 6):
                self.assertEqual(groups[f"pass-{i}"]["simplify"]["match"], count)

    def test_profiles(self):
        expected = {c["sha256"]: c["expected"] for c in cases()}
        for host, sat in (("ai01", 8), ("ai02", 6)):
            reports = []
            for mode, matches in (("profile", sat), ("reuse", 9)):
                data = json.loads((RESULTS / f"calysto-1-{mode}-{host}.json").read_text())
                self.assertEqual((data["host"], data["sources"]), (host, THIRD["sources"]))
                self.assertEqual((data["search_ms"], data["wall_s"]), (2000, 10))
                self.assertEqual(data.get("force_reuse", False), mode == "reuse")
                rows = data["rows"]
                self.assertEqual(rows.keys(), expected.keys())
                self.assertEqual(Counter(r["reply"] for r in rows.values()),
                                 {"sat": matches, "unsat": 10, "unknown": 10 - matches})
                for key, row in rows.items():
                    self.assertEqual(row["exit"], 0)
                    self.assertIn(row["reply"], (expected[key], "unknown"))
                    for field in ("cpu_s", "wall_s", "variables", "clauses"):
                        self.assertGreater(row[field], 0)
                reports.append(data)
            first, second = reports
            self.assertEqual(first["runner"], second["runner"])
            self.assertNotEqual(first["probe"], second["probe"])
            for key in expected:
                for field in ("variables", "clauses"):
                    self.assertEqual(first["rows"][key][field], second["rows"][key][field])
