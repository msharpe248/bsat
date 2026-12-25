"""Exercise explanation lifetimes across interrupted bit-vector queries."""
from itertools import product
from pathlib import Path
from typing import NamedTuple

from test_conflicts import REQUESTS, selection
from test_explanations import ASSUME, CORE, HISTORY
from test_info import REASON, STATUS
from test_models import execute, parse, sexpr

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/recovery.smt2"
MODES = ([], ["--simplify"], ["--incremental"], ["--incremental", "--simplify"])
LIMIT = ["--max-wires", "64"]
WIDE = "(bvult a b)"


class Check(NamedTuple):
    active: dict
    assumptions: list
    answer: str
    limited: bool
    requests: list


def session(width, first, options):
    other = "y" if first == "x" else "x"
    declarations = ["(set-logic QF_BV)", "(declare-const x (_ BitVec 2))",
                    "(declare-const y (_ BitVec 2))", f"(declare-const a (_ BitVec {width}))",
                    f"(declare-const b (_ BitVec {width}))"]
    names = {"low-x": "(bvult x #b10)", "low-y": "(bvult y #b10)"}
    script = [*options, HISTORY, "(set-option :produce-models true)", *declarations]
    script += [f"(assert (! {term} :named {name}))" for name, term in names.items()]
    checks = []

    def check(assumptions, answer, scoped=False, reverse=False):
        # The wide comparison is reachable either from the assumption
        # list or from an assertion. Only those checks exceed the limit.
        limited = scoped or WIDE in assumptions
        active = names.copy()
        if scoped:
            active["wide"] = WIDE
        requests = [req for flag, req in zip((CORE, ASSUME), REQUESTS) if flag in options]
        if reverse:
            requests.reverse()
        script.append(f"(check-sat-assuming ({' '.join(assumptions)}))" if assumptions else "(check-sat)")
        if limited:
            script.extend([STATUS, REASON, "(get-assertions)"])
        elif answer == "unsat":
            script.extend(requests)
        else:
            script.append("(get-value (x y))")
        checks.append(Check(active, assumptions, answer, limited, requests))

    conflict = [f"(= {first} #b11)"]
    check(conflict, "unsat")
    check([WIDE], "sat")
    check([f"(= {other} #b10)"], "unsat", reverse=True)
    script.extend(["(push 1)", f"(assert (! {WIDE} :named wide))"])
    if width == 257:
        check(conflict, "unsat", scoped=True)
    else:
        check([], "sat", scoped=True)
    script.append("(pop 1)")
    check(conflict, "unsat")
    check(["(= x #b00)", "(= y #b01)"], "sat")
    return script, declarations, checks


def replay_batches(program):
    cases = [session(*args) for args in product((257, 65), "xy", ((CORE, ASSUME), (CORE,), (ASSUME,)))]
    assert EXAMPLE.read_text().splitlines() == [t for t in cases[0][0] if t != REASON]
    script = "\n(reset)\n".join("\n".join(lines) for lines, _, _ in cases)
    plain = "\n".join(line for line in script.splitlines() if not line.startswith("(get-"))
    full = [q.answer for _, _, checks in cases for q in checks]
    limited = ["unknown" if q.limited else q.answer for _, _, checks in cases for q in checks]
    for flags in MODES:
        cmd = [program, "--strict-order", *flags]
        assert execute(cmd, plain).split() == full, flags
        assert execute(cmd + LIMIT, plain).split() == limited, flags
        replies = iter(parse(execute(cmd + LIMIT, script)))
        replays, expected = [], []
        for i, (_, declarations, checks) in enumerate(cases):
            for j, (active, assumptions, answer, stopped, requests) in enumerate(checks):
                where = (flags, i, j)
                assert next(replies) == ("unknown" if stopped else answer), where
                if stopped:
                    assert next(replies) == [":status", "unknown"], where
                    assert next(replies) == [":reason-unknown", "translation-limit"], where
                    asserted = [f"(! {t} :named {n})" for n, t in active.items()]
                    assert list(map(sexpr, next(replies))) == asserted, where
                    # Independently decide the whole interrupted query without limits.
                    terms = [*active.values(), *assumptions]
                elif answer == "unsat":
                    result = {request: next(replies) for request in requests}
                    core = result.get(REQUESTS[0], list(active))
                    failed = result.get(REQUESTS[1], assumptions)
                    terms = selection(core, failed, active, assumptions, where)
                else:
                    assert next(replies) == [["x", "#b00"], ["y", "#b01"]], where
                    continue
                replays.append("\n".join([*declarations, *(f"(assert {t})" for t in terms), "(check-sat)"]))
                expected.append(answer)
        assert next(replies, None) is None
        yield flags, "\n(reset)\n".join(replays), expected


def rejections(run, cmd):
    # The CLI exits on errors. Start a separate process for each rejected
    # request. Compare the output up to the error with the valid session.
    lines = EXAMPLE.read_text().splitlines()
    valid = execute(cmd, "\n".join(lines)).splitlines()

    def reject(end, request, error):
        prefix = lines[:end]
        count = sum(t.startswith(("(check-", "(get-")) for t in prefix)
        run(cmd, "\n".join([*prefix, request]), " ".join(valid[:count]).split(), error)

    for index, line in enumerate(lines):
        if line == STATUS:
            for request in REQUESTS:
                reject(index, request, "current UNSAT")
                reject(index + 2, request, "current UNSAT")
            reject(index, "(get-model)", "current SAT")
        elif line in REQUESTS and lines[index-1].startswith("(check-"):
            reject(index, REASON, "current UNKNOWN")
    reject(len(lines), REASON, "current UNKNOWN")


def verify(run, program, z3):
    for flags, text, expected in replay_batches(program):
        run([program], text, expected)
        if z3:
            run(["z3", "-in"], text, expected)
        rejections(run, [program, "--strict-order", *flags, *LIMIT])
    print("PASS 36 explanations and 24 interrupted queries per mode with fresh replay")
