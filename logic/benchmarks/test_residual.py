"""Audit the route proof, altered source models and carry experiments."""
from collections import Counter
import json
from pathlib import Path
import unittest

from fetch import digest
from release import PROTOCOL, files
from retired_study import groups
from timed import MAC
from timed_pair import summarize
from word_checks import StudyChecks
from word_study import LOOPS, RESULTS, selection


class ResidualTests(StudyChecks, unittest.TestCase):
    stage = "residual"

    def test_scope_and_proofs(self):
        data = self.report("dimacs")
        self.assertEqual(data["control"], LOOPS)
        focus = selection("focus", self.stage)
        neighbors = selection("neighbors", self.stage)
        self.assertEqual([len(focus), len(neighbors), len(selection("others", self.stage))], [4, 144, 0])
        self.assertEqual(list(data["rows"]), [c["sha256"] for c in focus + neighbors + files()])
        changed = {k for k, (a, b) in data["rows"].items() if a != b}
        self.assertEqual(Counter(c["family"] for c in focus + neighbors if c["sha256"] in changed),
                         {"VS3": 9, "FFT": 4, "Buchwald": 1})
        self.assertEqual(len(changed), 14)
        self.assertEqual(set(data["repeat"]), {c["sha256"] for c in focus})
        for host, counts in (("ai01", (0, 6)), ("ai02", (1, 7))):
            batch = self.check_pairs(host, "focus", "focus", counts)
            self.assertEqual(data["sources"], batch["sources"])
            for c in focus:
                key = c["sha256"]
                before, after = data["repeat"][key]
                self.assertEqual(before != after, c["family"] != "float")
                if c["family"] != "float":
                    self.assertTrue(all(r["runs"]["after"]["outcome"] == "match" for r in batch["rows"][key]))
                if key in batch["proofs"]:
                    self.assertEqual(after, batch["proofs"][key][3])

    def test_controls(self):
        evidence = self.report("source")
        target, = [c for c in selection("focus", self.stage) if c["family"] == "Buchwald"]
        self.assertEqual(evidence["sources"], self.report("dimacs")["sources"])
        self.assertEqual((evidence["original"], evidence["reference"]), (target["sha256"], "unsat"))
        for tool in ("bitwuzla", "z3"):
            self.assertEqual(evidence["tools"][tool], MAC[tool])
        rows = evidence["rows"]
        self.assertEqual(set(rows), {"low", "high", "load", "increment"})
        for row in rows.values():
            self.assertEqual((row["inputs"], row["replay"]), (38, "sat"))
        for field in ("query", "fixed"):
            self.assertEqual(len({r[field] for r in rows.values()}), 4)
            for row in rows.values():
                self.assertRegex(row[field], "^[0-9a-f]{64}$")

    def test_pilots(self):
        for host, base, wins, neighbors in (("ai01", 0, 7, (108, 102)), ("ai02", 1, 6, (115, 110))):
            pilot = self.check_pairs(host, "pilot", "focus", (base, wins))
            near = self.check_pairs(host, "pilot-neighbors", "neighbors", neighbors)
            self.assertEqual((pilot["sources"], pilot["tools"]), (near["sources"], near["tools"]))
            second = self.check_pairs(host, "second", "focus", (base, 6))
            final = self.report("dimacs")
            self.assertEqual(len({pilot["sources"], second["sources"], final["sources"]}), 3)
            losses = set()
            for c in selection("neighbors", self.stage):
                key = c["sha256"]
                trials = near["rows"][key]
                if all(t["runs"]["before"]["outcome"] == "match" and
                       t["runs"]["after"]["outcome"] == "timeout" for t in trials):
                    losses.add(Path(c["path"]).name)
                    self.assertEqual(*final["rows"][key])
            expected = {"sine.6.0.i.smt2", "sine.7.0.i.smt2"}
            if host == "ai01":
                expected.add("Sz512_15128_7.smt2")
            self.assertEqual(losses, expected)

    def test_wide(self):
        tracked = set(groups()) | {c["sha256"] for stage in (False, True, "gates", "loops")
                                   for c in selection("focus", stage)}
        self.assertEqual(len(tracked), 124)
        focus = selection("focus", self.stage)
        shared = []
        for host, candidate, reference in (("ai01", 631, 501), ("ai02", 641, 520)):
            data = self.report(f"wide-{host}")
            pairs = self.report(f"focus-{host}")
            self.assertEqual((data["host"], data["sources"]), (host, pairs["sources"]))
            self.assertEqual(data["tools"]["simplify"], pairs["tools"]["after"])
            totals = summarize(data)
            for name, count in (("simplify", candidate), ("bitwuzla", reference)):
                self.assertEqual(totals[name]["match"], count)
                self.assertEqual(totals[name]["timeout"], 1024 - count)
            solved = {k for k, r in data["rows"].items() if r["runs"]["simplify"]["outcome"] == "match"}
            self.assertTrue(tracked <= solved)
            self.assertEqual({c["family"] for c in focus if c["sha256"] in solved}, {"Buchwald", "FFT"})
            prior = json.loads((RESULTS / f"loops-1-wide-{host}.json").read_text())
            old = {k for k, r in prior["rows"].items() if r["runs"]["simplify"]["outcome"] == "match"}
            self.assertEqual(len(old - solved), 1)
            shared.append({k for k, r in data["rows"].items() if r["runs"]["bitwuzla"]["outcome"] == "match"} - solved)
        self.assertEqual(shared[0] & shared[1], {c["sha256"] for c in focus if c["family"] in ("VS3", "float")})

    def test_neighbors(self):
        for host, totals, count in (("ai01", (108, 108), 9), ("ai02", (114, 115), 11)):
            data = self.check_pairs(host, "neighbors", "neighbors", totals)
            focus = self.report(f"focus-{host}")
            self.assertEqual((data["tools"], data["sources"]), (focus["tools"], focus["sources"]))
            self.assertEqual(len(data["proofs"]), count)
            dimacs = self.report("dimacs")
            for key, pair in data["rows"].items():
                if any(t["runs"]["before"]["outcome"] != t["runs"]["after"]["outcome"] for t in pair):
                    self.assertEqual(*dimacs["rows"][key])

    def test_repeats(self):
        from gate_repeat import residual_cases
        from release import check_row
        from word_study import MODES
        cases = {c["sha256"]: c for c in residual_cases()}
        for host in PROTOCOL["hosts"]:
            data = self.report(f"repeat-{host}")
            wide = self.report(f"wide-{host}")
            prior = json.loads((RESULTS / f"loops-1-wide-{host}.json").read_text())
            focus = self.report(f"focus-{host}")
            for k in ("host", "sources", "control", "tools", "limit_s", "address_space"):
                self.assertEqual(data[k], focus[k])
            self.assertEqual(data["core"], focus["cores"][0])
            self.assertEqual(set(data["rows"]), set(cases))
            losses = {k for k, r in wide["rows"].items() if r["runs"]["simplify"]["outcome"] == "timeout"
                      and prior["rows"][k]["runs"]["simplify"]["outcome"] == "match"}
            self.assertTrue(losses <= set(cases))
            for key, trials in data["rows"].items():
                self.assertEqual(len(trials), 6)
                totals = Counter()
                for j, trial in enumerate(trials):
                    self.assertEqual(trial["query"], wide["rows"][key]["query"])
                    check_row(cases[key], trial, MODES[::-1] if j % 2 else MODES)
                    for mode, run in trial["runs"].items():
                        self.assertIn(run["outcome"], ("match", "timeout"))
                        totals[mode] += run["outcome"] == "match"
                miss = host == "ai01" and cases[key]["family"] == "VS3"
                self.assertEqual((totals["before"], totals["after"]), (5 if miss else 6, 6))
