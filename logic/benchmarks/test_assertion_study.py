"""Check paired benchmarks after adding assertion retrieval and UNSAT explanations."""
import hashlib
import json
from pathlib import Path
import unittest

from check_release import RESULTS
import assertion_memory
import assertion_pair
from fetch import HERE, digest
from test_assignment_study import report as previous
from test_shift_study import PairedChecks


def path(group, host):
    return RESULTS / f"assertion-1-{group}-{host}.json"


def report(group, host):
    return json.loads(path(group, host).read_text())


class AssertionTests(PairedChecks, unittest.TestCase):
    build = assertion_pair
    report = staticmethod(report)
    previous = staticmethod(previous)

    def test_lifetime(self):
        for host in ("ai01", "ai02"):
            data = report("lifetime", host)
            third = report("third", host)
            for key in ("host", "control", "sources"):
                self.assertEqual(data[key], third[key])
            for mode in ("before", "after"):
                self.assertEqual(data["tools"][mode], third["tools"][mode])
            self.assertEqual(data["runner"], digest(Path(assertion_memory.__file__)))
            self.assertEqual(data["harness"], digest(HERE / "lifetimes.py"))
            self.assertEqual(data["measure"], digest(HERE / "measure.c"))
            self.assertEqual(set(data["runs"]), {"together", "scoped"})
            for name, groups in (("together", 1), ("scoped", 128)):
                for option in ("on", "off"):
                    text, expected = assertion_memory.workload(groups, option == "on")
                    self.assertEqual(data["inputs"][name][option], hashlib.sha256(text.encode()).hexdigest())
                    self.assertEqual(len(expected.splitlines()), groups * (3 if option == "on" else 1) + 1)
                runs = data["runs"][name]
                self.assertEqual(set(runs), {"before", "after", "retained"})
                for rows in runs.values():
                    self.assertEqual(len(rows), 6)
                    for row in rows:
                        self.assertTrue(0 < row["wall_s"] < 120)
                        self.assertTrue(0 < row["peak_rss_kib"] < 1024**2)

    def test_wide(self):
        for host, bsat, ref in (("ai01", 640, 502), ("ai02", 651, 523)):
            data = report("wide", host)
            self.check_wide_rows(data, report("third", host), bsat, ref)
            old = previous("wide", host)
            keys = list(data["rows"])
            lost = {keys[217]} if host == "ai01" else set()
            self.assertEqual(self.solved(old) - self.solved(data), lost)
            self.assertFalse(self.solved(data) - self.solved(old))

    def test_cutoffs(self):
        for host, counts in (("ai01", [(12, 12), (2, 1), (0, 0), (12, 12), (0, 0), (12, 12), (0, 0)]),
                             ("ai02", [(12, 12), (12, 12), (9, 10), (12, 12), (4, 5), (12, 12), (0, 0)])):
            self.check_cutoff_rows(report("cutoff", host), report("third", host), path("third", host),
                                   report("wide", host), [217, 228, 316, 617, 869, 890, 1020], counts)
            self.check_cutoff_rows(report("extra", host), report("third", host), path("third", host),
                                   report("wide", host), [495], [(12, 12)])
