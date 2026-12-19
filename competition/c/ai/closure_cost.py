"""Compare extension work at equal conflict counts on earlier J30 inputs."""
import csv
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from compiler_build import unpack
from study import BASE, FRESH, WIDE, ROOT, archive_cases
from suite_runner import verify_model_streaming
from validate import checker_verified

CAP = 25000
METRICS = ("Conflicts", "Closure calls", "Closure skipped", "Closure checks", "Closure removed")
MODES = ("binary-closure", "selective-closure")


def plan():
    for pack, pin in (("baseline", BASE), ("fresh", FRESH), ("wide", WIDE)):
        for i, case in enumerate(archive_cases(ROOT, pack, pin)):
            if case["family"] == "j30":
                for seed in (991, 997):
                    yield (pack, i, seed), case


def measure(root, solver, checker):
    with tempfile.TemporaryDirectory() as tmp:
        path, proof = Path(tmp)/"problem.cnf", Path(tmp)/"proof.drat"
        for (pack, i, seed), case in plan():
            unpack(root/pack, case, path)
            for mode in MODES:
                proof.unlink(missing_ok=True)
                args = [solver, "--profile", "paired-modes", "--binary-cover", "--"+mode,
                        "-c", str(CAP), "--stats", f"--seed={seed}", "--binary-proof",
                        "--proof", proof, path]
                run = subprocess.run(args, capture_output=True, text=True, timeout=60)
                if run.returncode == 10:
                    valid, _ = verify_model_streaming(path, run.stdout)
                elif run.returncode == 20:
                    valid = checker_verified(subprocess.run([checker, path, proof], timeout=180,
                                                            capture_output=True, text=True))
                else:
                    valid = run.returncode == 0 and "s UNKNOWN" in run.stdout
                if not valid:
                    raise ValueError((pack, i, seed, mode, run.stderr[-200:]))
                counts = dict(re.findall(r"^c (.+?) *: +(\d+)$", run.stdout, re.M))
                yield [pack, i, seed, mode, run.returncode, *(int(counts[k]) for k in METRICS)]


def validated_pairs(rows):
    cases = {key: {} for key, _ in plan()}
    for pack, i, seed, mode, status, *values in rows:
        cell = cases[pack, int(i), int(seed)]
        n, calls, skipped, checks, removed = map(int, values)
        if (mode not in MODES or mode in cell or int(status) not in (0, 10, 20)
                or (int(status) == 0 and n != CAP) or not 0 <= n <= CAP
                or min(calls, skipped, checks, removed) < 0 or removed > checks
                or checks > 256*calls or (mode == MODES[0] and skipped)):
            raise ValueError((pack, i, seed, mode, values))
        cell[mode] = int(status), checks, removed
    if any(len(c) != 2 or {10, 20} <= {r[0] for r in c.values()} for c in cases.values()):
        raise ValueError("incomplete or inconsistent pairs")
    return cases


def summarize(rows):
    cases = validated_pairs(rows)
    matched = [c for c in cases.values() if all(r[0] == 0 for r in c.values())]
    print(len(matched), "of", len(cases), "pairs both reached", CAP, "conflicts", file=sys.stderr)
    for mode in MODES:
        print(mode, sum(c[mode][1] for c in matched), "checks",
              sum(c[mode][2] for c in matched), "removals", file=sys.stderr)


if __name__ == "__main__":
    header = ["pack", "index", "seed", "mode", "status", *METRICS]
    if len(sys.argv) == 1:
        with (ROOT/"ai/results/closure-cost.csv").open() as f:
            reader = csv.reader(f)
            if next(reader) != header:
                raise ValueError("wrong columns")
            summarize(reader)
    elif len(sys.argv) == 4:
        rows = list(measure(*map(Path, sys.argv[1:])))
        summarize(rows)
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)
    else:
        sys.exit("usage: closure_cost.py [PACK_DIR SOLVER CHECKER]")
