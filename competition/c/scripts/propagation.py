"""Compare propagation changes at fixed search work or on complete job shops."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import gzip
from functools import partial
from hashlib import sha256
import json
import lzma
from pathlib import Path
import re
from statistics import median
import subprocess
import tempfile
import time

RESULTS = Path(__file__).resolve().parents[1]/"ai/results"
PANELS = {"baseline": (6, 9, 36, 47, 115, 4, 15, 48, 59), "jobshop": (4, 6, 7)}
MODES = ("before", "after", "prefetch")
COUNTS = ("Conflicts", "Decisions", "Propagations", "Literal inspections",
          "Learned clauses", "Deleted clauses", "Reductions")
PHASES = ("propagate", "search")
CAP = {"jobshop": 12000, "baseline": 20000}
BROAD_PANELS = {"baseline": range(144)}
BROAD_MODES = ("before", "after")
BROAD_CAP = 5000


def load_case(group, index, folder):
    case = json.loads((RESULTS/f"study-{group}.json").read_text())[index]
    src = folder/group/(case["name"] if group == "focus" else case["gbd"]+".cnf.xz")
    data = src.read_bytes()
    if sha256(data).hexdigest() != case["sha256"]:
        raise ValueError(src)
    return data


def measure(group, index, folder, before, after, core, broad=False, ordered_lbd=False):
    data = load_case(group, index, folder)
    options = ["--work-preprocess", "--seed=1561"] if group == "jobshop" else ["--seed=601"]
    modes = BROAD_MODES if broad else MODES
    options += ["-c", str(BROAD_CAP if broad else CAP[group])]
    if not broad:
        options.append("--accounting")
    prefix = [] if core is None else ["taskset", "-c", str(core)]
    with tempfile.TemporaryDirectory() as tmp:
        cnf = Path(tmp)/"input.cnf"
        cnf.write_bytes(lzma.decompress(data))
        proof = cnf.with_suffix(".drat")
        for rep in range(len(modes)):
            # Each configuration occupies each position once per input.
            start = (index + rep) % len(modes)
            for mode in modes[start:] + modes[:start]:
                proof.unlink(missing_ok=True)
                solver = before if mode == "before" else after
                flags = [] if broad or mode == "before" else [
                    "--watch-cache" if mode == "prefetch" else "--no-watch-cache"]
                if ordered_lbd and mode == "after":
                    flags.append("--ordered-lbd")
                cmd = [*prefix, solver, *options, *flags, "--stats",
                       "--binary-proof", "--proof", proof, cnf]
                start_time = time.monotonic()
                run = subprocess.run(cmd, text=True, capture_output=True, timeout=180)
                elapsed = time.monotonic() - start_time
                if run.returncode not in (0, 10, 20) or run.stderr:
                    raise ValueError((group, index, mode, run.returncode, run.stderr))
                model = re.findall("^v .*", run.stdout, re.M)
                row = dict(group=group, index=index, rep=rep, mode=mode, status=run.returncode,
                           solver=sha256(solver.read_bytes()).hexdigest(),
                           proof=sha256(proof.read_bytes()).hexdigest(),
                           model=sha256("\n".join(model).encode()).hexdigest())
                for key in COUNTS:
                    row[key] = int(re.findall("^c "+key+r" *: (\d+)$", run.stdout, re.M)[-1])
                if ordered_lbd:
                    row["ordered_lbd"] = int(mode == "after")
                if broad:
                    row["wall"] = elapsed
                else:
                    for phase in PHASES:
                        pattern = "^c Inclusive phase "+phase+r": ([0-9.]+) seconds"
                        row[phase] = float(re.findall(pattern, run.stdout, re.M)[-1])
                yield row


def report(rows, broad=False, ordered_lbd=False):
    panels = BROAD_PANELS if broad else PANELS
    modes = BROAD_MODES if broad else MODES
    phases = ("wall",) if broad else PHASES
    expected = {(g, i, r, m) for g, ids in panels.items() for i in ids
                for r in range(len(modes)) for m in modes}
    signatures, builds, samples = {}, {}, {}
    for row in rows:
        group, index, mode = row["group"], int(row["index"]), row["mode"]
        expected.remove((group, index, int(row["rep"]), mode))
        if ordered_lbd:
            if (int(row["ordered_lbd"]) != int(mode == "after") or row["solver"] != rows[0]["solver"]):
                raise ValueError("expected ordered-lbd toggle on a single build")
        elif "ordered_lbd" in row:
            raise ValueError("use --ordered-lbd for this timing panel")
        before = mode == "before"
        if (any(not re.fullmatch("[0-9a-f]{64}", row[k]) for k in ("solver", "model", "proof"))
                or builds.setdefault(before, row["solver"]) != row["solver"]):
            raise ValueError("invalid digest or inconsistent build")
        counts = [int(row[k]) for k in COUNTS]
        sig = (int(row["status"]), row["proof"], row["model"], *counts)
        cap = BROAD_CAP if broad else CAP[group]
        if (any(v < 0 for v in counts) or int(row["Conflicts"]) > cap
                or (int(row["status"]) == 0 and int(row["Conflicts"]) != cap)):
            raise ValueError(("unexpected work", group, index, mode))
        if sig[0] not in (0, 10, 20) or signatures.setdefault((group, index), sig) != sig:
            raise ValueError(("different result or work", group, index, mode))
        for phase in phases:
            seconds = float(row[phase])
            if not 0 < seconds < 180:
                raise ValueError("invalid phase time")
            samples.setdefault((group, index, mode, phase), []).append(seconds)
    if expected:
        raise ValueError("missing runs")
    for group, ids in panels.items():
        for phase in phases:
            times = {m: [median(samples[group, i, m, phase]) for i in ids] for m in modes}
            base = times["before"]
            if broad:
                counts = [sum(signatures[group, i][0] == status for i in ids) for status in (10, 20, 0)]
                print(f"Matched {counts[0]} SAT, {counts[1]} UNSAT and {counts[2]} at the conflict cap")
            for mode, values in times.items():
                faster = sum(b < a for a, b in zip(base, values))
                print(group, phase, mode, f"{sum(values):.6f}s {sum(base)/sum(values):.3f}x",
                      f"faster on {faster}/{len(ids)}")


# Complete solves use a separate clock and no phase instrumentation.
RACE_MODES = (*MODES, "kissat")


def race_order(index, core):
    sequence = RACE_MODES if core % 2 else RACE_MODES[::-1]
    start = (index + core // 2) % len(sequence)
    return sequence[start:] + sequence[:start]


def verified_runs():
    with gzip.open(RESULTS/"study-shop-ai02.jsonl.gz", "rt") as fp:
        return {(r["index"], r["seed"], r["mode"]): r for r in map(json.loads, fp)
                if r["status"] == 20 and r["mode"] in ("work", "kissat")}


def race(core, folder, before, after, kissat):
    seed = 1560 + core
    verified = verified_runs()
    with tempfile.TemporaryDirectory() as tmp:
        proof = Path(tmp)/"run.drat"
        for index in PANELS["jobshop"]:
            cnf = Path(tmp)/f"j{index}.cnf"
            cnf.write_bytes(lzma.decompress(load_case("jobshop", index, folder)))
            for order, mode in enumerate(race_order(index, core)):
                proof.unlink(missing_ok=True)
                if mode == "kissat":
                    exe = kissat
                    cmd = [exe, "-s", f"--seed={seed}", cnf, proof]
                else:
                    exe = before if mode == "before" else after
                    options = ["--watch-cache"] if mode == "prefetch" else []
                    cmd = [exe, *options, "--work-preprocess", "--stats", "--binary-proof",
                           "--proof", proof, f"--seed={seed}", cnf]
                start = time.monotonic()
                run = subprocess.run(["taskset", "-c", str(core), *cmd], text=True,
                                     capture_output=True, timeout=150)
                seconds = time.monotonic() - start
                if run.returncode != 20:
                    raise ValueError((mode, index, seed, run.returncode, run.stderr))
                if mode != "kissat":
                    counts = {k: int(v) for k, v in re.findall(r"^c (.+?) *: +(\d+)$", run.stdout, re.M)}
                    expected = verified[index, seed, "work"]["counters"]
                    if any(counts[k] != v for k, v in expected.items()):
                        raise ValueError(("different search", mode, index, seed))
                yield dict(index=index, seed=seed, order=order, mode=mode, seconds=round(seconds, 6),
                           proof=sha256(proof.read_bytes()).hexdigest(), solver=sha256(exe.read_bytes()).hexdigest())


def report_race(rows):
    verified = verified_runs()
    keys = [(i, seed) for i in PANELS["jobshop"] for seed in range(1561, 1567)]
    expected = {(i, seed, mode) for i, seed in keys for mode in RACE_MODES}
    builds, times = {}, {}
    for row in rows:
        i, seed, mode = int(row["index"]), int(row["seed"]), row["mode"]
        expected.remove((i, seed, mode))
        reference = "kissat" if mode == "kissat" else "work"
        build = "after" if mode == "prefetch" else mode
        seconds = float(row["seconds"])
        if (row["proof"] != verified[i, seed, reference]["proof_sha256"] or not 0 < seconds < 150
                or int(row["order"]) != race_order(i, seed - 1560).index(mode)
                or not re.fullmatch("[0-9a-f]{64}", row["solver"])
                or builds.setdefault(build, row["solver"]) != row["solver"]):
            raise ValueError(("invalid full solve", i, seed, mode))
        times[i, seed, mode] = seconds
    if expected:
        raise ValueError("missing full solves")
    for mode in RACE_MODES:
        values = [times[i, seed, mode] for i, seed in keys]
        print(mode, f"mean {sum(values)/len(keys):.3f}s",
              "faster than before", sum(times[i, s, mode] < times[i, s, "before"] for i, s in keys),
              "faster than Kissat", sum(times[i, s, mode] < times[i, s, "kissat"] for i, s in keys))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--collect", nargs=3, type=Path, metavar=("INPUTS", "BEFORE", "AFTER"))
    parser.add_argument("--cores", nargs="+", type=int, help="pin one worker per Linux CPU")
    parser.add_argument("--ordered-lbd", action="store_true", help="toggle ordered LBD on the same --broad binary")
    protocol = parser.add_mutually_exclusive_group()
    protocol.add_argument("--broad", action="store_true", help="time all 144 baseline cases without phase timers")
    protocol.add_argument("--full", action="store_true", help="complete job shops on Linux CPUs 1–6")
    parser.add_argument("--kissat", type=Path, help="pinned solver for --full --collect")
    args = parser.parse_args()
    if args.ordered_lbd and (not args.broad or (args.collect and args.collect[1] != args.collect[2])):
        parser.error("--ordered-lbd requires --broad and identical BEFORE and AFTER paths")
    if args.full and args.cores:
        parser.error("--full pins CPUs 1–6")
    if args.full and args.collect and not args.kissat:
        parser.error("--full --collect requires --kissat")
    summarize = report_race if args.full else partial(report, broad=args.broad, ordered_lbd=args.ordered_lbd)
    if not args.collect:
        with gzip.open(args.archive, "rt") as fp:
            summarize(list(csv.DictReader(fp)))
        return
    if args.full:
        def worker(core):
            return list(race(core, *args.collect, args.kissat))

        cores = range(1, 7)
    else:
        panels = BROAD_PANELS if args.broad else PANELS
        jobs = [(g, i) for g, ids in panels.items() for i in ids]
        cores = args.cores or [None]

        def worker(slot):
            return [r for g, i in jobs[slot::len(cores)]
                    for r in measure(g, i, *args.collect, cores[slot], args.broad, args.ordered_lbd)]

    with ThreadPoolExecutor(len(cores)) as pool:
        slots = cores if args.full else range(len(cores))
        rows = [r for batch in pool.map(worker, slots) for r in batch]
    summarize(rows)
    with gzip.open(args.archive, "xt") as fp:
        writer = csv.DictWriter(fp, list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
