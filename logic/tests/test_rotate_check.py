"""Check indexed rotation and repetition against integers and real exports."""
from itertools import product
from pathlib import Path

from check_boolean import DEFAULT_LIMIT, Diagram, check, source
from projection_cases import literal
from test_arithmetic_check import query
from test_boolean import reject
from test_word_check import check_identities, check_interpreter, counterexample, verify_relations

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/rotate-check.smt2"
WIDTHS = (1, 2, 3, 4, 63, 64, 65, 127, 128, 129, 193, 257)


def rotated(x, w, distance):
    d = distance % w
    return ((x << d) | (x >> (w-d))) & ((1 << w) - 1)


def repeated(x, w, copies):
    return x * (((1 << (w*copies)) - 1) // ((1 << w) - 1))


def queries():
    yield EXAMPLE.read_text(), (4,), lambda x: x == 9
    for w in WIDTHS:
        for d in sorted({0, 1, w-1, w, w+1, 2*w+3, 64}):
            for op, amount in (("rotate_left", d), ("rotate_right", -d)):
                term = f"((_ {op} {d}) x)"
                if w <= 4:
                    yield (query(w, "xy", f"(= {term} y)"), (w, w),
                           lambda x, y, n=w, k=amount: rotated(x, n, k) == y)
                else:
                    # A full rotated equality with a free second word can
                    # exhaust the diagram. Observe one moving bit instead.
                    yield (query(w, "x", f"(= ((_ extract 0 0) {term}) #b1)"), (w,),
                           lambda x, n=w, k=amount: rotated(x, n, k) & 1)
        for k in (1, 2, 3, 5):
            term = f"((_ repeat {k}) x)"
            if w*k <= 8:
                script = (f"(set-logic QF_BV)(declare-const x (_ BitVec {w}))"
                          f"(declare-const y (_ BitVec {w*k}))(assert (= {term} y))(check-sat)")
                yield script, (w, w*k), lambda x, y, n=w, c=k: repeated(x, n, c) == y
            else:
                marker = (1 << (w-1)) | 1
                target = literal(repeated(marker, w, k), w*k)
                yield (query(w, "x", f"(= {term} {target})"), (w,),
                       lambda x, m=marker: x == m)


def samples(widths):
    w = widths[0]
    if w <= 4:
        yield from product(*(range(1 << n) for n in widths))
        return
    values = {0, (1 << w) - 1, (1 << (w-1)) | 1}
    for k in (0, 1, 3, 64):
        for bit in (k % w, -k % w):
            values.add(1 << bit)
    for x in sorted(values):
        yield (x,)


def identities():
    for w in (1, 4, 65, 129, 193, 257):
        for d in sorted({0, 1, w-1, w, w+1, 64, 2*w+3}):
            left = f"((_ rotate_left {d}) x)"
            right = f"((_ rotate_right {d}) x)"
            yield query(w, "x", f"(distinct ((_ rotate_right {d}) {left}) x)")
            # A window into two adjacent copies wraps exactly once.
            for term, start in ((left, -d % w), (right, d % w)):
                window = f"((_ extract {start+w-1} {start}) ((_ repeat 2) x))"
                yield query(w, "x", f"(distinct {term} {window})")
        for k in (1, 2, 3, 5):
            copies = "x" if k == 1 else "(concat " + " ".join(["x"] * k) + ")"
            yield query(w, "x", f"(distinct ((_ repeat {k}) x) {copies})")


def check_references(*solvers):
    check_interpreter(*solvers, cases=queries, sample_fn=samples, label="rotation and repetition")
    check_identities(solvers, identities, "rotation and repetition")


def changed_copy(w, middle):
    # The small cases expose y as an input. The larger ones compare
    # against three copies of the fixed marker used in queries().
    target = repeated((1 << (w-1)) | 1, w, 3)

    def oracle(x, y=target):
        return y == ((x << (2*w)) | (middle(x) << w) | x)

    return oracle


def controls(cases, exports, clauses):
    example, widths, original = cases[0]
    bad = example.replace("rotate_right", "rotate_left")
    counterexample((bad, widths, lambda x: False), original, exports[0], clauses)
    count = 1
    by_script = {case[0]: case for case in cases}
    for (script, widths, original), text in zip(cases[1:], exports[1:]):
        w = widths[0]
        if "rotate_left 1)" in script:
            opposite = by_script[script.replace("rotate_left", "rotate_right")]
            if w <= 2:
                check(opposite[0], text)
                continue
            counterexample(opposite, original, text, clauses)
            count += 1
        elif "repeat 3)" in script:
            # Lose or misalign just the middle copy, preserving width.
            for term, middle in [(literal(0, w), lambda x: 0),
                                 ("((_ rotate_left 1) x)", lambda x, n=w: rotated(x, n, 1))]:
                bad = script.replace("((_ repeat 3) x)", f"(concat x {term} x)")
                if w == 1 and "rotate_left" in term:
                    check(bad, text)
                    continue
                counterexample((bad, widths, changed_copy(w, middle)), original, text, clauses)
                count += 1
    for term, reason in [
        ("((_ repeat 0) x)", "positive"), ("((_ repeat 01) x)", "numeral"),
        (f"((_ repeat {DEFAULT_LIMIT//4+1}) x)", "width limit"),
        ("((_ repeat 18446744073709551616) x)", "width limit"),
        ("((_ rotate_left 01) x)", "numeral"), ("((_ rotate_right -1) x)", "numeral"),
        ("((_ repeat 1 2) x)", "indexed operation"), ("((_ rotate_left) x)", "indexed operation"),
        ("((_ rotate_left 2) x x)", "one word"), ("((_ repeat 3) true)", "one word"),
        ("(= ((_ repeat 2) x) x)", "sort mismatch"), ("((_ rotate_right 3) x)", "expected Bool"),
    ]:
        reject(query(4, "x", term), exports[0], reason)
    return count


def verify_large_indices(program, export_queries):
    # Compute the expected residue without parsing the giant decimal
    # string or depending on an external solver's index representation.
    scripts = []
    for w in (65, 257):
        for exponent in (20, 5000):
            index = "1" + "0" * (exponent-1) + "3"
            residue = (pow(10, exponent, w) + 3) % w
            for op in ("rotate_left", "rotate_right"):
                term = f"((_ {op} {index}) x)"
                script = query(w, "x", f"(= {term} {literal(1, w)})")
                scripts.append((script, script.replace(index, str(residue))))
    batch = "\n(reset)\n".join(s for s, _ in scripts) + "\n"
    for flags in ([], ["--incremental"], ["--simplify"], ["--simplify", "--incremental"]):
        exports = export_queries([program, "--strict-order", *flags], batch, scripts)
        for (original, reduced), text in zip(scripts, exports):
            check(original, text)
            check(reduced, text)
        print(f"PASS {len(scripts)} long rotation indices", *flags)


def verify(program, export_queries, clauses):
    # Reach the width limit exactly and read back the highest full copy.
    copies = DEFAULT_LIMIT // 4
    top = f"((_ extract {4*copies-1} {4*copies-4}) ((_ repeat {copies}) x))"
    assert source(query(4, "x", f"(= {top} x)"), Diagram())[0] == 1
    verify_relations(program, export_queries, clauses, label="rotation and repetition",
                     queries=queries, samples=samples, identities=identities, controls=controls)
    verify_large_indices(program, export_queries)
