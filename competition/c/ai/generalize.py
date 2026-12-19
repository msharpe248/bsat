"""Independent families for checking how well the learned guidance transfers."""
import argparse
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from functools import partial
from itertools import combinations
import json
from pathlib import Path
import random
import subprocess
import tempfile

from collect import ARMS
from online import ACTIONS
from corpus import dimacs
from evaluate import routes, trial, summarize

FAMILIES = ("routes", "independent", "signed-one", "schur", "hypergraph")


def formula(family, index):
    rng = random.Random(f"transfer-v1/{family}/{index}")
    clauses = []

    def exactly_one(row):
        clauses.append(row)
        clauses.extend([-a, -b] for a, b in combinations(row, 2))

    if family == "routes":
        # Agents on a ring with extra links. One move or wait per step.
        # Vertex collisions are forbidden. Pairwise swaps are allowed.
        sites = rng.randrange(12, 22)
        agents = sites - rng.randrange(1, 5)
        steps = rng.randrange(3, 7)
        neighbors = [{i, (i-1) % sites, (i+1) % sites} for i in range(sites)]
        for _ in range(sites//2):
            a, b = rng.sample(range(sites), 2)
            neighbors[a].add(b)
            neighbors[b].add(a)
        start = rng.sample(range(sites), agents)
        goal = rng.sample(range(sites), agents)
        n = agents * sites * (steps+1)

        def at(t, a, i):
            return 1 + (t*agents+a)*sites + i

        for a in range(agents):
            clauses.extend([[at(0, a, start[a])], [at(steps, a, goal[a])]])
        for t in range(steps+1):
            for a in range(agents):
                exactly_one([at(t, a, i) for i in range(sites)])
                if t < steps:
                    for i in range(sites):
                        clauses.append([-at(t, a, i)] + [at(t+1, a, j) for j in sorted(neighbors[i])])
            for i in range(sites):
                clauses.extend([-at(t, a, i), -at(t, b, i)] for a, b in combinations(range(agents), 2))
    elif family == "independent":
        # Choose k distinct non-adjacent vertices in increasing order.
        vertices = rng.randrange(48, 83)
        k = rng.randrange(9, 15)
        n = k * vertices
        edges = {pair for pair in combinations(range(vertices), 2) if rng.random() < .28}
        for i in range(k):
            exactly_one([1 + i*vertices + v for v in range(vertices)])
            for j in range(i):
                for a in range(vertices):
                    for b in range(vertices):
                        if (i == j+1 and a >= b) or (a, b) in edges:
                            clauses.append([-(1+j*vertices+a), -(1+i*vertices+b)])
    elif family == "signed-one":
        n = rng.randrange(180, 401)
        for _ in range(int(n*rng.uniform(.55, .68))):
            exactly_one([rng.choice([-1, 1])*v for v in rng.sample(range(1, n+1), 3)])
    elif family == "schur":
        # Partition a subset of integers into four sum-free sets.
        size = rng.randrange(43, 51)
        numbers = sorted(rng.sample(range(1, size+1), size-rng.randrange(4)))
        n = 4 * len(numbers)
        base = {x: 1 + 4*i for i, x in enumerate(numbers)}
        for x in numbers:
            exactly_one([base[x]+c for c in range(4)])
            for y in numbers:
                if x > y or x+y not in base:
                    continue
                for c in range(4):
                    clauses.append([-(base[z]+c) for z in sorted({x, y, x+y})])
    elif family == "hypergraph":
        n = rng.randrange(120, 201)
        for _ in range(int(n*rng.uniform(1.8, 2.3))):
            edge = rng.sample(range(1, n+1), 3)
            clauses.extend([edge, [-v for v in edge]])
    else:
        raise ValueError(family)
    rng.shuffle(clauses)
    return n, clauses


def one(cfg, modes, factory, key):
    family, i = key
    rng = random.Random(f"transfer/{family}/{i}")
    n, clauses = factory(family, i)
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "input.cnf"
        path.write_text(dimacs(n, clauses))
        routing = routes(cfg.solver, modes, path)
        for seed in cfg.seeds:
            for name in rng.sample(list(modes), len(modes)):
                trace = name in ("online", "guarded") or (cfg.starts and "online" in modes[name])
                info = {} if trace else None
                if "--assignment-cover" in modes[name]:
                    info = {"cover": True}
                elif "--assignment-walk" in modes[name]:
                    info = {"walk": True}
                status, score = trial(cfg, name, modes[name], seed, path, n, clauses, info)
                if info:
                    routing[name] = info["selected"]
                results.append(dict(family=family, index=i, seed=seed, mode=name,
                                    selected=routing.get(name), status=status, par2=score))
    if len({r["status"] for r in results} - {0}) > 1:
        raise ValueError(key)
    return results


def run(cfg):
    modes = {p: ["--profile", p] for p in ("competition", "random", "coloring", "auto", "timed")}
    if cfg.replicate:
        modes.update({p: ["--profile", p] for p in ARMS})
        modes["skip-probes"] = ["--no-probing"]
    modes.update(rank=["--ai-rank"], reuse=["--ai-reuse"])

    if cfg.cover:
        modes = {p: ["--profile", p] for p in ("competition", "timed")}
        modes["timed-walk"] = [*modes["timed"], "--assignment-walk", "--stats"]
        modes["timed-cover"] = [*modes["timed"], "--assignment-cover", "--stats"]
        modes["combined"] = [*modes["timed-cover"], "--assignment-walk"]
        modes["kissat"] = []
    elif cfg.assignment:
        modes = {p: ["--profile", p] for p in ("competition", "coloring", "timed")}
        modes["walk"] = ["--assignment-walk", "--stats"]
        modes["timed-walk"] = ["--profile", "timed", "--assignment-walk", "--stats"]
        modes["kissat"] = []
    elif cfg.scaled:
        modes = {p: ["--profile", p] for p in (*ARMS, "timed", "scaled")}
        modes["kissat"] = []
    elif cfg.kissat:
        modes = {p: ["--profile", p] for p in ("competition", "scheduling", "structured", "timed")}
        modes["kissat"] = []
    elif cfg.online or cfg.starts or cfg.guard:
        modes = {p: ["--profile", p] for p in ("competition", "coloring", "timed")}
        modes["online"] = ["--profile", "online", "--stats"]
        if cfg.guard:
            del modes["coloring"]
            for action in ("guarded", "keep"):
                modes[action] = [*modes["online"], "--continuation", action]
        elif cfg.starts:
            del modes["coloring"]
            modes["sym"] = [*modes["online"], "--sym"]
            modes["probe"] = [*modes["online"], "--probing"]
            modes["both"] = [*modes["sym"], "--probing"]
            modes["default-start"] = [*modes["both"], "--no-stable-conflicts"]
        else:
            for action in ACTIONS:
                modes[action] = [*modes["online"], "--continuation", action]

    families = ("independent",) if cfg.starts else FAMILIES
    factory, executor = formula, ThreadPoolExecutor
    if cfg.scaled or cfg.assignment or cfg.cover:
        from scale import FAMILIES as families, generate as factory
        if cfg.timetable:
            families = ("timetable",)
        executor = ProcessPoolExecutor
    keys = [(f, i) for i in range(cfg.start, cfg.start+cfg.count) for f in families]
    results = []
    worker = partial(one, cfg, modes, factory)
    with executor(cfg.jobs) as pool, cfg.out.open("w") as log:
        for i, group in enumerate(pool.map(worker, keys), 1):
            results.extend(group)
            for row in group:
                print(json.dumps(row), file=log)
            log.flush()
            if i % 10 == 0:
                print("checked", i, "instances", flush=True)
    summarize(modes, results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--solver", default="bin/bsat")
    parser.add_argument("--checker", required=True)
    parser.add_argument("--out", type=Path, required=True)
    suite = parser.add_mutually_exclusive_group()
    suite.add_argument("--kissat", help="compare timed with fixed controls and this Kissat binary")
    suite.add_argument("--replicate", action="store_true")
    suite.add_argument("--online", action="store_true")
    suite.add_argument("--guard", action="store_true")
    suite.add_argument("--starts", action="store_true")
    large = parser.add_mutually_exclusive_group()
    large.add_argument("--cover", action="store_true", help="compare inferred covers with assignment walks")
    large.add_argument("--assignment", action="store_true", help="compare assignment walks on larger models")
    large.add_argument("--scaled", action="store_true", help="larger models with all five fixed profiles")
    parser.add_argument("--timetable", action="store_true", help="use unplanted timetables with --cover")
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--count", type=int, default=16)
    parser.add_argument("--jobs", type=int, default=6)
    parser.add_argument("--seconds", type=float, default=1)
    parser.add_argument("--seeds", type=int, nargs="+")
    cfg = parser.parse_args()
    if (cfg.scaled or cfg.assignment or cfg.cover) and (not cfg.kissat or cfg.start < 80):
        parser.error("large models require --kissat and a held-out --start of at least 80")
    if cfg.timetable and not cfg.cover:
        parser.error("--timetable requires --cover")
    if cfg.seeds is None:
        cfg.seeds = (3, 4) if cfg.replicate else (1, 2)
    if len(set(cfg.seeds)) != len(cfg.seeds):
        parser.error("seeds must be distinct")
    if cfg.jobs < 1 or cfg.count < 1 or cfg.seconds <= 0:
        parser.error("jobs, count and seconds must be positive")
    run(cfg)
