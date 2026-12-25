"""Verify the loop and divider trials, proof inputs and source checks."""
from collections import Counter
from pathlib import Path
import unittest

from fetch import digest
from gate_repeat import repeat_cases
from release import PROTOCOL, check_row, files
from retired_study import groups
from test_gates import report as previous
from timed import MAC
from timed_pair import summarize
from word_checks import StudyChecks
from word_study import GATES, MODES, RESULTS, selection


class LoopTests(StudyChecks, unittest.TestCase):
    stage = "loops"

    def test_profiles(self):
        cases = selection("focus", self.stage)
        self.assertEqual(Counter(c["family"] for c in cases), {"BMC": 2, "OISC": 2})
        for host in PROTOCOL["hosts"]:
            data = self.report(f"profile-{host}")
            self.assertEqual((data["host"], data["sources"], data["search_ms"]), (host, GATES, 2000))
            self.assertEqual(list(data["rows"]), [x["sha256"] for x in cases])
            self.assertEqual(Counter(t["reply"] for t in data["rows"].values()), {"unknown": 1, "unsat": 3})
            for t in data["rows"].values():
                self.assertGreater(t["solve_s"], 1)
                self.assertLess(t["frontend_s"] + t["lower_s"] + t["submit_s"], 0.05)

    def test_pairs(self):
        data = self.report("dimacs")
        self.assertEqual(set(data["repeat"]), {c["sha256"] for c in selection("focus", self.stage)})
        for host, neighbors, others, proofs in (("ai01", 172, 1, 72), ("ai02", 170, 0, 71)):
            focus = self.check_pairs(host, "focus", "focus", (0, 8))
            self.assertEqual(focus["sources"], data["sources"])
            for key, (before, after) in data["repeat"].items():
                self.assertNotEqual(before, after)
                self.assertEqual(after, focus["proofs"][key][3])
            for group, totals in (("neighbors", (148, neighbors)), ("others", (others, 0))):
                result = self.check_pairs(host, group, group, totals)
                self.assertEqual(result["sources"], focus["sources"])
                self.assertEqual(result["tools"], focus["tools"])
                self.assertEqual(len(result["proofs"]), proofs if group == "neighbors" else 0)
                for key, pair in result["rows"].items():
                    if any(t["runs"]["before"]["outcome"] == "match" and
                           t["runs"]["after"]["outcome"] == "timeout" for t in pair):
                        self.assertEqual(*data["rows"][key])

    def test_source(self):
        data = self.report("dimacs")
        self.assertEqual(data["control"], GATES)
        batches = [selection(g, self.stage) for g in ("focus", "neighbors", "others")] + [files()]
        self.assertEqual(list(data["rows"]), [c["sha256"] for g in batches for c in g])
        changed = {k for k, (a, b) in data["rows"].items() if a != b}
        self.assertEqual([sum(c["sha256"] in changed for c in g) for g in batches], [4, 14, 0, 2])
        source = self.report("source")
        self.assertEqual(source["dimacs"], digest(RESULTS / "loops-1-dimacs.json"))
        self.assertEqual(source["tools"]["bitwuzla"], MAC["bitwuzla"])
        self.assertEqual(set(source["rows"]), changed)
        for i, batch in enumerate(batches):
            for c in batch:
                if c["sha256"] in changed:
                    runs = source["rows"][c["sha256"]]
                    self.assertEqual(set(runs), {"bitwuzla", "before", "simplify"} if i == 3 else {"bitwuzla"})
                    for r in runs.values():
                        if "pcregs-unrolled" in c["path"]:
                            self.assertEqual(r["outcome"], "timeout")
                            self.assertGreaterEqual(r["wall_s"], 30)
                        else:
                            self.assertEqual((r["outcome"], r["reply"], r["exit"]), ("match", "unsat", 0))

    def test_wide(self):
        targets = set(groups()) | {c["sha256"] for stage in (False, True, "gates", self.stage)
                                   for c in selection("focus", stage)}
        self.assertEqual(len(targets), 124)
        misses = []
        for host, candidate, reference in (("ai01", 629, 501), ("ai02", 640, 521)):
            data = self.report(f"wide-{host}")
            focus = self.report(f"focus-{host}")
            self.assertEqual((data["host"], data["sources"]), (host, focus["sources"]))
            self.assertEqual(data["tools"]["simplify"], focus["tools"]["after"])
            totals = summarize(data)
            for name, count in (("simplify", candidate), ("bitwuzla", reference)):
                self.assertEqual(totals[name]["match"], count)
                self.assertEqual(totals[name]["timeout"], 1024 - count)
            rows = data["rows"]
            solved = {k for k, r in rows.items() if r["runs"]["simplify"]["outcome"] == "match"}
            self.assertTrue(targets <= solved)
            old = previous(f"wide-{host}")["rows"]
            losses = {k for k, r in old.items() if r["runs"]["simplify"]["outcome"] == "match"} - solved
            self.assertEqual(losses, {c["sha256"] for c in repeat_cases(True)
                                      if host == "ai01" and "ext_con_" in c["path"]})
            misses.append({k for k, r in rows.items() if r["runs"]["bitwuzla"]["outcome"] == "match"} - solved)
        common = misses[0] & misses[1]
        self.assertEqual(len(common), 4)
        self.assertTrue(common <= {c["sha256"] for c in selection("others", self.stage)})

    def test_isolated(self):
        cases = {c["sha256"]: c for c in repeat_cases(True)}
        for host in PROTOCOL["hosts"]:
            data = self.report(f"repeat-{host}")
            near = self.report(f"neighbors-{host}")
            wide = self.report(f"wide-{host}")
            for k in ("host", "sources", "control", "tools", "limit_s", "address_space"):
                self.assertEqual(data[k], near[k])
            self.assertEqual(data["core"], near["cores"][0])
            self.assertEqual(set(data["rows"]), set(cases))
            for key, trials in data["rows"].items():
                self.assertEqual(len(trials), 6)
                totals = Counter()
                for j, trial in enumerate(trials):
                    self.assertEqual(trial["query"], wide["rows"][key]["query"])
                    check_row(cases[key], trial, MODES[::-1] if j % 2 else MODES)
                    for mode, run in trial["runs"].items():
                        self.assertIn(run["outcome"], ("match", "timeout"))
                        totals[mode] += run["outcome"] == "match"
                shift = Path(cases[key]["path"]).name.startswith("SRAI-")
                expected = (0, 6 if host == "ai01" else 5) if shift else (6, 6)
                self.assertEqual(tuple(totals[n] for n in MODES), expected)

    def test_remaining(self):
        cases = selection("focus", "residual")
        self.assertEqual({c["family"] for c in cases}, {"VS3", "float", "Buchwald", "FFT"})
        for host in PROTOCOL["hosts"]:
            data = self.report(f"residual-{host}")
            wide = self.report(f"wide-{host}")
            self.assertEqual((data["host"], data["sources"], data["search_ms"]), (host, wide["sources"], 2000))
            self.assertEqual(data["tools"], {k: wide["tools"][k] for k in ("simplify", "z3")})
            self.assertEqual(list(data["rows"]), [c["sha256"] for c in cases])
            self.assertEqual(set(data["models"]), {c["sha256"] for c in cases if c["expected"] == "sat"})
            for c in cases:
                key = c["sha256"]
                row = data["rows"][key]
                self.assertEqual(row["reply"], "unknown" if c["family"] == "Buchwald" else c["expected"])
                self.assertGreater(row["solve_s"], 0.9)
                if key in data["models"]:
                    model = data["models"][key]
                    self.assertEqual(model["query"], wide["rows"][key]["query"])
                    run = model["runs"]["simplify"]
                    self.assertLess(run["wall_s"], data["model_wall_s"])
                    self.assertRegex(run["assignment"], "^[0-9a-f]{64}$")
                    replay = run["replay"]
                    self.assertEqual((run["outcome"], replay["solver"], replay["outcome"]), ("match", "z3", "match"))
