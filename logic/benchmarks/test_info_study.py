"""Check paired benchmarks after adding solver information and command acknowledgements."""
import hashlib
import json
from pathlib import Path
import unittest

from check_release import RESULTS
import info_memory
import info_pair
from fetch import HERE, digest
from test_assertion_study import report as previous
from test_shift_study import PairedChecks


def path(group, host):
    return RESULTS / f"info-1-{group}-{host}.json"


def report(group, host):
    return json.loads(path(group, host).read_text())


class InfoTests(PairedChecks, unittest.TestCase):
    build = info_pair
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
            self.assertEqual(data["runner"], digest(Path(info_memory.__file__)))
            self.assertEqual(data["harness"], digest(HERE / "lifetimes.py"))
            self.assertEqual(data["measure"], digest(HERE / "measure.c"))
            self.assertEqual(set(data["runs"]), {"unit", "compressed"})
            for name, levels in (("unit", 1), ("compressed", 2**64 - 1)):
                for option in ("on", "off"):
                    text, expected = info_memory.workload(levels, option == "on")
                    self.assertEqual(data["inputs"][name][option], hashlib.sha256(text.encode()).hexdigest())
                    self.assertEqual(len(expected.splitlines()), 16386 if option == "on" else 2)
                runs = data["runs"][name]
                self.assertEqual(set(runs), {"before", "after", "inspected"})
                for rows in runs.values():
                    self.assertEqual(len(rows), 6)
                    for row in rows:
                        self.assertTrue(0 < row["wall_s"] < 120)
                        self.assertTrue(0 < row["peak_rss_kib"] < 1024**2)

    def test_wide(self):
        for host, bsat, ref in (("ai01", 640, 499), ("ai02", 651, 522)):
            data = report("wide", host)
            self.check_wide_rows(data, report("third", host), bsat, ref)
            old = previous("wide", host)
            keys = list(data["rows"])
            gained = {keys[217]} if host == "ai01" else set()
            lost = {keys[730]} if host == "ai01" else set()
            self.assertEqual(self.solved(old) - self.solved(data), lost)
            self.assertEqual(self.solved(data) - self.solved(old), gained)

    def test_cutoffs(self):
        for host, counts in (("ai01", [(12, 12), (1, 0), (0, 0), (12, 12), (0, 0), (12, 12), (0, 0)]),
                             ("ai02", [(12, 12), (12, 12), (6, 5), (12, 12), (4, 4), (12, 12), (0, 0)])):
            self.check_cutoff_rows(report("cutoff", host), report("third", host), path("third", host),
                                   report("wide", host), [217, 228, 316, 617, 869, 890, 1020], counts)
            self.check_cutoff_rows(report("extra", host), report("third", host), path("third", host),
                                   report("wide", host), [495], [(12, 12)])
            self.check_cutoff_rows(report("changed", host), report("third", host), path("third", host),
                                   report("wide", host), [730], [(0, 1) if host == "ai01" else (12, 12)])
