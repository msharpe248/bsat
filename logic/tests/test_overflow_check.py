"""Compare overflow flags with integer bounds and independent word identities."""
from itertools import product
from pathlib import Path

from check_boolean import check
from projection_cases import literal
from test_arithmetic_check import EXAMPLE as CARRY_EXAMPLE, WIDTHS, query
from test_boolean import reject
from test_order_check import signed
from test_word_check import check_identities, check_interpreter, counterexample, verify_relations

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/overflow-check.smt2"


def queries():
    yield EXAMPLE.read_text(), (65,), lambda x: x == (1 << 64) - 1
    for w in WIDTHS:
        high = 1 << (w-1)
        yield query(w, "x", "(bvnego x)"), (w,), lambda x, h=high: x == h
        yield (query(w, "xy", "(bvuaddo x y)"), (w, w),
               lambda x, y, m=1 << w: x + y >= m)
        yield query(w, "xy", "(bvusubo x y)"), (w, w), lambda x, y: x < y
        yield (query(w, "xy", "(bvsaddo x y)"), (w, w),
               lambda x, y, n=w, h=high: not -h <= signed(x, n) + signed(y, n) < h)
        yield (query(w, "xy", "(bvssubo x y)"), (w, w),
               lambda x, y, n=w, h=high: not -h <= signed(x, n) - signed(y, n) < h)


def samples(widths):
    w = widths[0]
    if w <= 4:
        yield from product(range(1 << w), repeat=len(widths))
        return
    h = 1 << (w-1)
    yield from product((0, 1, h-1, h, h+1, 2*h-2, 2*h-1), repeat=len(widths))


def identities():
    # Test overflow through comparisons at the original width. The
    # checker itself widens each operand and inspects the high bits.
    for w in (1, 4, 65, 129, 193, 257):
        zero = literal(0, w)
        yield query(w, "xy", "(distinct (bvuaddo x y) (bvult (bvadd x y) x))")
        yield query(w, "xy", "(distinct (bvusubo x y) (bvult x y))")
        yield query(w, "x", f"(distinct (bvnego x) (and (distinct x {zero}) (= (bvneg x) x)))")
        for op, relation in (("add", "="), ("sub", "distinct")):
            signs = f"({relation} (bvslt x {zero}) (bvslt y {zero}))"
            changed = f"(distinct (bvslt x {zero}) (bvslt (bv{op} x y) {zero}))"
            yield query(w, "xy", f"(distinct (bvs{op}o x y) (and {signs} {changed}))")


def check_references(*solvers):
    check_interpreter(*solvers, cases=queries, sample_fn=samples, label="overflow")
    check_identities(solvers, identities, "overflow")


def controls(cases, exports, clauses):
    by_script = {case[0]: case for case in cases}
    # At width 65, only the signed maximum overflows on increment.
    # The carry lesson describes exactly that input using bit slices.
    check(CARRY_EXAMPLE.read_text(), exports[0])
    example, widths, original = cases[0]
    wrong = example.replace("bvsaddo", "bvuaddo")
    counterexample((wrong, widths, lambda x: False), original, exports[0], clauses)
    count = 1
    for (script, widths, original), text in zip(cases[1:], exports[1:]):
        if "bvnego" in script:
            # Zero is also its own negation, but does not overflow.
            changed = query(widths[0], "x", "(= (bvneg x) x)")
            bad = changed, widths, lambda x, test=original: x == 0 or test(x)
            counterexample(bad, original, text, clauses)
        elif "bvuaddo" in script or "bvusubo" in script:
            changed = by_script[script.replace("bvu", "bvs")]
            if widths[0] == 1:
                # With one bit, signed and unsigned flags coincide.
                check(changed[0], text)
                continue
            counterexample(changed, original, text, clauses)
        else:
            continue
        count += 1
    for term, reason in [
        ("(bvnego x x)", "overflow operands"), ("(bvnego true)", "overflow operands"),
        ("(bvuaddo x)", "overflow operands"), ("(bvsaddo x x x)", "overflow operands"),
        ("(bvusubo false false)", "overflow operands"), ("(bvssubo x #b1)", "sort mismatch"),
        ("(= (bvnego x) #b1)", "sort mismatch"), ("(bvumulo x x)", "unsupported word"),
    ]:
        reject(query(4, "x", term), exports[0], reason)
    return count


def verify(program, export_queries, clauses):
    verify_relations(program, export_queries, clauses, label="overflow",
                     queries=queries, samples=samples, identities=identities, controls=controls)
