"""Corpus identities, timing records and transfer split checks."""
from collections import Counter
from hashlib import sha256
import unittest

from diverse import FAMILIES, TRANSFER, formula, instance, manifest, placement, roster, split


class Diverse(unittest.TestCase):
    def test_roster(self):
        cases = roster()
        self.assertEqual(len(set(cases)), 10000)
        self.assertEqual(Counter(split(*k) for k in cases),
                         dict(train=6000, validation=1000, test=1000, transfer=2000))
        self.assertTrue(all((f in TRANSFER) == (split(f, i) == "transfer") for f, i in cases))
        self.assertEqual(Counter(placement(*k)[0] for k in cases), dict(ai01=3890, ai02=6110))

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
