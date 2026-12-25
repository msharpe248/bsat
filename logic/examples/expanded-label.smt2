; Run with --expand-let-names. The labelled expression reads local x.
(set-option :produce-models true)
(set-logic QF_BV)
(declare-const x (_ BitVec 4))
(assert (= x #x2))
; Both right-hand sides use the outer environment, so y is the original x.
(assert (let ((x #x3) (y x)) (= (! (bvadd x y) :named sum) #x5)))
(check-sat)
(get-value (x sum))
