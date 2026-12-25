(set-logic QF_BV)
(declare-const x (_ BitVec 65))
(assert (= ((_ extract 64 64) x) #b0))
(check-sat-assuming ((= ((_ extract 64 64) (bvadd x (_ bv1 65))) #b1)))
