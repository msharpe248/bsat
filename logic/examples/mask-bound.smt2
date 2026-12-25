(set-option :produce-models true)
(set-logic QF_BV)
(declare-const a (_ BitVec 2))
(declare-const b (_ BitVec 2))
(declare-const c (_ BitVec 2))
; The low bit of a must be set, so a cannot be empty.
(assert (distinct ((_ extract 0 0) a) #b0))
(assert (distinct b #b00))
(assert (= (bvand a b) #b00))
(assert (= (bvand b c) #b00))
(push 1)
(assert (= #b00 (bvand c a)))
; All pairs are disjoint, but c is allowed to be empty.
(check-sat)
(get-value (a b c))
(assert (distinct c #b00))
; Three nonempty, mutually disjoint masks cannot fit into two bits.
(check-sat)
(pop 1)
; The edge between c and a is optional, so they can now share a bit.
(assert (distinct c #b00))
(assert (or (= #b00 (bvand c a)) (= a c)))
(check-sat)
(get-value (a b c))
