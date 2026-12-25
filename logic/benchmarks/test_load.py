"""Audit the search policies, matched translations and full-load comparison."""
from collections import Counter
import json
import unittest

from gate_repeat import load_cases
from release import PROTOCOL, check_row, files
from retired_study import groups
from timed_pair import summarize
from word_checks import StudyChecks
from word_study import MODES, RESIDUAL, RESULTS, selection


class LoadTests(StudyChecks, unittest.TestCase):
    stage = "load"

    def test_pairs(self):
        data = self.report("dimacs")
        self.assertEqual(data["control"], RESIDUAL)
        focus = selection("focus", self.stage)
        neighbors = selection("neighbors", self.stage)
        self.assertEqual((len(focus), len(neighbors), selection("others", self.stage)), (2, 126, []))
        self.assertEqual(list(data["rows"]), [c["sha256"] for c in focus + neighbors + files()])
        self.assertEqual(set(data["repeat"]), {c["sha256"] for c in focus})
        for section in ("rows", "repeat"):
            for before, after in data[section].values():
                self.assertEqual(before, after)
        for host, wins, counts in (("ai01", 3, (100, 102)), ("ai02", 4, (106, 107))):
            pairs = self.check_pairs(host, "focus", "focus", (wins, 4))
            near = self.check_pairs(host, "neighbors", "neighbors", counts)
            self.assertEqual(data["sources"], pairs["sources"])
            for field in ("sources", "tools"):
                self.assertEqual(pairs[field], near[field])
            for key, proof in pairs["proofs"].items():
                self.assertEqual(proof[3], data["repeat"][key][1])

    def test_profiles(self):
        items = {c["sha256"]: c for c in selection("focus", self.stage)}
        for host in PROTOCOL["hosts"]:
            pairs = self.report(f"focus-{host}")
            before = self.report(f"profile-{host}")
            after = self.report(f"after-{host}")
            for data, source in ((before, RESIDUAL), (after, pairs["sources"])):
                self.assertEqual((data["host"], data["sources"], data["search_ms"]), (host, source, 2000))
                self.assertEqual(set(data["rows"]), set(items))
                self.assertEqual(set(data["models"]), {k for k, c in items.items() if c["expected"] == "sat"})
                self.assertEqual(data["tools"]["z3"], pairs["tools"]["z3"])
                for key, trial in data["models"].items():
                    check_row(items[key], trial, ["simplify"])
                    self.assertEqual(trial["runs"]["simplify"]["outcome"], "match")
                    self.assertEqual(trial["query"], pairs["rows"][key][0]["query"])
            for key, item in items.items():
                a, b = before["rows"][key], after["rows"][key]
                self.assertEqual((a["reply"], b["reply"]), (item["expected"],) * 2)
                for field in ("variables", "clauses"):
                    self.assertEqual(a[field], b[field])
                for field in ("conflicts", "propagations", "solve_s"):
                    self.assertGreater(a[field], b[field])
                    self.assertGreater(b[field], 0)

    def test_wide(self):
        targets = set(groups()) | {c["sha256"] for stage in (False, True, "gates", "loops", "residual")
                                   for c in selection("focus", stage)}
        self.assertEqual(len(targets), 128)
        family = {c["sha256"]: c["family"] for group in ("focus", "neighbors")
                  for c in selection(group, self.stage)}
        shared = []
        for host, wins, ref in (("ai01", 634, 502), ("ai02", 642, 522)):
            data = self.report(f"wide-{host}")
            probe = self.report(f"policies-{host}")
            pairs = self.report(f"focus-{host}")
            for field in ("host", "sources", "manifest", "cores", "address_space"):
                self.assertEqual(data[field], pairs[field])
                self.assertEqual(probe[field], data[field])
            self.assertEqual(data["tools"]["simplify"], pairs["tools"]["after"])
            totals = summarize(data)
            for name, count in (("simplify", wins), ("bitwuzla", ref)):
                self.assertEqual((totals[name]["match"], totals[name]["timeout"]), (count, 1024 - count))
            self.assertEqual(list(probe["rows"]), list(data["rows"]))
            self.assertEqual(Counter(probe["rows"].values()),
                             {0: 711, 1: 99, 9: 9, 17: 12, "sat": 47, "unsat": 146})
            changed = {k for k, v in probe["rows"].items() if v in (9, 17)}
            self.assertEqual(Counter((family[k], probe["rows"][k]) for k in changed),
                             {("VS3", 9): 9, ("float", 17): 12})
            solved = {k for k, row in data["rows"].items() if row["runs"]["simplify"]["outcome"] == "match"}
            self.assertTrue(targets <= solved)
            shared.append({k for k, r in data["rows"].items() if r["runs"]["bitwuzla"]["outcome"] == "match"} - solved)
            prior = json.loads((RESULTS / f"residual-1-wide-{host}.json").read_text())
            losses = {k for k, r in prior["rows"].items() if r["runs"]["simplify"]["outcome"] == "match"} - solved
            self.assertEqual(len(losses), 1)
            self.assertTrue(losses.isdisjoint(changed))
            self.assertTrue(losses <= set(self.report(f"repeat-{host}")["rows"]))
        self.assertEqual(set.intersection(*shared), {c["sha256"] for c in load_cases() if c["family"] == "ASP"})

    def test_repeat_evidence(self):
        cases = {c["sha256"]: c for c in load_cases()}
        for host in PROTOCOL["hosts"]:
            data = self.report(f"breakdown-{host}")
            pairs = self.report(f"focus-{host}")
            wide = self.report(f"wide-{host}")
            for field in ("host", "sources", "checker", "cores", "address_space"):
                self.assertEqual(data[field], pairs[field])
            self.assertEqual(set(data["rows"]), set(cases))
            self.assertEqual(set(data["models"]), {k for k, c in cases.items() if c["expected"] == "sat"})
            self.assertEqual(set(data["proofs"]), set(cases) - set(data["models"]))
            for key, case in cases.items():
                row = data["rows"][key]
                self.assertEqual(row["reply"], case["expected"])
                self.assertGreater(row["solve_s"], 0.9 * row["cpu_s"])
                if key in data["models"]:
                    model = data["models"][key]
                    self.assertEqual(model["query"], wide["rows"][key]["query"])
                    check_row(case, model, ["simplify"])
                    self.assertEqual(model["runs"]["simplify"]["outcome"], "match")
                else:
                    verdict, produce, check, cnf, drat = data["proofs"][key]
                    self.assertEqual(verdict, "drat-trim")
                    self.assertTrue(0 <= produce <= 60 and 0 <= check <= 60)
                    for value in (cnf, drat):
                        self.assertRegex(value, "^[0-9a-f]{64}$")
                    if case["family"] == "float":
                        self.assertEqual(cnf, self.report(f"neighbors-{host}")["proofs"][key][3])

    def test_repeats(self):
        cases = {c["sha256"]: c for c in load_cases()}
        for host in PROTOCOL["hosts"]:
            data = self.report(f"repeat-{host}")
            pairs = self.report(f"focus-{host}")
            wide = self.report(f"wide-{host}")
            for field in ("host", "sources", "control", "limit_s", "address_space", "tools"):
                self.assertEqual(data[field], pairs[field])
            self.assertEqual(data["core"], pairs["cores"][0])
            self.assertEqual(set(data["rows"]), set(cases))
            for key, trials in data["rows"].items():
                self.assertEqual(len(trials), 6)
                for j, trial in enumerate(trials):
                    self.assertEqual(trial["query"], wide["rows"][key]["query"])
                    check_row(cases[key], trial, MODES[::-1] if j % 2 else MODES)
                    for run in trial["runs"].values():
                        self.assertEqual(run["outcome"], "match")
