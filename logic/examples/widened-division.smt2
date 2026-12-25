(set-logic QF_BV)
(declare-const a (_ BitVec 4))
(declare-const b (_ BitVec 4))
(define-const x (_ BitVec 8) ((_ sign_extend 4) a))
(define-const y (_ BitVec 8) ((_ sign_extend 4) b))
; Widen before division. The positive quotient 8 fits in eight signed bits.
(assert (= a #x8))
(check-sat-assuming ((= b #xf) (distinct (bvsdiv x y) #x08)))
; Negating the all-ones unsigned quotient gives one for a negative dividend.
(check-sat-assuming ((= b #x0) (= (bvsdiv x y) #x01) (= (bvsrem x y) #xf8)))
