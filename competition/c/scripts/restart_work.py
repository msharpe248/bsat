"""Compare stable restart policies, checking each completed model or proof."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import gzip
from hashlib import sha256
import json
import lzma
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

from propagation import COUNTS, RESULTS, load_case
from suite_runner import checker_verified, verify_model_streaming

FLAGS = {"default": [], "deep": ["--deep-restarts"], "conflicts": ["--stable-conflicts"]}
METRICS = (*COUNTS, "Restarts", "Reused levels")
SPLIT = ("Startup work", "Periodic work", "Search work")
CAP = 5000
LIMIT = 60
# Baseline selects three families with delayed restarts. Include both
# formulas per family in the disjoint wide pack regardless of activation.
TIMED = {"baseline": (43, 44, 47, 70, 71, 114, 115, 116, 117, 118, 119),
         "wide": (12, 13, 20, 21, 36, 37)}
PANELS = {"baseline": range(144), "wide": range(46)}


def inputs_for(group):
    return json.loads((RESULTS/f"study-{group}.json").read_text())


def order(index, seed, timed=False, flags=FLAGS):
    modes = list(flags) + (["kissat"] if timed else [])
    if seed % 2:
        modes.reverse()
    at = index % len(modes)
    return modes[at:] + modes[:at]


def measure(index, core, seed, inputs, solver, checker, kissat=None, group="baseline",
            *, flags=FLAGS, limit=LIMIT, counters=(), annotate=None, cap=CAP, wall_limit=False,
            transform=None, proof_stats=False, matching_checker=None):
    timed = kissat is not None or wall_limit
    prefix = ["taskset", "-c", str(core)] if core is not None else []
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"input.cnf"
        data = lzma.decompress(load_case(group, index, inputs))
        path.write_bytes(transform(data) if transform else data)
        del data
        proof = path.with_suffix(".drat")
        for position, mode in enumerate(order(index, seed, kissat is not None, flags)):
            proof.unlink(missing_ok=True)
            exe = kissat if mode == "kissat" else solver
            if mode == "kissat":
                args = ["-s", f"--seed={seed}", path, proof]
            else:
                conflict_args = [] if timed else ["-c", str(cap)]
                args = [*flags[mode], "--stats", f"--seed={seed}", *conflict_args, "--binary-proof", "--proof", proof, path]
            cmd = [*prefix, exe, *args]
            row = dict(index=index, core=core or 0, seed=seed, position=position, mode=mode,
                       solver=sha256(exe.read_bytes()).hexdigest())
            start = time.monotonic()
            try:
                run = subprocess.run(cmd, text=True, capture_output=True, timeout=limit if timed else 180)
            except subprocess.TimeoutExpired:
                if not timed:
                    raise
                yield dict(row, status=0, seconds=limit, proof="", model="")
                continue
            elapsed = time.monotonic()-start
            code = run.returncode
            if run.stderr or code not in ((10, 20) if timed else (0, 10, 20)):
                raise ValueError((index, mode, code, run.stderr))
            if code == 10:
                ok, why = verify_model_streaming(path, run.stdout)
                if not ok:
                    raise ValueError((index, mode, why))
            elif code == 20:
                if proof_stats:
                    row["proof_bytes"] = proof.stat().st_size
                    started = time.monotonic()
                verify = checker
                if matching_checker:
                    core_width = re.search(r"^c Color core width +: +(\d+)$", run.stdout, re.M)
                    if core_width and int(core_width[1]) > 30:
                        verify = matching_checker
                    row["checker"] = sha256(verify.read_bytes()).hexdigest()
                checked = subprocess.run([*prefix, verify, path, proof],
                                         capture_output=True, text=True, timeout=1200)
                if proof_stats:
                    row["check_seconds"] = round(time.monotonic() - started, 6)
                if not checker_verified(checked.stdout, checked.stderr, checked.returncode):
                    raise ValueError((index, mode, checked.stdout[-300:], checked.stderr[-300:]))
            model = re.findall("^v .*", run.stdout, re.M)
            row.update(status=code, seconds=round(elapsed, 6), proof=sha256(proof.read_bytes()).hexdigest(),
                       model=sha256("\n".join(model).encode()).hexdigest())
            if mode == "kissat":
                yield row
                continue
            stats = dict(re.findall(r"^c (.+?) *: +(\d+)$", run.stdout, re.M))
            for key in (*METRICS, *SPLIT):
                row[key] = int(stats[key])
            guarded = any(f in flags[mode] for f in ("--deep-restarts", "--adaptive-restarts"))
            row["delays"] = int(stats["Deep restart delays"]) if guarded else 0
            for key, flag in counters:
                row[key] = int(stats[key]) if flag in flags[mode] else 0
            if annotate:
                annotate(row, run.stdout, stats)
            yield row


def collect(seed, inputs, solver, checker, kissat=None, group="baseline"):
    indices = TIMED[group] if kissat else PANELS[group]

    def worker(slot):
        core = slot if sys.platform.startswith("linux") else None
        return [row for i in indices[slot-1::6]
                for row in measure(i, core, seed, inputs, solver, checker, kissat, group)]

    with ThreadPoolExecutor(6) as pool:
        return [row for batch in pool.map(worker, range(1, 7)) for row in batch]


def validate_result(row, timed, limit, guarded, metrics, split, cap=CAP):
    i, mode = int(row["index"]), row["mode"]
    code, seconds = int(row["status"]), float(row["seconds"])
    if (code not in (0, 10, 20) or not 0 < seconds <= (limit if timed else 180)
            or not re.fullmatch("[0-9a-f]{64}", row["solver"])):
        raise ValueError(("invalid measurement", i, mode))
    timeout = timed and not code
    if timeout:
        if seconds != limit or row["proof"] or row["model"]:
            raise ValueError(("invalid timeout", i, mode))
    elif any(not re.fullmatch("[0-9a-f]{64}", row[k]) for k in ("model", "proof")):
        raise ValueError(("invalid digest", i, mode))
    else:
        has_model = row["model"] != sha256(b"").hexdigest()
        if has_model != (code == 10):
            raise ValueError(("inconsistent model", i, mode))
    if timeout or mode == "kissat":
        if any(row.get(k, "") != "" for k in (*metrics, "delays")):
            raise ValueError(("unexpected counters", i, mode))
    elif (any(int(row[k]) < 0 for k in (*metrics, "delays"))
          or (not guarded and int(row["delays"]))):
        raise ValueError(("invalid work", i, mode))
    elif split and sum(int(row[k]) for k in SPLIT) != int(row["Literal inspections"]):
        raise ValueError(("work split does not add up", i, mode))
    # A solver-enforced CPU budget also preserves counters on UNKNOWN.
    if (not timed and cap is not None and
            (int(row["Conflicts"]) > cap or (not code and int(row["Conflicts"]) != cap))):
        raise ValueError(("invalid conflict cap", i, mode))


def validate(rows, timed, indices, modes):
    pairs, builds, seeds = {}, {}, set()
    pinned = any(int(r["core"]) for r in rows)
    split = any(k in r for r in rows for k in SPLIT)
    metrics = (*METRICS, *SPLIT) if split else METRICS
    for row in rows:
        i, seed, mode = int(row["index"]), int(row["seed"]), row["mode"]
        seeds.add(seed)
        solver = "kissat" if mode == "kissat" else "bsat"
        if (i not in indices or int(row["core"]) != (indices.index(i) % 6 + 1 if pinned else 0)
                or mode not in modes or int(row["position"]) != order(i, seed, timed).index(mode)
                or (i, mode) in pairs
                or builds.setdefault(solver, row["solver"]) != row["solver"]):
            raise ValueError(("invalid restart measurement", i, mode))
        validate_result(row, timed, LIMIT, mode == "deep", metrics, split)
        pairs[i, mode] = row
    if len(pairs) != len(indices) * len(modes) or len(seeds) != 1:
        raise ValueError("incomplete panel or mixed seeds")
    active = []
    for i in indices:
        answers = {int(pairs[i, m]["status"]) for m in modes} - {0}
        if len(answers) > 1:
            raise ValueError(("contradictory answers", i))
        if timed and any(not int(pairs[i, m]["status"]) for m in ("default", "deep")):
            continue
        if int(pairs[i, "deep"]["delays"]):
            active.append(i)
        elif any(pairs[i, "deep"][key] != pairs[i, "default"][key]
                 for key in ("status", "proof", "model", *metrics)):
            raise ValueError(("search changed without deferral", i))
    return pairs, active, seeds.pop(), pinned, split


def report(rows, timed=False, group="baseline"):
    indices = TIMED[group] if timed else PANELS[group]
    modes = (*FLAGS, "kissat") if timed else tuple(FLAGS)
    pairs, active, seed, pinned, split = validate(rows, timed, indices, modes)
    print(group, "seed", seed, "pinned" if pinned else "unpinned")
    if timed:
        report_timed(pairs, indices, modes)
        return
    print("Delayed on", len(active), active)
    if split:
        print("Search work on delayed inputs (default / deep)")
        families = {}
        cases = inputs_for(group)
        for i in active:
            families.setdefault(cases[i]["family"], []).append(i)
        for name, subset in families.items():
            print(name, *(sum(int(pairs[i, m]["Search work"]) for i in subset)
                          for m in ("default", "deep")))
    for label, subset in (("all", indices), ("delayed", active)):
        print(label, len(subset), "inputs")
        for mode in FLAGS:
            batch = [pairs[i, mode] for i in subset]
            solved = sum(int(row["status"]) != 0 for row in batch)
            totals = [sum(int(r[k]) for r in batch) for k in ("Decisions", "Propagations", "Literal inspections", "Restarts")]
            print(mode, solved, "finished,", *totals, "decisions/propagations/inspections/restarts,",
                  f"{sum(float(r['seconds']) for r in batch):.3f}s")
            if split:
                print("  Work", {k: sum(int(r[k]) for r in batch) for k in SPLIT})


def report_timed(pairs, indices, modes):
    solved = {m: {i for i in indices if int(pairs[i, m]["status"])} for m in modes}
    common = set.intersection(*(solved[m] for m in FLAGS))
    print("Common BSAT completions", sorted(common))
    for mode in modes:
        score = sum(float(pairs[i, mode]["seconds"]) if i in solved[mode] else 2*LIMIT
                    for i in indices) / len(indices)
        print(mode, len(solved[mode]), "solved,", f"PAR2 {score:.3f}s,",
              "gained", sorted(solved[mode] - solved["default"]),
              "lost", sorted(solved["default"] - solved[mode]))
        if mode in FLAGS:
            print("  Shared work", {k: sum(int(pairs[i, mode][k]) for i in common)
                                     for k in ("Conflicts", "Decisions", "Propagations", "Literal inspections")})
    print("Index", *modes)
    for i in indices:
        print(i, *(pairs[i, m]["seconds"] if i in solved[m] else "-" for m in modes))


def save(archive, rows):
    fields = ("index", "core", "seed", "position", "mode", "solver", "status",
              "seconds", "proof", "model", *METRICS, "delays")
    if any(k in row for row in rows for k in SPLIT):
        fields += SPLIT
    with gzip.open(archive, "xt") as fp:
        writer = csv.DictWriter(fp, fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--collect", type=Path, nargs=3, metavar=("INPUTS", "SOLVER", "CHECKER"),
                        help="use INPUTS/GROUP, pin workers to CPUs 1–6 on Linux")
    parser.add_argument("--group", choices=PANELS, default="baseline")
    parser.add_argument("--timed", action="store_true", help="compare Grid, MRPP and school at 60 seconds")
    parser.add_argument("--kissat", type=Path, help="reference binary for timed collection")
    parser.add_argument("--seed", type=int, help="default 1601, or 1611 when timed")
    args = parser.parse_args()
    if args.timed and args.collect and not args.kissat:
        parser.error("timed collection requires --kissat")
    if args.kissat and not (args.timed and args.collect):
        parser.error("--kissat requires --timed and --collect")
    if args.seed is not None and not args.collect:
        parser.error("--seed requires --collect")
    if args.collect:
        if args.archive.exists():
            parser.error("archive already exists")
        seed = args.seed if args.seed is not None else (1611 if args.timed else 1601)
        rows = collect(seed, *args.collect, args.kissat, args.group)
        report(rows, args.timed, args.group)
        save(args.archive, rows)
    else:
        with gzip.open(args.archive, "rt") as fp:
            report(list(csv.DictReader(fp)), args.timed, args.group)
