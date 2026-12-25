(set-option :produce-models true)
(set-logic QF_BV)
(declare-const x (_ BitVec 4))
(declare-const y (_ BitVec 4))
(define-const low Bool (bvult x #xa))
; Below ten, add one. Otherwise subtract one.
(assert (or (not low) (= y (bvadd x #x1))))
(assert (or low (= (bvsub x #x1) y)))
(assert (= y #xa))
(check-sat)
(get-value (x y low))
; Exclude the left neighbor. The right one must still work.
(check-sat-assuming ((distinct x #x9)))
(get-value (x y low))
; Excluding both makes this specific target impossible.
(check-sat-assuming ((distinct x #x9) (distinct x #xb)))
(check-sat)
