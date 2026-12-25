"""Run solve, checkpoint, solve using the same SAT libraries as the paired comparison."""
import argparse
import json
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile

from calysto_study import cases
from fetch import digest
from growth_study import BASE as GROWTH_BASE, order
from arena_study import BASE as ARENA_BASE
from replay_study import BASE as REPLAY_BASE
from submission_study import BASE as SUBMIT_BASE
from variable_study import BASE as VAR_BASE
from holdout import require
from holdout3 import ROOT
from holdout_run import CORES, parallel, save
from run import LOGIC, source_digest
from watch_study import edit
import timed

MODES = ["before", "after"]
RETRY = r"""
    int first = status;
    clock_t checkpoint_start = clock();
    if (!bsat_checkpoint(solver)) abort();
    fprintf(stderr, "checkpoint %.9f\n", (clock() - checkpoint_start) / (double)CLOCKS_PER_SEC);
    status = bsat_solve(solver, NULL, 0);
    if (first != status) abort();
"""


def wrapper(root, dest):
    # Only the front end changes. Keep the already measured shared library.
    (dest / "logic").mkdir(parents=True)
    (dest / "competition").symlink_to((root / "competition").resolve(), target_is_directory=True)
    for sub in ("src", "include"):
        shutil.copytree(root / "logic" / sub, dest / "logic" / sub)
    shutil.copyfile(root / "logic/Makefile", dest / "logic/Makefile")
    p = dest / "logic/src/solve.c"
    site = "                             : bsat_solve(solver, NULL, 0);"
    p.write_text("#include <time.h>\n" + edit(p.read_text(), site, site + RETRY))
    subprocess.run(["make", "-C", dest / "logic", "-j6", "-o", "backend", "smt"],
                   check=True, stdout=subprocess.DEVNULL)
    return dest / "logic/build/release/bsat-smt"


def measure(control, paired, output):
    pair = json.loads(paired.read_text())
    require(not output.exists() and source_digest(control) == pair["control"] in (GROWTH_BASE, ARENA_BASE, VAR_BASE, SUBMIT_BASE, REPLAY_BASE) and
            source_digest() == pair["sources"] and platform.node().split(".")[0] == pair["host"], "setup")
    commands = timed.setup(False)
    with tempfile.TemporaryDirectory() as tmp:
        libraries = {}
        for name, root in zip(MODES, (control, LOGIC.parent)):
            require(digest(root / "logic/build/release/bsat-smt") == pair["tools"][name], name)
            libraries[name] = digest(root / "competition/c/bin/libbsat_logic.so")
            commands[name] = [wrapper(root, Path(tmp) / name), "--simplify"]
        require(libraries["after"] == pair["backend"], "candidate library")
        header = dict(host=pair["host"], runner=digest(Path(__file__)), pair=digest(paired),
                      libraries=libraries, cores=CORES, seconds=5,
                      tools={name: digest(commands[name][0]) for name in MODES + ["z3"]})
        items = cases()
        rows = {c["sha256"]: [] for c in items}

        def run(argv, limit):
            if argv[0] == commands["z3"][0]:
                return timed.linux(argv, limit)
            stats, out, err, late = timed.linux(argv, header["seconds"])
            m = re.fullmatch(rb"checkpoint ([\d.]+)", err)
            require(m and not late and not stats["exit"], (err[:200], stats))
            stats["checkpoint_s"] = float(m[1])
            return stats, out, b"", False

        for j in range(6):
            def trial(i, item):
                row = timed.run_case(item, order(i, j, MODES), commands, run, ROOT)
                require(all(r["outcome"] == "match" for r in row["runs"].values()), row)
                return row

            for group, row in zip(rows.values(), parallel(items, trial)):
                group.append(row)
            print(header["host"], j, flush=True)
        save(output, header, rows=rows)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("control", type=Path)
    cli.add_argument("paired", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    measure(args.control, args.paired, args.output)
