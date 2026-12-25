"""Check the source-witness verifier and the recorded mask comparison."""
from collections import Counter
import json
import unittest

from check_release import RESULTS
from disjoint_study import MODES, sample
from external_run import check as external_check
from fetch import REFERENCES, digest
from mask_profile import BASE
from mask_witnesses import WITNESSES, premises, verify
from release import PROTOCOL, check_row
from timed_pair import summarize


def report(label):
    return json.loads((RESULTS / f"clique-1-{label}.json").read_text())


class MaskBoundTests(unittest.TestCase):
    def test_witness_controls(self):
        lines = [b"(set-logic QF_BV)",
                 b"(declare-const p0 (_ BitVec 2))",
                 b"(declare-const p1 (_ BitVec 2))",
                 b"(declare-const p2 (_ BitVec 2))",
                 b"(assert (distinct ((_ extract 0 0) |p0|) #b0))",
                 b"(assert (distinct p1 #b00))",
                 b"(assert (distinct p2 #b00))",
                 b"(assert (= (bvand p0 p1) #b00))",
                 b"(assert (= (bvand p2 p0) #b00))",
                 b"(assert (= (bvand p1 p2) #b00))", b"(check-sat)"]
        names = ["p0", "p1", "p2"]
        graph = premises(b"\n".join(lines))
        verify(graph, names)
        for i in range(4, 10):
            altered = lines.copy()
            altered[i] = b"; " + lines[i]
            with self.assertRaises(ValueError):
                verify(premises(b"\n".join(altered)), names)
        for bad in (["p1", "p1", "p2"], names[:2], names + ["p3"]):
            with self.assertRaises(ValueError):
                verify(graph, bad)
        for old, new in ((b"#b00", b"#b01"), (b"extract 0", b"extract 1"),
                         (b"(check-sat)", b"(pop 1) (check-sat)")):
            with self.assertRaises(ValueError):
                premises(b"\n".join(lines).replace(old, new))

    def test_translation_scope(self):
        masks = {x["sha256"] for x in sample() if x["expected"] == "unsat"}
        witnesses = json.loads(WITNESSES.read_text())
        self.assertEqual(set(witnesses), masks)
        for names in witnesses.values():
            self.assertEqual(len(names), len(set(names)))
        fingerprints = report("dimacs")
        self.assertEqual(fingerprints["control"], BASE)
        self.assertEqual(set(fingerprints["rows"]), {x["sha256"] for x in sample() + sample(True)})
        self.assertEqual({k for k, (a, b) in fingerprints["rows"].items() if a != b}, masks)

    def test_paired_results(self):
        sources = report("dimacs")["sources"]
        for host in PROTOCOL["hosts"]:
            profile = report(f"profile-{host}")
            self.assertEqual(profile["sources"], BASE)
            self.assertEqual(profile["host"], host)
            self.assertEqual(set(profile["rows"]), set(json.loads(WITNESSES.read_text())))
            for r in profile["rows"].values():
                self.assertIn(r["reply"], ("unsat", "unknown"))
                phases = [r[k] for k in ("lower_s", "submit_s", "solve_s")]
                self.assertTrue(min(phases) >= 0 and sum(phases) <= r["cpu_s"] + 0.001)
            for stage in ("paired", "other"):
                result = report(f"{stage}-{host}")
                self.assertEqual((result["host"], result["sources"], result["control"]),
                                 (host, sources, BASE))
                self.assertEqual(result["manifest"], PROTOCOL["manifest"])
                self.assertEqual(result["tools"]["z3"], json.loads(REFERENCES.read_text())["z3"]["binary_sha256"])
                cases = sample(stage == "other")
                self.assertEqual(list(result["rows"]), [c["sha256"] for c in cases])
                proofs, totals = set(), Counter()
                for i, (case, row) in enumerate(zip(cases, result["rows"].values())):
                    self.assertEqual(len(row["trials"]), 2)
                    for j, trial in enumerate(row["trials"]):
                        check_row(case, trial, MODES[::-1] if (i + j) % 2 else MODES)
                        for name, run in trial["runs"].items():
                            self.assertIn(run["outcome"], ("match", "timeout"))
                            if run["outcome"] == "match":
                                totals[name] += 1
                                if name == "after" and case["expected"] == "unsat":
                                    proofs.add(case["sha256"])
                self.assertEqual(set(result["proofs"]), proofs)
                self.assertTrue(all(p[0] == "drat-trim" for p in result["proofs"].values()))
                if stage == "paired":
                    self.assertEqual(totals, {"before": 22, "after": 40})
                else:
                    self.assertEqual(totals, {"before": 9, "after": 9 if host == "ai01" else 8})

    def test_external_evidence(self):
        for host in PROTOCOL["hosts"]:
            candidate = report(f"dev-{host}")
            self.assertEqual(candidate["sources"], report("dimacs")["sources"])
            external_check(candidate)
            for tag, status, count in (("models", "sat", 188), ("proofs", "unsat", 322)):
                evidence = report(f"{tag}-{host}")
                self.assertEqual(evidence["candidate"], digest(RESULTS / f"clique-1-dev-{host}.json"))
                expected = {k for k, r in candidate["rows"].items() if r["simplify"][:2] == ["match", status]}
                self.assertEqual(len(expected), count)
                self.assertEqual(set(evidence["rows"]), expected)
                for row in evidence["rows"].values():
                    if tag == "models":
                        self.assertIn(row[0], ("z3", "bitwuzla", "cvc5"))
                    self.assertRegex(row[-1], "^[0-9a-f]{64}$")

    def test_wide_comparison(self):
        from retired_study import groups
        targets = set(groups())
        self.assertEqual(len(targets), 98)
        shared = None
        for host, candidate, reference in (("ai01", 583, 503), ("ai02", 599, 524)):
            data = report(f"wide-{host}")
            self.assertEqual(data["host"], host)
            self.assertEqual(data["sources"], report("dimacs")["sources"])
            self.assertEqual(data["tools"]["simplify"], report(f"paired-{host}")["tools"]["after"])
            totals = summarize(data)
            self.assertEqual(totals["simplify"]["match"], candidate)
            self.assertEqual(totals["bitwuzla"]["match"], reference)
            for name, counts in totals.items():
                self.assertEqual(counts["match"] + counts["timeout"], 1024)
            rows = data["rows"]
            self.assertTrue(all(rows[k]["runs"]["simplify"]["outcome"] == "match" for k in targets))
            lost = {k for k, row in rows.items() if row["runs"]["simplify"]["outcome"] == "timeout"
                    and row["runs"]["bitwuzla"]["outcome"] == "match"}
            shared = lost if shared is None else shared & lost
        self.assertEqual(len(shared), 28)

    def test_hardware_repeats(self):
        item, = [c for c in sample(True) if c["path"].endswith("/picorv32-check-unrolled-nomem.smt2")]
        for host in PROTOCOL["hosts"]:
            result = report(f"repeat-{host}")
            self.assertEqual(result["sources"], report("dimacs")["sources"])
            self.assertEqual(result["control"], BASE)
            trials = result["rows"][item["sha256"]]
            self.assertEqual(len(trials), 6)
            for j, trial in enumerate(trials):
                check_row(item, trial, MODES[::-1] if j % 2 else MODES)
                self.assertTrue(all(r["outcome"] == "match" for r in trial["runs"].values()))
            proofs = result["proofs"]
            self.assertTrue(all(proofs[n][0] == "drat-trim" for n in MODES))
            self.assertEqual(proofs["before"][3], proofs["after"][3])
