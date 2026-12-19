"""Validate exact case, seed, mode and host coverage before comparing heap variants."""
import argparse
from pathlib import Path

from competition import TEST
from general_eval import HEAP_MODES, HEAP_SEEDS
from heap_check import DELAY, RESTART, FINAL, keys
from horizon_check import LIMIT
from paired import par2_reduction
from horizon_report import load_matrix, report, save

EXPERIMENTS = {"heap-delay": DELAY, "heap-restart": RESTART,
               "heap-check": FINAL, "competition": HEAP_MODES}


def load(paths, experiment):
    modes = EXPERIMENTS[experiment]
    if experiment == "competition":
        expected = {(f, i, s) for f, indices in TEST.items() for i in indices for s in HEAP_SEEDS}
        return load_matrix(paths, True, modes, expected)
    hosts = ("ai01", "ai02") if experiment == "heap-check" else ("ai01",)
    cases = {(f, i, s): h for h in hosts for f, i in keys(h, experiment) for s in (1, 13)}
    groups = load_matrix(paths, False, modes, set(cases), cases)
    for key, group in groups.items():
        for mode, row in group.items():
            work = int(row["propagations"])+5*int(row["decisions"])+20*int(row["conflicts"])
            if work != int(row["work"]) or int(row["conflicts"]) > LIMIT:
                raise ValueError((key, mode, "invalid work or conflict count"))
            if mode == "heap-policy" and sum(int(row[k]) for k in ("keep", "queue", "burst")) > 1:
                raise ValueError((key, "multiple departures"))
        if experiment == "heap-check":
            fixed, policy = group["horizon-heap"], group["heap-policy"]
            columns = ("status", "work", "decisions", "conflicts", "restarts")
            if not int(fixed["heap"]) and any(fixed[k] != group["default"][k] for k in columns):
                raise ValueError((key, "diverged before the switch"))
            if not any(int(policy[a]) for a in ("keep", "queue", "burst")):
                if any(fixed[k] != policy[k] for k in columns):
                    raise ValueError((key, "diverged without intervention"))
    return groups


def comparison(groups, base, mode):
    wins = losses = 0
    for g in groups.values():
        wins += bool(g[mode]["status"]) and not g[base]["status"]
        losses += not g[mode]["status"] and bool(g[base]["status"])
    print(mode, "vs", base, "gains/losses", wins, losses)


def timed_breakdown(groups):
    for seed in HEAP_SEEDS:
        subset = [g for k, g in groups.items() if k[2] == seed]
        print("seed", seed, [sum(bool(g[m]["status"]) for g in subset) for m in HEAP_MODES])
    for mode, reference in (("horizon-heap", "kissat"), ("heap-policy", "horizon-heap")):
        delta = par2_reduction(groups, mode, reference)
        print(mode, "PAR2 reduction vs", reference, "95% interval", [round(n, 3) for n in delta])
    for mode in HEAP_MODES:
        solved = [g[mode] for g in groups.values() if g[mode]["status"]]
        print(mode, "total seconds on solves", round(sum(r["par2"] for r in solved), 3))
        if mode != "kissat":
            comparison(groups, "kissat", mode)


def profile(groups, modes):
    for mode in modes:
        totals = {k: sum(int(g[mode][k]) for g in groups.values()) for k in
                  ("work", "conflicts", "decisions", "propagations", "restarts", "learned_literals")}
        n = totals["conflicts"]
        print(mode, "work", totals["work"], "conflicts", n, "decisions, props, restarts, literals per conflict",
              [round(totals[k]/n, 4) for k in ("decisions", "propagations", "restarts", "learned_literals")])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("experiment", choices=EXPERIMENTS)
    parser.add_argument("paths", nargs="+", type=Path)
    parser.add_argument("--save", type=Path)
    cfg = parser.parse_args()
    groups = load(cfg.paths, cfg.experiment)
    if cfg.save:
        save(groups, cfg.save)
    timed = cfg.experiment == "competition"
    modes = EXPERIMENTS[cfg.experiment]
    report(groups, timed, modes)
    if timed:
        timed_breakdown(groups)
    else:
        profile(groups, modes)
    comparison(groups, "horizon-heap", "heap@0")
    if "heap-policy" in modes:
        comparison(groups, "horizon-heap", "heap-policy")
    if cfg.experiment == "heap-restart":
        for mode in ("heap@0-reset", "horizon-heap-reset"):
            comparison(groups, "default-reset", mode)
