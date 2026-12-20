"""Compare automatic packing and square covers on the same inputs across builds and orders."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path
import re
from statistics import mean

from entry_work import FLAGS, panel, route, shuffle_packing
from restart_work import METRICS, SPLIT, measure, validate_result

ORDERS = (0, 7080, 8080, 9080)


def experiment(cover):
    if cover:
        return "wide", [0], 2082, 4, ("before", "cover")
    cases, seed, _ = panel("focus", 0)
    return "focus", cases, seed, 2, ("before", "grid")


def collect(path, root, before, after, checker, cover=False):
    source, cases, seed, limit, modes = experiment(cover)

    def run(job):
        index, permutation = job

        def annotate(row, text, stats):
            if cover:
                if route(text) != "group-cover":
                    raise ValueError("unexpected cover route")
                row["exclusions"] = int(stats.get("Cover exclusions", 0))
                return
            if route(text) != "packing-sweep":
                raise ValueError("unexpected route")
            match = re.search(r"^c Packing +: (\d+) nodes, (\w+)$", text, re.M)
            row.update(nodes=int(match[1]), placed=match[2] == "solved")

        def transform(data):
            return shuffle_packing(data, permutation+index) if permutation else data

        batch = []
        builds = dict(zip(modes, (before, after)))
        for mode in modes[::(-1 if (index+ORDERS.index(permutation)) % 2 else 1)]:
            row, = measure(index, None, seed, root, builds[mode], checker, group=source,
                           flags={mode: FLAGS["entry"]}, limit=limit, wall_limit=True, proof_stats=cover,
                           transform=transform, annotate=annotate)
            batch.append(dict(row, permutation=permutation))
        return batch

    with gzip.open(path, "xt") as fp, ThreadPoolExecutor(4) as pool:
        for batch in pool.map(run, [(i, p) for p in ORDERS for i in cases]):
            for row in batch:
                fp.write(json.dumps(row)+"\n")
            print(row["permutation"], row["index"], *(r["status"] for r in batch), flush=True)


def read(path, cover=False):
    _, cases, seed, limit, modes = experiment(cover)
    expected = {(i, p, m) for i in cases for p in ORDERS for m in modes}
    builds, answers, rows = {}, {}, []
    with gzip.open(path, "rt") as fp:
        for row in map(json.loads, fp):
            i, mode, status = row["index"], row["mode"], row["status"]
            key = i, row["permutation"], mode
            if (key not in expected or row["seed"] != seed or row["core"] or row["position"]
                    or builds.setdefault(mode, row["solver"]) != row["solver"]
                    or (status and answers.setdefault(i, status) != status)
                    or (not cover and status and (row["nodes"] < 0 or (row["placed"] and status != 10)))
                    or (not status and ("placed" in row or "nodes" in row))):
                raise ValueError(key)
            if cover and status and (status != 20 or row["proof_bytes"] <= 0 or
                                     not 0 < row["check_seconds"] <= 1200 or
                                     row["exclusions"] != (6655 if mode == "cover" else 0)):
                raise ValueError(key)
            validate_result(row, True, limit, False, (*METRICS, *SPLIT), True)
            expected.remove(key)
            rows.append(row)
    if expected or len(set(builds.values())) != 2:
        raise ValueError("incomplete or identical builds")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--cover", action="store_true", help="compare the Battleship UNSAT case")
    parser.add_argument("--collect", nargs=4, type=Path, metavar=("ROOT", "BEFORE", "AFTER", "CHECKER"))
    args = parser.parse_args()
    if args.collect:
        collect(args.archive, *args.collect, cover=args.cover)
    rows = read(args.archive, args.cover)
    _, _, _, limit, modes = experiment(args.cover)
    if args.cover:
        print("permutation build status time proof-bytes checker-seconds")
        for r in rows:
            print(r["permutation"], r["mode"], r["status"], r["seconds"],
                  r.get("proof_bytes"), r.get("check_seconds"))
        raise SystemExit
    print("permutation build solved placements mean-PAR2 solved-indices")
    for p in ORDERS:
        for m in modes:
            batch = [r for r in rows if r["permutation"] == p and r["mode"] == m]
            hits = sorted(r["index"] for r in batch if r["status"])
            score = mean(r["seconds"] if r["status"] else limit*2 for r in batch)
            print(p, m, len(hits), sum(bool(r.get("placed")) for r in batch), round(score, 3), hits)
