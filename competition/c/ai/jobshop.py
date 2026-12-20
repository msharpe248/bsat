"""Seeded job-shop instances with order-encoded start times."""
from hashlib import sha256
from itertools import combinations
import json
import lzma
from pathlib import Path
from random import Random
import sys

from corpus import dimacs


def project(index, pack="jobshop"):
    sizes, deadlines, seed = {
        "jobshop": ((14, 16, 18), (115, 120, 125), 51000),
        "startup": ((15, 17, 19), (115, 130, 155), 53000),
        "budgets": ((13, 15, 17), (115, 125, 145), 52000),
    }[pack]
    size = sizes[index // 3]
    percent = deadlines[index % 3]
    rng = Random(seed + index)
    machines = range(size - 1)
    jobs = [[(m, rng.randint(1, 10)) for m in rng.sample(machines, len(machines))]
            for _ in range(size)]
    loads = [sum(d for job in jobs for m, d in job if m == k) for k in machines]
    bound = max(max(loads), max(sum(d for _, d in job) for job in jobs))
    return jobs, (bound * percent + 99) // 100


def encode(jobs, horizon):
    steps = [op for job in jobs for op in job]
    if horizon < 0 or any(d > horizon for _, d in steps):
        return 0, [[]]
    clauses = []

    def by(i, t):
        return i * (horizon + 1) + t + 1

    def before(i, j, gate=()):
        # Starting j by t requires i to start no later than t - duration(i).
        for t in range(horizon - steps[j][1] + 1):
            latest = t - steps[i][1]
            clause = [*gate, -by(j, t)]
            if latest >= 0:
                clause.append(by(i, latest))
            clauses.append(clause)

    for i, (_, duration) in enumerate(steps):
        clauses.append([by(i, horizon - duration)])
        for t in range(horizon):
            clauses.append([-by(i, t), by(i, t + 1)])
    offset = 0
    for job in jobs:
        for j in range(1, len(job)):
            before(offset + j - 1, offset + j)
        offset += len(job)
    variables = len(steps) * (horizon + 1)
    for i, j in combinations(range(len(steps)), 2):
        if steps[i][0] == steps[j][0]:
            variables += 1
            before(i, j, (-variables,))
            before(j, i, (variables,))
    return variables, clauses


def verify_schedule(jobs, horizon, assignment):
    """Check actual intervals without consulting order constraints or machine gates."""
    intervals = {}
    base = 1
    for job in jobs:
        finish = 0
        for machine, duration in job:
            start = next((t for t in range(horizon + 1) if assignment.get(base + t)), None)
            if start is None or start < finish or start + duration > horizon:
                raise ValueError("invalid job timing")
            finish = start + duration
            intervals.setdefault(machine, []).append((start, finish))
            base += horizon + 1
    for times in intervals.values():
        times.sort()
        if any(a[1] > b[0] for a, b in zip(times, times[1:])):
            raise ValueError("machine overlap")


def build(directory, pack="jobshop"):
    directory.mkdir(parents=True, exist_ok=True)
    cases = []
    for i in range(9):
        jobs, horizon = project(i, pack)
        data = dimacs(*encode(jobs, horizon)).encode()
        archive = lzma.compress(data, preset=1)
        name = f"{pack}-{i}.cnf.xz"
        (directory / name).write_bytes(archive)
        cases.append(dict(family="jobshop", gbd=f"{pack}-{i}", name=name,
                          sha256=sha256(archive).hexdigest(), cnf_sha256=sha256(data).hexdigest(),
                          jobs=len(jobs), horizon=horizon))
    manifest = (json.dumps(cases, sort_keys=True) + "\n").encode()
    (directory / "manifest.json").write_bytes(manifest)
    print(sha256(manifest).hexdigest())


if __name__ == "__main__":
    pack = sys.argv[2] if len(sys.argv) > 2 else "jobshop"
    if pack not in ("jobshop", "budgets", "startup"):
        raise SystemExit("expected jobshop, budgets or startup")
    build(Path(sys.argv[1]) / pack, pack)
