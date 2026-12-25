"""Measure the same labelled queries before and after packing deferred syntax."""
import argparse
import json
from pathlib import Path
import platform
from statistics import median
import tempfile

from assignment_pair import BASE, SOURCE
from fetch import HERE, digest
from holdout_run import SOLVER
from lifetimes import supervisor, trial
from model_label_lifetimes import workload
from run import source_digest


def nested(count, depth):
    """Retain count distinct names, introduced depth at a time."""
    assert count % depth == 0
    lines = ["(set-logic QF_BV)(set-option :produce-models true)(declare-const x Bool)",
             "(check-sat-assuming (x))"]
    expected = ["sat"]
    for i in range(0, count, depth):
        term = "(! " * depth + "x" + "".join(f" :named n{j})" for j in range(i, i + depth))
        lines.append(f"(get-value ({term}))")
        expected.append(f"(({term} true))")
    names = " ".join(f"n{i}" for i in range(count))
    lines.extend(["(check-sat-assuming ((not x)))", f"(get-value ((or {names})))",
                  f"(assert (distinct n0 n{count-1}))(check-sat)"])
    expected.extend(["sat", f"(((or {names}) false))", "unsat"])
    return "\n".join(lines) + "\n", "\n".join(expected) + "\n"


def cases():
    yield "explicit", workload(8192, False)
    yield "inline", workload(8192, True)
    yield "nested", nested(8192, 64)
    yield "deep", nested(8192, 8192)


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
        for name, (text, answers) in cases():
            script = Path(tmp) / (name + ".smt2")
            script.write_text(text)
            report["inputs"][name] = digest(script)
            runs = report["runs"][name] = {k: [] for k in tools}
            for i in range(4):
                for key in (list(tools) if i % 2 == 0 else reversed(tools)):
                    runs[key].append(trial(tools[key], script, answers, helper))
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
