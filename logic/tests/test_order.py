"""Execution modes and option timing in SMT-LIB 2.7 sections 4.1 and 4.2."""
from pathlib import Path
import re

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
STRICT = "--strict-order"
LOGIC = "(set-logic ALL)"
PRODUCE = ["models", "assignments", "assertions", "unsat-cores", "unsat-assumptions"]
ENABLE = "".join(f"(set-option :produce-{name} true)" for name in PRODUCE)
SAT = "(check-sat)"
UNSAT = "(check-sat-assuming (false))"
STATUS = "(get-info :status)"


def matrix(run):
    # Use an empty assertion stack so that the same check commands can
    # reverse each other. The UNSAT constraint lives only in the assumption.
    modes = {"start": ("", ""), "assert": (LOGIC, ""),
             "sat": (LOGIC + SAT, "sat\n"), "unsat": (LOGIC + UNSAT, "unsat\n")}
    neutral = {"(get-info :name)": '(:name "BSAT")\n', "(get-option :produce-models)": "true\n",
               "(set-info :status unsat)": "", "(set-option :print-success false)": "",
               '(echo "hello")': '"hello"\n', "(reset-assertions)": "", "(reset)": "", "(exit)": ""}
    stack = ["(declare-const x Bool)", "(declare-fun f (Bool) Bool)", "(declare-sort U 0)",
             "(define-const a Bool false)", "(define-fun g ((a Bool)) Bool a)",
             "(define-sort B () Bool)", "(assert true)", "(push 0)", "(pop 0)"]
    model = {"(get-model)": "()\n", "(get-value (true))": "((true true))\n", "(get-assignment)": "()\n"}
    explanation = {"(get-unsat-core)": "()\n", "(get-unsat-assumptions)": "(false)\n"}
    checks = {SAT: "sat\n", UNSAT: "unsat\n"}
    inspect = {"(get-assertions)": "()\n"}
    replies = {**neutral, LOGIC: "", **dict.fromkeys(stack, ""), **model, **explanation, **checks, **inspect}
    inventory = (EXAMPLES / "command-inventory.smt2").read_text()
    names = set(re.findall(r"^\(([a-z-]+)", inventory, re.MULTILINE))
    assert len(replies) == 26 and {re.match(r"\(([a-z-]+)", c)[1] for c in replies} == names
    for mode, (prefix, output) in modes.items():
        allowed = set(neutral)
        if mode == "start":
            allowed.add(LOGIC)
        else:
            allowed.update(stack, checks, inspect)
            if mode == "sat":
                allowed.update(model)
            if mode == "unsat":
                allowed.update(explanation)
        for command, reply in replies.items():
            script = ENABLE + prefix + command + STATUS
            if command not in allowed:
                run(script, STRICT, error=": state:", output=output)
                continue
            status = mode if mode in ("sat", "unsat") else "unknown"
            if command in stack or command in ("(reset)", "(reset-assertions)"):
                status = "unknown"
            elif command in checks:
                status = reply.strip()
            tail = "" if command == "(exit)" else f"(:status {status})\n"
            run(script, STRICT, output=output + reply + tail)


def options(run):
    # Read-only defaults still have both a grammar and a permitted mode.
    flags = ["produce-" + n for n in PRODUCE] + ["interactive-mode"]
    readonly = ["produce-proofs", "global-declarations", "random-seed"]
    for key in flags + readonly:
        number = key == "random-seed"
        value = "43" if number else "true"
        default = "0" if number else "false"
        change = f"(set-option :{key} {value})"
        read = f"(get-option :{key})"
        expected = f"unsupported\n{default}\n" if key in readonly else "true\n"
        run("(reset-assertions)" + change + LOGIC + read, STRICT, output=expected)
        run(LOGIC + change + read, output=expected)
        run(LOGIC + change, STRICT, error="before set-logic")
        run(LOGIC + SAT + "(reset-assertions)" + change, STRICT, error="before set-logic", output="sat\n")
        run(LOGIC + SAT + "(reset)" + change + read, STRICT, output="sat\n" + expected)
        if key in flags:
            run(LOGIC + "(push 0)" + change, error=": state:")
        else:
            run(LOGIC + SAT + change + read, output="sat\n" + expected)

    for key in ["random-seed", "verbosity", "reproducible-resource-limit"]:
        for bad in ["true", "-1", "01", "0.0", "#x1", '"2"', "|3|", "(4)", "9"*64 + "x"]:
            for args in [(), (STRICT,)]:
                run(f"(set-option :{key} {bad})", *args, error=": syntax:")
        run(f"(set-option :{key} {'9'*128})(get-option :{key})", STRICT, output="unsupported\n0\n")
    for key in flags + ["global-declarations", "produce-proofs", "print-success"]:
        for bad in ["1", "|true|", '"false"', "(true)"]:
            run(f"(set-option :{key} {bad})", STRICT, error="true or false")
    for key in ["global-declarations", "produce-proofs"]:
        run(f"(set-option :{key} 0)", error="true or false")
    for key in ["regular-output-channel", "diagnostic-output-channel"]:
        run(f"(set-option :{key} false)", STRICT, error="expected a string")

    # A well-formed, unsupported dynamic option preserves the current result.
    dynamic = ('(set-option :verbosity 1)(set-option :reproducible-resource-limit 10)'
               '(set-option :custom (other true))(set-option :print-success true)'
               '(set-option :regular-output-channel "stdout")'
               '(set-option :diagnostic-output-channel "stderr")(get-option :random-seed)')
    replies = "unsupported\n"*3 + "success\n"*3 + "0\n"
    run(ENABLE + LOGIC + SAT + dynamic + "(get-value (true))", STRICT,
        output="sat\n" + replies + "((true true))\n")
    run(ENABLE + LOGIC + UNSAT + dynamic + "(get-unsat-assumptions)", STRICT,
        output="unsat\n" + replies + "(false)\n")


def check(run):
    matrix(run)
    options(run)
    run(SAT, output="sat\n")
    run(LOGIC + "(reset)" + SAT, STRICT, error="set-logic is required")
    run(LOGIC + "(reset-assertions)" + LOGIC, STRICT, error="logic already selected")
    run("(reset-assertions)" + ENABLE + LOGIC + SAT, STRICT, output="sat\n")
    run(LOGIC + "(set-option :produce-models false)", STRICT, error="before set-logic")
    run(LOGIC + SAT + "(set-option :random-seed -1)", STRICT, error=": syntax:", output="sat\n")
    run(LOGIC + SAT + "(set-option :print-success true)(get-model)", STRICT,
        error="enable :produce-models", output="sat\nsuccess\n")
    limited = ENABLE + LOGIC + "(declare-const x Bool)(assert x)" + SAT
    run(limited + "(set-option :print-success true)(get-info :reason-unknown)"
        "(reset-assertions)(check-sat)", STRICT, "--max-wires", "1",
        output="unknown\nsuccess\n(:reason-unknown translation-limit)\nsuccess\nsat\n")
    run(limited + "(set-option :produce-models true)", STRICT, "--max-wires", "1",
        error="before set-logic", output="unknown\n")
    script = (EXAMPLES / "command-order.smt2").read_text()
    for args in [(), (STRICT,), (STRICT, "--incremental", "--simplify")]:
        run(script, *args, output="sat\nsuccess\n((x true))\nunsat\n((not x))\nsuccess\n"
                                  "true\nsat\nfalse\n(true)\n")
    # The lesson scripts should teach portable ordering. The one legacy
    # label example still needs its independent term expansion flag.
    for example in sorted(EXAMPLES.glob("*.smt2")):
        args = ["--simplify"]
        if example.stem == "expanded-label":
            args.append("--expand-let-names")
        expected = run("", *args, example)
        run("", STRICT, *args, example, output=expected)
    print("PASS 26 commands in four modes and timing of 14 standard option names")


def compare(run, program, z3):
    """Alternate SAT and UNSAT assumptions across repeated solver resets."""
    script, expected = [], []
    for i in range(64):
        bit = "true" if i % 2 else "false"
        x = "x" if i % 2 else "(not x)"
        other = "(not x)" if i % 2 else "x"
        script.extend(["(set-option :produce-models true)", "(set-logic QF_BV)",
                       "(declare-const x Bool)", f"(assert {x})", "(check-sat)",
                       "(set-option :print-success true)", "(get-value (x))",
                       f"(check-sat-assuming ({other}))", "(get-option :produce-models)",
                       "(check-sat)", "(get-value (x))", "(reset-assertions)",
                       "(get-option :produce-models)", "(check-sat)",
                       "(set-option :print-success false)", "(reset)"])
        expected.extend(["sat", "success", f"((x {bit}))", "unsat", "true", "sat",
                         f"((x {bit}))", "success", "true", "sat"])
    text, tokens = "\n".join(script) + "\n", "\n".join(expected).split()
    run([program, STRICT], text, tokens)
    run([program, STRICT, "--incremental", "--simplify"], text, tokens)
    if z3:
        run(["z3", "-in"], text, tokens)
    print("PASS 256 checks through SAT, UNSAT and reset in strict order")
