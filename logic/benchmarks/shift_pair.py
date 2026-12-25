"""Paired release builds, independent proofs and a balanced Calysto repeat."""
import argparse
from pathlib import Path
import platform
import tempfile

from calysto_pair import MODES, order
from calysto_recheck import schedule
from calysto_study import cases
from division_pair import PROTOCOLS, SOURCE as BASE
from fetch import digest
from holdout import require
from holdout_run import CORES, SOLVER, parallel, save
import holdout_verify
from release import THIRD, FIFTH, check_row, files, sample
from run import BACKEND, source_digest
import timed
from watch_retry import order as retry_order

SOURCE = "482676975adbd4e6a0d85833e13d26d65f7d523d9e5cede422f82a747fa08371"


def measure(control, group, output, *, base=BASE, candidate=SOURCE):
    require(not output.exists() and source_digest(control) == base and source_digest() == candidate,
            "build or output")
    retry = group == "recheck"
    protocol = THIRD if retry else PROTOCOLS[group]
    dataset = sample(protocol).ROOT
    items = cases() if retry else files(protocol)
    options = ["--simplify"] + (["--expand-let-names"] if protocol == FIFTH else [])
    commands = timed.setup(False)
    commands.update(before=[control / "logic/build/release/bsat-smt", *options], after=[SOLVER, *options])
    header = dict(host=platform.node().split(".")[0], runner=digest(Path(__file__)), sources=candidate,
                  control=base, manifest=protocol["manifest"], cores=CORES, limit_s=timed.LIMIT,
                  address_space=timed.MEMORY, options=options, backend=digest(BACKEND / "bin/libbsat_logic.so"),
                  tools={n: digest(commands[n][0]) for n in MODES + ["z3"]})

    def run(item, sequence):
        row = timed.run_case(item, sequence, commands, timed.linux, dataset)
        check_row(item, row, sequence)
        require(all(r["outcome"] in ("match", "timeout") for r in row["runs"].values()), row)
        return row

    if retry:
        def repeat(i, job):
            if job is None:
                return None
            item, slot = job
            require(i % len(CORES) == slot % len(CORES), "core mismatch")
            return item["sha256"], slot, run(item, retry_order(slot))

        rows = {item["sha256"]: [None] * (2 * len(CORES)) for item in items}
        for result in parallel(schedule(), repeat):
            if result:
                key, slot, row = result
                require(rows[key][slot] is None, "repeated slot")
                rows[key][slot] = row
        require(all(all(runs) for runs in rows.values()), "incomplete rotation")
        save(output, header, rows=rows)
        return

    holdout_verify.setup()
    header["checker"] = digest(holdout_verify.CHECKER)
    rows = {item["sha256"]: [] for item in items}
    for j in range(6):
        trials = parallel(items, lambda i, item: run(item, order(i, j)))
        for runs, row in zip(rows.values(), trials):
            runs.append(row)
        print(header["host"], j, [sum(t["runs"][n]["outcome"] == "match" for t in trials)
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
    cli.add_argument("group", choices=[*PROTOCOLS, "recheck"])
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    measure(args.control, args.group, args.output)
