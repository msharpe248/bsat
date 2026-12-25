"""Repeat a borderline UNSAT query on one core, alternating both simplified builds."""
import argparse
import os
from pathlib import Path
import platform
import tempfile

from disjoint_study import MODES, sample
from fetch import digest
from holdout import require
from holdout2 import ROOT as SECOND
from holdout_run import CORES, SOLVER, save
import holdout_verify
from mask_profile import BASE as MASK_BASE
from release import PROTOCOL
from run import LIMIT, MEMORY, source_digest
import timed


def measure(control, output, words=False, overflow=False):
    if words or overflow:
        from word_study import selection, BASE, WORDS, ROOT
        base, root = (WORDS if overflow else BASE), ROOT
        group = "neighbors" if overflow else "others"
        name = "ext_con_024_064_0512.smt2" if overflow else "smulov3bw0512.smt2"
        item, = [c for c in selection(group) if Path(c["path"]).name == name]
    else:
        base, root = MASK_BASE, SECOND
        item, = [c for c in sample(True) if Path(c["path"]).name == "picorv32-check-unrolled-nomem.smt2"]
    require(not output.exists() and source_digest(control) == base, "control or output")
    os.sched_setaffinity(0, {CORES[0]})
    commands = timed.setup(False)
    commands.update(before=[control / "logic/build/release/bsat-smt", "--simplify"],
                    after=[SOLVER, "--simplify"])
    header = dict(host=platform.node().split(".")[0], runner=digest(Path(__file__)),
                  sources=source_digest(), control=base, core=CORES[0], address_space=MEMORY,
                  limit_s=LIMIT, tools={name: digest(commands[name][0]) for name in MODES})
    runs = [timed.run_case(item, MODES[::-1] if j % 2 else MODES, commands, timed.linux, root)
            for j in range(6)]
    holdout_verify.setup()
    key = item["sha256"]
    proofs = {}
    for name in MODES:
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "input.smt2"
            script.write_bytes(timed.prepare((root / (key + ".smt2")).read_bytes(), "unsat")[0])
            require(digest(script) == runs[0]["query"], "changed query")
            proofs[name] = holdout_verify.proof(commands[name], script, Path(tmp), PROTOCOL["proof_s"])
    save(output, header, rows={key: runs}, proofs=proofs)
    print(header["host"], {n: sum(t["runs"][n]["outcome"] == "match" for t in runs) for n in MODES})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("control", type=Path)
    parser.add_argument("output", type=Path)
    stage = parser.add_mutually_exclusive_group()
    stage.add_argument("--words", action="store_true")
    stage.add_argument("--overflow", action="store_true")
    args = parser.parse_args()
    measure(args.control.resolve(), args.output, args.words, args.overflow)
