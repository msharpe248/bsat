"""Isolate arena reservation on a pooled checkpoint in a private build."""
import argparse
from pathlib import Path
import platform
import re
import subprocess
import tempfile

from calysto_study import cases
from checkpoint_pair import wrapper
from fetch import digest
from growth_study import order
from holdout import require
from holdout3 import ROOT
from holdout_run import CORES, parallel, save
from run import LOGIC, source_digest
from scan_control import copy_sources
from watch_study import edit
import timed

MODES = ["current", "reserve"]
BASE = "1464428970089cf79fd9af3aa631095917e1c26c243323a72539b86c52e7ceed"
PROBE = """
    if (fresh->defer_watches) {
        uint64_t need = 1 + (uint64_t)s->input_size +
            (uint64_t)s->input_clauses * (sizeof(ClauseHeader) / sizeof(uint32_t) - 1);
        if (need <= MAX_CLAUSES && !arena_reserve(fresh->arena, (size_t)need)) {
            fresh->error = true;
            goto incomplete;
        }
    }
"""


def build(dest):
    copy_sources(dest)
    p = dest / "competition/c/src/query_state.c"
    site = "    fresh->defer_watches = s->watches->pool && !s->lrat;"
    p.write_text(edit(p.read_text(), site, site + PROBE))
    subprocess.run(["make", "-C", dest / "logic", "-j6", "smt"], check=True, stdout=subprocess.DEVNULL)


def measure(output):
    require(not output.exists() and source_digest() == BASE, "output or source")
    commands = timed.setup(False)
    with tempfile.TemporaryDirectory() as tmp:
        reserve = Path(tmp) / "reserve-src"
        build(reserve)
        libraries = {}
        for name, root in zip(MODES, (LOGIC.parent, reserve)):
            commands[name] = [wrapper(root, Path(tmp) / name), "--simplify"]
            libraries[name] = digest(root / "competition/c/bin/libbsat_logic.so")
        header = dict(host=platform.node().split(".")[0], runner=digest(Path(__file__)), sources=BASE,
                      candidate=source_digest(reserve), libraries=libraries, cores=CORES, seconds=5,
                      tools={n: digest(commands[n][0]) for n in MODES + ["z3"]})
        items = cases()
        rows = {c["sha256"]: [] for c in items}

        def run(argv, limit):
            if argv[0] == commands["z3"][0]:
                return timed.linux(argv, limit)
            stats, out, err, late = timed.linux(argv, header["seconds"])
            m = re.fullmatch(rb"checkpoint ([\d.]+)", err)
            require(m and not late and not stats["exit"], (err[:200], stats))
            stats["checkpoint_s"] = float(m[1])
            return stats, out, b"", False

        for j in range(6):
            def trial(i, item):
                row = timed.run_case(item, order(i, j, MODES), commands, run, ROOT)
                require(all(r["outcome"] == "match" for r in row["runs"].values()), item["path"])
                return row

            for group, row in zip(rows.values(), parallel(items, trial)):
                group.append(row)
            print(header["host"], j, flush=True)
        save(output, header, rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    measure(parser.parse_args().output)
