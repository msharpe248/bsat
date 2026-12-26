"""Bit ordering, type checks and symbolic validation of word translations."""
from itertools import product
from pathlib import Path

from check_boolean import Diagram, Mismatch, check, source
from projection_cases import literal
from test_boolean import evaluate, flips, input_rows, reject

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/word-check.smt2"


def queries():
    """Yield a script, input widths in declaration order and an integer oracle."""
    yield EXAMPLE.read_text(), (65, 3), lambda x, tag: x >> 63 == 2 and tag == 6 and x & 1
    # Keep an ordinary query literal alongside the direct input restrictions.
    yield ("""(set-logic QF_BV)
(declare-const x (_ BitVec 4))
(declare-const y (_ BitVec 4))
(assert (= (bvand x y) #x0))
(check-sat-assuming ((= (bvor x y) #xA)))""",
           (4, 4), lambda x, y: not (x & y) and x | y == 10)
    for w in (1, 2, 3, 4, 63, 64, 65, 127, 128, 129, 193, 257):
        prefix = (f"(set-logic QF_BV)(declare-const x (_ BitVec {w}))"
                  f"(declare-fun y () (_ BitVec {w}))")
        mask = (1 << w) - 1
        marker = (1 << (w-1)) | 1
        k = literal(marker, w)
        patterns = [
            ("(= x y)", lambda x, y: x == y),
            (f"(= (bvand x y) {literal(0, w)})", lambda x, y: not (x & y)),
            (f"(= (bvxor x y) {k})", lambda x, y, m=marker: x ^ y == m),
            (f"(= (bvor (bvnot x) y) {k})",
             lambda x, y, m=marker, full=mask: ((full ^ x) | y) == m),
            ("(= (bvcomp x y) #b0)", lambda x, y: x != y),
        ]
        if w <= 4:
            patterns.extend([
                (f"(distinct (bvnand x y) {k})",
                 lambda x, y, m=marker, full=mask: full ^ (x & y) != m),
                (f"(= (bvnor x y) {k})", lambda x, y, m=marker, full=mask: full ^ (x | y) == m),
                (f"(= (bvxnor x y) {k})", lambda x, y, m=marker, full=mask: full ^ x ^ y == m),
                (f"(= x y {k})", lambda x, y, m=marker: x == y == m),
            ])
        for formula, oracle in patterns:
            yield prefix + f"(assert {formula})(check-sat)", (w, w), oracle
        yield (prefix + f"(declare-const b Bool)(check-sat-assuming ((= (ite b x y) {k})))",
               (w, w, 0), lambda x, y, b, m=marker: (x if b else y) == m)

    for boundary in (64, 128, 192, 256):
        w = boundary + 1
        prefix = f"(set-logic QF_BV)(declare-const x (_ BitVec {w}))"
        # The high nibble straddles the limb boundary. The low nibble
        # must go on the right, even though its DIMACS IDs come first.
        formula = f"(= (concat ((_ extract {boundary} {boundary-3}) x) ((_ extract 3 0) x)) #xA3)"
        yield (prefix + f"(assert {formula})(check-sat)", (w,),
               lambda x, shift=boundary-3: x >> shift == 10 and x & 15 == 3)


def samples(widths):
    if max(widths) <= 4:
        yield from product(*(range(1 << (n or 1)) for n in widths))
        return
    w = widths[0]
    high = 1 << (w-1)
    if len(widths) == 1:
        value = (10 << (w-4)) | 3
        yield (value,)
        for position in (0, 3, 4, w-5, w-4, w-2, w-1):
            yield (value ^ (1 << position),)
    elif widths == (65, 3):
        for x in (high | 1, high, (high >> 1) | 1, (high << 1) - 1):
            yield from product([x], range(8))
    else:
        values = (0, 1, high >> 1, high, high | 1, high * 2 - 1, (high - 1) ^ 1)
        yield from product(values, values, *([range(2)] if len(widths) == 3 else []))


def assignments(cases=queries, sample_fn=samples):
    for script, widths, oracle in cases():
        diagram = Diagram()
        root, names, _ = source(script, diagram)
        assert len(names) == len(widths)
        for args in sample_fn(widths):
            answer = bool(oracle(*args))
            assert evaluate(diagram, root, args) == answer, (script, args)
            yield script, names, widths, args, answer


def check_interpreter(*solvers, cases=queries, sample_fn=samples, label="word"):
    commands, expected = [], []
    previous = None
    for script, names, widths, args, answer in assignments(cases, sample_fn):
        if script != previous:
            if previous is not None:
                commands.append("(reset)")
            prefix, query = script.rsplit("(check-", 1)
            commands.append(prefix)
            previous = script
        commands.append("(push 1)")
        for name, width, arg in zip(names, widths, args):
            value = literal(arg, width) if width else ("true" if arg else "false")
            commands.append(f"(assert (= {name} {value}))")
        commands.extend(["(check-" + query, "(pop 1)"])
        expected.append("sat" if answer else "unsat")
    text = "\n".join(commands)
    for run in solvers:
        got = run(text).split()
        assert len(got) == len(expected), (run.__name__, len(got))
        for i, (actual, want) in enumerate(zip(got, expected)):
            assert actual == want, (run.__name__, i, actual, want)
        print(f"PASS {run.__name__} checked {len(expected)} {label} source assignments")


def check_identities(solvers, identities, label):
    scripts = list(identities())
    for run in solvers:
        assert run("\n(reset)\n".join(scripts)).split() == ["unsat"] * len(scripts), run.__name__
        print(f"PASS {run.__name__} checked {len(scripts)} {label} identities")


def verify_relations(program, export_queries, clauses, *, label, queries, samples, identities, controls):
    """Compare real exports, check negated identities and replay counterexamples."""
    cases = list(queries())
    violations = list(identities())
    for script in violations:
        assert source(script, Diagram())[0] == 0, script
    scripts = [script for script, _, _ in cases] + violations
    batch = "\n(reset)\n".join(scripts) + "\n"
    total = sum(1 for _ in assignments(queries, samples))
    for flags in ([], ["--incremental"], ["--simplify"], ["--simplify", "--incremental"]):
        exports = export_queries([program, "--strict-order", *flags], batch, scripts)
        for script, text in zip(scripts, exports):
            check(script, text)
        paths = controls(cases, exports[:len(cases)], clauses)
        if "--incremental" not in flags:
            small = ((s, text) for (s, widths, _), text in zip(cases, exports) if max(widths) <= 2)
            tested, changed = flips(small, clauses)
            print(f"PASS {tested} {label} literal flips, rejected all {changed} changed relations", *flags)
        print(f"PASS {len(cases)} {label} translations, {total} assignments, "
              f"{paths} counterexamples, {len(violations)} identities", *flags)


def counterexample(changed, original, dimacs, clauses):
    # Replay the actual path returned by the checker against two integer
    # oracles. A parse error or a mismatched input map cannot pass this test.
    script, widths, oracle = changed
    try:
        check(script, dimacs)
    except Mismatch as error:
        assert oracle(*error.inputs) == error.source_value, (script, error)
        assert original(*error.inputs) == error.export_value, (script, error)
        assert error.source_value != error.export_value
        # Independently solve the unmodified clauses under the returned
        # assignment. The decision diagram is not involved in this step.
        ranges, rows = input_rows(dimacs.splitlines())
        assert tuple(map(len, ranges)) == widths and len(error.inputs) == len(widths)
        pins = [wire if value >> bit & 1 else -wire
                for value, group in zip(error.inputs, ranges) for bit, wire in enumerate(group)]
        assert clauses(rows).possible(pins) == error.export_value, (script, error)
        return
    raise AssertionError(f"missed change in {script}")


def swap_boundary(script, dimacs, boundary):
    # x starts at wire 2. Exchange adjacent bits across a limb boundary
    # in every clause. All gate tables remain total after the renaming.
    left, right = boundary+1, boundary+2
    swap = {str(a): str(b) for a, b in ((left, right), (right, left), (-left, -right), (-right, -left))}
    lines = [line if line.startswith(("c ", "p ")) else
             " ".join(swap.get(x, x) for x in line.split()) for line in dimacs.splitlines()]
    reject(script, "\n".join(lines), f"x[{boundary}]")


def controls(script, dimacs):
    reject(script, dimacs.replace("67 3 @2", "66 3 @2"), "overlapping")
    reject(script, dimacs.replace("2 65 @1", "2 64 @1"), "expected input")
    swap_boundary(script, dimacs, 64)
    reject(script.replace("64 63", "63 62"), dimacs, "source=")
    for term, error in [
        ("#b1", "expected Bool"), ("(= #b1 true)", "sort mismatch"),
        ("(= (ite true #b1 #x1) #b1)", "sort mismatch"),
        ("(= (bvand #b1 #b00) #b0)", "sort mismatch"),
        ("(= ((_ extract 65 0) x) x)", "invalid extraction"),
        ("(= ((_ extract 0 1) x) x)", "invalid extraction"),
        ("(= (concat x false) x)", "expected words"),
        ("(= (_ bv8 3) tag)", "out of range"),
        ("(= (_ bv0 0) tag)", "positive"),
        ("(= (bvunknown x x) x)", "unsupported word"),
    ]:
        reject(script.split("(assert")[0] + f"(assert {term})(check-sat)", dimacs, error)
    reject(script.replace("QF_BV", "QF_UF"), dimacs, "positive QF_BV")


def verify(program, export_queries, clauses):
    cases = list(queries())
    scripts = [script for script, _, _ in cases]
    total = sum(1 for _ in assignments())
    batch = "\n(reset)\n".join(scripts) + "\n"
    for flags in ([], ["--incremental"], ["--simplify"], ["--simplify", "--incremental"]):
        exports = export_queries([program, "--strict-order", *flags], batch, scripts)
        for script, text in zip(scripts, exports):
            check(script, text)
        controls(scripts[0], exports[0])
        for boundary, script, text in zip((64, 128, 192, 256), scripts[-4:], exports[-4:]):
            swap_boundary(script, text, boundary)
        if "--incremental" not in flags:
            small = [(script, text) for (script, widths, _), text in zip(cases, exports)
                     if max(widths) <= 2]
            tested, changed = flips(small, clauses)
            print(f"PASS {tested} word literal flips, rejected all {changed} changed relations", *flags)
        if flags == ["--simplify"]:
            # A direct input exclusion can carry the whole constraint
            # despite a final unit of 1. Omit it without damaging the header.
            i = next(i for i, s in enumerate(scripts) if "(= (bvand x y) (_ bv0 1))" in s)
            text = exports[i]
            assert "p cnf 3 4\n1 0\n-2 -3 0\n3 -3 0\n1 0" in text
            bad = text.replace("3 4\n", "3 3\n").replace("-2 -3 0\n", "")
            reject(scripts[i], bad, "source=0, export=1")
        print(f"PASS {len(scripts)} word translations through 257 bits, {total} assignments", *flags)
