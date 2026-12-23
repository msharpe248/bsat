"""Offline checks plus optional native-theory comparisons with Z3."""
from fractions import Fraction
import itertools
import random
import subprocess
import sys

from difference import Differences
from ground import Ground


def examples():
    for equal in (False, True):
        p = Ground()
        x, y, z = p.value(), p.value(), p.value()
        a, b = p.call("f", x, z), p.call("f", y, z)
        p.constrain(x, y, equal=equal)
        p.constrain(p.call("g", a), p.call("g", b), equal=False)
        yield p.script(), not equal
        p = Ground(2)
        a, b = p.array(), p.array()
        p.arrays_agree(a, b, equal=equal)
        i = p.value()
        p.constrain(p.select(a, i), p.select(b, i), equal=False)
        yield p.script(), not equal
        p = Ground(1)
        a, b = p.array(), p.array()
        p.arrays_agree(a, b, equal=False)
        x, y = p.value(), p.value()
        p.constrain(x, y, equal=equal)
        for i in (x, y):
            p.constrain(p.select(a, i), p.select(b, i))
        yield p.script(), equal
    for size in (2, 3):
        p = Ground(1)
        values = [p.value() for _ in range(size)]
        for x, y in itertools.combinations(values, 2):
            p.constrain(x, y, equal=False)
        yield p.script(), size == 2


def random_cases(z3):
    rng = random.Random(648)
    for _ in range(40):
        p = Ground(2)
        a, b = p.array(), p.array()
        values = [p.value() for _ in range(4)]
        t = z3.BitVecSort(2)
        arrays = [z3.Array(s, t, t) for s in ("a", "b")]
        words = [z3.BitVec(f"x{i}", 2) for i in range(4)]
        solver = z3.Solver()
        for _ in range(4):
            u, v = rng.sample(range(4), 2)
            a = p.store(a, values[u], values[v])
            arrays[0] = z3.Store(arrays[0], words[u], words[v])
            i = rng.randrange(4)
            eq = bool(rng.randrange(2))
            p.constrain(p.select(a, values[i]), values[v], equal=eq)
            solver.add((z3.Select(arrays[0], words[i]) == words[v]) == eq)
        eq = bool(rng.randrange(2))
        p.arrays_agree(a, b, equal=eq)
        solver.add((arrays[0] == arrays[1]) == eq)
        p.constrain(p.select(b, values[0]), values[1])
        solver.add(z3.Select(arrays[1], words[0]) == words[1])
        yield p.script(), status(solver, z3)
    for _ in range(40):
        p = Ground()
        values = [p.value() for _ in range(3)]
        t = z3.DeclareSort("Element")
        args = [z3.Const(f"x{i}", t) for i in range(3)]
        f = z3.Function("f", t, t, t)
        solver = z3.Solver()
        for _ in range(6):
            u, v = rng.choices(range(len(args)), k=2)
            values.append(p.call("f", values[u], values[v]))
            args.append(f(args[u], args[v]))
        for _ in range(6):
            u, v = rng.sample(range(len(args)), 2)
            eq = bool(rng.randrange(2))
            p.constrain(values[u], values[v], equal=eq)
            solver.add((args[u] == args[v]) == eq)
        yield p.script(), status(solver, z3)


def status(solver, z3):
    answer = solver.check()
    if answer == z3.unknown:
        raise ValueError("unknown from Z3")
    return answer == z3.sat


def arithmetic(z3):
    rng = random.Random(811)
    for integers in (False, True):
        p = Differences(integers=integers)
        p.bound(0, 1, 1, strict=True)
        p.bound(1, 0, 0, strict=True)
        yield p.script(), not integers
        for _ in range(64):
            p = Differences(integers=integers)
            if z3:
                solver = z3.Solver()
                variables = [(z3.Int if integers else z3.Real)(f"x{i}") for i in range(4)]
            for _ in range(6):
                i, j = rng.sample(range(4), 2)
                c = Fraction(rng.randint(-6, 6), rng.randint(1, 5))
                strict = bool(rng.randrange(2))
                p.bound(i, j, c, strict=strict)
                if z3:
                    diff = variables[i] - variables[j]
                    limit = z3.Q(c.numerator, c.denominator)
                    solver.add(diff < limit if strict else diff <= limit)
            model = p.model()
            if model is not None:
                ordered = [model[name] for name in p.variables]
                for x, y, c, strict in p.bounds:
                    d = ordered[x] - ordered[y]
                    if d > c or (strict and d == c) or (integers and d.denominator != 1):
                        raise AssertionError((model, p.bounds))
            if z3 and status(solver, z3) != (model is not None):
                raise AssertionError(p.bounds)
            yield p.script(), model is not None


def main():
    z3 = None
    if "--z3" in sys.argv:
        import z3
    cases = list(examples()) + list(arithmetic(z3))
    if z3:
        cases += list(random_cases(z3))
    for flags in ([], ["--incremental", "--simplify"]):
        stream = "(reset)\n".join(script for script, _ in cases)
        answers = subprocess.run([sys.argv[1], *flags], input=stream, capture_output=True,
                                 text=True, check=True, timeout=30).stdout.splitlines()
        if len(answers) != len(cases):
            raise AssertionError("missing replies")
        for (script, sat), answer in zip(cases, answers):
            if answer != ("sat" if sat else "unsat"):
                raise AssertionError((script, sat, answer))
    print(f"PASS: {len(cases)} theory reductions in both modes")


if __name__ == "__main__":
    main()
