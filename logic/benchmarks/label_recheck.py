"""Development comparison on the original fifth scripts, including the legacy labels."""
import argparse
import json
from pathlib import Path
import platform
import tempfile

from fetch import digest
from holdout import require
from holdout5 import ROOT
from holdout_run import CORES, SOLVER, parallel, save
import holdout_verify
from release import FIFTH, check_row, files
from run import BACKEND, source_digest
import timed

SOURCE = "7d87e4d610e1696448800b1fbd04aaf64ab88004e559cb3501684504e67ff196"
MODES = ["strict", "expanded", "bitwuzla"]


def order(i, repeat):
    offset = (i // len(CORES) + i % len(CORES) + repeat) % len(MODES)
    return MODES[offset:] + MODES[:offset]


def measure(evaluation, output):
    base = json.loads(evaluation.read_text())
    require(not output.exists() and base["protocol"] == FIFTH and source_digest() == SOURCE and
            platform.node().split(".")[0] == base["host"], "baseline")
    commands = timed.setup(False)
    commands.update(strict=[SOLVER, "--simplify"], expanded=[SOLVER, "--simplify", "--expand-let-names"])
    holdout_verify.setup()
    header = dict(host=base["host"], sources=SOURCE, evaluation=digest(evaluation),
                  runner=digest(Path(__file__)), cores=CORES, limit_s=timed.LIMIT, address_space=timed.MEMORY,
                  checker=digest(holdout_verify.CHECKER), backend=digest(BACKEND / "bin/libbsat_logic.so"),
                  tools={n: digest(commands[n][0]) for n in MODES + ["z3"]})
    require(all(header["tools"][n] == base["tools"][n] for n in ("bitwuzla", "z3")) and
            all(header[k] == base[k] for k in ("backend", "checker")), "tool mismatch")
    items = files(FIFTH)
    rows = {item["sha256"]: [] for item in items}
    for j in range(6):
        def trial(i, case):
            sequence = order(i, j)
            row = timed.run_case(case, sequence, commands, timed.linux, ROOT)
            check_row(case, row, sequence)
            return row

        for runs, result in zip(rows.values(), parallel(items, trial)):
            runs.append(result)

    def prove(i, item):
        key = item["sha256"]
        if item["expected"] == "sat" or not any(r["runs"]["expanded"]["outcome"] == "match" for r in rows[key]):
            return None
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            script = folder / "input.smt2"
            script.write_bytes(timed.prepare((ROOT / (key + ".smt2")).read_bytes(), "unsat")[0])
            require(digest(script) == item["query"], "changed proof input")
            return holdout_verify.proof(commands["expanded"], script, folder, FIFTH["proof_s"])

    proofs = {key: proof for key, proof in zip(rows, parallel(items, prove)) if proof}
    save(output, header, rows=rows, proofs=proofs)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("evaluation", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    measure(args.evaluation, args.output)
