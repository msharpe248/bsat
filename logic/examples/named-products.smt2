(set-logic QF_BV)
(declare-const x (_ BitVec 4))
(declare-const y (_ BitVec 4))
(declare-const z (_ BitVec 4))
(declare-const a (_ BitVec 4))
(declare-const b (_ BitVec 4))
(declare-const p (_ BitVec 4))
(declare-const q (_ BitVec 4))
(assert (= a (bvmul x y)))
(assert (= p (bvmul a z)))
(assert (= b (bvmul z x)))
(assert (distinct p q))
(push 1)
(assert (= q (bvmul y b)))
(check-sat) ; unsat
(pop 1)
(check-sat) ; sat
(check-sat-assuming ((= q (bvmul y b)))) ; unsat
(check-sat) ; sat
