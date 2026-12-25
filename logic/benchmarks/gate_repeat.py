"""Repeat borderline cases on an isolated core in alternating order."""
import argparse
import json
import os
from pathlib import Path
import platform

from fetch import digest
from holdout import MANIFEST, require, validate
from holdout_run import CORES, SOLVER, save
from run import LIMIT, MEMORY, source_digest
from word_study import GATES, LOOPS, MODES, OVERFLOW, RESIDUAL, selection
import timed


def measure(control, output, loops=False, residual=False, load=False):
    base = RESIDUAL if load else LOOPS if residual else GATES if loops else OVERFLOW
    require(not output.exists() and source_digest(control) == base, "control or output")
    cases = load_cases() if load else residual_cases() if residual else repeat_cases(loops)
    os.sched_setaffinity(0, {CORES[0]})
    commands = timed.setup(False)
    commands.update(before=[control / "logic/build/release/bsat-smt", "--simplify"], after=[SOLVER, "--simplify"])
    header = dict(host=platform.node().split(".")[0], runner=digest(Path(__file__)),
                  sources=source_digest(), control=base, core=CORES[0], address_space=MEMORY,
                  limit_s=LIMIT, tools={name: digest(commands[name][0]) for name in MODES + ["z3"]})
    rows = {}
    for case in cases:
        trials = [timed.run_case(case, MODES[::-1] if j % 2 else MODES, commands, timed.linux) for j in range(6)]
        rows[case["sha256"]] = trials
        print(header["host"], Path(case["path"]).name,
              {n: sum(t["runs"][n]["outcome"] == "match" for t in trials) for n in MODES})
    save(output, header, rows=rows)


def load_cases():
    names = {"ext_con_024_064_0512.smt2", "156.48.1960.36.1721325287.dat.smt2",
             "sine.5.0.i.smt2", "sine.7.0.i.smt2"}
    cases = [c for c in validate(json.loads(MANIFEST.read_text())) if Path(c["path"]).name in names]
    require(len(cases) == len(names), "load repeat selection")
    return cases


def residual_cases():
    names = {"gryzzles.33.lp.smt2", "rand_100_400_1159666138_1.lp.smt2",
             "VS3-benchmark-S1.smt2", "sine.3.0.i.smt2"}
    cases = [c for c in validate(json.loads(MANIFEST.read_text())) if Path(c["path"]).name in names]
    require(len(cases) == len(names), "residual repeat selection")
    return cases


def repeat_cases(loops):
    names = {"156.48.1960.36.1721325287.dat.smt2"}
    if loops:
        names.update(["ext_con_024_064_0512.smt2", "SRAI-SAFE-128-128.smt2"])
        items = validate(json.loads(MANIFEST.read_text()))
    else:
        names.add("gryzzles.37.lp.smt2")
        items = selection("neighbors", "gates")
    cases = [c for c in items if Path(c["path"]).name in names]
    require(len(cases) == len(names) and sum(c["expected"] == "sat" for c in cases) == (1 if loops else 2),
            "repeat selection")
    return cases


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("control", type=Path)
    parser.add_argument("output", type=Path)
    stage = parser.add_mutually_exclusive_group()
    stage.add_argument("--loops", action="store_true")
    stage.add_argument("--residual", action="store_true")
    stage.add_argument("--load", action="store_true")
    args = parser.parse_args()
    measure(args.control.resolve(), args.output, args.loops, args.residual, args.load)
