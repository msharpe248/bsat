"""Compare wide division against the lesson 62 build on three retired samples."""
import argparse
from pathlib import Path
import platform
import tempfile

from calysto_pair import MODES, order
from fetch import digest
from holdout import require
from holdout_run import CORES, SOLVER, parallel, save
import holdout_verify
from label_recheck import SOURCE as BASE
from release import THIRD, FOURTH, FIFTH, check_row, files, sample
from run import BACKEND, source_digest
import timed

SOURCE = "57106ec4cb43f600be2e4fc4fb8fb0151de699e5ce14adafa9435dda0b49462b"
PROTOCOLS = dict(third=THIRD, fourth=FOURTH, fifth=FIFTH)


def measure(control, protocol, output):
    require(not output.exists() and source_digest(control) == BASE and source_digest() == SOURCE,
            "build or output")
    dataset = sample(protocol).ROOT
    items = files(protocol)
    options = ["--simplify"]
    if protocol == FIFTH:
        options.append("--expand-let-names")
    commands = timed.setup(False)
    commands.update(before=[control / "logic/build/release/bsat-smt", *options], after=[SOLVER, *options])
    holdout_verify.setup()
    header = dict(host=platform.node().split(".")[0], runner=digest(Path(__file__)), sources=SOURCE,
                  control=BASE, manifest=protocol["manifest"], cores=CORES, limit_s=timed.LIMIT,
                  address_space=timed.MEMORY, checker=digest(holdout_verify.CHECKER), options=options,
                  backend=digest(BACKEND / "bin/libbsat_logic.so"),
                  tools={n: digest(commands[n][0]) for n in MODES + ["z3"]})
    rows = {item["sha256"]: [] for item in items}
    for j in range(6):
        def trial(i, item):
            sequence = order(i, j)
            row = timed.run_case(item, sequence, commands, timed.linux, dataset)
            check_row(item, row, sequence)
            require(all(r["outcome"] in ("match", "timeout") for r in row["runs"].values()), row)
            return row

        for runs, row in zip(rows.values(), parallel(items, trial)):
            runs.append(row)
        print(header["host"], j, [sum(t[j]["runs"][n]["outcome"] == "match" for t in rows.values())
                                  for n in MODES], flush=True)

    def prove(i, item):
        key = item["sha256"]
        if item["expected"] != "unsat" or not any(r["runs"]["after"]["outcome"] == "match" for r in rows[key]):
            return None
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            script = folder / "input.smt2"
            script.write_bytes(timed.prepare((dataset / (key + ".smt2")).read_bytes(), "unsat")[0])
            require(digest(script) == item["query"], key)
            return holdout_verify.proof(commands["after"], script, folder, protocol["proof_s"])

    proofs = {key: p for key, p in zip(rows, parallel(items, prove)) if p}
    save(output, header, rows=rows, proofs=proofs)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("control", type=Path)
    cli.add_argument("sample", choices=PROTOCOLS)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    measure(args.control, PROTOCOLS[args.sample], args.output)
