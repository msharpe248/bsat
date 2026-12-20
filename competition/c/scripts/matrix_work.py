"""Paired tests of optional signed symmetry on historical competition families."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path
from threading import Lock

from restart_work import METRICS, SPLIT, inputs_for, measure, order, validate_result

FAMILIES = ("clqcolor", "fclqcolor", "php", "rphp", "clqcl", "clique", "php_sudoku")
MODES = {"default": [], "exact": ["--signed-rows"], "choices": ["--signed-choices"]}
EXTRA = ("Signed swaps", "Signed exclusions")


def panel(host, test):
    if test == "matrix":
        cases = [(group, i, 1941) for group in ("baseline", "fresh", "wide", "final")
                 for i, row in enumerate(inputs_for(group)) if row["family"] in FAMILIES]
        return cases[host-1::2], MODES, 12
    if test in ("mirror", "confirm"):
        cases = [(group, i, 1829) for group in ("baseline", "fresh", "wide")
                 for i, row in enumerate(inputs_for(group)) if row["family"] == "Schur"]
        if test == "confirm":
            # Standard BSAT seed on the full pack and another seed on
            # the three gains plus two formulas missed by all solvers.
            cases = [(g, i, 1) for g, i, _ in cases]
            cases += [(g, i, 1950+host) for g, i in (("baseline", 120), ("baseline", 121),
                      ("fresh", 57), ("wide", 38), ("wide", 39))]
            return cases, {"default": [], "mirror": ["--mirror-choices"]}, 16
        cases += [("wide", 38, seed) for seed in (1921, 1922, 1923, 1924, 1931)]
        return cases, {"default": [], "mirror": ["--mirror-choices"]}, 24
    if test == "repeat":
        # All eight gains relative to default at twelve seconds.
        cases = [(g, i, 1942+host) for g, ids in (("baseline", (14, 15, 80, 81)),
                 ("fresh", (9, 36)), ("wide", (2, 24))) for i in ids]
        return cases, {"default": [], "choices": MODES["choices"]}, 30
    raise ValueError(test)


def annotate(row, output, stats):
    if row["mode"] == "mirror":
        for key in ("Mirror pairs", "Mirror conflicts", "Mirror model"):
            row[key] = int(stats[key])
    for name in EXTRA:
        row[name] = int(stats.get(name, 0))


def collect(path, root, solver, checker, kissat, host, test):
    cases, modes, limit = panel(host, test)
    lock = Lock()

    def worker(core):
        for group, index, seed in cases[core::8]:
            for row in measure(index, core, seed, root, solver, checker, kissat, group,
                               flags=modes, limit=limit, annotate=annotate):
                with lock:
                    out.write(json.dumps(dict(row, host=host, group=group))+"\n")
                    out.flush()
                    print(group, index, row["mode"], row["status"], row["seconds"], flush=True)

    with gzip.open(path, "xt") as out, ThreadPoolExecutor(8) as pool:
        list(pool.map(worker, range(8)))


def validate(rows, host, test):
    cases, modes, limit = panel(host, test)
    expected, builds = {}, {}
    for slot, (group, index, seed) in enumerate(cases):
        for pos, mode in enumerate(order(index, seed, True, modes)):
            expected[group, index, seed, mode] = slot % 8, pos
    for row in rows:
        mode = row["mode"]
        key = row["group"], row["index"], row["seed"], mode
        solver = "kissat" if mode == "kissat" else "bsat"
        if (row["host"] != host or expected.pop(key, None) != (row["core"], row["position"])
                or builds.setdefault(solver, row["solver"]) != row["solver"]):
            raise ValueError(("wrong job or build", key))
        validate_result(row, True, limit, False, (*METRICS, *SPLIT, *EXTRA), True)
        swaps, exclusions = (row.get(k, 0) for k in EXTRA)
        if (exclusions > swaps or (exclusions and mode != "choices")
                or (swaps and mode not in ("exact", "choices"))):
            raise ValueError(("invalid symmetry counts", key))
        if (mode != "mirror" or not row["status"]) and any(k.startswith("Mirror ") for k in row):
            raise ValueError(("unexpected trial statistics", key))
        if mode == "mirror" and row["status"]:
            success = row["Mirror model"]
            if (success not in (0, 1) or not 0 <= row["Mirror conflicts"] <= 350000
                    or row["Mirror pairs"] < 0 or (success and (row["status"] != 10
                    or not row["Mirror pairs"] or row["Conflicts"]))):
                raise ValueError(("invalid mirror trial", key))
    if expected:
        raise ValueError(("incomplete panel", len(expected)))


def read(paths, test, host=None):
    hosts = [host] if host else [1, 2]
    if len(paths) != len(hosts):
        raise ValueError("use two archives in host order or one with --host")
    rows, answers = [], {}
    for machine, path in zip(hosts, paths):
        with gzip.open(path, "rt") as f:
            batch = list(map(json.loads, f))
        validate(batch, machine, test)
        for row in batch:
            key, code = (row["group"], row["index"]), row["status"]
            if code and answers.setdefault(key, code) != code:
                raise ValueError(("answer mismatch", key))
        rows.extend(batch)
    return rows


def report(rows, test):
    _, modes, limit = panel(1, test)
    times = {m: {} for m in [*modes, "kissat"]}
    for row in rows:
        key = row["group"], row["index"], row["host"], row["seed"]
        times[row["mode"]][key] = row["seconds"] if row["status"] else 2*limit
    print("mode solved runs mean-PAR2 gains losses")
    for mode, panel_times in times.items():
        base = times["default"]
        gains = [k for k, t in panel_times.items() if t <= limit < base[k]]
        losses = [k for k, t in panel_times.items() if base[k] <= limit < t]
        print(mode, sum(t <= limit for t in panel_times.values()), len(panel_times),
              round(sum(panel_times.values())/len(panel_times), 3), len(gains), len(losses))
        for k in sorted(gains):
            print("  +", *k, round(panel_times[k], 3))
        for k in sorted(losses):
            print("  -", *k, round(base[k], 3))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("test", choices=("matrix", "repeat", "mirror", "confirm"))
    p.add_argument("archives", type=Path, nargs="+")
    p.add_argument("--host", type=int, choices=(1, 2))
    p.add_argument("--collect", type=Path, nargs=4, metavar=("ROOT", "SOLVER", "CHECKER", "KISSAT"))
    args = p.parse_args()
    if args.collect:
        if not args.host or len(args.archives) != 1:
            p.error("collection needs one output path and --host")
        collect(args.archives[0], *args.collect, args.host, args.test)
    report(read(args.archives, args.test, args.host), args.test)


if __name__ == "__main__":
    main()
