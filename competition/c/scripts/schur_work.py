"""Conflict-limited Kissat controls on the Schur formula missed by BSAT."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
from hashlib import sha256
import json
import lzma
from pathlib import Path
import re
import subprocess
import tempfile
import time

from propagation import load_case
from suite_runner import verify_model_streaming

CAP = 600000
SEEDS = {1: (1829, 1921, 1922, 1923), 2: (1829, 1924, 1931, 1932)}
MODES = ("default", "randec", "phase", "target", "rephase", "eliminate", "vivify", "stable")
COUNTERS = ("conflicts", "decisions", "propagations", "restarts", "random_sequences",
            "walk_steps", "rephased", "switched", "reordered", "vivified", "eliminated", "units")


def collect(path, root, exe, host):
    data = lzma.decompress(load_case("wide", 38, root))
    digest = sha256(exe.read_bytes()).hexdigest()

    def run(job):
        core, pos = job
        seed = SEEDS[host][pos]
        mode = MODES[(core + 3*pos + 4*(host-1)) % 8]
        flags = [] if mode == "default" else [f"--{mode}=0"]
        with tempfile.TemporaryDirectory() as tmp:
            cnf, proof = Path(tmp)/"input.cnf", Path(tmp)/"proof.drat"
            cnf.write_bytes(data)
            start = time.monotonic()
            p = subprocess.run(["taskset", "-c", str(core), exe, "-s", *flags,
                                f"--seed={seed}", f"--conflicts={CAP}", cnf, proof],
                               text=True, capture_output=True, timeout=240)
            seconds = round(time.monotonic()-start, 6)
            if p.returncode not in (0, 10) or p.stderr:
                raise ValueError((mode, seed, p.returncode, p.stderr))
            if p.returncode and not verify_model_streaming(cnf, p.stdout)[0]:
                raise ValueError(("bad model", mode, seed))
            model = "\n".join(re.findall("^v .*", p.stdout, re.M))
            stats = dict(re.findall(r"^c (\w+):\s+(\d+)\b", p.stdout, re.M))
            row = dict(core=core, seed=seed, mode=mode, host=host, solver=digest,
                       model=sha256(model.encode()).hexdigest(), seconds=seconds, status=p.returncode)
            row.update({key: int(stats[key]) for key in COUNTERS})
            print(host, seed, mode, p.returncode, row["conflicts"], seconds, flush=True)
            return row

    with gzip.open(path, "xt") as f, ThreadPoolExecutor(8) as pool:
        for pos in range(len(SEEDS[host])):
            for row in pool.map(run, [(core, pos) for core in range(8)]):
                f.write(json.dumps(row)+"\n")


def validate(rows, host):
    expected = {(seed, MODES[(core + 3*pos + 4*(host-1)) % 8]): core
                for pos, seed in enumerate(SEEDS[host]) for core in range(8)}
    disabled = {"eliminate": "eliminated", "vivify": "vivified", "randec": "random_sequences",
                "rephase": "rephased", "stable": "switched"}
    for row in rows:
        key = row["seed"], row["mode"]
        if (row["host"] != host or key not in expected or row["core"] != expected.pop(key)
                or row["solver"] != rows[0]["solver"] or not re.fullmatch("[0-9a-f]{64}", row["solver"])):
            raise ValueError(("wrong job or build", key))
        if (row["status"] not in (0, 10) or not 0 < row["seconds"] <= 240
                or not re.fullmatch("[0-9a-f]{64}", row["model"])
                or (row["model"] == sha256(b"").hexdigest()) != (row["status"] == 0)
                or any(not isinstance(row[k], int) or row[k] < 0 for k in COUNTERS)
                or (not row["status"] and row["conflicts"] < CAP)
                or row.get(disabled.get(row["mode"]), 0)):
            raise ValueError(("invalid result", key))
    if expected:
        raise ValueError("incomplete Schur comparison")


def read(paths, host=None):
    hosts = (host,) if host else (1, 2)
    if len(paths) != len(hosts):
        raise ValueError("provide two archives in host order or one with --host")
    rows = []
    for machine, path in zip(hosts, paths):
        with gzip.open(path, "rt") as f:
            batch = list(map(json.loads, f))
        validate(batch, machine)
        rows.extend(batch)
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archives", nargs="+", type=Path)
    p.add_argument("--host", type=int, choices=(1, 2))
    p.add_argument("--collect", type=Path, nargs=2, metavar=("ROOT", "KISSAT"))
    args = p.parse_args()
    if args.collect:
        if not args.host or len(args.archives) != 1:
            p.error("collection needs one output path and --host")
        collect(args.archives[0], *args.collect, args.host)
    rows = read(args.archives, args.host)
    for mode in MODES:
        results = [r for r in rows if r["mode"] == mode]
        hits = [(r["host"], r["seed"], r["conflicts"]) for r in results if r["status"]]
        print(mode, len(hits), "of", len(results), "solved (host, seed, conflicts)", hits)


if __name__ == "__main__":
    main()
