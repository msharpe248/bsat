"""Independent integer oracle for all product and division operators."""
from itertools import product

from check_boolean import Diagram, check, source
from projection_cases import literal
from test_arithmetic_check import query
from test_boolean import reject
from test_order_check import signed
from test_word_check import check_identities, check_interpreter, counterexample, verify_relations

WORDS = ("bvmul", "bvudiv", "bvurem", "bvsdiv", "bvsrem", "bvsmod")
FLAGS = ("bvumulo", "bvsmulo", "bvsdivo")


def result(op, w, x, y):
    m = 1 << w
    a, b = signed(x, w), signed(y, w)
    if op == "bvmul":
        return x*y % m
    if op == "bvumulo":
        return x*y >= m
    if op == "bvsmulo":
        return not -m//2 <= a*b < m//2
    if op == "bvsdivo":
        return a == -m//2 and b == -1
    if op == "bvudiv":
        return x//y if y else m-1
    if op == "bvurem":
        return x % y if y else x
    if not b:
        return (1 if a < 0 else m-1) if op == "bvsdiv" else x
    q = abs(a)//abs(b)
    if (a < 0) != (b < 0):
        q = -q
    return {"bvsdiv": q, "bvsrem": a-b*q, "bvsmod": a % b}[op] % m


def queries():
    for w in range(1, 5):
        for op in WORDS:
            yield (query(w, "xyz", f"(= ({op} x y) z)"), (w,)*3,
                   lambda x, y, z, o=op, n=w: result(o, n, x, y) == z)
        for op in FLAGS:
            yield (query(w, "xy", f"({op} x y)"), (w,)*2,
                   lambda x, y, o=op, n=w: result(o, n, x, y))
        yield (query(w, "xyz", "(= (bvmul x y x) z)"), (w,)*3,
               lambda x, y, z, m=1 << w: x*y*x % m == z)


def samples(widths):
    yield from product(*(range(1 << n) for n in widths))


def identities():
    for w in range(1, 5):
        zero, ones = literal(0, w), literal(-1, w)
        for op, rhs in [("bvmul", zero), ("bvudiv", ones), ("bvurem", "x"),
                        ("bvsdiv", f"(ite (bvslt x {zero}) {literal(1,w)} {ones})"),
                        ("bvsrem", "x"), ("bvsmod", "x")]:
            yield query(w, "x", f"(distinct ({op} x {zero}) {rhs})")
        for d, r in [("bvudiv", "bvurem"), ("bvsdiv", "bvsrem")]:
            yield query(w, "xy", f"(distinct x (bvadd (bvmul ({d} x y) y) ({r} x y)))")
        yield query(w, "xy", "(distinct (bvmul x y) (bvmul y x))")
        yield query(w, "xy", "(distinct (bvsmulo x y) (bvsmulo y x))")
        yield query(w, "xy", "(distinct (bvumulo x y) (bvumulo y x))")


def controls(cases, exports, clauses):
    by_script = {case[0]: case for case in cases}
    count = 0
    for (s, widths, original), text in zip(cases, exports):
        w = widths[0]
        if "(bvmul x y)" in s:
            bad = s.replace("(bvmul x y)", f"(bvmul x (bvand y {literal(-2,w)}))")
            wrong = bad, widths, lambda x, y, z, fn=original: fn(x, y & ~1, z)
        elif "(bvsdiv " in s and w > 1:
            wrong = by_script[s.replace("bvsdiv", "bvudiv")]
        elif "(bvsrem " in s and w > 1:
            wrong = by_script[s.replace("bvsrem", "bvsmod")]
        elif "(bvsmulo " in s:
            wrong = by_script[s.replace("bvsmulo", "bvumulo")]
        elif "(bvsdivo " in s:
            wrong = s.replace("(bvsdivo x y)", "(and (distinct x x) (= y y))"), widths, lambda x, y: False
        else:
            continue
        counterexample(wrong, original, text, clauses)
        count += 1
    for term, reason in [("(bvmul x)", "arity"), ("(bvsmulo x #b0)", "sort mismatch"),
                         ("(bvsdiv x)", "two words"), ("(bvsdivo true true)", "two words"),
                         ("(bvurem x x x)", "two words"), ("(bvsmod x x)", "expected Bool")]:
        reject(query(4, "x", term), exports[0], reason)
    return count


def wide():
    # Compress the domain, keeping the arithmetic and result widths intact.
    for w in (65, 129, 257):
        high = 1 << (w-1)
        for op in WORDS + FLAGS:
            # The two selector bits choose between four operand pairs.
            xs = (high, high+3)
            ys = (-1, 0 if op != "bvmul" else 3)
            x, y = [f"(ite (= {name} #b0) {literal(a,w)} {literal(b,w)})"
                    for name, (a,b) in zip("xy", (xs,ys))]
            def expected(i, j):
                value = result(op, w, xs[i], ys[j] % (1 << w))
                return str(value).lower() if op in FLAGS else literal(value, w)
            rows = [f"(ite (= y #b0) {expected(i,0)} {expected(i,1)})" for i in range(2)]
            rhs = f"(ite (= x #b0) {rows[0]} {rows[1]})"
            yield query(1, "xy", f"(distinct ({op} {x} {y}) {rhs})")


def check_references(*solvers):
    check_interpreter(*solvers, cases=queries, sample_fn=samples, label="product and division")
    check_identities(solvers, identities, "product and division")
    check_identities(solvers, wide, "wide product and division")


def verify(program, export_queries, clauses):
    verify_relations(program, export_queries, clauses, label="product and division",
                     queries=queries, samples=samples, identities=identities, controls=controls)
    # Check large simplified exports one at a time to bound peak memory.
    for i, script in enumerate(wide(), 1):
        assert source(script, Diagram())[0] == 0
        text, = export_queries([program, "--strict-order", "--simplify"], script, [script])
        check(script, text)
    print(f"PASS {i} wide product and division translations --simplify")
