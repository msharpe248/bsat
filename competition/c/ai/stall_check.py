"""Fixed-conflict evaluation on new generated formulas and unseen families."""
import argparse
import csv
from functools import partial
import multiprocessing
from pathlib import Path

from heap_check import EXTRA
from horizon_check import check, FIELDS, FIRST, SPAN, TEST_FAMILIES
from horizon_report import load_matrix, report

MODES = ("default", "horizon-heap", "stall")
LIMIT = FIRST + 9*SPAN
KEYS = [(f, i) for i in range(23000, 23080) for f in TEST_FAMILIES]


def evaluate(path, checker, jobs):
    worker = partial(check, modes=MODES, details=True, limit=LIMIT, checker=checker)
    with multiprocessing.Pool(jobs) as pool, path.open("x") as fp:
        writer = csv.DictWriter(fp, fieldnames=FIELDS+EXTRA, lineterminator="\n")
        writer.writeheader()
        for i, rows in enumerate(pool.imap(worker, KEYS), 1):
            writer.writerows(dict(host="local", **r) for r in rows)
            if i % 20 == 0:
                fp.flush()
                print(i, "of", len(KEYS), flush=True)


def load_generated(path):
    expected = {(f, i, seed): "local" for f, i in KEYS for seed in (1, 13)}
    return load_matrix([path], False, MODES, set(expected), expected, limit=LIMIT)


def audit(path):
    groups = load_generated(path)
    changed = wins = losses = 0
    breakdown = {a: [0, 0, 0, 0] for a in ("keep", "queue", "burst")}
    for key, group in groups.items():
        fixed, policy = group["horizon-heap"], group["stall"]
        for row in group.values():
            cost = int(row["propagations"])+5*int(row["decisions"])+20*int(row["conflicts"])
            if int(row["conflicts"]) > LIMIT or int(row["work"]) != cost:
                raise ValueError((key, "work"))
        if any(int(fixed[a]) for a in breakdown) or any(int(policy[a]) not in (0, 1) for a in breakdown):
            raise ValueError((key, "invalid action count"))
        departures = sum(int(policy[a]) for a in breakdown)
        if departures > 1 or (departures and int(policy["conflicts"]) < FIRST+SPAN):
            raise ValueError((key, "unexpected intervention"))
        if not departures and any(fixed[k] != policy[k] for k in ("status", "conflicts", "work", *EXTRA)):
            raise ValueError((key, "diverged without intervention"))
        changed += departures
        if departures:
            action = next(a for a in breakdown if int(policy[a]))
            delta = bool(policy["status"])-bool(fixed["status"])
            wins += delta > 0
            losses += delta < 0
            record = breakdown[action]
            record[0] += 1
            record[1] += delta > 0
            record[2] += delta < 0
            record[3] += int(policy["work"])-int(fixed["work"])
    report(groups, False, MODES)
    print("stall vs fixed, changed", changed, "gains", wins, "losses", losses)
    for action, values in breakdown.items():
        print(action, "runs, gains, losses, work delta", *values)
    for mode in MODES:
        covered = {k[:2] for k, g in groups.items() if g[mode]["status"]}
        both = sum(all(groups[(*key, seed)][mode]["status"] for seed in (1, 13)) for key in covered)
        print(mode, "both seeds", both, "one seed", len(covered)-both)
    print("work", [sum(int(g[m]["work"]) for g in groups.values()) for m in MODES])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    parser.add_argument("--checker", type=Path, help="generate a new file with drat-trim proof checks")
    parser.add_argument("--jobs", type=int, default=8)
    args = parser.parse_args()
    if args.checker:
        evaluate(args.path, args.checker.resolve(), args.jobs)
    audit(args.path)
