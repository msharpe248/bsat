"""Check the full matched matrix and report trial and distinct formula counts."""
import csv
from pathlib import Path
from statistics import mean
import sys

from competition import TEST
from general_corpus import HOLDOUT
from general_eval import MODES
from paired import pair, par2_reduction


def read(path):
    with path.open() as fp:
        for row in csv.DictReader(fp):
            for key in ("status", "expected", "index", "seed", "rss_kib", "scored", "phase", "order", "ranked"):
                row[key] = int(row[key])
            for key in ("par2", "cpu"):
                row[key] = float(row[key])
            if row["status"] and row["status"] != row["expected"]:
                raise ValueError(row)
            yield row


def matrix(rows):
    grouped, modes = pair(rows, "default")
    cases = {(f, i) for f, indices in TEST.items() for i in indices}
    cases.update((f, i) for f in HOLDOUT for i in range(40000, 40040))
    if set(grouped) != {(*key, seed) for key in cases for seed in (1, 13)} or set(modes) != set(MODES):
        raise ValueError("unexpected trial matrix")
    for group in grouped.values():
        if len({r["expected"] for r in group.values()}) != 1:
            raise ValueError("inconsistent labels")
    return grouped


def report(grouped, title):
    print(title, len(grouped), "trials per mode")
    print("mode solved formulas sat unsat meanPAR2 maxMiB scored active inference% active% gain loss vsDefault% [95% CI]")
    for name in MODES:
        rows = [g[name] for g in grouped.values()]
        solved = [r for r in rows if r["status"]]
        active = [r for r in solved if r["phase"] or r["order"] or r["ranked"]]

        def share(group):
            cpu = sum(r["cpu"] for r in group)
            return round(100*sum(float(r["advice"]) for r in group)/cpu, 3) if cpu else "-"

        gain = sum(bool(g[name]["status"]) and not g["default"]["status"] for g in grouped.values())
        loss = sum(bool(g["default"]["status"]) and not g[name]["status"] for g in grouped.values())
        interval = [round(x, 2) for x in par2_reduction(grouped, name, "default")] if name != "default" else []
        print(name, len(solved), len({(r["family"], r["index"]) for r in solved}),
              sum(r["status"] == 10 for r in rows), sum(r["status"] == 20 for r in rows),
              round(mean(r["par2"] for r in rows), 5), round(max(r["rss_kib"] for r in rows)/1024, 2),
              sum(r["scored"] > 0 for r in solved), len(active), share(solved), share(active), gain, loss, interval)
    for label in (10, 20, 0):
        groups = [g for g in grouped.values() if g["default"]["expected"] == label]
        if groups:
            print(label, len(groups), "PAR2", [round(mean(g[m]["par2"] for g in groups), 5) for m in MODES])


if __name__ == "__main__":
    grouped = matrix(read(Path(sys.argv[1])))
    for families, title in ((TEST, "competition"), (HOLDOUT, "generated")):
        report({k: g for k, g in grouped.items() if k[0] in families}, title)
