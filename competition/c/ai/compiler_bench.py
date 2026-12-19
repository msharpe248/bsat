"""Run the same pinned compiler comparisons on each Linux CPU."""
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile

from compiler_build import ROOT, MODES, VARIANTS, TRAIN, build, source_digest, unpack
from study import BASE, FRESH, archive_cases, digest
from general_eval import measure, checker_verified, verify_model_streaming

# One pair per physical core. Shuffle build order within each repeat.
PAIRS = ((6, 126), (9, 35), (15, 17), (36, 43), (47, 69), (48, 138), (59, 4))
INDEX = tuple(i for pair in PAIRS for i in pair)
REPEATS = 3
LIMIT = 12000
WIDE_SECONDS = 8
SEEDS = {"ai01": 719, "ai02": 727}
CORES = {"ai01": 7, "ai02": 11}
SECONDS = 75
SOLVE_SECONDS = 20
SOLVES = (29, 34, 37, 51, 68, 78, 131)
WIDE = tuple(i for i in range(144) if i not in (*INDEX, *SOLVES, 115))
FINALISTS = ("gcc-release", "gcc-pgo", "gcc-contract", "clang-release", "clang-pgo")
SEED = 601
COUNTS = ("Conflicts", "Decisions", "Propagations")
CHECKER = "d834b649f437e091597f5347f259b9f681087f89ca0844d0cee250a1a1a0c2ee"


def plan(core):
    for i in PAIRS[core-1]:
        for rep in range(REPEATS):
            order = list(MODES)
            random.Random(f"builds/{i}/{rep}").shuffle(order)
            for mode in order:
                yield i, rep, mode, "fixed"
    # Both compilers share one core per option on the timetable.
    for cc in (("gcc", "clang") if core % 2 else ("clang", "gcc")):
        variant = VARIANTS[core-1] if core <= len(VARIANTS) else "release"
        yield 115, 0, f"{cc}-{variant}", "stable" if core <= len(VARIANTS) else "default"


def confirm_plan(core):
    # Reverse the compiler difference by allowing contraction in GCC.
    if core == 1:
        yield 115, 0, "gcc-contract", "stable"
    i = SOLVES[core-1]
    order = list(FINALISTS)
    random.Random(f"confirm/{i}").shuffle(order)
    for mode in order:
        yield i, 0, mode, "solve"


def wide_plan(host, core):
    for i in WIDE[core-1::CORES[host]]:
        modes = ["gcc-release", "gcc-pgo"]
        random.Random(f"wide/{host}/{i}").shuffle(modes)
        for mode in modes:
            yield i, 0, mode, "wide"


def check_input(cases, train):
    pins = {train[i]["sha256"] for i in TRAIN}
    if any(cases[i]["sha256"] in pins for i in range(len(cases))):
        raise ValueError("training and evaluation overlap")


def execute(solver, path, kind, seed=SEED):
    proof = path.with_suffix(".drat")
    out = path.with_suffix(".out")
    proof.unlink(missing_ok=True)
    args = [solver, "--stats", f"--seed={seed}", "--binary-proof", "--proof", proof]
    seconds = {"solve": SOLVE_SECONDS, "wide": WIDE_SECONDS}.get(kind, SECONDS)
    if kind == "fixed":
        args += ["-c", str(LIMIT)]
    else:
        args += ["-t", str(seconds)]
        if kind == "stable":
            args.append("--stable-conflicts")
    status, wall, cpu, rss = measure([*args, path], out, 150)
    text = out.read_text()
    counts = {}
    for name in COUNTS:
        match = re.search(r"^c "+name+r" +: (\d+)$", text, re.M)
        if not match:
            raise ValueError((solver, status, text[-500:]))
        counts[name] = int(match[1])
    if status == 10:
        ok, why = verify_model_streaming(path, text)
        if not ok:
            raise ValueError((solver, why))
    elif status == 20:
        check = subprocess.run([ROOT/"checker", path, proof], capture_output=True,
                               text=True, timeout=900)
        if not checker_verified(check):
            raise ValueError((solver, check.stdout[-300:]))
    elif status != 0 or (counts["Conflicts"] != LIMIT if kind == "fixed" else cpu < seconds*.99):
        raise ValueError((solver, status, counts, wall, cpu, text[-300:]))
    model = "\n".join(l for l in text.splitlines() if l.startswith("v "))
    fingerprint = sha256()
    with proof.open("rb") as f:
        for chunk in iter(lambda: f.read(2**20), b""):
            fingerprint.update(chunk)
    return dict(status=status, counts=counts, wall=wall, cpu=cpu, rss=rss, proof=fingerprint.hexdigest(),
                model=sha256(model.encode()).hexdigest())


def worker(job):
    run, core, stage, folder, cases, host = job
    os.sched_setaffinity(0, {core})
    with tempfile.TemporaryDirectory() as tmp, (run/f"{stage}-{core}.jsonl").open("x") as log:
        path = Path(tmp)/"input.cnf"
        last = None
        cells = confirm_plan(core) if stage == "confirm" else plan(core)
        if stage == "wide":
            cells = wide_plan(host, core)
        for i, rep, mode, kind in cells:
            if (kind == "fixed") != (stage == "fixed"):
                continue
            if last != i:
                unpack(ROOT/"baseline", cases[i], path)
                last = i
            row = execute(folder/mode, path, kind, SEEDS[host] if stage == "wide" else SEED)
            row.update(index=i, rep=rep, mode=mode, kind=kind, core=core)
            print(json.dumps(row), file=log, flush=True)


def main(host, run, action):
    confirm = action == "compiler-confirm"
    wide = action == "compiler-wide"
    info = json.loads(Path("scratch/compiler.json").read_text())
    if (info["host"] != host or info["source"] != source_digest() or
            tuple(info["train"]) != TRAIN or set(info["builds"]) != set(MODES)):
        raise ValueError("run compiler-build on the current solver first")
    folder = Path("scratch", info["directory"]).resolve()
    for mode in MODES:
        if digest(folder/mode) != info["builds"][mode]["sha256"]:
            raise ValueError(mode)
    if digest(ROOT/"drat-trim.c") != CHECKER:
        raise ValueError("wrong checker")
    subprocess.run(["gcc", "-O2", ROOT/"drat-trim.c", "-o", ROOT/"checker"], check=True)
    if confirm:
        with (run/"gcc-contract.log").open("w") as log:
            info["builds"]["gcc-contract"] = build("gcc", "contract", folder/"gcc-contract", [], log)
        info["solve_seconds"] = SOLVE_SECONDS
    info["checker"] = digest(ROOT/"checker")
    info["run"] = run.name
    info["baseline"] = BASE
    info["fresh"] = FRESH
    info["seed"] = SEEDS[host] if wide else SEED
    info["conflicts"] = LIMIT
    info["seconds"] = WIDE_SECONDS if wide else SECONDS
    (run/"machine.json").write_text(json.dumps(info, sort_keys=True, indent=2)+"\n")
    cases = archive_cases(ROOT, "baseline", BASE)
    check_input(cases, archive_cases(ROOT, "fresh", FRESH))
    cores = CORES[host] if wide else len(PAIRS)
    stages = ("wide",) if wide else ("confirm",) if confirm else ("school", "fixed")
    with ProcessPoolExecutor(cores) as pool:
        for stage in stages:
            print("starting", stage, host, flush=True)
            list(pool.map(worker, [(run, core, stage, folder, cases, host) for core in range(1, cores+1)]))
    print("completed benchmarks", host)


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]), sys.argv[3] if len(sys.argv) > 3 else "compiler-bench")
