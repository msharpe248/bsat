(set-logic QF_BV)
(declare-const x (_ BitVec 4))
(assert (= ((_ extract 4 1) ((_ repeat 2) x)) #xC))
(check-sat-assuming ((= ((_ rotate_right 5) x) #xC)))
