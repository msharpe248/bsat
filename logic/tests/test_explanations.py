"""Source assertions and joint, replayable explanations for UNSAT."""
from collections import Counter
from itertools import permutations, product
from pathlib import Path
from random import Random

from test_models import execute, parse, sexpr

HISTORY = "(set-option :produce-assertions true)"
CORE = "(set-option :produce-unsat-cores true)"
ASSUME = "(set-option :produce-unsat-assumptions true)"
BOTH = CORE + ASSUME
ASK = "(get-unsat-core)(get-unsat-assumptions)"


def examples():
    yield (Path(__file__).parents[1] / "examples/assertions.smt2").read_text(), """((! (bvule x #x7) :named |low half|) (! ready :named enabled))
unsat
(|low half|)
((= x #xf))
((! (bvule x #x7) :named |low half|) (! ready :named enabled))
sat
((! (bvule x #x7) :named |low half|))
((x #b0100))
"""
    # No formula should be lost to simplification or term sharing.
    yield HISTORY + """(set-option :produce-models true)(set-option :produce-assignments true)
(declare-const |x (a)| Bool)(get-assertions)
(assert (! (let ((p |x (a)|)) ; ignore this comment
              (and true p)) :named |kept name|))
(assert |x (a)|)(assert |x (a)|)
(check-sat-assuming ((! |x (a)| :named temporary)))
(get-value ((! (not |x (a)|) :named fromValue)))
(get-assertions)(get-assignment)(get-value (fromValue))
(reset-assertions)(get-assertions)(get-option :produce-assertions)
(reset)(get-option :produce-assertions)""", """()
sat
(((! (not |x (a)|) :named fromValue) false))
((! (let ((p |x (a)|)) (and true p)) :named |kept name|) |x (a)| |x (a)|)
((|kept name| true) (temporary true) (fromValue false))
((fromValue false))
()
true
false
"""
    yield """(get-option :produce-assertions)(set-option :interactive-mode true)
(get-option :produce-assertions)(get-option :interactive-mode)
(assert true)(push 3)(assert false)(get-assertions)
(pop 1)(get-assertions)(assert (not false))(push 1)(assert false)
(get-assertions)(pop 2)(get-assertions)(pop 1)(get-assertions)""", """false
true
true
(true false)
(true)
(true (not false) false)
(true)
(true)
"""

    # Only outer labels count. The unnamed assertion remains mandatory.
    yield BOTH + """(declare-const x Bool)
(assert (and (! x :named inner) true))
(assert (! (! (not x) :named nested) :named |reject x|))
(check-sat)(get-unsat-assumptions)(get-unsat-core)(get-unsat-core)
(reset-assertions)(assert false)(check-sat-assuming (true false))
(get-unsat-core)(get-unsat-assumptions)
(reset)(get-option :produce-unsat-cores)(get-option :produce-unsat-assumptions)""", \
        "unsat\n()\n(|reject x|)\n(|reject x|)\nunsat\n()\n()\nfalse\nfalse\n"

    # Dropping a name-introducing assumption can make a later one ill formed.
    yield ASSUME + """(declare-const x Bool)
(check-sat-assuming ((! x :named flag) true (not flag)))
(get-unsat-assumptions)(get-unsat-assumptions)(check-sat)
(assert (not flag))(check-sat)""", \
        "unsat\n((! x :named flag) (not flag))\n((! x :named flag) (not flag))\nsat\nsat\n"

    # When only core output is enabled all the assumptions remain fixed.
    yield CORE + """(declare-const x Bool)
(push 2)(assert (! x :named n))(assert (! true :named extra))
(check-sat-assuming ((not x)))(get-unsat-core)
(pop 1)(assert (! (not x) :named n))(check-sat-assuming (x))(get-unsat-core)
(pop 1)(check-sat)""", "unsat\n(n)\nunsat\n(n)\nsat\n"

    # Congruence must be recomputed when a trial removes x = y.
    yield BOTH + """(set-logic QF_UF)(declare-sort T 0)
(declare-const x T)(declare-const y T)(declare-fun f (T) T)
(assert (! (= x y) :named equal))(assert (! true :named spare))
(check-sat-assuming ((distinct (f x) (f y)) true))
(get-unsat-assumptions)(get-unsat-core)(check-sat)""", \
        "unsat\n((distinct (f x) (f y)))\n(equal)\nsat\n"

    yield BOTH + """(set-logic QF_ABV)
(declare-const a (Array (_ BitVec 2) (_ BitVec 4)))
(declare-const b (Array (_ BitVec 2) (_ BitVec 4)))
(assert (! (= a b) :named same))
(check-sat-assuming (true (distinct (select a #b10) (select b #b10))))
(get-unsat-core)(get-unsat-assumptions)(check-sat)""", \
        "unsat\n(same)\n((distinct (select a #b10) (select b #b10)))\nsat\n"


def check(run):
    for script, expected in examples():
        for flags in ((), ("--simplify",), ("--incremental",), ("--incremental", "--simplify")):
            run(script, *flags, output=expected)
    for option, command in (("assertions", "get-assertions"), ("unsat-cores", "get-unsat-core"),
                            ("unsat-assumptions", "get-unsat-assumptions")):
        key = ":produce-" + option
        run(f"({command})", error=key, output="")
        run(f"(set-option {key} 1)", error="true or false", output="")
        run(f"(assert true)(set-option {key} true)", error="before declarations", output="")
        run(f"({command} true)", error="arity", output="")
    for request in ("(get-unsat-core)", "(get-unsat-assumptions)"):
        for pre, output in (("", ""), ("(check-sat)", "sat\n"),
                            ("(assert false)(check-sat)(push 1)", "unsat\n"),
                            ("(check-sat-assuming (false))(check-sat)", "unsat\nsat\n")):
            run(BOTH + pre + request, error="current UNSAT", output=output)
        run(BOTH + HISTORY + "(declare-const x Bool)(assert x)(check-sat)(get-assertions)" + request,
            "--max-wires", "1", error="current UNSAT", output="unknown\n(x)\n")

    deep = "(not " * 12000 + "true" + ")" * 12000
    run(HISTORY + f"(push 1)(assert {deep})(get-assertions)(pop 1)(get-assertions)",
        output=f"({deep})\n()\n")
    # Name-table growth must not invalidate a stored core label.
    many = "".join(f"(declare-const v{i} Bool)" for i in range(512))
    run(CORE + "(assert (! false :named first))" + many + "(check-sat)(get-unsat-core)",
        output="unsat\n(first)\n")
    # A SAT deletion trial cannot expose a model for the original UNSAT check.
    run(CORE + "(set-option :produce-models true)(assert (! false :named only))"
        "(check-sat)(get-unsat-core)(get-model)", "--incremental",
        error="current SAT", output="unsat\n(only)\n")
    # Force the reduction to stop with untested blocks. Every link is essential.
    chain = "".join(f"(assert (! (=> v{i} v{i+1}) :named n{i}))" for i in range(79))
    labels = " ".join(f"n{i}" for i in range(79))
    run(CORE + many + "(assert v0)" + chain + "(assert (not v79))(check-sat)"
        "(get-unsat-core)(get-unsat-core)", "--incremental", "--simplify",
        output=f"unsat\n({labels})\n({labels})\n")


def cases():
    rng = Random(6901)
    for i in range(128):
        # At least one conflict, often two competing explanations.
        terms = ["x", "y", "(not (and x y))", "true"]
        if i % 2:
            terms += ["z", "(not z)"]
        terms += rng.choices(["x", "y", "z", "(not x)", "(or y z)", "(= x z)"], k=i % 7)
        rng.shuffle(terms)
        named, fixed, assumptions = {}, [], []
        for j, term in enumerate(terms):
            role = rng.randrange(3)
            if role == 0:
                named[f"n{j}"] = term
            else:
                (fixed if role == 1 else assumptions).append(term)
        yield named, fixed, assumptions


def verify(program, z3):
    # The independent truth table covers every assignment of the three
    # Boolean variables. Recheck the returned subset in fresh sessions too.
    pre = "(set-logic QF_UF)" + "".join(f"(declare-const {x} Bool)" for x in "xyz")
    masks = {t: 0 for t in ("x", "y", "z", "true", "(not x)", "(not z)", "(not (and x y))",
                            "(or y z)", "(= x z)")}
    for i, (x, y, z) in enumerate(product([False, True], repeat=3)):
        for term, value in zip(masks, [x, y, z, True, not x, not z, not (x and y), y or z, x == z]):
            masks[term] |= int(value) << i
    scripts, inputs = [], list(cases())
    for i, (named, fixed, assumptions) in enumerate(inputs):
        commands = BOTH + HISTORY + pre
        commands += "".join(f"(assert {t})" for t in fixed)
        commands += "".join(f"(assert (! {t} :named {n}))" for n, t in named.items())
        commands += "(check-sat-assuming (" + " ".join(assumptions) + "))"
        reverse = "(get-unsat-assumptions)(get-unsat-core)"
        scripts.append(commands + (reverse if i % 2 else ASK) + "(get-assertions)" + ASK)
    text = "\n(reset)\n".join(scripts) + "\n"
    for flags in ([], ["--incremental", "--simplify"]):
        results = parse(execute([program, *flags], text))
        assert len(results) == 6 * len(inputs)
        replay = []
        for i, (named, fixed, assumptions) in enumerate(inputs):
            status, left, right, asserted, core, failed = results[i*6:i*6+6]
            assert status == "unsat"
            assert (left, right) == ((failed, core) if i % 2 else (core, failed))
            assert len(core) == len(set(core)) and set(core) <= set(named)
            assert list(map(sexpr, asserted)) == fixed + [f"(! {t} :named {n})" for n, t in named.items()]
            failed = list(map(sexpr, failed))
            assert not (Counter(failed) - Counter(assumptions))
            subset = fixed + [named[n] for n in core] + failed
            possible = 255
            for term in subset:
                possible &= masks[term]
            assert not possible, (i, subset)
            replay.append(pre + "".join(f"(assert {t})" for t in subset) + "(check-sat)")
        recheck = "\n(reset)\n".join(replay) + "\n"
        for command in ([[program], ["z3", "-in"]] if z3 else [[program]]):
            assert execute(command, recheck).split() == ["unsat"] * len(inputs)
    print(f"PASS {len(inputs)} joint explanations in two modes with exhaustive truth tables and replay")
    verify_repair(program, z3)


def verify_repair(program, z3):
    """A single copy must repair the only possible difference."""
    pre = """(set-logic QF_AUFBV)
(declare-sort Item 0)
(declare-const x Item)
(declare-const y Item)
(declare-fun addr (Item) (_ BitVec 2))
(declare-const a (Array (_ BitVec 2) (_ BitVec 1)))
(declare-const b (Array (_ BitVec 2) (_ BitVec 1)))
"""

    def agree(index):
        return f"(= (select a {index}) (select b {index}))"

    # The disagreement set determines every comparison of the two
    # memories here. All 16 sets are possible, including the empty set.
    differences = [{i for i in range(4) if mask >> i & 1} for mask in range(16)]
    scripts, trials = [], []
    for i, j, k, m in permutations(range(4)):
        fixed = agree(f"#b{i:02b}")
        named = {"second": agree(f"#b{j:02b}"), "target": f"(= (addr x) #b{k:02b})",
                 "last": agree("(addr y)")}
        assumptions = [f"(= (addr y) #b{m:02b})", "(distinct a b)",
                       "(distinct (store b (addr x) (select a (addr x))) a)"]
        check = "(check-sat-assuming (" + " ".join(assumptions) + "))"
        commands = [BOTH, pre, f"(assert {fixed})"]
        for name, term in named.items():
            if name == "last":
                commands.append("(push 1)")
            commands.append(f"(assert (! {term} :named {name}))")
        ask = ASK if len(trials) % 2 == 0 else "(get-unsat-assumptions)(get-unsat-core)"
        commands += [check, ask, "(pop 1)", check]
        scripts.append("\n".join(commands))

        # Consider every possible value of addr(x) and addr(y), since
        # the explanation may have discarded either address constraint.
        witnesses = []
        for d, u, v in product(differences, range(4), range(4)):
            if i in d:
                continue
            truth = {named["second"]: j not in d, named["target"]: u == k, named["last"]: v not in d,
                     assumptions[0]: v == m, assumptions[1]: bool(d), assumptions[2]: bool(d - {u})}
            witnesses.append({term for term, ok in truth.items() if ok})
        restored = {named["second"], named["target"], *assumptions}
        assert any(restored <= w for w in witnesses)
        trials.append((fixed, named, assumptions, witnesses))

    text = "\n(reset)\n".join(scripts)
    for flags in ([], ["--simplify"], ["--incremental"], ["--simplify", "--incremental"]):
        results = parse(execute([program, "--strict-order", *flags], text))
        assert len(results) == 4 * len(trials)
        replays = []
        for index, (fixed, named, assumptions, witnesses) in enumerate(trials):
            status, left, right, restored = results[4*index:4*index+4]
            core, failed = (left, right) if index % 2 == 0 else (right, left)
            assert (status, restored) == ("unsat", "sat"), (index, status, restored)
            assert len(core) == len(set(core)) and set(core) <= set(named)
            failed = list(map(sexpr, failed))
            assert not (Counter(failed) - Counter(assumptions))
            subset = {named[n] for n in core} | set(failed)
            assert not any(subset <= w for w in witnesses), (index, subset)
            replays.append(pre + "".join(f"(assert {t})" for t in [fixed, *sorted(subset)]) + "(check-sat)")
        replay = "\n(reset)\n".join(replays)
        for command in ([[program], ["z3", "-in"]] if z3 else [[program]]):
            assert execute(command, replay).split() == ["unsat"] * len(trials)
    print(f"PASS {len(trials)} memory repair explanations and scope restorations in four modes")
