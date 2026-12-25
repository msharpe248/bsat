"""Names introduced while an assertion is still being compiled."""
from pathlib import Path
from random import Random


def examples():
    script = (Path(__file__).parents[1] / "examples/inline-labels.smt2").read_text()
    yield script, "sat\n((x #b0010) (next #b0011))\nsat\n((next true))\n"

    # The inner label is available both inside the outer annotation and
    # afterwards. Reversing the traversal or losing the sort breaks this.
    yield """(set-option :produce-models true)
(assert (= (! (bvadd (! #x3 :named |step one|) (as |step one| (_ BitVec 4))) :named total)
           (bvadd |step one| |step one|)))
(check-sat)
(get-value (|step one| total))
(assert (distinct total #x6))
(check-sat)""", "sat\n((|step one| #b0011) (total #b0110))\nunsat\n"

    # The active local masks a new label, even when the label is created
    # inside its body. After leaving the body the label must still exist.
    yield """(assert (and (let ((n false)) (and (! true :named n) (not n))) n))
(check-sat)
(check-sat-assuming ((not n)))
(check-sat)""", "sat\nunsat\nsat\n"

    # Later right-hand sides can see a new label and a pre-existing
    # declaration, but cannot see earlier locals from the same let.
    yield """(declare-const a Bool)
(assert (not a))
(assert (let ((a (! true :named tag)) (b (and tag (not a)))) (and a b)))
(check-sat)
(assert (not tag))
(check-sat)""", "sat\nunsat\n"

    # Both theory-specific objects and ordinary words can be named.
    yield """(set-logic QF_AUFBV)
(declare-const a (Array (_ BitVec 3) (_ BitVec 4)))
(declare-fun f ((_ BitVec 4)) (_ BitVec 4))
(assert (and (= (! (store a #b010 #x3) :named m) m)
             (= (! (f (select m #b010)) :named v) v)
             (distinct v (f #x3))))
(check-sat)""", "unsat\n"

    yield """(set-logic QF_UF)
(declare-sort T 0)
(declare-const a T)
(assert (distinct (! a :named first) first))
(check-sat)""", "unsat\n"

    yield """(push 2)
(assert (and (! true :named x) x))
(pop 1)
(assert (and (! false :named x) (not x)))
(check-sat)
(pop 1)
(assert (= (! #xa :named x) x))
(check-sat)
(reset-assertions)
(assert (and (! true :named x) x))
(check-sat)""", "unsat\nsat\nsat\n"


def chains():
    """Build 256 small graphs with an independently computed final value."""
    rng = Random(651)
    for i in range(256):
        width = rng.choice([1, 3, 4, 11, 65, 129])
        mask = (1 << width) - 1

        def bv(x):
            return f"(_ bv{x} {width})"

        values = [rng.randrange(1 << width)]
        tests = [f"(= (! {bv(values[0])} :named saved0) saved0)"]
        for j in range(1, 8):
            index = rng.randrange(j)
            x = rng.randrange(1 << width)
            op = rng.choice(["bvadd", "bvsub", "bvxor"])
            v = values[index]
            values.append({"bvadd": v+x, "bvsub": v-x, "bvxor": v^x}[op] & mask)
            label = f"(! ({op} saved{index} {bv(x)}) :named saved{j})"
            tests.append(f"(let ((tmp {label}) (t saved{j})) (= tmp t))")
            tests.append(f"(let ((saved{j} {bv(x)})) (= saved{j} {bv(x)}))")
        relation = "=" if i % 2 else "distinct"
        tests.append(f"({relation} saved7 {bv(values[7])})")
        script = "(set-logic QF_BV)(assert (and " + " ".join(tests) + "))(check-sat)"
        yield script, ["sat" if i % 2 else "unsat"]


def check(run):
    for script, output in examples():
        for flags in ((), ("--simplify",), ("--incremental",), ("--simplify", "--incremental")):
            run(script, *flags, output=output)

    # Substitution is opt-in. The label must keep its expanded value
    # through a second, unrelated binding of the original local.
    expanded = """(assert (and (let ((a false)) (or (! a :named saved) (not saved)))
                              (let ((a true)) (and a (not saved)))))
(check-sat)(assert saved)(check-sat)"""
    run(expanded, error="enclosing let", output="")
    run(expanded, "--expand-let-names", output="sat\nunsat\n")
    run("(assert (let ((a true)) (and (! true :named a) (! a :named b))))",
        error="enclosing let")
    run("(assert (let ((x true) (y x)) y))", error="undeclared name")

    for script, message in (
        ("(assert (and n (! true :named n)))", "undeclared name"),
        ("(assert (! n :named n))", "undeclared name"),
        ("(assert (! (and outer (! true :named inner)) :named outer))", "undeclared name"),
        ("(assert (and (! true :named n) (! true :named |n|)))", "duplicate name"),
        ("(assert (! (! true :named n) :named n))", "duplicate name"),
        ("(declare-const n Bool)(assert (let ((n true)) (! true :named n)))", "duplicate name"),
        ("(assert (and (! true :named n) (n false)))", "constant used as a function"),
        ("(assert (and (! true :named n) (as n (_ BitVec 1))))", "qualified result sort"),
        ("(assert (! #x1 :named n))", "assert requires Bool"),
        ("(assert (and (! true :named n) (let ((x false)) missing)))", "undeclared name"),
        ("(push 1)(assert (and (! true :named n) n))(pop 1)(assert n)", "undeclared name"),
        ("(assert (and (! true :named n) n))(reset-assertions)(assert n)", "undeclared name"),
    ):
        run(script + "(check-sat)", error=message, output="")

    # Grow both hash tables while an annotation is open, then pop the
    # labels and reuse a name with a different sort. No saved pointer
    # into a resized array may escape.
    bindings = " ".join(f"(x{i} true)" for i in range(256))
    for flags in ((), ("--expand-let-names",)):
        inputs = [f"x{i}" if flags else "true" for i in range(256)]
        names = " ".join(f"(! {value} :named t{i}) t{i}" for i, value in enumerate(inputs))
        text = (f"(push 1)(assert (! (let ({bindings}) (and {names})) :named all))"
                "(assert (and all t0 t255))(check-sat)(pop 1)"
                "(declare-const t255 (_ BitVec 4))(assert (= t255 #x5))(check-sat)")
        run(text, *flags, output="sat\nsat\n")
