"""Check every depth reply for unit and compressed pushes, measuring time and RSS."""
import argparse
import json
from pathlib import Path
import platform
from statistics import median
import tempfile

from info_pair import BASE, SOURCE
from fetch import HERE, digest
from holdout_run import SOLVER
from lifetimes import supervisor, trial
from run import source_digest


def workload(levels, inspect):
    # Equal physical stack sizes. Compare unit pushes with very large
    # compressed ones and validate both directions using Python integers.
    lines = ["(set-logic QF_BV)"]
    answers = []
    depth = 0
    for op, step in (("push", levels), ("pop", -levels)):
        for i in range(8192):
            lines.append(f"({op} {levels})")
            depth += step
            if inspect:
                lines.append("(get-info :assertion-stack-levels)")
                answers.append(f"(:assertion-stack-levels {depth})")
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
        for name, levels in (("unit", 1), ("compressed", 2**64 - 1)):
            runs = report["runs"][name] = {"before": [], "after": [], "inspected": []}
            inputs = report["inputs"][name] = {}
            cases = {}
            for inspect in (False, True):
                script = Path(tmp) / f"{name}-{inspect}.smt2"
                text, expected = workload(levels, inspect)
                script.write_text(text)
                inputs["on" if inspect else "off"] = digest(script)
                cases[inspect] = script, expected
            for i in range(6):
                order = list(runs)
                j = i % 3
                order = order[j:] + order[:j]
                for key in (order if i < 3 else reversed(order)):
                    script, expected = cases[key == "inspected"]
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
