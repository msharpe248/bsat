"""Audit the submission, search order and complete output experiments."""
from collections import Counter
import json
from pathlib import Path
import unittest

import calysto_pair
from calysto_study import cases
from check_release import RESULTS
import eventlog_profile
from fetch import REFERENCES
from release import THIRD, check_row, files
from timed_pair import summarize


# Lesson 50 used the phase probe before it passed the CLI version
# to the compiler. Pin the runner that actually produced those reports.
PHASE_RUNNER = "2d95f4c20b464ab7d4109ea6f24e13dec82e8df86591309bfe0c9832b02b6178"


def report(mode, host):
    return json.loads((RESULTS / f"eventlog-1-{mode}-{host}.json").read_text())


class EventlogTests(unittest.TestCase):
    def test_phases(self):
        work = ("conflicts", "decisions", "propagations")
        stages = ("frontend_s", "lower_s", "submit_s", "solve_s", "replay_s", "output_s")
        scope = json.loads((RESULTS / "calysto-1-scope.json").read_text())["holdout-3"]
        for host in THIRD["hosts"]:
            pair = report("pair", host)
            counters = {}
            for variant in ("before", "short", "broad", "final"):
                data = report(variant, host)
                self.assertEqual(data["host"], host)
                self.assertEqual(data["runner"], PHASE_RUNNER)
                self.assertEqual(data["checker"], pair["tools"]["z3"])
                self.assertEqual(data["sources"], report(variant, "ai01")["sources"])
                self.assertEqual(data["cores"], THIRD["cores"])
                if variant == "before":
                    self.assertEqual(data["sources"], eventlog_profile.BASE)
                else:
                    self.assertEqual(data["backend"], pair["backend"])
                if variant == "final":
                    self.assertEqual(data["sources"], pair["sources"])
                self.assertEqual(list(data["rows"]), [c["sha256"] for c in cases()])
                counters[variant] = {}
                for item in cases():
                    key = item["sha256"]
                    observations = data["rows"][key]
                    self.assertEqual(len(observations), 3)
                    values = set()
                    for t in observations:
                        check_row(item, t, ["probe"])
                        run = t["runs"]["probe"]
                        self.assertEqual(run["outcome"], "match")
                        self.assertEqual([run["variables"], run["clauses"]], scope[key][1])
                        self.assertTrue(all(run[k] >= 0 for k in stages))
                        self.assertEqual(run["output_s"] > 0, item["expected"] == "sat")
                        values.add(tuple(run[k] for k in work))
                    self.assertEqual(len(values), 1)
                    counters[variant][key] = values.pop()
            self.assertEqual(counters["before"], counters["short"])
            changed = [k for k in counters["final"] if counters["before"][k] != counters["final"][k]]
            self.assertEqual(len(changed), 14)
            for key in changed:
                self.assertEqual(counters["broad"][key], counters["final"][key])
            for c in cases():
                if c["expected"] == "sat" and "eventlogadm" in c["path"]:
                    key = c["sha256"]
                    for x, y in zip(counters["before"][key], counters["final"][key]):
                        self.assertLess(y, x)

    def test_six_passes(self):
        pins = json.loads(REFERENCES.read_text())
        modes = calysto_pair.MODES
        for host in THIRD["hosts"]:
            data = report("pair", host)
            self.assertEqual(data["runner"], "8b3c5ed4651b058229376183bb4f2ddebf90a4abc7f292808ad42c477b014fd0")
            self.assertEqual(data["control"], eventlog_profile.BASE)
            self.assertEqual(data["host"], host)
            for k in ("manifest", "cores", "limit_s", "address_space"):
                self.assertEqual(data[k], THIRD[k])
            for solver in ("bitwuzla", "z3"):
                self.assertEqual(data["tools"][solver], pins[solver]["binary_sha256"])
            items = files(THIRD)
            self.assertEqual(list(data["rows"]), [c["sha256"] for c in items])
            missed = Counter()
            for i, c in enumerate(items):
                trials = data["rows"][c["sha256"]]
                self.assertEqual(len(trials), 6)
                for j, row in enumerate(trials):
                    check_row(c, row, calysto_pair.order(i, j))
                    for mode in modes:
                        run = row["runs"][mode]
                        if run["outcome"] != "match":
                            self.assertEqual((mode, run["outcome"]), ("before", "timeout"))
                            self.assertGreater(run["wall_s"], THIRD["limit_s"])
                            missed[Path(c["path"]).name] += 1
            expected = {"bin_eventlogadm_vc352386.smt2": 4, "bin_eventlogadm_vc351381.smt2": 2}
            self.assertEqual(missed, expected if host == "ai02" else {})
            previous = json.loads((RESULTS / f"calysto-1-paired-{host}.json").read_text())
            self.assertEqual(data["control"], previous["sources"])
            self.assertEqual(set(data["proofs"]), {c["sha256"] for c in items if c["expected"] == "unsat"})
            for key, proof in data["proofs"].items():
                self.assertEqual(proof[0], "drat-trim")
                self.assertTrue(all(0 < t <= THIRD["proof_s"] for t in proof[1:3]))
                self.assertEqual(proof[3:], previous["proofs"][key][3:])

    def test_wide(self):
        for host, bsat, ref in (("ai01", 642, 498), ("ai02", 650, 522)):
            data = report("wide", host)
            paired = report("pair", host)
            for key in ("host", "sources", "cores", "backend"):
                self.assertEqual(data[key], paired[key])
            self.assertEqual(data["tools"]["simplify"], paired["tools"]["after"])
            counts = summarize(data)
            for mode, total in (("simplify", bsat), ("bitwuzla", ref)):
                self.assertEqual(counts[mode]["match"], total)
                self.assertEqual(counts[mode]["timeout"], 1024 - total)
            previous = json.loads((RESULTS / f"calysto-1-wide-{host}.json").read_text())
            for key, old in previous["rows"].items():
                if old["runs"]["simplify"]["outcome"] == "match":
                    self.assertEqual(data["rows"][key]["runs"]["simplify"]["outcome"], "match")
