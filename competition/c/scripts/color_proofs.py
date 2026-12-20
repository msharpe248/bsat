"""Compare checked color certificates on the five queen instances."""
import argparse
import gzip
import json
from pathlib import Path

from matrix_work import EXTRA, METRICS, SPLIT, annotate, measure, panel, shuffle_colors, validate_result

MODES = {"before": "--color-choices", "compact": "--color-choices", "combined": "--auto-symmetry"}


def jobs():
    for group, index, seed in panel(1, "shuffle")[0]:
        for permutation in (0, 2001, 2002):
            for mode in MODES:
                yield group, index, seed, permutation, mode


def collect(path, root, before, after, checker):
    def stats(row, output, counters):
        annotate(row, output, counters)
        if row["mode"] == "compact":
            row["Color core width"] = int(counters["Color core width"])

    with gzip.open(path, "xt") as out:
        for group, index, seed, permutation, mode in jobs():
            solver = before if mode == "before" else after

            def permute(data):
                return shuffle_colors(data, permutation)

            row, = measure(index, None, seed, root, solver, checker, group=group,
                           flags={mode: [MODES[mode]]}, limit=5, annotate=stats,
                           wall_limit=True, transform=permute if permutation else None,
                           proof_stats=True)
            print(group, index, permutation, mode, row["status"], row.get("proof_bytes"), flush=True)
            out.write(json.dumps(dict(row, group=group, permutation=permutation))+"\n")


def read(path):
    with gzip.open(path, "rt") as f:
        rows = list(map(json.loads, f))
    builds, expected = {}, set(jobs())
    for row in rows:
        mode = row["mode"]
        key = row["group"], row["index"], row["seed"], row["permutation"], mode
        build = "old" if mode == "before" else "new"
        if (key not in expected or row["position"] or row["core"]
                or builds.setdefault(build, row["solver"]) != row["solver"]):
            raise ValueError(("wrong case or solver", key))
        expected.remove(key)
        validate_result(row, True, 5, False, (*METRICS, *SPLIT, *EXTRA), True)
        if row["status"] and (row["status"] == 10 or row["Signed exclusions"] > row["Signed swaps"]):
            raise ValueError(("bad color result", key))
        if row["status"] and (row["proof_bytes"] <= 0 or not 0 < row["check_seconds"] <= 1200):
            raise ValueError(("bad proof measurement", key))
        if mode != "before" and row["status"] and (not 2 <= row["Color core width"] <= 64
                                                   or row["Signed swaps"] or row["Conflicts"]):
            raise ValueError(("missing matching certificate", key))
    if expected or len(set(builds.values())) != 2:
        raise ValueError("expected two builds and all comparisons")
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    p.add_argument("--collect", type=Path, nargs=4, metavar=("PACK_ROOT", "BEFORE", "AFTER", "CHECKER"))
    args = p.parse_args()
    if args.collect:
        collect(args.archive, *args.collect)
    rows = read(args.archive)
    print("permutation mode proofs total-bytes solve-seconds check-seconds")
    for permutation in (0, 2001, 2002):
        for mode in MODES:
            batch = [r for r in rows if r["permutation"] == permutation and r["mode"] == mode and r["status"]]
            print(permutation, mode, len(batch), sum(r["proof_bytes"] for r in batch),
                  round(sum(r["seconds"] for r in batch), 3), round(sum(r["check_seconds"] for r in batch), 3))


if __name__ == "__main__":
    main()
