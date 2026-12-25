"""Measure sort aliases and constants with distinct or shared spellings."""
import argparse
import json
from pathlib import Path
import platform
from statistics import median
import tempfile

from namespace_pair import BASE, SOURCE
from fetch import HERE, digest
from holdout_run import SOLVER
from lifetimes import supervisor, trial
from run import source_digest


def workload(groups, shared):
    # Hold 8,192 sort/term pairs either together or 64 at a time.
    # Change only the initial letter of each term for the control.
    lines = ["(set-option :produce-models true)", "(set-logic QF_BV)"]
    answers = []
    prefix = "s" if shared else "x"
    size = 8192 // groups
    for g in range(groups):
        lines.append("(push 1)")
        values = []
        for i in range(size):
            v = f"{prefix}{i}"
            lines.extend([f"(define-sort s{i} () (_ BitVec 8))",
                          f"(declare-const {v} s{i})",
                          f"(assert (= (as {v} s{i}) #x{i%256:02x}))"])
            values.append(f"({v} #b{i%256:08b})")
        names = " ".join(f"{prefix}{i}" for i in range(size))
        lines.extend(["(check-sat)", f"(get-value ({names}))", "(pop 1)"])
        answers.extend(["sat", "(" + " ".join(values) + ")"])
    lines.extend(["(check-sat)", "(get-model)"])
    answers.extend(["sat", "()"])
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
            runs = report["runs"][name] = {"before": [], "after": [], "shared": []}
            inputs = report["inputs"][name] = {}
            cases = {}
            for shared in (False, True):
                script = Path(tmp) / f"{name}-{shared}.smt2"
                text, expected = workload(groups, shared)
                script.write_text(text)
                inputs["on" if shared else "off"] = digest(script)
                cases[shared] = script, expected
            for i in range(6):
                order = list(runs)
                j = i % 3
                order = order[j:] + order[:j]
                for key in (order if i < 3 else reversed(order)):
                    script, expected = cases[key == "shared"]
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
