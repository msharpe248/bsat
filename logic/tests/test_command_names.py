"""A named term persists at its assertion level even in a temporary query."""
from pathlib import Path
from random import Random


def examples():
    yield (Path(__file__).parents[1] / "examples/command-labels.smt2").read_text(), """sat
((x #b0011) (delta #b0001) (saved #b0100) (hit true))
sat
((x #b0010) (saved #b0011) (hit false))
sat
"""

    # A label is an alias. Its value can change between models.
    yield """(set-option :produce-models true)
(declare-const x Bool)
(check-sat-assuming ((! x :named t)))
(get-model)(get-value (t))
(check-sat-assuming ((not t)))
(get-model)""", """sat
(
  (define-fun x () Bool true))
((t true))
sat
(
  (define-fun x () Bool false))
"""

    # On replay, looking up the label by name would accidentally use
    # the local false, and compiling all names up front would also make
    # an illegal forward reference possible (tested below).
    yield """(check-sat-assuming ((let ((n false)) (and (! true :named n) (not n))) n))
(check-sat-assuming ((! (not n) :named never)))
(check-sat-assuming ())
(assert (not never))(check-sat)""", "sat\nunsat\nsat\nsat\n"

    yield """(define-fun fun ((p Bool)) Bool
  (and p (! (let ((p true)) p) :named |new p|) |new p|))
(define-fun zero () Bool (! (fun false) :named result))
(define-const one Bool (and (! (fun true) :named good) good))
(check-sat-assuming ((not result) (not zero) one good |new p|))
(assert result)(check-sat)""", "sat\nunsat\n"

    yield """(push 2)
(check-sat-assuming ((! false :named x)))
(pop 1)(define-const z Bool (! true :named x))
(pop 1)(check-sat-assuming ((= (! #xf :named x) #xf)))
(reset-assertions)(define-fun y () Bool (! false :named x))
(reset)(check-sat-assuming ((! true :named x)))""", "unsat\nsat\nsat\n"

    # Keep the named store and function call. The earlier call on #x4
    # is temporary, and the next model assigns a different value to it.
    yield """(set-logic QF_AUFBV)
(set-option :produce-models true)
(declare-const a (Array (_ BitVec 3) (_ BitVec 4)))
(declare-fun f ((_ BitVec 4)) (_ BitVec 4))
(check-sat-assuming ((= (f #x4) #x2)
  (= (select (! (store a #b001 #x3) :named m) #b001) #x3)
  (! (= (! (f (select m #b001)) :named v) #x1) :named ok)))
(get-value (ok v (select m #b001) (f #x4)))
(assert (not ok))
(assert (= (f #x4) #x3))
(assert (= (f #x3) #x0))
(check-sat)
(get-value (ok v (select m #b001) (f #x4)))
(assert (distinct v (f #x3)))
(check-sat)""", """sat
((ok true) (v #b0001) ((select m #b001) #b0011) ((f #x4) #b0010))
sat
((ok false) (v #b0000) ((select m #b001) #b0011) ((f #x4) #b0011))
unsat
"""

    # A retained array equality must also see indices first used after
    # the temporary query. Its truth value depends on the new model.
    yield """(set-logic QF_ABV)
(set-option :produce-models true)
(declare-const a (Array (_ BitVec 3) (_ BitVec 4)))
(declare-const b (Array (_ BitVec 3) (_ BitVec 4)))
(check-sat-assuming ((! (= a b) :named same)))
(get-value (same))
(assert (distinct (select a #b101) (select b #b101)))
(check-sat)
(get-value (same))
(assert same)
(check-sat)""", "sat\n((same true))\nsat\n((same false))\nunsat\n"

    yield """(set-logic QF_UF)(declare-sort T 0)
(declare-const a T)(declare-const b T)
(define-const c T (! a :named first))
(check-sat-assuming ((distinct first (! b :named other))))
(assert (= c other))(check-sat)
(assert (distinct a b))(check-sat)""", "sat\nsat\nunsat\n"


def sequences():
    """Calculate the expected results independently with modular arithmetic."""
    rng = Random(661)
    for i in range(128):
        width = rng.choice([1, 4, 8, 33, 64, 65, 129])
        size = 1 << width
        x, k = rng.randrange(size), rng.randrange(size)
        target = ((x + k) % size) ^ (i % 2)
        sort = f"(_ BitVec {width})"
        yield f"""(set-logic QF_BV)
(declare-const x {sort})
(define-fun step ((arg {sort})) {sort} (bvadd arg (! (_ bv{k} {width}) :named k)))
(define-const y {sort} (! (step x) :named out))
(assert (= x (_ bv{x} {width})))
(check-sat-assuming ((= y (bvadd x k)) (! (= out (_ bv{target} {width})) :named hit) hit))
(check-sat-assuming ((not hit)))
(check-sat)""", ["unsat", "sat", "sat"] if i % 2 else ["sat", "unsat", "sat"]


def check(run):
    for script, output in examples():
        for flags in ((), ("--simplify",), ("--incremental",), ("--incremental", "--simplify")):
            run(script, *flags, output=output)
    for script, message in (
        ("(define-const a Bool (! true :named a))", "duplicate name"),
        ("(define-fun a ((p Bool)) Bool (! p :named n))", "function parameter"),
        ("(define-fun a ((p Bool)) Bool (! (as p Bool) :named n))", "function parameter"),
        ("(define-fun a ((p Bool)) Bool (! true :named a))", "duplicate name"),
        ("(define-const z Bool (let ((p true)) (! p :named n)))", "enclosing let"),
        ("(define-const z Bool (! #x1 :named n))", "wrong result sort"),
        ("(define-fun z () Bool (and n (! true :named n)))", "undeclared name"),
        ("(check-sat-assuming ((let ((p true)) (! p :named n))))", "enclosing let"),
        ("(check-sat-assuming ((not n) (! true :named n)))", "undeclared name"),
        ("(check-sat-assuming ((! true :named n) (! false :named |n|)))", "duplicate name"),
        ("(check-sat-assuming ((! true :named n) (! #x1 :named m)))", "assumption requires Bool"),
        ("(check-sat-assuming ((! true :other n)))", "expected (! term"),
    ):
        for flags in ((), ("--expand-let-names",)):
            run(script + "(check-sat)", *flags, error=message, output="")
    run("(push 1)(check-sat-assuming ((! true :named t)))(pop 1)(assert t)",
        error="undeclared name", output="sat\n")

    # Grow both the traversal stack and global table. The outer annotation
    # must preserve every nested binding when replay skips the entire tree.
    depth = 1024
    nested = "(! " * depth + "true" + "".join(f" :named n{i})" for i in range(depth))
    run(f"(push 1)(check-sat-assuming ({nested} n0 n1023))"
        "(assert (not n512))(check-sat)(pop 1)(declare-const n512 Bool)(check-sat)",
        "--incremental", output="sat\nunsat\nsat\n")
