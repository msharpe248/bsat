"""Paired reuse ranking, timetable profiles and structural search tests."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path
from threading import Lock

from restart_work import METRICS, SPLIT, inputs_for, measure, order, validate_result

BROAD = {"default": [], "reuse": ["--reuse-rank"]}
SCHOOL = {**BROAD, "stable": ["--stable-conflicts"], "combined": ["--profile=timetable-search"]}
COLOR = {"default": [], "signed": ["--signed-rows"], "order": ["--row-order"],
         "both": ["--signed-rows", "--row-order"]}
SCHUR = {"default": [], "rows": ["--row-phases"], "random": ["--random-phase"],
         "diversify": ["--profile=diversify"]}
ROW_COUNTERS = (("Row priorities", "--row-order"), ("Row phases", "--row-phases"))
COUNTERS = (("Reuse promotions", "--reuse-rank"),)


def settings(test, host):
    if test == "broad":
        jobs = [(group, i, 1901) for group in ("fresh", "final", "wide")
                for i in range(len(inputs_for(group)))]
        return jobs[host-1::2], BROAD, 8
    if test == "school":
        jobs = [(g, i, 1910+host) for g in ("baseline", "wide")
                for i, row in enumerate(inputs_for(g)) if row["family"] == "SC23_Timetable"]
        return jobs, SCHOOL, 30
    if test == "trials":
        jobs = [("fresh", i, 1920+host) for i in (9, 10, 11)]
        jobs += [("wide", i, 1920+host) for i in (38, 39)]
        jobs += [("fresh", 9, 1922+host), ("wide", 38, 1922+host), ("wide", 39, 1922+host)]
        return jobs, {"fresh": COLOR, "wide": SCHUR}, 30
    if test == "repeat":
        # Repeat the old misses at the original seeds on both machines.
        # Retest the short-cap gains on fresh seeds and the opposite host.
        jobs = [("fresh", 9, 1823), ("wide", 38, 1829)]
        jobs += [(group, i, seed) for group, i in (("final", 38), ("wide", 21))
                 for seed in (1901, 1930+host, 1932+host)]
        return jobs, None, 45
    raise ValueError(test)


def options(test, group, index, flags):
    if test == "trials":
        return flags[group]
    if test == "repeat":
        if group == "fresh":
            return {"default": [], "signed": COLOR["signed"]}
        if group == "wide" and index == 38:
            return {"default": [], "rows": SCHUR["rows"]}
        return BROAD
    return flags


def counters_for(test):
    if test == "trials":
        return ROW_COUNTERS
    if test == "repeat":
        return COUNTERS + ROW_COUNTERS
    return COUNTERS


def annotate(row, output, stats):
    if row["mode"] == "combined":
        row["Reuse promotions"] = int(stats["Reuse promotions"])


def collect(path, root, solver, checker, kissat, host, test):
    cases, flags, limit = settings(test, host)
    lock = Lock()

    def worker(core):
        for group, i, seed in cases[core::8]:
            modes = options(test, group, i, flags)
            counters = counters_for(test)
            for row in measure(i, core, seed, root, solver, checker, kissat, group,
                               flags=modes, limit=limit, counters=counters, annotate=annotate):
                with lock:
                    out.write(json.dumps(dict(row, group=group, host=host))+"\n")
                    out.flush()
                    print(group, i, row["mode"], row["status"], row["seconds"], flush=True)

    with gzip.open(path, "xt") as out, ThreadPoolExecutor(8) as pool:
        list(pool.map(worker, range(8)))


def validate(rows, host, test):
    cases, flags, limit = settings(test, host)
    counters = counters_for(test)
    metrics = (*METRICS, *SPLIT, *(key for key, _ in counters))
    expected = {}
    for slot, case in enumerate(cases):
        modes = options(test, *case[:2], flags)
        for position, mode in enumerate(order(case[1], case[2], True, modes)):
            expected[(*case, mode)] = slot % 8, position, modes.get(mode, [])
    builds = {}
    for row in rows:
        key = row["group"], row["index"], row["seed"], row["mode"]
        if row["host"] != host or key not in expected:
            raise ValueError(("wrong panel or duplicate", key))
        core, position, switches = expected.pop(key)
        solver = "kissat" if row["mode"] == "kissat" else "bsat"
        if (row["core"] != core or row["position"] != position or
                builds.setdefault(solver, row["solver"]) != row["solver"]):
            raise ValueError(("wrong core, order or build", key))
        validate_result(row, True, limit, False, metrics, True)
        for name, flag in counters:
            if row.get(name) and flag not in switches and row["mode"] != "combined":
                raise ValueError(("unexpected activation", key, name))
    if expected:
        raise ValueError(("missing measurements", len(expected)))


def read(paths, test, host=None):
    hosts = [host] if host else [1, 2]
    if len(paths) != len(hosts):
        raise ValueError("provide both archives in host order or one with --host")
    rows, answers = [], {}
    for machine, path in zip(hosts, paths):
        with gzip.open(path, "rt") as f:
            batch = list(map(json.loads, f))
        validate(batch, machine, test)
        for row in batch:
            key = row["group"], row["index"]
            code = row["status"]
            if code and answers.setdefault(key, code) != code:
                raise ValueError(("contradictory answers", key))
        rows.extend(batch)
    return rows


def report(rows, test):
    _, flags, limit = settings(test, 1)
    panels = {}
    for r in rows:
        group, index = r["group"], r["index"]
        modes = options(test, group, index, flags)
        panels.setdefault(tuple(modes), []).append(r)
    for modes, panel in panels.items():
        by_mode = {m: {} for m in [*modes, "kissat"]}
        for r in panel:
            key = r["group"], r["index"], r["seed"], r["host"]
            by_mode[r["mode"]][key] = r["seconds"] if r["status"] else 2 * limit
        packs = sorted({r["group"] for r in panel})
        print(test, ", ".join(packs), f"({limit}s)")
        print("mode solved runs PAR2(s) gains losses")
        baseline = by_mode["default"]
        for mode, times in by_mode.items():
            gains = [k for k, t in times.items() if t <= limit < baseline[k]]
            losses = [k for k, t in times.items() if baseline[k] <= limit < t]
            print(mode, sum(t <= limit for t in times.values()), len(times),
                  round(sum(times.values()) / len(times), 3), len(gains), len(losses))
            if test == "repeat":
                for key, t in sorted(times.items()):
                    print(" ", *key, round(t, 3) if t <= limit else "timeout")
            elif mode != "kissat":
                for sign, changes in [("+", gains), ("-", losses)]:
                    for key in sorted(changes):
                        print(sign, *key, round(min(baseline[key], times[key]), 3))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("test", choices=("broad", "school", "trials", "repeat"))
    parser.add_argument("archives", nargs="+", type=Path)
    parser.add_argument("--host", type=int, choices=(1, 2))
    parser.add_argument("--collect", type=Path, nargs=4,
                        metavar=("ROOT", "SOLVER", "CHECKER", "KISSAT"))
    args = parser.parse_args()
    if args.collect:
        if not args.host or len(args.archives) != 1:
            parser.error("collection needs --host and a single new archive")
        collect(args.archives[0], *args.collect, args.host, args.test)
    report(read(args.archives, args.test, args.host), args.test)


if __name__ == "__main__":
    main()
