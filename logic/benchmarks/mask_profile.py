"""Profile the retired UNSAT masks with a private, instrumented copy of solve.c."""
import argparse
from pathlib import Path
import platform
import re
import subprocess
import tempfile

from disjoint_study import sample
from fetch import HERE, digest
from holdout import require
from holdout2 import ROOT
from holdout_run import CORES, parallel, save
from run import BACKEND, LOGIC, MEMORY, source_digest
import timed

BASE = "9d63b973f08c2f93f4fa641b7e4c84e087fe747c9f6733c4dde54adb48af51dd"
SEARCH_MS = 2000
LIMIT = 10


def instrument(folder, *, frontend=False, reuse=False):
    src = (LOGIC / "src/solve.c").read_text()
    edits = [
        ('#include "bsat.h"', '#include <stdio.h>\n#include <time.h>'),
        ('    if (!bl_lower(ctx, root, &f)) {', '    clock_t lower = clock();'),
        ('    count = f.count;', '    clock_t lowered = clock();'),
        ('    for (size_t i = start; i < count; ++i) {', '    clock_t submit = clock();'),
        ('    if (incremental && f.variables > ctx->introduced) {', '    clock_t submitted = clock();'),
        ('    int status = incremental ? bsat_solve', '    clock_t solve = clock();'),
        ('    bsat_stats_v1 stats;', r'''    fprintf(stderr, "phases %.9f %.9f %.9f %d %zu\n",
            (lowered - lower) / (double)CLOCKS_PER_SEC,
            (submitted - submit) / (double)CLOCKS_PER_SEC,
            (clock() - solve) / (double)CLOCKS_PER_SEC, f.variables, count);''')]
    if frontend and "f.clauses[f.count - 1][0] == -1" in src:
        # Both folding and the optional unit scans bypass SAT setup.
        site = "        answer = BL_UNSAT;\n        goto done;"
        require(src.count(site) == 1 + int("if (batch && bl_unit_conflict(&f))" in src), site)
        src = src.replace(site, r'''        fprintf(stderr, "phases %.9f 0 0 %d %zu\n",
            (clock() - lower) / (double)CLOCKS_PER_SEC, f.variables, f.count);
''' + site)
    if frontend:
        edits.append(("    if (ctx->simplify && !cnf && try_model(ctx, root)) return BL_SAT;",
                      r'    fprintf(stderr, "frontend %.9f\n", clock() / (double)CLOCKS_PER_SEC);'))
    if reuse:
        edits.append(("        solver = bsat_create(BSAT_ABI_VERSION, flags);",
                      "        flags |= BSAT_REUSE_LEARNTS;"))
    for site, code in edits:
        require(src.count(site) == 1, site)
        src = src.replace(site, code + "\n" + site)
    return compile_probe(folder, src)


def compile_probe(folder, src):
    bridge = folder / "bridge.c"
    bridge.write_text(src)
    exe = folder / "profile"
    release = LOGIC / "build/release"
    subprocess.run(["cc", "-std=c11", "-O2", "-DNDEBUG", "-I", LOGIC / "src", "-I", LOGIC / "include",
                    "-I", BACKEND / "include", bridge, *sorted((release / "smt").glob("*.o")),
                    release / "libbsat_logic.a", "-L", BACKEND / "bin", "-lbsat_logic",
                    f"-Wl,-rpath,{BACKEND / 'bin'}", "-lm", "-pthread", "-o", exe], check=True)
    return exe


def measure(output):
    require(source_digest() == BASE and not output.exists(), "use the mask baseline and a new output")
    timed.setup(False)
    items = [r for r in sample() if r["expected"] == "unsat"]
    with tempfile.TemporaryDirectory() as tmp:
        exe = instrument(Path(tmp))

        def trial(i, item):
            key = item["sha256"]
            path = ROOT / (key + ".smt2")
            require(digest(path) == key, "input changed")
            metrics, out, err, late = timed.linux(
                [exe, "--simplify", "--profile", "--sat-ms", str(SEARCH_MS), path], LIMIT)
            phases = re.fullmatch(rb"phases ([\d.]+) ([\d.]+) ([\d.]+) (\d+) (\d+)\n"
                                  rb"search ([\d.]+) conflicts (\d+) decisions (\d+) propagations (\d+)", err)
            require(phases and not late and not metrics["exit"] and out in (b"unsat", b"unknown"),
                    (key, metrics, out[:50], err[:250]))
            return key, dict(**metrics, reply=out.decode(), lower_s=float(phases[1]), submit_s=float(phases[2]),
                             solve_s=float(phases[3]), variables=int(phases[4]), clauses=int(phases[5]),
                             search_s=float(phases[6]), conflicts=int(phases[7]), decisions=int(phases[8]),
                             propagations=int(phases[9]))

        header = dict(host=platform.node().split(".")[0], runner=digest(Path(__file__)), sources=BASE,
                      probe=digest(exe), cores=CORES, search_ms=SEARCH_MS, wall_s=LIMIT, address_space=MEMORY)
        rows = dict(parallel(items, trial))
        save(output, header, rows=rows)
        print(header["host"], [round(sum(r[k] for r in rows.values()), 3)
                               for k in ("lower_s", "submit_s", "solve_s")])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    measure(parser.parse_args().output)
