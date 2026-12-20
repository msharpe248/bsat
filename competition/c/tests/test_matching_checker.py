"""Negative and differential checks for addition-only matching certificates."""
from itertools import combinations
import os
from pathlib import Path
import random
import shutil
import subprocess
import tempfile
import unittest

from validate import verify_proof


@unittest.skipUnless(shutil.which("c++"), "C++17 compiler needed for the test checker")
class MatchingChecker(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.path = Path(cls.temp.name)
        cls.checker = cls.path / "checker"
        cls.cnf = cls.path / "input.cnf"
        cls.proof = cls.path / "proof.drat"
        subprocess.run(["c++", "-O2", "-std=c++17", Path(__file__).with_name("check_matching.cpp"),
                        "-o", cls.checker], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def check(self, expected):
        run = subprocess.run([self.checker, self.cnf, self.proof], capture_output=True, timeout=5)
        self.assertEqual(run.returncode, 0 if expected else 2)
        self.assertEqual(run.stdout, b"s VERIFIED\n" if expected else b"")

    def test_format_and_empty(self):
        self.cnf.write_text("c units\np cnf 1 2\n1 0\n-1 0\n")
        self.proof.write_bytes(b"a\0")
        self.check(True)
        for data in (b"", b"d\0a\0", b"a", b"a\0a\0", b"a\x01\0a\0", b"a\x80"):
            self.proof.write_bytes(data)
            self.check(False)
        self.proof.write_bytes(b"a\0")
        for data in ("p cnf 1 1\n1 0\n", "p cnf 1 2\n1 0\n", "p cnf 1 2\n1 0 -1",
                     "p cnf 1 1\n1 0 -1 0\n", "p cnf 1 2\n2 0 -2 0\n"):
            self.cnf.write_text(data)
            self.check(False)

    def test_missing_exclusion(self):
        # A correct proof for a 6-clique on five colors must fail when
        # we remove a single edge constraint to permit a shared color.
        solver = Path(os.getenv("BSAT_AI_SOLVER", "bin/bsat")).resolve()
        if not solver.exists():
            self.skipTest("build bin/bsat first")
        for seed in range(3):
            rng = random.Random(5000 + seed)
            xs = [v * rng.choice((-1, 1)) for v in range(1, 31)]
            rng.shuffle(xs)
            rows = [xs[i:i+5] for i in range(0, 30, 5)]
            clauses = rows + [[-a, -b] for col in zip(*rows) for a, b in combinations(col, 2)]

            def write():
                self.cnf.write_text(f"p cnf 30 {len(clauses)}\n" +
                                    "".join(" ".join(map(str, c))+" 0\n" for c in clauses))

            write()
            run = subprocess.run([solver, "--auto-symmetry", "--no-matching", "--binary-proof",
                                  "--proof", self.proof, self.cnf], capture_output=True, timeout=5)
            self.assertEqual(run.returncode, 20)
            data = self.proof.read_bytes()
            verify_proof(clauses, data, True, allow_rat=True)
            self.check(True)
            self.proof.write_bytes(data[:-2])
            self.check(False)
            self.proof.write_bytes(data)
            clauses.pop()
            write()
            self.check(False)


if __name__ == "__main__":
    unittest.main()
