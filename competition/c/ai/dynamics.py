"""Separate the effects of partial phases, adaptive rephasing and watch access."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import json
from pathlib import Path
import random
import re
import resource
import subprocess
import tempfile

from corpus import generate, dimacs, check_model
from evaluate import checker_verified

MODES = {"base": [], "cache": ["--watch-cache"], "partial": ["--ai-partial"],
         "walk": ["--adaptive-walk"], "both": ["--ai-partial", "--adaptive-walk"]}


def cpu():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def one(cfg, key):
    family, index = key
    n, clauses = generate(family, index, large=True)
    rng = random.Random(f"dynamics/{family}/{index}")
    rows = {}
    with tempfile.TemporaryDirectory() as temp:
        source = Path(temp) / "input.cnf"
        proof = source.with_suffix(".drat")
        source.write_text(dimacs(n, clauses))
        for mode in rng.sample(list(MODES), len(MODES)):
            proof.unlink(missing_ok=True)
            args = [cfg.solver, "--no-alternating", "--preprocess-budget", "0",
                    "--rephase-interval", "250", "--stats", "-c", "12000",
                    "--seed", str(index+1), "--proof", proof, "--binary-proof",
                    *MODES[mode], source]
            before = cpu()
            p = subprocess.run(args, timeout=60, capture_output=True, text=True)
            elapsed = cpu()-before
            if p.returncode == 10:
                check_model(n, clauses, p.stdout)
            elif p.returncode == 20:
                checked = subprocess.run([cfg.checker, source, proof], text=True,
                                         capture_output=True, timeout=120)
                if not checker_verified(checked):
                    raise RuntimeError((key, mode, checked.stdout[-500:]))
            elif p.returncode or "s UNKNOWN" not in p.stdout:
                raise RuntimeError((key, mode, p.returncode, p.stderr[-500:]))
            stats = dict(re.findall(r"^c (Conflicts|Propagations|Decisions) +: (\d+)", p.stdout, re.M))
            changes = re.search(r"(\d+) changed", p.stdout)
            walks = re.search(r"(\d+) extended, (\d+) updates", p.stdout)
            rows[mode] = dict(status=p.returncode, cpu=elapsed, counts=stats,
                              changes=int(changes[1]) if changes else 0,
                              walks=int(walks[1]) if walks else 0,
                              updates=int(walks[2]) if walks else 0)
    if (len({r["status"] for r in rows.values()} - {0}) > 1 or
            len(rows["base"]["counts"]) != 3 or
            any(rows["base"][k] != rows["cache"][k] for k in ("counts", "status"))):
        raise ValueError((key, rows))
    return dict(family=family, index=index, runs=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--solver", required=True)
    parser.add_argument("--checker", required=True)
    parser.add_argument("--host", required=True, choices=["ai01", "ai02"])
    parser.add_argument("--start", type=int, default=400)
    parser.add_argument("--out", type=Path, required=True)
    cfg = parser.parse_args()
    keys = [(f, i) for i in range(cfg.start + int(cfg.host == "ai02"), cfg.start+64, 2)
            for f in ("uniform", "planted", "coloring", "queens")]
    with ProcessPoolExecutor(5) as pool, cfg.out.open("x") as fp:
        for i, row in enumerate(pool.map(partial(one, cfg), keys), 1):
            print(json.dumps(row), file=fp, flush=True)
            if i % 16 == 0:
                print("checked", i, flush=True)
