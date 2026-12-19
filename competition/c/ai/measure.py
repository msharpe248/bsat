"""End-to-end CPU measurements and forward clause-use observations."""
from concurrent.futures import ProcessPoolExecutor
import itertools
import json
from pathlib import Path
import random
import resource
import subprocess
import tempfile
import time

from collect import ARMS, SOLVER
from corpus import TRAIN, generate, check_model, dimacs

FAMILIES = (*TRAIN, "triples", "partition")
LIMIT = .35


def instance(family, index):
    if family in TRAIN:
        return generate(family, index, large=True)
    rng = random.Random(f"experiment-2/{family}/{index}")
    clauses = []
    if family == "triples":
        # Exact cover with random three-element sets.
        items = 3 * rng.randrange(20, 50)
        n = int(items * rng.uniform(1.6, 3.1))
        rows = [[] for _ in range(items)]
        for v in range(1, n+1):
            for item in rng.sample(range(items), 3):
                rows[item].append(v)
        for row in rows:
            clauses.append(row)
            clauses.extend([-a, -b] for a, b in itertools.combinations(row, 2))
    elif family == "partition":
        # Partition a graph into independent groups of equal size. Every
        # vertex has one position and adjacent vertices cannot share a group.
        groups = rng.randrange(3, 6)
        size = rng.randrange(3, 7)
        vertices = size * groups
        n = vertices**2
        for i in range(vertices):
            for row in ([1+i*vertices+j for j in range(vertices)],
                        [1+j*vertices+i for j in range(vertices)]):
                clauses.append(row)
                clauses.extend([-a, -b] for a, b in itertools.combinations(row, 2))
        for u, v in itertools.combinations(range(vertices), 2):
            if rng.random() > .26:
                continue
            for start in range(1, vertices+1, size):
                slots = range(start, start+size)
                clauses.extend([-(u*vertices+a), -(v*vertices+b)]
                               for a, b in itertools.product(slots, repeat=2))
    else:
        raise ValueError(family)
    rng.shuffle(clauses)
    return n, clauses


def observe(path, n, clauses, index):
    # The instrumented solver retains a random sample for one interval.
    binary = SOLVER.with_name("bsat_diagnostic")
    args = [binary, "--accounting", "--training-trace", "--reduce-interval", "250",
            "--reduce-increment", "50", "-c", "10000", "--seed", str(index+1), path]
    result = subprocess.run(args, capture_output=True, text=True, timeout=60)
    validate(n, clauses, result)
    return [list(map(float, line.split()[2:])) for line in result.stdout.splitlines()
            if line.startswith("c future ")]


def validate(n, clauses, result):
    if result.returncode not in (0, 10, 20) or (result.returncode == 0 and "s UNKNOWN" not in result.stdout):
        raise RuntimeError(result.stderr or result.stdout[-500:])
    if result.returncode == 10:
        check_model(n, clauses, result.stdout)


def timed(path, n, clauses, family, index, limit=LIMIT):
    # Each process pool worker has just one child at a time. Account for
    # process startup, loading, all preprocessing, search and proof logging.
    rng = random.Random(f"timed/{family}/{index}")
    runs = {}
    for seed in (1, 2):
        for arm in rng.sample(ARMS, len(ARMS)):
            args = [SOLVER, "--profile", arm, "--seed", str(seed), "--binary-proof",
                    "--proof", path.with_suffix(".drat"), "-t", str(limit), path]
            before = resource.getrusage(resource.RUSAGE_CHILDREN)
            start = time.monotonic()
            result = subprocess.run(args, capture_output=True, text=True, timeout=15)
            elapsed = time.monotonic() - start
            after = resource.getrusage(resource.RUSAGE_CHILDREN)
            cpu = (after.ru_utime-before.ru_utime) + (after.ru_stime-before.ru_stime)
            validate(n, clauses, result)
            runs.setdefault(arm, []).append([result.returncode, cpu, elapsed])
    if len({r[0] for group in runs.values() for r in group} - {0}) > 1:
        raise ValueError("profile disagreement")
    line = subprocess.check_output([SOLVER, "-q", "--features", path], text=True)
    if not line.startswith("c features "):
        raise ValueError(line)
    features = list(map(float, line.split()[2:]))
    return dict(features=features, runs=runs, limit=limit)


def example(key):
    family, index, task = key
    n, clauses = instance(family, index)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "input.cnf"
        path.write_text(dimacs(n, clauses))
        if task == "reuse":
            row = dict(samples=observe(path, n, clauses, index))
        else:
            row = timed(path, n, clauses, family, index)
        return dict(family=family, index=index, **row)


def measure(task):
    keys = [(f, i, task) for i in range(100) for f in FAMILIES]
    path = Path("scratch") / (task + ".jsonl")
    temp = path.with_suffix(".tmp")
    with ProcessPoolExecutor(8) as pool, temp.open("w") as fp:
        for i, row in enumerate(pool.map(example, keys), 1):
            print(json.dumps(row), file=fp)
            if i % 50 == 0:
                print("measured", i, task)
    temp.replace(path)
