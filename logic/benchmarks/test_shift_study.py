"""Check the forced shift results, including identical certificates on proof reruns."""
import json
from pathlib import Path
import unittest

from calysto_checks import CalystoChecks
from calysto_study import cases
from check_release import RESULTS
from fetch import digest
from release import FIFTH, check_row
import shift_pair
from test_division_study import report as previous
from watch_retry import order


def path(group, host):
    return RESULTS / f"shift-1-{group}-{host}.json"


def report(group, host):
    return json.loads(path(group, host).read_text())


class PairedChecks(CalystoChecks):
    """Shared checks for studies expected to preserve models, clauses and proofs."""

    def test_pairs(self):
        for host in FIFTH["hosts"]:
            third = self.report("third", host)
            for group, protocol in shift_pair.PROTOCOLS.items():
                data = self.report(group, host)
                old = self.previous(group, host)
                self.assertEqual(data["runner"], digest(Path(shift_pair.__file__)))
                self.assertEqual(data["sources"], self.build.SOURCE)
                self.assertEqual(data["control"], old["sources"])
                self.assertEqual(data["control"], self.build.BASE)
                self.assertEqual(data["host"], host)
                for name in ("options", "backend"):
                    self.assertEqual(data[name], old[name])
                self.assertEqual(data["tools"], third["tools"])
                self.assertEqual(data["checker"], third["checker"])
                self.assertRegex(data["checker"], r"^[a-f0-9]{64}$")
                self.check_pair_rows(data, old, protocol=protocol)

    def test_calysto(self):
        for host in FIFTH["hosts"]:
            data = self.report("recheck", host)
            third = self.report("third", host)
            for field in ("host", "control", "sources", "backend", "cores", "limit_s",
                          "address_space", "manifest", "options", "runner", "tools"):
                self.assertEqual(data[field], third[field])
            self.assertEqual(list(data["rows"]), [c["sha256"] for c in cases()])
            for item, trials in zip(cases(), data["rows"].values()):
                self.assertEqual(len(trials), 2 * len(data["cores"]))
                for i, row in enumerate(trials):
                    check_row(item, row, order(i))
                    self.assertTrue(all(r["outcome"] == "match" for r in row["runs"].values()))
                    self.assertEqual(row["runs"]["before"].get("assignment"),
                                     row["runs"]["after"].get("assignment"))


class ShiftTests(PairedChecks, unittest.TestCase):
    build = shift_pair
    report = staticmethod(report)
    previous = staticmethod(previous)

    def test_wide(self):
        for host, bsat, ref in (("ai01", 641, 501), ("ai02", 649, 521)):
            data = report("wide", host)
            self.check_wide_rows(data, report("third", host), bsat, ref)
            old = previous("wide", host)
            keys = list(data["rows"])
            gained = {keys[316]} if host == "ai02" else set()
            lost = {keys[1020]} if host == "ai02" else set()
            self.assertEqual(self.solved(data) - self.solved(old), gained)
            self.assertEqual(self.solved(old) - self.solved(data), lost)

    def test_cutoffs(self):
        for host, counts in (("ai01", [(12, 12), (0, 1), (0, 0), (12, 12), (0, 0), (12, 12), (0, 0)]),
                             ("ai02", [(12, 12), (12, 12), (5, 5), (12, 12), (5, 3), (12, 12), (0, 0)])):
            self.check_cutoff_rows(report("cutoff", host), report("third", host), path("third", host),
                                   report("wide", host), [217, 228, 316, 617, 869, 890, 1020], counts)
