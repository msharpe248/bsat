"""Repeat the one changed wide result with balanced solver order on each core."""
import argparse
from collections import Counter
import json
from pathlib import Path
import platform

from fetch import digest
from holdout import MANIFEST, require, validate
from holdout_run import CORES, SOLVER, parallel, save
from release import check_row
from run import BACKEND, source_digest
import timed
from watch_study import BASE


def target():
    items = validate(json.loads(MANIFEST.read_text()))
    item, = [c for c in items if Path(c["path"]).name == "156.48.1960.36.1721284464.dat.smt2"]
    return item


def order(i):
    return ["before", "after"] if (i + i // len(CORES)) % 2 == 0 else ["after", "before"]


def run(control, output):
    require(not output.exists() and source_digest(control) == BASE, "control or output")
    commands = timed.setup(False)
    commands.update(before=[control / "logic/build/release/bsat-smt", "--simplify"], after=[SOLVER, "--simplify"])
    item = target()
    header = dict(host=platform.node().split(".")[0], runner=digest(Path(__file__)), sources=source_digest(),
                  control=BASE, input=item["sha256"], cores=CORES, limit_s=timed.LIMIT,
                  backend=digest(BACKEND / "bin/libbsat_logic.so"),
                  tools={n: digest(commands[n][0]) for n in ("before", "after", "z3")})

    def trial(i, case):
        row = timed.run_case(case, order(i), commands, timed.linux)
        check_row(case, row, order(i))
        require(all(r["outcome"] in ("match", "timeout") for r in row["runs"].values()), row)
        return row

    rows = parallel([item] * (4 * len(CORES)), trial)
    save(output, header, rows={item["sha256"]: rows})
    print(header["host"], [Counter(row["runs"][n]["outcome"] for row in rows) for n in order(0)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("control", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    run(args.control, args.output)
