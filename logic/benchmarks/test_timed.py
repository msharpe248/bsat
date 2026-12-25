"""Offline controls for full assignments, timed runs and the frozen holdout."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from fetch import HERE, REFERENCES
from check_release import RESULTS, audit, audit_host
import disjoint_study
import holdout2
import release
import timed
from timed_models import constraints, prepare


class TimedTests(unittest.TestCase):
    def test_linux_evaluation(self):
        summary = audit()
        self.assertFalse(summary["both_hosts_pass"])
        for host, solved, reference, replayed in [("ai01", 25, 35, 40), ("ai02", 23, 45, 50)]:
            result = summary["hosts"][host]
            self.assertFalse(result["performance_gate"])
            self.assertEqual(result["failures"], [])
            self.assertEqual(result["proofs"], {"drat-trim": 4})
            groups = result["groups"]
            self.assertEqual(sum(v["match"] for v in groups["sat"].values()), replayed)
            self.assertEqual(groups["all"]["simplify"]["match"], solved)
            self.assertEqual(groups["all"]["bitwuzla"]["match"], reference)
            self.assertEqual(groups["Bouvier"]["simplify"]["match"], 0)
            self.assertLessEqual(groups["all"]["simplify"]["cost_ns"] * 100,
                                 groups["all"]["bitwuzla"]["cost_ns"] * 110)
        report = json.loads((RESULTS / "holdout-2-ai01.json").read_text())
        with self.assertRaises(ValueError):
            audit_host("ai01", RESULTS / "timed-1-ai02.json", report)
        report["tools"]["default"] = "0" * 64
        with self.assertRaises(ValueError):
            audit_host("ai01", RESULTS / "timed-1-ai01.json", report)

    def test_mask_studies(self):
        sources = {}
        for host in release.PROTOCOL["hosts"]:
            for stage in ("disjoint", "mask", "other"):
                report = json.loads((RESULTS / f"{stage}-1-{host}.json").read_text())
                self.assertEqual(report["host"], host)
                self.assertEqual(report["control"], release.PROTOCOL["sources"])
                self.assertEqual(report["manifest"], release.PROTOCOL["manifest"])
                self.assertEqual(sources.setdefault(stage, report["sources"]), report["sources"])
                self.assertEqual(report["tools"]["z3"], json.loads(REFERENCES.read_text())["z3"]["binary_sha256"])
                cases = disjoint_study.sample(stage == "other")
                self.assertEqual(list(report["rows"]), [r["sha256"] for r in cases])
                proofs, matches = set(), Counter()
                for i, (item, row) in enumerate(zip(cases, report["rows"].values())):
                    self.assertEqual(len(row["trials"]), 2)
                    for field in ("variables", "clauses"):
                        old, new = [row["sizes"][n][field] for n in disjoint_study.MODES]
                        if stage != "other":
                            self.assertLess(new, old)
                    for j, trial in enumerate(row["trials"]):
                        names = disjoint_study.MODES
                        release.check_row(item, trial, names[::-1] if (i + j) % 2 else names)
                        for name, run in trial["runs"].items():
                            self.assertIn(run["outcome"], ("match", "timeout", "resource"))
                            if run["outcome"] == "match":
                                matches[name] += 1
                                if name == "after" and item["expected"] == "unsat":
                                    proofs.add(item["sha256"])
                self.assertEqual(set(report["proofs"]), proofs)
                for proof in report["proofs"].values():
                    self.assertEqual(proof[0], "drat-trim")
                if stage != "other":
                    self.assertEqual(matches["before"], 0)
                    self.assertEqual(matches["after"], 4 if stage == "disjoint" else 22)
        self.assertEqual(sources["mask"], sources["other"])
        self.assertNotEqual(sources["mask"], sources["disjoint"])

    def test_assignment(self):
        data = b"""; (check-sat)
        (set-logic QF_BV)
        (set-info :source "a ""quoted"" (declare-const p Bool) and (check-sat)")
        (set-info :status sat)
        (declare-const |b ; (check-sat)| Bool)
        (declare-fun x () (_ BitVec 4))
        (define-fun alias () Bool |b ; (check-sat)|)
        (check-sat) (exit)"""
        query, body, inputs = prepare(data, "sat")
        self.assertNotIn(b":status", body)
        self.assertTrue(query.endswith(b"(check-sat)\n(get-value (|b ; (check-sat)| x))\n"))
        for literal in (b"#xF", b"#b1111", b"(_ bv15 4)"):
            out = b"sat ((|x| " + literal + b") (|b ; (check-sat)| false))"
            self.assertEqual(constraints(out, inputs),
                             b"(assert (= |b ; (check-sat)| false))\n(assert (= x #b1111))\n")
        with self.assertRaises(ValueError):
            prepare(data, "unsat")
        for extra in (b"(check-sat)", b"(get-model)", b"|"):
            with self.assertRaises(ValueError):
                prepare(data + extra, "sat")

    def test_invalid_assignments(self):
        inputs = {b"x": (b"x", 4), b"b": (b"b", 0)}
        for reply in (b"((x #xf))", b"((x #xf) (|x| #x0))", b"((x #x0) (a true))",
                      b"((x #b1) (b true))", b"((x #xff) (b true))", b"((x #x1) (b #b1))",
                      b"((x (_ bv16 4)) (b true))", b"((x (_ bv1 8)) (b true))",
                      b"((x #xf) (b true)) (exit)", b"((x #xf) (b false))|", b"()",
                      b"((x (bvnot #x0)) (b true))"):
            with self.subTest(reply=reply), self.assertRaises(ValueError):
                constraints(b"sat " + reply, inputs)
        self.assertEqual(constraints(b"sat ((true true))", {}), b"")
        with self.assertRaises(ValueError):
            constraints(b"sat ((true false))", {})
        self.assertEqual(timed.outcome({"exit": 1}, b"unsat\n(error)", b"", True, "sat"),
                         "disagreement")

    def test_replay(self):
        data = b"(set-logic QF_BV) (declare-const x Bool) (assert x) (check-sat)"
        key = hashlib.sha256(data).hexdigest()
        item = dict(sha256=key, expected="sat", path="example")
        commands = {"simplify": ["candidate"], "z3": ["checker"]}
        calls = []

        def run(argv, seconds):
            script = argv[-1].read_bytes()
            calls.append((argv[0], seconds))
            if argv[0] == "candidate":
                self.assertIn(b"(get-value (x))", script)
                answer = b"sat ((x false))"
            else:
                self.assertIn(b"(assert (= x false))", script)
                self.assertNotIn(b"get-value", script)
                answer = b"unsat"
            return {"exit": 0, "wall_s": 0.01}, answer, b"", False

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / (key + ".smt2")).write_bytes(data)
            row = timed.run_case(item, ["simplify"], commands, run, root)
            self.assertEqual(calls, [("candidate", timed.LIMIT), ("checker", timed.CHECK_S)])
            self.assertEqual(row["runs"]["simplify"]["outcome"], "invalid_model")
            with self.assertRaises(ValueError):
                timed.run_case(dict(item, query="0" * 64), ["simplify"], commands, run, root)

    def test_manifest(self):
        rows = release.files()
        self.assertEqual(Counter(r["family"] for r in rows),
                         {"Bouvier": 20, "Mann": 7, "fmbench": 13, "Favaro": 1})
        spec = json.loads(holdout2.MANIFEST.read_text())
        spec["files"][0]["normalized"] = holdout2.retired()[0]["normalized"]
        with self.assertRaises(ValueError):
            holdout2.validate(spec)

    def test_release_accounting(self):
        # Construct metrics without reading or solving any holdout inputs.
        pins = json.loads(REFERENCES.read_text())
        fake = dict(host="ai01", protocol=release.PROTOCOL, rows={}, proofs={},
                    tools={n: p["binary_sha256"] for n, p in pins.items()})
        for i, item in enumerate(release.files()):
            key = item["sha256"]
            trials = fake["rows"][key] = []
            for j in range(5):
                runs = {}
                for name in timed.order(i, len(timed.CORES), j):
                    metrics = dict(wall_s=0.1, cpu_s=0.09, rss_kib=1024, exit=0, outcome="match")
                    runs[name] = dict(metrics, output_bytes=5)
                    if item["expected"] == "sat":
                        checker = "bitwuzla" if name == "z3" else "z3"
                        runs[name].update(assignment="a" * 64, replay=dict(metrics, solver=checker),
                                          output_bytes=15)
                    else:
                        fake["proofs"][key] = ["drat-trim", 1, 2, "a" * 64, "b" * 64]
                trials.append(dict(query=item["query"], inputs=1, runs=runs))
            self.assertEqual({next(iter(t["runs"])) for t in trials}, set(timed.TOOLS))
        self.assertTrue(release.score(fake)["performance_gate"])
        sat = next(v for k, v in fake["rows"].items() if k not in fake["proofs"])
        result = sat[0]["runs"]["simplify"]
        result["replay"]["solver"] = "simplify"
        with self.assertRaises(ValueError):
            release.score(fake)
        result["replay"]["solver"] = "z3"
        result["outcome"] = "invalid_model"
        scores = release.score(fake)
        self.assertFalse(scores["performance_gate"])
        self.assertAlmostEqual(scores["groups"]["all"]["simplify"]["par2_s"], (204 * 0.1 + 2) / 205)
        result["outcome"] = "match"
        next(iter(fake["proofs"].values()))[0] = "unverified"
        self.assertFalse(release.score(fake)["performance_gate"])
        sat.pop()
        with self.assertRaises(ValueError):
            release.score(fake)

    def test_retired_pilot(self):
        path = HERE.parent / "benchmark_results/timed-1-macos.json"
        report = json.loads(path.read_text())
        counts = release.check_pilot(report, mac=True)
        self.assertEqual([(counts[n, "sat"], counts[n, "unsat"]) for n in timed.TOOLS],
                         [(22, 18), (25, 24), (22, 23), (16, 17), (22, 18)])
        with self.assertRaises(ValueError):
            release.check_pilot(report)
        runs = [r for row in report["rows"].values() for r in row["runs"].values() if "replay" in r]
        self.assertEqual(sum(r["output_bytes"] > 65536 for r in runs), 4)
        runs[0]["replay"]["outcome"] = "timeout"
        with self.assertRaises(ValueError):
            release.check_pilot(report, mac=True)


if __name__ == "__main__":
    unittest.main()
