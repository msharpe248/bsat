"""Run the fixed competition comparisons on pinned Linux cores."""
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
from typing import NamedTuple

from competition import ROOT
from general_eval import SOLVER, trial


class Experiment(NamedTuple):
    pack: str
    count: int
    seconds: int
    seeds: tuple
    modes: tuple

    @property
    def manifest(self):
        return ROOT / "benchmark_results" / (self.pack + ".json")


LONG = Experiment("satcomp-long", 36, 30, (71, 113), ("default", "horizon-heap", "kissat"))
STALL = Experiment("satcomp-stall", 18, 60, (137, 193), ("default", "horizon-heap", "stall", "kissat"))
EXPERIMENTS = {"long": LONG, "stall-long": STALL}
KISSAT = ROOT / "kissat/build/kissat"
CHECKER = ROOT / "checker"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def schedule(exp=LONG):
    # Permute each block of 18 over physical cores, leaving CPU 0 idle.
    cases = json.loads(exp.manifest.read_text())["cases"]
    if len(cases) != exp.count or len({c["sha256"] for c in cases}) != exp.count:
        raise ValueError("unexpected number of distinct inputs")
    for index, case in enumerate(cases):
        slot = (index * 7) % 18
        host, core = ("ai01", slot+1) if slot < 7 else ("ai02", slot-6)
        yield host, core, index, case


def run_core(job):
    host, run, core, cases, exp = job
    os.sched_setaffinity(0, {core})
    if os.sched_getaffinity(0) != {core}:
        raise RuntimeError(f"failed to pin CPU {core}")
    cfg = SimpleNamespace(solver=SOLVER, kissat=KISSAT, checker=CHECKER,
                          seconds=exp.seconds, horizon=True, check_timeout=900)
    with (run / f"core-{core}.jsonl").open("x") as out:
        for index, case in cases:
            expected = {"SAT": 10, "UNSAT": 20}[case["expected"]]
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "input.cnf"
                with lzma.open(ROOT / exp.pack / case["path"]) as src, path.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
                for seed in exp.seeds:
                    modes = list(exp.modes)
                    random.Random(f"{index}-{seed}").shuffle(modes)
                    for name in modes:
                        row = trial(cfg, path, seed, name)
                        if name == "stall":
                            # The opt-in solver flushes these at each decision, including
                            # decisions on runs subsequently killed by the time limit.
                            row["windows"] = [[int(t), int(a), int(ok)] for line in
                                              path.with_suffix(".out").read_text(errors="replace").splitlines()
                                              if line.startswith("c stall ")
                                              for t, a, ok in [line.split()[2:5]]]
                        if row["status"] not in (0, expected):
                            raise ValueError((index, row))
                        record = dict(host=host, core=core, family=Path(case["path"]).parent.name,
                                      index=index, expected=expected, **row)
                        print(json.dumps(record), file=out, flush=True)
                        print(host, core, index, seed, name, row["status"], row["par2"], flush=True)


def run_host(host, run, exp):
    jobs = defaultdict(list)
    for machine, core, index, case in schedule(exp):
        if host == machine:
            if digest(ROOT / exp.pack / case["path"]) != case["sha256"]:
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
    metadata = dict(host=host, model=model, siblings=topology, manifest=digest(exp.manifest),
                    seconds=exp.seconds, seeds=exp.seeds, modes=exp.modes,
                    binaries={p.name: digest(p) for p in (SOLVER, KISSAT, CHECKER)})
    (run / "machine.json").write_text(json.dumps(metadata, indent=2) + "\n")
    with ProcessPoolExecutor(len(jobs)) as pool:
        list(pool.map(run_core, [(host, run, core, cases, exp) for core, cases in jobs.items()]))


if __name__ == "__main__":
    run_host(sys.argv[1], Path(sys.argv[2]), EXPERIMENTS[sys.argv[3] if len(sys.argv) > 3 else "long"])
