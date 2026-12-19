"""Merge only fully verified studies. Preserve raw timing and identity fields."""
import gzip
import json
from pathlib import Path
import sys

from study import ROOT, schedule
from study_report import records, validated


def save(stage, paths):
    rows = list(records(paths))
    validated(stage, rows)
    order = {(k["index"], k["seconds"], k["seed"], k["mode"]): i
             for i, (k, _) in enumerate(schedule(stage))}
    rows.sort(key=lambda r: order[r["index"], r["seconds"], r["seed"], r["mode"]])
    output = ROOT/f"ai/results/study-{stage}.jsonl.gz"
    with output.open("xb") as f, gzip.GzipFile(fileobj=f, mode="wb", mtime=0) as sink:
        for row in rows:
            sink.write((json.dumps(row, sort_keys=True, separators=(",", ":"))+"\n").encode())
    print(output.name, len(rows), "observations")


if __name__ == "__main__":
    save(sys.argv[1], list(map(Path, sys.argv[2:])))
