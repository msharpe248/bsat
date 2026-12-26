"""Compare source truth tables with the projection of ordinary DIMACS exports.

The input pins are applied only to the exported clauses, never to the
formula that BSAT translates. The separate session pass runs real queries
and checks prefix reuse.
"""
import argparse
from collections import Counter, defaultdict
from itertools import product
import os
from pathlib import Path
import subprocess

import abstract_projection
from test_arithmetic_check import verify as verify_arithmetic
from test_boolean import verify as verify_boolean
from test_order_check import verify as verify_order
from test_overflow_check import verify as verify_overflow
from test_rotate_check import verify as verify_rotate
from test_product_division import verify as verify_products
from test_session_check import verify as verify_session_exports
from test_shift_check import verify as verify_shift, verify_nested
from test_word_check import verify as verify_words
import memory_projection
import sparse_projection
import theory_projection
import word_projection
from backend_trace import (Interrupted, boolean_cases, cancellation_cases, stress_cases,
                           submissions, transitions)
from projection_cases import Case, literal, session_cases, wide


class Clauses:
    """Small independent DPLL solver. No assumptions about gate order or uniqueness."""

    def __init__(self, rows):
        self.occurrences = defaultdict(list)
        self.rows = []
        self.units = []
        for row in rows:
            # Simplified exports can contain tautologies and repeated literals.
            clause = set(row)
            if any(-lit in clause for lit in clause):
                continue
            if len(clause) == 1:
                self.units.extend(clause)
            self.rows.append(clause)
            for lit in clause:
                self.occurrences[lit].append(clause)

    def possible(self, pins):
        def search(fixed, pending):
            while pending:
                lit = pending.pop()
                if -lit in fixed:
                    return False
                if lit in fixed:
                    continue
                fixed.add(lit)
                for clause in self.occurrences.get(-lit, ()):
                    if not fixed.isdisjoint(clause):
                        continue
                    free = [x for x in clause if -x not in fixed]
                    if not free:
                        return False
                    if len(free) == 1:
                        pending.append(free[0])
            for clause in self.rows:
                if fixed.isdisjoint(clause):
                    choice = next((x for x in clause if -x not in fixed), None)
                    if choice is None:
                        return False
                    return search(fixed.copy(), [choice]) or search(fixed, [-choice])
            return True

        return search(set(), self.units + pins)


def parse(case, dimacs, *, theory=False, names=None, aux_widths=(1, 2)):
    """Validate the complete map, including ranges absent from live gates."""
    lines = iter(dimacs.splitlines())
    ranges = {}
    line = ""
    for line in lines:
        if not line.startswith("c bits "):
            break
        _, _, first, width, name = line.split()
        assert name not in ranges, (case.label, line)
        ranges[name] = range(int(first), int(first) + int(width))
    kind, format_name, variables, size = line.split()
    assert (kind, format_name) == ("p", "cnf")
    variables = int(variables)
    if names is None:
        names = [f"@{i}" for i in range(2, 2 + len(case.inputs))]
    assert len(names) == len(set(names)) == len(case.inputs), case.label
    expected = {name: w or 1 for name, w in zip(names, case.inputs.values())}
    assert expected.keys() <= ranges.keys(), (case.label, ranges, expected)
    if theory:
        # Calls, reads, defaults and witnesses allocated after the scalar
        # declarations are existential variables. Validate but never pin them.
        last = max((int(name[1:]) for name in expected), default=1)
        for name in ranges.keys() - expected.keys():
            assert name.startswith("@") and name[1:].isdigit() and int(name[1:]) > last, name
            assert len(ranges[name]) in aux_widths, (case.label, name, ranges[name])
    else:
        assert len(ranges) == len(expected), (case.label, ranges, expected)
    seen = {1}  # Reserved for the constant true.
    for ids in ranges.values():
        assert ids.start >= 2 and ids.stop <= variables + 1, (case.label, ids)
        assert seen.isdisjoint(ids), (case.label, "overlapping input IDs", ranges)
        seen.update(ids)
    bits = []
    for name, width in expected.items():
        ids = ranges[name]
        assert len(ids) == width, (case.label, ids)
        bits.append(ids)
    rows = []
    for line in lines:
        *row, end = map(int, line.split())
        assert end == 0 and len(row) <= 3 and all(0 < abs(x) <= variables for x in row), line
        rows.append(row)
    assert len(rows) == int(size), case.label
    return bits, rows, variables


def search_remaining(rows, forced, pending):
    """Share search only when the remaining clauses and all their pins match."""
    # A removed clause has a true literal in each pending assignment.
    # When extending a solution, keep that assignment's forced values,
    # including variables which no longer occur in the remaining clauses.
    remaining = []
    for row in rows:
        covered = 0
        for lit in row:
            covered |= forced[lit]
        if pending & ~covered:
            remaining.append(row)
    variables = sorted({abs(lit) for row in remaining for lit in row})
    cnf = Clauses(remaining)
    sat = 0
    while pending:
        first = pending & -pending
        group = pending
        pins = []
        for v in variables:
            if first & forced[v]:
                group &= forced[v]
                pins.append(v)
            elif first & forced[-v]:
                group &= forced[-v]
                pins.append(-v)
            else:
                group &= ~(forced[v] | forced[-v])
        assert group & first
        if cnf.possible(pins):
            sat |= group
        pending &= ~group
    return sat


def propagate(rows, pins, *, passes=1, search=False):
    """One bit per input assignment. Derive only consequences of unit clauses.

    Masks for positive and negative literals occupy opposite ends of one list.
    A partial assignment satisfying every clause is a witness. A contradiction
    rules out that input. Any other result still needs an independent search.
    """
    size = max((abs(lit) for block in (rows, pins) for row in block for lit in row), default=0)
    forced = [0] * (2*size + 1)
    all_inputs = (1 << len(pins)) - 1
    for i, assignment in enumerate(pins):
        for lit in assignment:
            forced[lit] |= 1 << i
    # A forward pass usually resolves the entire circuit. A literal is
    # required on the lanes where all its neighbours are false.
    # Array constraints can feed a value back into an earlier gate.
    # Alternate directions for these queries, retaining the search
    # fallback for any lane whose status is still undetermined.
    for sweep in range(passes):
        previous = forced.copy() if passes > 1 else None
        for row in (reversed(rows) if sweep % 2 else rows):
            if len(row) == 3:
                a, b, c = row
                forced[a] |= forced[-b] & forced[-c]
                forced[b] |= forced[-a] & forced[-c]
                forced[c] |= forced[-a] & forced[-b]
            elif len(row) == 2:
                a, b = row
                forced[a] |= forced[-b]
                forced[b] |= forced[-a]
            elif len(row) == 1:
                forced[row[0]] = all_inputs
            else:
                return 0, all_inputs  # Empty clause.
        if forced == previous:
            break
    conflict = 0
    for v in range(1, size + 1):
        conflict |= forced[v] & forced[-v]
    satisfied = all_inputs
    for row in rows:
        covered = 0
        for lit in row:
            covered |= forced[lit]
        satisfied &= covered
    pending = all_inputs & ~(conflict | satisfied)
    if search and pending:
        solved = search_remaining(rows, forced, pending)
        satisfied |= solved
        conflict |= pending & ~solved
    return satisfied & ~conflict, conflict


def verify(case, bits, rows):
    assignments = list(case.encodings() if isinstance(case, abstract_projection.Step) else case.rows())
    pins = [[var if (value >> bit) & 1 else -var
             for value, ids in zip(args, bits) for bit, var in enumerate(ids)]
            for args, _ in assignments]
    if isinstance(case, abstract_projection.Step) and case.session.arrays:
        sat, unsat = propagate(rows, pins, passes=8, search=True)
    elif len(rows) > 1000 or (pins and len(pins[0]) >= 64):
        sat, unsat = propagate(rows, pins)
    else:
        sat, unsat = 0, 0
    cnf = None
    for i, (args, expected) in enumerate(assignments):
        if (sat | unsat) & (1 << i):
            actual = bool(sat & (1 << i))
        else:
            if cnf is None:
                cnf = Clauses(rows)
            actual = cnf.possible(pins[i])
        if actual != expected:
            raise AssertionError((case.label, case.formula, dict(zip(case.inputs, args)),
                                  "source", expected, "clauses", actual))
    return len(assignments)


def words(w):
    """Probe every output bit separately, including signed corner cases."""
    mod = 1 << w
    mask, half = mod - 1, mod // 2

    def signed(x):
        return x - mod if x >= half else x

    def overflow(x):
        return not -half <= x < half

    def quotient(x, y):
        a, b = signed(x), signed(y)
        if not b:
            return 1 if a < 0 else -1
        q = abs(a) // abs(b)
        return -q if (a < 0) != (b < 0) else q

    def probes(expr, inputs, n, fn):
        for bit in range(n):
            test = f"(= ((_ extract {bit} {bit}) {expr}) #b1)"
            yield Case(f"{w}:{expr}[{bit}]", inputs, test,
                       lambda *args, i=bit: (fn(*args) >> i) & 1)

    one, pair = {"x": w}, {"x": w, "y": w}
    binary = {
        "bvadd": lambda x, y: x + y, "bvsub": lambda x, y: x - y, "bvmul": lambda x, y: x * y,
        "bvudiv": lambda x, y: x // y if y else mask,
        "bvurem": lambda x, y: x % y if y else x,
        "bvsdiv": quotient, "bvsrem": lambda x, y: signed(x) - quotient(x, y) * signed(y),
        "bvsmod": lambda x, y: signed(x) % signed(y) if y else x,
        "bvshl": lambda x, y: x << y, "bvlshr": lambda x, y: x >> y,
        "bvashr": lambda x, y: signed(x) >> y,
        "bvand": lambda x, y: x & y, "bvor": lambda x, y: x | y, "bvxor": lambda x, y: x ^ y,
        "bvnand": lambda x, y: ~(x & y), "bvnor": lambda x, y: ~(x | y),
        "bvxnor": lambda x, y: ~(x ^ y),
    }
    for op, fn in binary.items():
        yield from probes(f"({op} x y)", pair, w, fn)
    yield from probes("(bvcomp x y)", pair, 1, lambda x, y: x == y)
    yield from probes("(concat x y)", pair, 2*w, lambda x, y: (x << w) | y)
    for expr, width, fn in [
            ("(bvneg x)", w, lambda x: -x), ("(bvnot x)", w, lambda x: ~x),
            ("((_ repeat 2) x)", 2*w, lambda x: x*mod + x),
            ("((_ sign_extend 2) x)", w+2, signed), ("((_ zero_extend 2) x)", w+2, lambda x: x),
            (f"((_ rotate_left {w+1}) x)", w, lambda x: (x << 1) | (x >> (w-1))),
            (f"((_ rotate_right {w+1}) x)", w, lambda x: (x >> 1) | ((x & 1) << (w-1)))]:
        yield from probes(expr, one, width, fn)
    yield Case(f"{w}:bvnego", one, "(bvnego x)", lambda x: x == half)
    predicates = {
        "bvult": lambda x, y: x < y, "bvule": lambda x, y: x <= y,
        "bvugt": lambda x, y: x > y, "bvuge": lambda x, y: x >= y,
        "bvslt": lambda x, y: signed(x) < signed(y), "bvsle": lambda x, y: signed(x) <= signed(y),
        "bvsgt": lambda x, y: signed(x) > signed(y), "bvsge": lambda x, y: signed(x) >= signed(y),
        "bvuaddo": lambda x, y: x + y >= mod, "bvusubo": lambda x, y: x < y,
        "bvumulo": lambda x, y: x*y >= mod, "bvsdivo": lambda x, y: x == half and y == mask,
        "bvsaddo": lambda x, y: overflow(signed(x) + signed(y)),
        "bvssubo": lambda x, y: overflow(signed(x) - signed(y)),
        "bvsmulo": lambda x, y: overflow(signed(x) * signed(y)),
    }
    for op, fn in predicates.items():
        yield Case(f"{w}:{op}", pair, f"({op} x y)", fn)


def mixed():
    flags = {"a": 0, "b": 0, "c": 0}
    yield Case("shared", flags, "(xor (and a b) (ite c (and a b) (or a b)))",
               lambda a, b, c: not c and a != b)
    yield Case("implication", flags, "(=> a b (not c))", lambda a, b, c: not (a and b and c))
    yield Case("chained equality", flags, "(= a b c)", lambda a, b, c: a == b == c)
    yield Case("priority", flags, "(= (ite a #x2 (ite b #x1 (ite c #x2 #x0))) #x2)",
               lambda a, b, c: a or (not b and c))
    yield Case("folded last input", {"a": 0, "x": 3}, "(and a (= x x))", lambda a, x: a)
    yield Case("disjoint", {"x": 3, "y": 3}, "(= (bvand x y) #b000)", lambda x, y: not (x & y))
    yield Case("zero prefix", {"x": 4, "y": 3},
               "(and (= ((_ extract 3 2) x) #b00) (= (bvmul x ((_ zero_extend 1) y)) #x2))",
               lambda x, y: x < 4 and (x*y) % 16 == 2)
    yield Case("partial product", {"x": 3, "y": 3},
               "(distinct (bvurem (bvmul x y) y) #b000)",
               lambda x, y: y != 0 and (x*y % 8) % y != 0)
    # This top-bit comparison selects the word-reduction path. Required
    # equalities redirect later reads, but inputs retain distinct IDs.
    inputs = {"x": 2, "y": 2, "p": 0}
    top = "(let ((v (ite p x y))) (= (bvsub v (bvlshr (bvshl v #b01) #b01)) #b00))"
    alias = Case("alias", inputs, f"(and (= x y) {top})", lambda x, y, p: x == y and x < 2)
    example = (Path(__file__).resolve().parents[1] / "examples/projection.smt2").read_text()
    assert example.split() == (alias.script() + "(check-sat)").split()
    yield alias
    yield Case("conditional alias", inputs, f"(and (or p (= x y)) {top})",
               lambda x, y, p: (p or x == y) and (x if p else y) < 2)
    yield Case("repeated alias", dict(inputs, z=2), f"(and (= x y) (= z y) {top})",
               lambda x, y, p, z: x == y == z and x < 2)
    yield Case("alias and masks", dict(inputs, z=2),
               f"(and (= x y) (= (bvand y z) #b00) {top})",
               lambda x, y, p, z: x == y and x < 2 and not (y & z))


def check_oracle():
    # No units initially determine these answers. Exercise branching,
    # conflicts on both branches, tautologies and the empty clause.
    assert Clauses([[2, 3], [2, -3], [-2, -3]]).possible([])
    assert Clauses([[2, 3], [-2, 3], [-2, -3]]).possible([])
    assert not Clauses([[2, 3], [2, -3], [-2, 3], [-2, -3]]).possible([])
    assert Clauses([[2, -2], [3, 3]]).possible([-2])
    assert not Clauses([[]]).possible([])

    # The exported relation is a AND NOT b. Damage an input mapping, add
    # an impossible constraint or remove one. Check both error directions.
    case = Case("control", {"a": 0, "b": 0}, "(and a (not b))", lambda a, b: a and not b)
    good = "c bits 2 1 @2\nc bits 3 1 @3\np cnf 3 3\n1 0\n2 0\n-3 0\n"
    bits, rows, _ = parse(case, good)
    for damaged in [good.replace("3 1 @3", "2 1 @3"), good.replace("3 1 @3", "4 1 @3"),
                    good.replace("@3", "@2"), good.replace("cnf 3 3", "cnf 3 4")]:
        try:
            parse(case, damaged)
        except AssertionError:
            continue
        raise AssertionError("accepted malformed DIMACS")
    # Theory auxiliaries can be absent from the source map. They cannot
    # alias a scalar range or resurrect the unused declaration.
    extra = good.replace("p cnf 3", "c bits 4 1 @4\np cnf 4")
    assert parse(case, extra, theory=True)[0] == bits
    for damaged in [extra.replace("4 1 @4", "3 1 @4"), extra.replace("@4", "@1")]:
        try:
            parse(case, damaged, theory=True)
        except AssertionError:
            continue
        raise AssertionError("accepted invalid theory auxiliary")

    # Run the corruptions through both the small solver and the packed
    # propagation path. Padding with true units preserves the relation.
    for padding in ([], [[1]] * 1001):
        assert verify(case, bits, rows + padding) == 4
        for mapping, changed in [(bits[::-1], rows), (bits, rows + [[-2]]), (bits, rows[:-1])]:
            try:
                verify(case, mapping, changed + padding)
            except AssertionError:
                continue
            raise AssertionError("missed a changed input relation")

    # The first clause is inspected too early to resolve it in one pass.
    # With a false, both b values still need search. With a true, b must
    # be false. Reordering the clauses resolves all four assignments.
    pins = [[a, b] for a in (-2, 2) for b in (-3, 3)]
    late = [[2, 4, 5], [-2, -3], [-4], [-5]]
    assert propagate(late, pins) == (0b0100, 0b1000)
    assert propagate(late[::-1], pins) == (0b0100, 0b1011)
    assert propagate(late, pins, passes=8) == (0b0100, 0b1011)
    assert propagate([[]], pins) == (0, 0b1111)
    # If a is true, all assignments to 4 and 5 are forbidden. The last
    # two clauses force 6 to follow b, but 6 is irrelevant to the search.
    branch = [[-2, x, y] for x in (4, -4) for y in (5, -5)] + [[3, -6], [-3, 6]]
    assert propagate(branch, pins) == (0b0011, 0)
    assert propagate(branch, pins, search=True) == (0b0011, 0b1100)
    assert propagate(late, pins, search=True) == (0b0100, 0b1011)
    assert verify(case, bits, late + [[1]] * 1001) == 4


def cross_check(cases):
    """Optional second source oracle, separate from both the CNF and Python evaluator."""
    scripts, expected = [], []
    for case in cases:
        scripts.append(case.script())
        for args, answer in case.rows():
            equalities = []
            for (name, w), value in zip(case.inputs.items(), args):
                text = f"(_ bv{value} {w})" if w else str(value).lower()
                equalities.append(f"(= {name} {text})")
            scripts.append("(check-sat-assuming (" + " ".join(equalities) + "))")
            expected.append((case.label, args, "sat" if answer else "unsat"))
        scripts.append("(reset)")
    result = subprocess.run(["z3", "-in"], input="\n".join(scripts) + "\n", capture_output=True,
                            text=True, timeout=120)
    answers = result.stdout.splitlines()
    for (label, args, want), got in zip(expected, answers):
        assert got == want, (label, args, want, got)
    assert not result.returncode and not result.stderr and len(answers) == len(expected), result.stderr[:500]
    print(f"PASS Z3 checked {len(expected)} source assignments")


MODES = [[], ["--simplify"], ["--simplify", "--incremental"]]


def export_queries(cmd, script, cases):
    result = subprocess.run(cmd, input=script, text=True,
                            capture_output=True, timeout=60)
    assert not result.returncode and not result.stderr, result.stderr[:500]
    *exports, tail = result.stdout.split("unknown\n")
    assert not tail and len(exports) == len(cases), (len(exports), tail[:100])
    return exports


def projections(program, flags, script, cases):
    exports = export_queries([program, "--strict-order", *flags], script, cases)
    count = 0
    for case, text in zip(cases, exports):
        bits, rows, _ = parse(case, text)
        count += verify(case, bits, rows)
    return count


def check(program, cases, batch=512):
    for flags in MODES:
        count = 0
        for start in range(0, len(cases), batch):
            group = cases[start:start+batch]
            script = "".join(c.script() + "(check-sat)\n(reset)\n" for c in group)
            count += projections(program, flags, script, group)
        print(f"PASS {len(cases)} DIMACS projections, {count} input assignments", *flags)


def sessions(program, z3):
    script = (Path(__file__).resolve().parents[1] / "examples/wide-assumptions.smt2").read_text()
    steps = list(session_cases(script))
    # First check the reachability and full relation of each unpinned export.
    # Then execute the original script and a copy for every concrete triple
    # against a live solver. These pins persist across both pushes and pops.
    scripts = [script]
    expected = [(s.label, None, any(value for _, value in s.rows())) for s in steps]
    start = script.index("(assert ")
    for x, y, p in product(range(4), range(4), (False, True)):
        pins = (f"(assert (= x {literal(x, 2)}))\n(assert (= y {literal(y, 2)}))\n"
                f"(assert (= p {str(p).lower()}))\n")
        scripts.append(script[:start] + pins + script[start:])
        for step in steps:
            args = (x, y, p)[:len(step.inputs)]
            expected.append((step.label, (x, y, p), step.evaluate(*args)))
    live = "(reset)\n".join(scripts)

    def responses(cmd, trace):
        result = subprocess.run(cmd, input=live, capture_output=True, text=True, timeout=120,
                                env=dict(os.environ, BSAT_TEST_TRACE_REUSE="1") if trace else None)
        assert not result.returncode, (cmd, result.stderr[-500:], result.stdout[-500:])
        answers = result.stdout.splitlines()
        for (label, args, value), got in zip(expected, answers):
            want = "sat" if value else "unsat"
            assert got == want, (cmd, label, args, want, got)
        assert len(answers) == len(expected), (cmd, len(answers), len(expected))
        if not trace:
            assert not result.stderr, result.stderr[:500]
            return
        log = result.stderr.splitlines()
        assert set(log) <= {"fresh", "reused"} and len(log) == len(expected), result.stderr[:500]
        for i in range(0, len(log), len(steps)):
            run = log[i:i+len(steps)]
            assert run[0] == "fresh", (cmd, i, run)
            if "--incremental" in cmd:
                # Same assumptions twice must reuse. Also exercise a
                # changed definition that forces a fresh clause database.
                assert run[2] == "reused" and "fresh" in run[3:], (cmd, i, run)
            else:
                assert "reused" not in run, (cmd, i, run)
        return log.count("reused")

    for flags in [*MODES, ["--incremental"]]:
        count = projections(program, flags, script, steps)
        reused = responses([program, "--strict-order", *flags], True)
        print(f"PASS {len(steps)} session projections, {count} assignments, "
              f"{len(expected)} live answers, {reused} reused", *flags)
    if z3:
        responses(["z3", "-in"], False)
        print(f"PASS Z3 checked {len(expected)} session answers")


def corruptions(cases, exports, trace):
    # Check the actual relations, without relying on exact clause equality.
    # Leak the preceding assumption, omit the new AND gates, or keep an
    # incompatible OR gate when its output becomes a source input.
    for i, damaged in [(1, trace[1].rows + [trace[0].root]),
                       (2, trace[1].rows),
                       (7, trace[6].rows)]:
        case = cases[i]
        bits, _, _ = parse(case, exports[i])
        try:
            verify(case, bits, damaged + [trace[i].root])
        except AssertionError:
            continue
        raise AssertionError((case.label, "corrupt retained clauses passed"))


def retained(program, z3, stress):
    examples = Path(__file__).resolve().parents[1] / "examples"
    small = (examples / "retained.smt2").read_text()
    wide_script = (examples / "wide-assumptions.smt2").read_text()
    pairs, pair_cases = transitions()
    cases = boolean_cases(small) + list(session_cases(wide_script)) + pair_cases
    script = "(reset)\n".join([small, wide_script, pairs])
    resets = [10, 11, 12, len(cases) - len(pair_cases)]
    if stress:
        extra, extra_cases = stress_cases()
        resets.append(len(cases))
        cases.extend(extra_cases)
        script += "(reset)\n" + extra
    expected = ["sat" if any(v for _, v in case.rows()) else "unsat" for case in cases]
    if z3:
        result = subprocess.run(["z3", "-in"], input=script, text=True, capture_output=True, timeout=60)
        assert not result.returncode and not result.stderr, (result.stderr[-500:], result.stdout[-500:])
        assert result.stdout.splitlines() == expected, result.stdout[-500:]
        print(f"PASS Z3 checked {len(expected)} backend trace answers")

    # A nonzero wire budget disables the source-level arithmetic witness
    # shortcut. Check both the normal path and the division's SAT encoding.
    for flags in [[], ["--simplify"], ["--simplify", "--max-wires", "10000000"]]:
        cmd = [program, "--strict-order", "--incremental", *flags]
        exports = export_queries(cmd, script, cases)
        result = subprocess.run(cmd, input=script, text=True, capture_output=True, timeout=60,
                                env=dict(os.environ, BSAT_TEST_TRACE_BACKEND="1"))
        assert not result.returncode, (cmd, result.stderr[-500:])
        assert result.stdout.splitlines() == expected, (cmd, result.stdout)
        trace = list(submissions(result.stderr))
        assert len(trace) == len(cases), (cmd, len(trace))
        actions, checked = [], 0
        for case, text, query in zip(cases, exports, trace):
            bits, rows, variables = parse(case, text)
            verify(case, bits, rows)
            if query is None:
                assert flags == ["--simplify"] and "bvudiv" in case.formula, case.label
                actions.append("shortcut")
                continue
            # Use the fresh input map but none of the fresh clauses to
            # solve the retained formula, including every leftover gate.
            checked += verify(case, bits, query.rows + [query.root])
            actions.append(query.compare(case, rows, variables))

        for i in resets:
            assert actions[i] == "new", (cases[i].label, "reuse after reset")
        if "--simplify" in flags:
            assert actions[:8] == ["new", "same", "extend", "shorter", "same",
                                   "new", "same", "new"], actions
            corruptions(cases, exports, trace)
        print(f"PASS {len(trace)} queries, {checked} retained input assignments", dict(Counter(actions)), *flags)


def cancellation(program, z3, stress):
    # An interrupted prefix must be counted correctly and discarded before
    # any retry. A missing response must not be mistaken for a clean stop.
    start = "new\nadd 1\nsolve 1\nfresh\nadd -2 1\ncancel 1\ndrop\nunknown\n"
    assert list(submissions(start))[1] == Interrupted([[-2, 1]], [])
    for damaged in (start.replace("cancel 1", "cancel 0"), start.replace("drop\n", ""),
                    start.replace("unknown", "fresh")):
        try:
            list(submissions(damaged))
        except AssertionError:
            continue
        raise AssertionError("accepted an invalid cancellation trace")

    example = (Path(__file__).resolve().parents[1] / "examples/cancel.smt2").read_text()
    for zero in (False, True):
        term = "even (= x #b00)" if zero else "even"
        query = f"(check-sat-assuming ({term}))"
        script = example.replace("(check-sat-assuming (even))", query)
        assert script.count(query) == 3
        cases = cancellation_cases(script, zero)
        answers = ["sat" if any(v for _, v in case.rows()) else "unsat" for case in cases]
        if z3:
            result = subprocess.run(["z3", "-in"], input=script, text=True, capture_output=True, timeout=60)
            assert not result.returncode and not result.stderr, (result.stderr[-500:], result.stdout[-500:])
            assert result.stdout.splitlines() == answers, result.stdout

        # Inspect the interrupted session before issuing the retry. The
        # only satisfying even-quotient pair is x = 1, y = 2.
        interrupted = "(set-option :produce-models true)\n" + script
        interrupted = interrupted.replace(query, query + "\n(get-info :status)\n(get-info :reason-unknown)", 1)
        expected = ["sat", "unknown", "(:status unknown)", "(:reason-unknown {})", *answers[2:]]
        if not zero:
            interrupted = interrupted.replace(query + "\n(check-sat)", query + "\n(get-value (x y))\n(check-sat)")
            expected.insert(5, "((x #b01) (y #b10))")

        for flags in ([], ["--simplify"]):
            cmd = [program, "--strict-order", "--incremental", *flags]
            fresh = [parse(case, text) for case, text in zip(cases, export_queries(cmd, script, cases))]
            assert fresh[1] == fresh[2] == fresh[4]
            for case, (bits, rows, _) in zip(cases, fresh):
                verify(case, bits, rows)

            def replay(threshold=None, reason=None):
                env = dict(os.environ, BSAT_TEST_TRACE_BACKEND="1")
                env.pop("BSAT_TEST_CANCEL_AFTER", None)
                if threshold is not None:
                    env["BSAT_TEST_CANCEL_AFTER"] = str(threshold)
                result = subprocess.run(cmd, input=script if threshold is None else interrupted,
                                        text=True, capture_output=True, timeout=60, env=env)
                assert not result.returncode, (cmd, threshold, result.stderr[-500:], result.stdout[-500:])
                want = answers if threshold is None else [line.format(reason) for line in expected]
                assert result.stdout.splitlines() == want, (cmd, threshold, result.stdout, want)
                trace = list(submissions(result.stderr))
                assert len(trace) == len(cases)
                return trace

            control = replay()
            assert control[1].previous == len(control[0].rows) > 0
            # Exclude the final variable-introduction tautology. Cancellation
            # is polled once per 1,024 definitions, including the old prefix.
            suffix = control[1].rows[control[1].previous:]
            size = len(suffix) - 1
            assert size > 4096 and suffix[-1] == [fresh[1][2], -fresh[1][2]]
            targets = [0, 1, size//2, size-1024, len(suffix)]
            if stress:
                # The initial query also ends with one introduction.
                # Exercise every poll between the first and last new gate.
                prefix = control[1].previous - 1
                first = 1024 - prefix % 1024
                targets = [0, *range(first, size, 1024), len(suffix)]
            cuts, checked = [], 0
            for threshold in targets:
                at_search = threshold == len(suffix)
                trace = replay(threshold, "search-stopped" if at_search else "translation-limit")
                assert trace[0] == control[0] and isinstance(trace[1], Interrupted)
                added = trace[1].added
                if at_search:
                    assert added == suffix and trace[1].root == control[1].root
                    retry = "same"
                else:
                    assert not trace[1].root and threshold <= len(added) < min(threshold + 1024, size)
                    assert added == suffix[:len(added)]
                    retry = "new" if threshold else "extend"
                cuts.append(len(added))
                actions = []
                for i in (2, 3, 4, 5):
                    bits, rows, variables = fresh[i]
                    live = trace[i]
                    checked += verify(cases[i], bits, live.rows + [live.root])
                    actions.append(live.compare(cases[i], rows, variables))
                assert actions == [retry, "shorter", "same", "new"], actions
            assert cuts[0] == 0 and len(set(cuts)) == len(targets)
            if stress:
                assert cuts == targets, (cuts, targets)
            print(f"PASS {answers[2]} retry, {checked} input assignments, cancelled after {cuts} clauses", *flags)


def parse_ground(problem, case, text):
    if isinstance(problem, abstract_projection.Session):
        widths = (1, 2) if isinstance(problem, sparse_projection.Sparse) else (1, 32)
        return parse(case, text, names=problem.names, theory=bool(problem.arrays), aux_widths=widths)
    return parse(case, text, theory=True)


def ground_controls(program, problems, kind):
    # Mutate the source of each export but keep the original truth table.
    # Both versions still have a SAT witness. Some fixed inputs must change.
    mutations = {
        "sparse": [
            ("permutation", 0, "(assert (distinct (addr x) (addr y) (addr (decode #b0)) (addr (decode #b1))))", ""),
            ("alias", 1, "(store b (addr x) (select a (addr x)))", "(store b (addr y) (select a (addr y)))"),
            ("last cell", 4, "(distinct a b)", "(= a b)"),
        ],
        "QF_AUFBV": [
            ("overwrite", 2, "(store (store mem (addr x) #b1) (addr y) #b0)", "(store mem (addr x) #b1)"),
            ("indirect", 1, "(ite (= (addr", "(ite (distinct (addr"),
            ("snapshot", -1, "(pop 1)", ""),
        ],
        "QF_UFBV": [
            ("wrap", 4, "(assert (= x #b11))", "(assert (= x #b10))"),
            ("route", -1, "(pop 1)", ""),
            ("roundtrip", 1, "bvslt", "bvult"),
        ],
        "abstract": [
            ("binary", 1, "(distinct (f x a) (g x a))", "(distinct (f x a) (f y b))"),
            ("iteration", -1, "(pop 1)", ""),
        ],
        "ground": [
            ("unary", 1, "(assert (= (f #b1) f1))", ""),
            ("stores", 1, "(store (store a x #b1) y #b0)", "(store a x #b1)"),
            ("witness 1", 2, "(distinct a b)", "(distinct (select a x) (select b x))"),
            ("witness 1", -1, "(pop 1)", ""),
        ],
    }[kind]
    by_name = {p.name: p for p in problems}
    for name, i, before, after in mutations:
        problem = by_name[name]
        script = problem.script()
        assert before in script
        changed = script.replace(before, after, 1)
        exports = export_queries([program, "--strict-order", "--simplify"], changed, problem.steps)
        case = problem.steps[i]
        bits, rows, _ = parse_ground(problem, case, exports[i])
        try:
            verify(case, bits, rows)
        except AssertionError:
            continue
        raise AssertionError((case.label, "missed change", before, after))


def ground(program, z3, *, kind="ground", stress=False):
    abstract = kind != "ground"
    if kind == "sparse":
        problems = sparse_projection.sessions(stress)
    elif kind == "QF_AUFBV":
        problems = memory_projection.sessions(stress)
    elif kind == "QF_UFBV":
        problems = word_projection.sessions(stress)
    elif abstract:
        problems = abstract_projection.sessions(stress)
    else:
        problems = theory_projection.sessions()
    ground_controls(program, problems, kind)
    options = {"definitions": True} if abstract else {}
    live, expected = theory_projection.live_sessions(problems, models=True, **options)
    if kind == "sparse":
        uninspected, baseline = theory_projection.live_sessions(problems, models=False)
        assert baseline == expected
    if z3:
        reference = problems
        if kind in ("sparse", "QF_AUFBV"):
            module = sparse_projection if kind == "sparse" else memory_projection
            reference = module.sessions(cellwise=True)
        if reference is not problems:
            # Only the model inspection terms may change between solvers.
            assert [p.script() for p in reference] == [p.script() for p in problems]
        script, plain = theory_projection.live_sessions(reference, models=abstract)
        result = subprocess.run(["z3", "-in"], input=script, text=True, capture_output=True, timeout=90)
        assert not result.returncode and not result.stderr, (result.stdout[-500:], result.stderr[-500:])
        if abstract:
            models = theory_projection.check_replies(result.stdout, plain)
            print(f"PASS Z3 checked {len(plain)} {kind} answers, {models} models")
        else:
            assert result.stdout.splitlines() == [answer for _, _, _, answer in plain]
            print(f"PASS Z3 checked {len(plain)} ground answers")

    for flags in [*MODES, ["--incremental"]]:
        cmd = [program, "--strict-order", *flags]
        projected = replayed = 0
        actions = Counter()
        for problem in problems:
            script, steps = problem.script(), problem.steps
            exports = export_queries(cmd, script, steps)
            fresh = [parse_ground(problem, c, text) for c, text in zip(steps, exports)]
            # Temporary observations must disappear when the base is
            # restored. Compare ranges and clauses without auxiliary names.
            for i in problem.base:
                assert fresh[i] == fresh[0], (steps[i].label, "stale observations")
            for case, (bits, rows, _) in zip(steps, fresh):
                projected += verify(case, bits, rows)

            if "--incremental" not in flags:
                continue
            result = subprocess.run(cmd, input=script, text=True, capture_output=True, timeout=60,
                                    env=dict(os.environ, BSAT_TEST_TRACE_BACKEND="1"))
            assert not result.returncode, (problem.name, result.stderr[-500:])
            assert result.stdout.splitlines() == [
                "sat" if theory_projection.possible(step, None) else "unsat" for step in steps]
            trace = list(submissions(result.stderr))
            assert len(trace) == len(steps)
            for case, (bits, rows, variables), query in zip(steps, fresh, trace):
                replayed += verify(case, bits, query.rows + [query.root])
                actions[query.compare(case, rows, variables)] += 1
        if "--incremental" in flags:
            assert replayed == projected and actions["shorter"] and actions["extend"], actions

        result = subprocess.run(cmd, input=live, text=True, capture_output=True, timeout=90,
                                env=dict(os.environ, BSAT_TEST_TRACE_REUSE="1"))
        assert not result.returncode, (cmd, result.stderr[-500:], result.stdout[-500:])
        log = result.stderr.splitlines()
        assert len(log) == len(expected) and set(log) <= {"fresh", "reused"}, result.stderr[-500:]
        replays = [] if abstract else None
        models = theory_projection.check_replies(result.stdout, expected, replays)
        if kind == "sparse":
            # Asking about unseen cells must not constrain later checks.
            result = subprocess.run(cmd, input=uninspected, text=True, capture_output=True, timeout=90,
                                    env=dict(os.environ, BSAT_TEST_TRACE_REUSE="1"))
            assert not result.returncode, result.stderr[-500:]
            assert result.stdout.splitlines() == [answer for _, _, _, answer in expected]
            assert result.stderr.splitlines() == log, "inspection changed handle reuse"
        if abstract and z3:
            result = subprocess.run(["z3", "-in"], input="\n".join(replays), text=True,
                                    capture_output=True, timeout=90)
            assert not result.returncode and not result.stderr, (result.stdout[-500:], result.stderr[-500:])
            replies = result.stdout.splitlines()
            assert len(replies) == 2 * models
            for i, query in enumerate(replays):
                assert replies[2*i:2*i+2] == ["sat", "unsat"], (i, query)
            print(f"PASS Z3 replayed {models} {kind} models", *flags)
        print(f"PASS {projected} {kind} assignments, {replayed} retained, "
              f"{len(expected)} answers, {models} models", *flags)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program")
    parser.add_argument("--z3", action="store_true")
    parser.add_argument("--stress", action="store_true",
                        help="add nested shifts and 2,048 Boolean queries, sweep submission polls "
                             "and rotate abstract labels")
    args = parser.parse_args()
    check_oracle()
    verify_boolean(args.program, export_queries, Clauses)
    verify_words(args.program, export_queries, Clauses)
    verify_order(args.program, export_queries, Clauses)
    verify_arithmetic(args.program, export_queries, Clauses)
    verify_overflow(args.program, export_queries, Clauses)
    verify_shift(args.program, export_queries, Clauses)
    verify_rotate(args.program, export_queries, Clauses)
    verify_products(args.program, export_queries, Clauses)
    verify_session_exports(args.program, export_queries)
    if args.stress:
        verify_nested(args.program, export_queries)
    cases = list(mixed())
    for width in (1, 2, 3, 4):
        cases.extend(words(width))
    check(args.program, cases)
    large = list(wide())
    # Keep at most one large multiplier or divider export in memory.
    check(args.program, large, batch=1)
    sessions(args.program, args.z3)
    retained(args.program, args.z3, args.stress)
    cancellation(args.program, args.z3, args.stress)
    ground(args.program, args.z3)
    for kind in ("abstract", "QF_UFBV", "QF_AUFBV", "sparse"):
        ground(args.program, args.z3, kind=kind, stress=args.stress)
    if args.z3:
        cross_check(cases + large)
