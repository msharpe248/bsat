"""Paired pilot on held-out families with end-to-end wall times and certificates."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import lzma
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import time
from threading import Lock

from collect import ARMS
from corpus import HELD_OUT, generate, dimacs, check_model

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from validate import checker_verified, parse_cnf


def record_choice(metadata, output):
    if metadata is not None:
        if metadata.get("cover_bp"):
            metadata["selected"] = next((s.split()[-1] for s in output.splitlines()
                                         if s.startswith("c Cover BP ")), "unreported")
            return
        if metadata.get("cover"):
            selected = "unreported"
            for line in output.splitlines():
                if line.startswith(("c Assignment cover ", "c Assignment walk ")):
                    selected = line.split()[2] if line.endswith(", solved") else "fallback"
                    if selected != "fallback":
                        break
            metadata["selected"] = selected
            return
        if metadata.get("walk"):
            metadata["selected"] = next((s.split()[-1] for s in output.splitlines()
                                         if s.startswith("c Assignment walk ")), "unreported")
            return
        if "c prefix-outside-training-range" in output:
            metadata["selected"] = "abstain"
            return
        metadata["selected"] = next((s.split()[2] for s in output.splitlines()
                                     if s.startswith("c continuation ")), "off")


def trial(cfg, name, flags, seed, path, n, clauses, metadata=None):
    proof = path.with_suffix(".drat")
    proof.unlink(missing_ok=True)
    if name == "kissat":
        args = [cfg.kissat, "-q", f"--seed={seed}", path, proof]
    else:
        args = [cfg.solver, *flags, f"--seed={seed}", "--binary-proof", "--proof", proof, path]
    start = time.monotonic()
    try:
        p = subprocess.run(args, timeout=cfg.seconds, capture_output=True, text=True)
    except subprocess.TimeoutExpired as exc:
        record_choice(metadata, (exc.stdout or b"").decode())
        return 0, 2*cfg.seconds
    elapsed = time.monotonic() - start
    record_choice(metadata, p.stdout)
    if p.returncode == 10:
        if clauses is None:
            from suite_runner import verify_model_streaming
            verified, detail = verify_model_streaming(path, p.stdout)
            if not verified:
                raise ValueError((args, detail))
        else:
            check_model(n, clauses, p.stdout)
    elif p.returncode == 20:
        checked = subprocess.run([cfg.checker, path, proof], capture_output=True,
                                 text=True, timeout=120)
        if not checker_verified(checked):
            raise RuntimeError((args, checked.stdout[-500:], checked.stderr[-500:]))
    else:
        raise RuntimeError((args, p.returncode, p.stdout[-500:], p.stderr[-500:]))
    return p.returncode, elapsed


def routes(solver, modes, path):
    # Recover selections even for timed-out runs. Each live trial still pays
    # for its own feature pass, inference, search and certificate production.
    routing = {}
    for policy in ("auto", "timed", "scaled", "race"):
        if policy not in modes:
            continue
        out = subprocess.check_output([solver, "-q", "--profile", policy, "--features",
                                       "--show-profile", path], text=True)
        choice = out.splitlines()[0].split()[2]
        if choice not in ARMS:
            raise ValueError(out)
        routing[policy] = choice
    return routing


def competition_cases(cfg, modes):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    from compare_pinned import pinned
    # Fixed indices into the SHA-checked manifests, sorted by original filename.
    selection = {"satcomp-validation": [0, 2, 37, 53, 58],
                 "satcomp-holdout": [0, 6, 13, 29],
                 "satcomp-a89ca16": [2, 5, 31, 55, 105, 112]}
    if cfg.extended or cfg.online or cfg.scaled:
        # Two prior motion-planning cases plus 16 additional formulas, fixed
        # before evaluation. Keep repeats separate in the analysis.
        selection = {"satcomp-validation": [0, 8, 49],
                     "satcomp-holdout": [5],
                     "satcomp-a89ca16": [2, 16, 26, 34, 42, 52, 56, 93, 113],
                     "satcomp-multiseed": [18, 51, 67, 76, 83]}
        if cfg.online or cfg.scaled:
            # Omit the slowest proof check from this follow-up.
            selection["satcomp-a89ca16"].remove(56)
    if cfg.guard:
        # Fresh seeds on two previously sensitive cases and two Kissat wins.
        selection = {"satcomp-validation": [0], "satcomp-multiseed": [51, 67, 83]}
    if cfg.ablate:
        # Exploratory only. These two wins were identified in the extended run.
        selection = {"satcomp-validation": [0], "satcomp-multiseed": [51]}
    if cfg.timetables or cfg.timetable_bursts:
        selection = {"satcomp-holdout": [23],
                     "satcomp-a89ca16": [32, 66, 73, 104, 108, 144],
                     "satcomp-multiseed": [9, 45, 52, 56, 75]}
    if cfg.overlap or cfg.overlap_deep:
        # All nine x9 formulas in the four competition manifests.
        selection = {"satcomp-a89ca16": [13, 22, 95], "satcomp-validation": [20, 25, 46],
                     "satcomp-multiseed": [15, 48, 61]}
    if cfg.misses:
        # Follow-up on Kissat's two clean sweeps against all extended BSAT arms.
        selection = {"satcomp-multiseed": [67, 83]}
    files = []
    for pack, indices in selection.items():
        _, cases = pinned(pack)
        files.extend((pack, i, cases[i]) for i in indices)

    write_lock = Lock()

    def one(item):
        pack, i, case = item
        source = Path(case["abs_path"])
        rng = random.Random(source.name)
        results = []
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.cnf"
            path.write_bytes(lzma.decompress(source.read_bytes()))
            n, clauses = parse_cnf(path.read_text())
            routing = routes(cfg.solver, modes, path)
            for seed in cfg.seeds:
                for name in rng.sample(list(modes), len(modes)):
                    info = {} if name in ("online", "guarded") else None
                    if name in ("cover-bp", "cover-bp-deep"):
                        info = {"cover_bp": True}
                    if cfg.timetable_bursts and name != "kissat":
                        info = {"cover": True}
                    status, score = trial(cfg, name, modes[name], seed, path, n, clauses, info)
                    if status and case["expected"] != ("SAT" if status == 10 else "UNSAT"):
                        raise RuntimeError(f"wrong result on {source.name}")
                    results.append(dict(family=pack, index=i, seed=seed, mode=name,
                                        status=status, par2=score, **(info or {})))
                    if name in routing:
                        results[-1]["selected"] = routing[name]
                    with write_lock:
                        print(json.dumps(results[-1]), file=log, flush=True)
        print("finished", source.name, flush=True)
        return results

    with cfg.out.open("w") as log, ThreadPoolExecutor(cfg.jobs) as pool:
        return [row for group in pool.map(one, files) for row in group]


def evaluate(cfg):
    modes = {p: ["--profile", p] for p in (*ARMS, "auto", "neural", "adaptive")}
    modes.update(phase=["--ai-phase"], order=["--ai-order"], rank=["--ai-rank"], kissat=[])
    if any((cfg.competition, cfg.guard, cfg.online, cfg.scaled, cfg.extended, cfg.ablate,
            cfg.timetables, cfg.timetable_bursts, cfg.misses, cfg.overlap, cfg.overlap_deep)):
        if cfg.scaled:
            modes.update(timed=["--profile", "timed"], scaled=["--profile", "scaled"])
            keep = (*ARMS, "timed", "scaled", "kissat")
        elif cfg.guard:
            modes["online"] = ["--profile", "online", "--stats"]
            for action in ("guarded", "keep"):
                modes[action] = [*modes["online"], "--continuation", action]
            keep = ("online", "guarded", "keep", "kissat")
        elif cfg.online:
            modes.update(online=["--profile", "online", "--stats"])
            for action in ("keep", "lrb"):
                modes[action] = ["--profile", "online", "--continuation", action, "--stats"]
            keep = ("competition", "coloring", "keep", "lrb", "online", "kissat")
        elif cfg.overlap or cfg.overlap_deep:
            modes["cover-bp"] = ["--cover-bp", "--stats"]
            keep = ("competition", "cover-bp", "kissat")
            if cfg.overlap_deep:
                modes["cover-bp-deep"] = ["--cover-bp-deep", "--stats"]
                keep += ("cover-bp-deep",)
        elif cfg.misses:
            keep = (*ARMS, "neural", "adaptive", "phase", "order", "kissat")
        elif cfg.timetable_bursts:
            modes["assignment"] = ["--profile", "assignment", "--stats"]
            modes["no-bursts"] = [*modes["assignment"], "--no-random-bursts"]
            keep = ("assignment", "no-bursts", "kissat")
        elif cfg.timetables:
            modes.update(reuse=["--ai-reuse"], combined=["--profile", "coloring", "--ai-reuse"])
            keep = ("competition", "coloring", "reuse", "combined", "kissat")
        elif cfg.ablate:
            modes = {name: modes[name] for name in ("competition", "coloring")}
            for label, change, restore in [("sym", "--no-sym", "--sym"),
                                  ("probing", "--no-probing", "--probing"),
                                  ("stable", "--stable-conflicts", "--no-stable-conflicts"),
                                  ("bursts", "--random-bursts", "--no-random-bursts")]:
                modes["only-" + label] = [change]
                modes["except-" + label] = ["--profile", "coloring", restore]
            keep = tuple(modes)
        elif cfg.feedback:
            modes.update(timed=["--profile", "timed"], reuse=["--ai-reuse"])
            keep = ("competition", "random", "timed", "reuse")
        elif cfg.extended:
            keep = ("competition", "coloring", "rank", "kissat")
        elif cfg.controls:
            keep = ("structured", "coloring", "scheduling", "random", "phase", "order")
        else:
            keep = ("competition", "auto", "neural", "adaptive", "rank", "kissat")
        modes = {k: modes[k] for k in keep}
        results = competition_cases(cfg, modes)
        return summarize(modes, results)
    rng = random.Random(242)
    results = []
    with tempfile.TemporaryDirectory() as tmp, cfg.out.open("w") as log:
        path = Path(tmp) / "input.cnf"
        for i in range(cfg.cases):
            for family in HELD_OUT:
                n, clauses = generate(family, i)
                path.write_text(dimacs(n, clauses))
                answers = set()
                for seed in cfg.seeds:
                    for name in rng.sample(list(modes), len(modes)):
                        status, score = trial(cfg, name, modes[name], seed, path, n, clauses)
                        if status:
                            answers.add(status)
                        if len(answers) > 1:
                            raise RuntimeError("solver disagreement")
                        row = dict(family=family, index=i, seed=seed, mode=name,
                                   status=status, par2=score)
                        results.append(row)
                        print(json.dumps(row), file=log, flush=True)
            print("completed", i+1, "per family", flush=True)
    summarize(modes, results)


def summarize(modes, results):
    for name in modes:
        rows = [r for r in results if r["mode"] == name]
        print(name, sum(bool(r["status"]) for r in rows), "/", len(rows),
              round(sum(r["par2"] for r in rows)/len(rows), 5))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--solver", default="bin/bsat")
    parser.add_argument("--kissat", required=True)
    parser.add_argument("--checker", required=True)
    parser.add_argument("--seconds", type=float, default=1)
    parser.add_argument("--seeds", type=int, nargs="+", default=[1, 2])
    parser.add_argument("--cases", type=int, default=10)
    suite = parser.add_mutually_exclusive_group()
    suite.add_argument("--competition", action="store_true")
    suite.add_argument("--guard", action="store_true")
    suite.add_argument("--scaled", action="store_true")
    suite.add_argument("--online", action="store_true")
    suite.add_argument("--extended", action="store_true")
    suite.add_argument("--ablate", action="store_true")
    suite.add_argument("--timetables", action="store_true")
    suite.add_argument("--timetable-bursts", action="store_true",
                       help="compare the assignment profile with and without random bursts")
    suite.add_argument("--overlap-deep", action="store_true",
                       help="add the longer message schedule to the overlapping-cover comparison")
    suite.add_argument("--overlap", action="store_true",
                       help="compare belief propagation on overlapping exact covers")
    suite.add_argument("--misses", action="store_true")
    parser.add_argument("--feedback", action="store_true")
    parser.add_argument("--controls", action="store_true")
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--out", type=Path, required=True)
    cfg = parser.parse_args()
    if cfg.jobs < 1 or cfg.cases < 1 or cfg.seconds <= 0:
        parser.error("jobs, cases and seconds must be positive")
    if len(set(cfg.seeds)) != len(cfg.seeds):
        parser.error("seeds must be distinct")
    if cfg.feedback and not cfg.extended:
        parser.error("--feedback requires --extended")
    if cfg.controls and not cfg.competition:
        parser.error("--controls requires --competition")
    evaluate(cfg)
