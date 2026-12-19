"""Regression tests for paired Linux compiler measurements."""
from copy import deepcopy
import unittest

from compiler_build import COMPILERS, VARIANTS
from compiler_report import (MODES, PAIRS, COUNTS, BASE, FRESH, LIMIT, SECONDS, TRAIN, SEED,
                             flags, plan, SOLVE_SECONDS, confirm_plan, combine, validate)


class CompilerTests(unittest.TestCase):
    def test_controls(self):
        self.assertEqual(flags("release"), ["-O3", "-march=native", "-flto", "-DNDEBUG"])
        self.assertNotIn("-flto", flags("no-lto"))
        self.assertNotIn("-march=native", flags("generic"))
        self.assertIn("-ffp-contract=off", flags("no-contract"))
        self.assertEqual(len(VARIANTS)+1, len(PAIRS))
        for core in range(1, len(PAIRS)+1):
            school = [(m, k) for i, _, m, k in plan(core) if i == 115]
            self.assertEqual({m.split("-")[0] for m, _ in school}, set(COMPILERS))
            self.assertEqual(len({m.split("-", 1)[1] for m, _ in school}), 1)

    def test_wide(self):
        from compiler_bench import CORES, INDEX, SOLVES, WIDE, wide_plan
        self.assertEqual(len(WIDE), 122)
        self.assertFalse(set(WIDE).intersection((*INDEX, *SOLVES, 115)))
        for host, count in CORES.items():
            slots = {(i, m): core for core in range(1, count+1)
                     for i, _, m, _ in wide_plan(host, core)}
            self.assertEqual(len(slots), 244)
            for i in WIDE:
                self.assertEqual(slots[i, "gcc-release"], slots[i, "gcc-pgo"])

    def test_confirm(self):
        first = dict(machine=dict(run="A", checker="a"*64, builds={"gcc-release": "base"}), rows=[])
        extra = dict(machine=dict(run="B", checker="b"*64, solve_seconds=SOLVE_SECONDS,
                                  builds={"gcc-release": "base", "gcc-contract": "new"}), rows=[])
        info = combine(first, extra)["machine"]
        self.assertEqual(info["initial_checker"], first["machine"]["checker"])
        self.assertEqual(info["checker"], extra["machine"]["checker"])
        extra["machine"]["builds"]["gcc-release"] = "changed"
        with self.assertRaises(ValueError):
            combine(first, extra)

    def test_archive(self):
        h = "a"*64
        builds = {}
        for mode in (*MODES, "gcc-contract"):
            cc, v = mode.split("-", 1)
            opts = flags(v)
            if v == "pgo":
                opts += (["-fprofile-use=$BUILD/profile", "-Werror=missing-profile"] if cc == "gcc"
                         else ["-fprofile-instr-use=$BUILD/train.profdata",
                               "-Werror=profile-instr-out-of-date", "-Werror=profile-instr-unprofiled"])
            builds[mode] = dict(flags=opts, sha256=h, size=99)
        info = dict(host="ai01", baseline=BASE, fresh=FRESH, train=TRAIN, source=h, checker=h, initial_checker=h,
                    seed=SEED, conflicts=LIMIT, seconds=SECONDS, solve_seconds=SOLVE_SECONDS, builds=builds)
        rows = [dict(index=i, rep=rep, kind=k, core=c, mode=m, wall=76., cpu=75., rss=12,
                     proof=h, model=h, status=0, counts=dict.fromkeys(COUNTS, LIMIT))
                for c in range(1, 8) for i, rep, m, k in (*plan(c), *confirm_plan(c))]
        first = dict(machine=info, rows=rows)
        second = deepcopy(first)
        second["machine"]["host"] = "ai02"
        self.assertEqual(len(rows), 554)
        validate([first, second])
        for change in (dict(core=7), dict(cpu=0), dict(proof="bad"), dict(proof="b"*64),
                       dict(counts=dict.fromkeys(COUNTS, 0))):
            with self.assertRaises(ValueError):
                validate([dict(first, rows=[dict(rows[0], **change), *rows[1:]]), second])
        with self.assertRaises(ValueError):
            validate([dict(first, rows=rows[:-1]), second])
        with self.assertRaises(ValueError):
            validate([first, first])


if __name__ == "__main__":
    unittest.main()
