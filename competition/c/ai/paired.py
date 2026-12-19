"""Compare matched solver runs. Unmatched observations are errors, never wins."""
import argparse
import csv
from collections import defaultdict
import json
import math
import random
from pathlib import Path
from statistics import mean


def pair(rows, reference="competition"):
    grouped = defaultdict(dict)
    answers = {}
    for row in rows:
        formula = row["family"], row["index"]
        key = (*formula, row["seed"])
        mode, status, cost = row["mode"], row["status"], row["par2"]
        if status not in (0, 10, 20) or not math.isfinite(cost) or cost <= 0:
            raise ValueError(f"invalid observation for {key} {mode}")
        if status and answers.setdefault(formula, status) != status:
            raise ValueError(f"contradictory answers for {formula}")
        if mode in grouped[key]:
            raise ValueError(f"duplicate observation for {key} {mode}")
        grouped[key][mode] = row
    modes = sorted({mode for group in grouped.values() for mode in group})
    if reference not in modes:
        raise ValueError(f"missing reference {reference}")
    for key, group in grouped.items():
        if len(group) != len(modes):
            raise ValueError(f"missing observations for {key}: {set(modes)-group.keys()}")
    return dict(sorted(grouped.items())), modes


def summary(grouped, modes, reference="competition"):
    for mode in modes:
        wins = losses = solved = 0
        per_formula = defaultdict(int)
        for (family, index, _), group in grouped.items():
            ok = bool(group[mode]["status"])
            change = ok - bool(group[reference]["status"])
            solved += ok
            wins += change > 0
            losses += change < 0
            per_formula[family, index] += change
        yield dict(mode=mode, solved=solved, runs=len(grouped),
                   par2=mean(g[mode]["par2"] for g in grouped.values()),
                   gains=wins, losses=losses,
                   improved=sum(v > 0 for v in per_formula.values()),
                   regressed=sum(v < 0 for v in per_formula.values()))


def by_family(grouped):
    families = defaultdict(dict)
    for key, group in grouped.items():
        families[key[0]][key] = group
    return families


def par2_reduction(grouped, mode, reference):
    return paired_reduction(grouped, mode, reference, "par2")


def paired_reduction(grouped, mode, reference, field):
    """Resample formulas within each family, keeping seeds and modes paired."""
    totals = defaultdict(dict)
    for (family, index, _), group in grouped.items():
        pair_cost = totals[family].setdefault(index, [0., 0.])
        pair_cost[0] += group[mode][field]
        pair_cost[1] += group[reference][field]
    families = [list(block.values()) for block in totals.values()]

    def reduction(sample):
        trial, base = map(sum, zip(*sample))
        return 100 * (1 - trial/base)

    rng = random.Random(142)
    observed = reduction(point for block in families for point in block)
    draws = sorted(reduction(point for block in families
                             for point in rng.choices(block, k=len(block))) for _ in range(10000))
    return observed, draws[249], draws[9749]


def report(grouped, modes, reference, title):
    print(f"{title} ({len(grouped)} pairs, gains and losses relative to {reference})")
    for row in summary(grouped, modes, reference):
        print("{mode:16s} {solved:3d}/{runs} PAR-2 {par2:8.4f} "
              "runs +{gains} -{losses} formulas +{improved} -{regressed}".format(**row))


def save_csv(path, grouped, modes):
    routed = [m for m in modes if any(g[m].get("selected") for g in grouped.values())]
    with path.open("w") as fp:
        output = csv.writer(fp, lineterminator="\n")
        output.writerow(["family", "index", "seed", "verified", *modes,
                         *(m + "-selected" for m in routed)])
        for key, group in grouped.items():
            status = max(r["status"] for r in group.values())
            output.writerow([*key, {10: "SAT", 20: "UNSAT", 0: ""}[status],
                             *(f'{group[m]["par2"]:.6f}' if group[m]["status"] else "timeout"
                               for m in modes),
                             *(group[m]["selected"] for m in routed)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("logs", nargs="+", type=Path)
    parser.add_argument("--reference", default="competition")
    parser.add_argument("--by-family", action="store_true", help="also report each family separately")
    parser.add_argument("--interval", metavar="MODE", help="paired bootstrap for relative PAR-2 reduction")
    parser.add_argument("--csv", type=Path)
    parser.add_argument("--expected", type=int, help="number of formula/seed pairs")
    args = parser.parse_args()
    rows = [json.loads(line) for p in args.logs for line in p.read_text().splitlines()]
    grouped, modes = pair(rows, args.reference)
    if args.expected is not None and len(grouped) != args.expected:
        parser.error(f"found {len(grouped)} pairs, expected {args.expected}")
    if args.interval and args.interval not in modes:
        parser.error(f"unknown mode {args.interval}")
    report(grouped, modes, args.reference, "Overall")
    if args.interval:
        pct, lo, hi = par2_reduction(grouped, args.interval, args.reference)
        print(f"{args.interval} PAR-2 reduction vs {args.reference} {pct:.2f}% "
              f"(95% bootstrap interval {lo:.2f}% to {hi:.2f}%)")
    if args.by_family:
        for family, subset in by_family(grouped).items():
            report(subset, modes, args.reference, family)
    if args.csv:
        save_csv(args.csv, grouped, modes)
