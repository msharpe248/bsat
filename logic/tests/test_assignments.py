"""Check the assignment option, the exact set of names and changes of model."""
from itertools import product
from pathlib import Path

from test_models import execute, parse


def examples():
    yield (Path(__file__).parents[1] / "examples/assignments.smt2").read_text(), """sat
((atZero false) (atLimit true))
(((! (bvadd x #x1) :named next) #b0000) ((! (= next #x0) :named wraps) true))
((atZero false) (atLimit true) (wraps true))
sat
((atZero true) (atLimit false) (wraps false))
sat
((atZero true))
"""
    # No model option. Plain definitions and a one-bit word are excluded.
    yield """(get-option :produce-assignments)
(set-option :produce-assignments true)
(get-option :produce-models)
(define-const z Bool false)(define-fun plain () Bool true)
(declare-const p Bool)(check-sat)(get-assignment)
(assert (= (! #b0 :named w) #b0))
(assert (or (! z :named |zero value|) (! plain :named yes)))
(check-sat)(get-assignment)(get-assignment)
(reset-assertions)(get-option :produce-assignments)(check-sat)(get-assignment)
(reset)(get-option :produce-assignments)""", """false
false
sat
()
sat
((|zero value| false) (yes true))
((|zero value| false) (yes true))
true
sat
()
false
"""

    # Distinct labels on a shared DAG node must remain distinct.
    yield """(set-option :produce-assignments true)
(declare-const x Bool)
(assert (! (or (! x :named inner) (! (not x) :named neg)) :named whole))
(push 1)(check-sat-assuming ((! x :named alias)))
(get-assignment)
(pop 1)(check-sat-assuming ((not x)))(get-assignment)
(check-sat-assuming ((! false :named never)))
(check-sat-assuming (x))(get-assignment)""", """sat
((inner true) (neg false) (whole true) (alias true))
sat
((inner false) (neg true) (whole true))
unsat
sat
((inner true) (neg false) (whole true) (never false))
"""

    # Replay a nested quoted label with parentheses and an indexed operator.
    yield """(set-option :produce-models true)(set-option :produce-assignments true)
(declare-const x (_ BitVec 4))(check-sat-assuming ((= x #x8)))
(get-value ((! (not (! (= ((_ extract 3 3) x) #b0) :named |high (0)|)) :named sign)))
(get-assignment)(assert (= x #x0))(check-sat)(get-assignment)
(get-value (sign))""", """sat
(((! (not (! (= ((_ extract 3 3) x) #b0) :named |high (0)|)) :named sign) true))
((|high (0)| false) (sign true))
sat
((|high (0)| true) (sign false))
((sign false))
"""

    yield """(set-logic QF_AUFBV)(set-option :produce-assignments true)
(set-option :produce-models true)
(declare-const a (Array (_ BitVec 2) (_ BitVec 4)))
(declare-fun f ((_ BitVec 4)) Bool)
(check-sat-assuming ((= (select a #b00) #x3) (f #x3)))
(get-value ((! (f (select a #b00)) :named ok)))
(get-assignment)
(assert (= (select a #b00) #x4))(assert (not (f #x4)))
(check-sat)(get-assignment)(get-value (ok))""", """sat
(((! (f (select a #b00)) :named ok) true))
((ok true))
sat
((ok false))
((ok false))
"""


def check(run):
    for script, expected in examples():
        for flags in ((), ("--simplify",), ("--incremental",), ("--incremental", "--simplify")):
            run(script, *flags, output=expected)
    enable = "(set-option :produce-assignments true)"
    for script, error, output in (
        ("(set-option :produce-models true)(check-sat)(get-assignment)", ":produce-assignments", "sat\n"),
        (enable + "(set-option :produce-assignments false)(check-sat)(get-assignment)",
         ":produce-assignments", "sat\n"),
        (enable + "(check-sat)(get-model)", ":produce-models", "sat\n"),
        (enable + "(get-assignment)", "current SAT", ""),
        (enable + "(assert false)(check-sat)(get-assignment)", "current SAT", "unsat\n"),
        (enable + "(check-sat)(push 1)(get-assignment)", "current SAT", "sat\n"),
        (enable + "(get-assignment true)", "arity", ""),
        ("(set-option :produce-assignments 1)", "true or false", ""),
        ("(declare-const x Bool)" + enable, "before declarations", ""),
    ):
        run(script, error=error, output=output)
    run(enable + "(declare-const x Bool)(assert (! x :named n))(check-sat)(get-assignment)",
        "--max-wires", "1", output="unknown\n", error="current SAT")
    run(enable + "(assert (let ((v true)) (! v :named expanded)))(check-sat)(get-assignment)",
        "--expand-let-names", output="sat\n((expanded true))\n")

    # Vary the scratch capacity and nesting across requests. The first
    # model has x true. All pending aliases must change in the next one.
    terms, replies, names = [], [], []
    for depth in (1, 64, 2, 1024, 1, 32):
        labels = [f"v{len(names) + i}" for i in range(depth)]
        nested = "(! " * depth + (names[-1] if names else "x")
        nested += "".join(f" :named {label})" for label in labels)
        terms.append(f"(get-value ({nested}))")
        replies.append(f"(({nested} true))")
        names.extend(labels)
    for value in ("true", "false"):
        if value == "false":
            terms.append("(check-sat-assuming ((not x)))")
            replies.append("sat")
        terms.append("(get-assignment)")
        replies.append("(" + " ".join(f"({n} {value})" for n in names) + ")")
    run(enable + "(set-option :produce-models true)(declare-const x Bool)"
        "(check-sat-assuming (x))" + "".join(terms), "--incremental",
        output="sat\n" + "\n".join(replies) + "\n")


def transitions():
    """Enumerate all pairs of Boolean arguments and unary function tables."""
    for x, f0, f1, y, g0, g1 in product(("false", "true"), repeat=6):
        a, b = (f1 if x == "true" else f0), (g1 if y == "true" else g0)
        opposite = "false" if a == "true" else "true"
        first = dict(original="true", body=a, whole="true")
        last = dict(original=str(x == y).lower(), body=b, whole="true",
                    opposite="false" if b == "true" else "true")
        yield f"""(set-logic QF_UF)
(set-option :produce-assignments true)(set-option :produce-models true)
(declare-const x Bool)(declare-fun f (Bool) Bool)
(assert (! (or (! (f x) :named body) (not (f x))) :named whole))
(check-sat-assuming ((! (= x {x}) :named original) (= (f false) {f0}) (= (f true) {f1})))
(get-assignment)
(get-value ((! (not body) :named opposite)))
(get-assignment)
(check-sat-assuming ((= x {y}) (= (f false) {g0}) (= (f true) {g1})))
(get-assignment)""", ["sat", first, [[["!", ["not", "body"], ":named", "opposite"], opposite]],
                     dict(first, opposite=opposite), "sat", last]


def compare(program, z3):
    scripts, expected = zip(*transitions())
    text = "\n(reset)\n".join(scripts) + "\n"
    replies = [v for group in expected for v in group]
    commands = [[program], [program, "--incremental", "--simplify"]]
    if z3:
        commands.append(["z3", "-in"])
    for command in commands:
        actual = parse(execute(command, text))
        assert len(actual) == len(replies)
        for i, (got, want) in enumerate(zip(actual, replies)):
            if isinstance(want, dict):
                # Order is unspecified, but duplicates and omissions are errors.
                assert len(got) == len(want)
                got = dict(got)
            if got != want:
                raise AssertionError((command, i, got, want))
    print(f"PASS {len(scripts)} assignment transitions with three assignment replies each")
