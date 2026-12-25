"""Compare a long sequence of labelled model requests with explicit definitions."""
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
    body = "(= x #x0000)"
    if not inline:
        lines.extend(f"(define-const n{i} Bool {body})" for i in range(rounds))
    lines.append("(check-sat-assuming ((= x #x0000)))")
    expected = ["sat"]
    for i in range(rounds):
        # Each request has a different unlabelled prefix. Only the names
        # and their shared body should survive the individual requests.
        prefix = f"(= x #x{i:04x})"
        term = f"(! {body} :named n{i})" if inline else f"n{i}"
        lines.append(f"(get-value ({prefix} {term}))")
        expected.append(f"(({prefix} {'false' if i else 'true'}) ({term} true))")
    lines.extend(["(check-sat-assuming ((= x #x0001)))",
                  f"(get-value (n0 n{rounds-1}))",
                  f"(check-sat-assuming (n0 (not n{rounds-1})))"])
    expected.extend(["sat", f"((n0 false) (n{rounds-1} false))", "unsat"])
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
