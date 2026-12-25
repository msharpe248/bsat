(set-logic QF_BV)
(declare-const x (_ BitVec 65))
(assert (not (bvuaddo x (_ bv1 65))))
(check-sat-assuming ((bvsaddo x (_ bv1 65))))
