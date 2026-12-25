"""Exercise the independent Boolean translation checker on real exports."""
from itertools import product
from pathlib import Path

from check_boolean import Diagram, check, source


def evaluate(diagram, root, bits):
    while root > 1:
        var, low, high = diagram.nodes[root]
        _, position, index = var
        root = high if (bits[index] >> -position) & 1 else low
    return root


def declarations(names):
    return "(set-logic QF_BV)" + "".join(f"(declare-const {x} Bool)" for x in names)


def small_queries():
    yield (Path(__file__).resolve().parents[1] / "examples/boolean-check.smt2").read_text()
    yield "(set-logic QF_BV)(check-sat)"
    yield "(set-logic QF_UF)(assert false)(check-sat-assuming ())"
    yield """(set-logic QF_UF)
(declare-const a Bool)
(assert (not a))
(declare-fun b () Bool)
(assert (=> b a))
(check-sat-assuming (b (not a)))"""
    prefix = declarations("abc")
    for term in ("(not a)", "(= a a)", "(distinct b c)", "(xor a b c)",
                 "(=> a b c)", "(= a b c)", "(or a b c)", "(and a b c)",
                 "(ite a (not a) a)", "(ite a (and b c) (or b c))",
                 "(xor (and a b) (ite c (and a b) (or a b)))"):
        yield f"{prefix}(assert {term})(check-sat)"


def queries():
    yield from small_queries()
    prefix = declarations("abc")
    # All 256 three-input functions. Verify the independent interpreter
    # on every path, including paths shortened by reduction.
    for mask in range(256):
        tree = ["true" if mask >> i & 1 else "false" for i in range(8)]
        for var in "cba":
            tree = [f"(ite {var} {hi} {lo})" for lo, hi in zip(tree[::2], tree[1::2])]
        script = f"{prefix}(check-sat-assuming ({tree[0]}))"
        diagram = Diagram()
        root, _, _ = source(script, diagram)
        for i, bits in enumerate(product((0, 1), repeat=3)):
            assert evaluate(diagram, root, bits) == (mask >> i & 1)
        yield script

    names = [f"p{i}" for i in range(128)]
    prefix = declarations(names)
    parity = "(xor " + " ".join(names) + ")"
    reverse = "(xor " + " ".join(reversed(names)) + ")"
    yield f"{prefix}(assert {parity})(check-sat)"
    yield f"{prefix}(assert {parity})(check-sat-assuming ((not {reverse})))"
    choice = "false"
    for cond, value in zip(names[::2], names[1::2]):
        choice = f"(ite {cond} {value} {choice})"
    yield f"{prefix}(assert {choice})(check-sat)"


def check_interpreter(*solvers):
    """Pin the original source independently of DIMACS or the BSAT parser."""
    scripts, answers = [], []
    for script in queries():
        diagram = Diagram()
        root, names, _ = source(script, diagram)
        prefix, query = script.rsplit("(check-", 1)
        lines = [prefix]
        if len(names) <= 3:
            samples = product((0, 1), repeat=len(names))
        else:
            # Constants, alternating patterns and each individual input.
            n = len(names)
            samples = [[0]*n, [1]*n, [0, 1]*(n//2), [1, 0]*(n//2)]
            samples.extend([int(i == j) for i in range(n)] for j in range(n))
        for bits in samples:
            lines.append("(push 1)")
            for name, bit in zip(names, bits):
                lines.append(f"(assert {name})" if bit else f"(assert (not {name}))")
            lines.extend(["(check-" + query, "(pop 1)"])
            answers.append("sat" if evaluate(diagram, root, bits) else "unsat")
        scripts.append("\n".join(lines))
    text = "\n(reset)\n".join(scripts)
    for run in solvers:
        got = run(text).split()
        assert len(got) == len(answers), (run.__name__, len(got))
        for index, (actual, expected) in enumerate(zip(got, answers)):
            assert actual == expected, (run.__name__, index, actual, expected)
        print(f"PASS {run.__name__} checked {len(answers)} Boolean source assignments")


def reject(script, dimacs, reason, **kwargs):
    try:
        check(script, dimacs, **kwargs)
    except ValueError as error:
        assert reason in str(error), (reason, error)
        return
    raise AssertionError(f"checker accepted damage: {reason}")


def controls(script, dimacs):
    # In both encodings gate 4 computes a AND NOT b. Remove one direction,
    # make its clauses inconsistent, or keep it total but compute a AND b.
    reject(script, dimacs.replace("-4 -3 0", "-4 2 0"), "permits 2 outputs")
    reject(script, dimacs.replace("-4 -3 0", "-4 3 0"), "permits 0 outputs")
    wrong = dimacs.replace("-4 -3 0", "-4 3 0").replace("4 -2 3 0", "4 -2 -3 0")
    reject(script, wrong, "source=1, export=0 for a=1, b=0")
    reject(script, dimacs.replace("3 1 @3", "2 1 @3"), "overlapping")
    reject(script, dimacs.replace("3 1 @3", "3 1 @1"), "expected input")
    swapped = dimacs.replace("2 1 @2", "3 1 @2").replace("3 1 @3", "2 1 @3")
    reject(script, swapped, "mapping")
    prefix, root = dimacs.strip().rsplit("\n", 1)
    reject(script, prefix + "\n-" + root, "source=")
    reject(script, prefix + "\n2 0", "source=")
    reject(script, dimacs + "2 0\n", "clause count")
    reject(script, dimacs.replace("-4 2 0", "-4 2_0 0"), "invalid DIMACS integer")
    reject(script, dimacs.replace("-4 2 0", "-4 0 0"), "invalid clause")
    reject(script, dimacs.replace("-4 2 0", "3 2 0"), "missing definition")
    reject(script, dimacs.replace("1 0\n-4", "-1 0\n-4"), "true unit")
    reject(script + "(check-sat)", dimacs, "only scalar")
    reject(script.replace("a Bool", "a (_ BitVec 1)"), dimacs, "operand sort mismatch")
    reject(script, dimacs, "limit", limit=1)


def input_rows(lines):
    """Read the ranges and rows of an already checked export for DPLL replay."""
    ranges = []
    for line in lines:
        if not line.startswith("c bits "):
            break
        _, _, first, width, _ = line.split()
        ranges.append(range(int(first), int(first) + int(width)))
    rows = [list(map(int, line.split()[:-1])) for line in lines[len(ranges)+1:]]
    return ranges, rows


def flips(pairs, clauses):
    """Compare accepted single-literal mutations with exhaustive projection."""
    tested = changed = 0
    for script, text in pairs:
        lines = text.splitlines()
        ranges, rows = input_rows(lines)
        ids = [wire for group in ranges for wire in group]
        start = len(ranges) + 1
        pins = [[x * sign for x, sign in zip(ids, signs)]
                for signs in product((-1, 1), repeat=len(ids))]

        def table(rows):
            db = clauses(rows)
            return [db.possible(p) for p in pins]

        original = table(rows)
        for i, row in enumerate(rows):
            for j in range(len(row)):
                tested += 1
                row[j] *= -1
                different = table(rows) != original
                changed += different
                damaged = lines.copy()
                damaged[start+i] = " ".join(map(str, row)) + " 0"
                row[j] *= -1
                try:
                    check(script, "\n".join(damaged))
                except ValueError:
                    # A damaged gate can be ill-defined even when a later
                    # gate masks it. Only accepted exports must agree.
                    continue
                assert not different, (script, damaged, i, j)
    assert 0 < changed < tested
    return tested, changed


def verify(program, export_queries, clauses):
    scripts = list(queries())
    batch = "\n(reset)\n".join(scripts) + "\n"
    for flags in ([], ["--simplify"], ["--incremental"], ["--simplify", "--incremental"]):
        exports = export_queries([program, "--strict-order", *flags], batch, scripts)
        results = [check(script, text) for script, text in zip(scripts, exports)]
        assert all(inputs == 128 for inputs, _, _ in results[-3:])
        controls(scripts[0], exports[0])
        # Flip the final literal on the wide contradiction. The checker
        # must see the new tautology without enumerating 2**128 assignments.
        prefix, root = exports[-2].strip().rsplit("\n", 1)
        reject(scripts[-2], prefix + f"\n{-int(root.split()[0])} 0", "source=0, export=1")
        if "--incremental" not in flags:
            tested, changed = flips(zip(small_queries(), exports), clauses)
            print(f"PASS {tested} literal flips, rejected all {changed} changed relations", *flags)
        print(f"PASS {len(results)} Boolean translations through 128 inputs, "
              f"{sum(r[1] for r in results)} gates", *flags)
