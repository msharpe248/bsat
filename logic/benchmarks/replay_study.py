"""Compare watch replay and the cost of touching fresh pool pages in lesson 55."""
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

BASE = "ae6a7f919aad898cc3aa1282e3b3dc8d42c1bf1d7b9f0fdcae389e3161f2f06b"
MODES = ["ordinary", "direct", "warm"]
FIELDS = ["pool", "touch", "fill"]
PAIR = """        WatchList *a = watch_list(wm, cl[0]);
        WatchList *b = watch_list(wm, cl[1]);
        if (a->size < a->capacity && b->size < b->capacity) {
            a->watches[a->size++] = (Watch){cr, cl[1]};
            b->watches[b->size++] = (Watch){cr, cl[0]};
            wm->updates += 2;
        } else {
            watch_add(wm, cl[0], cr, cl[1]);
            watch_add(wm, cl[1], cr, cl[0]);
            if (wm->failed) { s->error = true; return; }
        }"""
CHECK = r"""
    clock_t end = clock();
    /* Walk backwards, consuming each list from its tail. Check the
       reference, order and blocker of every endpoint outside the timer. */
    size_t binary = 0;
    if (core->error || wm->failed || wm->updates != wm->pool_size) abort();
    for (uint32_t i = core->num_clauses; i; --i) {
        CRef ref = core->clauses[i-1];
        uint32_t n = CLAUSE_SIZE(core->arena, ref);
        if (n < 2) continue;
        const Lit *cl = CLAUSE_LITS(core->arena, ref);
        if (n == 2) { binary += 2; ref = INVALID_CLAUSE; }
        for (unsigned j = 0; j < 2; ++j) {
            WatchList *list = watch_list(wm, cl[j]);
            if (!list->size) abort();
            Watch w = list->watches[--list->size];
            if (w.cref != ref || w.blocker != cl[1-j]) abort();
        }
    }
    for (uint32_t i = 0; i < wm->pool_lists; ++i) {
        WatchList *wl = wm->lists + i;
        if (wl->size || (wl->capacity && !wm->pooled[i])) abort();
        wl->size = wl->capacity;
    }
    fprintf(stderr, "replay %zu %zu %.9f %.9f %.9f\n", wm->pool_size, binary,
            (allocated-start)/(double)CLOCKS_PER_SEC, (ready-allocated)/(double)CLOCKS_PER_SEC,
            (end-ready)/(double)CLOCKS_PER_SEC);
"""


def instrument(folder):
    copy_sources(folder)
    src = folder / "competition/c/src"
    p = src / "solver.c"
    s = p.read_text()
    start = s.index("void solver_replay_watches(")
    body = s[start:s.index("\n}", start) + 2]
    direct = edit(body, """        watch_add(wm, cl[0], cr, cl[1]);
        watch_add(wm, cl[1], cr, cl[0]);
        if (wm->failed) { s->error = true; return; }""", PAIR)
    p.write_text(edit(s, body, body + "\n" + direct.replace("solver_replay_watches", "probe_direct")))
    p = src / "bsat.c"
    s = edit(p.read_text(), """    if (!watch_allocate_pool(core->watches)) goto bad;
    solver_replay_watches(core);""", """    extern void probe_direct(Solver *);
    const char *mode = getenv("BSAT_REPLAY");
    WatchManager *wm = core->watches;
    clock_t start = clock();
    if (!watch_allocate_pool(wm) || !wm->pool) abort();
    clock_t allocated = clock(), ready = allocated;
    if (!strcmp(mode, "warm")) {
        memset(wm->pool, 0, wm->pool_size * sizeof(Watch));
        ready = clock();
    }
    if (!strcmp(mode, "ordinary")) solver_replay_watches(core);
    else probe_direct(core);
""" + CHECK)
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
            commands[name] = ["/usr/bin/env", f"BSAT_REPLAY={name}", exe, "--simplify", "--profile"]
        header = dict(host=platform.node().split(".")[0], runner=digest(Path(__file__)), sources=source_digest(),
                      instrumented=source_digest(folder), binary=digest(exe), cores=CORES, modes=MODES,
                      checker=digest(commands["z3"][0]), seconds=10, fields=FIELDS)
        items = cases()
        rows = {c["sha256"]: [] for c in items}

        def run(argv, limit):
            if exe not in argv:
                return timed.linux(argv, limit)
            stats, out, err, late = timed.linux(argv, header["seconds"])
            m = re.fullmatch(rb"replay (\d+) (\d+)([ 0-9.]+)\n"
                             rb"search [\d.]+ conflicts (\d+) decisions (\d+) propagations (\d+)", err)
            require(m and not late and not stats["exit"], (err[:400], stats))
            stats["endpoints"], stats["binary"] = int(m[1]), int(m[2])
            stats["phases_s"] = list(map(float, m[3].split()))
            require(len(stats["phases_s"]) == len(FIELDS), err)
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
