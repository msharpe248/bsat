"""Independent division arithmetic and symbolic signed-shift sweeps."""
from itertools import product


def widened():
    # Compare the entire packed result, including the high quotient bits.
    for k, width in ((1, 2), (2, 5), (3, 4), (4, 8), (8, 32)):
        n, modulus = 1 << k, 1 << width
        values = range(n) if k < 8 else (0, 1, 127, 128, 129, 255)
        script = ["(set-logic QF_BV)", f"(declare-const a (_ BitVec {k}))",
                  f"(declare-const b (_ BitVec {k}))"]
        answers = []
        for a, b in product(values, repeat=2):
            pins = f"(= a (_ bv{a} {k})) (= b (_ bv{b} {k}))"
            tests = []
            for signed in (False, True):
                x, y = (v-n if signed and v >= n//2 else v for v in (a, b))
                q = abs(x) // abs(y) if y else -1
                if (x < 0) != (y < 0):
                    q = -q
                r = x - y*q
                extend = "sign_extend" if signed else "zero_extend"
                args = " ".join(f"((_ {extend} {width-k}) {v})" for v in "ab")
                for op, result in (("div", q), ("rem", r)):
                    name = ("bvs" if signed else "bvu") + op
                    tests.append(f"(= ({name} {args}) (_ bv{result % modulus} {width}))")
            ok = "(and " + " ".join(tests) + ")"
            for check in (ok, f"(not {ok})"):
                script.append(f"(check-sat-assuming ({pins} {check}))")
            answers += ["sat", "unsat"]
        yield "\n".join(script), answers

    # Exercise both reductions in one divider. Skip four common high
    # zeros, then use the two-bit divisor to narrow the remainder.
    script = ["""(set-logic QF_BV)
(declare-const a (_ BitVec 4))
(declare-const b (_ BitVec 2))
(define-const x (_ BitVec 8) ((_ zero_extend 4) a))
(define-const y (_ BitVec 8) ((_ zero_extend 6) b))
(define-const smaller Bool (bvult (bvlshr (bvmul x y) y) x))"""]
    answers = []
    for a, b in product(range(16), range(4)):
        q, r = divmod(a, b) if b else (255, a)
        less = "smaller" if (a*b >> b) < a else "(not smaller)"
        pins = f"(= a (_ bv{a} 4)) (= b (_ bv{b} 2))"
        ok = f"(and {less} (= (bvudiv x y) (_ bv{q} 8)) (= (bvurem x y) (_ bv{r} 8)))"
        for check in (ok, f"(not {ok})"):
            script.append(f"(check-sat-assuming ({pins} {check}))")
        answers += ["sat", "unsat"]
    yield "\n".join(script), answers

    # The controlling bit must really be the sign, and the negated word
    # must match the fallback. Both near misses have a high one bit.
    yield """(set-logic QF_BV)
(declare-const a (_ BitVec 4))
(define-const x (_ BitVec 8) ((_ sign_extend 4) a))
(assert (= a #xf))
(check-sat-assuming ((= (ite (= a #x1) (bvneg x) x) #xff)))
(check-sat-assuming ((= (ite (bvslt x #x00) (bvneg #x02) x) #xfe)))""", ["sat", "sat"]


def signed_shifts():
    # k=1 must copy the sign. The incorrect version drops it. The only
    # witness can be placed at either count and either sign.
    for eq in ("(= delta #x00)", "(= #x00 delta)"):
        lines = [f"""(set-logic QF_BV)
(declare-const x (_ BitVec 8))
(declare-const k (_ BitVec 8))
(define-const low (_ BitVec 8) (bvlshr (bvshl x #x01) #x01))
(define-const delta (_ BitVec 8) (bvsub x low))
(define-const sign (_ BitVec 8) (ite {eq} delta #x80))
(define-const direct (_ BitVec 8) (bvashr x (bvand k #x03)))
(define-const copy (_ BitVec 8) (bvor sign (bvlshr x #x01)))
(define-const result (_ BitVec 8) (ite (= k #x00) x copy))
(assert (bvsle #x00 k))
(push 1)
(assert (bvsle k #x01))
(check-sat-assuming ((distinct direct result)))"""]
        answers = ["unsat"]
        for count, value in product(range(3), (0, 1, 127, 128, 255)):
            bad = f"(and (= k (_ bv{count} 8)) (= x (_ bv{value} 8)))"
            lines.append(f"(check-sat-assuming ((distinct direct (ite {bad} (bvnot result) result))))")
            answers.append("sat" if count < 2 else "unsat")
        lines += ["(check-sat-assuming ((= k #x01) (distinct direct (bvlshr x #x01))))",
                  "(pop 1)", "(check-sat-assuming ((= k #x02) (distinct direct result)))",
                  "(check-sat-assuming ((= k #x00) (distinct direct result)))"]
        yield "\n".join(lines), answers + ["sat", "sat", "unsat"]
