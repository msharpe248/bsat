"""Measure independent changes to dense clause factoring at equal budgets."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path

from entry_work import shuffle_packing
from restart_work import METRICS, SPLIT, measure, order, validate_result

HARD = (("refine", 29), ("transfer97", 78))
CONTROLS = (("refine", 27), ("refine", 28), ("confirm", 18), ("confirm", 19),
            ("transfer97", 40), ("confirm", 22), ("confirm", 23))
SEEDS = (1, 2126)
LIMIT = 24
CAP = 350000
CHOICES = {"base": [], "degree": ["--factor-degree"], "refine": ["--factor-refine"],
           "both": ["--factor-degree", "--factor-refine"]}
COUNTERS = tuple("Factoring " + k for k in ("work", "variables", "added", "deleted"))


def jobs(fixed):
    cases = HARD if fixed else HARD + CONTROLS
    for group, index in cases:
        for seed in SEEDS:
            for ceiling in ((1024, 4096) if fixed else (1024,)):
                yield group, index, seed, ceiling


def collect(path, fixed, root, solver, checker, shuffled=False):
    def counters(row, text, stats):
        for k in COUNTERS:
            row[k] = int(stats[k])

    def worker(job):
        group, index, seed, ceiling = job
        args = ["--profile", "competition-auto", f"--factor-max-variables={ceiling}"]
        # The solver disables automatic factoring under a conflict cap.
        if fixed:
            args.append("--factor")
        modes = {k: args + flags for k, flags in CHOICES.items()}
        permutation = seed + 10000 if shuffled else 0

        def prepare(data):
            return shuffle_packing(data, permutation)

        batch = []
        for row in measure(index, None, seed, root, solver, checker, group=group,
                           flags=modes, limit=LIMIT, wall_limit=not fixed, cap=CAP,
                           annotate=counters, proof_stats=True, transform=prepare if shuffled else None):
            print(*job, row["mode"], row["status"], row["seconds"], flush=True)
            if shuffled:
                row["permutation"] = permutation
            batch.append(dict(row, group=group, ceiling=ceiling, fixed=fixed))
        return batch

    with gzip.open(path, "xt") as out, ThreadPoolExecutor(4) as pool:
        for batch in pool.map(worker, jobs(fixed)):
            for row in batch:
                out.write(json.dumps(row)+"\n")


def read(path, fixed=False, shuffled=False):
    expected = {(*job, mode): pos for job in jobs(fixed)
                for pos, mode in enumerate(order(job[1], job[2], False, CHOICES))}
    answers, builds, rows = {}, set(), []
    with gzip.open(path, "rt") as fp:
        for r in map(json.loads, fp):
            case = r["group"], r["index"]
            key = (*case, r["seed"], r["ceiling"], r["mode"])
            if (r["fixed"] is not fixed or r["core"] != 0
                    or r.get("permutation", 0) != (r["seed"] + 10000 if shuffled else 0)
                    or expected.pop(key, None) != r["position"]):
                raise ValueError(("unexpected job", key))
            builds.add(r["solver"])
            validate_result(r, not fixed, LIMIT, False, (*METRICS, *SPLIT, *COUNTERS), True, CAP)
            code = r["status"]
            if code and answers.setdefault(case, code) != code:
                raise ValueError(("conflicting answers", case))
            if code == 20:
                if r["proof_bytes"] <= 0 or not 0 < r["check_seconds"] <= 1200:
                    raise ValueError(("invalid proof statistics", key))
            elif "proof_bytes" in r or "check_seconds" in r:
                raise ValueError(("unexpected proof statistics", key))
            if code or fixed:
                work, variables, added, deleted = (r[k] for k in COUNTERS)
                if (work > 100000000 or variables > r["ceiling"]
                        or max(added, deleted) > work or (not variables and (added or deleted))):
                    raise ValueError(("invalid factoring statistics", key))
            rows.append(r)
    if expected or len(builds) != 1:
        raise ValueError("missing jobs or inconsistent builds")
    return rows


def report(rows, fixed):
    if fixed:
        print("pack index seed cap mode status variables work net-removed conflicts propagations")
        for r in rows:
            print(r["group"], r["index"], r["seed"], r["ceiling"], r["mode"], r["status"],
                  r["Factoring variables"], r["Factoring work"], r["Factoring deleted"]-r["Factoring added"],
                  r["Conflicts"], r["Propagations"])
        return
    print("mode solves total mean-PAR2 gains losses (relative to base)")
    for mode in CHOICES:
        batch = [r for r in rows if r["mode"] == mode]
        solved = {(r["group"], r["index"], r["seed"]) for r in batch if r["status"]}
        if mode == "base":
            base = solved
        score = sum(r["seconds"] if r["status"] else 2*LIMIT for r in batch)/len(batch)
        print(mode, len(solved), len(batch), round(score, 3), sorted(solved-base), sorted(base-solved))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--fixed", action="store_true", help="use a conflict cap on the two hard inputs")
    parser.add_argument("--shuffled", action="store_true", help="rename variables and permute literals and clauses")
    parser.add_argument("--collect", type=Path, nargs=3, metavar=("ROOT", "BSAT", "CHECKER"))
    args = parser.parse_args()
    if args.collect:
        collect(args.archive, args.fixed, *args.collect, shuffled=args.shuffled)
    report(read(args.archive, args.fixed, args.shuffled), args.fixed)
