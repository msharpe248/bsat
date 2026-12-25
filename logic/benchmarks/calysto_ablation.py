"""Switch off individual SAT passes in a private build of the lesson 48 solver."""
import argparse
from collections import Counter
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile

from calysto_study import cases
from fetch import digest
from holdout import require
from holdout3 import ROOT
from holdout_run import CORES, parallel, save
from release import THIRD, check_row
from run import LOGIC, source_digest
import timed


# Match the conditions at the entry to each pass, including its budget setup.
PASSES = {
    "lucky": "s->num_clauses >= 64 && !solver_budget_exhausted(s)) {\n        if (solver_try_lucky(s))",
    "congruence": "!s->opts.congruence && !s->opts.no_congruence &&",
    "symmetry": "s->opts.sym && !solver_budget_exhausted(s))",
    "cliques": "s->num_clauses >= 500 && s->num_clauses <= 250000 &&",
    "initial": "s->opts.preprocess_budget && !s->opts.local_search &&\n        !solver_budget_exhausted(s)) {\n        uint64_t prep_start = s->work;",
}
MODES = ["base", *PASSES, "reuse", "reuse-vsids", "reuse-no-shrink"]


def build(folder):
    for part in ("logic/src", "logic/include", "competition/c/src", "competition/c/include",
                 "competition/c/ai/models"):
        shutil.copytree(LOGIC.parent / part, folder / part)
    for part in ("logic/Makefile", "competition/c/Makefile", "competition/c/VERSION",
                 "competition/c/ai/walk_table.h"):
        shutil.copyfile(LOGIC.parent / part, folder / part)
    require(source_digest(folder) == THIRD["sources"], "use the frozen lesson 48 control")
    solver = folder / "competition/c/src/solver.c"
    text = solver.read_text()
    for name, site in PASSES.items():
        require(text.count(site) == 1, name)
        text = text.replace(site, f'!getenv("SKIP_{name}") && ' + site)
    solver.write_text(text)
    bridge = folder / "logic/src/solve.c"
    text = bridge.read_text()
    site = "        solver = bsat_create(BSAT_ABI_VERSION, flags);"
    require(text.count(site) == 1, "handle creation")
    bridge.write_text(text.replace(site, '''        if (getenv("WITH_REUSE")) flags |= BSAT_REUSE_LEARNTS;
        if (getenv("WITH_VSIDS")) flags |= BSAT_VSIDS;
        if (getenv("WITHOUT_SHRINK")) flags |= BSAT_NO_SHRINK;
''' + site))
    subprocess.run(["make", "-j6", "-C", folder / "logic", "smt"], check=True, stdout=subprocess.DEVNULL)
    return folder / "logic/build/release/bsat-smt"


def measure(output):
    require(not output.exists(), "choose a new output")
    commands = timed.setup(False)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        binary = build(folder)
        for name in MODES:
            flags = []
            if name in PASSES:
                flags.append(f"SKIP_{name}")
            if name.startswith("reuse"):
                flags.append("WITH_REUSE")
            if name == "reuse-vsids":
                flags.append("WITH_VSIDS")
            if name == "reuse-no-shrink":
                flags.append("WITHOUT_SHRINK")
            require(all(k not in os.environ for k in flags), "unexpected preset")
            commands[name] = ["/usr/bin/env", *(k + "=1" for k in flags), binary, "--simplify"]

        def trial(i, item):
            j = i % len(MODES)
            order = MODES[j:] + MODES[:j]
            row = timed.run_case(item, order, commands, timed.linux, ROOT)
            check_row(item, row, order)
            require(all(r["outcome"] in ("match", "timeout") for r in row["runs"].values()), row)
            return item["sha256"], row

        rows = dict(parallel(cases(), trial))
        header = dict(host=platform.node().split(".")[0], sources=THIRD["sources"],
                      runner=digest(Path(__file__)), instrumented=source_digest(folder),
                      backend=digest(folder / "competition/c/bin/libbsat_logic.so"), binary=digest(binary),
                      checker=digest(commands["z3"][0]), cores=CORES, limit_s=timed.LIMIT)
        save(output, header, rows=rows)
        for name in MODES:
            print(header["host"], name, Counter(row["runs"][name]["outcome"] for row in rows.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    measure(parser.parse_args().output)
