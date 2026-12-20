"""Kissat controls on the transfer97 losses at the original seed."""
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
from schur_work import COUNTERS
from suite_runner import checker_verified, verify_model_streaming

CAP = {42: 100000, 75: 50000, 78: 330000}
MODES = ("default", "randec", "phase", "chrono", "stable", "eliminate", "vivify", "rephase", "factor")
SEED = 2091


def collect(path, root, exe, checker):
    digest = sha256(exe.read_bytes()).hexdigest()

    def run(job):
        i, mode = job
        flags = [] if mode == "default" else [f"--{mode}=0"]
        with tempfile.TemporaryDirectory() as tmp:
            cnf, proof = Path(tmp)/"input.cnf", Path(tmp)/"out.drat"
            cnf.write_bytes(lzma.decompress(load_case("transfer97", i, root)))
            p = subprocess.run([exe, "-s", f"--seed={SEED}", *flags,
                                f"--conflicts={CAP[i]}", cnf, proof],
                               capture_output=True, text=True, timeout=240)
            if p.stderr or p.returncode not in (0, 10, 20):
                raise ValueError((job, p.stderr))
            certificate = ""
            if p.returncode == 10:
                if not verify_model_streaming(cnf, p.stdout)[0]:
                    raise ValueError(("invalid model", job))
                model = "\n".join(re.findall("^v .*", p.stdout, re.M))
                certificate = sha256(model.encode()).hexdigest()
            elif p.returncode == 20:
                check = subprocess.run([checker, cnf, proof], capture_output=True, text=True, timeout=1200)
                if not checker_verified(check.stdout, check.stderr, check.returncode):
                    raise ValueError(("invalid proof", job))
                certificate = sha256(proof.read_bytes()).hexdigest()
            stats = dict(re.findall(r"^c (\w+):\s+(\d+)\b", p.stdout, re.M))
            row = dict(index=i, mode=mode, seed=SEED, status=p.returncode,
                       certificate=certificate, solver=digest)
            row.update({k: int(stats[k]) for k in COUNTERS})
            print(i, mode, p.returncode, row["conflicts"], flush=True)
            return row

    with gzip.open(path, "xt") as fp, ThreadPoolExecutor(4) as pool:
        for r in pool.map(run, [(i, m) for m in MODES for i in CAP]):
            fp.write(json.dumps(r)+"\n")


def read(path):
    expected = {(i, m) for i in CAP for m in MODES}
    builds, rows = set(), []
    disabled = {"randec": "random_sequences", "vivify": "vivified",
                "rephase": "rephased", "eliminate": "eliminated"}
    with gzip.open(path, "rt") as fp:
        for r in map(json.loads, fp):
            i, mode = key = r["index"], r["mode"]
            if (key not in expected or r["seed"] != SEED
                    or not re.fullmatch("[0-9a-f]{64}", r["solver"])
                    or r["status"] not in (0, 20 if i == 78 else 10)
                    or (not r["status"] and (r["conflicts"] < CAP[i] or r["certificate"]))
                    or (r["status"] and not re.fullmatch("[0-9a-f]{64}", r["certificate"]))
                    or r.get(disabled.get(mode), 0)
                    or any(r[k] < 0 for k in COUNTERS)):
                raise ValueError(key)
            expected.remove(key)
            builds.add(r["solver"])
            rows.append(r)
    if expected or len(builds) != 1:
        raise ValueError("incomplete panel or inconsistent build")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--collect", nargs=3, type=Path, metavar=("ROOT", "KISSAT", "DRAT_TRIM"))
    args = parser.parse_args()
    if args.collect:
        collect(args.archive, *args.collect)
    for r in read(args.archive):
        print(r["index"], r["mode"], r["status"], *(r[k] for k in COUNTERS))
