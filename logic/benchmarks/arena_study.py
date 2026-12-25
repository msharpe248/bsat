"""Separate clause reservation from the lifetime of the SMT row buffer."""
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

BASE = "af8086a15d69730637f721107c1a660a9dd4d5dd14ed8413fdae0fec6ff132f4"
FLAGS = {"original": [], "arena": ["RESERVE"], "refs": ["REFS"], "early": ["EARLY"],
         "arena_refs": ["RESERVE", "REFS"], "arena_early": ["RESERVE", "EARLY"],
         "refs_early": ["REFS", "EARLY"], "combined": ["RESERVE", "REFS", "EARLY"]}
FIELDS = ["arena_used", "arena_capacity", "arena_growths", "refs_used", "refs_capacity",
          "input_bytes", "watch_entries", "peak_kib"]

REPORT = r"""
#include <sys/resource.h>
static void snapshot(Solver *s) {
    struct rusage u;
    if (getrusage(RUSAGE_SELF, &u)) abort();
    long peak = u.ru_maxrss;
#ifdef __APPLE__
    peak /= 1024;
#endif
    fprintf(stderr,"space %zu %zu %u %zu %zu %zu %zu %ld\n",
            s->arena->size * sizeof(uint32_t), s->arena->capacity * sizeof(uint32_t),
            s->arena->num_growths, s->num_clauses * sizeof(CRef),
            s->clauses_capacity * sizeof(CRef), s->input_size * sizeof(Lit),
            s->watches->pool_size, peak);
}
"""
RESERVE = r"""
    if (getenv("BSAT_STUDY_RESERVE")) {
        size_t need = 1 + words - count + count * (sizeof(ClauseHeader) / sizeof(uint32_t));
        if (!arena_reserve(core->arena, need)) abort();
    }
    if (getenv("BSAT_STUDY_REFS")) {
        core->clauses = realloc(core->clauses, count * sizeof(CRef));
        if (!core->clauses) abort();
        core->clauses_capacity = count;
    }
"""


def instrument(folder):
    copy_sources(folder)
    p = folder / "competition/c/src/bsat.c"
    site = "int bsat_load_clauses3("
    s = edit(p.read_text(), site, REPORT + site)
    site = "    core->defer_watches = true;"
    s = edit(s, site, RESERVE + site)
    site = "    core->defer_watches = false;"
    s = edit(s, site, site + """
    snapshot(core);
    if (getenv("BSAT_STUDY_EARLY")) free((void *)rows);""")
    s = edit(s, "    if (!watch_allocate_pool(core->watches)) goto bad;",
             "    if (!watch_allocate_pool(core->watches)) abort();")
    site = "    solver_replay_watches(core);"
    s = edit(s, site, site + "\n    snapshot(core);\n    if (bsat_error(s)) abort();")
    site = "    uint64_t owned=solver_memory(s->core).total;"
    p.write_text("#ifdef __APPLE__\n#define _DARWIN_C_SOURCE\n#endif\n" + edit(s, site, "    snapshot(s->core);\n" + site))
    p = folder / "logic/src/solve.c"
    site = "        if (!bsat_load_clauses3(solver, (const int (*)[3])f.clauses, count)) {"
    s = edit(p.read_text(), site, r'''        fprintf(stderr,"rows %zu %zu\n",count*sizeof *f.clauses, f.capacity*sizeof *f.clauses);
        clock_t start_import = clock();
''' + site)
    site = "        }\n    }\n    if (incremental && f.variables > ctx->introduced) {"
    s = edit(s, site, r'''        }
        if (getenv("BSAT_STUDY_EARLY")) f.clauses = NULL;
        fprintf(stderr,"import %.9f\n",(clock()-start_import)/(double)CLOCKS_PER_SEC);
    }
    if (incremental && f.variables > ctx->introduced) {''')
    p.write_text("#include <time.h>\n" + s)
    subprocess.run(["make", "-C", folder / "logic", "-j6", "smt"], check=True, stdout=subprocess.DEVNULL)
    return folder / "logic/build/release/bsat-smt"


def measure(output):
    require(not output.exists() and source_digest() == BASE, "output or source")
    commands = timed.setup(False)
    modes = list(FLAGS)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        exe = instrument(folder)
        for name, flags in FLAGS.items():
            commands[name] = ["/usr/bin/env", *[f"BSAT_STUDY_{f}=1" for f in flags], exe, "--simplify", "--profile"]
        header = dict(host=platform.node().split(".")[0], runner=digest(Path(__file__)), sources=source_digest(),
                      instrumented=source_digest(folder), binary=digest(exe), cores=CORES, modes=modes,
                      checker=digest(commands["z3"][0]), seconds=10, fields=FIELDS)
        items = cases()
        rows = {c["sha256"]: [] for c in items}

        def run(argv, limit):
            if exe not in argv:
                return timed.linux(argv, limit)
            stats, out, err, late = timed.linux(argv, header["seconds"])
            m = re.fullmatch(rb"rows (\d+) (\d+)\nspace([ 0-9]+)\nspace([ 0-9]+)\nimport ([\d.]+)\n"
                             rb"space([ 0-9]+)\nsearch [\d.]+ conflicts (\d+) decisions (\d+) propagations (\d+)", err)
            require(m and not late and not stats["exit"], (err[:400], stats))
            stats.update(rows_used=int(m[1]), rows_capacity=int(m[2]), submit_s=float(m[5]))
            for name, index in (("loaded", 3), ("watched", 4), ("final", 6)):
                stats[name] = list(map(int, m[index].split()))
                require(len(stats[name]) == len(FIELDS), name)
            stats["work"] = list(map(int, m.groups()[6:]))
            return stats, out, b"", False

        for j in range(len(modes)):
            def trial(i, item):
                row = timed.run_case(item, order(i, j, modes), commands, run, ROOT)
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
