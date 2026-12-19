"""Compare the compact level mask with the original two-pass LBD calculation."""
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
import gzip
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from queue_bench import run, compare, SEEDS
from study import ROOT, digest

# Wide inputs that hit the cap within five CPU seconds on both hosts in
# the first 16-variable cutoff trial of the earlier queue experiment.
CASES = (0, 2, 3, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 21, 22, 23,
         24, 30, 31, 32, 33, 38, 39, 44, 45)


def roster(pack, core):
    return CASES[core-1::7]


def benchmark(host):
    if host not in SEEDS:
        raise ValueError(host)
    with tempfile.TemporaryDirectory(dir=ROOT.parent) as tmp:
        work = Path(tmp)
        shutil.copytree(ROOT/"src", work/"src")
        for name in ("include", "ai", "Makefile", "VERSION"):
            (work/name).symlink_to(ROOT/name)
        path = work/"src/solver.c"
        text = path.read_text()
        begin = text.index("    /* Compact LBD")
        end = text.index("    // Separate level marks", begin)
        path.write_text(text[:begin]+text[end:])
        subprocess.run(["make", "-s", "-j6", "all"], cwd=work, check=True, stdout=sys.stderr)
        solvers = {0: work/"bin/bsat", 256: ROOT/"bin/bsat"}
        print(json.dumps({m: digest(s) for m, s in solvers.items()}), file=sys.stderr)
        with ProcessPoolExecutor(7, mp_context=get_context("fork")) as pool:
            list(pool.map(run, [(host, "wide", i, work, solvers, roster("wide", i))
                                for i in range(1, 8)]))


if __name__ == "__main__":
    if sys.argv[1:] == ["report"]:
        with gzip.open(ROOT/"benchmark_results/cdcl/lbd.json.gz") as f:
            archive = json.load(f)
        for host in SEEDS:
            compare(host, "wide", archive[host], (0, 256), roster)
    else:
        benchmark(*sys.argv[1:])
