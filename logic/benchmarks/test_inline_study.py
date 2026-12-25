"""Check paired benchmarks after the frontend changed name visibility."""
import json
import unittest

from check_release import RESULTS
import inline_pair
from test_shift_study import PairedChecks, report as previous


def path(group, host):
    return RESULTS / f"inline-1-{group}-{host}.json"


def report(group, host):
    return json.loads(path(group, host).read_text())


class InlineTests(PairedChecks, unittest.TestCase):
    build = inline_pair
    report = staticmethod(report)
    previous = staticmethod(previous)

    def test_wide(self):
        for host, bsat, ref in (("ai01", 641, 500), ("ai02", 650, 521)):
            data = report("wide", host)
            self.check_wide_rows(data, report("third", host), bsat, ref)
            old = previous("wide", host)
            gained = {list(data["rows"])[869]} if host == "ai02" else set()
            self.assertEqual(self.solved(data) - self.solved(old), gained)
            self.assertFalse(self.solved(old) - self.solved(data))

    def test_cutoffs(self):
        for host, counts in (("ai01", [(12, 12), (1, 0), (0, 0), (12, 12), (0, 0), (12, 12), (0, 0)]),
                             ("ai02", [(12, 12), (12, 12), (6, 6), (12, 12), (4, 4), (12, 12), (0, 0)])):
            self.check_cutoff_rows(report("cutoff", host), report("third", host), path("third", host),
                                   report("wide", host), [217, 228, 316, 617, 869, 890, 1020], counts)
