"""Measure optional assertion retention and repeated pops, checking every reply."""
import argparse
import json
from pathlib import Path
import platform
from statistics import median
import tempfile

from assertion_pair import BASE, SOURCE
from fetch import HERE, digest
from holdout_run import SOLVER
from lifetimes import supervisor, trial
from run import source_digest


def workload(groups, retain):
    # Keep the same 8,192 assertion occurrences active together or in
    # 128 separate scopes. Use distinct labels on identical formulas.
    lines = ["(set-logic QF_UF)"]
    if retain:
        lines.append("(set-option :produce-assertions true)")
    lines.extend(["(declare-const x Bool)", "(assert x)"])
    answers = []
    size = 8192 // groups
    for group in range(groups):
        lines.append("(push 1)")
        terms = [f"(! (or x (not x)) :named n{group*size+i})" for i in range(size)]
        lines.extend(f"(assert {term})" for term in terms)
        lines.append("(check-sat-assuming ((not x)))")
        answers.append("unsat")
        if retain:
            lines.append("(get-assertions)")
            answers.append("(x " + " ".join(terms) + ")")
        lines.append("(pop 1)")
        if retain:
            lines.append("(get-assertions)")
            answers.append("(x)")
    lines.append("(check-sat)")
    answers.append("sat")
    return "\n".join(lines) + "\n", "\n".join(answers) + "\n"


def compare(control):
    if source_digest(control) != BASE or source_digest() != SOURCE:
        raise ValueError("unexpected solver sources")
    tools = {"before": control / "logic/build/release/bsat-smt", "after": SOLVER}
    report = dict(host=platform.node().split(".")[0], control=BASE, sources=SOURCE,
                  runner=digest(Path(__file__)), harness=digest(HERE / "lifetimes.py"),
                  tools={k: digest(v) for k, v in tools.items()}, inputs={}, runs={})
    with tempfile.TemporaryDirectory() as tmp:
        helper = supervisor(tmp)
        if helper:
            report["measure"] = digest(HERE / "measure.c")
        for name, groups in (("together", 1), ("scoped", 128)):
            runs = report["runs"][name] = {"before": [], "after": [], "retained": []}
            inputs = report["inputs"][name] = {}
            cases = {}
            for retain in (False, True):
                script = Path(tmp) / f"{name}-{retain}.smt2"
                text, expected = workload(groups, retain)
                script.write_text(text)
                inputs["on" if retain else "off"] = digest(script)
                cases[retain] = script, expected
            for i in range(6):
                order = list(runs)
                j = i % 3
                order = order[j:] + order[:j]
                for key in (order if i < 3 else reversed(order)):
                    script, expected = cases[key == "retained"]
                    runs[key].append(trial(tools.get(key, SOLVER), script, expected, helper))
            for key, rows in runs.items():
                print(name, key, median(r["wall_s"] for r in rows), max(r["peak_rss_kib"] for r in rows))
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("control", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    if args.output.exists():
        cli.error("choose a new report path")
    data = compare(args.control)
    with args.output.open("x") as out:
        json.dump(data, out, indent=2)
        out.write("\n")
