"""Check modular arithmetic against integers and the actual exported clauses."""
from itertools import product
from pathlib import Path

from projection_cases import literal
from test_boolean import reject
from test_word_check import check_identities, check_interpreter, counterexample, verify_relations

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/carry-check.smt2"
WIDTHS = (1, 2, 3, 4, 63, 64, 65, 127, 128, 129, 191, 192, 193, 255, 256, 257)
BOUNDARIES = (64, 128, 192, 256)


def query(width, names, condition):
    declarations = "".join(f"(declare-const {name} (_ BitVec {width}))" for name in names)
    return f"(set-logic QF_BV){declarations}(assert {condition})(check-sat)"


def queries():
    yield EXAMPLE.read_text(), (65,), lambda x: x == (1 << 64) - 1
    for w in WIDTHS:
        # An independent output z makes every bit of the result observable.
        yield (query(w, "xyz", "(= (bvadd x y) z)"), (w, w, w),
               lambda x, y, z, m=1 << w: (x + y) % m == z)
        yield (query(w, "xyz", "(= (bvsub x y) z)"), (w, w, w),
               lambda x, y, z, m=1 << w: (x - y) % m == z)
        yield (query(w, "xy", "(= (bvneg x) y)"), (w, w),
               lambda x, y, m=1 << w: -x % m == y)
        yield (query(w, "xy", "(bvult (bvadd x y) x)"), (w, w),
               lambda x, y, m=1 << w: x + y >= m)
        yield (query(w, "x", "(= (bvneg x) x)"), (w,),
               lambda x, high=1 << (w-1): x in (0, high))
        if w in (1, 4, 65, 257):
            yield (query(w, "xyz", f"(= (bvadd x y {literal(1, w)}) z)"), (w, w, w),
                   lambda x, y, z, m=1 << w: (x + y + 1) % m == z)


def samples(widths):
    w = widths[0]
    if w <= 4:
        yield from product(range(1 << w), repeat=len(widths))
        return
    high = 1 << (w-1)
    mask = (1 << w) - 1
    values = {0, 1, high-1, high, high+1, mask-1, mask}
    for k in BOUNDARIES:
        if k < w:
            values.update(((1 << k) - 1, 1 << k))
    for x in sorted(values):
        if len(widths) == 1:
            yield (x,)
        else:
            for y in sorted({0, 1, mask, x, (-x) & mask}):
                if len(widths) == 2:
                    yield x, y
                else:
                    # Check correct results and off-by-one or high-bit errors.
                    for z in sorted({(x+y) & mask, (x+y+1) & mask, (x-y) & mask, ((x+y) & mask) ^ high}):
                        yield x, y, z


def identities():
    for w in (1, 4, 65, 129, 193, 257):
        yield query(w, "xy", "(distinct (bvsub (bvadd x y) y) x)")
        yield query(w, "xy", "(distinct (bvsub x y) (bvadd x (bvneg y)))")
        yield query(w, "x", "(distinct (bvneg (bvneg x)) x)")


def check_references(*solvers):
    check_interpreter(*solvers, cases=queries, sample_fn=samples, label="modular arithmetic")
    check_identities(solvers, identities, "arithmetic")


def controls(cases, exports, clauses):
    table = {s: (fn, text) for (s, _, fn), text in zip(cases, exports)}
    count = 0
    for k in BOUNDARIES:
        w = k + 1
        for op in ("bvadd", "bvsub"):
            term = f"({op} x y)"
            original, text = table[query(w, "xyz", f"(= {term} z)")]
            # Calculate each part separately. The high bit is now just
            # x[k] XOR y[k], losing the incoming carry or borrow.
            low = f"({op} ((_ extract {k-1} 0) x) ((_ extract {k-1} 0) y))"
            top = f"({op} ((_ extract {k} {k}) x) ((_ extract {k} {k}) y))"
            for keep, high in [(True, top), (False, "#b0")]:
                bad = query(w, "xyz", f"(= (concat {high} {low}) z)")

                def broken(x, y, z, add=op == "bvadd", split=1 << k, keep_top=keep):
                    bottom = (x + y if add else x - y) % split
                    return z == bottom + ((x ^ y) & split if keep_top else 0)

                counterexample((bad, (w, w, w), broken), original, text, clauses)
                count += 1
    for term, reason in [
        ("(bvadd x)", "arity"), ("(bvneg x x)", "arity"), ("(bvsub x x x)", "arity"),
        ("(bvadd true false)", "Boolean operation"), ("(bvsub x #b1)", "sort mismatch"),
        ("(bvneg x)", "expected Bool"),
    ]:
        reject(query(4, "x", term), exports[0], reason)
    return count


def verify(program, export_queries, clauses):
    verify_relations(program, export_queries, clauses, label="arithmetic",
                     queries=queries, samples=samples, identities=identities, controls=controls)
