"""Collect or replay verified comparisons of the four optional search policies."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path

from restart_work import inputs_for, measure, order, validate_result, METRICS, SPLIT

POLICIES = {"lean": "--lean-startup", "adaptive": "--adaptive-restarts",
            "uip": "--uip-bonus", "retain": "--conflict-retention"}
FLAGS = {"default": [], **{k: [v] for k, v in POLICIES.items()}, "combined": list(POLICIES.values())}
COUNTERS = (("Restart releases", POLICIES["adaptive"]), ("UIP bonuses", POLICIES["uip"]),
            ("Conflict retentions", POLICIES["retain"]))
LIMIT = 6
CORES = 8
# Follow-up on cases where coverage differed at seed 1711.
REPEAT = (("fresh", 26), ("final", 25), ("final", 38), ("final", 65))


def panel(timed):
    groups = ("fresh", "final") if timed else ("baseline",)
    return [(group, i) for group in groups for i in range(len(inputs_for(group)))]


def jobs(timed, shard):
    # Keep all modes on the same CPU. Alternate hosts across the input list.
    return panel(timed)[shard::2]


def assignments(timed, shard, seed, repeat):
    if repeat:
        return [(g, i, 1721 + 2*shard + j) for j in range(2) for g, i in REPEAT]
    cases = jobs(timed, shard) if timed else panel(False)
    return [(g, i, seed) for g, i in cases]


def collect(shard, seed, inputs, solver, checker, kissat, repeat=False):
    timed = kissat is not None
    cases = assignments(timed, shard, seed, repeat)
    workers = CORES if timed else 6

    def worker(slot):
        core = slot if timed else None
        return [dict(row, group=group, shard=shard)
                for group, i, trial in cases[slot::workers]
                for row in measure(i, core, trial, inputs, solver, checker, kissat, group,
                                   flags=FLAGS, limit=LIMIT, counters=COUNTERS)]

    with ThreadPoolExecutor(workers) as pool:
        return [row for rows in pool.map(worker, range(workers)) for row in rows]


def check_inputs():
    seen = set()
    for group, count in (("baseline", 144), ("wide", 46), ("fresh", 69), ("final", 72)):
        cases = inputs_for(group)
        ids = {case["gbd"] for case in cases}
        if len(ids) != count or len(cases) != count or ids & seen:
            raise ValueError(("unexpected input count or overlap", group))
        seen.update(ids)


def check(rows, timed, shards, repeat=False):
    check_inputs()
    if not rows:
        raise ValueError("empty comparison")
    modes = (*FLAGS, "kissat") if timed else tuple(FLAGS)
    expected = {case: (shard, pos % CORES if timed else 0)
                for shard in shards
                for pos, case in enumerate(assignments(timed, shard, rows[0]["seed"], repeat))}
    metrics = (*METRICS, *SPLIT, *(name for name, _ in COUNTERS))
    pairs, builds = {}, {}
    for r in rows:
        i, m, seed, shard = r["index"], r["mode"], r["seed"], r["shard"]
        case = r["group"], i, seed
        key = shard, m == "kissat"
        if (expected.get(case) != (shard, r["core"]) or m not in modes or (case, m) in pairs
                or r["position"] != order(i, seed, timed, FLAGS).index(m)
                or builds.setdefault(key, r["solver"]) != r["solver"]):
            raise ValueError(("invalid or duplicate policy run", case, m))
        opts = FLAGS.get(m, [])
        validate_result(r, timed, LIMIT, POLICIES["adaptive"] in opts, metrics, True)
        if any(r.get(k, 0) and flag not in opts for k, flag in COUNTERS):
            raise ValueError(("inactive policy counter", case, m))
        pairs[case, m] = r
    if len(pairs) != len(modes)*len(expected):
        raise ValueError("missing runs or inconsistent seeds")
    for case in expected:
        if len({pairs[case, m]["status"] for m in modes} - {0}) > 1:
            raise ValueError(("contradictory answers", case))
        if not timed:
            # Capped runs have counters even when the solver returns UNKNOWN.
            for m, keys in (("adaptive", ("delays", "Restart releases")),
                            ("uip", ("UIP bonuses",)), ("retain", ("Conflict retentions",))):
                trial = pairs[case, m]
                if not any(trial[k] for k in keys) and any(
                        trial[k] != pairs[case, "default"][k]
                        for k in ("status", "model", "proof", *METRICS, *SPLIT)):
                    raise ValueError(("search changed without an intervention", case, m))
    return pairs, sorted(expected), modes


def report(rows, timed, shards, repeat=False):
    pairs, cases, modes = check(rows, timed, shards, repeat)
    solved = {m: {c for c in cases if pairs[c, m]["status"]} for m in modes}
    shared = set.intersection(*(solved[m] for m in FLAGS))
    print("Seeds", sorted({r["seed"] for r in rows}), "inputs", len(cases), "common BSAT solves", len(shared))
    for m in modes:
        finished = solved[m]
        print(m, len(finished), "solved, gained", sorted(finished - solved["default"]),
              "lost", sorted(solved["default"] - finished))
        if timed:
            cost = sum(pairs[c, m]["seconds"] if c in finished else 2*LIMIT for c in cases)
            print(f"  PAR-2 {cost/len(cases):.4f}s")
        if repeat:
            print("  Solved by case", {(g, i): sum(c[:2] == (g, i) for c in finished)
                                        for g, i in REPEAT})
        if m == "kissat":
            continue
        if not timed:
            print("  Totals", {k: sum(pairs[c, m][k] for c in cases)
                               for k in (*SPLIT, "Literal inspections", "Decisions")})
        print("  Common solves", {k: sum(pairs[c, m][k] for c in shared)
                                  for k in ("Conflicts", "Decisions", "Literal inspections")})
        if timed:
            both = finished & solved["default"]
            print("  Paired conflicts on", len(both), "solves (default / trial)",
                  *(sum(pairs[c, mode]["Conflicts"] for c in both) for mode in ("default", m)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, nargs="+", help="gzip JSON lines")
    parser.add_argument("--seed", type=int)
    parser.add_argument("--collect", type=Path, nargs=3, metavar=("INPUTS", "SOLVER", "CHECKER"))
    parser.add_argument("--timed", action="store_true", help="six seconds each on fresh and final packs")
    parser.add_argument("--repeat", action="store_true", help="timed follow-up at fixed seeds 1721–1724")
    parser.add_argument("--shard", type=int, choices=(0, 1), help="Linux timed collection on CPUs 0–7")
    parser.add_argument("--kissat", type=Path)
    args = parser.parse_args()
    if args.repeat:
        if args.seed is not None:
            parser.error("--repeat uses fixed seeds")
        args.timed = True
    if args.collect:
        if len(args.archive) != 1 or args.archive[0].exists():
            parser.error("collection needs one new archive path")
        if args.timed != (args.shard is not None) or args.timed != bool(args.kissat):
            parser.error("supply --shard and --kissat together for timed collection only")
        check_inputs()
        seed = args.seed if args.seed is not None else (1711 if args.timed else 1710)
        shard = args.shard or 0
        rows = collect(shard, seed, *args.collect, args.kissat, args.repeat)
        report(rows, args.timed, [shard], args.repeat)
        with gzip.open(args.archive[0], "xt") as fp:
            for row in rows:
                print(json.dumps(row), file=fp)
    else:
        if args.seed is not None or args.shard is not None or args.kissat:
            parser.error("--seed, --shard and --kissat require --collect")
        rows = []
        for archive in args.archive:
            with gzip.open(archive, "rt") as fp:
                rows.extend(json.loads(line) for line in fp)
        report(rows, args.timed, range(2) if args.timed else [0], args.repeat)
