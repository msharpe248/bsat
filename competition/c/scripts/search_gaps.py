"""Paired tests of decision order, reduction ranking and restart controls."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path
from threading import Lock

from restart_work import CAP, METRICS, SPLIT, inputs_for, measure, order, validate_result

# Keep every member of each family, including harder siblings.
TARGETS = (("fresh", 9), ("wide", 36), ("wide", 38))
FLAGS = {"default": [], "guard": ["--decision-guard"], "reuse": ["--reuse-rank"],
         "compact": ["--reduce-increment=0", "--reduce-fraction=0.25"],
         "stable": ["--stable-conflicts"]}
COUNTERS = (("Guarded decisions", "--decision-guard"), ("Reuse promotions", "--reuse-rank"))
LIMIT = 30
DEEP_CAP = 60000
DIAGNOSTICS = ("stable_decisions", "stable_learned", "stable_lbd", "focused_lbd",
               "stable_restarts", "mode_switches", "original_scans", "learned_scans",
               "use_deleted", "use_deleted_recent_analysis", "use_deleted_never",
               "use_kept_unused", "use_kept_recent_analysis")


def annotate(row, output, stats):
    row.update({key: int(stats["Search " + key]) for key in DIAGNOSTICS})


def panel(host, recheck=False, diagnostic=False):
    if diagnostic:
        if host or recheck:
            raise ValueError("diagnostics are collected locally")
        return [(g, i, 1823 if g == "fresh" else 1829) for g, i in TARGETS]
    if recheck:
        if not host:
            raise ValueError("--recheck requires a host")
        # All five changes in capped coverage plus three hard school timetables.
        return [("baseline", i, 1889 if host == 1 else 1892)
                for i in (5, 31, 34, 69, 131, 114, 115, 118)]
    if host is None:
        return [("baseline", i, 1889) for i in range(144)]
    cases = []
    for group, first in TARGETS:
        pack = inputs_for(group)
        original_host = 1 if first == 36 else 2
        original_seed = 1823 if group == "fresh" else 1829
        seed = original_seed if host == original_host else 1881
        cases.extend((group, i, seed) for i, case in enumerate(pack)
                     if case["family"] == pack[first]["family"])
    return cases


def collect(path, root, solver, checker, host, kissat, recheck=False, diagnostic=False):
    if bool(host) != bool(kissat):
        raise ValueError("paired Linux runs need both --host and --kissat")
    cases = panel(host, recheck, diagnostic)
    flags = {k: v + ["--accounting"] for k, v in FLAGS.items()} if diagnostic else FLAGS
    jobs = len(cases) if host or diagnostic else 6
    lock = Lock()

    def worker(slot):
        for group, index, seed in cases[slot::jobs]:
            for row in measure(index, slot if host else None, seed, root, solver, checker,
                               kissat, group, flags=flags, limit=LIMIT, counters=COUNTERS,
                               annotate=annotate if diagnostic else None, cap=DEEP_CAP if diagnostic else CAP):
                with lock:
                    out.write(json.dumps(dict(row, group=group, host=host))+"\n")
                    out.flush()
                    print(group, index, row["mode"], row["status"], row["seconds"], flush=True)

    with gzip.open(path, "xt") as out, ThreadPoolExecutor(jobs) as pool:
        list(pool.map(worker, range(jobs)))


def validate(rows, host, recheck=False, diagnostic=False):
    cases = panel(host, recheck, diagnostic)
    modes = list(FLAGS) + (["kissat"] if host else [])
    builds, results = {}, {}
    metrics = (*METRICS, *SPLIT, *(k for k, _ in COUNTERS))
    for row in rows:
        case = row["group"], row["index"], row["seed"]
        mode = row["mode"]
        if (case not in cases or row["host"] != host or mode not in modes
                or (case, mode) in results or row["core"] != (cases.index(case) if host else 0)
                or row["position"] != order(case[1], case[2], bool(host), FLAGS).index(mode)
                or builds.setdefault(mode == "kissat", row["solver"]) != row["solver"]):
            raise ValueError(("unexpected measurement", case, mode))
        validate_result(row, bool(host), LIMIT, False, metrics, True, DEEP_CAP if diagnostic else CAP)
        if diagnostic and (min(row[k] for k in DIAGNOSTICS) < 0
                           or row["stable_decisions"] > row["Decisions"]
                           or row["stable_learned"] > row["Learned clauses"]
                           or row["use_deleted_recent_analysis"] > row["use_deleted"]):
            raise ValueError(("invalid diagnostics", case, mode))
        if any(row.get(key, 0) and flag not in FLAGS.get(mode, []) for key, flag in COUNTERS):
            raise ValueError(("unexpected policy counter", case, mode))
        if row.get("Guarded decisions", 0) > row.get("Decisions", 0):
            raise ValueError(("too many guarded decisions", case))
        results[case, mode] = row
    if len(results) != len(cases)*len(modes):
        raise ValueError("incomplete search comparison")
    for case in cases:
        if len({results[case, m]["status"] for m in modes} - {0}) > 1:
            raise ValueError(("inconsistent answers", case))
        if not host:
            base = results[case, "default"]
            for mode, (key, _) in zip(("guard", "reuse"), COUNTERS):
                row = results[case, mode]
                if not row[key] and any(row[k] != base[k] for k in (*METRICS, *SPLIT, "status", "proof", "model")):
                    raise ValueError(("inactive policy changed trace", case, mode))


def report(rows, timed):
    answers = {}
    for r in rows:
        key = r["group"], r["index"]
        if r["status"] and answers.setdefault(key, r["status"]) != r["status"]:
            raise ValueError(("inconsistent answers across hosts", key))
    for mode in list(FLAGS) + (["kissat"] if timed else []):
        batch = [r for r in rows if r["mode"] == mode]
        solved = {(r["group"], r["index"], r["host"]) for r in batch if r["status"]}
        if mode == "default":
            base = solved
        print(mode, len(solved), "of", len(batch), "gained", sorted(solved-base), "lost", sorted(base-solved))
        if timed:
            par2 = sum(r["seconds"] if r["status"] else 2*LIMIT for r in batch)/len(batch)
            print(f"  PAR-2 {par2:.3f}s")
            for r in batch:
                if (r["group"], r["index"]) in TARGETS and r["status"]:
                    print(" ", r["group"], r["index"], r["host"], r["seed"], r["status"], r["seconds"])
        elif "stable_decisions" in batch[0]:
            for r in batch:
                print(" ", r["group"], r["index"], {k: r[k] for k in
                      ("Decisions", "Search work", "Guarded decisions", "Reuse promotions", *DIAGNOSTICS)})
        else:
            print("  Totals", {k: sum(r[k] for r in batch) for k in
                               ("Decisions", "Search work", "Reductions", "Deleted clauses")})
            for k, _ in COUNTERS:
                if any(r[k] for r in batch):
                    print(" ", k, sum(r[k] for r in batch), "on", sum(r[k] > 0 for r in batch), "inputs")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", nargs="+", type=Path)
    parser.add_argument("--collect", type=Path, nargs=3, metavar=("ROOT", "SOLVER", "CHECKER"))
    parser.add_argument("--diagnostic", action="store_true")
    parser.add_argument("--recheck", action="store_true")
    parser.add_argument("--host", type=int, choices=(1, 2))
    parser.add_argument("--kissat", type=Path)
    args = parser.parse_args()
    pair = len(args.archives) == 2
    if len(args.archives) > 2 or pair and (args.host or args.collect):
        parser.error("use one work archive, one --host archive or two timed archives in host order")
    if args.collect:
        collect(args.archives[0], *args.collect, args.host, args.kissat, args.recheck, args.diagnostic)
    rows = []
    for i, path in enumerate(args.archives, 1):
        with gzip.open(path, "rt") as src:
            batch = list(map(json.loads, src))
        validate(batch, i if pair else args.host, args.recheck, args.diagnostic)
        rows.extend(batch)
    report(rows, pair or args.host is not None)


if __name__ == "__main__":
    main()
