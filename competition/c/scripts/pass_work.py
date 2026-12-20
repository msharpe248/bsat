"""Measure startup pass yield and conflict minimization on matched CNFs."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path
import re
from threading import Lock

from restart_work import METRICS, SPLIT, inputs_for, measure, order, validate_result

FLAGS = {"default": [], "adaptive": ["--adaptive-passes"],
         "recursive": ["--no-shrink"], "no-binary": ["--no-binary-minimize"]}
EXTRA = {"level": ["--level-minimize"], "both": ["--level-minimize", "--adaptive-passes"]}
LIMIT = 30
STOPS = (("Subsumption stops", "--adaptive-passes"), ("Vivification stops", "--adaptive-passes"))
SKIPS = (("Level skips", "--level-minimize"),)
STAGES = ("Analyzed literals", "Final literals", "Shrink inspections", "Shrink removed",
          "Minimize inspections", "Minimize budget hits", "Binary minimize checks",
          "Binary minimize removed")


def annotate(row, output, stats):
    phases = {k: [float(t), int(n)] for k, t, n in re.findall(
        r"^c Inclusive phase ((?:pre|periodic)_\w+): ([\d.]+) seconds, (\d+) calls", output, re.M) if int(n)}
    for key, *counts in re.findall(
            r"^c Pass (\w+): (\d+) work, (\d+) additions, (\d+) deletions, (\d+) units, (\d+) unchanged",
            output, re.M):
        phases[key].extend(map(int, counts))
    row["phases"] = phases
    row.update({k: int(stats[k]) for k in STAGES})


def settings(shard, wide):
    if wide:
        if shard is None:
            raise ValueError("wide is a timed panel")
        return {"default": [], **EXTRA}, STOPS + SKIPS, 1829
    if shard is None:
        flags = {k: v + ["--accounting"] for k, v in {**FLAGS, **EXTRA}.items()}
        return flags, STOPS + SKIPS, 1801
    return FLAGS, STOPS, 1823


def cases(shard, wide):
    if shard is None:
        return [("baseline", i) for i in range(144)]
    panel = []
    for group in (("wide",) if wide else ("fresh", "final")):
        first = {}
        for i, case in enumerate(inputs_for(group)):
            first.setdefault(case["family"], i)
        panel.extend((group, i) for i in first.values())
    return panel[shard::2]


def collect(path, inputs, solver, checker, shard=None, kissat=None, wide=False):
    timed = shard is not None
    if timed != bool(kissat):
        raise ValueError("supply both --shard and --kissat for the timed comparison")
    flags, counters, seed = settings(shard, wide)
    panel = cases(shard, wide)
    jobs = 8 if timed else 6
    lock = Lock()

    def worker(slot):
        core = slot if timed else None
        for group, i in panel[slot::jobs]:
            for row in measure(i, core, seed, inputs, solver, checker, kissat, group,
                               flags=flags, limit=LIMIT, counters=counters,
                               annotate=None if timed else annotate):
                with lock:
                    out.write(json.dumps(dict(row, group=group))+"\n")
                    out.flush()
                    print(group, i, row["mode"], row["status"], flush=True)

    with gzip.open(path, "xt") as out, ThreadPoolExecutor(jobs) as pool:
        list(pool.map(worker, range(jobs)))


def stages(r):
    shrink = r["Shrink removed"]
    binary = r["Binary minimize removed"]
    recursive = r["Analyzed literals"] - r["Final literals"] - shrink - binary
    checks = r["Minimize inspections"] - r["Shrink inspections"] - r["Binary minimize checks"]
    return (r["Shrink inspections"], shrink, checks, recursive, r["Binary minimize checks"], binary)


def validate(rows, shard, wide):
    timed = shard is not None
    panel = cases(shard, wide)
    flags, counters, seed = settings(shard, wide)
    modes = list(flags) + (["kissat"] if timed else [])
    builds, answers, seen = {}, {}, {}
    for row in rows:
        pair = row["group"], row["index"]
        mode = row["mode"]
        if (pair not in panel or mode not in modes or (pair, mode) in seen
                or row["core"] != (panel.index(pair) % 8 if timed else 0)
                or row["seed"] != seed or row["position"] != order(pair[1], seed, timed, flags).index(mode)
                or builds.setdefault(mode == "kissat", row["solver"]) != row["solver"]):
            raise ValueError(("unexpected run", pair, mode))
        seen[pair, mode] = row
        metrics = (*METRICS, *SPLIT, *(key for key, _ in counters))
        validate_result(row, timed, LIMIT, False, metrics, True)
        code = row["status"]
        if code and answers.setdefault(pair, code) != code:
            raise ValueError(("inconsistent answers", pair))
        if any(row.get(key, 0) and flag not in flags.get(mode, []) for key, flag in counters):
            raise ValueError(("unexpected early exit", pair, mode))
        if timed:
            continue
        if (min(*stages(row), *(row[k] for k in STAGES)) < 0
                or (mode == "recursive" and any(stages(row)[:2]))
                or (mode == "no-binary" and any(stages(row)[-2:]))):
            raise ValueError(("invalid stage totals", pair, mode))
        for key, values in row["phases"].items():
            if (len(values) not in (2, 7) or min(values) < 0 or not values[1]
                    or (len(values) == 7 and values[-1] > values[1])):
                raise ValueError(("invalid pass", pair, key))
    if len(seen) != len(panel) * len(modes):
        raise ValueError("incomplete comparison")
    if timed:
        return
    # When a policy never acts it must leave the fixed-conflict trace intact.
    trace = ("status", "proof", "model", *METRICS, *SPLIT, *STAGES)
    for pair in panel:
        for mode, ref, signals in (("adaptive", "default", STOPS), ("level", "default", SKIPS),
                                   ("both", "adaptive", SKIPS), ("both", "level", STOPS)):
            a, b = seen[pair, mode], seen[pair, ref]
            if not any(a[k] for k, _ in signals) and any(a[k] != b[k] for k in trace):
                raise ValueError(("trace changed without activation", pair, mode, ref))


def report(rows, timed, wide):
    flags, counters, _ = settings(0 if timed else None, wide)
    for mode in [*flags] + (["kissat"] if timed else []):
        batch = [r for r in rows if r["mode"] == mode]
        solved = {(r["group"], r["index"]) for r in batch if r["status"]}
        if mode == "default":
            reference = solved
        print(mode, len(solved), "solved", "gained", sorted(solved-reference), "lost", sorted(reference-solved))
        if timed:
            par2 = sum(r["seconds"] if r["status"] else 2*LIMIT for r in batch)/len(batch)
            print(f"  PAR-2 {par2:.3f}s")
            if mode != "kissat":
                print("  Solved without conflicts", sum(r["status"] != 0 and not r["Conflicts"] for r in batch))
            continue
        print("  Work", {k: sum(r[k] for r in batch) for k in (*SPLIT, "Literal inspections",
                                                                   "Minimize inspections", "Minimize budget hits")})
        print("  Policy counts", {k: sum(r[k] for r in batch) for k, _ in counters})
        print("  Inputs with early pass exits", sum(any(r[k] for k, _ in STOPS) for r in batch))
        print("  Literals before/after", *(sum(r[k] for r in batch) for k in STAGES[:2]))
        print("  Checks/removals, shrink, recursive, binary", *map(sum, zip(*map(stages, batch))))
        if mode in ("default", "adaptive"):
            for key in sorted({k for r in batch for k in r["phases"] if k.startswith("pre_")}):
                samples = [r["phases"][key] for r in batch if key in r["phases"]]
                empty = [p for p in samples if len(p) == 7 and p[-1] == p[1]]
                print(" ", key, "seconds, calls, work, adds, deletes, units, unchanged",
                      *[round(sum(col), 3) for col in zip(*samples)],
                      "work on unchanged inputs", sum(p[2] for p in empty))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, nargs="+")
    parser.add_argument("--collect", type=Path, nargs=3, metavar=("INPUTS", "SOLVER", "CHECKER"))
    parser.add_argument("--wide", action="store_true")
    parser.add_argument("--kissat", type=Path)
    parser.add_argument("--shard", type=int, choices=(0, 1))
    args = parser.parse_args()
    if len(args.archive) > 2 or (len(args.archive) == 2 and (args.collect or args.shard is not None)):
        parser.error("use one work archive, one --shard archive or both timed archives in order")
    if args.collect:
        collect(args.archive[0], *args.collect, args.shard, args.kissat, args.wide)
    combined = []
    for i, path in enumerate(args.archive):
        with gzip.open(path, "rt") as src:
            rows = list(map(json.loads, src))
        validate(rows, i if len(args.archive) == 2 else args.shard, args.wide)
        combined.extend(rows)
    report(combined, len(args.archive) == 2 or args.shard is not None, args.wide)


if __name__ == "__main__":
    main()
