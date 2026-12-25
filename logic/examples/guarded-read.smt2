(set-logic QF_BV)
(declare-const special Bool)
(declare-const p Bool)
(declare-const x (_ BitVec 4))
(declare-const y (_ BitVec 4))
; Either way, the ordinary registers agree.
(assert (or (and p (= x y)) (not (or p (not (= x y))))))
(define-const read (_ BitVec 4) (ite special (bvsub y #x1) y))
(define-const top-clear Bool
  (= (bvsub read (bvlshr (bvshl read #x1) #x1)) #x0))
(assert top-clear)
(assert (distinct x read))
(check-sat-assuming ((not special)))
(check-sat)
