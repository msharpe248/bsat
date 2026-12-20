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
OPTIONS["preserve"] = ["--accounting", "--preserve-wide-singletons"]
CAUSES = ("lower_cached", "lower_no_reason", "lower_level_absent", "lower_traversal")
DETAIL = (*CAUSES, "bve_skipped")
DECISIONS = ("lower_decision", "lower_auxiliary", "lower_represented",
             "lower_binary_edge", "lower_ternary_edge")
BSAT = ("block_capacity", "lower_blocked", "startup_bve_calls", "periodic_bve_calls")
KISSAT = ("block_capacity", "block_attempts", "block_successes")


def schedule(long=False, detail=False, transfer=False, timed=False, decisions=False, replay=False):
    if replay:
        for order, seed in enumerate((2125, 2126, 2127, 2128)):
            modes = ("preserve", "plain") if order % 2 == 0 else ("plain", "preserve")
            for pos, mode in enumerate(modes):
                yield dict(group="confirm", index=13, mode=mode, position=pos, host=0,
                           core=None, seed=seed, conflicts_limit=4_000_000)
        return
    if decisions:
        modes = ("plain", "forced", "repeat")
        for order, seed in enumerate((1, 2125, 2, 3, 4, 5)):
            for pos, mode in enumerate(modes if order % 2 == 0 else modes[::-1]):
                yield dict(group="refine", index=29, mode=mode, position=pos, host=0,
                           core=None, seed=seed, conflicts_limit=200000)
        return
    if timed:
        for seed in (1, 2125):
            modes = ("plain", "preserve") if seed == 1 else ("preserve", "plain")
            for pos, mode in enumerate(modes):
                yield dict(group="confirm", index=13, mode=mode, position=pos, host=3,
                           core=None, seed=seed, limit=120)
        return
    if transfer:
        # First input in each non-Schur family solved by both earlier timed controls.
        for order, index in enumerate((0, 12, 18, 24, 30, 42, 60, 66, 78, 90, 96, 108, 126, 132)):
            modes = ("plain", "preserve")
            for pos, mode in enumerate(modes if order % 2 == 0 else modes[::-1]):
                yield dict(group="baseline", index=index, mode=mode, position=pos, host=0,
                           core=None, seed=211, conflicts_limit=200000)
        return
    if detail:
        cases = (*gap.CASES[:2], *(("baseline", i) for i in range(120, 126)))
        for group, index in cases:
            seeds = (1, 2125) if group == "baseline" else (1, 2125, 2, 3, 4, 5)
            modes = ("repeat",) if group == "refine" else ("plain", "preserve", "both-off")
            for order, seed in enumerate(seeds):
                for pos, mode in enumerate(modes if order % 2 == 0 else modes[::-1]):
                    yield dict(group=group, index=index, mode=mode, position=pos, host=0,
                               core=None, seed=seed, conflicts_limit=200000)
        return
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


def detailed_counters(row, stats):
    # The baseline pack normally uses timed runs without accounting.
    for key in quality.METRICS + BSAT + DETAIL:
        row[key] = int(stats[key])


def decision_counters(row, stats):
    detailed_counters(row, stats)
    for key in (*DECISIONS, "auxiliary_decisions"):
        row[key] = int(stats[key])


def block_counts(row):
    if row["mode"] == "kissat":
        return (row["clauses_learned"], row["block_attempts"], row["block_successes"],
                quality.removals(row)[0])
    return (row["Analyzed clauses"], row["Shrink attempts"], row["Shrink successes"],
            row["Shrink removed"])


def read(path, long=False, detail=False, transfer=False, timed=False, decisions=False, replay=False):
    with gzip.open(path, "rt") as fp:
        rows = list(map(json.loads, fp))
    common = []
    for r in rows:
        rec = r.copy()
        keys = (KISSAT + quality.REFERENCE + quality.STAGES if r["mode"] == "kissat"
                else BSAT + quality.METRICS)
        if decisions:
            keys += (*DECISIONS, "auxiliary_decisions")
        if detail or transfer or decisions:
            keys += DETAIL
        if any(type(rec.get(k)) is not int or rec[k] < 0 for k in keys):
            raise ValueError("invalid diagnostic counters")
        if (detail or transfer or decisions) and (sum(r[k] for k in CAUSES) != r["lower_blocked"]
                       or (r["mode"] != "preserve" and r["bve_skipped"])):
            raise ValueError("inconsistent rejection counters")
        if decisions and (r["auxiliary_decisions"] > r["decisions"] or any(r[k] > r["lower_no_reason"] for k in DECISIONS)
                          or r["lower_binary_edge"] + r["lower_ternary_edge"] > r["lower_no_reason"]):
            raise ValueError("invalid decision counters")
        if r["mode"] == "kissat":
            if not 0 <= quality.removals(r)[3] <= r["clauses_learned"]:
                raise ValueError("invalid reference residual")
        elif (r["Analyzed literals"] != r["Final literals"] + sum(quality.removals(r))
              or (r["mode"] in ("both-off", "initial-off") and r["startup_bve_calls"])):
            raise ValueError("invalid minimization or startup count")
        n, attempts, successes, removed = block_counts(r)
        capacity = r["block_capacity"]
        if ((not n and not r["status"]) or not successes <= attempts <= capacity or not successes <= removed
                or removed + r.get("lower_blocked", 0) > capacity
                or (r["mode"] in ("skip", "both-off", "startup-skip") and r["periodic_bve_calls"])):
            raise ValueError("inconsistent block or elimination counts")
        for k in keys:
            del rec[k]
        common.append(rec)
    gap.validate(common, 3 if timed else 0, jobs=schedule(long, detail, transfer, timed, decisions, replay))
    return rows


def report(rows):
    if rows and (rows[0].get("conflicts_limit") == 4_000_000 or rows[0].get("limit") == 120):
        print("seed mode verdict conflicts seconds proof-bytes check-seconds mean-width")
        for r in rows:
            n = r["Analyzed clauses"]
            verdict = {0: "UNKNOWN", 10: "SAT", 20: "UNSAT"}[r["status"]]
            print(r["seed"], r["mode"], verdict, r["conflicts"], r["seconds"], r["size"],
                  r.get("check_seconds", "-"), round(r["Final literals"] / n, 2) if n else "-")
        return
    if rows and "lower_decision" in rows[0]:
        print("seed mode decisions auxiliary-decisions blocked no-reason", *DECISIONS)
        for r in rows:
            print(r["seed"], r["mode"], r["decisions"], r["auxiliary_decisions"], r["lower_blocked"], r["lower_no_reason"],
                  *(r[k] for k in DECISIONS))
        return
    if rows and "lower_cached" in rows[0]:
        print("pack index seed mode status eliminated skipped width", *CAUSES)
        for r in rows:
            n = r["Analyzed clauses"]
            print(r["group"], r["index"], r["seed"], r["mode"], r["status"], r["eliminated"],
                  r["bve_skipped"], round(r["Final literals"]/n, 3) if n else "-", *(r[k] for k in CAUSES))
        return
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
    panel = parser.add_mutually_exclusive_group()
    panel.add_argument("--detail", action="store_true", help="Lower antecedents and selective BVE")
    panel.add_argument("--long", action="store_true", help="Schur without BVE at 700,000 conflicts")
    panel.add_argument("--transfer", action="store_true", help="Previously solved competition controls")
    panel.add_argument("--timed", action="store_true", help="Schur 13 at 120 seconds")
    panel.add_argument("--decisions", action="store_true", help="Logistics dependency diagnostics")
    panel.add_argument("--replay", action="store_true", help="Schur 13 at four million conflicts")
    args = parser.parse_args()
    selection = {key: value for key, value in vars(args).items() if value is True}
    if args.collect:
        collect_counts = detailed_counters if args.detail or args.transfer else counters
        if args.decisions:
            collect_counts = decision_counters
        gap.collect(args.archive, 3 if args.timed else 0, *(p.resolve() for p in args.collect),
                    jobs=schedule(**selection), options=OPTIONS, force_factor=False,
                    counters=collect_counts, reference_counters=counters)
    report(read(args.archive, **selection))
