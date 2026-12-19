"""Compare VMTF sort thresholds in two pinned builds at fixed conflict counts.

Use from a prepared Linux study directory with a checker and the named input pack.
The alternative is built in temporary storage. Output is JSONL on stdout.
"""
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
import gzip
import json
import math
import re
from statistics import geometric_mean, median
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile

import compiler_bench as cb
from study import BASE, WIDE

LIMIT = 30000
SEEDS = {"ai01": 827, "ai02": 829}


def indices(pack, core):
    return cb.PAIRS[core-1] if pack == "baseline" else range(core-1, 46, 7)


def run(job):
    host, pack, core, work, solvers, cases_on_core = job
    os.sched_setaffinity(0, {core})
    cb.LIMIT = LIMIT
    seed = SEEDS[host]
    cases = cb.archive_cases(cb.ROOT, pack, BASE if pack == "baseline" else WIDE)
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        path = Path(tmp)/"input.cnf"
        for i in cases_on_core:
            cb.unpack(cb.ROOT/pack, cases[i], path)
            reference = None
            for rep in range(3):
                modes = sorted(solvers)
                random.Random(f"{i}/{rep}").shuffle(modes)
                for m in modes:
                    result = cb.execute(solvers[m], path, "fixed", seed)
                    key = [result[k] for k in ("counts", "status", "proof", "model")]
                    if reference is not None and key != reference:
                        raise ValueError((i, m, key, reference))
                    reference = key
                    print(json.dumps(dict(i=i, rep=rep, m=m, host=host, core=core,
                                          seed=seed, **result)), flush=True)


def benchmark(host, pack):
    if pack not in ("wide", "baseline") or host not in SEEDS:
        raise ValueError((host, pack))
    with tempfile.TemporaryDirectory(dir=cb.ROOT.parent) as tmp:
        work = Path(tmp)
        shutil.copytree(cb.ROOT/"src", work/"src")
        for name in ("include", "ai", "Makefile", "VERSION"):
            (work/name).symlink_to(cb.ROOT/name)
        path = work/"src/vmtf.c"
        text = path.read_text()
        current = 16 if "if (count <= 16)" in text else 64
        other = 64 if current == 16 else 16
        token = f"if (count <= {current})"
        if text.count(token) != 1:
            raise ValueError("expected one VMTF sort threshold")
        path.write_text(text.replace(token, f"if (count <= {other})"))
        subprocess.run(["make", "-s", "-j6", "all"], cwd=work, check=True, stdout=sys.stderr)
        solvers = {current: cb.ROOT/"bin/bsat", other: work/"bin/bsat"}
        print(json.dumps({m: cb.digest(s) for m, s in solvers.items()}), file=sys.stderr)
        with ProcessPoolExecutor(7, mp_context=get_context("fork")) as pool:
            list(pool.map(run, [(host, pack, i, work, solvers, indices(pack, i))
                                for i in range(1, 8)]))


def compare(host, pack, entry, modes=(16, 64), roster=indices):
    hashes = entry["binaries"]
    if (set(hashes) != set(map(str, modes)) or len(set(hashes.values())) != 2 or
            any(not re.fullmatch("[0-9a-f]{64}", h) for h in hashes.values())):
        raise ValueError("invalid binary digests")
    expected = {(i, core, rep, m) for core in range(1, 8) for i in roster(pack, core)
                for rep in range(3) for m in modes}
    times, results = {}, {}
    for row in entry["rows"]:
        i, m = row["i"], row["m"]
        key = (i, row["core"], row["rep"], m)
        if key not in expected or row["host"] != host or row["seed"] != SEEDS[host]:
            raise ValueError(("unexpected trial", key))
        expected.remove(key)
        status, cpu, counts = row["status"], row["cpu"], row["counts"]
        if (not 0 < cpu < math.inf or status not in (0, 10, 20) or
                not status and counts["Conflicts"] != LIMIT or
                set(counts) != set(cb.COUNTS) or
                any(type(n) is not int or n < 0 for n in counts.values()) or
                any(not re.fullmatch("[0-9a-f]{64}", row[k]) for k in ("proof", "model"))):
            raise ValueError(("invalid result", key))
        result = (status, counts, row["proof"], row["model"])
        if results.setdefault(i, result) != result:
            raise ValueError(("search changed", key))
        times.setdefault((i, m), []).append(cpu)
    if expected:
        raise ValueError(("missing trial", next(iter(expected))))
    for capped in (False, True):
        ratios = [median(times[i, modes[1]])/median(times[i, modes[0]])
                  for i, result in results.items() if not capped or result[0] == 0]
        if ratios:
            print(pack, host, "capped" if capped else "all",
                  f"{sum(x < 1 for x in ratios)}/{len(ratios)} faster",
                  f"CPU saving {100*(1-geometric_mean(ratios)):.2f}%")


def report():
    with gzip.open(cb.ROOT/"benchmark_results/cdcl/vmtf.json.gz") as f:
        archive = json.load(f)
    for pack in ("baseline", "wide"):
        for host in SEEDS:
            compare(host, pack, archive[pack][host])


if __name__ == "__main__":
    if sys.argv[1:] == ["report"]:
        report()
    else:
        benchmark(*sys.argv[1:])
