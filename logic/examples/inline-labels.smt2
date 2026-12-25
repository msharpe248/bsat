(set-option :produce-models true)
(set-logic QF_BV)
(declare-const x (_ BitVec 4))
(assert (= x #x2))
(push 1)
; First define next, then use it in the second right-hand side.
(assert (let ((a (! (bvadd x #x1) :named next))
              (b (bvadd next #x1)))
          (and (= a next) (= b #x4))))
; A lexical binding hides next only inside the let.
(assert (and (let ((next #xf)) (= next #xf)) (= next #x3)))
(check-sat)
(get-value (x next))
(pop 1)
; The label was scoped to the pushed level. Its spelling is free again.
(declare-const next Bool)
(assert next)
(check-sat)
(get-value (next))
