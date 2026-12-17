#!/usr/bin/env python3
"""Reproducible focused validation of local-search option combinations."""
import argparse
import random
import subprocess
import tempfile
from pathlib import Path
from validate import cnf_text, run_case


def check_cover_defaults(solver, directory):
    # Two overlapping groups with an exclusion. One short clause must
    # disqualify the entire formula unless the user explicitly opts in.
    path = directory / 'width.cnf'
    for width in (15, 16):
        clauses = [list(range(1, 17)), list(range(3, 3 + width)), [-1, -3]]
        path.write_text(cnf_text(18, clauses))
        for options, active in [([], width == 16), (['--cover-walk', '0'], False),
                                (['--cover-walk', '100'], True)]:
            result = subprocess.run([solver, '--stats', *options, str(path)],
                                    capture_output=True, text=True, timeout=10)
            flips = next((int(line.split(':')[1]) for line in result.stdout.splitlines()
                          if line.startswith('c Cover walk flips')), 0)
            if result.returncode != 10 or bool(flips) != active:
                raise RuntimeError((width, options, flips, result.stderr))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--solver', required=True, type=Path)
    parser.add_argument('--checker', required=True, type=Path)
    args = parser.parse_args()
    solver, checker = str(args.solver.resolve()), str(args.checker.resolve())
    configs = [
        ['--local-search', '--ls-interval', '1', '--alternating', '--no-probing', '--binary-proof'],
        ['--local-search', '--ls-interval', '1', '--lrb', '--no-probing'],
        ['--local-search', '--ls-interval', '1', '--no-probing'],
        ['--local-search', '--ls-interval', '1', '--no-probing', '--vmtf'],
        ['--local-search', '--ls-interval', '1', '--no-probing', '--vmtf',
         '--reuse-trail', '--binary-proof'],
        ['--local-search', '--ls-interval', '1', '--random-phase', '--inprocess',
         '--inprocess-interval', '1'],
        ['--local-search', '--ls-interval', '1', '--equiv', '--iterative-minimize'],
        ['--local-search', '--ls-interval', '1', '--no-phase-saving', '--binary-proof'],
    ]
    configs += [options + ['--ls-save-phases'] for options in configs]
    formulas = [(2, [[1, 2], [1, -2], [-1, 2]]),
                (2, [[1, 2], [1, -2], [-1, 2], [-1, -2]])]
    rng = random.Random(20261004)
    for _ in range(50):
        n = rng.randint(2, 9)
        clauses = [[v if rng.randrange(2) else -v
                    for v in rng.sample(range(1, n+1), rng.randint(1, min(n, 4)))]
                   for _ in range(rng.randint(n, 6*n))]
        formulas.append((n, clauses))
    count = 0
    with tempfile.TemporaryDirectory(prefix='bsat-transfer-validation-') as tmp:
        check_cover_defaults(solver, Path(tmp))
        # Exercise weighted search, including guaranteed UNSAT fallbacks
        # and a mix of polarities in three- and four-literal clauses.
        cube = [[-v if bits & (1 << (v-1)) else v for v in (1, 2, 3)]
                for bits in range(8)]
        weighted = [(3, cube), (3, cube[:-1])]
        for _ in range(48):
            n = rng.randint(4, 9)
            weighted.append((n, [[v if rng.randrange(2) else -v
                                  for v in rng.sample(range(1, n+1), rng.randint(3, 4))]
                                 for _ in range(rng.randint(n, 3*n))]))
        for n, clauses in weighted:
            for options in (['--weighted-walk', '1'],
                            ['--weighted-walk', '256', '--binary-proof']):
                error = run_case(solver, n, clauses, options, Path(tmp), checker, None)
                if error:
                    raise RuntimeError((options, n, clauses, error))
                count += 1
        pairs = [[-x, -y] for x in range(1, 4) for y in range(4, 7)]
        for exclusions in [pairs, pairs[:-1]]:
            cover = [[1, 2, 3], [4, 5, 6], [2, 3, 6]] + exclusions
            for flips in [1, 500]:
                for proof in [[], ['--binary-proof']]:
                    options = ['--cover-walk', str(flips), *proof]
                    error = run_case(solver, 6, cover, options, Path(tmp), checker, None)
                    if error:
                        raise RuntimeError((options, cover, error))
                    count += 1
        for n, clauses in formulas:
            for options in configs:
                error = run_case(solver, n, clauses, options, Path(tmp), checker, None)
                if error:
                    raise RuntimeError((options, n, clauses, error))
                count += 1
    print(f'PASS: {count} local-search model/proof checks; seed 20261004')


if __name__ == '__main__':
    main()
