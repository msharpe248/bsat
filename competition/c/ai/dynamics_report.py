"""Summarize the independent, conflict-limited search experiments."""
import argparse
import csv
import json
from pathlib import Path

from dynamics import MODES


def summarize(rows):
    fields = ["formulas", "sat", "unsat", "gains", "losses", "cpu_seconds",
              "propagations", "phase_changes", "extended", "updates"]
    for family in sorted({r["family"] for r in rows}):
        group = [r["runs"] for r in rows if r["family"] == family]
        for mode in MODES:
            trials = [g[mode] for g in group]
            values = [len(group), sum(r["status"] == 10 for r in trials),
                      sum(r["status"] == 20 for r in trials),
                      sum(bool(g[mode]["status"]) and not g["base"]["status"] for g in group),
                      sum(bool(g["base"]["status"]) and not g[mode]["status"] for g in group),
                      round(sum(r["cpu"] for r in trials), 6),
                      sum(int(r["counts"]["Propagations"]) for r in trials),
                      *(sum(r[k] for r in trials) for k in ("changes", "walks", "updates"))]
            yield dict(family=family, mode=mode, **dict(zip(fields, values)))


def report(paths, start):
    for parity, path in enumerate(paths):
        rows = list(map(json.loads, path.read_text().splitlines()))
        expected = {(f, i) for i in range(start+parity, start+64, 2)
                    for f in ("uniform", "planted", "queens", "coloring")}
        if len(rows) != len(expected) or {(r["family"], r["index"]) for r in rows} != expected:
            raise ValueError(f"wrong experiment or incomplete input {path}")
        for row in summarize(rows):
            yield dict(host=f"ai0{parity+1}", **row)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("logs", nargs=2, type=Path, help="ai01 followed by ai02")
    parser.add_argument("--start", type=int, default=464)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    data = list(report(args.logs, args.start))
    with args.out.open("w") as fp:
        writer = csv.DictWriter(fp, data[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(data)
