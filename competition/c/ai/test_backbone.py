"""Validate backbone extraction against exhaustive truth tables after make shared."""
from itertools import product
import unittest

from backbone_data import FAMILIES, backbone, generate


class Labels(unittest.TestCase):
    def test_exact(self):
        for family in FAMILIES:
            for seed in range(30):
                cnf = generate(family, seed, 9)
                models = [x for x in product((-1, 1), repeat=9)
                          if all(any(x[abs(l)-1]*l > 0 for l in clause) for clause in cnf)]
                self.assertTrue(models)
                expected = [col[0] if len(set(col)) == 1 else 0 for col in zip(*models)]
                self.assertEqual(backbone(9, cnf), expected)

    def test_unsat(self):
        with self.assertRaises(ValueError):
            backbone(1, [[1], [-1]])


if __name__ == "__main__":
    unittest.main()
