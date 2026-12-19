"""Generate and label mixed problems in place, one pinned worker per core."""
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
import json
import os
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile
from types import SimpleNamespace

from competition import ROOT
from diverse import (CONFIRM_LIMIT, CONFIRM_MODES, CONFIRM_SEEDS, LIMIT, MODES, SEEDS,
                     confirmation, expansion, instance, placement, roster)
from general_eval import trial
from long_eval import KISSAT, digest


def collect(cfg, path, family, i, modes, seeds):
    data, row = instance(family, i)
    path.write_bytes(data)
    output = subprocess.check_output([cfg.solver, "--features", path], text=True, timeout=15)
    features, = [line.split()[2:] for line in output.splitlines() if line.startswith("c features ")]
    row.update(features=list(map(float, features)), runs=[])
    for seed in seeds:
        order = list(modes)
        random.Random(f"order/{family}/{i}/{seed}").shuffle(order)
        for mode in order:
            r = trial(cfg, path, seed, mode)
            sample = {k: r[k] for k in ("seed", "mode", "status", "par2", "cpu", "rss_kib")}
            if mode.startswith("decision-"):
                sample["points"] = []
                for line in path.with_suffix(".out").read_text().splitlines():
                    if line.startswith("c decision-point "):
                        values = line.split()[2:]
                        sample["points"].append(list(map(int, values[:5])) + list(map(float, values[5:])))
            if mode.startswith("diverse"):
                match = re.search(r"^c diverse-choice (\S+)", path.with_suffix(".out").read_text(), re.M)
                if match:
                    sample["action"] = match[1]
            if r["status"] and mode != "kissat":
                stats = dict(re.findall(r"^c (Conflicts|Decisions|Propagations) +: (\d+)",
                                        path.with_suffix(".out").read_text(), re.M))
                sample["work"] = [int(stats[k]) for k in ("Conflicts", "Decisions", "Propagations")]
            row["runs"].append(sample)
    return row


def worker(job):
    folder, core, cases, modes, seeds, seconds = job
    os.sched_setaffinity(0, {core})
    cfg = SimpleNamespace(solver=ROOT/"bin/bsat", checker=ROOT/"checker", kissat=KISSAT, seconds=seconds)
    with (folder/f"core-{core}.jsonl").open("x") as out, tempfile.TemporaryDirectory() as tmp:
        for j, (family, i) in enumerate(cases):
            try:
                row = collect(cfg, Path(tmp)/"input.cnf", family, i, modes, seeds)
            except Exception as err:
                print("failed", family, i, repr(err), flush=True)
                raise
            print(json.dumps(row, separators=(",", ":")), file=out, flush=True)
            if (j+1) % 100 == 0:
                print("core", core, j+1, "of", len(cases), flush=True)
    return len(cases)


def run(host, folder, cases, modes=MODES, seeds=SEEDS, seconds=LIMIT):
    jobs = defaultdict(list)
    for family, i in cases:
        machine, core = placement(family, i)
        if machine == host:
            jobs[core].append((family, i))
    info = dict(host=host, solver=digest(ROOT/"bin/bsat"), checker=digest(ROOT/"checker"),
                source=digest(folder/"source.tar.gz"), modes=modes, seeds=seeds, seconds=seconds)
    if "kissat" in modes:
        info["kissat"] = digest(KISSAT)
    (folder/"machine.json").write_text(json.dumps(info)+"\n")
    print(host, sum(map(len, jobs.values())), "formulas", flush=True)
    with ProcessPoolExecutor(len(jobs)) as pool:
        count = sum(pool.map(worker, [(folder, c, items, modes, seeds, seconds)
                                      for c, items in jobs.items()]))
    print("completed", host, count, flush=True)


if __name__ == "__main__":
    cases = {"diverse-collect": roster, "diverse-expand": expansion}
    if sys.argv[3].startswith("decision-"):
        from decision_data import FIT, REPEAT, TEST, plan
        stage, modes, seeds, limit = {k[0]: k for k in (FIT, TEST, REPEAT)}[sys.argv[3]]
        run(sys.argv[1], Path(sys.argv[2]), [(f, i) for f, i, _ in plan(stage)], modes, seeds, limit)
    elif sys.argv[3] == "diverse-confirm":
        run(sys.argv[1], Path(sys.argv[2]), confirmation(), CONFIRM_MODES, CONFIRM_SEEDS, CONFIRM_LIMIT)
    else:
        run(sys.argv[1], Path(sys.argv[2]), cases[sys.argv[3]]())
