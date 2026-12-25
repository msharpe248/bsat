"""Paired development runs on retired inputs, including complete SAT models."""
import argparse
from collections import Counter
from pathlib import Path
import platform
import re
import tempfile

from fetch import digest
from holdout import require
from holdout2 import ROOT
from holdout_run import CORES, SOLVER, parallel, save
import holdout_verify
from release import PROTOCOL, files
from run import LIMIT, MEMORY, source_digest
import timed

MODES = ["before", "after"]


def sample(other=False):
    return [item for item in files() if (item["family"] != "Bouvier") == other]


def measure(control, output, other, mask_baseline=False):
    baseline = PROTOCOL["sources"]
    if mask_baseline:
        from mask_profile import BASE
        baseline = BASE
    require(not output.exists() and source_digest(control) == baseline, "wrong control or output")
    commands = timed.setup(False)
    commands.update(before=[control / "logic/build/release/bsat-smt", "--simplify"],
                    after=[SOLVER, "--simplify"])
    holdout_verify.setup()
    items = sample(other)
    header = dict(host=platform.node().split(".")[0], control=source_digest(control), sources=source_digest(),
                  manifest=PROTOCOL["manifest"], cores=CORES, limit_s=LIMIT, address_space=MEMORY,
                  runner=digest(Path(__file__)), checker=digest(holdout_verify.CHECKER),
                  tools={n: digest(commands[n][0]) for n in MODES + ["z3"]})

    def sizes(i, item):
        key = item["sha256"]
        path = ROOT / (key + ".smt2")
        require(digest(path) == key, "changed input")
        sizes = {}
        for name in MODES:
            metrics, out, err, late = timed.linux([*commands[name], "--cnf-stats", path], 10)
            match = re.fullmatch(rb"variables (\d+) clauses (\d+)", out)
            require(match and not metrics["exit"] and not late and not err, (key, name, out[:80], err[:80]))
            sizes[name] = dict(variables=int(match[1]), clauses=int(match[2]), **metrics)
        return dict(sizes=sizes, trials=[])

    rows = dict(zip((item["sha256"] for item in items), parallel(items, sizes)))
    for round_index in range(2):
        def trial(i, item):
            order = MODES if (i + round_index) % 2 == 0 else MODES[::-1]
            return timed.run_case(item, order, commands, timed.linux, ROOT)
        for row, run in zip(rows.values(), parallel(items, trial)):
            row["trials"].append(run)
        print("pass", round_index + 1, flush=True)

    def prove(i, item):
        key = item["sha256"]
        if item["expected"] != "unsat" or not any(
                r["runs"]["after"]["outcome"] == "match" for r in rows[key]["trials"]):
            return None
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "input.smt2"
            script.write_bytes(timed.prepare((ROOT / (key + ".smt2")).read_bytes(), "unsat")[0])
            require(digest(script) == item["query"], key)
            return holdout_verify.proof(commands["after"], script, Path(tmp), PROTOCOL["proof_s"])

    proofs = {k: p for k, p in zip(rows, parallel(items, prove)) if p}
    save(output, header, rows=rows, proofs=proofs)
    for n in MODES:
        print(n, Counter(t["runs"][n]["outcome"] for r in rows.values() for t in r["trials"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("control", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--other", action="store_true", help="run the 21 cases outside Bouvier")
    parser.add_argument("--mask-baseline", action="store_true", help="compare with the lesson 37 build")
    args = parser.parse_args()
    measure(args.control.resolve(), args.output, args.other, args.mask_baseline)
