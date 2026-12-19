"""Cost per completed walk, with the pre-change binary as a paired reference."""
from hashlib import sha256
import json
from pathlib import Path
import random
import re
from statistics import median
import subprocess
import sys
import tempfile

from competition import ROOT
from corpus import dimacs
from suite_runner import verify_model_streaming
from walk_data import formula

MODES = ("old-walk-future", "walk-future", "walk-vector", "walk-table", "old-witness", "witness")


def probe(old, out):
    solver = ROOT/"bin/bsat"
    rows = []
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp)/"input.cnf"
        for i in range(10):
            n = 6500+i*500
            path.write_text(dimacs(n, formula(18000+i, n, 4.5)[1]))
            for seed in (419, 420, 421):
                order = list(MODES)
                random.Random(f"walk-probe/{i}/{seed}").shuffle(order)
                for mode in order:
                    cli = old if mode.startswith("old-") else solver
                    p = subprocess.run([cli, "--profile", mode.removeprefix("old-"), "--stats",
                                        "--accounting", "--seed", str(seed), path],
                                       capture_output=True, text=True, timeout=10)
                    if p.returncode != 10 or not verify_model_streaming(path, p.stdout)[0]:
                        raise ValueError((i, seed, mode, p.returncode))
                    cost = re.findall(r"phase preprocess: ([0-9.]+) seconds, 1 calls", p.stdout)
                    moves = re.search(r"Witness +: (\d+) moves, solved", p.stdout)
                    if len(cost) != 1 or not moves:
                        raise ValueError((i, seed, mode, "expected one direct walk"))
                    rows.append(dict(index=i, seed=seed, mode=mode, moves=int(moves[1]), cpu=float(cost[0])))
    out.write_text(json.dumps(dict(old=sha256(old.read_bytes()).hexdigest(),
                                   current=sha256(solver.read_bytes()).hexdigest(), rows=rows),
                              separators=(",", ":"))+"\n")


def report(path):
    rows = json.loads(path.read_text())["rows"]
    keys = {(i, s, m) for i in range(10) for s in (419, 420, 421) for m in MODES}
    if len(rows) != len(keys) or keys != {(r["index"], r["seed"], r["mode"]) for r in rows}:
        raise ValueError("incomplete probe")
    for mode in MODES:
        runs = [r for r in rows if r["mode"] == mode]
        print(mode, "moves", sum(r["moves"] for r in runs),
              "total CPU %.6f" % sum(r["cpu"] for r in runs),
              "median ns/flip %.2f" % median(r["cpu"]*1e9/r["moves"] for r in runs))


if __name__ == "__main__":
    if len(sys.argv) == 3:
        probe(Path(sys.argv[1]), Path(sys.argv[2]))
    report(Path(sys.argv[-1]))
