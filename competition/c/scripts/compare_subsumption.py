"""Compare two builds on the 144 historical inputs, with equal work and proof parity."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
import gzip
import json
import lzma
from pathlib import Path
import random
import re
from statistics import median
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"ai"))
from study import BASE, digest

PHASES = ("pre_subsume", "preprocess", "search")
MODES = ("before", "after")


def measure(job):
    i, case, folder, binaries = job
    src = folder/(case["gbd"]+".cnf.xz")
    if digest(src) != case["sha256"]:
        raise ValueError(src)
    rows = []
    reference = None
    rng = random.Random(i)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"in.cnf"
        proof = path.with_suffix(".drat")
        path.write_bytes(lzma.decompress(src.read_bytes()))
        for rep in range(3):
            order = list(MODES)
            rng.shuffle(order)
            for mode in order:
                proof.unlink(missing_ok=True)
                run = subprocess.run([binaries[mode], "--stats", "--accounting", "-c", "300",
                                      "--binary-proof", "--proof", proof, path],
                                     capture_output=True, text=True, timeout=120)
                lines = re.findall(r"^v .*|^c (?:Conflicts|Decisions|Propagations|Subsumed clauses) +: \d+",
                                   run.stdout, re.M)
                sig = run.returncode, digest(proof), lines
                if run.returncode not in (0, 10, 20) or reference and sig != reference:
                    raise ValueError((i, mode, "different search", run.stderr))
                reference = sig
                row = dict(index=i, mode=mode, rep=rep, code=run.returncode, proof=sig[1])
                for phase in PHASES:
                    row[phase] = float(re.findall("Inclusive phase "+phase+r": ([0-9.]+)", run.stdout)[-1])
                rows.append(row)
    return rows


def report(rows):
    expected = {(i, m, rep) for i in range(144) for m in MODES for rep in range(3)}
    signatures, samples = {}, {}
    for row in rows:
        i, mode = int(row["index"]), row["mode"]
        expected.remove((i, mode, int(row["rep"])))
        sig = int(row["code"]), row["proof"]
        if sig[0] not in (0, 10, 20) or signatures.setdefault(i, sig) != sig:
            raise ValueError(("inconsistent results", i))
        for phase in PHASES:
            value = float(row[phase])
            if not 0 <= value < 120:
                raise ValueError(("invalid time", i))
            samples.setdefault((i, mode, phase), []).append(value)
    if expected:
        raise ValueError("missing runs")
    for phase in PHASES:
        a, b = ([median(samples[i, mode, phase]) for i in range(144)] for mode in MODES)
        print(phase, "before %.6f after %.6f saving %.2f%%" %
              (sum(a), sum(b), 100*(1-sum(b)/sum(a))), "lower", sum(y < x for x, y in zip(a, b)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--collect", type=Path, nargs=3, metavar=("BASELINE", "BEFORE", "AFTER"))
    args = parser.parse_args()
    if args.collect:
        folder, before, after = args.collect
        path = folder/"manifest.json"
        if digest(path) != BASE:
            raise ValueError("wrong input pack")
        jobs = [(i, case, folder, dict(before=before.resolve(), after=after.resolve()))
                for i, case in enumerate(json.loads(path.read_text()))]
        with ProcessPoolExecutor(4) as pool:
            rows = [row for batch in pool.map(measure, jobs) for row in batch]
        report(rows)
        with gzip.open(args.archive, "xt") as fp:
            writer = csv.DictWriter(fp, list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    else:
        with gzip.open(args.archive, "rt") as fp:
            report(list(csv.DictReader(fp)))
