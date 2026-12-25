"""Replay selected wide rows on all six cores with both solver orders per core."""
import argparse
import json
from pathlib import Path
import platform

from fetch import digest
from holdout import MANIFEST, require, validate
from holdout_run import CORES, SOLVER, parallel, save
from release import check_row
from run import BACKEND, source_digest
from watch_retry import order
import timed


def measure(control, paired, output, indices):
    pair = json.loads(paired.read_text())
    require(not output.exists() and source_digest(control) == pair["control"] and
            source_digest() == pair["sources"] and platform.node().split(".")[0] == pair["host"], "setup")
    items = validate(json.loads(MANIFEST.read_text()))
    require(len(set(indices)) == len(indices) and all(0 <= i < len(items) for i in indices), "row indices")
    commands = timed.setup(False)
    commands.update(before=[control / "logic/build/release/bsat-smt", "--simplify"], after=[SOLVER, "--simplify"])
    header = dict(host=pair["host"], runner=digest(Path(__file__)), pair=digest(paired),
                  manifest=digest(MANIFEST), indices=indices, cores=CORES, limit_s=timed.LIMIT,
                  backend=digest(BACKEND / "bin/libbsat_logic.so"),
                  tools={n: digest(commands[n][0]) for n in ("before", "after", "z3")})
    require(header["backend"] == pair["backend"] and
            all(v == pair["tools"][k] for k, v in header["tools"].items()), "tools")

    def trial(i, case):
        row = timed.run_case(case, order(i), commands, timed.linux)
        check_row(case, row, order(i))
        require(all(r["outcome"] in ("match", "timeout") for r in row["runs"].values()), row)
        return row

    rows = {}
    for index in indices:
        item = items[index]
        rows[item["sha256"]] = parallel([item] * (2 * len(CORES)), trial)
        print(header["host"], index, flush=True)
    save(output, header, rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("control", type=Path)
    parser.add_argument("paired", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("indices", nargs="+", type=int, help="zero-based rows in the retired first sample")
    args = parser.parse_args()
    measure(args.control, args.paired, args.output, args.indices)
