"""Measure pooled watch growth and checkpoint rebuilds on the retired Calysto sample."""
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
from watch_study import edit
import timed

BASE = "1b97be57e1744df7eb4831dbbcaff9e7aba7d6258a9f80119a5b4c08311c90d5"
MODES = ["double", "first50", "first25", "compact"]
FIELDS = ["watch_bytes", "total_bytes", "pool_entries", "borrowed_lists", "borrowed_entries",
          "detaches", "abandoned_entries", "allocations", "growth_ns"]
COUNTERS = r"""
#include <time.h>
static inline uint64_t growth_now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000000000 + t.tv_nsec;
}
"""
WRAPPER = r"""
static inline bool watchlist_reserve_next(WatchManager *wm, WatchList *wl) {
    if (wl->size < wl->capacity) return true;
    uint64_t start = growth_now();
    bool ok = measured_grow(wm, wl);
    wm->growth_ns += growth_now() - start;
    ++wm->allocations;
    return ok;
}
"""
REPORT = r"""
static void report_growth(Solver *s) {
    WatchManager *wm = s->watches;
    SolverMemory m = solver_memory(s);
    uint64_t count = 0, entries = 0;
    for (uint32_t i = 0; i < wm->pool_lists; ++i) {
        if (!wm->pooled[i]) continue;
        ++count;
        entries += wm->lists[i].capacity;
    }
    uint64_t values[] = {m.watches, m.total, wm->pool_size, count, entries,
                         wm->detaches, wm->abandoned, wm->allocations, wm->growth_ns};
    fprintf(stderr, "growth");
    for (size_t i = 0; i < sizeof values / sizeof *values; ++i)
        fprintf(stderr, " %llu", (unsigned long long)values[i]);
    fputc('\n', stderr);
}
"""
RETRY = r"""
    if (getenv("BSAT_STUDY_REBUILD")) {
        int first = status;
        clock_t start = clock();
        if (!bsat_checkpoint(solver)) abort();
        fprintf(stderr, "checkpoint %.9f\n", (clock()-start)/(double)CLOCKS_PER_SEC);
        status = bsat_solve(solver, NULL, 0);
        if (first != status) abort();
    }
"""


def instrument(folder, variants):
    copy_sources(folder)
    backend = folder / "competition/c"
    p = backend / "include/watch.h"
    site = "    size_t pool_size;"
    s = edit(p.read_text(), site, site + "\n    uint64_t allocations, growth_ns, detaches, abandoned, divisor;")
    s = edit(s, "static inline bool watchlist_reserve_next(", COUNTERS + "static inline bool measured_grow(")
    site = "// Remove watch at index"
    s = edit(s, site, WRAPPER + site)
    if variants:
        site = "            return watch_detach(wm, wl, new_cap);"
        s = edit(s, site, """            return watch_detach(wm, wl, wm->divisor ?
                cap + (cap + wm->divisor - 1) / wm->divisor : new_cap);""")
    p.write_text(s)
    p = backend / "src/watch.c"
    site = "    wm->pooled[wl - wm->lists] = 0;"
    s = edit(p.read_text(), site, "    ++wm->detaches;\n    wm->abandoned += wl->capacity;\n" + site)
    if variants:
        site = "    wm->pool_size = total;"
        s = edit(s, site, site + """
    const char *mode = getenv("BSAT_STUDY_MODE");
    if (!strcmp(mode, "compact")) wm->compact = true;
    if (!strcmp(mode, "first50")) wm->divisor = 2;
    if (!strcmp(mode, "first25")) wm->divisor = 4;""")
    p.write_text(s)
    p = backend / "src/bsat.c"
    site = "int bsat_solve(bsat *s,const int *assumptions,size_t count) {"
    s = edit(p.read_text(), site, REPORT + site + "\n    report_growth(s->core);")
    site = "    uint64_t owned=solver_memory(s->core).total;"
    p.write_text(edit(s, site, "    report_growth(s->core);\n" + site))
    p = folder / "logic/src/solve.c"
    site = "                             : bsat_solve(solver, NULL, 0);"
    p.write_text("#include <time.h>\n" + edit(p.read_text(), site, site + RETRY))
    subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True, stdout=subprocess.DEVNULL)
    return folder / "logic/build/release/bsat-smt"


def order(i, j, modes):
    k = (i // len(CORES) + i % len(CORES) + j) % len(modes)
    return modes[k:] + modes[:k]


def measure(output, checkpoint):
    require(not output.exists() and (checkpoint or source_digest() == BASE), "output or source")
    commands = timed.setup(False)
    modes = ["once", "retry"] if checkpoint else MODES
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        exe = instrument(folder, not checkpoint)
        for name in modes:
            flags = ["BSAT_STUDY_REBUILD=1"] if name == "retry" else []
            commands[name] = ["/usr/bin/env", f"BSAT_STUDY_MODE={name}", *flags, exe, "--simplify", "--profile"]
        header = dict(host=platform.node().split(".")[0], runner=digest(Path(__file__)), sources=source_digest(),
                      instrumented=source_digest(folder), binary=digest(exe), cores=CORES, modes=modes,
                      checker=digest(commands["z3"][0]), seconds=10, fields=FIELDS)
        items = cases()
        rows = {c["sha256"]: [] for c in items}

        def run(argv, limit):
            if exe not in argv:
                return timed.linux(argv, limit)
            stats, out, err, late = timed.linux(argv, header["seconds"])
            stages = ["initial", "final"]
            if "BSAT_STUDY_REBUILD=1" in argv:
                stages += ["rebuilt", "retried"]
            lines = err.splitlines()
            require(not late and not stats["exit"] and len(lines) == len(stages) + len(stages)//2, err[:500])
            if len(stages) == 4:
                timer = lines.pop(2)
                require(re.fullmatch(rb"checkpoint [\d.]+", timer), timer)
                stats["checkpoint_s"] = float(timer.split()[1])
            for name, line in zip(stages, lines):
                require(line.startswith(b"growth "), line)
                stats[name] = list(map(int, line.split()[1:]))
                require(len(stats[name]) == len(FIELDS), name)
            work = re.fullmatch(rb"search [\d.]+ conflicts (\d+) decisions (\d+) propagations (\d+)", lines[-1])
            require(work, lines[-1])
            stats["work"] = list(map(int, work.groups()))
            return stats, out, b"", False

        for j in range(4):
            def trial(i, item):
                row = timed.run_case(item, order(i, j, modes), commands, run, ROOT)
                require(all(r["outcome"] == "match" for r in row["runs"].values()), item["path"])
                return row

            for group, row in zip(rows.values(), parallel(items, trial)):
                group.append(row)
            print(header["host"], j, flush=True)
        save(output, header, rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--checkpoint", action="store_true")
    args = parser.parse_args()
    measure(args.output, args.checkpoint)
