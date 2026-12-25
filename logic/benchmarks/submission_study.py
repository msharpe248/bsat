"""Time the parts of a fresh Calysto import in a private lesson 54 build."""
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

BASE = "955e824652ec27f2c226e87f2564c28f640bb48c801c4e06db4af35db683244a"
MODES = ["ordinary", "prechecked", "split"]
FIELDS = ["scan", "reserve", "translate", "submit", "pool", "replay"]


def instrument(folder):
    copy_sources(folder)
    p = folder / "competition/c/src/bsat.c"
    site = "    size_t words = count;"
    s = edit(p.read_text(), site, '''    const char *mode = getenv("BSAT_SUBMISSION");
    bool split = !strcmp(mode, "split"), ordinary = !strcmp(mode, "ordinary");
    clock_t t[7] = {clock()};
''' + site)
    site = "    /* Keep the existing per-clause capacity checks and LRAT reason IDs. */"
    s = edit(s, site, "    if (!reserve) abort();\n    t[1] = clock();\n" + site)
    site = "    core->defer_watches = true;"
    s = edit(s, site, '''    if (!ordinary && !extend_namespace(s, largest)) goto bad;
    t[2] = clock();
    /* In split mode only, stage the converted literals in the owned rows.
       MAX_VARS ensures each encoded literal fits a positive int. */
    if (split)
        for (size_t i = 0; i < count; ++i)
            for (unsigned j = 0; j < 3 && rows[i][j]; ++j)
                (*owned)[i][j] = (int)fromDimacs(rows[i][j]);
    t[3] = split ? clock() : t[2];
''' + site)
    site = "        if (!translate_into(s, row, n, true, small)) goto bad;"
    s = edit(s, site, '''        if (ordinary) {
    ''' + site + '''
        } else {
            for (unsigned j = 0; j < n; ++j)
                small[j] = split ? (Lit)row[j] : fromDimacs(row[j]);
        }''')
    site = "    /* No further access to rows. Release them before touching the pool. */"
    s = edit(s, site, "    t[4] = clock();\n" + site)
    site = "    solver_replay_watches(core);"
    s = edit(s, site, "    t[5] = clock();\n" + site + r'''
    t[6] = clock();
    fprintf(stderr, "phases %zu %zu", count, words);
    for (unsigned i = 1; i <= 6; ++i)
        fprintf(stderr, " %.9f", (t[i]-t[i-1])/(double)CLOCKS_PER_SEC);
    fputc('\n', stderr);''')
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
            commands[name] = ["/usr/bin/env", f"BSAT_SUBMISSION={name}", exe, "--simplify", "--profile"]
        header = dict(host=platform.node().split(".")[0], runner=digest(Path(__file__)), sources=source_digest(),
                      instrumented=source_digest(folder), binary=digest(exe), cores=CORES, modes=MODES,
                      checker=digest(commands["z3"][0]), seconds=10, fields=FIELDS)
        items = cases()
        rows = {c["sha256"]: [] for c in items}

        def run(argv, limit):
            if exe not in argv:
                return timed.linux(argv, limit)
            stats, out, err, late = timed.linux(argv, header["seconds"])
            m = re.fullmatch(rb"phases (\d+) (\d+)([ 0-9.]+)\n"
                             rb"search [\d.]+ conflicts (\d+) decisions (\d+) propagations (\d+)", err)
            require(m and not late and not stats["exit"], (err[:400], stats))
            stats["clauses"], stats["words"] = int(m[1]), int(m[2])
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
