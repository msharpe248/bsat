"""Small independent oracles for products, alternative equations and resets."""
from itertools import product


def products():
    for w in (1, 2, 3):
        n = 1 << w
        lines = ["(set-logic QF_BV)"] + [f"(declare-const {v} (_ BitVec {w}))" for v in "xy"]
        answers = []
        for x, y in product(range(n), repeat=2):
            pins = f"(= x (_ bv{x} {w})) (= y (_ bv{y} {w}))"
            tests = [
                ("(bvshl (bvmul x (bvmul x y)) y)", "(bvmul x (bvmul x (bvshl y y)))", True),
                ("(bvshl x y)", "(bvshl y x)", (x << y) % n == (y << x) % n),
                ("(bvmul x (bvmul x y))", "(bvmul x (bvmul y y))", (x*x*y - x*y*y) % n == 0),
                ("(bvlshr (bvmul x y) y)", "(bvmul x (bvlshr y y))",
                 (x*y % n) >> y == x * (y >> y) % n),
                ("(bvor x (bvmul y (bvneg y)))", "(bvor x (bvneg (bvmul y y)))", True),
                ("(bvmul x (bvneg y))", "(bvmul y x)", 2*x*y % n == 0),
                ("(bvshl x (bvmul y x))", "(bvshl x (bvmul x y))", True),
            ]
            for a, b, equal in tests:
                lines.append(f"(check-sat-assuming ({pins} (distinct {a} {b})))")
                answers.append("unsat" if equal else "sat")
        yield "\n".join(lines), answers


def alternatives():
    # Each branch can force x or y to match z, or to match its complement.
    # Exhaust the three bits, both branches and every required mismatch.
    lines = ["(set-logic QF_BV)"] + [f"(declare-const {v} (_ BitVec 1))" for v in "xyzp"]
    answers = []
    for a, b in product(range(4), repeat=2):
        def branch(k):
            v = "xy"[k // 2]
            target = "z" if k % 2 == 0 else "(bvnot z)"
            return f"(and (= p {v}) (= p {target}))"
        for mask in range(8):
            terms = ["(distinct x z)", "(distinct y z)", "(or (distinct x z) (distinct y z))"]
            needed = " ".join(t for i, t in enumerate(terms) if mask & (1 << i))
            lines.append(f"(check-sat-assuming ({needed} (or {branch(a)} {branch(b)})))")
            def possible(x, y, z):
                holds = [x != z, y != z, x != z or y != z]
                return all(h or not mask & (1 << i) for i, h in enumerate(holds)) and any(
                    (x, y)[k // 2] == (z ^ (k % 2)) for k in (a, b))
            answers.append("sat" if any(possible(*v) for v in product(range(2), repeat=3)) else "unsat")
    yield "\n".join(lines), answers


def registers():
    # Simulate every initial pair and every control sequence. Mutate the
    # reset value, guard, injectivity, tap and initial disequality separately.
    for tap, reset, other, different, kind in product(range(3), range(2), range(2), range(2),
                                                       ("shift", "copy", "mixed")):
        lines = ["(set-logic QF_BV)"] + [f"(declare-const {v} Bool)" for v in "rst"]
        lines += [f"(declare-const {v}{i} (_ BitVec 3))" for v in "xy" for i in range(3)]
        for v, k, value, guard in (("x", 0, 0, "r"), ("y", tap, reset, "t" if other else "r")):
            for i, g in enumerate((guard, "s")):
                src, dst = f"{v}{i}", f"{v}{i+1}"
                f = f"(concat ((_ extract 1 0) {src}) (bvxor ((_ extract 2 2) {src}) ((_ extract {k} {k}) {src})))"
                if kind == "copy" or (kind == "mixed" and v == "y"):
                    f = src
                lines.append(f"(assert (ite {g} (= {dst} (_ bv{value} 3)) (= {dst} {f})))")
        if different:
            lines.append("(assert (distinct x0 y0))")
        lines += ["(assert (= (= x2 y2) (and (not r) (not s))))", "(check-sat)"]
        def update(x, k, copy):
            return x if copy else (2*x % 8) | (((x >> 2) ^ (x >> k)) & 1)
        def possible(x, y, r, s, t):
            if different and x == y:
                return False
            for a, b in ((r, t if other else r), (s, s)):
                x = 0 if a else update(x, 0, kind == "copy")
                y = reset if b else update(y, tap, kind != "shift")
            return (x == y) == (not r and not s)
        inputs = product(range(8), range(8), range(2), range(2), range(2))
        yield "\n".join(lines), ["sat" if any(possible(*v) for v in inputs) else "unsat"]
