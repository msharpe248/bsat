"""Compare complete output and search counts before and after the unit scans."""
import argparse
import json
from pathlib import Path
import platform
import tempfile

from calysto_study import cases
from fetch import digest
from holdout import require
from holdout3 import ROOT
from holdout_run import SOLVER, save
from run import BACKEND, source_digest
from submission_replay import solve
from timed import prepare

BASE = "7e0f8587ee9c5451289573da020b207f9a7c1eac5e94c2140618d9d50c4f8c0e"


def measure(control, paired, output):
    pair = json.loads(paired.read_text())
    require(not output.exists() and source_digest(control) == pair["control"] == BASE and
            source_digest() == pair["sources"] and platform.node().split(".")[0] == pair["host"], "setup")
    before = control / "logic/build/release/bsat-smt"
    require(digest(before) == pair["tools"]["before"] and digest(SOLVER) == pair["tools"]["after"], "front ends")
    require(digest(control / "competition/c/bin/libbsat_logic.so") == pair["backend"] ==
            digest(BACKEND / "bin/libbsat_logic.so"), "SAT backend changed")
    rows = {}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "input.smt2"
        for item in cases():
            key = item["sha256"]
            raw = ROOT / (key + ".smt2")
            require(digest(raw) == key, item["path"])
            path.write_bytes(prepare(raw.read_bytes(), item["expected"])[0])
            require(digest(path) == item["query"], key)
            out, work = solve(before, path, item["expected"])
            result, now = solve(SOLVER, path, item["expected"])
            require(result == out, key)
            if now != work:
                require(item["expected"] == "unsat" and now == (b"0", b"0", b"0"), key)
            rows[key] = dict(query=item["query"], before=list(map(int, work)), after=list(map(int, now)))
    save(output, dict(host=pair["host"], runner=digest(Path(__file__)), pair=digest(paired)), rows=rows)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("control", type=Path)
    cli.add_argument("paired", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    measure(args.control, args.paired, args.output)
