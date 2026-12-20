"""Isolate jump and factoring settings on common solves and the original losses."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path

from entry_work import FLAGS, shuffle_packing
from restart_work import METRICS, SPLIT, measure, order, validate_result

MIXED = (("transfer97", 75), ("confirm", 4), ("confirm", 5), ("confirm", 6))
DENSE = (("transfer97", 78), ("confirm", 18), ("confirm", 19))
SEEDS = (2111, 2112)
# All ATCO inputs where a three-fifths sign threshold would change the action.
SIGNS = (("confirm", 5), ("confirm", 6), ("refine", 14), ("refine", 15), ("refine", 18))
ATCO = (*MIXED, ("refine", 14), ("refine", 15), ("refine", 18), ("refine", 23))
PHASES = {"phase": 1, "phase-shuffled": 1, "repeat": 2122, "repeat-shuffled": 2122}
SHUFFLED = ("reordered", "signs-shuffled", "phase-shuffled", "repeat-shuffled")
PANELS = {**{p: (ATCO, (seed,), 8) for p, seed in PHASES.items()},
          "controls": ((*DENSE, *MIXED), SEEDS, 6), "reordered": (MIXED, SEEDS, 4),
          "signs": (SIGNS, (2115, 2116), 5), "signs-shuffled": (SIGNS, (2115, 2116), 5)}
LIMIT = 24
FACTOR = ("Factoring variables", "Factoring work", "Factoring added", "Factoring deleted")


def options(case, panel):
    if panel in PHASES:
        auto = FLAGS["entry"]
        return {"auto": auto, "jump": [*auto, "--no-chrono"],
                "focused": [*auto, "--chrono-mode=focused"],
                "stable": [*auto, "--chrono-mode=stable"]}
    if panel in ("signs", "signs-shuffled"):
        return {"auto": FLAGS["entry"], "jump": ["--profile", "competition-search"]}
    if panel == "reordered":
        return {"auto": FLAGS["entry"], "jump": ["--profile", "competition-search"],
                "selective": ["--profile", "competition-selective"]}
    auto = FLAGS["entry"]
    if case in DENSE:
        return {"auto": auto, "half": [*auto, "--factor-max-variables=512"],
                "double": [*auto, "--factor-max-variables=2048"]}
    return {"auto": auto, "higher": [*auto, "--chrono-levels=300"],
            "jump": [*auto, "--no-chrono"]}


def collect(path, root, solver, checker, panel):
    cases, seeds, workers = PANELS[panel]
    reordered = panel in SHUFFLED

    def worker(job):
        case, seed = job
        group, i = case

        def counters(row, text, stats):
            if panel in PHASES:
                mode = row["mode"]
                if mode in ("focused", "stable") and f"c Chronological mode: {mode}" not in text.splitlines():
                    raise ValueError(("unexpected mode", mode))
                row["chrono"] = int(stats["Chronological backtracks"]) if mode != "jump" else 0
            if case in DENSE:
                for key in FACTOR:
                    row[key] = int(stats[key])

        permutation = seed + 10000

        def prepare(data):
            # The selected encodings have the same single-line clause format.
            return shuffle_packing(data, permutation)

        rows = measure(i, None, seed, root, solver, checker, group=group,
                       flags=options(case, panel), limit=LIMIT, annotate=counters,
                       wall_limit=True, proof_stats=True, transform=prepare if reordered else None)
        return [dict(row, group=group, permutation=permutation if reordered else 0) for row in rows]

    jobs = [(case, seed) for case in cases for seed in seeds]
    with gzip.open(path, "xt") as out, ThreadPoolExecutor(workers) as pool:
        for batch in pool.map(worker, jobs):
            for row in batch:
                print(row["group"], row["index"], row["seed"], row["mode"], row["seconds"], flush=True)
                out.write(json.dumps(row)+"\n")


def read(path, panel="controls"):
    cases, seeds, _ = PANELS[panel]
    reordered = panel in SHUFFLED
    expected = {(group, i, seed, mode): position
                for group, i in cases for seed in seeds
                for position, mode in enumerate(order(i, seed, False, options((group, i), panel)))}
    builds, answers, rows = set(), {}, []
    with gzip.open(path, "rt") as fp:
        for row in map(json.loads, fp):
            case = row["group"], row["index"]
            key = (*case, row["seed"], row["mode"])
            permutation = row["seed"] + 10000 if reordered else 0
            if (row["core"] or expected.pop(key, None) != row["position"]
                    or row.get("permutation", 0) != permutation):
                raise ValueError(("invalid job", key))
            metrics = (*METRICS, *SPLIT, *(FACTOR if case in DENSE else ()))
            if panel in PHASES:
                metrics += ("chrono",)
                if row["mode"] == "jump" and row.get("chrono", 0):
                    raise ValueError(("unexpected chronological jump", key))
            validate_result(row, True, LIMIT, False, metrics, True)
            if row["status"]:
                if answers.setdefault(case, row["status"]) != row["status"]:
                    raise ValueError(("contradictory answers", case))
                if case in DENSE:
                    cap = {"auto": 1024, "half": 512, "double": 2048}[row["mode"]]
                    if not 0 < row["Factoring variables"] <= cap:
                        raise ValueError(("invalid factoring count", key))
                if row["status"] == 20 and (row["proof_bytes"] <= 0 or row["check_seconds"] <= 0):
                    raise ValueError(("missing proof", key))
            rows.append(row)
            builds.add(row["solver"])
    if expected or len(builds) != 1:
        raise ValueError("missing jobs or inconsistent build")
    return rows


def report(rows, panel):
    if panel in PHASES:
        print("mode solved total mean-PAR2 chronological-backtracks-on-completed-runs")
        for mode in options(ATCO[0], panel):
            batch = [r for r in rows if r["mode"] == mode]
            times = [r["seconds"] if r["status"] else 2*LIMIT for r in batch]
            print(mode, sum(bool(r["status"]) for r in batch), len(batch),
                  round(sum(times)/len(times), 3), sum(r.get("chrono", 0) for r in batch))
        return
    print("pack index mode solved mean-PAR2 followed by sums over completed jobs")
    print("conflicts startup-work search-work factor-work variables net-clauses-removed proof-bytes")
    cases, _, _ = PANELS[panel]
    for group, i in cases:
        for mode in options((group, i), panel):
            batch = [r for r in rows if (r["group"], r["index"], r["mode"]) == (group, i, mode)]
            times = [r["seconds"] if r["status"] else 2*LIMIT for r in batch]
            hits = [r for r in batch if r["status"]]
            print(group, i, mode, len(hits), round(sum(times)/len(times), 3),
                  *(sum(r.get(k, 0) for r in hits) for k in
                    ("Conflicts", "Startup work", "Search work", "Factoring work", "Factoring variables")),
                  sum(r.get("Factoring deleted", 0)-r.get("Factoring added", 0) for r in hits),
                  sum(r.get("proof_bytes", 0) for r in hits))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--collect", type=Path, nargs=3, metavar=("ROOT", "BSAT", "CHECKER"))
    parser.add_argument("--panel", choices=tuple(PANELS), default="controls")
    args = parser.parse_args()
    if args.collect:
        collect(args.archive, *args.collect, panel=args.panel)
    report(read(args.archive, args.panel), args.panel)
