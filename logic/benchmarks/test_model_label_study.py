"""Check paired benchmarks after adding labels to model requests."""
import hashlib
import json
from pathlib import Path
import unittest

from check_release import RESULTS
import model_label_lifetimes
import model_label_pair
from fetch import HERE, digest
from test_command_study import report as previous
from test_shift_study import PairedChecks


def path(group, host):
    return RESULTS / f"model-labels-1-{group}-{host}.json"


def report(group, host):
    return json.loads(path(group, host).read_text())


class ModelLabelTests(PairedChecks, unittest.TestCase):
    build = model_label_pair
    report = staticmethod(report)
    previous = staticmethod(previous)

    def test_lifetime(self):
        for host in ("ai01", "ai02"):
            data = report("lifetime", host)
            self.assertEqual(data["host"], host)
            self.assertEqual(data["sources"], self.build.SOURCE)
            self.assertEqual(data["solver"], report("third", host)["tools"]["after"])
            self.assertEqual(data["runner"], digest(Path(model_label_lifetimes.__file__)))
            self.assertEqual(data["harness"], digest(HERE / "lifetimes.py"))
            self.assertEqual(data["measure"], digest(HERE / "measure.c"))
            self.assertEqual((data["rounds"], data["trials"]), (8192, 4))
            for name in ("explicit", "inline"):
                text, expected = model_label_lifetimes.workload(data["rounds"], name == "inline")
                self.assertEqual(data["inputs"][name], hashlib.sha256(text.encode()).hexdigest())
                self.assertEqual(expected.splitlines().count("sat"), 2)
                self.assertEqual(len(expected.splitlines()), data["rounds"] + 4)
                self.assertIn("((n0 false) (n8191 false))", expected)
                self.assertTrue(expected.endswith("unsat\n"))
                self.assertEqual(len(data["runs"][name]), data["trials"])
                for row in data["runs"][name]:
                    self.assertTrue(0 < row["wall_s"] < 120)
                    self.assertTrue(0 < row["peak_rss_kib"] < 1024**2)

    def test_wide(self):
        for host, bsat, ref in (("ai01", 639, 501), ("ai02", 650, 521)):
            data = report("wide", host)
            self.check_wide_rows(data, report("third", host), bsat, ref)
            old = previous("wide", host)
            keys = list(data["rows"])
            lost = {keys[217], keys[495]} if host == "ai01" else set()
            gained = {keys[869]} if host == "ai02" else set()
            self.assertEqual(self.solved(old) - self.solved(data), lost)
            self.assertEqual(self.solved(data) - self.solved(old), gained)

    def test_cutoffs(self):
        for host, counts in (("ai01", [(12, 12), (0, 1), (0, 0), (12, 12), (0, 0), (12, 12), (0, 0)]),
                             ("ai02", [(12, 12), (12, 12), (7, 5), (12, 12), (4, 2), (12, 12), (0, 0)])):
            self.check_cutoff_rows(report("cutoff", host), report("third", host), path("third", host),
                                   report("wide", host), [217, 228, 316, 617, 869, 890, 1020], counts)
            self.check_cutoff_rows(report("extra", host), report("third", host), path("third", host),
                                   report("wide", host), [495], [(12, 12)])
