"""Verify the post-evaluation priority encoding comparisons."""
import json
import unittest

from calysto_checks import CalystoChecks
from check_release import RESULTS
from release import FOURTH, THIRD, files

SOURCE = "025ec33e614909a1838c249b53ea1fe85b9ed1f9b19eaff55254696f6c07aff1"


def path(kind, host):
    return RESULTS / f"priority-1-{kind}-{host}.json"


def report(kind, host):
    return json.loads(path(kind, host).read_text())


class PriorityTests(CalystoChecks, unittest.TestCase):
    def test_translation(self):
        counts = json.loads((RESULTS / "priority-1-counts.json").read_text())
        self.assertEqual(counts["runner"], "d0eb94bc3664b31424a376dd60efc93753cd0bcfcc3f8a488d4a035f9605df0d")
        self.assertEqual(counts["sources"], SOURCE)
        self.assertEqual(counts["control"], FOURTH["sources"])
        self.assertEqual(counts["manifests"], [THIRD["manifest"], FOURTH["manifest"]])
        self.assertEqual(counts["fields"], ["variables", "clauses"])
        items = files(THIRD) + files(FOURTH)
        rows = counts["rows"]
        self.assertEqual(list(rows), [item["sha256"] for item in items])
        totals = [0, 0, 0, 0]
        for item in items:
            row = rows[item["sha256"]]
            if item["family"] != "Arbiter":
                self.assertEqual(row["after"], row["before"])
                continue
            for a, b in zip(row["before"], row["after"]):
                self.assertGreater(a, b)
                self.assertGreater(b, 0)
            totals = [a+b for a, b in zip(totals, row["before"] + row["after"])]
        self.assertEqual(totals, [40864, 121656, 7756, 22322])

    def test_production(self):
        arbiters = {c["sha256"] for c in files(FOURTH) if c["family"] == "Arbiter"}
        for host in FOURTH["hosts"]:
            pair = report("pair", host)
            earlier = report("older", host)
            baseline = json.loads((RESULTS / f"holdout-4-{host}.json").read_text())
            for data in (pair, earlier):
                self.assertEqual(data["host"], host)
                self.assertEqual(data["sources"], SOURCE)
                self.assertEqual(data["control"], FOURTH["sources"])
                self.assertEqual(data["runner"], "e0c947d6ef7bcd8df22f7cd3e121915204af6b954f49302365bdb4bf6875555e")
                self.assertEqual(data["backend"], baseline["backend"])
            self.assertEqual(pair["tools"], earlier["tools"])
            self.check_pair_rows(pair, baseline, protocol=FOURTH, changed_cnf=arbiters)
            self.check_pair_rows(earlier, json.loads((RESULTS / f"unit-1-pair-{host}.json").read_text()))

    def test_wide(self):
        for host, bsat, ref, lost in (("ai01", 639, 501, [217, 617]), ("ai02", 649, 521, [869])):
            data = report("wide", host)
            self.check_wide_rows(data, report("pair", host), bsat, ref)
            old = json.loads((RESULTS / f"unit-1-wide-{host}.json").read_text())
            keys = {list(data["rows"])[i] for i in lost}
            self.assertEqual(self.solved(data), self.solved(old) - keys)
            for key in keys:
                self.assertGreater(old["rows"][key]["runs"]["simplify"]["wall_s"], 0.9)

    def test_cutoffs(self):
        for host, counts in (("ai01", [(12, 12), (0, 1), (0, 0), (12, 12), (0, 0), (12, 12), (0, 0)]),
                             ("ai02", [(12, 12), (12, 12), (11, 10), (12, 12), (4, 3), (12, 12), (0, 0)])):
            self.check_cutoff_rows(report("cutoff", host), report("pair", host), path("pair", host),
                                   report("wide", host), [217, 228, 316, 617, 869, 890, 1020], counts)
