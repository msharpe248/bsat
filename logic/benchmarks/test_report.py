"""Exercise the report checks offline, including corrupted answers and costs."""
import json
import unittest

from check import check
from compare import regressions, verify
from mixed import generate
from fetch import HERE
from run import LIMIT, classify, summary


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((HERE.parent / "benchmark_results/qfbv-dev-1.json").read_text())
        self.rows = self.data["rows"]

    def test_baseline(self):
        self.assertEqual(len(check(self.data)), 8)

    def test_paired_results(self):
        for host in ("ai01", "ai02"):
            folder = HERE.parent / "benchmark_results"
            reference = json.loads((folder / f"dev1-{host}.json").read_text())
            check(reference)
            pair = json.loads((folder / f"mixed-1-{host}.json").read_text())
            self.assertEqual(reference["executables"]["bsat"], pair["binaries"]["baseline"])
            self.assertFalse(regressions(pair))
            study = json.loads((folder / f"dot-4-{host}.json").read_text())
            self.assertEqual(study["sources"], pair["sources"])
            self.assertEqual(study["input"], "dot_product.4_bit.smt2")
            self.assertEqual(set(study["rows"]), {"original", "all", "without-reordering",
                                                  "without-sharing", "without-folding"})
            for variant in study["rows"].values():
                self.assertEqual(len(variant["runs"]), 5)
                for trial in variant["runs"]:
                    self.assertEqual((trial["reply"], trial["exit"]), ("unsat", 0))
                    self.assertTrue(0 <= trial["wall_s"] <= study["limit_s"])
            result = pair["rows"]["saturate-5-sat.smt2"]["runs"]["simplify"]
            result[0] = "sat\n((x #b0) (y #b1))"
            with self.assertRaisesRegex(ValueError, "saturate-5"):
                verify(pair)
            result[:] = ["timeout", LIMIT, LIMIT, 1024]
            self.assertTrue(regressions(pair))

    def test_oracle(self):
        cases = list(generate())
        self.assertEqual(len({p.text for p in cases}), 256)
        for p in cases:
            if p.expected == "sat":
                x, y = p.models[0]
                self.assertTrue(p.accepts(f"sat\n((x #b{x:0{p.width}b}) (y #b{y:0{p.width}b}))"))
                bad = next(x ^ (1 << i) for i in range(p.width) if (x ^ (1 << i), y) not in p.models)
                self.assertFalse(p.accepts(f"sat\n((x #b{bad:0{p.width}b}) (y #b{y:0{p.width}b}))"))
            else:
                self.assertFalse(p.models)
                self.assertFalse(p.accepts("sat"))

    def test_missing_case(self):
        self.rows.pop()
        with self.assertRaisesRegex(ValueError, "incomplete"):
            check(self.data)

    def test_wrong_answer(self):
        result = self.rows[0]["runs"]["bsat"]
        result.update(stdout="sat", outcome="disagreement")
        self.assertIsNone(summary(self.rows, "bsat")["mean_par2_s"])
        with self.assertRaisesRegex(ValueError, "disagreement"):
            check(self.data)

    def test_deadline(self):
        result = self.rows[0]["runs"]["bsat"]
        result["wall_s"] = LIMIT + 0.001
        with self.assertRaisesRegex(ValueError, "bsat on"):
            check(self.data)

    def test_costs(self):
        for code, output, err, late, expected in [
            (0, b"unsat", b"", True, "timeout"),
            (0, b"unknown", b"", False, "unknown"),
            (1, b"", b"unsupported: unknown command", False, "unsupported"),
            (1, b"", b"syntax: expected symbol", False, "input_error"),
            (1, b"", b"resource: token too large", False, "resource"),
            (-11, b"", b"", False, "crash"),
            (0, b"sat\nunsat", b"", False, "invalid_output"),
            (1, b"unsat", b"", False, "error"),
        ]:
            self.assertEqual(classify(code, output, err, late, "unsat"), expected)
            self.rows[0]["runs"]["bsat"]["outcome"] = expected
            self.assertEqual(summary(self.rows[:1], "bsat")["mean_par2_s"], 2 * LIMIT)


if __name__ == "__main__":
    unittest.main()
