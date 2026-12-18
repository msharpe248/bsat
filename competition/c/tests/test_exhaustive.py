"""Positive and negative controls for the independent split checker."""
import io
import itertools
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import exhaustive


class Check(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.kernel = Path(directory.name) / "kernel"
        subprocess.run([os.environ.get("CC", "cc"), "-O2", "-std=c11",
                        Path(__file__).with_name("exhaustive.c"), "-o", cls.kernel], check=True)

    def run_kernel(self, data, expected):
        result = subprocess.run([self.kernel], input=data, text=True, capture_output=True)
        self.assertEqual(result.returncode, expected)
        self.assertEqual(result.stdout, "s VERIFIED UNSAT\n" if expected == 0 else "")

    def test_splits(self):
        # Opposite values of the last variable required by the same prefix.
        rows = [" ".join(map(str, row)) + " 0\n" for row in
                itertools.product(*[(x, -x) for x in range(1, 5)])]
        for skip in range(-1, len(rows)):
            subset = [r for i, r in enumerate(rows) if i != skip]
            cnf = f"c test\np cnf 4 {len(subset)}\n" + "".join(subset)
            self.run_kernel(exhaustive.encode(io.StringIO(cnf)), 0 if skip < 0 else 1)

    def test_last_batch(self):
        rows = [f"{x} 0\n" for x in range(1, 15)]
        self.run_kernel("14 14 14\n" + "".join(rows), 1)
        self.run_kernel("14 15 14\n" + "".join(rows) + "-14 0\n", 0)

    def test_invalid(self):
        self.run_kernel("2 1 0\n1 2 0\n", 1)
        self.run_kernel("2 1 1\n1 2 2 0\n", 2)
        self.run_kernel("1 2 0\n1 0 -1 0 junk", 2)
        for body in ["", "1 0", "1 0 -1", "1 0 -3 0", "1 0 1 1 0", "1 0 -1 0 1 0"]:
            with self.assertRaises(ValueError):
                exhaustive.encode(io.StringIO("p cnf 2 2\n" + body))


if __name__ == "__main__":
    unittest.main()
