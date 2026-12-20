"""Compare retention, stable branching and restart triggers on proof-heavy inputs."""
import argparse
import gzip
import json
from pathlib import Path

import proof_gap
from proof_gap import CAP, SEEDS

FLAGS = ("--age-glue", "--vmtf", "--stable-focused-restarts")
MODES = ("base", "age", "queue", "age-queue", "restart", "age-restart", "queue-restart", "all")
OPTIONS = {mode: [flag for bit, flag in enumerate(FLAGS) if mask & (1 << bit)]
           for mask, mode in enumerate(MODES)}
CONTROLS = {
    "trim": ["--reduce-fraction=0.20"],
    "trim-age": ["--age-glue", "--reduce-fraction=0.20"],
    "slow": ["--var-decay=0.99"],
    "fast": ["--var-decay=0.80"],
    "stable-count": ["--stable-conflicts"],
}
OPTIONS.update(CONTROLS)
METRICS = ("Restarts", "Reused levels", "Reductions", "Deleted clauses", "Learned clauses",
           "Search work", "Glue candidates", "Glue deleted")
CASES = (("confirm", 13, 90), ("refine", 29, 30), ("transfer97", 78, 30))
TIGHT = ("base", "age", "trim", "trim-age")
RUN_OPTIONS = dict(OPTIONS)
for mode in TIGHT:
    RUN_OPTIONS["repeat-" + mode] = [*proof_gap.OPTIONS["repeat"], *OPTIONS[mode]]


def schedule(host, tight=False):
    if tight:
        if host not in SEEDS:
            raise ValueError("tight panel requires a Linux host")
        for core in range(8):
            seed = SEEDS[host] + core//4
            for pos, (group, index, limit) in enumerate(CASES[:2]):
                offset = (core + core//4 + pos) % 4
                mode = TIGHT[offset if host == 1 else 3-offset]
                yield dict(group=group, index=index, seed=seed, core=core, host=host,
                           position=pos, mode=("repeat-" if pos else "") + mode, limit=limit)
        return
    if host == 0:
        # Match the earlier conflict-capped controls, including explicit
        # factoring on logistics. Use the timed runs for the full profile.
        for group, index, _ in CASES[:2]:
            for seed in SEEDS.values():
                for pos, mode in enumerate(OPTIONS):
                    yield dict(group=group, index=index, seed=seed, core=None, host=0,
                               position=pos, mode=mode, conflicts_limit=CAP)
        return
    for core in range(8):
        for pos, (group, index, limit) in enumerate(CASES):
            offset = (core + 3*pos) % 8
            mode = MODES[offset if host == 1 else 7-offset]
            yield dict(group=group, index=index, seed=SEEDS[host], core=core,
                       host=host, position=pos, mode=mode, limit=limit)


def counters(row, stats):
    for k in METRICS:
        if k.startswith("Glue ") and "--age-glue" not in RUN_OPTIONS[row["mode"]]:
            row[k] = 0
        else:
            row[k] = int(stats[k])


def collect(path, host, root, solver, checker, tight=False):
    proof_gap.collect(path, host, root, solver, checker, None, jobs=schedule(host, tight),
                      options=RUN_OPTIONS, counters=counters)


def validate(rows, host, tight=False):
    proof_gap.validate(rows, host, jobs=schedule(host, tight), extra_counts=METRICS)
    for row in rows:
        age = "--age-glue" in RUN_OPTIONS[row["mode"]]
        if (row["status"] == 10 or row["Glue deleted"] > row["Deleted clauses"]
                or row["Glue deleted"] > row["Glue candidates"]
                or row["Glue candidates"] and (not age or not row["Reductions"])
                or row["learned_literals"] < row["Learned clauses"]):
            raise ValueError(("invalid UNSAT search record", row["mode"], row["seed"]))


def read(path, host, tight=False):
    with gzip.open(path, "rt") as fp:
        rows = list(map(json.loads, fp))
    validate(rows, host, tight)
    return rows


def report(rows):
    print("pack index seed mode status seconds conflicts decisions restarts reused-levels "
          "search-work reductions deleted glue-candidates glue-deleted mean-learned-width check-seconds")
    for r in rows:
        width = (round(r["learned_literals"]/r["Learned clauses"], 2)
                 if r["Learned clauses"] else "-")
        print(*(r[k] for k in ("group", "index", "seed", "mode", "status", "seconds",
                                "conflicts", "decisions", "Restarts", "Reused levels",
                                "Search work", "Reductions", "Deleted clauses", "Glue candidates",
                                "Glue deleted")), width, r.get("check_seconds", "-"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--panel", required=True, choices=("mac", "ai01", "ai02"))
    parser.add_argument("--tight", action="store_true", help="Linux retention and repeat factoring follow-up")
    parser.add_argument("--collect", type=Path, nargs=3, metavar=("ROOT", "BSAT", "CHECKER"))
    args = parser.parse_args()
    host = proof_gap.PANELS[args.panel]
    if args.collect:
        collect(args.archive, host, *(p.resolve() for p in args.collect), tight=args.tight)
    report(read(args.archive, host, args.tight))
