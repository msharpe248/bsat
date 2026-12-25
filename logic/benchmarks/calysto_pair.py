"""Retired development comparison on all three groups from lesson 48."""
import argparse
from collections import Counter
from pathlib import Path
import platform
import tempfile

from fetch import digest
from holdout import require
from holdout3 import ROOT
from holdout_run import CORES, SOLVER, parallel, save
import holdout_verify
from release import FOURTH, THIRD, check_row, files
from run import BACKEND, source_digest
import timed

MODES = ["before", "after", "bitwuzla"]


def order(i, j):
    start = (i // len(CORES) + i % len(CORES) + j) % len(MODES)
    return MODES[start:] + MODES[:start]


def measure(control, output, *, stage=None):
    from eventlog_profile import BASE as EVENTLOG_BASE
    from watch_study import BASE as WATCH_BASE
    from growth_study import BASE as GROWTH_BASE
    from arena_study import BASE as ARENA_BASE
    from unit_study import BASE as UNIT_BASE
    from replay_study import BASE as REPLAY_BASE
    from submission_study import BASE as SUBMIT_BASE
    from variable_study import BASE as VAR_BASE
    from holdout4 import ROOT as FOURTH_ROOT
    from gray_profile import BASE as GRAY_BASE
    dataset = FOURTH_ROOT if stage in ("priority", "gray") else ROOT
    protocol = FOURTH if stage in ("priority", "gray") else THIRD
    expected = {None: THIRD["sources"], "eventlog": EVENTLOG_BASE, "watch": WATCH_BASE,
                "growth": GROWTH_BASE, "arena": ARENA_BASE, "variables": VAR_BASE,
                "submission": SUBMIT_BASE, "replay": REPLAY_BASE, "units": UNIT_BASE,
                "priority": FOURTH["sources"], "control57": FOURTH["sources"],
                "gray": GRAY_BASE, "control59": GRAY_BASE}[stage]
    require(not output.exists() and source_digest(control) == expected, "control or output")
    commands = timed.setup(False)
    commands.update(before=[control / "logic/build/release/bsat-smt", "--simplify"], after=[SOLVER, "--simplify"])
    holdout_verify.setup()
    items = files(protocol)
    header = dict(host=platform.node().split(".")[0], runner=digest(Path(__file__)), sources=source_digest(),
                  control=source_digest(control), manifest=protocol["manifest"], cores=CORES, limit_s=timed.LIMIT,
                  address_space=timed.MEMORY, checker=digest(holdout_verify.CHECKER),
                  backend=digest(BACKEND / "bin/libbsat_logic.so"),
                  tools={n: digest(commands[n][0]) for n in MODES + ["z3"]})
    rows = {x["sha256"]: [] for x in items}
    for j in range(6 if stage else 3):
        def trial(i, item):
            sequence = order(i, j)
            row = timed.run_case(item, sequence, commands, timed.linux, dataset)
            check_row(item, row, sequence)
            require(all(r["outcome"] in ("match", "timeout") for r in row["runs"].values()), row)
            return row

        for runs, row in zip(rows.values(), parallel(items, trial)):
            runs.append(row)
        print(header["host"], j, [sum(t[j]["runs"][n]["outcome"] == "match" for t in rows.values())
                                  for n in MODES], flush=True)

    def prove(i, item):
        key = item["sha256"]
        if item["expected"] != "unsat" or not any(r["runs"]["after"]["outcome"] == "match" for r in rows[key]):
            return None
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "input.smt2"
            script.write_bytes(timed.prepare((dataset / (key + ".smt2")).read_bytes(), "unsat")[0])
            require(digest(script) == item["query"], key)
            return holdout_verify.proof(commands["after"], script, Path(folder), THIRD["proof_s"])

    proofs = {k: p for k, p in zip(rows, parallel(items, prove)) if p}
    save(output, header, rows=rows, proofs=proofs)
    print(header["host"], Counter(p[0] for p in proofs.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("control", type=Path)
    parser.add_argument("output", type=Path)
    stage = parser.add_mutually_exclusive_group()
    for lesson, name in enumerate(("eventlog", "watch", "growth", "arena", "variables", "submission", "replay", "units"), 49):
        stage.add_argument("--" + name, dest="stage", action="store_const", const=name,
                           help=f"six passes against the lesson {lesson} build")
    stage.add_argument("--gray", dest="stage", action="store_const", const="gray",
                       help="six passes on the fourth sample against lesson 59")
    stage.add_argument("--control59", dest="stage", action="store_const", const="control59",
                       help="six passes on the third sample against lesson 59")
    stage.add_argument("--priority", dest="stage", action="store_const", const="priority",
                       help="six development passes on the retired fourth sample")
    stage.add_argument("--control57", dest="stage", action="store_const", const="control57",
                       help="six passes against lesson 57 on the older third sample")
    args = parser.parse_args()
    measure(args.control, args.output, stage=args.stage)
