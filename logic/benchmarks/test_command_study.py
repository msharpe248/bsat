"""Check paired benchmarks after adding labels to definitions and assumptions."""
import hashlib
import json
from pathlib import Path
import unittest

from check_release import RESULTS
import command_lifetimes
import command_pair
from fetch import HERE, digest
from test_inline_study import report as previous
from test_shift_study import PairedChecks


def path(group, host):
    return RESULTS / f"command-1-{group}-{host}.json"


def report(group, host):
    return json.loads(path(group, host).read_text())


class CommandTests(PairedChecks, unittest.TestCase):
    build = command_pair
    report = staticmethod(report)
    previous = staticmethod(previous)

    def test_lifetime(self):
        for host in ("ai01", "ai02"):
            data = report("lifetime", host)
            self.assertEqual(data["host"], host)
            self.assertEqual(data["sources"], self.build.SOURCE)
            self.assertEqual(data["solver"], report("third", host)["tools"]["after"])
            self.assertEqual(data["runner"], digest(Path(command_lifetimes.__file__)))
            self.assertEqual(data["harness"], digest(HERE / "lifetimes.py"))
            self.assertEqual(data["measure"], digest(HERE / "measure.c"))
            self.assertEqual((data["rounds"], data["trials"]), (8192, 4))
            for name in ("explicit", "inline"):
                text, expected = command_lifetimes.workload(data["rounds"], name == "inline")
                self.assertEqual(data["inputs"][name], hashlib.sha256(text.encode()).hexdigest())
                self.assertEqual(expected.splitlines().count("sat"), data["rounds"])
                self.assertTrue(expected.endswith("unsat\n"))
                self.assertEqual(len(data["runs"][name]), data["trials"])
                for row in data["runs"][name]:
                    self.assertTrue(0 < row["wall_s"] < 120)
                    self.assertTrue(0 < row["peak_rss_kib"] < 1024**2)

    def test_wide(self):
        for host, bsat, ref in (("ai01", 641, 500), ("ai02", 649, 521)):
            data = report("wide", host)
            self.check_wide_rows(data, report("third", host), bsat, ref)
            old = previous("wide", host)
            lost = {list(data["rows"])[869]} if host == "ai02" else set()
            self.assertEqual(self.solved(old) - self.solved(data), lost)
            self.assertFalse(self.solved(data) - self.solved(old))

    def test_cutoffs(self):
        for host, counts in (("ai01", [(12, 12), (1, 0), (0, 0), (12, 12), (0, 0), (12, 12), (0, 0)]),
                             ("ai02", [(12, 12), (12, 12), (5, 7), (12, 12), (5, 4), (12, 12), (0, 0)])):
            self.check_cutoff_rows(report("cutoff", host), report("third", host), path("third", host),
                                   report("wide", host), [217, 228, 316, 617, 869, 890, 1020], counts)
