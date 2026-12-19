"""Audit, merge and summarize the two different horizon experiments."""
import csv
from collections import defaultdict
import math
from pathlib import Path
from statistics import mean
import sys

from competition import TEST
from general_eval import HORIZON_MODES
from horizon_check import ACTIONS, LIMIT, MODES, TEST_FAMILIES
from paired import par2_reduction


def load(paths, timed):
    modes = HORIZON_MODES if timed else MODES
    expected = ({(f, i, 1) for f, indices in TEST.items() for i in indices} if timed else
                {(f, i, s) for f in TEST_FAMILIES for i in range(10000, 10080) for s in (1, 13)})
    return load_matrix(paths, timed, modes, expected)


def load_matrix(paths, timed, modes, expected, hosts=None, limit=LIMIT):
    groups, answers = defaultdict(dict), {}
    for path in paths:
        with Path(path).open() as fp:
            for row in csv.DictReader(fp):
                key = row["family"], int(row["index"]), int(row["seed"])
                mode = row["mode"]
                status = int(row["status"])
                if mode in groups[key] or status not in (0, 10, 20):
                    raise ValueError((key, mode, status))
                if status and answers.setdefault(key[:2], status) != status:
                    raise ValueError((key, "disagreeing answers"))
                if timed:
                    row["par2"] = float(row["par2"])
                    if not 0 < row["par2"] <= 8 or (not status and row["par2"] != 8):
                        raise ValueError((key, "expected four second benchmark"))
                    if status and status != int(row["expected"]):
                        raise ValueError((key, status))
                else:
                    host = hosts.get(key) if hosts is not None else ("ai02" if key[1] % 2 else "ai01")
                    if row["host"] != host:
                        raise ValueError((key, "wrong host"))
                    if not status and int(row["conflicts"]) < limit:
                        raise ValueError((key, "premature stop"))
                row["status"] = status
                if not all(math.isfinite(float(row[k] or 0)) and float(row[k] or 0) >= 0
                           for k in ("cpu", "advice", *ACTIONS)):
                    raise ValueError((key, "invalid measurement"))
                groups[key][mode] = row
    if set(groups) != expected or any(set(g) != set(modes) for g in groups.values()):
        raise ValueError("incomplete or unexpected trial matrix")
    return dict(sorted(groups.items()))


def save(groups, path):
    rows = [g[m] for g in groups.values() for m in sorted(g)]
    with Path(path).open("x", newline="") as fp:
        writer = csv.DictWriter(fp, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def report(groups, timed, modes=None):
    if modes is None:
        modes = HORIZON_MODES if timed else MODES
    print("Timed" if timed else "Fixed conflicts", len(groups), "per mode")
    for mode in modes:
        rows = [g[mode] for g in groups.values()]
        solved = [r for r in rows if r["status"]]
        counts = [sum(int(r[a] or 0) for r in rows) for a in ACTIONS]
        reached = [r for r in rows if sum(int(r[a] or 0) for a in ACTIONS)]
        default_action = "heap" if mode in ("heap-policy", "stall", "horizon-heap") else "keep"
        active = [r for r in reached if sum(int(r[a]) for a in ACTIONS if a != default_action)]
        wins = sum(bool(g[mode]["status"]) and not g["default"]["status"] for g in groups.values())
        losses = sum(bool(g["default"]["status"]) and not g[mode]["status"] for g in groups.values())
        overhead = 100*sum(float(r["advice"]) for r in reached)/sum(float(r["cpu"]) for r in reached) if reached else 0
        print(mode, len(solved), "SAT", sum(r["status"] == 10 for r in solved),
              "UNSAT", sum(r["status"] == 20 for r in solved), "unique",
              len({(r["family"], r["index"]) for r in solved}), "gains/losses", wins, losses,
              "counts", counts, "reached/active", len(reached), len(active), "CPU%", round(overhead, 4))
        if timed:
            print("PAR2", round(mean(r["par2"] for r in rows), 5), "peak MiB",
                  round(max(int(r["rss_kib"]) for r in rows)/1024, 1))
            if mode != "default":
                print("PAR2 reduction vs default, 95% interval",
                      [round(n, 3) for n in par2_reduction(groups, mode, "default")])
    for f in (TEST if timed else TEST_FAMILIES):
        block = [g for k, g in groups.items() if k[0] == f]
        print(f, [sum(bool(g[m]["status"]) for g in block) for m in modes])


if __name__ == "__main__":
    for timed, paths in [(False, sys.argv[2:]), (True, sys.argv[1:2])]:
        report(load(paths, timed), timed)
