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

from collect import ARMS
from corpus import HELD_OUT, generate, dimacs, check_model

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from validate import checker_verified, parse_cnf


def trial(cfg, name, flags, seed, path, n, clauses):
    proof = path.with_suffix(".drat")
    proof.unlink(missing_ok=True)
    if name == "kissat":
        args = [cfg.kissat, "-q", f"--seed={seed}", path, proof]
    else:
        args = [cfg.solver, *flags, f"--seed={seed}", "--binary-proof", "--proof", proof, path]
    start = time.monotonic()
    try:
        p = subprocess.run(args, timeout=cfg.seconds, capture_output=True, text=True)
    except subprocess.TimeoutExpired:
        return 0, 2*cfg.seconds
    elapsed = time.monotonic() - start
    if p.returncode == 10:
        check_model(n, clauses, p.stdout)
    elif p.returncode == 20:
        checked = subprocess.run([cfg.checker, path, proof], capture_output=True,
                                 text=True, timeout=120)
        if not checker_verified(checked):
            raise RuntimeError((args, checked.stdout[-500:], checked.stderr[-500:]))
    else:
        raise RuntimeError((args, p.returncode, p.stdout[-500:], p.stderr[-500:]))
    return p.returncode, elapsed


def competition_cases(cfg, modes):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    from compare_pinned import pinned
    # Fixed indices into the SHA-checked manifests, sorted by original filename.
    selection = {"satcomp-validation": [0, 2, 37, 53, 58],
                 "satcomp-holdout": [0, 6, 13, 29],
                 "satcomp-a89ca16": [2, 5, 31, 55, 105, 112]}
    files = []
    for pack, indices in selection.items():
        _, cases = pinned(pack)
        files.extend((pack, i, cases[i]) for i in indices)

    def one(item):
        pack, i, case = item
        source = Path(case["abs_path"])
        rng = random.Random(source.name)
        results = []
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.cnf"
            path.write_bytes(lzma.decompress(source.read_bytes()))
            n, clauses = parse_cnf(path.read_text())
            for seed in cfg.seeds:
                for name in rng.sample(list(modes), len(modes)):
                    status, score = trial(cfg, name, modes[name], seed, path, n, clauses)
                    if status and case["expected"] != ("SAT" if status == 10 else "UNSAT"):
                        raise RuntimeError(f"wrong result on {source.name}")
                    results.append(dict(family=pack, index=i, seed=seed, mode=name,
                                        status=status, par2=score))
        print("finished", source.name, flush=True)
        return results

    with ThreadPoolExecutor(cfg.jobs) as pool:
        return [row for group in pool.map(one, files) for row in group]


def evaluate(cfg):
    modes = {p: ["--profile", p] for p in (*ARMS, "auto", "neural", "adaptive")}
    modes.update(phase=["--ai-phase"], order=["--ai-order"], rank=["--ai-rank"], kissat=[])
    if cfg.competition:
        if cfg.controls:
            keep = ("structured", "coloring", "scheduling", "random", "phase", "order")
        else:
            keep = ("competition", "auto", "neural", "adaptive", "rank", "kissat")
        modes = {k: modes[k] for k in keep}
        results = competition_cases(cfg, modes)
        cfg.out.write_text("".join(json.dumps(row) + "\n" for row in results))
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
    parser.add_argument("--competition", action="store_true")
    parser.add_argument("--controls", action="store_true")
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--out", type=Path, required=True)
    evaluate(parser.parse_args())
