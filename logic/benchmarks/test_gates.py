"""Verify lesson 41 measurements, including the discarded counter policy."""
from collections import Counter
import json
import unittest

from release import PROTOCOL, check_row, files
from word_checks import StudyChecks
from timed_pair import summarize
from word_study import MODES, OVERFLOW, RESULTS, selection


def report(label):
    return json.loads((RESULTS / f"gates-1-{label}.json").read_text())


def items(group):
    return selection(group, "gates")


class GateTests(StudyChecks, unittest.TestCase):
    stage = "gates"

    def test_control(self):
        focus = items("focus")
        self.assertEqual(Counter(x["family"] for x in focus), {"Calypto": 3, "ASP": 3})
        for host in PROTOCOL["hosts"]:
            data = report(f"profile-{host}")
            self.assertEqual((data["host"], data["sources"], data["search_ms"]), (host, OVERFLOW, 2000))
            self.assertEqual(list(data["rows"]), [x["sha256"] for x in focus])
            self.assertEqual(Counter(t["reply"] for t in data["rows"].values()), {"unknown": 5, "unsat": 1})
            for t in data["rows"].values():
                phases = [t[k] for k in ("frontend_s", "lower_s", "submit_s", "solve_s")]
                self.assertTrue(min(phases) >= 0 and sum(phases) <= t["cpu_s"] + 0.001)
                self.assertGreater(t["solve_s"], 1)

    def test_discarded_policy(self):
        final = report("dimacs")
        broad = report("broad-dimacs")
        groups = [items(g) for g in ("focus", "neighbors", "others")] + [files()]
        self.assertEqual([len(g) for g in groups], [6, 134, 7, 41])
        for data, count in ((broad, 73), (final, 25)):
            self.assertEqual(data["control"], OVERFLOW)
            self.assertEqual(list(data["rows"]), [c["sha256"] for g in groups for c in g])
            changed = {k for k, (a, b) in data["rows"].items() if a != b}
            self.assertEqual([sum(c["sha256"] in changed for c in g) for g in groups], [6, count, 0, 0])
        for host, count, totals in (("ai01", 11, (88, 72)), ("ai02", 12, (98, 78))):
            pilot = self.check_pairs(host, "pilot", "focus", (0, count))
            batch = self.check_pairs(host, "broad", "focus", (0, count))
            near = self.check_pairs(host, "broad-neighbors", "neighbors", totals)
            self.assertNotEqual(pilot["sources"], batch["sources"])
            self.assertEqual(near["sources"], batch["sources"])
            self.assertEqual(batch["sources"], broad["sources"])
            self.assertEqual(near["tools"], batch["tools"])
            losses = {k for k, pair in near["rows"].items() if any(
                t["runs"]["before"]["outcome"] == "match" and t["runs"]["after"]["outcome"] == "timeout"
                for t in pair)}
            self.assertEqual(len(losses), 10 if host == "ai01" else 12)
            for key in losses:
                before, after = final["rows"][key]
                self.assertEqual(before, after)

    def test_focus(self):
        data = report("dimacs")
        self.assertEqual(set(data["repeat"]), {c["sha256"] for c in items("focus")})
        for host in PROTOCOL["hosts"]:
            focus = self.check_pairs(host, "focus", "focus", (0, 12))
            self.assertEqual(focus["sources"], data["sources"])
            for key, (before, after) in data["repeat"].items():
                self.assertNotEqual(before, after)
                self.assertEqual(after, focus["proofs"][key][3])

    def test_neighbors(self):
        for host, before, after in (("ai01", 89, 92), ("ai02", 100, 101)):
            focus = report(f"focus-{host}")
            for group, counts in (("neighbors", (before, after)), ("others", (0, 0))):
                data = self.check_pairs(host, group, group, counts)
                self.assertEqual(data["sources"], focus["sources"])
                self.assertEqual(data["tools"], focus["tools"])
                self.assertEqual(len(data["proofs"]), 16 if group == "neighbors" else 0)
                for key, pair in data["rows"].items():
                    if any(t["runs"]["before"]["outcome"] == "match" and
                           t["runs"]["after"]["outcome"] == "timeout" for t in pair):
                        old, new = report("dimacs")["rows"][key]
                        self.assertEqual(old, new)

    def test_isolated(self):
        cases = {c["sha256"]: c for c in items("neighbors")}
        losses = {k for k, pair in report("neighbors-ai02")["rows"].items() if any(
            t["runs"]["before"]["outcome"] == "match" and t["runs"]["after"]["outcome"] == "timeout"
            for t in pair)}
        self.assertEqual(len(losses), 2)
        for host in PROTOCOL["hosts"]:
            data = report(f"repeat-{host}")
            near = report(f"neighbors-{host}")
            for k in ("host", "sources", "control", "tools", "limit_s", "address_space"):
                self.assertEqual(data[k], near[k])
            self.assertEqual(data["core"], near["cores"][0])
            self.assertEqual(set(data["rows"]), losses)
            for key, trials in data["rows"].items():
                self.assertEqual(len(trials), 6)
                self.assertEqual(cases[key]["expected"], "sat")
                for j, t in enumerate(trials):
                    self.assertEqual(t["query"], near["rows"][key][0]["query"])
                    check_row(cases[key], t, MODES[::-1] if j % 2 else MODES)
                    for r in t["runs"].values():
                        self.assertEqual(r["outcome"], "match")

    def test_source_partitions(self):
        from check_control_cases import partitions
        from itertools import product
        from timed import MAC
        evidence = report("source")
        self.assertEqual(evidence["z3"], MAC["z3"])
        sizes = {"problem_14.smt2": (), "problem_10.smt2": (2, 2, 2), "problem_21.smt2": (8, 2)}
        expected = {x["sha256"]: sizes[x["path"].split("/")[-1]] for x in items("focus")
                    if x["family"] == "Calypto"}
        self.assertEqual(set(evidence["rows"]), set(expected))
        for key, limits in expected.items():
            entries = evidence["rows"][key]
            self.assertEqual([tuple(t[0]) for t in entries], list(product(*map(range, limits))))
            self.assertEqual(len({t[1] for t in entries}), len(entries))
            for _, sha, reply in entries:
                self.assertRegex(sha, "^[0-9a-f]{64}$")
                self.assertEqual(reply, "unsat")
        data = (b"(set-logic QF_BV)\n(declare-const s (_ BitVec 1))\n"
                b"(declare-const x (_ BitVec 4))\n(assert (distinct x x))\n(check-sat)\n")
        trials = list(partitions(data))
        self.assertEqual([t[0] for t in trials], [[0], [1]])
        for (v,), query in trials:
            self.assertEqual(query.count(b"(assert "), 2)
            self.assertIn(b"(assert (distinct x x))", query)
            self.assertTrue(query.endswith(b"(assert (= s (_ bv%d 1)))\n(check-sat)\n" % v))

    def test_wide(self):
        from retired_study import groups
        targets = set(groups()) | {c["sha256"] for stage in (False, True, "gates")
                                   for c in selection("focus", stage)}
        self.assertEqual(len(targets), 120)
        misses = []
        for host, candidate, reference in (("ai01", 614, 501), ("ai02", 623, 523)):
            data = report(f"wide-{host}")
            focus = report(f"focus-{host}")
            self.assertEqual((data["host"], data["sources"]), (host, focus["sources"]))
            self.assertEqual(data["tools"]["simplify"], focus["tools"]["after"])
            totals = summarize(data)
            for name, count in (("simplify", candidate), ("bitwuzla", reference)):
                self.assertEqual(totals[name]["match"], count)
                self.assertEqual(totals[name]["timeout"], 1024 - count)
            rows = data["rows"]
            self.assertTrue(all(rows[k]["runs"]["simplify"]["outcome"] == "match" for k in targets))
            misses.append({k for k, t in rows.items() if t["runs"]["simplify"]["outcome"] == "timeout"
                           and t["runs"]["bitwuzla"]["outcome"] == "match"})
        self.assertEqual(len(misses[0] & misses[1]), 9)
        self.assertTrue({c["sha256"] for c in items("others")} <= misses[0] & misses[1])
