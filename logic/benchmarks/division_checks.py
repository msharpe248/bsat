"""Recheck Calysto across cores and count gates separately from timed runs."""
import argparse
from pathlib import Path
import platform
import re
import subprocess
import tempfile

from calysto_recheck import schedule
from calysto_study import cases
from division_pair import BASE, SOURCE
from fetch import digest
from holdout import require
import holdout3
import holdout5
from holdout_run import CORES, SOLVER, parallel, save
from label_counts import probe
from release import FIFTH, THIRD, check_row, files
from run import BACKEND, source_digest
import timed
from watch_retry import order


def counts(output):
    rows = {}
    with tempfile.TemporaryDirectory() as tmp:
        exe = probe(Path(tmp))
        for case in files(FIFTH):
            key = case["sha256"]
            path = holdout5.ROOT / (key + ".smt2")
            require(digest(path) == key, "changed input")
            flags = ["--simplify", "--expand-let-names", "--cnf-stats", path]
            p = subprocess.run([exe, *flags], capture_output=True, check=True, timeout=20)
            m = re.fullmatch(rb"variables (\d+) clauses (\d+)\n", p.stdout)
            require(m and subprocess.check_output([SOLVER, *flags], timeout=20) == p.stdout, key)
            dividers = [list(map(int, line.split())) for line in p.stderr.splitlines()]
            rows[key] = dict(variables=int(m[1]), clauses=int(m[2]), dividers=dividers)
    save(output, dict(sources=SOURCE, runner=digest(Path(__file__)), manifest=FIFTH["manifest"],
                      fields=["operand_width", "clauses"]), rows=rows)


def recheck(control, output):
    require(source_digest(control) == BASE, "control")
    commands = timed.setup(False)
    commands.update(before=[control / "logic/build/release/bsat-smt", "--simplify"], after=[SOLVER, "--simplify"])
    header = dict(host=platform.node().split(".")[0], runner=digest(Path(__file__)),
                  control=BASE, sources=SOURCE, cores=CORES, manifest=THIRD["manifest"],
                  limit_s=timed.LIMIT, address_space=timed.MEMORY, backend=digest(BACKEND / "bin/libbsat_logic.so"),
                  tools={n: digest(commands[n][0]) for n in ("before", "after", "z3")})

    def trial(i, job):
        if job is None:
            return None
        case, slot = job
        require(i % len(CORES) == slot % len(CORES), "core mismatch")
        row = timed.run_case(case, order(slot), commands, timed.linux, holdout3.ROOT)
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
    cli.add_argument("output", type=Path)
    cli.add_argument("--recheck", type=Path, metavar="CONTROL")
    args = cli.parse_args()
    require(not args.output.exists() and source_digest() == SOURCE, "build or output")
    if args.recheck:
        recheck(args.recheck, args.output)
    else:
        counts(args.output)
