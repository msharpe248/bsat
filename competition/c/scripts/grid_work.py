"""Compare automatic packing on the same inputs across builds and orders."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path
import re
from statistics import mean

from entry_work import FLAGS, panel, route, shuffle_packing
from restart_work import METRICS, SPLIT, measure, validate_result

CASES, SEED, _ = panel("focus", 0)
LIMIT = 2
ORDERS = (0, 7080, 8080, 9080)
MODES = ("before", "grid")


def collect(path, root, before, grid, checker):
    def run(job):
        index, permutation = job

        def annotate(row, text, stats):
            if route(text) != "packing-sweep":
                raise ValueError("unexpected route")
            match = re.search(r"^c Packing +: (\d+) nodes, (\w+)$", text, re.M)
            row.update(nodes=int(match[1]), placed=match[2] == "solved")

        def transform(data):
            return shuffle_packing(data, permutation+index) if permutation else data

        batch = []
        builds = dict(before=before, grid=grid)
        for mode in MODES[::(-1 if (index+ORDERS.index(permutation)) % 2 else 1)]:
            row, = measure(index, None, SEED, root, builds[mode], checker, group="focus",
                           flags={mode: FLAGS["entry"]}, limit=LIMIT, wall_limit=True,
                           transform=transform, annotate=annotate)
            batch.append(dict(row, permutation=permutation))
        return batch

    with gzip.open(path, "xt") as fp, ThreadPoolExecutor(4) as pool:
        for batch in pool.map(run, [(i, p) for p in ORDERS for i in CASES]):
            for row in batch:
                fp.write(json.dumps(row)+"\n")
            print(row["permutation"], row["index"], *(r["status"] for r in batch), flush=True)


def read(path):
    expected = {(i, p, m) for i in CASES for p in ORDERS for m in MODES}
    builds, answers, rows = {}, {}, []
    with gzip.open(path, "rt") as fp:
        for row in map(json.loads, fp):
            i, mode, status = row["index"], row["mode"], row["status"]
            key = i, row["permutation"], mode
            if (key not in expected or row["seed"] != SEED or row["core"] or row["position"]
                    or builds.setdefault(mode, row["solver"]) != row["solver"]
                    or (status and answers.setdefault(i, status) != status)
                    or (status and (row["nodes"] < 0 or (row["placed"] and status != 10)))
                    or (not status and ("placed" in row or "nodes" in row))):
                raise ValueError(key)
            validate_result(row, True, LIMIT, False, (*METRICS, *SPLIT), True)
            expected.remove(key)
            rows.append(row)
    if expected or len(set(builds.values())) != 2:
        raise ValueError("incomplete or identical builds")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--collect", nargs=4, type=Path, metavar=("ROOT", "BEFORE", "GRID", "CHECKER"))
    args = parser.parse_args()
    if args.collect:
        collect(args.archive, *args.collect)
    rows = read(args.archive)
    print("permutation build solved placements mean-PAR2 solved-indices")
    for p in ORDERS:
        for m in MODES:
            batch = [r for r in rows if r["permutation"] == p and r["mode"] == m]
            hits = sorted(r["index"] for r in batch if r["status"])
            score = mean(r["seconds"] if r["status"] else LIMIT*2 for r in batch)
            print(p, m, len(hits), sum(bool(r.get("placed")) for r in batch), round(score, 3), hits)
