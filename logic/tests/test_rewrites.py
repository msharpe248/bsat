"""Small exhaustive oracles and near misses for optional word simplification."""
import argparse
from itertools import product
from pathlib import Path

from test_theories import run


def powers():
    # Omit each premise in turn and in combination. In particular, a zero
    # or an overlapping addend defeats the two-set-bits conclusion.
    for width in (1, 3, 5):
        n = 1 << width
        zero, one = f"(_ bv0 {width})", f"(_ bv1 {width})"
        declarations = "".join(f"(declare-const {v} (_ BitVec {width}))" for v in "xyz")
        def sparse(v):
            return f"(= (bvand (bvsub {v} {one}) {v}) {zero})"
        conditions = [sparse("x"), sparse("y"), sparse("z"), f"(distinct x {zero})",
                      f"(distinct {zero} y)", "(distinct y x)"]
        possible = set()
        for x, y in product(range(n), repeat=2):
            z = (x + y) % n
            bits = [v & (v-1) == 0 for v in (x, y, z)] + [x != 0, y != 0, x != y]
            possible.add(sum(1 << i for i, b in enumerate(bits) if b))
        checks = []
        expected = []
        for mask in range(64):
            terms = [t if mask & (1 << i) else f"(or true {t})" for i, t in enumerate(conditions)]
            checks.append("(check-sat-assuming (" + " ".join(terms) + "))")
            expected.append("sat" if any(bits & mask == mask for bits in possible) else "unsat")
        yield f"(set-logic QF_BV){declarations}(assert (= (bvadd y x) z))" + "".join(checks), expected


def division():
    for width in (1, 2, 3):
        n = 1 << width
        script = [f"""(set-logic QF_BV)
(declare-const x (_ BitVec {width}))(declare-const y (_ BitVec {width}))"""]
        expected = []
        for a, b in product(range(n), repeat=2):
            pin = f"(= x (_ bv{a} {width})) (= y (_ bv{b} {width}))"
            checks = [("(= (bvurem x y) y)", a == b == 0),
                      ("(= y (bvurem x y))", a == b == 0)]
            for op in ("bvudiv", "bvurem"):
                def result(v, w, size):
                    if op == "bvurem":
                        return v % w if w else v
                    return v // w if w else size-1
                base = result(a, b, n)
                for top, divisor in product((0, 1), ("x", "y")):
                    value = result(a+top*n, a if divisor == "x" else b, 2*n) % n
                    ext = f"({op} (concat #b{top} x) ((_ zero_extend 1) {divisor}))"
                    eq = f"(= ({op} x y) ((_ extract {width-1} 0) {ext}))"
                    checks.append((eq, base == value))
            for condition, holds in checks:
                # With inputs pinned, the opposite result must be impossible.
                opposite = f"(not {condition})" if holds else condition
                script.append(f"(check-sat-assuming ({pin} {opposite}))")
                expected.append("unsat")
            script.append(f"(check-sat-assuming ({pin}))")
            expected.append("sat")
        yield "".join(script), expected


def conditionals():
    script = """(set-logic QF_BV)
(declare-const p Bool)(declare-const q Bool)
(declare-const x (_ BitVec 4))(declare-const y (_ BitVec 4))
(define-const v (_ BitVec 4) (ite (xor p q) (bvneg (bvudiv (ite p y x) x))
                                           (bvudiv (ite p y x) x)))"""
    expected = []
    for bad in range(-1, 4):
        cases = ["(bvudiv x x)", "(bvneg (bvudiv x x))", "(bvneg (bvudiv y x))", "(bvudiv y x)"]
        if bad != -1:
            cases[bad] = f"(bvnot {cases[bad]})"
        other = f"(ite p (ite q {cases[3]} {cases[2]}) (ite q {cases[1]} {cases[0]}))"
        script += f"(check-sat-assuming ((distinct v {other})))"
        expected.append("sat" if bad != -1 else "unsat")
    yield script, expected


def named_arithmetic():
    example = Path(__file__).parents[1] / "examples/named-products.smt2"
    yield example.read_text(), ["unsat", "sat", "unsat", "sat"]
    # Only the complete conjunction forces the equality. Make omitted
    # equations reachable under a disjunction to catch unsound collection.
    for width in (1, 2, 4):
        prefix = "(set-logic QF_BV)(declare-const free Bool)" + "".join(
            f"(declare-const {v} (_ BitVec {width}))" for v in "xyzabcpq")
        for equations in [
            ["(= a (bvmul x y))", "(= (bvmul z a) p)",
             "(= b (bvmul x z))", "(= q (bvmul y b))"],
            ["(= a (bvadd x y))", "(= (bvadd z a) p)",
             "(= b (bvadd x z))", "(= q (bvadd y b))"],
            ["(= a (bvmul x y))", "(= (bvmul z y) b)", "(= p (bvadd b a))",
             "(= c (bvadd x z))", "(= q (bvmul c y))"],
        ]:
            full = (1 << len(equations)) - 1
            script, answers = [prefix, "(assert (distinct p q))"], []
            for mask in [full, *range(full + 1)]:
                terms = [eq if mask & (1 << i) else f"(or free {eq})"
                         for i, eq in enumerate(equations)]
                script.append("(check-sat-assuming (" + " ".join(terms) + "))")
                answers.append("unsat" if mask == full else "sat")
            yield "".join(script), answers
        # Cyclic equations are constraints, not recursive definitions.
        # The two products also differ in the multiplicity of x.
        yield prefix + """
(assert (= a (bvmul x x)))(assert (= p (bvmul a y)))
(assert (= b (bvmul y y)))(assert (= q (bvmul x b)))
(push 1)(assert (= x (bvadd x z)))(assert (= z (bvadd z z)))
(check-sat)(pop 1)(check-sat-assuming ((distinct p q)))
(push 1)(assert (= q (bvmul y a)))(assert (distinct p q))
(check-sat)(pop 1)(check-sat)""", ["sat", "unsat" if width == 1 else "sat", "unsat", "sat"]


def memories():
    for width in (1, 2):
        cells = 1 << width
        scripts = [f"""(set-logic QF_ABV)
(define-sort A () (Array (_ BitVec {width}) (_ BitVec 1)))
(define-const z A ((as const A) #b0))(define-const u A ((as const A) #b1))
(declare-const a A)(assert (= a u))"""]
        expected = []
        # Cover the entire finite domain or deliberately repeat addresses.
        for addresses in product(range(cells), repeat=cells):
            word = "z"
            for i in addresses:
                word = f"(store {word} (_ bv{i} {width}) #b1)"
            scripts.append(f"(check-sat-assuming ((= a {word})))")
            expected.append("sat" if len(set(addresses)) == cells else "unsat")
        yield "".join(scripts), expected
    yield """(set-logic QF_ABV)
(define-sort A () (Array (_ BitVec 1) (_ BitVec 4)))
(declare-const p Bool)(declare-const x (_ BitVec 1))(declare-const y (_ BitVec 1))
(define-const a A ((as const A) #xf))(define-const b A ((as const A) #x0))
(define-const c A (store (store (ite p a b) x #xf) y #xf))
(assert (= a c))(check-sat-assuming ((not p) (= x y)))
(check-sat-assuming ((not p) (distinct x y)))(check-sat-assuming (p (= x y)))""", [
        "unsat", "sat", "sat"]


def carries():
    # Force equal, complementary and constant inputs to the carry and
    # borrow gates. Signed comparisons reverse the top-bit order.
    for w in (1, 2, 3, 5):
        n = 1 << w
        def bv(x):
            return f"(_ bv{x % n} {w})"
        def signed(x):
            return x if x < n // 2 else x - n
        script = [f"(set-logic QF_BV)(declare-const x (_ BitVec {w}))"]
        answers = []
        for x in range(n):
            for term, y in (("x", x), ("(bvnot x)", n-1-x), (bv(0), 0),
                            (bv(-1), n-1), (bv(1), 1)):
                lower = f"(bvult x {term})"
                signed_less = f"(bvslt {term} x)"
                tests = [f"(= (bvadd x {term}) {bv(x+y)})",
                         f"(= (bvsub {term} x) {bv(y-x)})",
                         f"(= (bvsub x {term}) {bv(x-y)})",
                         f"(= (ite {lower} x {term}) {bv(min(x,y))})",
                         f"(= (ite {signed_less} {term} x) {bv(min(signed(x), signed(y)))})",
                         f"(= (ite {lower} false true) {str(x >= y).lower()})"]
                match = "(and " + " ".join(tests) + ")"
                for check in (match, f"(not {match})"):
                    script.append(f"(check-sat-assuming ((= x {bv(x)}) {check}))")
                answers.extend(["sat", "unsat"])
        yield "".join(script), answers


def sliced_networks():
    # Assert one control bit through a signed chain, including at width 1.
    # The order of the two masked arms alternates across widths.
    for w in range(1, 6):
        n = 1 << w
        word = f"(_ BitVec {w})"
        sign = n // 2
        def bv(x):
            return f"(_ bv{x % n} {w})"
        def signed(x):
            return x if x < sign else x - n
        arms = ["(bvand x m)", "(bvand (bvnot m) d)"]
        if w % 2:
            arms.reverse()
        script = [f"""(set-logic QF_BV)
(declare-const x {word})(declare-const d {word})(declare-const m {word})
(declare-const aux (_ BitVec 2))
(assert (= ((_ extract 0 0) aux) (bvnot ((_ extract 0 0) d))))"""]
        for i in range(w):
            script.append(f"(assert (= ((_ extract {i} {i}) m) (bvnot ((_ extract 0 0) aux))))")
        script.append(f"(define-const mux {word} (bvor {' '.join(arms)}))")
        answers = []
        distances = range(n) if w <= 4 else (0, 1, w - 1, w, w + 1, sign, n - 1)
        for x, d in product(range(n), distances):
            inputs = f"(= x {bv(x)}) (= d {bv(d)})"
            tests = [f"(= (bvshl x d) {bv(x << d)})", f"(= (bvlshr x d) {bv(x >> d)})",
                     f"(= (bvashr x d) {bv(signed(x) >> d)})", f"(= mux {bv(x if d & 1 else d)})",
                     f"(= (bvult x d) {str(x < d).lower()})",
                     f"(= (bvslt x d) {str(signed(x) < signed(d)).lower()})"]
            correct = "(and " + " ".join(tests) + ")"
            for term in (correct, f"(not {correct})"):
                script.append(f"(check-sat-assuming ({inputs} {term}))")
            answers.extend(["sat", "unsat"])
        yield "".join(script), answers

    # A conditional equality cannot substitute the missing control bit.
    # Keep the other two asserted so slice sharing stays eligible.
    example = (Path(__file__).parents[1] / "examples/sliced-shift.smt2").read_text()
    prefix, rest = example.split("(push 1)")
    premise = "(= ((_ extract 2 2) m) ((_ extract 0 0) d))"
    assert f"(assert {premise})" in rest
    # The upper bit of the second mask now has the wrong polarity.
    # Shifting by zero must expose the missing bit of x.
    altered = prefix.replace("(bvnot m)", "(bvxor m #b011)")
    assert altered != prefix
    yield altered + f"""(assert {premise})
(check-sat-assuming ((= d #b000) (= x #b100)))
(check-sat-assuming ((= d #b000) (= x #b010)))""", ["sat", "unsat"]
    for guard in [f"(or p {premise})", f"(ite p true {premise})", f"(not {premise})"]:
        yield prefix + f"""(declare-const p Bool)(assert {guard})
(check-sat-assuming (p))(check-sat-assuming ((not p)))(check-sat)
(push 1)(assert (= m #b111))(assert (= ((_ extract 2 2) m) #b0))
(check-sat)(pop 1)(check-sat)""", [
            "sat", "sat" if guard.startswith("(not") else "unsat", "sat", "unsat", "sat"]


def reduced_words():
    # A dense constant multiplier passes the large-network threshold in
    # preflight, then folds to zero. Keep the truth table itself tiny.
    script = [f"""(set-logic QF_BV)
(assert (= (bvmul #x{'f'*56} (_ bv0 224)) (_ bv0 224)))
(declare-const x (_ BitVec 3))(declare-const y (_ BitVec 3))
(declare-const p Bool)(declare-const q Bool)
(define-const shared (_ BitVec 3) (ite q x y))
(define-const delta (_ BitVec 3) (bvsub x y))
(define-const wide (_ BitVec 65) (ite p (_ bv18446744073709551616 65) (_ bv0 65)))
(define-const counter (_ BitVec 65) (ite q (_ bv4294967294 65) (_ bv0 65)))"""]
    answers = []
    def bv(v, width=3):
        return f"(_ bv{v % (1 << width)} {width})"
    for a, b, p, q in product((0, 1, 4, 7), (0, 1, 4, 7), range(2), range(2)):
        fixed = f"(= x {bv(a)}) (= y {bv(b)}) " + ("p" if p else "(not p)") + (
            " q" if q else " (not q)")
        same = str(a == b).lower()
        checks = [f"(= (= delta #b000) {same})", f"(= delta {bv(a-b)})",
                  f"(= (= #b000 (bvsub y x)) {same})",
                  f"(= (= (bvadd x (bvneg y)) #b000) {same})",
                  f"(= (= #b000 (bvadd (bvneg x) y)) {same})",
                  f"(= (ite p shared y) {bv(a if p and q else b)})",
                  f"(= shared {bv(a if q else b)})",
                  f"(= (ite p (ite q y (ite p x y)) y) {bv(a if p and not q else b)})",
                  f"(= (bvadd (ite p #b111 #b010) #b001) {bv(0 if p else 3)})",
                  "(= (bvadd (ite p #b000 #b000) #b000) #b000)",
                  f"(= (bvadd counter (_ bv3 65)) {bv(4294967294*q + 3, 65)})",
                  f"(= (bvadd wide (_ bv1 65)) {bv((p << 64) + 1, 65)})"]
        correct = "(and " + " ".join(checks) + ")"
        for term in (correct, f"(not {correct})"):
            script.append(f"(check-sat-assuming ({fixed} {term}))")
        answers.extend(["sat", "unsat"])
    return "".join(script), answers


def regressions(program):
    for body, error in [("((as const A) true)", "sort"), ("((as const A) #x00)", "sort"),
                        ("((as const A) #b1 #b1)", "arity"), ("((as const A))", "arity")]:
        run([program], "(set-logic QF_ABV)(define-sort A () (Array (_ BitVec 2) (_ BitVec 1)))"
            f"(declare-const a A)(assert (= a {body}))", [], error)
    script = (Path(__file__).parents[1] / "examples/constant-arrays.smt2").read_text()
    from test_models import execute, parse
    replies = parse(execute([program, "--incremental", "--simplify"], script))
    assert replies[0] == "sat" and replies[3:5] == ["unsat", "sat"]
    assert [v for _, v in replies[2]] == ["#b11111111", "false"]
    assert replies[-1][0][1] == "true"

    script = (Path(__file__).parents[1] / "examples/word-memory.smt2").read_text()
    for flags in ([], ["--simplify"], ["--simplify", "--incremental"]):
        replies = parse(execute([program, *flags], script))
        assert replies[0] == "sat" and replies[2:] == ["unsat", "sat"]
        assert [v for _, v in replies[1]] == ["true", "false", "#b0011", "#b1110"]
    stats = execute([program, "--simplify", "--cnf-stats"], script.split("(get-value")[0])
    assert int(stats.split()[3]) < 150000

    script = (Path(__file__).parents[1] / "examples/majority.smt2").read_text()
    for flags in ([], ["--simplify"], ["--simplify", "--incremental"]):
        replies = parse(execute([program, *flags], script))
        assert replies[:2] == ["unsat", "sat"] and replies[3:5] == ["unsat", "sat"]
        assert [v for _, v in replies[2]] == ["#b0", "#b1", "#b1", "#b10"]
        assert [v for _, v in replies[5]] == ["#b1", "#b1", "#b0", "#b10"]

    script = (Path(__file__).parents[1] / "examples/sliced-shift.smt2").read_text()
    for flags in ([], ["--simplify"], ["--simplify", "--incremental"]):
        replies = parse(execute([program, *flags], script))
        assert replies[:2] == ["unsat", "sat"] and replies[4:] == ["unsat", "sat"]
        assert [v for _, v in replies[3]] == ["#b011", "#b000", "#b100"]
        assert {row[1]: row[-1] for row in replies[2]} == {
            "x": "#b010", "d": "#b001", "m": "#b011"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program")
    parser.add_argument("--z3", action="store_true")
    args = parser.parse_args()
    regressions(args.program)
    scripts, expected = zip(*[*powers(), *division(), *conditionals(), *named_arithmetic(),
                              *memories(), *sliced_networks(), *carries()])
    text = "\n(reset)\n".join(scripts)
    answers = [a for group in expected for a in group]
    for flags in ([], ["--simplify"], ["--simplify", "--incremental"]):
        run([args.program, *flags], text, answers)
    large, extra = reduced_words()
    for flags in (["--simplify"], ["--simplify", "--incremental"]):
        run([args.program, *flags], large, extra)
    if args.z3:
        run(["z3", "-in"], large, extra)
        run(["z3", "-in"], text.replace("QF_ABV", "ALL"), answers)
    print(f"PASS {len(answers)} queries in three modes and {len(extra)} large-network queries in two")
