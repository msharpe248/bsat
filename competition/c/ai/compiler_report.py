"""Check the complete compiler panel and compare only matching work for throughput."""
import argparse
from collections import Counter
import gzip
import json
import math
from pathlib import Path
import random
import re
from statistics import median

from compiler_bench import (ROOT, BASE, FRESH, SEED, MODES, TRAIN, LIMIT, SECONDS, COUNTS,
                            PAIRS, INDEX, REPEATS, plan, archive_cases, check_input,
                            SOLVE_SECONDS, SOLVES, FINALISTS, confirm_plan,
                            WIDE, WIDE_SECONDS, CORES, SEEDS, wide_plan)
from compiler_build import flags

ARCHIVE = ROOT/"benchmark_results/cdcl/compiler.json.gz"
BASELINE = "gcc-release"


def collect(folder):
    rows = []
    for path in sorted(folder.glob("*.jsonl")):
        rows.extend(map(json.loads, path.read_text().splitlines()))
    return dict(machine=json.loads((folder/"machine.json").read_text()), rows=rows)


def combine(first, extra):
    # Solver binaries must match. DRAT-trim is rebuilt from the pinned
    # source in each workspace and embeds the per-run path in assertions.
    info = extra["machine"]
    expected = dict(first["machine"], run=info["run"], checker=info["checker"],
                    solve_seconds=SOLVE_SECONDS,
                    builds={**first["machine"]["builds"], "gcc-contract": info["builds"]["gcc-contract"]})
    if info != expected:
        raise ValueError("mismatched confirmation builds")
    return dict(machine=dict(info, initial_run=first["machine"]["run"],
                             initial_checker=first["machine"]["checker"]),
                rows=first["rows"] + extra["rows"])


def valid_digest(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)


def signature(row):
    return (row["status"], row["proof"], row["model"], *(row["counts"][n] for n in COUNTS))


def validate(data, wide=False):
    check_input(archive_cases(ROOT, "baseline", BASE), archive_cases(ROOT, "fresh", FRESH))
    hosts, answers, source = set(), {}, set()
    for panel in data:
        info = panel["machine"]
        host = info["host"]
        if host in hosts or host not in ("ai01", "ai02"):
            raise ValueError("unexpected host")
        hosts.add(host)
        source.add(info["source"])
        hashes = ("source", "checker") if wide else ("source", "checker", "initial_checker")
        if (not all(valid_digest(info[k]) for k in hashes) or
                (info["baseline"], info["fresh"], info["seed"], info["conflicts"], info["seconds"]) !=
                (BASE, FRESH, SEEDS[host] if wide else SEED, LIMIT, WIDE_SECONDS if wide else SECONDS) or
                tuple(info["train"]) != TRAIN or (not wide and info["solve_seconds"] != SOLVE_SECONDS) or
                set(info["builds"]) != (set(MODES) if wide else {*MODES, "gcc-contract"})):
            raise ValueError("wrong input, source or build panel")
        for mode, build in info["builds"].items():
            cc, variant = mode.split("-", 1)
            expected = flags(variant)
            if variant == "pgo":
                expected += (["-fprofile-use=$BUILD/profile", "-Werror=missing-profile"] if cc == "gcc"
                             else ["-fprofile-instr-use=$BUILD/train.profdata",
                                   "-Werror=profile-instr-out-of-date", "-Werror=profile-instr-unprofiled"])
            if build["flags"] != expected or not valid_digest(build["sha256"]) or build["size"] <= 0:
                raise ValueError(("invalid build", mode))
        if wide:
            pending = {(core, *cell) for core in range(1, CORES[host]+1) for cell in wide_plan(host, core)}
        else:
            pending = {(core, *cell) for core in range(1, len(PAIRS)+1)
                       for cell in (*plan(core), *confirm_plan(core))}
        repeats = {}
        for r in panel["rows"]:
            i, m, status = r["index"], r["mode"], r["status"]
            key = (r["core"], i, r["rep"], m, r["kind"])
            if key not in pending:
                raise ValueError(("off-plan or duplicate", key))
            pending.remove(key)
            if (status not in (0, 10, 20) or (status and answers.setdefault(i, status) != status)
                    or any(not 0 < r[k] < math.inf for k in ("cpu", "wall", "rss"))
                    or any(not valid_digest(r[k]) for k in ("proof", "model"))
                    or any(type(r["counts"].get(n)) is not int or r["counts"][n] < 0 for n in COUNTS)):
                raise ValueError(("invalid result", key))
            if r["kind"] == "fixed":
                if not status and r["counts"]["Conflicts"] != LIMIT:
                    raise ValueError(("early stop", key))
                if repeats.setdefault((i, m), signature(r)) != signature(r):
                    raise ValueError(("inconsistent repeat", key))
            elif not status and r["cpu"] < (SOLVE_SECONDS if r["kind"] == "solve" else info["seconds"])*.99:
                raise ValueError(("early timeout", key))
        if pending:
            raise ValueError(("missing runs", len(pending)))
    if len(hosts) != 2 or len(source) != 1:
        raise ValueError("expected two hosts with identical sources")


def savings(ratios):
    if not ratios:
        return "n/a"
    logs = list(map(math.log, ratios))
    rng = random.Random(701)

    def estimate(sample):
        return 100*(1-math.exp(sum(sample)/len(sample)))
    draws = sorted(estimate(rng.choices(logs, k=len(logs))) for _ in range(5000))
    return "%.2f%% [%.2f, %.2f]" % (estimate(logs), draws[125], draws[4874])


def wide_report(data):
    validate(data, wide=True)
    totals = Counter()
    by_index = {i: [0, 0] for i in WIDE}
    for panel in data:
        rows = {(r["index"], r["mode"]): r for r in panel["rows"]}
        ratios, changes = [], []
        print(panel["machine"]["host"], Counter(r["status"] for r in rows.values()))
        for j, mode in enumerate((BASELINE, "gcc-pgo")):
            for i in WIDE:
                r = rows[i, mode]
                by_index[i][j] += r["cpu"] if r["status"] else 2*WIDE_SECONDS
                totals[mode] += bool(r["status"])
        for i in WIDE:
            a, b = rows[i, BASELINE], rows[i, "gcc-pgo"]
            if a["status"] and b["status"]:
                if signature(a) != signature(b):
                    raise ValueError(("search changed", i))
                ratios.append(b["cpu"]/a["cpu"])
            elif a["status"] != b["status"]:
                changes.append((i, "gain" if b["status"] else "loss"))
        print(len(ratios), "matched solves, CPU savings", savings(ratios), "changes", changes)
    print("solved", totals, "mean PAR-2", *(round(sum(x[j] for x in by_index.values())/(2*len(WIDE)), 4)
                                          for j in range(2)))


def report(data):
    validate(data)
    print("Total launches", sum(len(p["rows"]) for p in data))
    for panel in data:
        info = panel["machine"]
        rows = panel["rows"]
        print(info["host"], info["cpu"], Counter(r["status"] for r in rows))
        fixed = {(r["index"], r["mode"], r["rep"]): r for r in rows if r["kind"] == "fixed"}
        times = {(i, mode): median(fixed[i, mode, rep]["cpu"] for rep in range(REPEATS))
                 for i in INDEX for mode in MODES}
        print("mode, summed median CPU (s), reference, mismatched indices, paired CPU savings")
        for mode in MODES:
            # Compare like-for-like work. Clang's native release can
            # contract floating-point operations that generic code cannot.
            reference = BASELINE
            if mode in ("clang-o2", "clang-no-lto", "clang-pgo"):
                reference = "clang-release"
            changed = [i for i in INDEX if signature(fixed[i, mode, 0]) != signature(fixed[i, reference, 0])]
            ratios = [times[i, mode]/times[i, reference] for i in INDEX if i not in changed]
            print(mode, round(sum(times[i, mode] for i in INDEX), 4), reference, changed, savings(ratios))
        print("timetable mode, status, CPU, conflicts")
        for r in rows:
            if r["kind"] in ("stable", "default"):
                print(r["kind"], r["mode"], r["status"], round(r["cpu"], 3), r["counts"]["Conflicts"])
        solves = {(r["index"], r["mode"]): r for r in rows if r["kind"] == "solve"}
        print("solve index", *FINALISTS)
        for i in SOLVES:
            print(i, *(round(solves[i, m]["cpu"], 3) if solves[i, m]["status"] else "timeout"
                       for m in FINALISTS))
        for m in FINALISTS:
            runs = [solves[i, m] for i in SOLVES]
            cost = sum(r["cpu"] if r["status"] else 2*SOLVE_SECONDS for r in runs)
            print(m, sum(bool(r["status"]) for r in runs), "solved, mean PAR-2", round(cost/len(runs), 3))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wide", action="store_true", help="compare release and GCC PGO on 122 inputs")
    parser.add_argument("--collect", nargs="+", type=Path, metavar="RUN")
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    summarize = wide_report if args.wide else report
    if not args.archive:
        args.archive = ARCHIVE.with_name("compiler-wide.json.gz") if args.wide else ARCHIVE
    if args.collect:
        if len(args.collect) != (2 if args.wide else 4):
            parser.error("expected two wide runs or two benchmark and two confirmation runs")
        raw = list(map(collect, args.collect))
        panels = raw if args.wide else [combine(a, b) for a, b in zip(raw[:2], raw[2:])]
        summarize(panels)
        with args.archive.open("xb") as out:
            out.write(gzip.compress(json.dumps(panels, sort_keys=True, separators=(",", ":")).encode(),
                                    mtime=0))
    else:
        with gzip.open(args.archive) as f:
            summarize(json.load(f))
