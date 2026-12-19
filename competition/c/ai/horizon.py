"""Paired continuation trials at later checkpoints in a CDCL search."""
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

from collect import SOLVER
from corpus import dimacs, generate
from measure import instance, validate

FAMILIES = ("uniform", "planted", "four-color", "timetable", "triples", "partition")
COUNT = 480
FIRST, SPAN = 1024, 8192
ACTIONS = ("keep", "heap", "queue", "burst")


def problem(family, index):
    rng = random.Random(f"bsat-horizon-v1/{family}/{index}")
    if family in ("uniform", "planted"):
        n = rng.randint(175, 280) if family == "uniform" else rng.randint(290, 620)
        assignment = [rng.choice((-1, 1)) for _ in range(n)]
        clauses = []
        for _ in range(round(n*rng.uniform(4.12, 4.42))):
            c = [rng.choice((-1, 1))*v for v in rng.sample(range(1, n+1), 3)]
            if family == "planted" and all(v*assignment[abs(v)-1] < 0 for v in c):
                j = rng.randrange(3)
                c[j] *= -1
            clauses.append(c)
        return n, clauses
    if family == "four-color":
        from itertools import combinations
        vertices = rng.randint(76, 132)
        edges = rng.sample(list(combinations(range(vertices), 2)),
                           round(vertices*rng.uniform(4.14, 4.72)))
        clauses = []
        for i in range(vertices):
            row = [4*i+k for k in range(1, 5)]
            clauses.append(row)
            clauses.extend([-a, -b] for a, b in combinations(row, 2))
        for i, j in edges:
            clauses.extend([-(4*i+k), -(4*j+k)] for k in range(1, 5))
        rng.shuffle(clauses)
        return vertices*4, clauses
    if family in ("timetable", "triples", "partition"):
        return instance(family, 320000+index)
    if family == "nae":
        return generate("nae", 320000+index, large=True)
    raise ValueError(family)


def sample(key, heap=False):
    family, index, *extra = key
    if extra:
        expected, n, clauses = extra
    else:
        n, clauses = problem(family, index)
    rng = random.Random(f"prefix/{family}/{index}")
    step = rng.choice([0, 0, 0, 1, 1, 2, 3])
    prefix = "".join(rng.choice("000123") for _ in range(step))
    if heap:
        # Replay heap-only history. Intervene for one window, then measure
        # an extra window back on heap to include delayed consequences.
        prefix = "1"*step
    seed = rng.randint(1, 65535)
    target = FIRST+step*SPAN
    rows, reference, known = {}, None, 0
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"input.cnf"
        path.write_text(dimacs(n, clauses))
        for arm in rng.sample(range(4), 4):
            args = [SOLVER, "--stats", f"--seed={seed}", "-c", str(target+(2 if heap else 1)*SPAN), path]
            p = subprocess.run(args, env=dict(os.environ, BSAT_WINDOWS=prefix+str(arm)+("1" if heap else "")),
                               text=True, capture_output=True, timeout=120)
            validate(n, clauses, p)
            if p.returncode:
                if known and known != p.returncode:
                    raise ValueError((family, index, "contradictory answers"))
                if extra and p.returncode != (10 if expected == "SAT" else 20):
                    raise ValueError((family, index, "unexpected competition answer"))
                known = p.returncode
            line = next((s for s in p.stdout.splitlines() if s.startswith(f"c window {target} ")), None)
            if not line:
                if reference or not p.returncode:
                    raise ValueError((family, index, "checkpoint unavailable", p.stdout[-500:]))
                return None
            if reference and line != reference:
                raise ValueError((family, index, "divergent prefixes"))
            reference = line
            _, _, count, _, decisions, props, _, _, *features = line.split()
            stats = {k: int(v) for k, v in re.findall(r"^c (\w+) +: (\d+)", p.stdout, re.M)}
            cost = stats["Propagations"]-int(props) + 5*(stats["Decisions"]-int(decisions))
            cost += 20*(stats["Conflicts"]-int(count))
            rows[arm] = [p.returncode, cost, stats["Conflicts"]]
    return dict(family=family, index=index, seed=seed, prefix=prefix, target=target,
                digest=hashlib.sha256(reference.encode()).hexdigest(),
                x=list(map(float, features)), runs=[rows[a] for a in range(4)])


def collect(host, run, heap=False):
    from functools import partial
    offset = int(host == "ai02")
    keys = [(f, i) for i in range(offset, COUNT, 2) for f in FAMILIES]
    if heap:
        keys = [(f, i) for i in range(2000, 2480) for f in FAMILIES]
    with gzip.open(SOLVER.parents[1]/"supplement.jsonl.gz", "rt") as fp:
        keys.extend(r for j, r in enumerate(map(json.loads, fp)) if heap or j % 2 == offset)
    path = Path(f"scratch/{host}.jsonl")
    if heap:
        path = Path("scratch/heap.jsonl")
    count = stable = changed = 0
    with multiprocessing.Pool(10 if offset else 8) as pool, path.with_suffix(".tmp").open("w") as log:
        for j, row in enumerate(pool.imap(partial(sample, heap=heap), keys, chunksize=2), 1):
            if row:
                count += 1
                stable += int(row["x"][14])
                changed += int(len(set(bool(r[0]) for r in row["runs"])) > 1)
                print(json.dumps(row), file=log)
            if not j % 100:
                print("attempted", j, "reached", count, "stable", stable, "mixed", changed)
    if not count:
        raise ValueError("no training states")
    path.with_suffix(".tmp").replace(path)
    with gzip.open(run/"states.jsonl.gz", "wb") as out:
        out.write(path.read_bytes())
    print("complete", len(keys), count, stable, changed)


if __name__ == "__main__":
    collect(sys.argv[1], Path(sys.argv[2]), sys.argv[3:] == ["heap"])
