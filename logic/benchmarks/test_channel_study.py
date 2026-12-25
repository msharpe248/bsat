"""Check paired benchmarks after adding SMT-LIB error replies and channel selection."""
import json
import unittest

from check_release import RESULTS
import channel_pair
from test_namespace_study import report as previous
from test_shift_study import PairedChecks


def path(group, host):
    return RESULTS / f"channel-1-{group}-{host}.json"


def report(group, host):
    return json.loads(path(group, host).read_text())


class ChannelTests(PairedChecks, unittest.TestCase):
    build = channel_pair
    report = staticmethod(report)
    previous = staticmethod(previous)

    def test_wide(self):
        for host, bsat, ref in (("ai01", 641, 500), ("ai02", 649, 520)):
            data = report("wide", host)
            self.check_wide_rows(data, report("third", host), bsat, ref)
            old = previous("wide", host)
            keys = list(data["rows"])
            gained = set()
            lost = {keys[869]} if host == "ai02" else set()
            self.assertEqual(self.solved(old) - self.solved(data), lost)
            self.assertEqual(self.solved(data) - self.solved(old), gained)

    def test_cutoffs(self):
        for host, counts in (("ai01", [(12, 12), (0, 0), (0, 0), (12, 12), (0, 0), (12, 12), (0, 0)]),
                             ("ai02", [(12, 12), (12, 12), (6, 6), (12, 12), (4, 4), (12, 12), (0, 0)])):
            self.check_cutoff_rows(report("cutoff", host), report("third", host), path("third", host),
                                   report("wide", host), [217, 228, 316, 617, 869, 890, 1020], counts)
            self.check_cutoff_rows(report("extra", host), report("third", host), path("third", host),
                                   report("wide", host), [495], [(12, 12)])
            self.check_cutoff_rows(report("changed", host), report("third", host), path("third", host),
                                   report("wide", host), [730], [(0, 1) if host == "ai01" else (12, 12)])
