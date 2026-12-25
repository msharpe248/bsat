"""Check private symbolic gates, signed magnitudes and guarded increments."""
from itertools import product


def circuits():
    # The last selector setting is the only possible counterexample.
    # At five control bits the symbolic pass must fall back.
    for extra in (0, 1, 2):
        lines = ["(set-logic QF_BV)", "(declare-const c (_ BitVec 3))",
                 "(declare-const a (_ BitVec 4))", "(declare-const b (_ BitVec 4))"]
        guards = ["(= c #b111)"]
        for j in range(extra):
            lines.append(f"(declare-const g{j} Bool)")
            guards.append(f"g{j}")
        enabled = guards[0] if not extra else "(and " + " ".join(guards) + ")"
        lines += [f"(define-const x (_ BitVec 4) (ite {enabled} a b))",
                  "(define-const p (_ BitVec 4) (bvmul x b))",
                  "(define-const q (_ BitVec 4) ((_ extract 3 0) (bvmul ((_ sign_extend 1) b) ((_ zero_extend 1) x))))"]
        answers = []
        for term, status in [
                ("(distinct p q)", "unsat"),
                ("(distinct (bvadd p a) (bvadd a q))", "unsat"),
                ("(distinct p (bvmul b b))", "sat"),
                (f"(and (not {enabled}) (distinct p (bvmul b b)))", "unsat"),
                ("(distinct (bvadd p a) (bvadd b q))", "sat")]:
            lines.append(f"(check-sat-assuming ({term}))")
            answers.append(status)
        yield "\n".join(lines), answers

    # A four-bit magnitude includes 8. Inverting the sign test or
    # subtracting a different word can produce a value greater than 8.
    for invert, other in product((False, True), repeat=2):
        test = f"(= ((_ extract 3 3) x) #b{int(invert)})"
        src = "(bvnot x)" if other else "x"
        lines = ["(set-logic QF_BV)", "(declare-const x (_ BitVec 4))", "(declare-const y (_ BitVec 4))",
                 f"(define-const m (_ BitVec 4) (ite {test} x (bvsub #x0 {src})))",
                 "(define-const p (_ BitVec 8) (bvmul (concat #x0 m) (concat #x0 y)))",
                 "(define-const q (_ BitVec 7) (bvmul ((_ zero_extend 3) y) ((_ zero_extend 3) m)))",
                 "(define-const bad Bool (distinct p (concat #b0 q)))", "(check-sat-assuming (bad))"]
        answers = ["sat" if invert or other else "unsat"]
        for x, y in product(range(16), repeat=2):
            m = x if x >> 3 == invert else (-(~x if other else x)) % 16
            lines.append(f"(check-sat-assuming ((= x #x{x:x}) (= y #x{y:x}) bad))")
            answers.append("sat" if m*y >= 128 else "unsat")
        yield "\n".join(lines), answers


def counters():
    # Exercise ordinary small batches and wraparound before the large pass.
    lines = ["(set-logic QF_BV)", "(declare-const g Bool)", "(declare-const h Bool)",
             "(declare-const x (_ BitVec 3))", "(declare-const y (_ BitVec 3))"]
    lines.extend(f"(declare-const v{i} (_ BitVec 3))" for i in range(257))
    for i in range(256):
        lines.append(f"(assert (=> g (= (bvsub v{i+1} v{i}) #b001)))")
        lines.append(f"(assert (=> (not g) (= v{i+1} v{i})))")
    answers = []
    for guard, x, y in product(("true", "false"), range(8), range(8)):
        lines.append(f"(check-sat-assuming ((= g {guard}) (= x (_ bv{x} 3)) (= y (_ bv{y} 3)) "
                     "(=> g (= (bvsub x y) #b001)) (=> (not g) (= x y))))")
        answers.append("sat" if (x-y) % 8 == (guard == "true") else "unsat")
    for terms, status in [
            ("g (distinct v0 v256)", "unsat"),
            ("(not g) (distinct v0 v256)", "unsat"),
            ("g (= v0 #b111) (= v1 #b000) (= (bvsub v1 v0) #b001)", "sat"),
            ("(not g) (distinct x y) (=> g (= (bvsub x y) #b001))", "sat"),
            ("(not g) h (distinct x y) (=> g (= (bvsub x y) #b001)) (=> (not h) (= x y))", "sat"),
            ("(not g) (distinct x y) (=> g (= (bvsub x y) #b001)) (or true (=> (not g) (= x y)))", "sat"),
            ("g (= x #b010) (= y #b000) (=> g (= (bvsub x y) #b010)) (=> (not g) (= x y))", "sat")]:
        lines.append(f"(check-sat-assuming ({terms}))")
        answers.append(status)
    yield "\n".join(lines), answers


def large_counters():
    # 256 distinct 33-bit increments reach the 8192-carry threshold.
    # The guard and both operands must agree in a pair. Losing either
    # implication on pop must restore the unconstrained subtraction.
    lines = ["(set-logic QF_BV)", "(declare-const g Bool)", "(declare-const h Bool)",
             "(declare-const a (_ BitVec 33))", "(declare-const b (_ BitVec 33))",
             "(assert (= a (_ bv8589934591 33)))"]
    for j in range(256):
        lines += [f"(declare-const c{j} (_ BitVec 33))",
                  f"(assert (=> g (= (bvsub c{j} a) (_ bv1 33))))",
                  f"(assert (=> (not g) (= c{j} a)))"]
    lines += ["(assert (=> g (= (bvsub b a) (_ bv1 33))))", "(push 1)",
              "(assert (=> (not g) (= b a)))",
              "(check-sat-assuming (g (= b (_ bv0 33)) (= c255 b)))",
              "(check-sat-assuming (g (= b a)))",
              "(check-sat-assuming ((not g) (distinct b a)))",
              "(check-sat-assuming ((not g) (= b a) (= (bvsub b a) (_ bv0 33))))",
              "(pop 1)",
              "(check-sat-assuming ((not g) (distinct b a)))",
              "(check-sat-assuming ((not g) h (distinct b a) (=> (not h) (= b a))))",
              "(check-sat-assuming ((not g) (distinct b a) (or true (=> (not g) (= b a)))))",
              "(check-sat-assuming ((not g) (distinct b a) (=> (not g) (= b (_ bv0 33)))))"]
    yield "\n".join(lines), ["sat", "unsat", "unsat", "sat", "sat", "sat", "sat", "sat"]
