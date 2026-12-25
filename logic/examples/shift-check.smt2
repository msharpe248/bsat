(set-logic QF_BV)
(declare-const d (_ BitVec 65))
(assert (= ((_ extract 64 64) d) #b1))
(check-sat-assuming ((= (bvashr (bvneg (_ bv2 65)) d) (bvneg (_ bv1 65)))))
