(set-logic QF_BV)
; A three-bit bus carries two overlapping two-bit windows.
(declare-const bus (_ BitVec 3))
(declare-const x (_ BitVec 2))
(declare-const y (_ BitVec 2))
(define-fun fits ((v (_ BitVec 2))) Bool
  (and (= ((_ extract 2 1) bus) v) (= ((_ extract 1 0) bus) v)))
(assert (or (fits x) (fits y)))
(define-fun different ((v (_ BitVec 2))) Bool
  (distinct ((_ extract 1 1) v) ((_ extract 0 0) v)))
(assert (different x))
(push 1)
(assert (different y))
; The middle bus bit would need two values in either alternative.
(check-sat)
(pop 1)
(assert (= y #b11))
(check-sat)
(exit)
