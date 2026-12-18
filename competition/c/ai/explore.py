"""Screen opt-in solver settings on a development input with checked answers."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import itertools
import json
from pathlib import Path
import tempfile

from evaluate import trial, parse_cnf


def candidates():
    for prep, search in itertools.product(
            ["", "--no-probing", "--equiv --equiv-budget 10000000",
             "--elim --elim-max-occ 32", "--preprocess-budget 0", "--no-sym --no-sbva"],
            ["", "--stable-conflicts", "--no-alternating", "--lrb", "--luby-restart",
             "--ai-reuse", "--ai-order --ai-phase", "--no-chrono"]):
        yield prep.split() + search.split()


def main(cfg):
    data = cfg.input.read_bytes()
    n, clauses = parse_cnf(data.decode())
    print("input SHA256", hashlib.sha256(data).hexdigest(), flush=True)

    def test(flags):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "case.cnf"
            path.write_bytes(data)
            result, cost = trial(cfg, "bsat", flags, cfg.seed, path, n, clauses)
            return dict(flags=flags, status=result, par2=cost, seed=cfg.seed)

    answers = set()
    with cfg.out.open("w") as fp, ThreadPoolExecutor(cfg.jobs) as pool:
        for row in pool.map(test, candidates()):
            if row["status"]:
                answers.add(row["status"])
                if len(answers) > 1:
                    raise ValueError("inconsistent results")
                print(row, flush=True)
            print(json.dumps(row), file=fp, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("--solver", default="bin/bsat")
    parser.add_argument("--checker", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--jobs", type=int, default=8)
    parser.add_argument("--seconds", type=float, default=12)
    main(parser.parse_args())
