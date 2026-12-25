"""Independent ordering and extension checks for word translations."""
from itertools import product
import operator
from pathlib import Path

from check_boolean import check
from test_boolean import reject
from test_word_check import check_identities, check_interpreter, counterexample, verify_relations

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/order-check.smt2"
WIDTHS = (1, 2, 3, 4, 63, 64, 65, 127, 128, 129, 193, 257)
EXTENSIONS = ((1, 1), (1, 4), (2, 4), (4, 4), (1, 65), (4, 65), (64, 65),
              (65, 129), (128, 129), (192, 193), (4, 257), (256, 257))


def signed(value, width):
    return value if value < 1 << (width-1) else value - (1 << width)


def declarations(x, y):
    return (f"(set-logic QF_BV)(declare-const x (_ BitVec {x}))"
            f"(declare-const y (_ BitVec {y}))")


def queries():
    # Only pairs on opposite sides of the sign boundary can reverse order.
    yield EXAMPLE.read_text(), (4, 4), lambda x, y: x < 8 <= y
    for w in WIDTHS:
        for kind, relation in (("lt", operator.lt), ("le", operator.le),
                               ("gt", operator.gt), ("ge", operator.ge)):
            for mode in ("u", "s"):
                def oracle(x, y, width=w, op=relation, sign=mode):
                    if sign == "s":
                        x, y = signed(x, width), signed(y, width)
                    return op(x, y)
                script = declarations(w, w) + f"(assert (bv{mode}{kind} x y))(check-sat)"
                yield script, (w, w), oracle
    for w, target in EXTENSIONS:
        for mode in ("sign", "zero"):
            script = declarations(w, target) + f"(assert (= ((_ {mode}_extend {target-w}) x) y))(check-sat)"
            if mode == "sign":
                yield script, (w, target), lambda x, y, n=w, m=target: signed(x, n) == signed(y, m)
            else:
                yield script, (w, target), operator.eq


def samples(widths):
    w, target = widths
    if target <= 4:
        yield from product(range(1 << w), range(1 << target))
        return
    high = 1 << (w-1)
    values = (0, 1) if w == 1 else (0, 1, high-1, high, high+1, 2*high-2, 2*high-1)
    if w == target:
        yield from product(values, repeat=2)
        return
    for x in values:
        # Try both correct extensions and perturb bits on both sides of
        # the original sign position and at the far end of the new word.
        extended = signed(x, w) % (1 << target)
        for y in sorted({x, extended, extended ^ high, extended ^ (1 << w),
                         extended ^ (1 << (target-1))}):
            yield x, y


def preservation():
    """Ask whether correct widening can reverse the answer for any pair."""
    for w, target in ((1, 65), (4, 65), (64, 65), (65, 129), (128, 129), (192, 193), (256, 257)):
        for mode, extension in (("s", "sign_extend"), ("u", "zero_extend")):
            extend = f"(_ {extension} {target-w})"
            for kind in ("lt", "le", "gt", "ge"):
                op = f"bv{mode}{kind}"
                widened = f"({op} ({extend} x) ({extend} y))"
                yield declarations(w, w) + f"(assert (distinct ({op} x y) {widened}))(check-sat)"


def check_references(*solvers):
    check_interpreter(*solvers, cases=queries, sample_fn=samples, label="ordering and extension")
    check_identities(solvers, preservation, "order and extension")


def controls(cases, exports, clauses):
    example = cases[0][0]
    # Signed > already excludes equality, so weakening unsigned < is safe here.
    check(example.replace("bvult", "bvule"), exports[0])
    counterexample((example.replace("sign_extend", "zero_extend"), (4, 4), lambda x, y: False),
                   cases[0][2], exports[0], clauses)
    by_script = {case[0]: case for case in cases}
    count = 1
    for (script, widths, original), text in zip(cases[1:], exports[1:]):
        if "(bvult " in script:
            for op in ("bvule", "bvslt"):
                counterexample(by_script[script.replace("bvult", op)], original, text, clauses)
                count += 1
        elif "sign_extend" in script and widths[0] != widths[1]:
            counterexample(by_script[script.replace("sign_extend", "zero_extend")], original, text, clauses)
            count += 1
    for term, error in [
        ("(bvult x)", "two words"), ("(bvsge x y x)", "two words"),
        ("(bvslt true false)", "two words"), ("(bvule x #b0)", "sort mismatch"),
        ("((_ sign_extend 1) true)", "one word"), ("((_ zero_extend 1) x y)", "one word"),
        ("((_ sign_extend -1) x)", "numeral"), ("((_ zero_extend 250000) x)", "width limit"),
        ("((_ sign_extend 0) x)", "expected Bool"),
    ]:
        reject(declarations(4, 4) + f"(assert {term})(check-sat)", exports[0], error)
    return count


def verify(program, export_queries, clauses):
    verify_relations(program, export_queries, clauses, label="order and extension",
                     queries=queries, samples=samples, identities=preservation, controls=controls)
