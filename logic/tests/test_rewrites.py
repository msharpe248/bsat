"""Small exhaustive oracles and near misses for optional word simplification."""
import argparse
from itertools import combinations, product
from pathlib import Path
import subprocess

from test_theories import run
from test_columns import columns
from test_divider import check as check_divider
from test_forced_shift import check as check_forced_shift
from test_gray import check as check_gray
from test_priority import check as check_priority
from test_equations import check as check_equations, cycles
from test_scaled import scaled
from test_neighbors import neighbors, example as neighbor_example
from test_shift_loop import shifts, split_cases
from test_routes import routes, carry_batches
from test_loop_rules import widened, signed_shifts
from test_guarded import guards, chains, examples
from test_counter_pairs import paired_counts, long_window
from test_control_cases import circuits, counters, large_counters
from test_product_bounds import product_checks
from test_word_rules import products, alternatives, registers
from test_extrema import check_identity, shared_checks, shared_program


def mask_graphs():
    # Exhaust every four-vertex graph and subset of mandatory nonempty
    # masks. Evaluate actual bit masks, including those with many bits set.
    pairs = list(combinations(range(4), 2))
    for width in (1, 2, 3):
        zero = f"(_ bv0 {width})"
        lines = ["(set-logic QF_BV)"] + [
            f"(declare-const v{i} (_ BitVec {width}))" for i in range(4)]
        answers = []
        for edges in range(64):
            selected = [pair for k, pair in enumerate(pairs) if edges & (1 << k)]
            # Record exactly the possible sets of nonempty vertices.
            possible = set()
            for masks in product(range(1 << width), repeat=4):
                if all(not (masks[i] & masks[j]) for i, j in selected):
                    possible.add(sum(1 << i for i, m in enumerate(masks) if m))
            exclusions = [f"(= {zero} (bvand v{i} v{j}))" for i, j in selected]
            for required in range(16):
                terms = [f"(distinct v{i} {zero})" for i in range(4) if required & (1 << i)]
                lines.append("(check-sat-assuming (" + " ".join(terms + exclusions) + "))")
                answers.append("sat" if any(p & required == required for p in possible) else "unsat")
        yield "\n".join(lines), answers


def disjoint():
    for width in (1, 2, 3, 4, 65):
        values = range(1 << width) if width < 65 else [0, 1, 1 << 64, (1 << 65) - 1]
        def bv(v):
            return f"(_ bv{v} {width})"
        pair = "(bvand x y)"
        zero = bv(0)
        lines = ["(set-logic QF_BV)", f"(declare-const x (_ BitVec {width}))",
                 f"(declare-const y (_ BitVec {width}))"]
        answers = []
        for x, y in product(values, repeat=2):
            pins = f"(= x {bv(x)}) (= y {bv(y)})"
            for test, holds in [
                (f"(= {pair} {zero})", (x & y) == 0),
                (f"(= {zero} {pair})", (x & y) == 0),
                (f"(distinct {pair} {zero})", x & y),
                (f"(or (= {pair} {zero}) (= x y))", (x & y) == 0 or x == y),
                (f"(= {pair} {bv(x & y)})", True),
                (f"(= (bvand x x) {zero})", not x),
            ]:
                lines.append(f"(check-sat-assuming ({pins} {test}))")
                answers.append("sat" if holds else "unsat")
        yield "\n".join(lines), answers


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


def ripple_equations():
    # Force a disagreement with arithmetic. Every link is necessary,
    # including the first carry of each stage of two's-complement subtraction.
    for w, subtract in product((2, 3, 4), (False, True)):
        names = ["x", "y", "result"]
        premises = []

        def stage(tag, x, y):
            s, c, d, z = [name + tag for name in ("s", "c", "d", "z")]
            names.extend((s, c, d, z))
            votes = f"(bvor (bvand {c} {y}) (bvor (bvand {x} {c}) (bvand {y} {x})))"
            premises.extend([f"(= (bvxor {c} (bvxor {y} {x})) {s})",
                             f"(= {votes} {d})",
                             f"(= ((_ extract {w-1} 1) {z}) ((_ extract {w-2} 0) {d}))",
                             f"(= ((_ extract 0 0) {z}) #b0)", f"(= {z} {c})"])
            return s

        other = stage("a", "(bvnot y)", f"(_ bv1 {w})") if subtract else "y"
        final = stage("b", "x", other)
        arithmetic = "(bvsub x y)" if subtract else "(bvadd y x)"
        premises.append(f"(= {arithmetic} result)")
        script = ["(set-logic QF_BV)(declare-const guard Bool)"]
        script.extend(f"(declare-const {v} (_ BitVec {w}))" for v in names)
        script.append(f"(assert (distinct {final} result))")
        expected = []

        def query(terms, answer):
            script.append("(check-sat-assuming (" + " ".join(terms) + "))")
            expected.append(answer)

        query(premises, "unsat")
        for i, term in enumerate(premises):
            rest = premises[:i] + premises[i+1:]
            query(rest, "sat")
            query(rest + [f"(or guard {term})"], "sat")
        if not subtract:
            # Incorrect majority, off-by-one slice, wrong base, wrong tie.
            for i, altered in [(1, premises[1].replace("(bvand y x)", "(bvand x cb)")),
                               (2, premises[2].replace(f"{w-2} 0", f"{w-1} 1")),
                               (3, premises[3].replace("#b0", "#b1")),
                               (4, "(= zb x)")]:
                query(premises[:i] + [altered] + premises[i+1:], "sat")
        else:
            query([t.replace(f"(_ bv1 {w})", f"(_ bv0 {w})") for t in premises], "sat")
        query(premises[::-1], "unsat")
        yield "".join(script), expected


def packed_products():
    # Prove the layout, then break a copy, an alignment, a link and a vote.
    # Each malformed circuit must still admit a counterexample.
    example = (Path(__file__).parents[1] / "examples/packed.smt2").read_text()
    question = "(check-sat-assuming ((distinct ((_ extract 1 0) total) (bvmul x y))))"
    prefix, _ = example.split(question)
    yield prefix + question, ["unsat"]
    for old, new in [("(concat x x)", "(concat x y)"),
                     ("((_ extract 1 1) y)", "((_ extract 0 0) y)"),
                     ("((_ extract 3 2) rows)", "((_ extract 2 1) rows)"),
                     ("#b0011", "#b0001"),
                     ("((_ extract 2 0) cout)", "((_ extract 3 1) cout)"),
                     ("(bvand lo hi)", "(bvand lo lo)")]:
        assert prefix.count(old) == 1
        yield prefix.replace(old, new) + question, ["sat"]

    # For a candidate factorization x*y+r, compare the actual divider
    # outputs with y and r, whether or not the division premises hold.
    script = [prefix, """(declare-const a (_ BitVec 2))(declare-const b (_ BitVec 2))
(declare-const r (_ BitVec 2))(declare-const z (_ BitVec 2))
(declare-const c (_ BitVec 2))(declare-const d (_ BitVec 2))
(define-const l (_ BitVec 2) ((_ extract 1 0) total))
(assert (= z (bvxor (bvxor l r) c)))
(assert (= d (bvor (bvor (bvand l r) (bvand l c)) (bvand r c))))
(assert (= ((_ extract 0 0) d) ((_ extract 1 1) c)))
(assert (= ((_ extract 0 0) c) #b0))"""]
    expected = []
    for x, y, r in product(range(4), repeat=3):
        z = (x*y + r) % 4
        for a, b in ((z, x), ((z+1) % 4, x), (z, (x+1) % 4)):
            fixed = " ".join(f"(= {v} #b{i:02b})" for v, i in zip("xyrab", (x, y, r, a, b)))
            q, rem = divmod(a, b) if b else (3, a)
            for op, name, correct in (("bvudiv", "y", q == y), ("bvurem", "r", rem == r)):
                script.append(f"(check-sat-assuming ({fixed} (distinct ({op} a b) {name})))")
                expected.append("unsat" if correct else "sat")
    yield "".join(script), expected


def padded_products():
    # Two merge levels, padded three-bit operands, full 16-bit result.
    def stage(a, b, tag, w):
        word = f"(_ BitVec {w})"
        x, y, c, d, z = [v + tag for v in "xycdz"]
        return f"""
(define-const {x} {word} {a})(define-const {y} {word} {b})
(declare-const {c} {word})(declare-const {d} {word})(declare-const {z} {word})
(assert (= {z} (bvxor (bvxor {x} {y}) {c})))
(assert (= {d} (bvor (bvor (bvand {x} {y}) (bvand {x} {c})) (bvand {y} {c}))))
(assert (= ((_ extract {w-1} 1) {c}) ((_ extract {w-2} 0) {d})))
(assert (= ((_ extract 0 0) {c}) #b0))"""

    prefix = """(set-logic QF_BV)
(declare-const x (_ BitVec 3))(declare-const y (_ BitVec 3))
(declare-const r (_ BitVec 3))
(define-const a (_ BitVec 4) (concat #b0 x))
(define-const b (_ BitVec 4) (concat #b0 y))
(define-const m (_ BitVec 16)
 (concat (concat ((_ repeat 4) ((_ extract 3 3) b)) ((_ repeat 4) ((_ extract 2 2) b)))
         (concat ((_ repeat 4) ((_ extract 1 1) b)) ((_ repeat 4) ((_ extract 0 0) b)))))
(define-const z0 (_ BitVec 16) (bvand ((_ repeat 4) a) m))"""
    for i, mask, shift in [(1, "0f0f", 3), (2, "00ff", 6)]:
        src = f"z{i-1}"
        prefix += stage(f"(bvand {src} #x{mask})",
                        f"(bvlshr (bvand {src} (bvnot #x{mask})) (_ bv{shift} 16))", str(i), 16)
    mul = "(check-sat-assuming ((distinct ((_ extract 2 0) z2) (bvmul x y))))"
    yield prefix + mul, ["unsat"]
    yield prefix.replace("(_ bv6 16)", "(_ bv5 16)") + mul, ["sat"]
    prefix += stage("((_ extract 2 0) z2)", "r", "3", 3)
    # 13*10 = 130, whose low six bits are 2. Dropping the padding
    # checks would treat 2 as 5*2 and claim 2/5 = 2 with remainder 0.
    query = """(check-sat-assuming ((= x #b101) (= y #b010) (= r #b000)
(= z3 #b010) (= ((_ extract 5 3) z2) #b000) (distinct (bvudiv z3 x) y) (distinct (bvurem z3 x) r)))"""
    yield prefix + query, ["unsat"]
    yield prefix.replace("(concat #b0 ", "(concat #b1 ") + query, ["sat"]


def top_bit_tests():
    for w in range(1, 6):
        word = f"(_ BitVec {w})"
        mask = (1 << w) - 1
        def bv(x):
            return f"(_ bv{x & mask} {w})"
        script = [f"""(set-logic QF_BV)(declare-const x {word})
(declare-const p Bool)(declare-const q Bool)
(define-const moved {word} (bvshl x {bv(1)}))
(define-const low {word} (bvlshr moved {bv(1)}))
(define-const diff {word} (bvsub x low))
(define-const next {word} (ite p x moved))
(define-const other {word} (ite q x (bvshl low {bv(1)})))"""]
        answers = []
        for x, p, q in product(range(1 << w), range(2), range(2)):
            clear = x & (mask >> 1)
            step = (x << 1) & mask
            sign = str(x == clear).lower()
            checks = [f"(= (= diff {bv(0)}) {sign})",
                      f"(= (= {bv(0)} (bvsub low x)) {sign})",
                      f"(= (= (bvadd (bvneg low) x) {bv(0)}) {sign})",
                      f"(= diff {bv(x-clear)})", f"(= next {bv(x if p else step)})",
                      f"(= other {bv(x if q else step)})"]
            for k in sorted({0, 1, 2 & mask, w}):
                value = (x << k & mask) >> k
                checks.append(f"(= (bvsub x (bvlshr (bvshl x {bv(k)}) {bv(k)})) {bv(x-value)})")
            fixed = f"(= x {bv(x)}) " + ("p" if p else "(not p)") + (" q" if q else " (not q)")
            correct = "(and " + " ".join(checks) + ")"
            for term in (correct, f"(not {correct})"):
                script.append(f"(check-sat-assuming ({fixed} {term}))")
            answers.extend(["sat", "unsat"])
        yield "".join(script), answers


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


def fills():
    for w in range(1, 7):
        n = 1 << w
        full = n - 1

        def bv(x):
            return f"(_ bv{x % n} {w})"

        # Include overlapping ranges, gaps, changed padding and a single
        # damaged wire. Check every intermediate, even after saturation.
        for mode in ("or", "and", "gap", "pad", "flip"):
            dual = mode in ("and", "pad")
            script = ["(set-logic QF_BV)", f"(declare-const x (_ BitVec {w}))"]
            values = [[x] for x in range(n)]
            prev = "x"
            for i, d in enumerate([1, 3 if mode == "gap" else 2, 1, w - 1]):
                d %= n
                shift = "bvashr" if dual and mode != "pad" else "bvlshr"
                rhs = f"({shift} {prev} {bv(d)})"
                flip = 2 if mode == "flip" and i == 1 and w > 1 else 0
                if flip:
                    rhs = f"(bvxor {rhs} {bv(flip)})"
                op = "bvand" if dual else "bvor"
                script.append(f"(define-const s{i} (_ BitVec {w}) ({op} {prev} {rhs}))")
                prev = f"s{i}"
                for row in values:
                    v = row[-1]
                    signed = v - n if shift == "bvashr" and v >= n // 2 else v
                    rhs_val = ((signed >> d) & full) ^ flip
                    row.append(v & rhs_val if dual else v | rhs_val)
            expr = f"(bvadd {bv(1)} (bvnot {prev}))" if dual else f"(bvadd {prev} {bv(1)})"
            script.append(f"(define-const y (_ BitVec {w}) {expr})")
            for x, row in enumerate(values):
                result = ((full ^ row[-1] if dual else row[-1]) + 1) % n
                terms = [f"(= s{i} {bv(v)})" for i, v in enumerate(row[1:])]
                terms += [f"(= y {bv(result)})", f"(distinct {bv(result+1)} y)"]
                test = "(and " + " ".join(terms) + ")"
                script.extend([f"(check-sat-assuming ((= x {bv(x)}) {test}))",
                               f"(check-sat-assuming ((= x {bv(x)}) (not {test})))"])
            yield "".join(script), ["sat", "unsat"] * n


def interval_program(w, dual, change=""):
    sort = f"(_ BitVec {w})"
    code = ["(set-logic QF_BV)"] + [f"(declare-const {v} {sort})" for v in "abcdxy"]
    u, v, left, right = "acbd" if dual else "bdac"
    op = "bvor" if dual else "bvand"
    full = (1 << w) - 1

    def test(p, q):
        if dual:
            p, q = q, p
        return f"(= #b1 ((_ extract {i} {i}) (bvand {p} (bvnot {q}))))"

    def step(p, bound, name):
        low = (1 << i) - 1
        keep = full ^ (2 * low + 1)
        suffix = (1 << i) if dual else low
        if change == "fill" and i == w - 1:
            suffix ^= low
        trial = f"(bvor (bvand {p} (_ bv{keep} {w})) (_ bv{suffix} {w}))"
        code.append(f"(define-const {name} {sort} {trial})")
        args = f"{bound} {name}" if dual else f"{name} {bound}"
        valid = f"(not (bvult {args}))"
        if change == "valid" and i == w - 1:
            valid = f"(not {valid})"
        return f"(ite {valid} {name} {p})"

    for i in reversed(range(w)):
        limit = right if change == "limit" and i == w - 2 else left
        a, b = step(u, limit, f"p{i}"), step(v, right, f"q{i}")
        g, h = test(u, v), test(v, u)
        if change == "guard" and i == w - 1:
            g = h
        code.append(f"(define-const u{i} {sort} (ite {g} {a} {u}))")
        code.append(f"(define-const v{i} {sort} (ite {g} {v} (ite {h} {b} {v})))")
        u, v = f"u{i}", f"v{i}"
    result, witness = f"({op} {u} {v})", f"({op} x y)"
    better = f"(bvult {witness} {result})" if dual else f"(bvult {result} {witness})"
    bounds = [f"(not (bvult {args}))" for args in ("x a", "b x", "y c", "d y")]
    return code, bounds, better, result


def intervals():
    for dual in (False, True):
        for w in range(1, 6):
            code, bounds, better, _ = interval_program(w, dual)
            yield "".join(code + ["(assert (and " + " ".join(bounds + [better]) + "))(check-sat)"]), ["unsat"]
        for change in ("guard", "valid", "fill", "limit"):
            code, bounds, better, _ = interval_program(3, dual, change)
            yield "".join(code + ["(assert (and " + " ".join(bounds + [better]) + "))(check-sat)"]), ["sat"]

        code, bounds, better, result = interval_program(3, dual)
        # Keep omitted bounds reachable but unasserted. A global replacement
        # of the comparison would incorrectly remove each counterexample.
        answers = []
        for j in range(4):
            terms = [f"(or true {b})" if i == j else b for i, b in enumerate(bounds)]
            code.append("(check-sat-assuming (" + " ".join(terms + [better]) + "))")
            answers.append("sat")
        ranges = [range(a, b+1) for a in range(8) for b in range(a, 8)]
        for xs, ys in product(ranges, repeat=2):
            optimum = (min(x | y for x in xs for y in ys) if dual else
                       max(x & y for x in xs for y in ys))
            pins = " ".join(f"(= {c} (_ bv{v} 3))" for c, v in
                            zip("abcd", (xs[0], xs[-1], ys[0], ys[-1])))
            code.append(f"(check-sat-assuming ({pins} (distinct {result} (_ bv{optimum} 3))))")
            answers.append("unsat")
        yield "".join(code), answers


def regressions(program):
    for body, error in [("((as const A) true)", "sort"), ("((as const A) #x00)", "sort"),
                        ("((as const A) #b1 #b1)", "arity"), ("((as const A))", "arity")]:
        run([program], "(set-logic QF_ABV)(define-sort A () (Array (_ BitVec 2) (_ BitVec 1)))"
            f"(declare-const a A)(assert (= a {body}))", [], error)
    script = (Path(__file__).parents[1] / "examples/constant-arrays.smt2").read_text()
    from test_models import execute, parse
    example = (Path(__file__).parents[1] / "examples/mask-bound.smt2").read_text()
    for flags in ([], ["--simplify"], ["--simplify", "--incremental"]):
        replies = parse(execute([program, *flags], example))
        assert replies[0] == "sat" and replies[2:4] == ["unsat", "sat"]
        assert [v for _, v in replies[1]] == ["#b01", "#b10", "#b00"]
        assert [v for _, v in replies[4]] == ["#b01", "#b10", "#b01"]
    masks = (Path(__file__).parents[1] / "examples/disjoint.smt2").read_text()
    for flags in ([], ["--simplify"], ["--simplify", "--incremental"]):
        replies = parse(execute([program, *flags], masks))
        assert replies[0] == "sat" and replies[2:4] == ["unsat", "sat"]
        assert [v for _, v in replies[1]] == ["#b0101", "#b1010", "#b0000"]
        assert replies[4][0][1] == "#b0001"
    single = masks.split("(assert (= x #x5))")[0] + "(check-sat)"
    assert execute([program, "--simplify", "--cnf-stats"], single).strip() == "variables 9 clauses 7"
    path = (Path(__file__).parents[1] / "examples/mask-model.smt2").read_text()
    for flags in ([], ["--simplify"], ["--simplify", "--incremental"]):
        replies = parse(execute([program, *flags], path))
        assert replies[::2] == ["sat", "sat", "unsat"] and replies[-1] == "sat"
        for i in (1, 3):
            a, d, b, c = [int(v[2:], 2) for _, v in replies[i]]
            assert all((a, b, c, d)) and not (a & b or c & d)
            if i == 3:
                assert not (b & c)

    # Force the first available position across the 64-bit limb boundary.
    wide = ["(set-logic QF_BV)", "(set-option :produce-models true)"]
    for i in range(65):
        wide.extend([f"(declare-const x{i} (_ BitVec 65))", f"(assert (distinct x{i} (_ bv0 65)))"])
        for j in range(i):
            wide.append(f"(assert (= (bvand x{i} x{j}) (_ bv0 65)))")
    wide.extend(["(check-sat)", "(get-value (x64))"])
    reply = parse(execute([program, "--simplify"], "\n".join(wide)))
    assert reply == ["sat", [["x64", "#b1" + "0" * 64]]]
    replies = parse(execute([program, "--incremental", "--simplify"], script))
    assert replies[0] == "sat" and replies[3:5] == ["unsat", "sat"]
    assert [v for _, v in replies[2]] == ["#b11111111", "false"]
    assert replies[-1][0][1] == "true"

    script = (Path(__file__).parents[1] / "examples/directional.smt2").read_text()
    for flags in ([], ["--simplify"], ["--simplify", "--incremental"]):
        replies = parse(execute([program, *flags], script))
        assert replies[:2] == ["unsat", "sat"] and replies[3] == "sat"
        assert [v for _, v in replies[2]] == ["#b100", "#b011", "#b100", "#b011", "#b111"]
        assert [v for _, v in replies[4]] == ["#b011", "#b100", "#b011", "#b100", "#b111"]

    script = (Path(__file__).parents[1] / "examples/shift-loop.smt2").read_text()
    for flags in ([], ["--simplify"], ["--simplify", "--incremental"]):
        run([program, *flags], script, ["unsat", "sat"])

    script = (Path(__file__).parents[1] / "examples/split-shift.smt2").read_text()
    for flags in ([], ["--simplify"], ["--simplify", "--incremental"]):
        run([program, *flags], script, ["unsat", "sat", "unsat"])

    script = (Path(__file__).parents[1] / "examples/guarded-product.smt2").read_text()
    result = subprocess.run([program, "--simplify", "--profile"], input=script, text=True,
                            capture_output=True, timeout=10, check=True)
    assert result.stdout.split() == ["unsat", "sat"]
    assert " conflicts 0 decisions 0 propagations 0" in result.stderr.splitlines()[0]

    # Ensure positive examples actually reach the guarded consequence.
    for code, bounds, better, _ in [interval_program(5, False), interval_program(5, True),
                                   *(shared_program(5, op) for op in ("or", "xor", "dual", "combined"))]:
        script = "".join(code + ["(assert (and " + " ".join(bounds + [better]) + "))(check-sat)"])
        result = subprocess.run([program, "--simplify", "--profile"], input=script, text=True,
                                capture_output=True, timeout=10, check=True)
        assert result.stdout.strip() == "unsat" and " decisions 0 " in result.stderr

    script = (Path(__file__).parents[1] / "examples/interval.smt2").read_text()
    for flags in ([], ["--simplify"], ["--simplify", "--incremental"]):
        replies = parse(execute([program, *flags], script))
        assert replies[:2] == ["unsat", "sat"] and replies[3] == "sat"
        assert [v for _, v in replies[2]] == ["#b10", "#b01", "#b01", "#b01", "#b01"]
        assert [v for _, v in replies[4]] == ["#b10", "#b10", "#b01", "#b10"]

    script = (Path(__file__).parents[1] / "examples/round-up.smt2").read_text()
    for flags in ([], ["--simplify"], ["--simplify", "--incremental"]):
        replies = parse(execute([program, *flags], script))
        assert replies[:2] == ["unsat", "sat"] and replies[3] == "sat"
        assert [v for _, v in replies[2]] == ["#b0101", "#b0100", "#b0110", "#b0111", "#b1000"]
        assert [v for _, v in replies[4]] == ["#b1001", "#b1000", "#b1100", "#b1111", "#b0000"]

    script = (Path(__file__).parents[1] / "examples/top-bit.smt2").read_text()
    for flags in ([], ["--simplify"], ["--simplify", "--incremental"]):
        replies = parse(execute([program, *flags], script))
        assert replies[:3] == ["unsat", "unsat", "sat"]
        assert [v for _, v in replies[3]] == ["#b1011", "#b0011", "#b1000", "#b0001", "#b0110", "#b0110"]

    script = (Path(__file__).parents[1] / "examples/packed.smt2").read_text()
    for flags in ([], ["--simplify"], ["--simplify", "--incremental"]):
        replies = parse(execute([program, *flags], script))
        assert replies[:2] == ["unsat", "sat"]
        assert [v for _, v in replies[2]] == ["#b1111", "#b0011", "#b0110", "#b1001", "#b01"]

    script = (Path(__file__).parents[1] / "examples/ripple.smt2").read_text()
    for flags in ([], ["--simplify"], ["--simplify", "--incremental"]):
        replies = parse(execute([program, *flags], script))
        assert replies[0] == replies[-1] == "sat" and replies[2:4] == ["unsat", "sat"]
        assert [v for _, v in replies[1]] == ["#b1111", "#b0111", "#b1001", "#b1000"]
        assert [v for _, v in replies[4]] == ["#b1110", "#b0111", "#b1000", "#b1000"]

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
    check_identity()
    regressions(args.program)
    examples(args.program)
    neighbor_example(args.program)
    long_window(args.program)
    check_priority(args.program)
    check_gray(args.program)
    check_divider(args.program)
    check_forced_shift(args.program)
    check_equations(args.program)
    run([args.program, "--simplify"], *cycles())
    for name in ("word-choices", "product-bound", "control-split", "widened-division",
                 "guarded-product", "search", "counter-pairs", "watched-register", "named-values"):
        script = (Path(__file__).parents[1] / f"examples/{name}.smt2").read_text()
        for flags in ([], ["--simplify"], ["--simplify", "--incremental"]):
            run([args.program, *flags], script, ["unsat", "sat"])
    scripts, expected = zip(*[*routes(), *carry_batches(), *circuits(), *counters(), *large_counters(), *paired_counts(),
                              *product_checks(), *products(), *alternatives(), *registers(), *mask_graphs(), *disjoint(), *powers(), *division(), *conditionals(), *named_arithmetic(),
                              *memories(), *sliced_networks(), *carries(), *ripple_equations(),
                              *packed_products(), *padded_products(), *top_bit_tests(), *fills(), *intervals(), *shared_checks(),
                              *shifts(), *split_cases(), *widened(), *signed_shifts(), *guards(), *chains(), *columns(args.program), *scaled(), *neighbors()])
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
