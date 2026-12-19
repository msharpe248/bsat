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
                            PAIRS, INDEX, REPEATS, plan, archive_cases, check_input)
from compiler_build import flags

ARCHIVE = ROOT/"benchmark_results/cdcl/compiler.json.gz"
BASELINE = "gcc-release"


def collect(folder):
    rows = []
    for path in sorted(folder.glob("*.jsonl")):
        rows.extend(map(json.loads, path.read_text().splitlines()))
    return dict(machine=json.loads((folder/"machine.json").read_text()), rows=rows)


def valid_digest(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)


def signature(row):
    return (row["status"], row["proof"], row["model"], *(row["counts"][n] for n in COUNTS))


def validate(data):
    check_input(archive_cases(ROOT, "baseline", BASE), archive_cases(ROOT, "fresh", FRESH))
    hosts, answers, source = set(), {}, set()
    for panel in data:
        info = panel["machine"]
        host = info["host"]
        if host in hosts or host not in ("ai01", "ai02"):
            raise ValueError("unexpected host")
        hosts.add(host)
        source.add(info["source"])
        if (not valid_digest(info["source"]) or not valid_digest(info["checker"]) or
                (info["baseline"], info["fresh"], info["seed"], info["conflicts"], info["seconds"]) !=
                (BASE, FRESH, SEED, LIMIT, SECONDS) or tuple(info["train"]) != TRAIN or
                set(info["builds"]) != set(MODES)):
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
        pending = {(core, *cell) for core in range(1, len(PAIRS)+1) for cell in plan(core)}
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
            elif not status and r["cpu"] < SECONDS*.99:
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


def report(data):
    validate(data)
    for panel in data:
        info = panel["machine"]
        rows = panel["rows"]
        print(info["host"], info["cpu"], Counter(r["status"] for r in rows))
        fixed = {(r["index"], r["mode"], r["rep"]): r for r in rows if r["kind"] == "fixed"}
        times = {(i, mode): median(fixed[i, mode, rep]["cpu"] for rep in range(REPEATS))
                 for i in INDEX for mode in MODES}
        print("mode, summed medians (s), mismatched indices, paired CPU savings vs GCC release")
        for mode in MODES:
            changed = [i for i in INDEX if signature(fixed[i, mode, 0]) != signature(fixed[i, BASELINE, 0])]
            ratios = [times[i, mode]/times[i, BASELINE] for i in INDEX if i not in changed]
            print(mode, round(sum(times[i, mode] for i in INDEX), 4), changed, savings(ratios))
        for cc in ("gcc", "clang"):
            a, b = cc+"-release", cc+"-pgo"
            print(cc, "PGO vs own release", savings([times[i, b]/times[i, a] for i in INDEX
                                                    if signature(fixed[i, a, 0]) == signature(fixed[i, b, 0])]))
        print("timetable mode, status, CPU, conflicts")
        for r in rows:
            if r["kind"] != "fixed":
                print(r["kind"], r["mode"], r["status"], round(r["cpu"], 3), r["counts"]["Conflicts"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collect", nargs=2, type=Path, metavar=("AI01", "AI02"))
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    args = parser.parse_args()
    if args.collect:
        panels = list(map(collect, args.collect))
        report(panels)
        with args.archive.open("xb") as out:
            out.write(gzip.compress(json.dumps(panels, sort_keys=True, separators=(",", ":")).encode(),
                                    mtime=0))
    else:
        with gzip.open(args.archive) as f:
            report(json.load(f))
