"""Retry only proof exports that timed out, keeping both attempts for review."""
import argparse
import json
from pathlib import Path
import tempfile

import holdout_verify as evidence
from fetch import digest
from holdout import inputs, require
from holdout_run import SOLVER, check, parallel, save
from run import BACKEND, source_digest

EXTENDED = 90


def pending(report, first):
    for key, row in first["rows"].items():
        for mode, (verdict, elapsed, cost, cnf, drat) in row.items():
            if verdict != "production_failed":
                continue
            require(report["rows"][key][mode][:2] == ["match", "unsat"]
                    and elapsed > first["timeout_s"] and cost == 0 and cnf is None and drat is None,
                    "retry requires an expired proof export")
            yield key, mode


def retry(scores, original, output):
    report = json.loads(scores.read_text())
    check(report)
    first = json.loads(original.read_text())
    require(first["scores"] == digest(scores) and first["timeout_s"] == evidence.TIME
            and digest(SOLVER) == report["tools"]["default"]
            and digest(BACKEND / "bin/libbsat_logic.so") == report["backend"]
            and source_digest() == report["protocol"]["sources"], "changed inputs")
    files = {case["sha256"]: path for case, path in inputs()}
    evidence.setup()
    require(digest(evidence.CHECKER) == first["checker"], "changed checker")
    header = dict(initial=digest(original), runner=digest(Path(__file__)), timeout_s=EXTENDED)
    jobs = list(pending(report, first))

    def rerun(i, job):
        key, mode = job
        command = [SOLVER] + (["--simplify"] if mode == "simplify" else [])
        with tempfile.TemporaryDirectory() as tmp:
            result = evidence.proof(command, files[key], Path(tmp), timeout=EXTENDED)
            print(key[:8], mode, result[:3], flush=True)
            return result

    rows = {}
    for (key, mode), result in zip(jobs, parallel(jobs, rerun)):
        rows.setdefault(key, {})[mode] = result
    save(output, header, rows=rows)


def combined(scores, original, extra):
    first = json.loads(original.read_text())
    second = json.loads(extra.read_text())
    require(second["initial"] == digest(original) and second["timeout_s"] == EXTENDED, "retry header")
    evidence.check_evidence(scores, first)
    jobs = list(pending(json.loads(scores.read_text()), first))
    require(jobs == [(k, n) for k, row in second["rows"].items() for n in row], "retry coverage")
    for key, mode in jobs:
        first["rows"][key][mode] = second["rows"][key][mode]
    return evidence.check_evidence(scores, first, dict.fromkeys(jobs, EXTENDED))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scores", type=Path)
    parser.add_argument("initial", type=Path)
    parser.add_argument("extra", type=Path)
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    if args.run:
        retry(args.scores, args.initial, args.extra)
    print(combined(args.scores, args.initial, args.extra))
