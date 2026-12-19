"""Run the fixed 30-second competition comparison on pinned Linux cores."""
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
import lzma
import os
from pathlib import Path
import random
import shutil
import sys
import tempfile
from types import SimpleNamespace

from competition import ROOT
from general_eval import SOLVER, trial

PACK = "satcomp-long"
MANIFEST = ROOT / "benchmark_results" / (PACK + ".json")
SEEDS = (71, 113)
MODES = ("default", "horizon-heap", "kissat")
SECONDS = 30
KISSAT = ROOT / "kissat/build/kissat"
CHECKER = ROOT / "checker"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def schedule():
    # One case from each half of the list per core. Spread each six-case
    # stratum across both hosts and leave logical CPU 0 idle on each.
    cases = json.loads(MANIFEST.read_text())["cases"]
    if len(cases) != 36 or len({c["sha256"] for c in cases}) != 36:
        raise ValueError("expected 36 different inputs")
    for index, case in enumerate(cases):
        slot = (index * 7) % 18
        host, core = ("ai01", slot+1) if slot < 7 else ("ai02", slot-6)
        yield host, core, index, case


def run_core(job):
    host, run, core, cases = job
    os.sched_setaffinity(0, {core})
    if os.sched_getaffinity(0) != {core}:
        raise RuntimeError(f"failed to pin CPU {core}")
    cfg = SimpleNamespace(solver=SOLVER, kissat=KISSAT, checker=CHECKER,
                          seconds=SECONDS, horizon=True, check_timeout=900)
    with (run / f"core-{core}.jsonl").open("x") as out:
        for index, case in cases:
            expected = {"SAT": 10, "UNSAT": 20}[case["expected"]]
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "input.cnf"
                with lzma.open(ROOT / PACK / case["path"]) as src, path.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
                for seed in SEEDS:
                    modes = list(MODES)
                    random.Random(f"{index}-{seed}").shuffle(modes)
                    for name in modes:
                        row = trial(cfg, path, seed, name)
                        if row["status"] not in (0, expected):
                            raise ValueError((index, row))
                        record = dict(host=host, core=core, family=Path(case["path"]).parent.name,
                                      index=index, expected=expected, **row)
                        print(json.dumps(record), file=out, flush=True)
                        print(host, core, index, seed, name, row["status"], row["par2"], flush=True)


def run_host(host, run):
    jobs = defaultdict(list)
    for machine, core, index, case in schedule():
        if host == machine:
            if digest(ROOT / PACK / case["path"]) != case["sha256"]:
                raise ValueError(case["path"])
            jobs[core].append((index, case))
    if not jobs or not set(jobs).issubset(os.sched_getaffinity(0)):
        raise ValueError(f"missing cores for {host}")
    topology = {}
    for core in jobs:
        base = Path(f"/sys/devices/system/cpu/cpu{core}/topology")
        topology[core] = (base / "thread_siblings_list").read_text().strip()
    if len(set(topology.values())) != len(jobs):
        raise ValueError("overlapping physical cores")
    model = next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                 if line.startswith("model name"))
    metadata = dict(host=host, model=model, siblings=topology, manifest=digest(MANIFEST),
                    seconds=SECONDS, seeds=SEEDS, modes=MODES,
                    binaries={p.name: digest(p) for p in (SOLVER, KISSAT, CHECKER)})
    (run / "machine.json").write_text(json.dumps(metadata, indent=2) + "\n")
    with ProcessPoolExecutor(len(jobs)) as pool:
        list(pool.map(run_core, [(host, run, core, cases) for core, cases in jobs.items()]))


if __name__ == "__main__":
    run_host(sys.argv[1], Path(sys.argv[2]))
