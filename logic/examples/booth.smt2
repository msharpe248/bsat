(set-logic QF_BV)
; Unsigned four-bit x times y = 13 (1101). The two signed digits
; are 1 and -1. The unsigned correction has weight 16.
(declare-const x (_ BitVec 4))
(define-const wide (_ BitVec 8) ((_ zero_extend 4) x))
(define-const first (_ BitVec 8) wide)
(define-const second (_ BitVec 6) (bvneg ((_ zero_extend 2) x)))
(define-const partial (_ BitVec 8) (bvadd first (concat second #b00)))
(define-const correction (_ BitVec 8) (concat x #x0))
(define-const expected (_ BitVec 8) (bvmul wide #x0d))
(check-sat-assuming ((distinct expected (bvadd partial correction))))
(check-sat-assuming ((= x #x3) (distinct expected partial)))
