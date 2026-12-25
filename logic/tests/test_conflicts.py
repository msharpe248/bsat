"""Check joint explanations when a popped name gets a different meaning."""
from collections import Counter
from itertools import permutations
from pathlib import Path

from test_explanations import ASSUME, CORE, HISTORY
from test_models import execute, parse, sexpr


PRE = """(set-logic QF_AUFBV)
(declare-sort Item 0)
(declare-const x Item)
(declare-const y Item)
(declare-fun addr (Item) (_ BitVec 2))
(declare-const a (Array (_ BitVec 2) (_ BitVec 1)))
(declare-const b (Array (_ BitVec 2) (_ BitVec 1)))"""
SAME = "(= x y)"
SEPARATE = "(distinct (addr x) (addr y))"
UNREPAIRED = "(distinct (store b (addr x) (select a (addr x))) a)"
REQUESTS = ("(get-unsat-core)", "(get-unsat-assumptions)")


def agree(index):
    return f"(= (select a #b{index:02b}) (select b #b{index:02b}))"


def background(i, j, k):
    return [agree(i), agree(j), f"(= (addr x) #b{k:02b})"]


def interpretations(k, m):
    # The unnamed assertions pin addr(x) to k and leave possible
    # differences only at k and m. Every such difference set occurs.
    for same in (False, True):
        for v in range(4):
            if same and v != k:
                continue
            for differences in (set(), {k}, {m}, {k, m}):
                truth = {SAME: same, SEPARATE: k != v, agree(m): m not in differences,
                         UNREPAIRED: bool(differences - {k})}
                yield {term for term, true in truth.items() if true}


def session(order, reverse, compact=False):
    """Exercise both roles for each label in one solver lifetime."""
    i, j, k, m = order
    fixed = background(i, j, k)
    script = [CORE, ASSUME, HISTORY, PRE, *(f"(assert {t})" for t in fixed)]
    active = {}
    checks = []
    both = (SEPARATE, UNREPAIRED)

    def push(label, term):
        script.extend(["(push 1)", f"(assert (! {term} :named {label}))"])
        active[label] = term

    def pop(n):
        script.append(f"(pop {n})")
        for _ in range(n):
            active.popitem()

    def check(status, assumptions):
        script.append(f"(check-sat-assuming ({' '.join(assumptions)}))")
        flip = reverse ^ (compact and len(checks) % 2 == 1)
        checks.append((status, active.copy(), assumptions, flip))
        if status == "unsat":
            left, right = REQUESTS[::-1] if flip else REQUESTS
            script.extend([left, "(get-assertions)", right])
            if not compact:
                script.extend([right, left])
        elif not compact:
            script.append("(get-assertions)")

    for outer, inner, other in [(SAME, agree(m), UNREPAIRED), (agree(m), SAME, SEPARATE)]:
        push("first", outer)
        if not compact:
            check("unsat", both)
            check("sat", (other,))
        push("second", inner)
        check("unsat", both)
        if compact:
            pop(2)
            continue
        # Isolate each conflict and vary the order and multiplicity of
        # assumptions. Removing the inner scope leaves just the outer one.
        check("unsat", (SEPARATE,))
        check("unsat", (UNREPAIRED,))
        check("unsat", (UNREPAIRED, SEPARATE, UNREPAIRED))
        pop(1)
        check("sat", (other,))
        check("unsat", both)
        pop(1)
        check("sat", both)
    if compact:
        check("sat", both)
    return "\n".join(script), checks


def replay(fixed, selected, definitions=""):
    assertions = [f"(assert {t})" for t in [*fixed, *selected]]
    return "\n".join([PRE, definitions, *assertions, "(check-sat)"])


def selection(core, failed, active, assumptions, where):
    assert len(set(core)) == len(core) and set(core) <= active.keys(), (where, core)
    failed = list(map(sexpr, failed))
    assert not (Counter(failed) - Counter(assumptions)), (where, failed)
    return [active[name] for name in core] + failed


def verify_session(replies, order, checks, replays, compact=False):
    i, j, k, m = order
    fixed = background(i, j, k)
    possible = list(interpretations(k, m))
    for step, (status, active, assumptions, reverse) in enumerate(checks):
        where = (order, step + 1)
        full = set(active.values()) | set(assumptions)
        assert any(full <= w for w in possible) == (status == "sat"), where
        assert next(replies) == status, where
        if status == "unsat":
            left = next(replies)
        if not compact or status == "unsat":
            asserted = list(map(sexpr, next(replies)))
            expected = fixed + [f"(! {term} :named {name})" for name, term in active.items()]
            assert asserted == expected, (where, asserted, expected)
        if status == "sat":
            continue
        right = next(replies)
        if not compact:
            assert (next(replies), next(replies)) == (right, left), where
        core, failed = (right, left) if reverse else (left, right)
        selected = selection(core, failed, active, assumptions, where)
        assert not any(set(selected) <= w for w in possible), (where, selected)
        replays.append(replay(fixed, selected))


def referenced_names(cmd):
    """A name can remain in a selected term when its assertion is omitted."""
    fixed = background(0, 1, 2)
    memory = agree(3)
    replays, controls = [], []
    for options in (CORE, ASSUME, CORE + ASSUME):
        script = [options, PRE, *(f"(assert {term})" for term in fixed)]
        cases = []
        for p, q in ((SAME, memory), (memory, SAME)):
            script += ["(push 1)", f"(assert (! {p} :named base))",
                       f"(assert (! (or base {q}) :named choice))"]
            # Recreate both definitions independently of which names are
            # asserted. Reasserting base unconditionally can hide a bad core.
            definitions = (f"(define-fun base () Bool {p})\n"
                           f"(define-fun choice () Bool (or base {q}))")
            if options == CORE + ASSUME:
                # With base defined but not asserted, q alone can satisfy choice.
                controls.append(replay(fixed, ["choice", "(not base)"], definitions))
            for sat, assumptions in [(False, ("(not base)", f"(not {q})", "true")),
                                     (False, ("(not choice)",)),
                                     (False, (f"(not {p})",)),
                                     (True, (f"(not {q})",))]:
                script.append(f"(check-sat-assuming ({' '.join(assumptions)}))")
                if not sat:
                    if CORE in options:
                        script.append(REQUESTS[0])
                    if ASSUME in options:
                        script.append(REQUESTS[1])
                cases.append((p, q, definitions, assumptions, sat))
            script.append("(pop 1)")
        plain = "\n".join(line for line in script if line not in REQUESTS)
        expected = ["sat" if case[-1] else "unsat" for case in cases]
        assert execute(cmd, plain).split() == expected, (cmd, options)
        replies = iter(parse(execute(cmd, "\n".join(script))))
        for p, q, definitions, assumptions, sat in cases:
            where = (cmd, options, p, assumptions)
            assert next(replies) == ("sat" if sat else "unsat"), where
            if sat:
                continue
            names = {"base": "base", "choice": "choice"}
            # If only one request is enabled, the other side stays fixed.
            core = next(replies) if CORE in options else list(names)
            failed = next(replies) if ASSUME in options else assumptions
            selected = selection(core, failed, names, assumptions, where)
            for world in interpretations(2, 3):
                truth = {"base": p in world, "choice": p in world or q in world,
                         "(not base)": p not in world, "(not choice)": not ({p, q} & world),
                         f"(not {p})": p not in world, f"(not {q})": q not in world, "true": True}
                assert not all(truth[t] for t in selected), (where, selected)
            replays.append(replay(fixed, selected, definitions))
        assert next(replies, None) is None
    return replays, controls


def replay_batches(program):
    """Return the selections from each mode for independent solver checks."""
    example = Path(__file__).resolve().parents[1] / "examples/reused-names.smt2"
    order = tuple(range(4))
    script, short = session(order, False, compact=True)
    assert example.read_text().split() == script.split()
    scripts = [script]
    cases = []
    controls = []
    for addresses in permutations(range(4)):
        for reverse in (False, True):
            script, checks = session(addresses, reverse)
            scripts.append(script)
            cases.append((addresses, checks))
        # Cross the two conflicts. Both mixtures are satisfiable. This
        # also simulates looking up a returned name in the previous scope.
        i, j, k, m = addresses
        for wrong in ([SAME, UNREPAIRED], [agree(m), SEPARATE]):
            assert any(set(wrong) <= w for w in interpretations(k, m))
            controls.append(replay(background(i, j, k), wrong))
    text = "\n(reset)\n".join(scripts)
    plain = "\n".join(line for line in text.splitlines() if not line.startswith("(get-"))
    statuses = [q[0] for q in short] + [q[0] for _, checks in cases for q in checks]
    for flags in ([], ["--simplify"], ["--incremental"], ["--simplify", "--incremental"]):
        cmd = [program, "--strict-order", *flags]
        assert execute(cmd, plain).split() == statuses, flags
        replies = iter(parse(execute(cmd, text)))
        replays = []
        verify_session(replies, order, short, replays, compact=True)
        for addresses, checks in cases:
            verify_session(replies, addresses, checks, replays)
        assert next(replies, None) is None
        extra, witnesses = referenced_names(cmd)
        yield flags, replays + extra, controls + witnesses


def verify(program, z3):
    for flags, replays, controls in replay_batches(program):
        batch = "\n(reset)\n".join(replays + controls)
        expected = ["unsat"] * len(replays) + ["sat"] * len(controls)
        for cmd in ([[program], ["z3", "-in"]] if z3 else [[program]]):
            got = execute(cmd, batch).split()
            assert len(got) == len(expected), (cmd, len(got))
            for index, (answer, want) in enumerate(zip(got, expected)):
                assert answer == want, (cmd, flags, index, answer, want)
    print(f"PASS {len(replays)} scoped explanations and {len(controls)} SAT controls per mode")
