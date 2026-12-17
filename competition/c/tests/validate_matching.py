#!/usr/bin/env python3
"""Check SAT near-misses and external DRAT certificates for matching."""
import argparse
import itertools
from pathlib import Path
import random
import subprocess
import tempfile

from validate import checker_verified, cnf_text, model_valid


def layered(guarded):
    # Five primary rows choose distinct intermediate positions. Each
    # chosen position then needs a distinct one of four final slots.
    n, width, slots = 5, 7, 4
    ids = itertools.count(1)
    first = [[next(ids) for _ in range(width)] for _ in range(n)]
    second = [[next(ids) for _ in range(slots)] for _ in range(width)]
    guards = [next(ids) for _ in range(width)]
    clauses = list(first)
    for a in range(width):
        clauses.append(([-guards[a]] if guarded else []) + second[a])
        for i in range(n):
            if guarded:
                clauses.append([-first[i][a], guards[a]])
            for j in range(i):
                clauses.append([-first[i][a], -first[j][a]])
    for a, b in itertools.combinations(range(width), 2):
        edge = next(ids)
        if not guarded:
            for i, j in itertools.permutations(range(n), 2):
                clauses.append([-first[i][a], -first[j][b], edge])
        for h in range(slots):
            prefix = [-guards[a], -guards[b]] if guarded else [-edge]
            clauses.append(prefix + [-second[a][h], -second[b][h]])
    return next(ids)-1, clauses


def permute(n, clauses, rng):
    names = list(range(1, n+1))
    rng.shuffle(names)
    names = [v * rng.choice([-1, 1]) for v in names]
    result = [[names[abs(x)-1] * (1 if x > 0 else -1) for x in c] for c in clauses]
    rng.shuffle(result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--solver', type=Path, required=True)
    parser.add_argument('--checker', type=Path, required=True)
    args = parser.parse_args()
    rng = random.Random(20261217)
    count = 0
    with tempfile.TemporaryDirectory() as tmp:
        inp, proof = Path(tmp)/'test.cnf', Path(tmp)/'proof'
        for guarded in (False, True):
            n, clauses = layered(guarded)
            # The last exclusion is necessary: removing it lets two chosen
            # positions share one slot. Check both sides after relabeling.
            for trial in range(6 if guarded else 1):
                for sat in (False, True):
                    formula = clauses[:-1] if sat else clauses
                    if trial:
                        formula = permute(n, formula, rng)
                    inp.write_text(cnf_text(n, formula))
                    for binary in (False, True):
                        cmd = [str(args.solver.resolve()), '--stats', '--proof', str(proof)]
                        if binary:
                            cmd.append('--binary-proof')
                        r = subprocess.run([*cmd, str(inp)], capture_output=True, text=True, timeout=20)
                        assert r.returncode == (10 if sat else 20), (cmd, r.stdout, r.stderr)
                        if sat:
                            assert model_valid(formula, r.stdout)
                        else:
                            assert 'c Conflicts         : 0\n' in r.stdout, r.stdout
                            checked = subprocess.run([str(args.checker.resolve()), str(inp), str(proof)],
                                                     capture_output=True, text=True, timeout=20)
                            assert checker_verified(checked), checked.stdout + checked.stderr
                        count += 1
    print(f'PASS: {count} matching model and DRAT checks')


if __name__ == '__main__':
    main()
