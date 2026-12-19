"""Measure owned watch capacity at fixed work and check exact proof parity."""
from concurrent.futures import ProcessPoolExecutor
import argparse
import csv
import json
import lzma
import math
from pathlib import Path
import random
import re
from statistics import median
import subprocess
import sys
import tempfile

from general_eval import SOLVER
from paired import paired_reduction
from study import BASE, digest


MODES = {
    "default": ["--profile", "default"],
    "compact": ["--profile", "compact"],
    "lean": ["--profile", "lean"],
    "cache": ["--watch-cache"],
    "tight-only": ["--profile", "watch-tight", "--no-watch-cache"],
    "watch-tight": ["--profile", "watch-tight"],
}


def compare(item):
    folder, case, tight = item
    source = folder/(case["gbd"]+".cnf.xz")
    if digest(source) != case["sha256"]:
        raise ValueError(source)
    rows = [{"gbd": case["gbd"]} for _ in range(3 if tight else 1)]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"input.cnf"
        path.write_bytes(lzma.decompress(source.read_bytes()))
        reference = None
        rng = random.Random(case["gbd"])
        trials = []
        for i, row in enumerate(rows):
            modes = ["default", "compact"]
            if tight:
                row["repeat"] = i
                modes = list(MODES)
                rng.shuffle(modes)
            trials.extend((row, mode) for mode in modes)
        for row, mode in trials:
            proof = path.with_suffix(".drat")
            proof.unlink(missing_ok=True)
            p = subprocess.run([SOLVER, *MODES[mode], "-c", "300", "--accounting", "--stats",
                                "--binary-proof", "--proof", proof, path],
                               capture_output=True, text=True, timeout=120)
            if p.returncode not in (0, 10, 20):
                raise ValueError((source, p.stderr))
            model = [line for line in p.stdout.splitlines() if line.startswith("v ")]
            counters = re.findall(r"^c (?:Decisions|Propagations|Conflicts) +: (\d+)", p.stdout, re.M)
            signature = p.returncode, model, counters, digest(proof)
            if len(counters) != 3 or (reference and signature != reference):
                raise ValueError(("search mismatch", source, mode))
            reference = signature
            sizes = re.findall(r"^c Owned capacity watches: (\d+)", p.stdout, re.M)
            row[mode] = int(sizes[-1])
            if tight:
                row[mode+"_initial"] = int(sizes[0])
                for phase in ("parse", "propagate"):
                    values = re.findall(r"^c Inclusive phase "+phase+r": ([0-9.]+) seconds", p.stdout, re.M)
                    row[mode+"_"+phase] = float(values[-1])
                row["proof_sha256"] = signature[3]
                row["result"] = p.returncode
                row["propagations"] = int(re.findall(r"^c Propagations +: (\d+)", p.stdout, re.M)[0])
    return rows


def report(path):
    manifest = Path(__file__).parent/"results/study-baseline.json"
    if digest(manifest) != BASE:
        raise ValueError("incorrect manifest")
    cases = {c["gbd"]: c["family"] for c in json.loads(manifest.read_text())}
    blocks = {key: {} for key in cases}
    with path.open() as fp:
        for row in csv.DictReader(fp):
            block = blocks[row["gbd"]]
            repeat = int(row["repeat"])
            if repeat in block or repeat not in range(3):
                raise ValueError("invalid repetition")
            block[repeat] = row
    totals = {mode: [0, 0, 0, 0] for mode in MODES}
    paired = {}
    for i, (gbd, block) in enumerate(blocks.items()):
        rows = list(block.values())
        if len(rows) != 3:
            raise ValueError(("incomplete case", gbd))
        for field in ("proof_sha256", "propagations", "result", *MODES, *(m+"_initial" for m in MODES)):
            if len({row[field] for row in rows}) != 1:
                raise ValueError(("inconsistent search", gbd, field))
        if not re.fullmatch("[a-f0-9]{64}", rows[0]["proof_sha256"]) or int(rows[0]["result"]) not in (0, 10, 20):
            raise ValueError(("invalid result", gbd))
        times = {}
        for mode, total in totals.items():
            for j, suffix in enumerate(("_initial", "", "_parse", "_propagate")):
                values = [float(row[mode+suffix]) for row in rows]
                if not all(math.isfinite(x) and x >= 0 for x in values):
                    raise ValueError(("invalid measurement", gbd, mode))
                total[j] += median(values)
                if suffix == "_propagate":
                    times[mode] = {"propagate": median(values)}
        paired[cases[gbd], i, 0] = times
    print("mode          initial bytes  final bytes  parse (s)  propagation (s)")
    for mode, (initial, final, parse, prop) in totals.items():
        print(f"{mode:12} {initial:14.0f} {final:12.0f} {parse:10.4f} {prop:16.4f}")
    for mode, ref in [("watch-tight", "default"), ("tight-only", "default"),
                      ("cache", "default"), ("watch-tight", "tight-only")]:
        print(mode, "vs", ref, "propagation CPU reduction %.2f%% [%.2f, %.2f]" %
              paired_reduction(paired, mode, ref, "propagate"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="baseline directory or a --tight CSV for --report")
    parser.add_argument("--report", action="store_true", help="summarize a completed --tight experiment")
    parser.add_argument("--tight", action="store_true", help="compare all six settings in three shuffled rounds")
    args = parser.parse_args()
    if args.report:
        report(args.path)
        sys.exit()
    folder = args.path
    path = folder/"manifest.json"
    if digest(path) != BASE:
        raise ValueError("incorrect pack")
    with ProcessPoolExecutor(6) as pool:
        batches = pool.map(compare, [(folder, case, args.tight) for case in json.loads(path.read_text())])
        rows = [row for batch in batches for row in batch]
    writer = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
