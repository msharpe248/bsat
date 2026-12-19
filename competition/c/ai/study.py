"""Matched proof-producing competition study on the managed Linux hosts."""
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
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
from general_eval import trial
from long_eval import KISSAT, digest

BASE = "9b46a72c218929ec60bbb87a8386c1bbffe0b8dda28f2d4a6477339fdc139b97"
BROAD = tuple("""default structured coloring scheduling random neural adaptive auto timed
online scaled assignment race hybrid general general-hybrid horizon horizon-heap
heap-policy stall kissat""".split())
LONG = ("default", "horizon-heap", "kissat")


CONTROLS = {
    "jump90": ["default", "--chrono-levels=90"],
    "jump110": ["default", "--chrono-levels=110"],
    "jump-off": ["default", "--chrono-levels=4294967295"],
    "no-probe": ["default", "--no-probing"],
    "heap-no-probe": ["horizon-heap", "--no-probing"],
}
NATIVE = ("default", "compact", "dynamic", "horizon-heap", *CONTROLS)


def design(stage):
    if stage == "baseline":
        return "baseline", BASE, [(3, (211, 223), BROAD), (90, (227,), LONG)]
    if stage == "native":
        return "baseline", BASE, [(5, (229, 233), NATIVE)]
    raise ValueError(stage)


def schedule(stage, root=ROOT):
    pack, pin, rounds = design(stage)
    path = root/pack/"manifest.json"
    if not path.exists() and root == ROOT:
        path = ROOT/f"ai/results/study-{pack}.json"
    if digest(path) != pin:
        raise ValueError("pack mismatch")
    for seconds, seeds, modes in rounds:
        for i, case in enumerate(json.loads(path.read_text())):
            slot = i*7 % 18
            host, core = ("ai01", slot+1) if slot < 7 else ("ai02", slot-6)
            if stage == "native":
                host, core = "local", i % 8
            for seed in seeds:
                order = list(modes)
                random.Random(f"{i}/{seed}").shuffle(order)
                for mode in order:
                    yield dict(host=host, core=core, index=i, family=case["family"], gbd=case["gbd"],
                               seconds=seconds, seed=seed, mode=mode), case["sha256"]


def worker(job):
    run, root, pack, core, tasks = job
    if tasks[0][0]["host"] != "local":
        os.sched_setaffinity(0, {core})
    cfg = SimpleNamespace(solver=root/"bin/bsat", kissat=KISSAT, checker=root/"checker",
                          profiles=CONTROLS, check_timeout=900)
    errors = 0
    known = {}
    with (run/f"core-{core}.jsonl").open("x") as out, tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"input.cnf"
        last = None
        for key, pin in tasks:
            gbd = key["gbd"]
            if last != gbd:
                src = root/pack/(gbd+".cnf.xz")
                if digest(src) != pin:
                    raise ValueError(src)
                with lzma.open(src) as f, path.open("wb") as dest:
                    shutil.copyfileobj(f, dest)
                last = gbd
            cfg.seconds = key["seconds"]
            try:
                row = trial(cfg, path, key["seed"], key["mode"])
            except Exception as err:
                print("failed", key, repr(err), flush=True)
                errors += 1
                continue
            if key["mode"] == "dynamic":
                for line in path.with_suffix(".out").read_text().splitlines():
                    if line.startswith("c Dynamic windows"):
                        row["picks"] = list(map(int, line.split()[-4:]))
            status = row["status"]
            if status and known.setdefault(gbd, status) != status:
                raise ValueError(("disagreement", key))
            print(json.dumps(dict(key, **row)), file=out, flush=True)
    return errors


def run(host, folder, stage, root=ROOT):
    if digest(root/"drat-trim.c") != "d834b649f437e091597f5347f259b9f681087f89ca0844d0cee250a1a1a0c2ee":
        raise ValueError("checker source mismatch")
    if not (root/design(stage)[0]/"manifest.json").exists():
        raise ValueError("missing input pack")
    jobs = defaultdict(list)
    for key, pin in schedule(stage, root):
        if key["host"] == host:
            jobs[key["core"]].append((key, pin))
    if not jobs:
        raise ValueError(host)
    (folder/"machine.json").write_text(json.dumps(dict(host=host, platform=os.uname().machine,
        solver=digest(root/"bin/bsat"), checker=digest(root/"checker"),
        kissat=digest(KISSAT) if host != "local" else None))+"\n")
    print(stage, host, sum(map(len, jobs.values())), "trials", flush=True)
    pack = design(stage)[0]
    with ProcessPoolExecutor(len(jobs)) as pool:
        errors = sum(pool.map(worker, [(folder, root, pack, c, tasks) for c, tasks in jobs.items()]))
    if errors:
        raise ValueError(f"{errors} unverified trials")
    print("completed", stage, host)


if __name__ == "__main__":
    run(sys.argv[1], Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]) if len(sys.argv) > 4 else ROOT)
