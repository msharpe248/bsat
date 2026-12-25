"""Compare a long sequence of labelled assumptions with explicit definitions."""
import argparse
import json
from pathlib import Path
import platform
from statistics import median
import tempfile

from fetch import HERE, digest
from holdout_run import SOLVER
from lifetimes import supervisor, trial
from run import source_digest


def workload(rounds, inline):
    lines = ["(set-logic QF_BV)(set-option :produce-models true)(declare-const x (_ BitVec 16))"]
    expected = []
    for i in range(rounds):
        # Only x = 0 is shared. Each check starts with a different
        # temporary constraint, which can be retired after get-value.
        name = f"n{i}"
        body = "(= x #x0000)"
        if inline:
            term = f"(! {body} :named {name})"
        else:
            lines.append(f"(define-const {name} Bool {body})")
            term = name
        value = "false" if i else "true"
        lines.append(f"(check-sat-assuming ((= x #x{i:04x}) (= {term} {value})))")
        lines.append(f"(get-value (n0 {name}))")
        expected.extend(["sat", f"((n0 {value}) ({name} {value}))"])
    lines.append(f"(check-sat-assuming (n0 (not n{rounds-1})))")
    expected.append("unsat")
    return "\n".join(lines) + "\n", "\n".join(expected) + "\n"


def compare(rounds, trials):
    report = dict(host=platform.node().split(".")[0], sources=source_digest(),
                  runner=digest(Path(__file__)), harness=digest(HERE / "lifetimes.py"),
                  solver=digest(SOLVER), rounds=rounds,
                  trials=trials, inputs={}, runs={})
    with tempfile.TemporaryDirectory() as tmp:
        helper = supervisor(tmp)
        if helper:
            report["measure"] = digest(HERE / "measure.c")
        scripts = {}
        for name in ("explicit", "inline"):
            text, answers = workload(rounds, name == "inline")
            script = Path(tmp) / (name + ".smt2")
            script.write_text(text)
            report["inputs"][name] = digest(script)
            report["runs"][name] = []
            scripts[name] = script, answers
        order = list(scripts)
        for i in range(trials):
            for name in (order if i % 2 == 0 else reversed(order)):
                script, answers = scripts[name]
                report["runs"][name].append(trial(SOLVER, script, answers, helper))
        for name, rows in report["runs"].items():
            print(name, median(r["wall_s"] for r in rows), max(r["peak_rss_kib"] for r in rows))
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    cli.add_argument("--rounds", type=int, default=8192)
    cli.add_argument("--trials", type=int, default=4)
    args = cli.parse_args()
    if not 1 <= args.rounds <= 65536 or args.trials < 1:
        cli.error("expected 1..65536 rounds and at least one trial")
    if args.output.exists():
        cli.error("choose a new report path")
    data = compare(args.rounds, args.trials)
    with args.output.open("x") as out:
        json.dump(data, out, indent=2)
        out.write("\n")
