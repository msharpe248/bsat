"""Check each changed translation against the original source on macOS."""
import argparse
import json
from pathlib import Path

from fetch import digest
from holdout import ROOT, require
from holdout2 import ROOT as SECOND
from holdout_run import save
from release import files
from run import source_digest
from timed import local, outcome, setup
from word_study import GATES, selection

LIMIT = 30


def check(control, dimacs, output):
    comparisons = json.loads(dimacs.read_text())
    require(not output.exists() and source_digest(control) == comparisons["control"] == GATES and
            comparisons["sources"] == source_digest(), "control, candidate or output")
    commands = setup(True)
    commands["before"] = [control / "logic/build/release/bsat-smt", "--simplify"]
    changed = {k for k, (a, b) in comparisons["rows"].items() if a != b}
    rows = {}
    for group in ("focus", "neighbors", "others", "second"):
        for case in files() if group == "second" else selection(group, "loops"):
            key = case["sha256"]
            if key not in changed:
                continue
            path = (SECOND if group == "second" else ROOT) / (key + ".smt2")
            require(digest(path) == key and case["expected"] == "unsat", key)
            rows[key] = {}
            # The paired Linux trials already cover the first sample.
            modes = ["bitwuzla"] if group != "second" else ["bitwuzla", "before", "simplify"]
            for mode in modes:
                m, out, err, late = local([*commands[mode], path], LIMIT)
                status = outcome(m, out, err, late, "unsat")
                require(status in ("match", "timeout"), (key, mode, out[:64], err[:64]))
                rows[key][mode] = dict(**m, outcome=status, reply=out.decode())
                print(Path(case["path"]).name, mode, status, flush=True)
    require(set(rows) == changed, "missing source check")
    save(output, dict(runner=digest(Path(__file__)), dimacs=digest(dimacs), limit_s=LIMIT,
                      tools={k: digest(commands[k][0]) for k in ("bitwuzla", "before", "simplify")}), rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("control", type=Path)
    parser.add_argument("dimacs", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    check(args.control.resolve(), args.dimacs, args.output)
