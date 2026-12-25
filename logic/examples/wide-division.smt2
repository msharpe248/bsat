(set-option :produce-models true)
(set-logic QF_BV)
(declare-const x (_ BitVec 3))
(declare-const d (_ BitVec 120))
(define-fun a () (_ BitVec 120) ((_ zero_extend 117) x))
(define-fun q () (_ BitVec 120) (bvudiv a d))
(define-fun r () (_ BitVec 120) (bvurem a d))
(assert (= x #b101))

; Ordinary division of 5 by 3.
(push 1)
(assert (= d (_ bv3 120)))
(check-sat)
(get-value (q r))
(pop 1)

; The divisor's low three bits are zero. A high bit prevents subtraction.
(push 1)
(assert (= d (bvshl (_ bv1 120) (_ bv100 120))))
(assert (or (distinct q (_ bv0 120)) (distinct r a)))
(check-sat)
(pop 1)

; Every subtraction succeeds when d is zero.
(assert (= d (_ bv0 120)))
(check-sat)
(get-value (q r))
