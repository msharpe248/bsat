"""Retry timed-out UNSAT exports in a family study, retaining the original reports."""
import argparse
import json
from pathlib import Path
import tempfile

from fetch import digest
from holdout import inputs, require
from holdout_retry import EXTENDED
from holdout_run import SOLVER, parallel, save
from holdout_verify import CHECKER, TIME, proof, setup
from run import BACKEND, source_digest


def pending(report, expected):
    for key, result in report["checked"].items():
        if result[0] != "production_failed":
            continue
        require(expected[key] == "unsat" and result[1] > TIME and result[2:] == [0, None, None]
                and any(r["outcome"] == "match" and r["reply"] == "unsat"
                        for r in report["rows"][key]["after"]), "expected an expired UNSAT export")
        yield key


def retry(original, output):
    require(not output.exists(), "choose a new output path")
    report = json.loads(original.read_text())
    setup()
    require(report["sources"] == source_digest() and digest(SOLVER) == report["binaries"]["after"]
            and digest(BACKEND / "bin/libbsat_logic.so") == report["backend"]
            and digest(CHECKER) == report["checker"] and report["diagnostic_s"] == TIME,
            "changed solver or checker")
    files = {case["sha256"]: (case, path) for case, path in inputs()}
    keys = list(pending(report, {k: c["expected"] for k, (c, _) in files.items()}))
    require(keys, "no expired proofs")

    def verify(i, key):
        with tempfile.TemporaryDirectory() as folder:
            result = proof([SOLVER, "--simplify"], files[key][1], Path(folder), timeout=EXTENDED)
            print(key[:8], result[:3])
            return key, result

    rows = dict(parallel(keys, verify))
    save(output, dict(initial=digest(original), runner=digest(Path(__file__)), timeout_s=EXTENDED),
         rows=rows)
    require(all(r[0] == "drat-trim" for r in rows.values()), "unchecked retry")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    retry(args.original, args.output)
