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


def audit(path):
    expected = {(f, i, seed): "local" for f, i in KEYS for seed in (1, 13)}
    groups = load_matrix([path], False, MODES, set(expected), expected, limit=LIMIT)
    changed = wins = losses = 0
    for key, group in groups.items():
        fixed, policy = group["horizon-heap"], group["stall"]
        for row in group.values():
            cost = int(row["propagations"])+5*int(row["decisions"])+20*int(row["conflicts"])
            if int(row["conflicts"]) > LIMIT or int(row["work"]) != cost:
                raise ValueError((key, "work"))
        departures = sum(int(policy[a]) for a in ("keep", "queue", "burst"))
        if departures > 1 or (departures and int(policy["conflicts"]) < FIRST+SPAN):
            raise ValueError((key, "unexpected intervention"))
        if not departures and any(fixed[k] != policy[k] for k in ("status", "conflicts", "work", *EXTRA)):
            raise ValueError((key, "diverged without intervention"))
        changed += departures
        wins += bool(policy["status"]) and not fixed["status"]
        losses += bool(fixed["status"]) and not policy["status"]
    report(groups, False, MODES)
    print("stall vs fixed, changed", changed, "gains", wins, "losses", losses)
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
