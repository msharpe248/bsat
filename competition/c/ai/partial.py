"""Collect partial states using only variables from independently checked models."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import json
from pathlib import Path
import subprocess
import tempfile

from corpus import dimacs, check_model, generate


def capture(solver, key):
    family, index = key
    n, clauses = generate(family, index, large=True)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"sample.cnf"
        path.write_text(dimacs(n, clauses))
        p = subprocess.run([solver, "--training-trace", "--preprocess-budget", "0",
                            "--seed", str(index+1), "-c", "6000", path],
                           capture_output=True, text=True, timeout=60)
    if p.returncode in (0, 20):
        return
    if p.returncode != 10:
        raise ValueError((key, p.returncode, p.stderr))
    target = check_model(n, clauses, p.stdout)
    samples = []
    for line in p.stdout.splitlines():
        if line.startswith("c partial "):
            _, _, v, *features = line.split()
            if 1 <= int(v) <= n:
                samples.append([*map(float, features), target[int(v)-1]])
    if samples:
        return dict(family=family, index=index, samples=samples)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--solver", default="bin/bsat")
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    keys = [(f, i) for i in range(200, 360)
            for f in ("uniform", "planted", "coloring", "latin", "queens", "timetable")]
    with ProcessPoolExecutor(args.jobs) as pool, args.output.open("x") as out:
        for row in pool.map(partial(capture, args.solver), keys):
            if row:
                print(json.dumps(row), file=out, flush=True)
