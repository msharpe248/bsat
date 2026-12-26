"""Scoped exports, table projection and checks against live solver responses."""
from pathlib import Path
import subprocess

from check_boolean import Mismatch
from check_session import verify_session
from theory_projection import possible, sessions

EXAMPLES = Path(__file__).resolve().parents[1]/"examples"
REUSE = """(set-logic QF_BV)
(declare-const a Bool)
(define-fun use ((b Bool)) Bool (and a b))
(push 2)
(declare-const b Bool)
(assert (let ((a false) (c a)) (and (use b) c (not a))))
(check-sat)
(check-sat-assuming ((not a)))
(pop 1)
(declare-const b (_ BitVec 3))
(assert (= b #b101))
(check-sat-assuming ((not a)))
(pop 1)
(check-sat-assuming ((use a) (not a)))
(check-sat-assuming ())
(reset-assertions)
(declare-const a Bool)
(assert (not a))
(check-sat-assuming (a))
(check-sat)
"""


def cases():
    yield (EXAMPLES/"session-check.smt2").read_text(), "sat unsat sat unsat sat".split()
    yield (EXAMPLES/"table-check.smt2").read_text(), "sat sat unsat unsat sat".split()
    yield REUSE, "sat unsat sat unsat sat unsat sat".split()
    for problem in sessions():
        yield problem.script(), ["sat" if possible(step, None) else "unsat" for step in problem.steps]


def reject(script, exports, reason):
    try:
        verify_session(script, exports)
    except ValueError as error:
        assert reason in str(error), (reason, error)
        return
    raise AssertionError(f"accepted invalid session: {reason}")


def verify(program, export_queries):
    prefix = "(set-logic QF_BV)"
    for body, reason in [
        ("(pop 1)", "underflow"),
        ("(push 1)(declare-const a Bool)(pop 1)(assert a)", "unknown atom"),
        ("(define-fun f ((x Bool)) Bool #b1)", "result sort"),
        ("(define-fun f ((x Bool)) Bool x)(assert (f #b1))", "parameter sort"),
        ("(assert (let ((a true) (a false)) a))", "duplicate binding"),
        ("(check-sat)", "missing export"),
    ]:
        reject(prefix + body, [], reason)
    reject("(set-logic QF_UFBV)(declare-fun f ((_ BitVec 7)) Bool)", [], "table limit")
    for flags in ([], ["--simplify"], ["--incremental"], ["--incremental","--simplify"]):
        total = 0
        for i, (script, expected) in enumerate(cases()):
            cmd = [program, "--strict-order", *flags]
            exports = export_queries(cmd, script, expected)
            assert verify_session(script, exports) == expected
            solver = Path(program).with_name("bsat-smt")
            if solver.exists():
                p = subprocess.run([solver, *cmd[1:]], input=script, text=True,
                                   capture_output=True, check=True, timeout=15)
                assert not p.stderr and p.stdout.split() == expected, p
            if i < 2:
                # A stale query after pop, or a dropped theory constraint.
                bad = exports.copy()
                bad[-1] = exports[-2]
                try:
                    verify_session(script, bad)
                except Mismatch:
                    pass
                else:
                    raise AssertionError("stale query accepted")
                reject(script, exports[:-1], "missing export")
                reject(script, exports + exports[:1], "wrong number")
                changed = (script.replace("(bvadd v #x1)", "(bvadd v #x2)") if i == 0
                           else script.replace("(distinct (select a y)", "(= (select a y)"))
                # Both exports can be SAT yet accept different assignments.
                reject(changed, exports, "source=")
            total += len(expected)
        print(f"PASS {total} scoped and finite table translations", *flags)
