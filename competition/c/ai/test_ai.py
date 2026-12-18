"""Run with python3 -B ai/test_ai.py from competition/c."""
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from cooling import Cooling
from corpus import check_model


def cli(*args, code=0):
    p = subprocess.run(["bin/bsat", *args], text=True, capture_output=True)
    if p.returncode != code:
        raise AssertionError((p.returncode, p.stdout, p.stderr))
    return p.stdout


class Tests(unittest.TestCase):
    def test_profiles(self):
        cli("--profile", "unknown", "--show-profile", code=1)
        baseline = cli("--show-profile")
        self.assertEqual(baseline, cli("--profile=default", "--show-profile"))
        for name, flag, setting in [
                ("structured", "--no-factor", "factor=0"),
                ("random", "--alternating", "alternating=1"),
                ("random", "--sym", "sym=1"),
                ("random", "--probing", "probing=1"),
                ("coloring", "--no-random-bursts", "random-bursts=0"),
                ("scheduling", "--alternating", "alternating=1")]:
            args = ["--profile", name, "--show-profile"]
            self.assertNotIn(setting, cli(*args))
            self.assertIn(setting, cli(flag, *args))
            self.assertEqual(cli(flag, *args), cli(*args, flag))

    def test_features(self):
        with tempfile.TemporaryDirectory() as tmp:
            cnf = Path(tmp) / "tiny.cnf"
            cnf.write_text("p cnf 3 2\n1 -2 0\n1 2 3 0\n")
            row = cli("--features", "-q", cnf).split()
            self.assertEqual(row[:2], ["c", "features"])
            self.assertEqual(list(map(float, row[5:9])), [0, .5, .5, 0])
            self.assertAlmostEqual(float(row[9]), .8)
            for name in cli("--list-profiles").split():
                out = cli("--profile", name, cnf, code=10)
                check_model(3, [[1, -2], [1, 2, 3]], out)

    @patch("cooling.time.sleep")
    @patch("cooling.temperature", side_effect=[40, 78, 69, 65, 42, 42, 43])
    def test_cooling(self, read, sleep):
        with Cooling(lambda: None) as guard:
            guard.last -= 6
            guard.check()
            self.assertEqual([c.args[0] for c in sleep.call_args_list], [120, 15])
            guard.start -= 601
            guard.last -= 6
            guard.check()
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [120, 15, 120, 120])

    @patch("cooling.temperature", side_effect=RuntimeError)
    def test_no_sensor(self, read):
        with self.assertRaises(RuntimeError):
            with Cooling(lambda: None):
                self.fail("ran without temperature data")


if __name__ == "__main__":
    unittest.main()
