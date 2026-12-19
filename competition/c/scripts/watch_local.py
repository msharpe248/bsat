"""Measure propagation and reduction CPU costs while requiring byte-identical search results."""
import argparse
import csv
from hashlib import sha256
import json
import lzma
from pathlib import Path
import random
import re
from statistics import median
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"ai"))
from study import BASE, CDCL_CASES, digest

MODES = {"default": [], "cache": ["--watch-cache"],
         "sweep": ["--profile", "watch-local", "--no-watch-cache"],
         "watch-local": ["--profile", "watch-local"]}
COUNTS = ("Conflicts", "Decisions", "Propagations", "Reductions", "Deleted clauses")
PHASES = ("propagate", "reduce", "search")
REPEATS = 3


def measure(folder):
    source = folder/"manifest.json"
    if digest(source) != BASE:
        raise ValueError("wrong input pack")
    cases = json.loads(source.read_text())
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"input.cnf"
        proof = path.with_suffix(".drat")
        for i in CDCL_CASES:
            case = cases[i]
            compressed = folder/(case["gbd"]+".cnf.xz")
            if digest(compressed) != case["sha256"]:
                raise ValueError(compressed)
            path.write_bytes(lzma.decompress(compressed.read_bytes()))
            rng = random.Random(601+i)
            for rep in range(REPEATS):
                order = list(MODES)
                rng.shuffle(order)
                for mode in order:
                    proof.unlink(missing_ok=True)
                    run = subprocess.run([ROOT/"bin/bsat", *MODES[mode], "--seed=601", "-c", "20000",
                                          "--accounting", "--stats", "--binary-proof", "--proof", proof, path],
                                         capture_output=True, text=True, timeout=180)
                    if run.returncode not in (0, 10, 20):
                        raise ValueError((i, mode, run.stderr))
                    row = dict(index=i, repeat=rep, mode=mode, status=run.returncode, proof=digest(proof))
                    model = [l for l in run.stdout.splitlines() if l.startswith("v ")]
                    row["model"] = sha256("\n".join(model).encode()).hexdigest()
                    for key in COUNTS:
                        row[key] = int(re.findall(r"^c "+key+r" +: (\d+)", run.stdout, re.M)[-1])
                    for phase in PHASES:
                        row[phase] = float(re.findall(r"^c Inclusive phase "+phase+r": ([0-9.]+) seconds",
                                                      run.stdout, re.M)[-1])
                    yield row


def report(rows):
    expected = {(i, rep, m) for i in CDCL_CASES for rep in range(REPEATS) for m in MODES}
    seen = {}
    for row in rows:
        i, rep, m = int(row["index"]), int(row["repeat"]), row["mode"]
        expected.remove((i, rep, m))
        signature = tuple(row[k] for k in ("status", "proof", "model", *COUNTS))
        if seen.setdefault(i, signature) != signature:
            raise ValueError(("different search result", i, rep, m))
        if int(row["status"]) not in (0, 10, 20) or any(not 0 <= float(row[p]) < 180 for p in PHASES):
            raise ValueError("invalid outcome")
    if expected:
        raise ValueError("missing runs")
    print("mode", *PHASES)
    for mode in MODES:
        times = [sum(median(float(r[p]) for r in rows if int(r["index"]) == i and r["mode"] == mode)
                     for i in CDCL_CASES) for p in PHASES]
        print(mode, *(round(t, 6) for t in times))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--collect", type=Path, help="directory with pinned baseline inputs")
    args = parser.parse_args()
    if args.collect:
        rows = list(measure(args.collect))
        report(rows)
        with args.csv.open("x") as fp:
            writer = csv.DictWriter(fp, list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    else:
        with args.csv.open() as fp:
            report(list(csv.DictReader(fp)))
