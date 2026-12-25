"""Separate sort and term lookup, including lexical binders and scoped names."""
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory


def examples():
    yield (Path(__file__).parents[1] / "examples/namespaces.smt2").read_text(), """sat
((Byte #b00101010) ((bump Byte) #b00101011) ((let ((Byte #x00)) (as Byte Byte)) #b00000000))
unsat
sat
((Byte #b00101010))
"""
    # Term first, then a local sort. One partial pop removes only the sort.
    yield """(declare-const K Bool)(assert K)
(push 3)(define-sort |K| () Bool)(assert (as |K| K))(check-sat)
(pop 1)(define-sort K () (_ BitVec 4))(declare-const v K)
(assert (and K (= v #x5)))(check-sat)(pop 2)
(check-sat-assuming ((not K)))
(reset-assertions)(define-sort K () Bool)(declare-const K K)
(check-sat-assuming (K))(reset)(define-sort K () (_ BitVec 1))
(define-const K K #b0)(assert (= (as K K) #b1))(check-sat)""", "sat\nsat\nunsat\nsat\nunsat\n"

    # The first parameter cannot hide a sort used by the second. The
    # qualified operator has the same spelling as its result sort.
    yield """(define-sort N () (_ BitVec 8))
(define-sort add () N)
(define-fun add ((N N) (m N)) N (bvadd (as N N) (as m N)))
(assert (distinct ((as add add) #x02 #x03) #x05))(check-sat)""", "unsat\n"

    # A closed label may mention a sort spelled like an enclosing local.
    # It may not capture that local's value (see the rejection cases).
    yield """(define-sort W () (_ BitVec 4))
(assert (let ((W false)) (= (! (as (_ bv3 4) W) :named K) #x3)))
(assert (distinct (as K W) #x3))(check-sat)""", "unsat\n"

    # Sort labels should never force an abstract value to change name.
    yield """(set-option :produce-models true)(set-logic QF_UF)
(declare-sort @bsat!1!0 0)(declare-const x @bsat!1!0)
(check-sat)(get-value (x))""", "sat\n((x (as @bsat!1!0 @bsat!1!0)))\n"

    # A sort can share a term operator's spelling and vice versa.
    yield """(set-logic QF_ABV)(define-sort select () (_ |BitVec| 4))
(define-sort and () |Bool|)(declare-const Bool and)
(declare-const Array (|Array| select select))
(assert (and Bool (= (select (store Array #x1 #x2) #x1) #x2)))
(check-sat)(assert (not (as Bool Bool)))(check-sat)""", "sat\nunsat\n"

    # A definition and a model label both outlive the temporary check.
    # The sort sharing a label does not occupy a core or assignment slot.
    yield """(set-option :produce-models true)(set-option :produce-assignments true)
(set-option :produce-unsat-cores true)(set-option :produce-unsat-assumptions true)
(define-sort hit () Bool)(define-sort saved () hit)(define-sort limit () hit)
(declare-const x hit)(push 2)
(check-sat-assuming ((! x :named hit)))
(get-value ((! (not (as hit hit)) :named saved)))(get-assignment)
(assert (! (as saved saved) :named limit))
(check-sat-assuming ((as hit hit)))(get-unsat-core)(get-unsat-assumptions)
(pop 1)(declare-const limit limit)(assert (as limit limit))(check-sat)
(get-assignment)(get-value (limit))""", """sat
(((! (not (as hit hit)) :named saved) false))
((hit true) (saved false))
unsat
(limit)
((as hit hit))
sat
()
((limit true))
"""

    # Reallocate both hash tables and reuse every popped spelling.
    first = "".join(f"(define-sort a{i} () Bool)(define-const a{i} a{i} true)" for i in range(512))
    second = "".join(f"(define-sort a{i} () Base)(define-const a{i} a{i} Base)" for i in range(512))
    terms = " ".join(f"(as a{i} a{i})" for i in range(512))
    yield (f"(define-sort Base () Bool)(define-const Base Base false)(push 1){first}"
           f"(assert (and {terms}))(check-sat)(pop 1){second}(assert (or {terms}))(check-sat)"), \
        "sat\nunsat\n"


def check(run):
    for script, expected in examples():
        for flags in ((), ("--incremental",), ("--simplify",), ("--incremental", "--simplify")):
            run(script, *flags, output=expected)

    # Renaming only the sort cannot change the Boolean problem or proof.
    with TemporaryDirectory() as folder:
        exports = []
        for sort in ("Word", "x"):
            script = f"""(set-logic QF_BV)(define-sort {sort} () (_ BitVec 8))
(declare-const x {sort})(define-fun inc ((x {sort})) {sort} (bvadd (as x {sort}) #x01))
(assert (= (inc x) #x00))(assert (distinct x #xff))(check-sat)"""
            base = Path(folder) / sort
            cnf, drat = base.with_suffix(".cnf"), base.with_suffix(".drat")
            run(script, "--proof", cnf, drat, output="unsat\n")
            exports.append((cnf.read_bytes(), drat.read_bytes()))
        assert all(exports[0]) and exports[0] == exports[1]

    for script, error in (
        ("(define-sort A () Bool)(declare-const A A)(define-sort |A| () Bool)", "duplicate name"),
        ("(declare-const A Bool)(define-sort A () Bool)(declare-const |A| A)", "duplicate name"),
        ("(set-logic QF_UF)(declare-sort T 0)(declare-sort |T| 0)", "duplicate name"),
        ("(define-sort A () Bool)(assert A)", "sort used as a term"),
        ("(declare-const A Bool)(declare-const other A)", "expected Bool"),
        ("(define-sort A () Bool)(push 1)(declare-const A A)(pop 1)(assert A)", "sort used as a term"),
        ("(push 1)(define-sort A () Bool)(pop 1)(declare-const A A)", "expected Bool"),
        ("(define-sort A () Bool)(reset-assertions)(declare-const A A)", "expected Bool"),
        ("(define-sort A () Bool)(reset)(declare-const A A)", "expected Bool"),
        ("(define-sort A () Bool)(assert (let ((A #x0)) (as A A)))", "qualified result"),
        ("(define-sort W () Bool)(assert (let ((W true)) (! (as W W) :named K)))", "enclosing let"),
        ("(set-logic QF_UF)(declare-sort T 0)(declare-sort U 0)"
         "(declare-const U T)(declare-const T U)(assert (= T U))", "sort"),
        ("(define-sort |Bool| () Bool)", "built-in sort"),
        ("(define-sort BitVec () Bool)", "built-in sort"),
        ("(set-logic QF_ABV)(define-sort Array () Bool)", "built-in sort"),
        ("(define-sort and () Bool)(declare-const and and)", "rebinding a built-in"),
        ("(define-sort f () Bool)(define-fun f ((x f)) f x)"
         "(assert (let ((f false)) (f true)))", "constant used as a function"),
    ):
        run(script, error=error, output="")


def compare(run, program, z3):
    rng = Random(7101)
    scripts, expected = [], []
    for i in range(128):
        w = rng.choice([1, 4, 8, 33, 64, 65, 129])
        mask = (1 << w) - 1
        x, k = rng.getrandbits(w), rng.getrandbits(w)
        out = ((x + k) & mask) ^ (i % 2)
        scripts.append(f"""(set-logic QF_BV)
(define-sort Word () (_ BitVec {w}))(declare-const Word Word)
(assert (= Word (_ bv{x} {w})))(push 3)
(define-sort step () Word)
(define-fun step ((Word Word) (n Word)) step (bvadd (as Word Word) n))
(assert (= (step Word (_ bv{k} {w})) (_ bv{out} {w})))(check-sat)
(pop 1)(define-sort step () Bool)(declare-const step step)
(assert (as step step))(check-sat)
(pop 2)(assert (distinct (as Word Word) (_ bv{x} {w})))(check-sat)""")
        expected.extend(["unsat" if i % 2 else "sat", "sat", "unsat"])
    script = "\n(reset)\n".join(scripts) + "\n"
    run([program], script, expected)
    run([program, "--incremental", "--simplify"], script, expected)
    if z3:
        run(["z3", "-in"], script, expected)
    print(f"PASS {len(expected)} answers across {len(scripts)} namespace sessions")
