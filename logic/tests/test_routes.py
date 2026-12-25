"""Small oracles for guarded symbolic bindings and both carry policies."""
from itertools import product


def routes():
    # The right side changes with tag. An inactive or merely possible
    # route must not bind x, even when the consequent is shared.
    for reverse in (False, True):
        lines = ["""(set-logic QF_BV)
(declare-const tag (_ BitVec 4))
(declare-const next (_ BitVec 4))
(declare-const x (_ BitVec 4))
(declare-const y (_ BitVec 4))
(declare-const z (_ BitVec 4))
(define-const enabled Bool (= next #x0))
(define-const src (_ BitVec 4) (ite enabled x y))
(define-const same Bool (= (bvmul src y) (bvmul y z)))"""]
        lines.append("(assert (= (bvadd tag #x1) next))" if reverse else "(assert (= next (bvadd tag #x1)))")
        lines.append("(assert (=> enabled (= z x)))")
        answers = []
        for tag, y in product(range(16), repeat=2):
            pins = f"(= tag (_ bv{tag} 4)) (= y (_ bv{y} 4))"
            lines.append(f"(check-sat-assuming ({pins} (not same)))")
            answers.append("unsat" if tag == 15 or not y else "sat")
        # Equality mentioned under a disjunction is not required.
        lines += ["(check-sat-assuming ((or (= z y) (= tag #x0)) (not same)))",
                  "(push 1)", "(assert (= tag #xf))", "(check-sat-assuming ((not same)))",
                  "(pop 1)", "(check-sat-assuming ((not same)))"]
        yield "\n".join(lines), answers + ["sat", "unsat", "sat"]

    # A cycle can be consistent, or it can wrap without a fixed point.
    # Expanding either one must terminate and leave undecided cases to SAT.
    for delta in (0, 1, 15):
        yield f"""(set-logic QF_BV)
(declare-const x (_ BitVec 4))
(declare-const y (_ BitVec 4))
(declare-const z (_ BitVec 4))
(assert (= x (bvadd y #x1)))
(assert (= y (bvadd x (_ bv{delta} 4))))
(assert (=> (= z #x0) (= x z)))
(define-const a (_ BitVec 4) (ite (= y #x0) z x))
(assert (distinct (bvmul a a) (bvmul z y)))
(check-sat)""", ["sat" if delta == 15 else "unsat"]


def carry_batches():
    # Test both sides of the batch cutoff. For each assignment check
    # the product with a variable multiplier and one with a nested one.
    for count in (255, 256):
        lines = ["(set-logic QF_BV)", "(declare-const a (_ BitVec 4))"]
        lines += [f"(declare-const x{i} (_ BitVec 4))" for i in range(16)]
        for i in range(16):
            lines.append(f"(assert (= x{i} (bvadd a (_ bv{i} 4))))")
        answers = []
        for value in (0, 1, 8, 15):
            terms = []
            for i in range(count):
                j, k = divmod(i, 16)
                inner = f"(bvmul x{j} x{k})"
                outer = f"(bvmul a {inner})" if i % 2 else f"(bvmul {inner} a)"
                v = value * (value+j) * (value+k) % 16
                terms.append(f"(= {outer} (_ bv{v} 4))")
            ok = "(and " + " ".join(terms) + ")"
            for check in (ok, f"(not {ok})"):
                lines.append(f"(check-sat-assuming ((= a (_ bv{value} 4)) {check}))")
            answers += ["sat", "unsat"]
        yield "\n".join(lines), answers

    for count in (15, 16):
        lines = ["(set-logic QF_BV)", "(declare-const x (_ BitVec 4))"]
        terms = []
        for i in range(count):
            a = f"(ite (= x (_ bv{i} 4)) #xf x)"
            terms.append(f"(bvadd ((_ zero_extend 1) {a}) ((_ zero_extend 1) (_ bv{i} 4)))")
        answers = []
        for v in range(16):
            tests = [f"(bvule {t} #b10000)" if (15 if v == i else v) + i <= 16
                     else f"(not (bvule {t} #b10000))" for i, t in enumerate(terms)]
            ok = "(and " + " ".join(tests) + ")"
            for check in (ok, f"(not {ok})"):
                lines.append(f"(check-sat-assuming ((= x (_ bv{v} 4)) {check}))")
            answers += ["sat", "unsat"]
        yield "\n".join(lines), answers
