"""Verify simplified answers and track the three slow certificate exports."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import tempfile

from fetch import digest, references
from holdout import inputs, require
from holdout_certify import EXPORT, build_export
from holdout_run import SOLVER, parallel, save
from holdout_verify import CHECKER, FIELDS, TIME, model, proof, setup
from retired_study import groups
from run import BACKEND, LOGIC, source_digest

SLOW = LOGIC / "benchmark_results/holdout-1-independent.json"


def run(scores, output):
    require(not output.exists(), "choose a new output path")
    report = json.loads(scores.read_text())
    require(report["sources"] == source_digest() and report["binary"] == digest(SOLVER) and
            report["backend"] == digest(BACKEND / "bin/libbsat_logic.so"), "candidate changed")
    require(list(report["rows"]) == list(groups()), "case selection")
    files = {r["sha256"]: (r, p) for r, p in inputs()}
    tools = references()
    setup()
    driver = build_export()
    slow = json.loads(SLOW.read_text())
    require(digest(driver) == slow["source"], "DIMACS driver changed")
    header = dict(scores=digest(scores), runner=digest(Path(__file__)), checker=digest(CHECKER),
                  tools={k: digest(p) for k, p in tools.items()}, timeout_s=TIME, fields=FIELDS,
                  independent=digest(SLOW), exporter=digest(EXPORT))
    jobs = [k for k, row in report["rows"].items() if row["simplify"]["outcome"] == "match"]

    def verify(i, key):
        case, path = files[key]
        with tempfile.TemporaryDirectory() as tmp:
            command = [SOLVER, "--simplify"]
            if case["expected"] == "sat":
                result = model(command, path, Path(tmp), tools)
            else:
                result = proof(command, path, Path(tmp))
            print(key[:8], result[:3], flush=True)
            return key, result

    rows = dict(parallel(jobs, verify))
    regressions = dict(parallel(list(slow["rows"]), verify))
    # The native export is allowed to time out. The ordinary lowering must
    # still reproduce the independent proof's exact input, including comments.
    for key in regressions:
        with tempfile.TemporaryDirectory() as tmp:
            cnf = Path(tmp) / "query.cnf"
            with cnf.open("wb") as stream:
                subprocess.run([EXPORT, "--simplify", files[key][1]], stdout=stream,
                               check=True, timeout=TIME)
            require(digest(cnf) == slow["rows"][key]["simplify"]["cnf"], key)
            regressions[key] = dict(cnf=digest(cnf), native=regressions[key])
    save(output, header, rows=rows, slow=regressions)
    print(Counter(row[0] for row in rows.values()))
    require(all(r[0] in (*tools, "drat-trim") for r in rows.values()), "unchecked answer")
    require(all(r["native"][0] == "drat-trim" or
                (r["native"][0] == "production_failed" and r["native"][1] > TIME)
                for r in regressions.values()), "certificate regression")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scores", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    run(args.scores, args.output)
