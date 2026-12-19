"""Corpus identities, timing records and transfer split checks."""
from collections import Counter
from hashlib import sha256
import unittest
import os
from pathlib import Path
import signal
import sys
import tempfile
from unittest.mock import patch

from diverse import (CONFIRM_LIMIT, CONFIRM_MODES, CONFIRM_SEEDS, FAMILIES, MODES, SEEDS,
                     TRANSFER, confirmation, expansion, formula, instance, manifest,
                     placement, roster, split)


class Diverse(unittest.TestCase):
    def test_roster(self):
        cases = roster()
        self.assertEqual(len(set(cases)), 10000)
        self.assertEqual(Counter(split(*k) for k in cases),
                         dict(train=6000, validation=1000, test=1000, transfer=2000))
        self.assertTrue(all((f in TRANSFER) == (split(f, i) == "transfer") for f, i in cases))
        self.assertEqual(Counter(placement(*k)[0] for k in cases), dict(ai01=3890, ai02=6110))

    def test_timeout_boundary(self):
        from general_eval import measure
        previous = signal.getsignal(signal.SIGALRM)
        self.addCleanup(signal.signal, signal.SIGALRM, previous)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"result"
            with patch.object(os, "waitid", create=True, side_effect=TimeoutError) as wait:
                code, *_ = measure([sys.executable, "-c", "import time; time.sleep(1)"], path, 2)
                self.assertEqual(code, 0)
                self.assertTrue(wait.call_args.args[2] & os.WNOWAIT)
            code, *_ = measure([sys.executable, "-c", "raise SystemExit(10)"], path, 2)
            self.assertEqual(code, 10)
            code, *_ = measure([sys.executable, "-c", "import time; time.sleep(1)"], path, .025)
            self.assertEqual(code, 0)

    def test_expansion(self):
        self.assertEqual(len(set(expansion())), 4000)
        self.assertFalse(set(expansion()) & set(roster()))
        self.assertTrue(all(split(*k) == "train" for k in expansion()))

    def test_records(self):
        from diverse_report import validate
        _, row = instance("uniform", 71)
        row.update(features=[0]*10, runs=[
            dict(seed=s, mode=m, status=10, par2=.01, cpu=.01, rss_kib=100, work=[0]*3)
            for s in SEEDS for m in MODES])
        validate(row)
        for bad in ({"status": 20}, {"par2": 1}, {"cpu": float("nan")}, {"work": [-1]*3}):
            with self.assertRaises(ValueError):
                validate(dict(row, runs=[dict(row["runs"][0], **bad), *row["runs"][1:]]))
        with self.assertRaises(ValueError):
            validate(dict(row, runs=row["runs"][:-1]))
        with self.assertRaises(ValueError):
            validate(dict(row, runs=row["runs"]+[row["runs"][0]]))

    def test_confirmation(self):
        from diverse_report import validate
        self.assertEqual(len(set(confirmation())), 1000)
        self.assertFalse(set(roster()+expansion()) & set(confirmation()))
        _, row = instance(*confirmation()[0])
        row.update(features=[0]*10, runs=[
            dict(seed=s, mode=m, status=10, par2=.01, cpu=.01, rss_kib=100, work=[0]*3,
                 action="router-rules") for s in CONFIRM_SEEDS for m in CONFIRM_MODES])
        validate(row, CONFIRM_MODES, CONFIRM_SEEDS, CONFIRM_LIMIT)
        trial = next(t for t in row["runs"] if t["mode"] == "diverse")
        trial["work"][1] += 1
        with self.assertRaises(ValueError):
            validate(row, CONFIRM_MODES, CONFIRM_SEEDS, CONFIRM_LIMIT)
        trial.update(work=[0]*3, action="random")
        with self.assertRaises(ValueError):
            validate(row, CONFIRM_MODES, CONFIRM_SEEDS, CONFIRM_LIMIT)

    def test_paired_control(self):
        from diverse_eval import paired
        pairs = [("school", dict(diverse=.1, control=.2)),
                 ("coloring", dict(diverse=.2, control=.4))]
        self.assertEqual(paired(pairs, "control"), (50., 50., 50.))

    def test_decision_audit(self):
        import math
        from decision_data import FORCED
        from decision_report import check_points
        # A live auxiliary variable may have an ID beyond the input header.
        row = dict(family="timetable", index=0, variables=100, runs=[
            dict(seed=3, mode=mode, status=10, work=[9, 4, 5],
                 points=[[32, 45, 24, 101, k, math.log1p(101)]+[0.]*15])
            for k, mode in enumerate(FORCED)])
        check_points(row, [3])
        point = row["runs"][2]["points"][0]
        for index, value in [(0, 20), (2, 102), (3, 24), (4, 1), (6, .25), (8, float("nan"))]:
            old = point[index]
            point[index] = value
            with self.assertRaises(ValueError):
                check_points(row, [3])
            point[index] = old
        row["runs"].append(dict(seed=3, mode="default", status=10, work=[8, 4, 5]))
        with self.assertRaises(ValueError):
            check_points(row, [3])

    def test_instance(self):
        for family in FAMILIES:
            data, row = instance(family, 77)
            n, cnf = formula(family, 77)
            self.assertEqual(sha256(data).hexdigest(), row["sha256"])
            self.assertEqual((row["variables"], row["clauses"]), (n, len(cnf)))
            self.assertTrue(all(c and all(1 <= abs(l) <= n for l in c) for c in cnf))
            with self.assertRaises(ValueError):
                manifest([row, dict(row, index=81, sha256="other")])


if __name__ == "__main__":
    unittest.main()
