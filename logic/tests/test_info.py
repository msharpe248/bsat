"""Check solver information, option responses and compressed scope counts."""
from pathlib import Path
from random import Random
import re

ROOT = Path(__file__).resolve().parents[2]
LEVEL = "(get-info :assertion-stack-levels)"
STATUS = "(get-info :status)"
STATS = "(get-info :all-statistics)"
REASON = "(get-info :reason-unknown)"
ON = "(set-option :print-success true)"


def depths():
    # Check carries, borrows and partial pops across records independently
    # of the implementation's counter representation.
    rng = Random(7001)
    limit = 2**64 - 1
    depth = 0
    script, expected = [], []
    for i in range(4096):
        if i % 256 == 255:
            script.append(rng.choice(["(reset)", "(reset-assertions)"]))
            depth = 0
        else:
            n = rng.choice([0, 1, 10**18 - 1, 10**18, limit, rng.getrandbits(64)])
            if depth and rng.randrange(2):
                n = min(n, depth)
                depth -= n
                script.append(f"(pop {n})")
            else:
                depth += n
                script.append(f"(push {n})")
        script.append(LEVEL)
        expected.append(f"(:assertion-stack-levels {depth})")
    return "".join(script), "\n".join(expected) + "\n"


def check(run):
    version = (ROOT / "competition/c/VERSION").read_text().strip()
    run('(set-info :name "file")(get-info :name)(get-info :authors)'
        '(get-info :version)(get-info :error-behavior)',
        output=f'(:name "BSAT")\n(:authors "Michael Sharpe")\n(:version "{version}")\n'
               '(:error-behavior immediate-exit)\n')
    script, expected = depths()
    run(script, output=expected)
    run("(push 1000000000000000000)(pop 1000000000000000001)", error="scope", output="")
    run("(push 18446744073709551616)", error="64 bits", output="")
    for cmd in ("(get-info :)", "(get-info name)", "(get-info :a:b)", '(get-info ":name")',
                "(get-info |:name|)", "(get-info (:name))", "(get-option ::models)"):
        run(cmd, error="keyword", output="")
    for cmd in ("(get-info)", "(get-info :name :version)"):
        run(cmd, error="arity", output="")

    # Supported output changes take effect on the command itself.
    run(ON + '(get-option :print-success)(set-info :status sat)(set-logic ALL)'
        '(declare-sort T 0)(define-sort B () Bool)(declare-fun f (T) B)'
        '(declare-const a (Array (_ BitVec 4) (_ BitVec 4)))'
        '(define-const y Bool true)(define-fun g ((x B)) B (not x))'
        '(push 2)(assert (g false))(pop 1)(reset-assertions)(get-option :print-success)'
        '(echo "ok")(reset)(get-option :print-success)(exit)',
        output="success\ntrue\n" + "success\n"*12 + 'true\n"ok"\nfalse\n')
    run(ON + "(assert #x0)", error="sort", output="success\n")
    run("(set-option :print-success 1)", error="true or false", output="")
    for key, default in [("produce-proofs", "false"), ("global-declarations", "false"),
                         ("random-seed", "0"), ("reproducible-resource-limit", "0"),
                         ("verbosity", "0")]:
        run(ON + f"(get-option :{key})(set-option :{key} {default})(get-option :{key})",
            output=f"success\n{default}\nunsupported\n{default}\n")
    run("(set-option :produce-models true)(declare-const x Bool)(check-sat-assuming (x))" +
        ON + "(get-info :future)(get-option :other)(set-option :bad true)(get-value (x))(exit)",
        output="sat\nsuccess\nunsupported\nunsupported\nunsupported\n((x true))\nsuccess\n")

    run("(set-info :status unsat)" + STATUS + "(check-sat)(set-info :status unsat)" + STATUS +
        "(push 0)" + STATUS + "(assert false)(check-sat)" + STATUS + "(reset)" + STATUS,
        output="(:status unknown)\nsat\n(:status sat)\n(:status unknown)\nunsat\n"
               "(:status unsat)\n(:status unknown)\n")
    run("(set-logic ALL)(declare-sort T 0)(declare-const t T)"
        "(declare-fun f (T) (_ BitVec 4))(declare-const a (Array (_ BitVec 4) (_ BitVec 4)))"
        "(assert (distinct (select (store a #x0 (f t)) #x0) (f t)))(check-sat)", output="unsat\n")
    for before, reply in [("", ""), ("(check-sat)", "sat\n"), ("(assert false)(check-sat)", "unsat\n")]:
        run(before + REASON, error="current UNKNOWN", output=reply)
    for change in ["(push 1)", "(declare-const z Bool)", "(reset-assertions)", "(reset)", "(assert true)"]:
        run("(check-sat)" + change + STATS, error="current check", output="sat\n")
    run("(check-sat)" + STATS, "--cnf-stats", error="current check", output="variables 1 clauses 2\n")

    limited = "(declare-const x Bool)(assert x)(check-sat)"
    run(limited + STATUS + REASON + STATS + "(reset-assertions)(check-sat)" + REASON,
        "--max-wires", "1", error="current UNKNOWN",
        output="unknown\n(:status unknown)\n(:reason-unknown translation-limit)\n"
               "(:conflicts 0 :decisions 0 :propagations 0)\nsat\n")
    run(limited + "(push 1)" + REASON, "--max-wires", "1", error="current UNKNOWN", output="unknown\n")

    example = (ROOT / "logic/examples/solver-info.smt2").read_text()
    for flags in [(), ("--incremental",), ("--simplify",), ("--incremental", "--simplify")]:
        run(example, *flags, output='(:name "BSAT")\nfalse\n' + 'success\n'*5 +
            '(:assertion-stack-levels 0)\n(:assertion-stack-levels 3)\nunsat\n(required)\n'
            '(:status unsat)\n(:assertion-stack-levels 2)\nsat\n(:status sat)\n((x false))\n'
            '(:assertion-stack-levels 0)\n')
        # The final internal trial finds SAT. The public query stays UNSAT.
        result = run("(set-option :produce-unsat-cores true)(declare-const x Bool)"
                     "(assert (! x :named n))(check-sat-assuming ((not x)))" + STATS +
                     "(get-unsat-core)" + STATS + STATUS + "(get-unsat-core)", *flags)
        lines = result.splitlines()
        assert re.fullmatch(r"\(:conflicts \d+ :decisions \d+ :propagations \d+\)", lines[1])
        assert lines == ["unsat", lines[1], "(n)", lines[1], "(:status unsat)", "(n)"]
    print("PASS solver information, options and 4096 depth transitions")


def compare(run, program, z3):
    # Use an explicit stack of small assertion levels as the independent
    # oracle. The bit mask encodes which values of x are still possible.
    rng = Random(7011)
    commands = [ON, "(set-logic QF_UF)", "(declare-const x Bool)"]
    expected = ["success"] * 3
    levels = [3]
    for _ in range(512):
        if len(levels) == 1 or rng.randrange(2):
            n = rng.randint(1, 4)
            levels.extend([levels[-1]] * n)
            commands.append(f"(push {n})")
        else:
            n = rng.randint(1, min(7, len(levels) - 1))
            del levels[-n:]
            commands.append(f"(pop {n})")
        commands.append(LEVEL)
        expected.extend(["success", f"(:assertion-stack-levels {len(levels)-1})"])
        mask = rng.randint(1, 3)
        term = {1: "(not x)", 2: "x", 3: "true"}[mask]
        levels[-1] &= mask
        commands.extend([f"(assert {term})", "(check-sat)"])
        expected.extend(["success", "sat" if levels[-1] else "unsat"])
    commands.append("(exit)")
    expected.append("success")
    script = "\n".join(commands) + "\n"
    answers = "\n".join(expected).split()
    run([program], script, answers)
    run([program, "--incremental", "--simplify"], script, answers)
    if z3:
        run(["z3", "-in"], script, answers)
    print("PASS 512 scoped checks with acknowledgements and depth queries")
