"""Check paired benchmarks after packing model labels and adding assignments."""
import hashlib
import json
from pathlib import Path
import unittest

from check_release import RESULTS
import assignment_memory
import assignment_pair
from fetch import HERE, digest
from test_model_label_study import report as previous
from test_shift_study import PairedChecks


def path(group, host):
    return RESULTS / f"assignment-1-{group}-{host}.json"


def report(group, host):
    return json.loads(path(group, host).read_text())


class AssignmentTests(PairedChecks, unittest.TestCase):
    build = assignment_pair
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
            self.assertEqual(data["runner"], digest(Path(assignment_memory.__file__)))
            self.assertEqual(data["harness"], digest(HERE / "lifetimes.py"))
            self.assertEqual(data["measure"], digest(HERE / "measure.c"))
            self.assertEqual(set(data["runs"]), {"explicit", "inline", "nested", "deep"})
            for name, (text, expected) in assignment_memory.cases():
                self.assertEqual(data["inputs"][name], hashlib.sha256(text.encode()).hexdigest())
                if name in ("explicit", "inline"):
                    self.assertEqual(data["inputs"][name], previous("lifetime", host)["inputs"][name])
                self.assertTrue(expected.endswith("unsat\n"))
                runs = data["runs"][name]
                for mode in ("before", "after"):
                    self.assertEqual(len(runs[mode]), 4)
                    for row in runs[mode]:
                        self.assertTrue(0 < row["wall_s"] < 120)
                        self.assertTrue(0 < row["peak_rss_kib"] < 1024**2)
                if name in ("inline", "nested"):
                    self.assertLess(max(t["peak_rss_kib"] for t in runs["after"]),
                                    min(t["peak_rss_kib"] for t in runs["before"]))

    def test_wide(self):
        for host, bsat, ref in (("ai01", 641, 500), ("ai02", 651, 521)):
            data = report("wide", host)
            self.check_wide_rows(data, report("third", host), bsat, ref)
            old = previous("wide", host)
            keys = list(data["rows"])
            gained = {keys[217], keys[495]} if host == "ai01" else {keys[1020]}
            self.assertFalse(self.solved(old) - self.solved(data))
            self.assertEqual(self.solved(data) - self.solved(old), gained)

    def test_cutoffs(self):
        for host, counts in (("ai01", [(12, 12), (1, 1), (0, 0), (12, 12), (0, 0), (12, 12), (0, 0)]),
                             ("ai02", [(12, 12), (12, 12), (11, 9), (12, 12), (4, 4), (12, 12), (0, 0)])):
            self.check_cutoff_rows(report("cutoff", host), report("third", host), path("third", host),
                                   report("wide", host), [217, 228, 316, 617, 869, 890, 1020], counts)
            self.check_cutoff_rows(report("extra", host), report("third", host), path("third", host),
                                   report("wide", host), [495], [(12, 12)])
