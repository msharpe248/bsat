"""Check paired benchmarks after preserving DIMACS input IDs."""
import json
import unittest

from check_release import RESULTS
import translation_pair
from test_order_study import report as previous
from test_shift_study import PairedChecks


def path(group, host):
    return RESULTS / f"translation-1-{group}-{host}.json"


def report(group, host):
    return json.loads(path(group, host).read_text())


class TranslationTests(PairedChecks, unittest.TestCase):
    build = translation_pair
    report = staticmethod(report)
    previous = staticmethod(previous)

    def test_wide(self):
        for host, bsat, ref in (("ai01", 642, 501), ("ai02", 650, 520)):
            data = report("wide", host)
            self.check_wide_rows(data, report("third", host), bsat, ref)
            old = previous("wide", host)
            self.assertEqual(self.solved(data), self.solved(old))

    def test_cutoffs(self):
        for host, counts in (("ai01", [(12, 12), (1, 0), (0, 0), (12, 12), (0, 0), (12, 12), (0, 0)]),
                             ("ai02", [(12, 12), (12, 12), (6, 6), (12, 12), (4, 5), (12, 12), (0, 0)])):
            self.check_cutoff_rows(report("cutoff", host), report("third", host), path("third", host),
                                   report("wide", host), [217, 228, 316, 617, 869, 890, 1020], counts)
            self.check_cutoff_rows(report("extra", host), report("third", host), path("third", host),
                                   report("wide", host), [495], [(12, 12)])
            self.check_cutoff_rows(report("changed", host), report("third", host), path("third", host),
                                   report("wide", host), [730], [(1, 0) if host == "ai01" else (12, 12)])
            self.check_cutoff_rows(report("added", host), report("third", host), path("third", host),
                                   report("wide", host), [85], [(11, 11) if host == "ai01" else (4, 4)])
