"""Recompute walk state and paired interventions independently of the trainer."""
import math
from pathlib import Path
import random
import re
import unittest
from walk_data import Walk, formula, collect, trajectory


class Tests(unittest.TestCase):
    def test_snapshot(self):
        target, cnf = formula(31807, 120, 4.5)
        rng = random.Random(4)
        w = Walk(120, cnf)
        for step in range(128):
            self.assertEqual(w.count, [sum(w.bits[abs(l)] == (l > 0) for l in c) for c in cnf])
            self.assertEqual(sorted(w.bad), [i for i, count in enumerate(w.count) if not count])
            self.assertTrue(all(w.where[c] == j for j, c in enumerate(w.bad)))
            if not w.bad:
                break
            c = cnf[w.bad[0]]
            self.assertTrue(any(target[abs(l)] == (l > 0) for l in c))
            for l in c:
                b, m, *_ = w.features(l)
                copy = w.copy()
                copy.flip(l)
                self.assertEqual(len(copy.bad)-len(w.bad), 4*(b-m))
            saved = w.copy()
            first = [w.outcome(l, step) for l in c]
            self.assertEqual(first, [w.outcome(l, step) for l in reversed(c)][::-1])
            self.assertEqual(vars(saved), vars(w))
            w.step(rng, c)

    def test_evolved_rule(self):
        from walk_evolve import weight
        rule = (0, 0, -1, 1, 0)
        self.assertEqual(weight([0, .25, 0, .5, .1, .1], rule), 2)
        self.assertEqual(weight([0, .25, 4, .5, .1, .1], rule), .25)

    def test_walk_table(self):
        from walk_table import scorer, index
        x = [1, .25, .125, .25, .5625, .375]
        self.assertAlmostEqual(scorer()(x), 5.9308276, places=5)
        self.assertEqual(index(x), 128*4+16+5)
        self.assertEqual(index([100, 0, 100, 0, 0, 100]), 1023)
        self.assertEqual(index([0, 0, 0, 0, 100, 0]), 0)

    def test_distilled_weights(self):
        header = Path(__file__).with_name("walk_table.h").read_text()
        weights = [int(x) for x in re.findall(r"\d+", header.split("{", 1)[1])]
        self.assertEqual(len(weights), 1024)
        # The teacher's clipped log adjustment is in [-1, 1].
        self.assertTrue(all(round(4096/math.e) <= w <= round(4096*math.e) for w in weights))

    def test_repeat(self):
        self.assertEqual(collect(121), collect(121))
        self.assertEqual(trajectory(256, 128, 20, 19, 24, 2),
                         [20/256, 19/256, -4/256, .125, 1/64, .625])


if __name__ == "__main__":
    unittest.main()
