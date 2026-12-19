"""Audit study cells and estimate headroom from within-BSAT selection."""
from collections import defaultdict
import gzip
import json
import math
from pathlib import Path
import sys

from paired import pair, report, par2_reduction
from study import ROOT, schedule, design


def validated(stage, records, root=ROOT):
    plan = {tuple(sorted(k.items())) for k, _ in schedule(stage, root)}
    fields = tuple(k for k, _ in next(iter(plan)))
    by_limit = defaultdict(list)
    known = {}
    for row in records:
        key = tuple((k, row[k]) for k in fields)
        if key not in plan:
            raise ValueError(("duplicate or off plan", key))
        plan.remove(key)
        status, limit, cost = row["status"], row["seconds"], row["par2"]
        if status not in (0, 10, 20) or (status and known.setdefault(row["gbd"], status) != status):
            raise ValueError(("invalid verdict", key))
        if not (0 < cost <= limit if status else cost == 2*limit):
            raise ValueError(("invalid cost", key))
        if not math.isfinite(row["cpu"]) or row["cpu"] < 0 or row["rss_kib"] <= 0:
            raise ValueError(("invalid resources", key))
        by_limit[limit].append(row)
    if plan:
        raise ValueError(("missing cells", len(plan), next(iter(plan))))
    return {limit: pair(rows, "default") for limit, rows in sorted(by_limit.items())}


def selections(groups, modes):
    # A predictor cannot know which seed will be lucky. Keep both test
    # seeds out of training and use only the family ID at prediction time.
    arms = sorted(set(modes) - {"kissat"}, key=lambda m: (m != "default", m))
    cost = defaultdict(lambda: defaultdict(float))
    for (family, index, _), group in groups.items():
        for m in arms:
            cost[family, index][m] += group[m]["par2"]

    def best(keys):
        return min(arms, key=lambda m: sum(cost[k][m] for k in keys))

    fixed = best(list(cost))
    out = {}
    for test in cost:
        train = [k for k in cost if k != test]
        same = [k for k in train if k[0] == test[0]]
        global_pick = best(train)
        out[test] = {"loo-global": global_pick, "loo-family": best(same) if same else global_pick,
                     "oracle-formula": best([test])}
    selected = {}
    for key, group in groups.items():
        choices = dict(out[key[:2]])
        choices["oracle-run"] = min(arms, key=lambda m: group[m]["par2"])
        selected[key] = {**group, **{m: dict(group[p], selected=p) for m, p in choices.items()}}
    return fixed, selected, list(choices)


def analyze(stage, records):
    for limit, (groups, modes) in validated(stage, records).items():
        report(groups, modes, "default", f"{limit}s")
        if stage == "baseline" and limit == 3:
            fixed, selected, derived = selections(groups, modes)
            report(selected, derived, fixed, "Selection")
            arms = [m for m in modes if m != "kissat"]
            for m in arms:
                unique = [key for key, group in groups.items() if group[m]["status"] and
                          sum(bool(group[a]["status"]) for a in arms) == 1]
                if unique:
                    print(m, "exclusive", unique)
            print("family vs global %.2f%% [%.2f, %.2f]" %
                  par2_reduction(selected, "loo-family", "loo-global"))
        else:
            for m in modes:
                if m != "default":
                    print(m, "PAR-2 reduction %.2f%% [%.2f, %.2f]" %
                          par2_reduction(groups, m, "default"))


def records(paths):
    for path in paths:
        with (gzip.open if path.suffix == ".gz" else open)(path, "rt") as f:
            yield from map(json.loads, f)


if __name__ == "__main__":
    stage = sys.argv[1]
    paths = list(map(Path, sys.argv[2:])) or [ROOT/f"ai/results/study-{stage}.jsonl.gz"]
    analyze(stage, records(paths))
