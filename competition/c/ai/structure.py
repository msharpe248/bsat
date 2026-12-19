"""Inspect the input shapes behind archived Kissat-only solves, without search."""
import argparse
import csv
import lzma
from pathlib import Path

from competition import TRAIN, TEST, inputs
from validate import parse_cnf


def project(n, clauses):
    """Unit propagation on private copies for a structural diagnostic."""
    values = {}
    visits = 0
    while True:
        kept = []
        before = len(values)
        for c in clauses:
            if any(values.get(abs(x)) == (x > 0) for x in c):
                continue
            visits += len(c)
            if visits > 32000000:
                return len(values), None, "projection limit"
            row = [x for x in c if abs(x) not in values]
            if not row:
                return len(values), None, "root conflict"
            if len(row) == 1:
                values[abs(row[0])] = row[0] > 0
            else:
                kept.append(row)
        clauses = kept
        if len(values) == before:
            return len(values), kept, None


def inspect(n, clauses):
    shape = dict(variables=n, clauses=len(clauses), units=sum(len(c) == 1 for c in clauses),
                 fixed=None, positive=None, overlaps=None, wider_mixed=None, blocker=None)
    if n > 350000 or sum(len(c)+1 for c in clauses) > 3500000:
        shape["blocker"] = "input limit"
        return shape
    fixed, rows, reason = project(n, clauses)
    shape.update(fixed=fixed, blocker=reason)
    if reason:
        return shape
    seen = set()
    positive = overlaps = mixed = 0
    for row in rows:
        pos = sum(x > 0 for x in row)
        if pos == len(row):
            positive += 1
            overlaps += int(any(x in seen for x in row))
            seen.update(row)
        elif pos > 1:
            mixed += 1
    if not positive:
        reason = "no choice rows"
    elif positive > 8192 or any(len(c) > 128 for c in rows):
        reason = "row limit"
    elif overlaps:
        reason = "overlapping rows"
    elif mixed:
        reason = "multiple positive heads"
    else:
        reason = "passes initial shape"
    shape.update(positive=positive, overlaps=overlaps, wider_mixed=mixed, blocker=reason)
    return shape


def audit(source, output):
    with source.open() as fp:
        misses = {(r["family"], int(r["index"])) for r in csv.DictReader(fp)
                  if int(r["kissat_only"])}
    records = []
    for pack, i, case in inputs({**TRAIN, **TEST}):
        if (pack, i) not in misses:
            continue
        with lzma.open(case["abs_path"], "rt") as f:
            shape = inspect(*parse_cnf(f.read()))
        records.append(dict(family=pack, index=i, **shape))
        print(pack, i, shape["blocker"], flush=True)
    if len(records) != len(misses) or not records:
        raise ValueError("incomplete survey")
    with output.open("w") as fp:
        writer = csv.DictWriter(fp, records[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("audit", type=Path)
    parser.add_argument("out", type=Path)
    cfg = parser.parse_args()
    audit(cfg.audit, cfg.out)
