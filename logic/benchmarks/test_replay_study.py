"""Verify the watch replay study, paired runs, checkpoint replay and wide sample."""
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
import replay_study as study


def path(kind, host):
    return RESULTS / f"replay-1-{kind}-{host}.json"


def report(kind, host):
    return json.loads(path(kind, host).read_text())


class ReplayTests(CalystoChecks, unittest.TestCase):
    def test_phases(self):
        items = cases()
        for host in THIRD["hosts"]:
            d = report("study", host)
            pair = report("pair", host)
            self.assertEqual(d["runner"], digest(Path(study.__file__)))
            self.assertEqual(d["sources"], study.BASE)
            self.assertEqual(d["instrumented"], "e07ce3d16589a30ea8f84f579ef9eec7c61d29b5b931a15d03b9c13d8e762a32")
            self.assertEqual(d["checker"], pair["tools"]["z3"])
            self.assertEqual((d["host"], d["cores"], d["seconds"]), (host, THIRD["cores"], 10))
            self.assertEqual(d["fields"], study.FIELDS)
            self.assertEqual(d["modes"], study.MODES)
            self.assertEqual(list(d["rows"]), [c["sha256"] for c in items])
            endpoints = binary = 0
            for i, item in enumerate(items):
                key = item["sha256"]
                trials = d["rows"][key]
                self.assertEqual(len(trials), len(d["modes"]))
                base = trials[0]["runs"]["ordinary"]
                endpoints += base["endpoints"]
                binary += base["binary"]
                self.assertTrue(0 <= base["binary"] <= base["endpoints"])
                for j, row in enumerate(trials):
                    check_row(item, row, order(i, j, d["modes"]))
                    for name, run in row["runs"].items():
                        self.assertEqual(run["outcome"], "match")
                        self.assertEqual(run.get("assignment"), pair["rows"][key][j]["runs"]["after"].get("assignment"))
                        for field in ("work", "endpoints", "binary"):
                            self.assertEqual(run[field], base[field])
                        self.assertEqual(len(run["phases_s"]), len(d["fields"]))
                        for phase, seconds in zip(d["fields"], run["phases_s"]):
                            if phase == "touch" and name != "warm":
                                self.assertEqual(seconds, 0)
                            else:
                                self.assertGreater(seconds, 0)
            self.assertEqual((endpoints, binary), (29559514, 9913280))

    def test_production(self):
        for host in THIRD["hosts"]:
            pair = report("pair", host)
            old = json.loads((RESULTS / f"submit-1-pair-{host}.json").read_text())
            self.assertEqual(pair["host"], host)
            self.assertEqual(pair["runner"], "18554fb86505ef5c3b639d6f4e6a3efdb48c5fd85dafc5ee2fdc9e9d9ef5f03f")
            self.assertEqual(pair["control"], old["sources"])
            self.assertEqual(pair["control"], study.BASE)
            self.assertEqual(pair["sources"], "7e0f8587ee9c5451289573da020b207f9a7c1eac5e94c2140618d9d50c4f8c0e")
            self.check_pair_rows(pair, old)
            retry = report("retry", host)
            self.assertEqual(retry["runner"], "85ee22ef9323dbbf8bb40a0b3c78d8ef05d0760e8a6e4b015662bfe514aaec00")
            self.assertEqual(retry["pair"], digest(path("pair", host)))
            self.assertEqual(retry["libraries"], {"before": old["backend"], "after": pair["backend"]})
            self.check_retry_rows(retry, pair, host, checkpoint_pair.MODES)

    def test_wide(self):
        for host, bsat, ref, lost in (("ai01", 640, 500, [890]), ("ai02", 648, 522, [316, 869])):
            data = report("wide", host)
            self.check_wide_rows(data, report("pair", host), bsat, ref)
            old = json.loads((RESULTS / f"submit-1-wide-{host}.json").read_text())
            keys = {list(data["rows"])[i] for i in lost}
            self.assertEqual(self.solved(data), self.solved(old) - keys)
            for key in keys:
                self.assertGreater(old["rows"][key]["runs"]["simplify"]["wall_s"], 0.9)

    def test_cutoffs(self):
        for host, counts in (("ai01", [(12, 12), (1, 1), (0, 0), (0, 0), (12, 12), (0, 0)]),
                             ("ai02", [(12, 12), (12, 12), (11, 8), (4, 4), (12, 12), (0, 0)])):
            self.check_cutoff_rows(report("cutoff", host), report("pair", host), path("pair", host),
                                   report("wide", host), [217, 228, 316, 869, 890, 1020], counts)
