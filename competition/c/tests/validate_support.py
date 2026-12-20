#!/usr/bin/env python3
"""Cross-check bounded support search against exhaustive small assignments."""
import argparse
import itertools
from pathlib import Path
import random
import tempfile

from validate import run_case


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--solver', type=Path, required=True)
    parser.add_argument('--checker', type=Path, required=True)
    args = parser.parse_args()
    rng = random.Random(20261218)
    count = 0
    with tempfile.TemporaryDirectory() as tmp:
        for trial in range(80):
            # Each of three guards has three options. Guard 10 is true.
            # The other guards can be mandatory, optional, or activated
            # by several choices. Include both SAT and UNSAT instances.
            clauses = [[10], [-10, 1, 2, 3], [-11, 4, 5, 6], [-12, 7, 8, 9]]
            if trial % 2:
                clauses += [[-x, 11] for x in (1, 2, 3)] + [[-x, 12] for x in (4, 5, 6)]
            else:
                clauses += [[11, 9], [12, 3]]
            if trial % 5 == 0:
                clauses += [[-11, 1], [1, -12], [-1]]
            pairs = [[-x, -y] for x, y in itertools.combinations(range(1, 10), 2)
                     if rng.random() < 0.3 + 0.07 * (trial % 10)]
            if not pairs:
                pairs = [[-1, -2]]
            clauses += pairs + rng.choices(pairs, k=64)
            rng.shuffle(clauses)
            for budget in (2, 1000):
                options = ['--support-budget', str(budget), '--no-matching']
                if (trial + budget//2) % 2:
                    options.append('--binary-proof')
                err = run_case(str(args.solver.resolve()), 12, clauses, options,
                               Path(tmp), str(args.checker.resolve()))
                if err is not None:
                    raise RuntimeError((trial, options, err))
                count += 1
        # Signed rows with disjoint variables and random cross-row bans.
        for trial in range(80):
            rows = [[x if rng.getrandbits(1) else -x for x in range(i, i+3)]
                    for i in (1, 4, 7)]
            pairs = [[-x, -y] for a, b in itertools.combinations(rows, 2)
                     for x in a for y in b if rng.random() < 0.3 + 0.07 * (trial % 10)]
            clauses = rows + pairs
            if trial % 3 == 0:
                # These implications are absent from the exclusion projection.
                clauses.extend([[-row[0], row[1]] for row in rows])
            rng.shuffle(clauses)
            for budget in (2, 1000):
                options = ['--support-budget', str(budget), '--no-matching', '--support-model']
                if (trial + budget//2) % 2:
                    options.append('--binary-proof')
                err = run_case(str(args.solver.resolve()), 9, clauses, options,
                               Path(tmp), str(args.checker.resolve()))
                if err is not None:
                    raise RuntimeError((trial, options, err))
                count += 1
    print(f'PASS: {count} support truth-table, model and proof checks')


if __name__ == '__main__':
    main()
