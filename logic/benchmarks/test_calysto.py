"""Verify the retired Calysto experiments independently of the release score."""
from collections import Counter
import json
from pathlib import Path
import unittest

import calysto_ablation
import calysto_pair
import calysto_scope
from calysto_study import cases
from check_release import RESULTS
from fetch import digest, REFERENCES
from release import THIRD, check_row, files
from retired_study import groups
from timed_pair import summarize
from word_study import selection


def report(label):
    return json.loads((RESULTS / f"calysto-1-{label}.json").read_text())


class EquationTests(unittest.TestCase):
    def test_scope(self):
        data = report("scope")
        self.assertEqual(data["runner"], digest(Path(calysto_scope.__file__)))
        self.assertEqual(data["control"], THIRD["sources"])
        self.assertEqual(data["sources"], report("paired-ai01")["sources"])
        for group, size in [("dev", 27), ("external", 512), ("holdout-1", 1024), ("holdout-2", 41)]:
            self.assertEqual(len(data[group]), size)
            self.assertEqual([v for v in data[group].values() if v is not None],
                             ["same diagnostic"] * (2 if group == "external" else 0))
        self.assertEqual(set(data["holdout-1"]), set(report("wide-ai01")["rows"]))
        self.assertEqual(set(data["holdout-2"]), {item["sha256"] for item in files()})
        self.assertEqual(set(data["holdout-3"]), {item["sha256"] for item in files(THIRD)})
        changes = {k: v for k, v in data["holdout-3"].items() if v}
        self.assertEqual(set(changes), {item["sha256"] for item in cases()})
        profile = report("profile-ai01")["rows"]
        for key, (old, new) in changes.items():
            self.assertEqual(old, [profile[key]["variables"], profile[key]["clauses"]])
            for x, y in zip(old, new):
                self.assertTrue(0 < y < x)
        self.assertEqual([sum(v[i][1] for v in changes.values()) for i in (0, 1)], [24017456, 14798691])

    def test_ablation(self):
        modes = calysto_ablation.MODES
        for host, totals in [("ai01", [11, 10, 11, 11, 11, 12, 18, 17, 17]),
                             ("ai02", [11, 10, 13, 11, 11, 12, 16, 17, 17])]:
            data = report("ablation-" + host)
            self.assertEqual(data["runner"], digest(Path(calysto_ablation.__file__)))
            self.assertEqual(data["sources"], THIRD["sources"])
            self.assertEqual(data["instrumented"], report("ablation-ai01")["instrumented"])
            self.assertEqual(data["checker"], report("paired-" + host)["tools"]["z3"])
            self.assertEqual(data["host"], host)
            self.assertEqual(list(data["rows"]), [c["sha256"] for c in cases()])
            counts = Counter()
            for i, case in enumerate(cases()):
                j = i % len(modes)
                row = data["rows"][case["sha256"]]
                check_row(case, row, modes[j:] + modes[:j])
                for name, run in row["runs"].items():
                    self.assertIn(run["outcome"], ("match", "timeout"))
                    counts[name] += run["outcome"] == "match"
            self.assertEqual([counts[n] for n in modes], totals)

    def test_paired(self):
        pins = json.loads(REFERENCES.read_text())
        for host, before, after in [("ai01", 34, [42, 42, 42]), ("ai02", 33, [41, 40, 40])]:
            data = report("paired-" + host)
            self.assertEqual(data["host"], host)
            # The historical runner predates the six-pass eventlog comparison.
            self.assertEqual(data["runner"], "d005482b5c816607a614a31f3e73784298794f6011650177171013deea156898")
            self.assertEqual(data["control"], THIRD["sources"])
            self.assertEqual(data["sources"], report("scope")["sources"])
            for key in ("limit_s", "address_space", "cores", "manifest"):
                self.assertEqual(data[key], THIRD[key])
            for key in ("bitwuzla", "z3"):
                self.assertEqual(data["tools"][key], pins[key]["binary_sha256"])
            self.assertEqual(list(data["rows"]), [c["sha256"] for c in files(THIRD)])
            self.assertEqual(set(data["proofs"]), {c["sha256"] for c in files(THIRD) if c["expected"] == "unsat"})
            for proof in data["proofs"].values():
                self.assertEqual(proof[0], "drat-trim")
                self.assertTrue(all(0 < s <= THIRD["proof_s"] for s in proof[1:3]))
                for key in proof[3:]:
                    self.assertRegex(key, "^[0-9a-f]{64}$")
            counts = Counter()
            for i, case in enumerate(files(THIRD)):
                trials = data["rows"][case["sha256"]]
                self.assertEqual(len(trials), 3)
                for j, row in enumerate(trials):
                    check_row(case, row, calysto_pair.order(i, j))
                    runs = row["runs"]
                    if runs["before"]["outcome"] == "match":
                        self.assertEqual(runs["after"]["outcome"], "match")
                    for name, run in runs.items():
                        self.assertIn(run["outcome"], ("match", "timeout"))
                        self.assertEqual(run["wall_s"] > THIRD["limit_s"], run["outcome"] == "timeout")
                        counts[name, j] += run["outcome"] == "match"
            for name, expected in [("before", [before] * 3), ("after", after), ("bitwuzla", [42] * 3)]:
                self.assertEqual([counts[name, j] for j in range(3)], expected)

    def test_development(self):
        tracked = set(groups()) | {c["sha256"] for stage in (False, True, "gates", "loops", "residual", "border")
                                   for c in selection("focus", stage)}
        self.assertEqual(len(tracked), 130)
        for host, wins, ref in [("ai01", 641, 502), ("ai02", 650, 521)]:
            data = report("wide-" + host)
            batch = report("paired-" + host)
            for key in ("host", "sources", "backend"):
                self.assertEqual(data[key], batch[key])
            self.assertEqual(data["tools"]["simplify"], batch["tools"]["after"])
            totals = summarize(data)
            for name, count in (("simplify", wins), ("bitwuzla", ref)):
                self.assertEqual((totals[name]["match"], totals[name]["timeout"]), (count, 1024 - count))

            def solved(r):
                return {k for k, row in r["rows"].items() if row["runs"]["simplify"]["outcome"] == "match"}

            previous = json.loads((RESULTS / f"border-1-wide-{host}.json").read_text())
            self.assertEqual(solved(previous), solved(data))
            self.assertTrue(tracked <= solved(data))
