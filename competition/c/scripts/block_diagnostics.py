"""Compare UIP opportunities and isolate periodic elimination at fixed conflicts."""
import argparse
import gzip
import json
from pathlib import Path

import clause_quality as quality
import proof_gap as gap

OPTIONS = dict(quality.OPTIONS)
OPTIONS["skip"] = ["--accounting", "--no-periodic-bve"]
OPTIONS["initial-off"] = ["--accounting", "--no-startup-bve"]
OPTIONS["both-off"] = [*OPTIONS["initial-off"], "--no-periodic-bve"]
OPTIONS["startup-skip"] = [*OPTIONS["skip"], "--preprocess-budget=0"]
BSAT = ("block_capacity", "lower_blocked", "startup_bve_calls", "periodic_bve_calls")
KISSAT = ("block_capacity", "block_attempts", "block_successes")


def schedule(long=False):
    if long:
        for seed in (1, 2125):
            yield dict(group="confirm", index=13, mode="both-off", position=0, host=0,
                       core=None, seed=seed, conflicts_limit=gap.CAP)
        return
    for group, index in gap.CASES[:2]:
        if group == "confirm":
            modes = ("plain", "skip", "initial-off", "both-off", "startup-off", "startup-skip", "disabled")
        else:
            modes = ("repeat", "kissat")
        for order, seed in enumerate((1, 2125, 2, 3, 4, 5)):
            for pos, mode in enumerate(modes if order % 2 == 0 else modes[::-1]):
                yield dict(group=group, index=index, mode=mode, position=pos, host=0,
                           core=None, seed=seed, conflicts_limit=200000)


def counters(row, stats):
    other = row["mode"] == "kissat"
    if other:
        quality.stage_reference(row, stats)
    else:
        quality.counters(row, stats)
    for key in KISSAT if other else BSAT:
        row[key] = int(stats[key])


def block_counts(row):
    if row["mode"] == "kissat":
        return (row["clauses_learned"], row["block_attempts"], row["block_successes"],
                quality.removals(row)[0])
    return (row["Analyzed clauses"], row["Shrink attempts"], row["Shrink successes"],
            row["Shrink removed"])


def read(path, long=False):
    with gzip.open(path, "rt") as fp:
        rows = list(map(json.loads, fp))
    common = []
    for r in rows:
        rec = r.copy()
        keys = (KISSAT + quality.REFERENCE + quality.STAGES if r["mode"] == "kissat"
                else BSAT + quality.METRICS)
        if any(type(rec.get(k)) is not int or rec[k] < 0 for k in keys):
            raise ValueError("invalid diagnostic counters")
        if r["mode"] == "kissat":
            if not 0 <= quality.removals(r)[3] <= r["clauses_learned"]:
                raise ValueError("invalid reference residual")
        elif (r["Analyzed literals"] != r["Final literals"] + sum(quality.removals(r))
              or (r["mode"] in ("both-off", "initial-off") and r["startup_bve_calls"])):
            raise ValueError("invalid minimization or startup count")
        n, attempts, successes, removed = block_counts(r)
        capacity = r["block_capacity"]
        if (not n or not successes <= attempts <= capacity or not successes <= removed
                or removed + r.get("lower_blocked", 0) > capacity
                or (r["mode"] in ("skip", "both-off", "startup-skip") and r["periodic_bve_calls"])):
            raise ValueError("inconsistent block or elimination counts")
        for k in keys:
            del rec[k]
        common.append(rec)
    gap.validate(common, 0, jobs=schedule(long))
    return rows


def report(rows):
    print("input seed mode startup periodic eliminated width capacity/clause removed/clause success% removed% lower-blocked")
    for r in rows:
        n, attempts, successes, removed = block_counts(r)
        cap = r["block_capacity"]
        width = r.get("Final literals", r.get("literals_learned")) / n
        print(r["group"], r["seed"], r["mode"], r.get("startup_bve_calls", "-"),
              r.get("periodic_bve_calls", "-"), r["eliminated"], round(width, 2),
              round(cap/n, 2), round(removed/n, 2), round(100*successes/attempts, 2) if attempts else "-",
              round(100*removed/cap, 2) if cap else "-", r.get("lower_blocked", "-"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--collect", nargs=4, type=Path, metavar=("ROOT", "BSAT", "CHECKER", "KISSAT"))
    parser.add_argument("--long", action="store_true", help="Schur without BVE at 700,000 conflicts")
    args = parser.parse_args()
    if args.collect:
        gap.collect(args.archive, 0, *(p.resolve() for p in args.collect), jobs=schedule(args.long),
                    options=OPTIONS, force_factor=False, counters=counters, reference_counters=counters)
    report(read(args.archive, args.long))
