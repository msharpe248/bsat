"""Check the independent circuit specifications, sample boundaries and evidence."""
from collections import Counter
import json
import unittest
from pathlib import Path

import circuit_samples
import holdout4
from check_release import RESULTS, audit, audit_host
from release import FOURTH, THIRD, files, score


def priority(x, width, broken):
    start = width // 3
    upper = x & (-1 << start)
    if broken:
        upper &= ~(1 << start)
    eligible = upper or x
    return eligible & -eligible


def request_scan(x, width):
    for offset in range(width):
        bit = 1 << ((width // 3 + offset) % width)
        if bit & x:
            return bit
    return 0


def changed(x, width):
    y = (x + 1) % (1 << width)
    return (x ^ (x >> 1)) ^ (y ^ (y >> 1))


class FourthReleaseTests(unittest.TestCase):
    def test_circuit_oracles(self):
        for w in circuit_samples.WIDTHS:
            start = w // 3
            witness = 3 << start
            self.assertNotEqual(priority(witness, w, True), request_scan(witness, w))
            missing = 1 << (w // 2)
            self.assertEqual(changed(missing - 1, w), missing)
            # Check every possible carry length, wraparound and every
            # singleton request on wide words. Exhaust the small words.
            inputs = set(range(1 << w)) if w <= 12 else {0, witness}
            inputs.update((1 << i) - 1 for i in range(w + 1))
            inputs.update(1 << i for i in range(w))
            for x in inputs:
                self.assertEqual(priority(x, w, False), request_scan(x, w))
                self.assertEqual(bin(changed(x, w)).count("1"), 1)

    def test_selection(self):
        rows = files(FOURTH)
        self.assertEqual(Counter((r["family"], r["expected"]) for r in rows),
                         {("DWP", "sat"): 10, ("DWP", "unsat"): 9,
                          ("Arbiter", "sat"): 10, ("Arbiter", "unsat"): 10,
                          ("Gray", "sat"): 10, ("Gray", "unsat"): 10})
        self.assertEqual({k for k in THIRD if FOURTH[k] != THIRD[k]}, {"suite", "manifest", "sources"})
        self.assertEqual(FOURTH["strata"], ["DWP", "generated"])
        self.assertIsNone(holdout4.project("non-incremental/QF_BV/stp_samples/x.smt2"))
        self.assertIsNone(holdout4.project("non-incremental/QF_BV/dwp_formulas/x.other.smt2"))
        for key in ("sha256", "normalized", "query"):
            data = json.loads(holdout4.MANIFEST.read_text())
            data["files"][0][key] = files(THIRD)[0][key]
            with self.assertRaises(ValueError):
                holdout4.validate(data)
        data = json.loads(holdout4.MANIFEST.read_text())
        next(r for r in data["files"] if r["family"] == "Gray")["bytes"] += 1
        with self.assertRaises(ValueError):
            holdout4.validate(data)

    def test_inventory(self):
        from project_inventory import REASONS
        inventory = json.loads((holdout4.HERE / "holdout-4-projects.json").read_text())
        prior = Counter(r["path"].split("/")[2] for r in holdout4.retired())
        self.assertEqual((len(inventory), len(prior)), (56, 42))
        self.assertEqual(sum(g["files"] for g in inventory.values()), 46191)
        self.assertEqual(sum(prior.values()), 1107)
        for name, row in inventory.items():
            self.assertEqual(row["previous"], prior[name])
            self.assertGreaterEqual(row["files"], row["previous"])
            expected = "retired" if name in prior else REASONS.get(name, "outside-selection")
            self.assertEqual(row["disposition"], expected)

    def test_both_hosts(self):
        result = audit(protocol=FOURTH)
        self.assertFalse(result["both_hosts_pass"])
        self.assertFalse(any(result["consistent_pairwise_wins"].values()))
        for host, data in result["hosts"].items():
            self.assertEqual(data["failures"], [])
            self.assertFalse(data["performance_gate"])
            self.assertEqual(data["timing_gates"], {"all": False, "DWP": True, "generated": False})
            self.assertEqual(data["proofs"], {"drat-trim": 29})
            self.assertEqual(set(data["matches_per_case"]), set(FOURTH["tools"]))
            for name in FOURTH["tools"]:
                self.assertEqual(data["matches_per_case"][name], {5: 59})
                for group, total in (("all", 295), ("sat", 150), ("unsat", 145), ("DWP", 95),
                                     ("generated", 200), ("Gray", 100), ("Arbiter", 100)):
                    self.assertEqual(data["groups"][group][name]["match"], total)
            groups = data["groups"]
            for family in ("Arbiter", "Gray"):
                self.assertGreater(groups[family]["simplify"]["cost_ns"], groups[family]["bitwuzla"]["cost_ns"])
            self.assertLess(groups["DWP"]["simplify"]["cost_ns"], groups["DWP"]["bitwuzla"]["cost_ns"])

    def test_reject_inconsistent_records(self):
        report = json.loads((RESULTS / "holdout-4-ai01.json").read_text())
        with self.assertRaises(ValueError):
            audit_host("ai01", RESULTS / "timed-3-ai02.json", report, protocol=FOURTH)
        key = next(iter(report["proofs"]))
        proof = report["proofs"].pop(key)
        with self.assertRaises(ValueError):
            score(report, protocol=FOURTH)
        report["proofs"][key] = proof
        run = report["rows"][key][0]["runs"]["simplify"]
        run["outcome"] = "unsupported"
        self.assertIn([key, 0, "simplify", "unsupported"], score(report, protocol=FOURTH)["failures"])

    def test_independent_timing_gates(self):
        report = json.loads((RESULTS / "holdout-4-ai01.json").read_text())
        # Synthetic times make the overall result pass even when one stratum fails.
        for item in files(FOURTH):
            for row in report["rows"][item["sha256"]]:
                row["runs"]["bitwuzla"]["wall_s"] = 0.1
                row["runs"]["simplify"]["wall_s"] = 0.2 if item["family"] == "DWP" else 0.01
        result = score(report, protocol=FOURTH)
        self.assertEqual(result["timing_gates"], {"all": True, "generated": True, "DWP": False})
        self.assertFalse(result["performance_gate"])

    def test_development_profiles(self):
        from circuit_profile import cases
        from fetch import digest
        import word_study
        for host in FOURTH["hosts"]:
            base, reuse = [json.loads((RESULTS / f"circuits-1-{mode}-{host}.json").read_text())
                           for mode in ("profile", "reuse")]
            for forced, report in ((False, base), (True, reuse)):
                self.assertEqual(report["host"], host)
                self.assertEqual(report["sources"], FOURTH["sources"])
                self.assertEqual(report["runner"], digest(Path(word_study.__file__)))
                self.assertEqual(report.get("force_reuse", False), forced)
                self.assertEqual(list(report["rows"]), [r["sha256"] for r in cases()])
                for item in cases():
                    key = item["sha256"]
                    row = report["rows"][key]
                    self.assertEqual((row["reply"], row["exit"]), (item["expected"], 0))
                    for field in ("variables", "clauses"):
                        self.assertGreater(row[field], 0)
                        self.assertEqual(row[field], base["rows"][key][field])
            self.assertNotEqual(base["probe"], reuse["probe"])
