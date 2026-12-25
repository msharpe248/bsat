"""Paired repeats of the 20 older Calysto queries on all six evaluation cores."""
import argparse
from pathlib import Path
import platform

from calysto_study import cases
from fetch import digest
from gray_profile import BASE
from holdout import require
from holdout3 import ROOT
from holdout_run import CORES, SOLVER, parallel, save
from release import FIFTH, THIRD, check_row
from run import BACKEND, source_digest
import timed
from watch_retry import order


def schedule():
    # Keep neighbors on different inputs. Move every case over every core
    # with both solver orders. Pad the last group by leaving idle slots.
    items = cases()
    n = len(CORES)
    jobs = []
    for j in range(2*n):
        for start in range(0, len(items), n):
            for core in range(n):
                slot = start + (core - j) % n
                jobs.append((items[slot], core + (j // n)*n) if slot < len(items) else None)
    return jobs


def measure(control, output):
    require(not output.exists() and source_digest(control) == BASE and source_digest() == FIFTH["sources"],
            "control, candidate or output")
    commands = timed.setup(False)
    commands.update(before=[control / "logic/build/release/bsat-smt", "--simplify"], after=[SOLVER, "--simplify"])
    header = dict(host=platform.node().split(".")[0], runner=digest(Path(__file__)),
                  control=BASE, sources=source_digest(), cores=CORES, manifest=THIRD["manifest"],
                  limit_s=timed.LIMIT, address_space=timed.MEMORY, backend=digest(BACKEND / "bin/libbsat_logic.so"),
                  tools={n: digest(commands[n][0]) for n in ("before", "after", "z3")})

    def trial(i, job):
        if job is None:
            return None
        case, slot = job
        require(i % len(CORES) == slot % len(CORES), "core mismatch")
        row = timed.run_case(case, order(slot), commands, timed.linux, ROOT)
        check_row(case, row, order(slot))
        require(all(r["outcome"] in ("match", "timeout") for r in row["runs"].values()), row)
        return case["sha256"], slot, row

    rows = {item["sha256"]: [None] * (2 * len(CORES)) for item in cases()}
    for result in parallel(schedule(), trial):
        if result:
            key, slot, row = result
            require(rows[key][slot] is None, "repeated slot")
            rows[key][slot] = row
    require(all(all(runs) for runs in rows.values()), "incomplete rotation")
    save(output, header, rows=rows)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("control", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    measure(args.control, args.output)
