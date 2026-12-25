"""Retry expired proof exports from a one-second candidate run, preserving its scores."""
import argparse
import json
from pathlib import Path
import tempfile

from fetch import digest
from holdout import inputs, require
from holdout_run import SOLVER, parallel, save
from holdout_verify import CHECKER, proof, setup
from run import BACKEND, source_digest

TIMEOUT = 180


def pending(data):
    for key, row in data["checked"].items():
        if row[0] == "production_failed":
            require(data["rows"][key][:2] == ["match", "unsat"] and
                    row[1] >= data["proof_s"] and row[2:] == [0, None, None], "unexpected failure")
            yield key


def retry(candidate, output):
    data = json.loads(candidate.read_text())
    require(not output.exists() and data["after"] == digest(SOLVER) and
            data["backend"] == digest(BACKEND / "bin/libbsat_logic.so") and
            data["sources"] == source_digest(), "changed candidate or existing output")
    setup()
    require(digest(CHECKER) == data["checker"], "changed checker")
    files = {case["sha256"]: path for case, path in inputs()}

    def check(i, key):
        with tempfile.TemporaryDirectory() as tmp:
            result = proof([SOLVER, "--simplify"], files[key], Path(tmp), TIMEOUT)
            print(key[:8], result[:3], flush=True)
            return key, result

    rows = dict(parallel(list(pending(data)), check))
    save(output, dict(candidate=digest(candidate), runner=digest(Path(__file__)), timeout_s=TIMEOUT),
         rows=rows)
    require(all(r[0] == "drat-trim" for r in rows.values()), "unverified proof")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    retry(args.candidate, args.output)
