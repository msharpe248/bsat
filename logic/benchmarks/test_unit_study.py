"""Check the two-pass propagation results against the lesson 56 production build."""
import json
from pathlib import Path
import unittest

from calysto_checks import CalystoChecks
from calysto_study import cases
from check_release import RESULTS
from fetch import digest
from release import THIRD
import unit_study


def path(kind, host):
    return RESULTS / f"unit-1-{kind}-{host}.json"


def report(kind, host):
    return json.loads(path(kind, host).read_text())


class UnitScanTests(CalystoChecks, unittest.TestCase):
    def test_production(self):
        for host in THIRD["hosts"]:
            pair = report("pair", host)
            old = json.loads((RESULTS / f"replay-1-pair-{host}.json").read_text())
            self.assertEqual(pair["host"], host)
            self.assertEqual(pair["runner"], "df11f44ee9c58bdba807e697f266babdc25a68e7c986dfd2417b62ae4e288a2e")
            self.assertEqual(pair["control"], old["sources"])
            self.assertEqual(pair["control"], unit_study.BASE)
            self.assertEqual(pair["backend"], old["backend"])
            self.assertEqual(pair["sources"], "0fba29dd3364605b398dfc241bc4f8709fa3c7dd90d2f5da08960169f0ffc19f")
            self.check_pair_rows(pair, old)

    def test_search(self):
        items = cases()
        for host in THIRD["hosts"]:
            d = report("study", host)
            old = json.loads((RESULTS / f"replay-1-study-{host}.json").read_text())
            self.assertEqual(d["host"], host)
            self.assertEqual(d["runner"], digest(Path(unit_study.__file__)))
            self.assertEqual(d["pair"], digest(path("pair", host)))
            self.assertEqual(list(d["rows"]), [item["sha256"] for item in items])
            changed = []
            for i, item in enumerate(items):
                key = item["sha256"]
                row = d["rows"][key]
                self.assertEqual(row["query"], item["query"])
                self.assertEqual(row["before"], old["rows"][key][0]["runs"]["direct"]["work"])
                if row["after"] != row["before"]:
                    changed.append(i)
                    self.assertEqual(item["expected"], "unsat")
                    self.assertEqual(row["after"], [0, 0, 0])
                    self.assertEqual(row["before"][:2], [0, 0])
                    self.assertGreater(row["before"][2], 0)
            self.assertEqual(changed, [10, 11, 12, 13, 16, 18, 19])

    def test_wide(self):
        for host, bsat, ref, gained in (("ai01", 641, 501, [890]), ("ai02", 650, 521, [316, 869])):
            data = report("wide", host)
            self.check_wide_rows(data, report("pair", host), bsat, ref)
            old = json.loads((RESULTS / f"replay-1-wide-{host}.json").read_text())
            original = json.loads((RESULTS / f"submit-1-wide-{host}.json").read_text())
            keys = {list(data["rows"])[i] for i in gained}
            self.assertEqual(self.solved(data), self.solved(old) | keys)
            self.assertEqual(self.solved(data), self.solved(original))
            for key in keys:
                self.assertGreater(data["rows"][key]["runs"]["simplify"]["wall_s"], 0.9)

    def test_cutoffs(self):
        for host, wins in (("ai01", [12, 1, 0, 0, 12, 0]), ("ai02", [12, 12, 5, 4, 12, 0])):
            self.check_cutoff_rows(report("cutoff", host), report("pair", host), path("pair", host),
                                   report("wide", host), [217, 228, 316, 869, 890, 1020], [(n, n) for n in wins])
