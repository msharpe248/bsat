"""Profile cases lost on both hosts, separately from the frozen evaluation."""
import argparse
import json
import os
from pathlib import Path
import re

from fetch import digest
from holdout import inputs, require
from holdout_run import SOLVER, check, save
from run import BACKEND, classify, execute, source_digest

MODES = ["default", "simplify"]
TIME = 5
TRIALS = 3


def losses(paths):
    reports = [json.loads(p.read_text()) for p in paths]
    for report in reports:
        check(report)
    return [key for key in reports[0]["rows"]
            if all(r["rows"][key]["default"][0] == "match" and
                   r["rows"][key]["simplify"][0] != "match" for r in reports)]


def run(paths, output):
    os.sched_setaffinity(0, {2})
    keys = losses(paths)
    require(any(json.loads(p.read_text())["tools"]["default"] == digest(SOLVER) for p in paths),
            "solver changed")
    header = dict(decisions=[digest(p) for p in paths], runner=digest(Path(__file__)),
                  sources=source_digest(), backend=digest(BACKEND / "bin/libbsat_logic.so"),
                  binary=digest(SOLVER), cpu=2, wall_s=TIME, trials=TRIALS)
    rows = {}
    for case, path in inputs():
        if case["sha256"] not in keys:
            continue
        modes = rows[case["sha256"]] = {}
        argv = {"default": [SOLVER], "simplify": [SOLVER, "--simplify"]}
        for mode in MODES:
            m, out, err, late = execute([*argv[mode], "--cnf-stats", path], timeout=TIME)
            stats = re.fullmatch(rb"variables (\d+) clauses (\d+)", out)
            require(not m["exit"] and not err and not late and stats, (case["path"], err))
            modes[mode] = dict(variables=int(stats[1]), clauses=int(stats[2]), runs=[])
        for r in range(TRIALS):
            for mode in MODES if r % 2 == 0 else reversed(MODES):
                m, out, err, late = execute([*argv[mode], "--profile", path], timeout=TIME)
                result = classify(m["exit"], out, err, late, case["expected"])
                require(result in ("match", "timeout") and out in (b"", case["expected"].encode()),
                        (case["path"], result))
                modes[mode]["runs"].append(dict(**m, reply=out.decode(), outcome=result,
                                               profile=err.decode()))
        print(case["path"], [(n, [round(t["wall_s"], 4) for t in d["runs"]]) for n, d in modes.items()])
    save(output, header, rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scores", type=Path, nargs=2)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    run(args.scores, args.output)
