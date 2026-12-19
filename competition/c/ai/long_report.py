"""Check the pinned competition schedule and summarize paired outcomes."""
import argparse
import json
import math
from pathlib import Path
import re
from statistics import mean

from long_eval import MANIFEST, MODES, SECONDS, SEEDS, digest, schedule
from paired import pair, par2_reduction


def read(path):
    if path.is_dir():
        yield json.loads((path / "machine.json").read_text())
        files = sorted(path.glob("core-*.jsonl"))
    else:
        files = [path]
    for file in files:
        with file.open() as stream:
            for line in stream:
                yield json.loads(line)


def validate(records):
    plan = {i: (host, core, Path(c["path"]).parent.name, {"SAT": 10, "UNSAT": 20}[c["expected"]])
            for host, core, i, c in schedule()}
    machines, rows = {}, []
    for r in records:
        host = r["host"]
        if "manifest" in r:
            cores = {str(c) for h, c, _, _ in plan.values() if h == host}
            if (not cores or host in machines or set(r["siblings"]) != cores
                    or len(set(r["siblings"].values())) != len(cores)
                    or r["manifest"] != digest(MANIFEST) or r["seconds"] != SECONDS
                    or tuple(r["modes"]) != MODES or tuple(r["seeds"]) != SEEDS
                    or set(r["binaries"]) != {"bsat", "kissat", "checker"}
                    or not all(re.fullmatch("[0-9a-f]{64}", v) for v in r["binaries"].values())):
                raise ValueError(("unexpected machine configuration", host))
            machines[host] = r
            continue
        if plan.get(r["index"]) != (host, r["core"], r["family"], r["expected"]):
            raise ValueError(("unexpected assignment", r))
        if r["status"]:
            if r["status"] != r["expected"] or not 0 < r["par2"] <= SECONDS:
                raise ValueError(("unexpected solve", r))
        elif r["par2"] != 2 * SECONDS:
            raise ValueError(("unexpected timeout cost", r))
        if not math.isfinite(r["cpu"]) or r["cpu"] < 0 or not isinstance(r["rss_kib"], int) or r["rss_kib"] <= 0:
            raise ValueError(("invalid resource measurement", r))
        rows.append(r)
    groups, modes = pair(rows, reference="default")
    expected = {(f, i, seed) for i, (h, c, f, _) in plan.items() for seed in SEEDS}
    if (set(machines) != {h for h, _, _, _ in plan.values()}
            or set(groups) != expected or set(modes) != set(MODES)):
        raise ValueError("incomplete experiment")
    return machines, groups


def cases(groups):
    print("Seconds by seed", *SEEDS, "(- means timeout)")
    print(" ID", *(f"{m:>15}" for m in MODES), " formula")
    for _, _, index, case in schedule():
        family = Path(case["path"]).parent.name
        runs = [groups[family, index, seed] for seed in SEEDS]
        if not any(r["status"] for g in runs for r in g.values()):
            continue
        times = ["/".join(format(g[m]["par2"], ".3f") if g[m]["status"] else "-"
                          for g in runs) for m in MODES]
        name = Path(case["path"]).name[33:].removesuffix(".cnf.xz")
        print(f"{index:3d}", *(f"{v:>15}" for v in times), "", case["expected"], name)


def report(groups):
    # A common deadline lets us compare shorter cutoffs on the same inputs,
    # avoiding a cross-machine comparison with the previous four-second study.
    print("Solved runs by cutoff in mode order", *MODES)
    for seconds in (4, 15, SECONDS):
        print(seconds, [sum(g[m]["par2"] <= seconds for g in groups.values()) for m in MODES])
    coverage = {}
    for mode in MODES:
        rows = [g[mode] for g in groups.values()]
        solved = [r for r in rows if r["status"]]
        coverage[mode] = {r["index"] for r in solved}
        print(mode, "runs", len(solved), "/", len(rows), "formulas", len(coverage[mode]),
              "SAT", sum(r["status"] == 10 for r in solved),
              "UNSAT", sum(r["status"] == 20 for r in solved),
              "mean PAR-2", round(mean(r["par2"] for r in rows), 4),
              "peak MiB", round(max(r["rss_kib"] for r in rows)/1024, 1))
        for key in ("host", "seed"):
            for v in sorted({r[key] for r in rows}):
                part = [r for r in rows if r[key] == v]
                print(" ", v, sum(bool(r["status"]) for r in part), "/", len(part),
                      "mean PAR-2", round(mean(r["par2"] for r in part), 4))
    print("Formulas solved by at least one mode", len(set.union(*coverage.values())))
    for mode, ref in (("horizon-heap", "default"), ("horizon-heap", "kissat"), ("default", "kissat")):
        print(mode, "vs", ref, "PAR-2 reduction % and 95% interval",
              [round(x, 3) for x in par2_reduction(groups, mode, ref)])
        # Check how much the comparison depends on a single formula.
        omitted = []
        for index in {key[1] for key in groups}:
            remaining = [g for key, g in groups.items() if key[1] != index]
            ratio = sum(g[mode]["par2"] for g in remaining) / sum(g[ref]["par2"] for g in remaining)
            omitted.append((round(100*(1-ratio), 3), index))
        print("  leave-one-out range (reduction %, omitted index)", min(omitted), max(omitted))
        for a, b in ((mode, ref), (ref, mode)):
            gains = sum(bool(g[a]["status"]) and not g[b]["status"] for g in groups.values())
            print(" ", a, "exclusive runs", gains, "exclusive formula indices",
                  sorted(coverage[a] - coverage[b]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+", type=Path, help="remote result directories or merged JSONL")
    parser.add_argument("--save", type=Path)
    parser.add_argument("--cases", action="store_true", help="show timings for each solved formula")
    args = parser.parse_args()
    machines, groups = validate(r for path in args.paths for r in read(path))
    if args.save:
        with args.save.open("x") as out:
            for host in sorted(machines):
                print(json.dumps(machines[host]), file=out)
            for g in groups.values():
                for mode in MODES:
                    print(json.dumps(g[mode]), file=out)
    report(groups)
    if args.cases:
        cases(groups)
