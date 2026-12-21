"""Test the sequential entry from a working directory outside its checkout."""
import argparse
import hashlib
from pathlib import Path
import random
import subprocess
import tempfile

from validate import checker_verified, cnf_text, model_valid, truth, verify_proof

ROOT = Path(__file__).resolve().parents[3]


def check_case(root, work, n, clauses, checker, expected=None):
    sat = truth(n, clauses) if expected is None else expected
    source = work / "-case with spaces.cnf"
    output = work / "proof directory"
    output.mkdir(exist_ok=True)
    proof = output / "proof.out"
    proof.write_bytes(b"stale certificate")
    source.write_text(cnf_text(n, clauses))
    p = subprocess.run([root / "run.sh", source.name, output.name], cwd=work,
                       capture_output=True, text=True, timeout=20)
    lines = p.stdout.splitlines()
    assert p.returncode == (10 if sat else 20), (p.returncode, p.stdout, p.stderr)
    assert not p.stderr and lines[0] == ("s SATISFIABLE" if sat else "s UNSATISFIABLE"), p
    assert proof.read_bytes() != b"stale certificate"
    if sat:
        assert all(line.startswith("v ") for line in lines[1:]), lines
        model = [int(lit) for line in lines[1:] for lit in line.split()[1:]]
        assert model[-1:] == [0] and sorted(map(abs, model[:-1])) == list(range(1, n+1))
        assert model_valid(clauses, p.stdout)
    else:
        assert len(lines) == 1
        verify_proof(clauses, proof.read_bytes(), binary=True, allow_rat=True)
        if checker:
            checked = subprocess.run([checker, source, proof], capture_output=True, text=True, timeout=20)
            assert checker_verified(checked), checked
    return sat


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checker", type=Path)
    parser.add_argument("--cases", type=int, default=100)
    parser.add_argument("--seed", type=int, default=2129)
    args = parser.parse_args()
    if not __debug__:
        parser.error("run without Python optimization so validation assertions are enabled")
    checker = args.checker.resolve() if args.checker else None
    rng = random.Random(args.seed)
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        for command in ([ROOT / "build.sh", "extra"], [ROOT / "run.sh"], [ROOT / "run.sh", "missing", "."]):
            p = subprocess.run(command, cwd=work, capture_output=True, timeout=5)
            assert p.returncode == 2 and not p.stdout
        cases = [(40, [[1], [-40]], True), (0, [], True), (1, [[1], [-1]], False),
                 (2, [[1, 2], [1, -2], [-1, 2], [-1, -2]], False)]
        rows = [[1, 2, 3, 4], [5, 6, 7, 8]]
        links = [[-a, a+4] for a in rows[0]]
        negatives = [[-a, -b] for row in rows for a in row for b in row if a < b]
        board = rows + negatives + links
        # Exercise placement, an UNSAT fallback, and a rejected overlapping layout.
        cases.extend([(8, board, None),
                      (8, board + [[-a, -a-4] for a in rows[0]], None),
                      (8, [rows[0], [1, 6, 7, 8]] + negatives + links, None)])
        for _ in range(args.cases):
            n = rng.randint(3, 9)
            clauses = [[v if rng.getrandbits(1) else -v for v in rng.sample(range(1, n+1), rng.randint(2, 3))]
                       for _ in range(rng.randint(n, 6*n))]
            cases.append((n, clauses, None))
        sat = sum(check_case(ROOT, work, n, cs, checker, expected) for n, cs, expected in cases)
        print(f"PASS seed={args.seed} SAT={sat} UNSAT={len(cases)-sat} external={bool(checker)}")
        print("solver", hashlib.sha256((ROOT / "competition/c/bin/competition/bsat").read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
