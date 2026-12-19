"""Longer, matched comparisons against the existing delayed heap profile."""
import gzip
import hashlib
import json
import multiprocessing
import os
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile

from horizon import FIRST, SPAN, SOLVER, dimacs, problem, validate

FAMILIES = ("four-color", "timetable", "triples", "uniform")
STEPS = (1, 2, 3, 4, 5, 6, 7)
START, END = 20000, 22000


def jobs(host):
    # Keep both hosts represented in both splits.
    return [(f, i) for i in range(START, END) for f in FAMILIES
            if (i % 8 < 3) == (host == "ai01")]


def plan(family, index):
    rng = random.Random(f"stall-v1/{family}/{index}")
    return rng.choice((1, 1, 2, *STEPS)), rng.randrange(1, 65536)


def sample(key):
    family, index = key
    step, seed = plan(*key)
    target = FIRST + step*SPAN
    limit = target + 2*SPAN
    n, clauses = problem(*key)
    rows, known = [None]*4, 0
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"input.cnf"
        path.write_text(dimacs(n, clauses))
        record = dict(family=family, index=index, seed=seed, target=target,
                      formula=hashlib.sha256(path.read_bytes()).hexdigest())
        for arm in (1, 0, 2, 3):
            # Run the heap control first. Only replay if the prefix exists.
            actions = "1"*step + str(arm) + "11"
            p = subprocess.run([SOLVER, "--stats", f"--seed={seed}", "-c", str(limit), path],
                               env=dict(os.environ, BSAT_WINDOWS=actions),
                               text=True, capture_output=True, timeout=180)
            validate(n, clauses, p)
            if known and p.returncode and known != p.returncode:
                raise ValueError((key, "disagreement"))
            known = p.returncode or known
            windows = [s for s in p.stdout.splitlines() if s.startswith("c window ")]
            stats = {k: int(v) for k, v in re.findall(r"^c (\w+) +: (\d+)", p.stdout, re.M)}
            conflicts = stats["Conflicts"]
            if conflicts > limit or (not p.returncode and conflicts != limit):
                raise ValueError((key, "wrong cutoff", conflicts))
            if arm == 1:
                record.update(status=p.returncode, conflicts=conflicts,
                              history=[list(map(float, w.split()[8:])) for w in windows])
                if len(windows) <= step:
                    if not p.returncode or conflicts > target:
                        raise ValueError((key, "missing checkpoint"))
                    return record
                prefix = windows[:step+1]
                record["digest"] = hashlib.sha256("\n".join(prefix).encode()).hexdigest()
            if windows[:step+1] != prefix or int(windows[step].split()[2]) != target:
                raise ValueError((key, "prefix mismatch"))
            decisions, props = map(int, windows[step].split()[4:6])
            cost = stats["Propagations"]-props + 5*(stats["Decisions"]-decisions)
            rows[arm] = [p.returncode, cost+20*(conflicts-target), conflicts]
    return dict(record, runs=rows)


def collect(host, run):
    tasks = jobs(host)
    matched = mixed = 0
    path = Path(f"scratch/stall-{host}.jsonl.gz")
    tmp = path.with_suffix(".tmp")
    with multiprocessing.Pool(8 if host == "ai01" else 12) as pool, gzip.open(tmp, "wt") as fp:
        for i, row in enumerate(pool.imap(sample, tasks), 1):
            if "runs" in row:
                matched += 1
                mixed += len({bool(r[0]) for r in row["runs"]}) > 1
            print(json.dumps(row), file=fp)
            if i % 100 == 0:
                print(i, "of", len(tasks), "matched", matched, "mixed", mixed)
    tmp.replace(path)
    (run/path.name).write_bytes(path.read_bytes())


if __name__ == "__main__":
    collect(sys.argv[1], Path(sys.argv[2]))
