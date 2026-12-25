"""Check the variable allocation experiment and both production comparisons."""
import json
from pathlib import Path
from statistics import median
import unittest

from calysto_checks import CalystoChecks
from calysto_study import cases
import checkpoint_pair
from check_release import RESULTS
from fetch import digest
from growth_study import order
from release import THIRD, check_row
import variable_study


def path(kind, host):
    return RESULTS / f"vars-1-{kind}-{host}.json"


def report(kind, host):
    return json.loads(path(kind, host).read_text())


class VariableTests(CalystoChecks, unittest.TestCase):
    def test_reservation(self):
        for host in THIRD["hosts"]:
            d = report("study", host)
            pair = report("pair", host)
            self.assertEqual(d["runner"], digest(Path(variable_study.__file__)))
            self.assertEqual(d["sources"], variable_study.BASE)
            self.assertEqual(d["checker"], pair["tools"]["z3"])
            self.assertEqual((d["host"], d["cores"]), (host, THIRD["cores"]))
            self.assertEqual(d["fields"], variable_study.FIELDS)
            self.assertEqual(d["modes"], variable_study.MODES)
            self.assertEqual(list(d["rows"]), [c["sha256"] for c in cases()])
            used = allocated = growths = 0
            for i, item in enumerate(cases()):
                key = item["sha256"]
                trials = d["rows"][key]
                self.assertEqual(len(trials), len(d["modes"]))
                base = trials[0]["runs"]["double"]
                n, capacity, steps = base["loaded"][:3]
                self.assertEqual(capacity, 1 << (n - 1).bit_length())
                self.assertEqual(steps, (capacity // 128).bit_length())
                used += n
                allocated += capacity
                growths += steps
                for j, row in enumerate(trials):
                    check_row(item, row, order(i, j, d["modes"]))
                    for name, run in row["runs"].items():
                        self.assertEqual(run["outcome"], "match")
                        self.assertGreater(run["submit_s"], 0)
                        self.assertEqual(run.get("assignment"), pair["rows"][key][0]["runs"]["after"].get("assignment"))
                        self.assertEqual(run["work"], base["work"])
                        self.assertEqual(run["loaded"][7], n)
                        slots = n if name in ("exact", "lazy") else capacity
                        for stage in ("loaded", "final"):
                            values = run[stage]
                            self.assertEqual(len(values), len(d["fields"]))
                            self.assertEqual(values[:3], [n, slots, steps if name == "double" else 1])
                            self.assertEqual(values[4], (slots + 1) * 2 * 16)
                            self.assertEqual(values[7], base[stage][7])
                            reference = "exact" if slots == n else "double"
                            self.assertEqual(values[3:], trials[0]["runs"][reference][stage][3:])
                        # Each spare slot costs variable arrays, two literal
                        # lists and one ownership byte per list on these builds.
                        self.assertEqual(run["loaded"][3], (slots + 1) * 63)
                        self.assertEqual(base["loaded"][6] - run["loaded"][6], (capacity - slots) * 97)
            self.assertEqual((used, allocated, growths), (4839829, 6422528, 237))

    def test_production(self):
        for host in THIRD["hosts"]:
            pair = report("pair", host)
            old = json.loads((RESULTS / f"arena-1-final-{host}.json").read_text())
            self.assertEqual(pair["host"], host)
            self.assertEqual(pair["runner"], "47efaeac818d35608d4fb00d457644c61fc37953f53f8725cd4d8da4353dfeac")
            self.assertEqual(pair["control"], old["sources"])
            self.assertEqual(pair["control"], variable_study.BASE)
            self.assertEqual(pair["sources"], "955e824652ec27f2c226e87f2564c28f640bb48c801c4e06db4af35db683244a")
            self.check_pair_rows(pair, old)
            retry = report("retry", host)
            self.assertEqual(retry["runner"], "65eb826b1d8f4b0c3597449ff892d72d5d548404e766629c118900c54f34d018")
            self.assertEqual(retry["pair"], digest(path("pair", host)))
            self.assertEqual(retry["libraries"]["after"], pair["backend"])
            self.check_retry_rows(retry, pair, host, checkpoint_pair.MODES)
            for data in (pair, retry):
                for item in cases():
                    trials = data["rows"][item["sha256"]]
                    before, after = [median(row["runs"][name]["rss_kib"] for row in trials)
                                     for name in ("before", "after")]
                    self.assertLess(after, before)

    def test_wide(self):
        for host, bsat, ref, lost in (("ai01", 640, 501, 217), ("ai02", 649, 524, 1020)):
            data = report("wide", host)
            pair = report("pair", host)
            self.check_wide_rows(data, pair, bsat, ref)
            old = json.loads((RESULTS / f"arena-1-full-{host}.json").read_text())
            key = list(data["rows"])[lost]
            self.assertEqual(self.solved(data), self.solved(old) - {key})
            self.assertGreater(old["rows"][key]["runs"]["simplify"]["wall_s"], 0.9)

    def test_cutoffs(self):
        for host, counts in (("ai01", [(12, 12), (1, 1), (0, 0), (0, 0)]),
                             ("ai02", [(12, 12), (12, 12), (3, 4), (0, 0)])):
            data = report("cutoff", host)
            pair = report("pair", host)
            wide = report("wide", host)
            self.check_cutoff_rows(data, pair, path("pair", host), wide, [217, 228, 869, 1020], counts)
