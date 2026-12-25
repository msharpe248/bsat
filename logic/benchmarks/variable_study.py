"""Separate repeated array growth, unused variable slots and watch initialization."""
import argparse
from pathlib import Path
import platform
import re
import subprocess
import tempfile

from calysto_study import cases
from fetch import digest
from growth_study import order
from holdout import require
from holdout3 import ROOT
from holdout_run import CORES, parallel, save
from run import source_digest
from scan_control import copy_sources
from watch_study import edit
import timed

BASE = "255f92aca7d5b83b1b83394c37c6bc315848dad6a1242199ffa3542c634a5969"
MODES = ["double", "rounded", "exact", "lazy"]
FIELDS = ["variables", "capacity", "growths", "arrays_bytes", "lists_bytes",
          "watches_bytes", "owned_bytes", "heap_size"]
RESERVE = r"""
unsigned study_growths;
bool study_reserve(Solver *s, Var largest) {
    const char *mode = getenv("BSAT_VAR_STUDY");
    if (!strcmp(mode, "double")) return true;
    uint32_t cap = VAR_INITIAL_CAPACITY;
    if (!strcmp(mode, "rounded"))
        while (cap < largest) cap *= 2;
    else if (cap < largest) cap = largest;
    if (!grow_var_arrays(s, cap)) return false;
    s->var_capacity = cap;
    return true;
}
"""
REPORT = r"""
extern unsigned study_growths;
extern bool study_reserve(Solver *, Var);
static void snapshot(Solver *s) {
    SolverMemory m = solver_memory(s);
    uint64_t table = 2 * ((uint64_t)s->watches->num_vars + 1) * sizeof(WatchList);
    uint64_t values[] = {s->num_vars, s->var_capacity, study_growths, m.variables,
                         table, m.watches, m.total, s->order.size};
    fprintf(stderr, "vars");
    for (size_t i = 0; i < sizeof values / sizeof *values; ++i)
        fprintf(stderr, " %llu", (unsigned long long)values[i]);
    fputc('\n', stderr);
}
"""
LAZY = """
    if (!wm->num_vars && !strcmp(getenv("BSAT_VAR_STUDY"), "lazy")) {
        WatchList *lists = calloc(new_num_lits, sizeof *lists);
        if (!lists) return false;
        memcpy(lists, wm->lists, old_num_lits * sizeof *lists);
        free(wm->lists);
        wm->lists = lists;
        wm->num_vars = new_num_vars;
        return true;
    }
"""


def instrument(folder):
    copy_sources(folder)
    src = folder / "competition/c/src"
    p = src / "solver.c"
    site = "static bool grow_var_arrays(Solver* s, uint32_t new_capacity) {"
    s = edit(p.read_text(), site, "extern unsigned study_growths;\n" + site + "\n    ++study_growths;")
    site = "Var solver_new_var(Solver* s) {"
    p.write_text(edit(s, site, RESERVE + site))
    p = src / "watch.c"
    site = "    // Grow the lists array"
    p.write_text(edit(p.read_text(), site, LAZY + site))
    p = src / "bsat.c"
    site = "static int load_clauses3("
    s = edit(p.read_text(), site, REPORT + site)
    site = "    size_t words = count;"
    s = edit(s, site, '''    Var largest = 0;
    bool reserve = strcmp(getenv("BSAT_VAR_STUDY"), "double") != 0;
''' + site)
    site = "        words += !!row[0] + !!row[1] + !!row[2];"
    s = edit(s, site, site + """
        if (reserve) for (unsigned j = 0; j < 3; ++j) {
            uint32_t id = row[j] < 0 ? 0u - (uint32_t)row[j] : (uint32_t)row[j];
            if (id > MAX_VARS) goto bad;
            if (id > largest) largest = id;
        }""")
    site = "    core->defer_watches = true;"
    s = edit(s, site, "    if (!study_reserve(core, largest)) goto bad;\n" + site)
    site = "int bsat_solve(bsat *s,const int *assumptions,size_t count) {"
    s = edit(s, site, site + "\n    snapshot(s->core);")
    site = "    uint64_t owned=solver_memory(s->core).total;"
    p.write_text(edit(s, site, "    snapshot(s->core);\n" + site))
    p = folder / "logic/src/solve.c"
    site = "    bool batch = "
    s = edit(p.read_text(), site, "    clock_t start_import = clock();\n" + site)
    site = "    if (incremental && f.variables > ctx->introduced) {"
    s = edit(s, site, r'''    fprintf(stderr,"import %.9f\n",(clock()-start_import)/(double)CLOCKS_PER_SEC);
''' + site)
    p.write_text("#include <time.h>\n" + s)
    subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True, stdout=subprocess.DEVNULL)
    return folder / "logic/build/release/bsat-smt"


def measure(output):
    require(not output.exists() and source_digest() == BASE, "output or source")
    commands = timed.setup(False)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        exe = instrument(folder)
        for name in MODES:
            commands[name] = ["/usr/bin/env", f"BSAT_VAR_STUDY={name}", exe, "--simplify", "--profile"]
        header = dict(host=platform.node().split(".")[0], runner=digest(Path(__file__)), sources=source_digest(),
                      instrumented=source_digest(folder), binary=digest(exe), cores=CORES, modes=MODES,
                      checker=digest(commands["z3"][0]), seconds=10, fields=FIELDS)
        items = cases()
        rows = {c["sha256"]: [] for c in items}

        def run(argv, limit):
            if exe not in argv:
                return timed.linux(argv, limit)
            stats, out, err, late = timed.linux(argv, header["seconds"])
            m = re.fullmatch(rb"import ([\d.]+)\nvars([ 0-9]+)\nvars([ 0-9]+)\n"
                             rb"search [\d.]+ conflicts (\d+) decisions (\d+) propagations (\d+)", err)
            require(m and not late and not stats["exit"], (err[:400], stats))
            stats["submit_s"] = float(m[1])
            for name, block in (("loaded", m[2]), ("final", m[3])):
                stats[name] = list(map(int, block.split()))
                require(len(stats[name]) == len(FIELDS), name)
            stats["work"] = list(map(int, m.groups()[3:]))
            return stats, out, b"", False

        for j in range(len(MODES)):
            def trial(i, item):
                row = timed.run_case(item, order(i, j, MODES), commands, run, ROOT)
                require(all(r["outcome"] == "match" for r in row["runs"].values()), item["path"])
                return row

            for group, row in zip(rows.values(), parallel(items, trial)):
                group.append(row)
            print(header["host"], j, flush=True)
        save(output, header, rows=rows)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    measure(cli.parse_args().output)
