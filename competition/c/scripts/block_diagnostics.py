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


def timed_host(timed):
    return {"ai01": 1, "ai02": 2}.get(timed, 3 if timed else 0)


def schedule(long=False, detail=False, transfer=False, timed=False, decisions=False,
             replay=False, schur=False, confirm121=False):
    if schur or confirm121:
        cases = ((121, seed) for seed in range(2127, 2130)) if confirm121 else (
            (index, 2126) for index in range(120, 126))
        for order, (index, seed) in enumerate(cases):
            modes = ("plain", "preserve") if order % 2 == 0 else ("preserve", "plain")
            for pos, mode in enumerate(modes):
                yield dict(group="baseline", index=index, mode=mode, position=pos, host=0,
                           core=None, seed=seed, conflicts_limit=4_000_000)
        return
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
        host = timed_host(timed)
        if host in (1, 2):
            # Match cases across hosts and exchange cores within each pair.
            for pair, seed in enumerate((2127, 2129, 2130, 2131)):
                for pos, mode in enumerate(("plain", "preserve")):
                    core = 2 * pair + (pos ^ (pair % 2) ^ (host - 1))
                    yield dict(group="confirm", index=13, mode=mode, position=pos, host=host,
                               core=core, seed=seed, limit=120)
            return
        seeds = (2126, 2127) if timed == "followup" else (1, 2125)
        for order, seed in enumerate(seeds):
            modes = ("plain", "preserve") if order == 0 else ("preserve", "plain")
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


def read(path, long=False, detail=False, transfer=False, timed=False, decisions=False,
         replay=False, schur=False, confirm121=False):
    with gzip.open(path, "rt") as fp:
        rows = list(map(json.loads, fp))
    detailed = detail or transfer or decisions or schur or confirm121
    common = []
    for r in rows:
        rec = r.copy()
        keys = (KISSAT + quality.REFERENCE + quality.STAGES if r["mode"] == "kissat"
                else BSAT + quality.METRICS)
        if decisions:
            keys += (*DECISIONS, "auxiliary_decisions")
        if detailed:
            keys += DETAIL
        if any(type(rec.get(k)) is not int or rec[k] < 0 for k in keys):
            raise ValueError("invalid diagnostic counters")
        if detailed and (sum(r[k] for k in CAUSES) != r["lower_blocked"]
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
    jobs = schedule(long=long, detail=detail, transfer=transfer, timed=timed,
                    decisions=decisions, replay=replay, schur=schur, confirm121=confirm121)
    gap.validate(common, timed_host(timed), jobs=jobs)
    return rows


def paired_outcomes(rows):
    """Count verified verdicts per matched input/seed, keeping double caps separate."""
    pairs = {}
    for r in rows:
        key = r["group"], r["index"], r["seed"]
        modes = pairs.setdefault(key, {})
        if r["mode"] in modes:
            raise ValueError(("duplicate mode", key))
        modes[r["mode"]] = r["status"]
    totals = {"both": 0, "plain-only": 0, "preserve-only": 0, "neither": 0}
    for key, modes in pairs.items():
        if set(modes) != {"plain", "preserve"}:
            raise ValueError(("incomplete pair", key))
        if modes["plain"] and modes["preserve"]:
            totals["both"] += 1
        elif modes["plain"]:
            totals["plain-only"] += 1
        elif modes["preserve"]:
            totals["preserve-only"] += 1
        else:
            totals["neither"] += 1
    return totals


def report(rows):
    if rows and (rows[0].get("conflicts_limit") == 4_000_000 or rows[0].get("limit") == 120):
        print("pack index seed mode verdict conflicts seconds proof-bytes check-seconds mean-width")
        for r in rows:
            n = r["Analyzed clauses"]
            verdict = {0: "UNKNOWN", 10: "SAT", 20: "UNSAT"}[r["status"]]
            print(r["group"], r["index"], r["seed"], r["mode"], verdict, r["conflicts"], r["seconds"], r["size"],
                  r.get("check_seconds", "-"), round(r["Final literals"] / n, 2) if n else "-")
        print("paired solves", *(f"{k}={v}" for k, v in paired_outcomes(rows).items()))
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
    panel.add_argument("--timed-followup", action="store_const", dest="timed", const="followup",
                       help="Schur 13 at 120 seconds on seeds 2126 and 2127")
    panel.add_argument("--linux", dest="timed", choices=("ai01", "ai02"),
                       help="Matched Schur 13 panel pinned to Linux CPUs 0–7")
    panel.add_argument("--decisions", action="store_true", help="Logistics dependency diagnostics")
    panel.add_argument("--replay", action="store_true", help="Schur 13 at four million conflicts")
    panel.add_argument("--schur", action="store_true", help="Schur baseline 120–125 at four million conflicts")
    panel.add_argument("--confirm121", action="store_true", help="Schur 121 on three fresh seeds")
    args = parser.parse_args()
    selection = {key: value for key, value in vars(args).items()
                 if key not in ("archive", "collect") and value}
    if args.collect:
        detailed = args.detail or args.transfer or args.schur or args.confirm121
        collect_counts = detailed_counters if detailed else counters
        if args.decisions:
            collect_counts = decision_counters
        gap.collect(args.archive, timed_host(args.timed), *(p.resolve() for p in args.collect),
                    jobs=schedule(**selection), options=OPTIONS, force_factor=False,
                    counters=collect_counts, reference_counters=counters)
    report(read(args.archive, **selection))
