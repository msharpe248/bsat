(set-logic QF_BV)
(declare-const x (_ BitVec 8))
(declare-const y (_ BitVec 3))
(declare-const k (_ BitVec 8))
(define-const a (_ BitVec 8) (bvshl x k))
(define-const b (_ BitVec 8) ((_ zero_extend 5) y))
(define-const q (_ BitVec 8) (bvudiv a b))
(define-const r (_ BitVec 8) (bvurem a b))
(define-const recovered (_ BitVec 8) (bvadd (bvmul b q) r))
; A nonzero divisor gives a small remainder and recovers the dividend.
(check-sat-assuming ((distinct b #x00) (or (distinct recovered a) (not (bvult r b)))))
; Forgetting the incoming high bit gives the wrong result for 13 / 7.
(check-sat-assuming ((= a #x0d) (= y #b111) (or (distinct q #x01) (distinct r #x06))))
; Remainders need the full dividend width when dividing by zero.
(check-sat-assuming ((= b #x00) (bvult #x07 r)))
(check-sat-assuming ((= b #x00) (or (distinct q #xff) (distinct r a))))
