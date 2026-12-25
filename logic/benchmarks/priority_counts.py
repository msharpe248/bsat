"""Reproduce the clause counts on the two retired samples for priority or Gray changes."""
import argparse
from pathlib import Path
import re
import subprocess

from fetch import digest
from holdout import require
from holdout_run import SOLVER, save
from release import FOURTH, THIRD, files, sample
from run import source_digest


def size(exe, path):
    p = subprocess.run([exe, "--simplify", "--cnf-stats", path], capture_output=True,
                       check=True, timeout=20)
    m = re.fullmatch(rb"variables (\d+) clauses (\d+)\n", p.stdout)
    require(m and not p.stderr, path)
    return list(map(int, m.groups()))


def measure(control, output, *, gray=False):
    from gray_profile import BASE
    expected = BASE if gray else FOURTH["sources"]
    require(not output.exists() and source_digest(control) == expected, "control or output")
    before = control / "logic/build/release/bsat-smt"
    header = dict(runner=digest(Path(__file__)), sources=source_digest(), control=source_digest(control),
                  manifests=[p["manifest"] for p in (THIRD, FOURTH)], fields=["variables", "clauses"])
    rows = {}
    for protocol in (THIRD, FOURTH):
        for item in files(protocol):
            key = item["sha256"]
            path = sample(protocol).ROOT / (key + ".smt2")
            require(digest(path) == key and key not in rows, item["path"])
            rows[key] = dict(before=size(before, path), after=size(SOLVER, path))
    save(output, header, rows=rows)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("control", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--gray", action="store_true", help="compare against lesson 59")
    args = cli.parse_args()
    measure(args.control, args.output, gray=args.gray)
