"""Compare the actual CLI output and search counters on the same host."""
import argparse
import hashlib
from pathlib import Path
import re
import subprocess
import tempfile

from calysto_study import cases
from holdout import require
from holdout3 import ROOT
from holdout_run import SOLVER
from run import source_digest
from submission_study import BASE
from replay_study import BASE as REPLAY_BASE
from timed import prepare


def solve(exe, path, expected):
    p = subprocess.run([exe, "--simplify", "--profile", path], capture_output=True, timeout=20, check=True)
    m = re.fullmatch(rb"search [\d.]+ conflicts (\d+) decisions (\d+) propagations (\d+)", p.stderr.strip())
    require(m and p.stdout.splitlines()[:1] == [expected.encode()], (exe, p.stderr[:200]))
    return p.stdout, m.groups()


def compare(control, expected_base=BASE):
    require(source_digest(control) == expected_base, "wrong control")
    items = cases()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "input.smt2"
        for item in items:
            raw = (ROOT / (item["sha256"] + ".smt2")).read_bytes()
            require(hashlib.sha256(raw).hexdigest() == item["sha256"], item["path"])
            query = prepare(raw, item["expected"])[0]
            require(hashlib.sha256(query).hexdigest() == item["query"], item["path"])
            path.write_bytes(query)
            before = solve(control / "logic/build/release/bsat-smt", path, item["expected"])
            require(before == solve(SOLVER, path, item["expected"]), item["path"])
    print(len(items), "matching outputs, conflicts, decisions and propagations")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("control", type=Path)
    cli.add_argument("--replay", action="store_true", help="compare with lesson 55")
    args = cli.parse_args()
    compare(args.control, REPLAY_BASE if args.replay else BASE)
