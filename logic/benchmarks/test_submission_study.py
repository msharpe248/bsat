"""Verify the fresh import study, paired runs, checkpoint replay and wide sample."""
import json
from pathlib import Path
import unittest

from calysto_checks import CalystoChecks
from calysto_study import cases
import checkpoint_pair
from check_release import RESULTS
from fetch import digest
from growth_study import order
from release import THIRD, check_row
import submission_study as study


def path(kind, host):
    return RESULTS / f"submit-1-{kind}-{host}.json"


def report(kind, host):
    return json.loads(path(kind, host).read_text())


class SubmissionTests(CalystoChecks, unittest.TestCase):
    def test_phases(self):
        items = cases()
        for host in THIRD["hosts"]:
            d = report("study", host)
            pair = report("pair", host)
            self.assertEqual(d["runner"], digest(Path(study.__file__)))
            self.assertEqual(d["sources"], study.BASE)
            self.assertEqual(d["instrumented"], "ccd243afb0adc89573c966323ab54d42c3849732230eb85d88eea57ecf6d5322")
            self.assertEqual(d["checker"], pair["tools"]["z3"])
            self.assertEqual((d["host"], d["cores"], d["seconds"]), (host, THIRD["cores"], 10))
            self.assertEqual(d["fields"], study.FIELDS)
            self.assertEqual(d["modes"], study.MODES)
            self.assertEqual(list(d["rows"]), [c["sha256"] for c in items])
            clauses = words = 0
            for i, item in enumerate(items):
                key = item["sha256"]
                trials = d["rows"][key]
                self.assertEqual(len(trials), len(d["modes"]))
                base = trials[0]["runs"]["ordinary"]
                clauses += base["clauses"]
                words += base["words"]
                self.assertTrue(0 < base["clauses"] <= base["words"] <= 4 * base["clauses"])
                for j, row in enumerate(trials):
                    check_row(item, row, order(i, j, d["modes"]))
                    for name, run in row["runs"].items():
                        self.assertEqual(run["outcome"], "match")
                        self.assertEqual(run.get("assignment"), pair["rows"][key][j]["runs"]["after"].get("assignment"))
                        for field in ("work", "clauses", "words"):
                            self.assertEqual(run[field], base[field])
                        self.assertEqual(len(run["phases_s"]), len(d["fields"]))
                        for phase, seconds in zip(d["fields"], run["phases_s"]):
                            if phase == "translate" and name != "split":
                                self.assertEqual(seconds, 0)
                            else:
                                self.assertGreater(seconds, 0)
            self.assertEqual((clauses, words), (14798691, 54256898))

    def test_production(self):
        for host in THIRD["hosts"]:
            pair = report("pair", host)
            old = json.loads((RESULTS / f"vars-1-pair-{host}.json").read_text())
            self.assertEqual(pair["host"], host)
            self.assertEqual(pair["runner"], "c65c29748b3fa350549c3054c62f2950c63b4548263daa3f4b5c9ecc8d58b0d4")
            self.assertEqual(pair["control"], old["sources"])
            self.assertEqual(pair["control"], study.BASE)
            self.assertEqual(pair["sources"], "ae6a7f919aad898cc3aa1282e3b3dc8d42c1bf1d7b9f0fdcae389e3161f2f06b")
            self.check_pair_rows(pair, old)
            retry = report("retry", host)
            self.assertEqual(retry["runner"], "93a440d8bd2f80d8ec856d29a3229344637bdc747b8e7f449cd2325da969244f")
            self.assertEqual(retry["pair"], digest(path("pair", host)))
            self.assertEqual(retry["libraries"], {"before": old["backend"], "after": pair["backend"]})
            self.check_retry_rows(retry, pair, host, checkpoint_pair.MODES)

    def test_wide(self):
        for host, bsat, ref, gained in (("ai01", 641, 500, 217), ("ai02", 650, 523, 869)):
            data = report("wide", host)
            self.check_wide_rows(data, report("pair", host), bsat, ref)
            old = json.loads((RESULTS / f"vars-1-wide-{host}.json").read_text())
            key = list(data["rows"])[gained]
            self.assertEqual(self.solved(data), self.solved(old) | {key})
            self.assertGreater(data["rows"][key]["runs"]["simplify"]["wall_s"], 0.9)

    def test_cutoffs(self):
        for host, counts in (("ai01", [(12, 12), (1, 0), (0, 0), (0, 0)]),
                             ("ai02", [(12, 12), (12, 12), (4, 4), (0, 0)])):
            self.check_cutoff_rows(report("cutoff", host), report("pair", host), path("pair", host),
                                   report("wide", host), [217, 228, 869, 1020], counts)
