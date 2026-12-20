"""Reproduce the dense logistics comparison with fixed conflict budgets."""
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

from propagation import load_case
from suite_runner import checker_verified

SEEDS = (1, 2113)
LIMIT = 350000
MODES = {"kissat": [], "no-factor": ["--factor=0"], "no-eliminate": ["--eliminate=0"],
         "no-vivify": ["--vivify=0"], "no-stable": ["--stable=0"]}
# A conflict cap disables automatic factoring. Enable the pass explicitly.
BSAT = {"auto": ["--factor"], "skip": ["--no-auto-factor"],
        "double": ["--factor", "--factor-max-variables=2048"],
        "full": ["--factor", "--factor-max-variables=4096"]}
FIELDS = ("conflicts", "decisions", "propagations", "factored", "eliminated")
NAMES = ("Conflicts", "Decisions", "Propagations", "Factoring variables", "Eliminated variables")


def collect(path, root, solver, checker, kissat):
    builds = {exe: sha256(exe.read_bytes()).hexdigest() for exe in (solver, kissat)}
    data = lzma.decompress(load_case("refine", 29, root))

    def worker(job):
        seed, mode = job
        bsat = mode in BSAT
        exe = solver if bsat else kissat
        with tempfile.TemporaryDirectory() as tmp:
            cnf, proof = Path(tmp)/"input.cnf", Path(tmp)/"proof"
            cnf.write_bytes(data)
            options = ["--profile", "competition-auto", *BSAT[mode], "--stats",
                       "--binary-proof", "--proof", proof, cnf] if bsat else [
                           "--statistics", *MODES[mode], cnf, proof]
            p = subprocess.run([exe, f"--seed={seed}", f"--conflicts={LIMIT}", *options],
                               capture_output=True, text=True, timeout=240)
            if p.stderr or p.returncode not in (0, 20):
                raise ValueError((job, p.returncode, p.stderr))
            digest = ""
            if p.returncode:
                check = subprocess.run([checker, cnf, proof], capture_output=True, text=True, timeout=1200)
                if not checker_verified(check.stdout, check.stderr, check.returncode):
                    raise ValueError(("invalid proof", job))
                digest = sha256(proof.read_bytes()).hexdigest()
            stats = dict(re.findall(r"^c (.+?) *: +(\d+)\b", p.stdout, re.M))
            if mode == "skip":
                stats.setdefault("Factoring variables", "0")
            row = dict(seed=seed, mode=mode, solver=builds[exe],
                       status=p.returncode, proof=digest)
            row.update({k: int(stats[name]) for k, name in zip(FIELDS, NAMES if bsat else FIELDS)})
            print(mode, seed, row["status"], row["conflicts"], flush=True)
            return row

    with gzip.open(path, "xt") as out, ThreadPoolExecutor(4) as pool:
        for row in pool.map(worker, [(s, m) for m in (*MODES, *BSAT) for s in SEEDS]):
            out.write(json.dumps(row)+"\n")
    if any(sha256(exe.read_bytes()).hexdigest() != digest for exe, digest in builds.items()):
        raise ValueError("executable changed during collection")


def read(path):
    expected = {(m, s) for m in (*MODES, *BSAT) for s in SEEDS}
    builds, rows = {}, []
    with gzip.open(path, "rt") as fp:
        for row in map(json.loads, fp):
            mode, seed = key = row["mode"], row["seed"]
            bsat = mode in BSAT
            if (key not in expected or row["status"] not in (0, 20)
                    or not re.fullmatch(r"[0-9a-f]{64}", row["solver"])
                    or builds.setdefault(bsat, row["solver"]) != row["solver"]
                    or any(type(row[k]) is not int or row[k] < 0 for k in FIELDS)
                    or (not row["status"] and (row["proof"] or row["conflicts"] < LIMIT))
                    or (row["status"] and not re.fullmatch(r"[0-9a-f]{64}", row["proof"]))
                    or (mode in ("skip", "no-factor") and row["factored"])
                    or (mode == "no-eliminate" and row["eliminated"])):
                raise ValueError(("invalid result", key))
            expected.remove(key)
            rows.append(row)
    if expected or len(set(builds.values())) != 2:
        raise ValueError("missing runs or inconsistent builds")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--collect", type=Path, nargs=4, metavar=("ROOT", "BSAT", "CHECKER", "KISSAT"))
    args = parser.parse_args()
    if args.collect:
        collect(args.archive, *args.collect)
    print("mode seed status", *FIELDS)
    for r in read(args.archive):
        print(r["mode"], r["seed"], r["status"], *(r[k] for k in FIELDS))
