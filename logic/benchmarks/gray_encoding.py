"""Separate transition gates, sparsity propagation and the masked zero comparison."""
import argparse
from pathlib import Path
import platform
import re
import subprocess
import tempfile

from fetch import digest
from gray_profile import BASE
from holdout import require
from holdout4 import ROOT
from holdout_run import CORES, SOLVER, parallel, save
from priority_counts import size
from release import FOURTH, files
from run import BACKEND, LOGIC, source_digest
import timed

SOURCE = "e25178b330aaa827f531641ad3cd2010016e2f0fec7b956ade3f28a66a565aec"
STAGES = ["original", "gates", "sparse", "complete"]


def variant(folder, stage):
    src = (LOGIC / "src/lower.c").read_text()
    start = "    /* A mask of a one-hot word"
    end = "    return 0;\n}"
    require(src.count(start) == 1, start)
    src = src[:src.index(start)] + src[src.index(end, src.index(start)):]
    if stage == "gates":
        site = "    f->slots[t->id].facts |= SINGLE;"
        require(src.count(site) == 1, site)
        src = src.replace(site, "")
    lower = folder / (stage + ".c")
    lower.write_text(src)
    exe = folder / stage
    release = LOGIC / "build/release"
    subprocess.run(["cc", "-O2", "-std=c11", "-I", LOGIC / "src", "-I", LOGIC / "include",
                    lower, *sorted((release / "smt").glob("*.o")), release / "libbsat_logic.a",
                    "-L", BACKEND / "bin", "-lbsat_logic", f"-Wl,-rpath,{BACKEND / 'bin'}",
                    "-lm", "-pthread", "-o", exe], check=True)
    return exe


def measure(control, output):
    require(source_digest() == SOURCE and source_digest(control) == BASE and not output.exists(), "setup")
    items = [r for r in files(FOURTH) if r["family"] == "Gray"]
    timed.setup(False)
    with tempfile.TemporaryDirectory() as tmp:
        tools = dict(original=control / "logic/build/release/bsat-smt", complete=SOLVER)
        for stage in ("gates", "sparse"):
            tools[stage] = variant(Path(tmp), stage)

        def inspect(i, item):
            key = item["sha256"]
            path = ROOT / (key + ".smt2")
            require(digest(path) == key, key)
            trials = {}
            j = i % len(STAGES)
            for stage in STAGES[j:] + STAGES[:j]:
                exe = tools[stage]
                counts = size(exe, path)
                metrics, out, err, late = timed.linux([exe, "--simplify", "--profile", path], 10)
                m = re.fullmatch(rb"search ([\d.]+) conflicts (\d+) decisions (\d+) propagations (\d+)", err)
                require(not late and not metrics["exit"] and m and out == item["expected"].encode(),
                        (key, stage, out, err[:200]))
                trials[stage] = dict(reply=out.decode(), counts=counts, solve_s=float(m[1]), conflicts=int(m[2]),
                                     decisions=int(m[3]), propagations=int(m[4]))
            return key, trials

        header = dict(host=platform.node().split(".")[0], sources=SOURCE, control=BASE, manifest=FOURTH["manifest"],
                      runner=digest(Path(__file__)), tools={k: digest(v) for k, v in tools.items()}, cores=CORES)
        save(output, header, rows=dict(parallel(items, inspect)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("control", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    measure(args.control.resolve(), args.output)
