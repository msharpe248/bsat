"""Exercise the report checks offline, including corrupted answers and costs."""
import json
import unittest

from check import check
from fetch import HERE
from run import LIMIT, classify, summary


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((HERE.parent / "benchmark_results/qfbv-dev-1.json").read_text())
        self.rows = self.data["rows"]

    def test_baseline(self):
        self.assertEqual(len(check(self.data)), 8)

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
