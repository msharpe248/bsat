"""A name introduced by get-value must survive a change of model."""
from itertools import product
from pathlib import Path


def examples():
    yield (Path(__file__).parents[1] / "examples/model-labels.smt2").read_text(), """sat
(((! (f x) :named result) #b0111) (result #b0111))
(((! (= result #x7) :named hit) true) (hit true))
sat
((x #b0010) (result #b0011) (hit false))
unsat
"""
    yield """(set-logic QF_AUFBV)
(set-option :produce-models true)
(declare-const a (Array (_ BitVec 2) (_ BitVec 4)))
(declare-const b (Array (_ BitVec 2) (_ BitVec 4)))
(declare-const i (_ BitVec 2))
(check-sat-assuming ((= a b) (= i #b01) (= (select a i) #x1)))
(get-value ((! (= a b) :named same) (! (select a i) :named old)))
(get-value ((select (! (store a i #xf) :named written) #b01)))
(assert (= i #b00))
(assert (= (select a #b00) #x3))
(assert (= (select a #b01) #x4))
(assert (= (select b #b01) #x5))
(check-sat)
(get-value (same old (select written #b00) (select written #b01)))
(assert (or same (distinct old #x3) (distinct written (store a i #xf))))
(check-sat)""", """sat
(((! (= a b) :named same) true) ((! (select a i) :named old) #b0001))
(((select (! (store a i #xf) :named written) #b01) #b1111))
sat
((same false) (old #b0011) ((select written #b00) #b1111) ((select written #b01) #b0100))
unsat
"""
    # Neither call nor read has been observed. Their zero defaults must
    # not be frozen into the symbolic definitions.
    yield """(set-logic QF_AUFBV)
(set-option :produce-models true)
(declare-const a (Array (_ BitVec 4) (_ BitVec 4)))
(declare-fun f ((_ BitVec 4)) (_ BitVec 4))
(check-sat)
(get-value ((! (f (! (select a #x2) :named cell)) :named output)))
(get-value (cell output))
(assert (= (select a #x2) #x3))
(assert (= (f #x3) #x5))
(check-sat)
(get-value (cell output))
(assert (distinct output #x5))(check-sat)""", """sat
(((! (f (! (select a #x2) :named cell)) :named output) #b0000))
((cell #b0000) (output #b0000))
sat
((cell #b0011) (output #b0101))
unsat
"""

    # A let hides an earlier name. Labels remain separate from get-model
    # output. The assumption-only name and query labels leave together.
    yield """(set-option :produce-models true)(declare-const x Bool)
(push 2)(check-sat-assuming ((! x :named original)))
(get-value ((let ((a false)) (and (! original :named a) (not a))) a))
(get-value ((! (not a) :named |other side|) |other side|))
(get-model)
(check-sat-assuming ((not x)))
(get-value (original a |other side|))
(pop 1)(declare-const a (_ BitVec 1))(pop 1)(check-sat)""", """sat
(((let ((a false)) (and (! original :named a) (not a))) true) (a true))
(((! (not a) :named |other side|) false) (|other side| false))
(
  (define-fun x () Bool true))
sat
((original false) (a false) (|other side| true))
sat
"""

    # Abstract identifiers printed for a fixed model must remain stable.
    yield """(set-logic QF_UF)(set-option :produce-models true)
(declare-sort T 0)(declare-const x T)(declare-const y T)(declare-fun f (T) T)
(check-sat)(get-value (x))
(get-value ((! (f x) :named |@answer|) x |@answer|))
(assert (distinct (f x) y))(assert (= |@answer| y))(check-sat)""", """sat
((x (as @bsat!1!0 T)))
(((! (f x) :named |@answer|) (as @bsat!1!0 T)) (x (as @bsat!1!0 T)) (|@answer| (as @bsat!1!0 T)))
unsat
"""
    yield """(set-option :produce-models true)
(check-sat)(get-value ((! true :named n)))
(reset-assertions)(check-sat)(get-value ((! false :named n)))
(reset)(declare-const n Bool)(check-sat)""", """sat
(((! true :named n) true))
sat
(((! false :named n) false))
sat
"""


def model_pairs():
    """Exhaust every transition between unary Boolean tables and arguments."""
    for x, f0, f1, y, g0, g1 in product(("false", "true"), repeat=6):
        a, b = (f1 if x == "true" else f0), (g1 if y == "true" else g0)
        na, nb = ("false" if a == "true" else "true"), ("false" if b == "true" else "true")
        yield f"""(set-logic QF_UF)(set-option :produce-models true)
(declare-const x Bool)(declare-fun f (Bool) Bool)
(check-sat-assuming ((= x {x}) (= (f false) {f0}) (= (f true) {f1})))
(get-value ((! (f x) :named answer) answer))
(get-value ((! (not answer) :named opposite) opposite))
(assert (= x {y}))(assert (= (f false) {g0}))(assert (= (f true) {g1}))
(check-sat)(get-value (answer opposite))
(assert (distinct (f x) answer))(check-sat)""", f"""sat
(((! (f x) :named answer) {a}) (answer {a}))
(((! (not answer) :named opposite) {na}) (opposite {na}))
sat
((answer {b}) (opposite {nb}))
unsat"""


def check(run):
    for script, output in examples():
        for flags in ((), ("--simplify",), ("--incremental",), ("--incremental", "--simplify")):
            run(script, *flags, output=output)
    start = "(set-logic QF_UFBV)(set-option :produce-models true)(check-sat)"
    for terms, error in (
        ("n (! true :named n)", "undeclared name"),
        ("(! (! true :named n) :named n)", "duplicate name"),
        ("(! true :named n) (as n (_ BitVec 1))", "qualified result sort"),
        ("(let ((v true)) (! v :named n))", "enclosing let"),
        ("(! true :unknown n)", "expected (! term"),
        ("(! true :named @bsat!1!0)", "reserved abstract value"),
    ):
        run(start + f"(get-value ({terms}))", "--expand-let-names", error=error, output="sat\n")
    run(start + "(get-value ((! true :named n)))(get-value ((! true :named |n|)))",
        error="duplicate name", output="sat\n(((! true :named n) true))\n")
    run("(set-option :produce-models true)(get-value ((! true :named n)))",
        error="current SAT", output="")
    run("(check-sat)(get-value ((! true :named n)))", error="enable :produce-models", output="sat\n")

    # Reallocate the reader's tokens and text between naming and replay.
    depth = 1024
    nested = "(! " * depth + "true" + "".join(f" :named n{i})" for i in range(depth))
    padding = " ".join(["true"] * 8192)
    run(start + f"(get-value ({nested}))(assert (and {padding} n0 n512 (not n1023)))(check-sat)",
        output=f"sat\n(({nested} true))\nunsat\n")


def array_pairs(*, expand=False):
    """Exhaust both models of two arrays of two one-bit cells each."""
    def assumptions(a, b, index):
        reads = [f"(= (select {name} #b{j}) #b{word >> j & 1})"
                 for name, word in (("a", a), ("b", b)) for j in (0, 1)]
        return " ".join([f"(= i #b{index})", *reads])

    def boolean(value):
        return "true" if value else "false"

    # Z3 can print a residual quantifier or lambda for an array equality.
    # Both indices are known, so ask the reference for a Boolean using
    # the definition of extensional equality over this finite domain.
    equal = ("(and (= (select a #b0) (select b #b0)) (= (select a #b1) (select b #b1)))"
             if expand else "(= a b)")
    for a, b, c, d in product(range(4), repeat=4):
        initial = assumptions(a, b, 0)
        changed = assumptions(c, d, 1)
        yield f"""(set-logic QF_ABV)(set-option :produce-models true)
(declare-const a (Array (_ BitVec 1) (_ BitVec 1)))
(declare-const b (Array (_ BitVec 1) (_ BitVec 1)))
(declare-const i (_ BitVec 1))
(check-sat-assuming ({initial}))
(get-value ((! {equal} :named same) (! (select a i) :named cell)))
(get-value ((select (! (store b i cell) :named updated) #b0)))
(check-sat-assuming ({changed}))
(get-value (same cell (select updated #b0) (select updated #b1)))
(assert (distinct updated (store b i (select a i))))
(check-sat)""", f"""sat
(((! {equal} :named same) {boolean(a == b)}) ((! (select a i) :named cell) #b{a & 1}))
(((select (! (store b i cell) :named updated) #b0) #b{a & 1}))
sat
((same {boolean(c == d)}) (cell #b{c >> 1}) ((select updated #b0) #b{d & 1}) ((select updated #b1) #b{c >> 1}))
unsat"""
