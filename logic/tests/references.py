"""Optional cross-check of the SMT-LIB frontend with Z3 and cvc5."""

import random
import re
import subprocess
from pathlib import Path

import cvc5

from memory_projection import sessions as memory_sessions
from sparse_projection import sessions as sparse_sessions
from test_arithmetic_check import check_references as check_arithmetic_references
from test_boolean import check_interpreter
from test_order_check import check_references as check_order_references
from test_overflow_check import check_references as check_overflow_references
from test_rotate_check import check_references as check_rotate_references
from test_product_division import check_references as check_products_references
from test_shift_check import check_references as check_shift_references
from test_word_check import check_interpreter as check_word_interpreter
from test_conflicts import replay_batches
from test_recovery import replay_batches as recovery_batches
from theory_projection import check_replies, live_sessions
from wide_cases import WIDTHS, binary, check_words
from word_projection import sessions as word_sessions

LOGIC = Path(__file__).resolve().parents[1]


def run_bsat(script, *flags):
    return subprocess.run(
        [LOGIC / "build/release/bsat-smt", *flags], input=script, text=True, check=True,
        capture_output=True, timeout=20
    ).stdout


def run_incremental(script):
    return run_bsat(script, "--simplify", "--incremental")


def run_cvc5(script, *, expand_terms=False):
    manager = cvc5.TermManager()
    solver = cvc5.Solver(manager)
    solver.setOption("incremental", "true")
    if expand_terms:
        # Echo requested expressions without introducing local let names.
        solver.setOption("dag-thresh", "0")
    parser = cvc5.InputParser(solver)
    parser.setStringInput(cvc5.InputLanguage.SMT_LIB_2_6, script, "overflow")
    output = []
    while True:
        command = parser.nextCommand()
        if command.isNull():
            return "".join(output)
        output.append(command.invoke(solver, parser.getSymbolManager()))


def check_word_functions():
    # cvc5 prints indexed constants in binary. Use that spelling for
    # get-value so we can compare the returned terms exactly as requested.
    def literal(match):
        return binary(int(match[1]), int(match[2]))

    problems = word_sessions()
    for problem in problems:
        problem.observed = [re.sub(r"\(_ bv(\d+) (\d+)\)", literal, t) for t in problem.observed]
    for logic, group in [("QF_UFBV", problems), ("QF_AUFBV", memory_sessions()),
                         ("sparse", sparse_sessions())]:
        script, expected = live_sessions(group, models=True)
        output = run_cvc5(script, expand_terms=True)
        models = check_replies(output, expected)
        print(f"PASS cvc5 checked {len(expected)} {logic} answers, {models} models")


def check_explanations():
    for flags, replays, controls in replay_batches(LOGIC / "build/release/bsat-smt"):
        output = run_cvc5("\n(reset)\n".join(replays + controls))
        assert output.split() == ["unsat"] * len(replays) + ["sat"] * len(controls), flags
    print(f"PASS cvc5 replayed {len(replays)} scoped explanations and {len(controls)} controls per mode")


def check_recovery():
    for flags, script, expected in recovery_batches(LOGIC / "build/release/bsat-smt"):
        assert run_cvc5(script).split() == expected, flags
    print(f"PASS cvc5 checked {len(expected)} explanation and recovery replays per mode")


def run_z3(script):
    return subprocess.run(
        ["z3", "-in"], input=script, text=True, capture_output=True, check=True, timeout=20
    ).stdout


def validate(run, script, width):
    # Only recognize the two get-value pairs in this particular lesson.
    output = run(script)
    normalized = re.sub(
        r"#(?:b[01]+|x[0-9a-fA-F]+)",
        lambda m: str(int("0" + m[0][1:], 0)),
        output,
    )
    expected = f"sat ((x {2**width - 1}) ((bvadd x 1) 0)) unsat"
    if " ".join(normalized.split()) != expected:
        raise ValueError(f"{run.__name__} at width {width} returned {output!r}")


def generated_queries(count, arithmetic=False):
    """One deterministic session with shared declarations and independent scopes."""
    rng = random.Random(783 if arithmetic else 782)

    def word(depth):
        if not depth or rng.randrange(3) == 0:
            return rng.choice(["x", "y", f"(_ bv{rng.randrange(16)} 4)"])
        a, b = word(depth - 1), word(depth - 1)
        if arithmetic:
            op = rng.choice(["bvsub", "bvneg", "bvmul", "bvudiv", "bvurem", "bvsdiv",
                             "bvsrem", "bvsmod", "bvshl", "bvlshr", "bvashr"])
            return f"(bvneg {a})" if op == "bvneg" else f"({op} {a} {b})"
        if rng.randrange(2):
            return f"(bvadd {a} {b})"
        return f"(ite {formula(depth - 1)} {a} {b})"

    def formula(depth):
        if not depth:
            return rng.choice(["p", "q", "true", "false"])
        if rng.randrange(2):
            op = rng.choice(["bvult", "=", "distinct"] if not arithmetic else [
                "=", "distinct", "bvule", "bvugt", "bvuge", "bvslt", "bvsle", "bvsgt",
                "bvsge", "bvuaddo", "bvsaddo", "bvusubo", "bvssubo", "bvumulo", "bvsmulo",
                "bvsdivo", "bvnego"])
            if op == "bvnego":
                return f"(bvnego {word(depth - 1)})"
            return f"({op} {word(depth - 1)} {word(depth - 1)})"
        op = rng.choice(["not", "and", "or", "xor", "=>", "=", "ite"])
        arity = 1 if op == "not" else 3 if op == "ite" else rng.choice([2, 3])
        args = " ".join(formula(depth - 1) for _ in range(arity))
        return f"({op} {args})"

    lines = ["(set-logic QF_BV)", "(declare-const p Bool)", "(declare-const q Bool)",
             "(declare-const x (_ BitVec 4))", "(declare-const y (_ BitVec 4))",
             "(define-fun choose ((b Bool) (u Bool) (v Bool)) Bool (ite b u v))",
             "(define-fun invert ((a Bool)) Bool (choose a false true))"]
    for _ in range(count):
        lines.extend(["(push 1)", f"(assert (invert (invert {formula(4)})))",
                      f"(assert (let ((p q) (q p)) {formula(4)}))",
                      "(check-sat)", "(pop 1)"])
    return "\n".join(lines + ["(exit)"])


def main():
    check_interpreter(run_z3, run_cvc5)
    check_word_interpreter(run_z3, run_cvc5)
    check_order_references(run_z3, run_cvc5)
    check_arithmetic_references(run_z3, run_cvc5)
    check_overflow_references(run_z3, run_cvc5)
    check_shift_references(run_z3, run_cvc5)
    check_rotate_references(run_z3, run_cvc5)
    check_products_references(run_z3, run_cvc5)
    check_word_functions()
    check_explanations()
    check_recovery()
    template = (LOGIC / "examples/overflow.smt2").read_text(encoding="utf-8")
    scopes = (LOGIC / "examples/scopes.smt2").read_text(encoding="utf-8")
    expected = "sat ((local true) (remote false)) unsat sat ((local false) (remote true))"
    count = 256
    scripts = [generated_queries(count), generated_queries(count, arithmetic=True)]
    reference = None
    for run in (run_z3, run_cvc5, run_bsat, run_incremental):
        pairs = check_words(run)
        widths = list(range(1, 65)) + [w for w in WIDTHS if w > 64]
        for width in widths:
            script = template
            if width != 8:
                script = script.replace("BitVec 8", f"BitVec {width}")
                script = script.replace("#x01", "#b" + "1".zfill(width))
                script = script.replace("#xff", "#b" + "1" * width)
            validate(run, script, width)
        if " ".join(run(scopes).split()) != expected:
            raise ValueError(f"{run.__name__} gave unexpected scoped values")
        statuses = []
        for script in scripts:
            replies = run(script).split()
            if len(replies) != count or set(replies) != {"sat", "unsat"}:
                raise ValueError(f"{run.__name__} returned unexpected statuses: {replies[:10]}")
            statuses.extend(replies)
        if reference is None:
            reference = statuses
        for index, (answer, target) in enumerate(zip(statuses, reference)):
            if answer != target:
                query = scripts[index // count].split("(push 1)")[index % count + 1].split("(pop 1)")[0]
                raise ValueError(f"{run.__name__} query {index} gave {answer}, expected {target}: {query}")
        print(f"PASS: {run.__name__} {pairs} word pairs, {len(widths)} overflow widths, scopes and {len(statuses)} generated queries "
              f"({statuses.count('sat')} SAT, {statuses.count('unsat')} UNSAT)")


if __name__ == "__main__":
    main()
