"""Measure fresh clause imports in isolation, including watch and input capacity."""
import argparse
from pathlib import Path
import platform
import re
import subprocess
import tempfile

from calysto_study import cases
from fetch import digest
from holdout import require
from holdout3 import ROOT
from holdout_run import CORES, parallel, save
from run import source_digest
from scan_control import copy_sources
import timed

BASE = "a86cd7f346bec9442692e5218f51a94a80d0527108d32fbdd71867cf4256094e"
MODES = ["original", "compact", "input", "pool", "both"]
FIELDS = ["watches", "input", "arena", "variables", "references", "total",
          "used_input", "watch_count", "binary_watches", "pool_entries"]
PROBE = r"""
static void memory_report(Solver *core) {
    SolverMemory m = solver_memory(core);
    WatchStats w = watch_stats(core->watches);
    uint64_t values[] = {m.watches, m.input, m.arena, m.variables, m.references, m.total,
                         core->input_size * sizeof(Lit), w.total_watches, w.binary_watches,
                         core->watches->pool_size};
    fprintf(stderr, "memory");
    for (size_t i=0; i<sizeof values/sizeof *values; ++i)
        fprintf(stderr, " %llu", (unsigned long long)values[i]);
    fputc('\n', stderr);
}
"""


def edit(text, site, replacement):
    require(text.count(site) == 1, site)
    return text.replace(site, replacement)


def build(folder):
    copy_sources(folder)
    # All five modes share the candidate's capacity accounting, including
    # the two literal values per variable. Switches exist only in this copy.
    path = folder / "competition/c/src/bsat.c"
    src = path.read_text()
    src = edit(src, "    Solver *core = s->core;\n    if (s->capacity_limit || core->lrat)",
               '''    Solver *core = s->core;
    if (getenv("SMALL_LISTS")) core->watches->compact = true;
    if (getenv("SCALAR") || s->capacity_limit || core->lrat)''')
    src = edit(src, "    Lit *input = realloc(core->input,", "    if (!getenv(\"GROW_INPUT\")) {\n    Lit *input = realloc(core->input,")
    src = edit(src, "    core->defer_watches = true;", "    }\n    core->defer_watches = !getenv(\"GROW_LISTS\");")
    src = edit(src, "    core->defer_watches = false;\n    if (!watch_allocate_pool",
               "    if (!core->defer_watches) return finish_input(s);\n    core->defer_watches = false;\n    if (!watch_allocate_pool")
    site = "int bsat_solve(bsat *s,const int *assumptions,size_t count) {"
    src = edit(src, site, PROBE + site + "\n    memory_report(s->core);")
    site = "    uint64_t owned=solver_memory(s->core).total;"
    path.write_text(edit(src, site, "    memory_report(s->core);\n" + site))
    path = folder / "logic/src/solve.c"
    src = path.read_text()
    site = "    bool batch = "
    src = edit(src, site, "    clock_t start_import = clock();\n" + site)
    site = "    if (incremental && f.variables > ctx->introduced) {"
    src = edit(src, site, r'''    fprintf(stderr,"import %.9f\n",(clock()-start_import)/(double)CLOCKS_PER_SEC);
''' + site)
    path.write_text("#include <time.h>\n" + src)
    subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True, stdout=subprocess.DEVNULL)
    return folder / "logic/build/release/bsat-smt"


def order(i, j):
    k = (i // len(CORES) + i % len(CORES) + j) % len(MODES)
    return MODES[k:] + MODES[:k]


def measure(output):
    require(not output.exists(), "use a fresh path")
    commands = timed.setup(False)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        exe = build(folder)
        flags = [("SCALAR",), ("SCALAR", "SMALL_LISTS"), ("GROW_LISTS",), ("GROW_INPUT",), ()]
        for name, mode in zip(MODES, flags):
            commands[name] = ["/usr/bin/env", *[f"{f}=1" for f in mode], exe, "--simplify", "--profile"]
        header = dict(host=platform.node().split(".")[0], runner=digest(Path(__file__)), sources=source_digest(),
                      instrumented=source_digest(folder), binary=digest(exe), cores=CORES,
                      checker=digest(commands["z3"][0]), seconds=10, fields=FIELDS)
        items = cases()
        rows = {c["sha256"]: [] for c in items}

        def run(argv, limit):
            if exe not in argv:
                return timed.linux(argv, limit)
            stats, out, err, late = timed.linux(argv, header["seconds"])
            m = re.fullmatch(rb"import ([\d.]+)\nmemory([ 0-9]+)\nmemory([ 0-9]+)\n"
                             rb"search [\d.]+ conflicts (\d+) decisions (\d+) propagations (\d+)", err)
            require(m and not late and not stats["exit"], (err[:300], stats))
            stats["submit_s"] = float(m[1])
            for name, block in (("initial", m[2]), ("final", m[3])):
                stats[name] = list(map(int, block.split()))
                require(len(stats[name]) == len(FIELDS), name)
            stats["work"] = list(map(int, m.groups()[3:]))
            return stats, out, b"", False

        for j in range(len(MODES)):
            def trial(i, item):
                row = timed.run_case(item, order(i, j), commands, run, ROOT)
                require(all(r["outcome"] == "match" for r in row["runs"].values()), item["path"])
                return row
            for group, t in zip(rows.values(), parallel(items, trial)):
                group.append(t)
            print(header["host"], j, flush=True)
        save(output, header, rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    measure(parser.parse_args().report)
