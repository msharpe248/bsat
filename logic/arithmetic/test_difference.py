"""Exact rational closure independent of the native scaled shortest paths."""
import argparse
from fractions import Fraction
from itertools import product
from pathlib import Path
import random
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tests"))
from test_models import parse


def feasible(edges, real):
    # For equal constants a strict bound sorts before a closed one.
    dist = {(i, i): (Fraction(0), 0) for i in range(5)}
    for x, y, c, strict in edges:
        bound = (c, -int(strict)) if real else (c-int(strict), 0)
        dist[x,y] = min(bound, dist.get((x,y), bound))
    for k, x, y in product(range(5), repeat=3):
        if (x,k) not in dist or (k,y) not in dist:
            continue
        a, b = dist[x,k], dist[k,y]
        bound = a[0]+b[0], min(a[1], b[1])
        dist[x,y] = min(bound, dist.get((x,y), bound))
    return all(dist[i,i] == (0, 0) for i in range(5))


def numeral(v):
    n = str(abs(v.numerator))
    if v.denominator != 1:
        n = f"(/ {n} {v.denominator})"
    return f"(- {n})" if v < 0 else n


def decode(t):
    if isinstance(t, str):
        return Fraction(t)
    if t[0] == "-":
        return -decode(t[1])
    assert t[0] == "/" and len(t) == 3
    return decode(t[1])/decode(t[2])


def generate(real, models):
    rng = random.Random(20261225)
    lines = ["(set-logic QF_RDL)" if real else "(set-logic QF_IDL)"]
    if models:
        lines.insert(0, "(set-option :produce-models true)")
    for name in "abcd":
        lines.append(f"(declare-const {name} {'Real' if real else 'Int'})")
    checks = []
    for _ in range(512):
        lines.append("(push 1)")
        edges = []
        for _ in range(rng.randrange(2, 14)):
            i, j = rng.sample(range(5), 2)
            c = Fraction(rng.randrange(-6, 9), rng.randrange(1, 8) if real else 1)
            strict = rng.choice((True, False))
            edges.append((i, j, c, strict))
            a, b = "0abcd"[i], "0abcd"[j]
            rev = i == 0
            expr = b if rev else a if j == 0 else f"(- {a} {b})"
            op = (">" if rev else "<") + ("" if strict else "=")
            lines.append(f"(assert ({op} {expr} {numeral(-c if rev else c)}))")
        ok = feasible(edges, real)
        checks.append(("sat" if ok else "unsat", edges))
        lines.append("(check-sat)")
        if models and ok:
            lines.append("(get-value (a b c d))")
        lines.append("(pop 1)")
    return "\n".join(lines)+"\n", checks


def run(exe, text, error=False):
    p = subprocess.run([exe], input=text, text=True, capture_output=True, timeout=20)
    if error:
        assert p.returncode == 2 and "error" in p.stdout and "unsat" not in p.stdout, p
    else:
        assert not p.returncode and not p.stderr, p
    return p.stdout


def main(exe, references):
    for real in (False, True):
        script, checks = generate(real, True)
        replies = iter(parse(run(exe, script)))
        models = 0
        for expected, edges in checks:
            assert next(replies) == expected
            if expected == "sat":
                model = next(replies)
                assert [k for k, _ in model] == list("abcd")
                vals = [0] + [decode(v) for _, v in model]
                assert real or all(v.denominator == 1 for v in vals)
                for i, j, c, strict in edges:
                    diff = vals[i]-vals[j]
                    assert (diff < c if strict else diff <= c), (edges, vals)
                models += 1
        assert next(replies, None) is None
        print(f"PASS {'real' if real else 'integer'}: {len(checks)} answers, {models} exact model replays")
        if references:
            from references import run_z3, run_cvc5
            script, _ = generate(real, False)
            # Broader arithmetic logics allow both spellings of a unary bound.
            script = script.replace("QF_RDL", "QF_LRA").replace("QF_IDL", "QF_LIA")
            for solver in (run_z3, run_cvc5):
                assert solver(script).split() == [s for s, _ in checks]
                print(f"PASS {solver.__name__} {len(checks)} answers")

    real = "(set-logic QF_RDL)(declare-const x Real)"
    integer = "(set-logic QF_IDL)(declare-const x Int)"
    assert run(exe, real + "(assert (and (< 0.25 x) (< x (/ 1 3))))(check-sat)") == "sat\n"
    assert run(exe, real + "(assert (and (<= x 0.25) (< (/ 1 4) x)))(check-sat)") == "unsat\n"
    assert run(exe, integer + "(assert (and (= x (- 2)) (>= x (- 1))))(check-sat)") == "unsat\n"
    assert run(exe, real + "(push 1)(assert (< x 9223372036854775807))(check-sat)"
               "(pop 1)(check-sat)") == "unknown\nsat\n"
    assert run(exe, integer + "(push 2)(declare-const b Int)(assert (< b b))"
               "(check-sat)(pop 2)(declare-const b Int)(check-sat)") == "unsat\nsat\n"
    for cmd in ["(assert (< x 0.5))", "(assert (< (+ x x) 4))", "(assert (< y 2))",
                "(assert (or (< x 1) (> x 2)))", "(declare-const x Int)", "(pop 1)",
                "(assert (< x (/ 1 0)))", "(assert (= x 01))", "(get-value (x))"]:
        run(exe, integer+cmd+"(check-sat)", True)
    run(exe, real+"(assert (< x (/ 1 0)))", True)
    print("PASS scope, exact fractions, invalid input and overflow controls")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("exe")
    parser.add_argument("--references", action="store_true")
    args = parser.parse_args()
    main(args.exe, args.references)
