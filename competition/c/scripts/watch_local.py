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
COMPARISON = {"reference": [], "default": [], "reference-local": MODES["watch-local"],
              "watch-local": MODES["watch-local"],
              "local-compact": [*MODES["watch-local"], "--compact-watches"]}
COUNTS = ("Conflicts", "Decisions", "Propagations", "Reductions", "Deleted clauses")
PHASES = ("propagate", "reduce", "search")
REPEATS = 3


def measure(folder, reference=None):
    modes = COMPARISON if reference else MODES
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
                order = list(modes)
                rng.shuffle(order)
                for mode in order:
                    proof.unlink(missing_ok=True)
                    solver = reference if mode.startswith("reference") else ROOT/"bin/bsat"
                    run = subprocess.run([solver, *modes[mode], "--seed=601", "-c", "20000",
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
                    if reference:
                        row["solver"] = digest(solver)
                        for key in ("watches", "total"):
                            row[key] = int(re.findall(r"^c Owned capacity "+key+r": (\d+)", run.stdout, re.M)[-1])
                    yield row


def report(rows):
    modes = COMPARISON if rows and "solver" in rows[0] else MODES
    binaries = {}
    expected = {(i, rep, m) for i in CDCL_CASES for rep in range(REPEATS) for m in modes}
    seen = {}
    for row in rows:
        i, rep, m = int(row["index"]), int(row["repeat"]), row["mode"]
        expected.remove((i, rep, m))
        if modes is COMPARISON:
            if (not re.fullmatch("[a-f0-9]{64}", row["solver"]) or
                    binaries.setdefault(m.startswith("reference"), row["solver"]) != row["solver"] or
                    not 0 < int(row["watches"]) <= int(row["total"])):
                raise ValueError("invalid build or memory measurement")
        signature = tuple(row[k] for k in ("status", "proof", "model", *COUNTS))
        if seen.setdefault(i, signature) != signature:
            raise ValueError(("different search result", i, rep, m))
        if int(row["status"]) not in (0, 10, 20) or any(not 0 <= float(row[p]) < 180 for p in PHASES):
            raise ValueError("invalid outcome")
    if expected:
        raise ValueError("missing runs")
    memory = ("watches", "total") if modes is COMPARISON else ()
    print("mode", *PHASES, *memory)
    for mode in modes:
        times = [sum(median(float(r[p]) for r in rows if int(r["index"]) == i and r["mode"] == mode)
                     for i in CDCL_CASES) for p in PHASES + memory]
        print(mode, *(round(t, 6) for t in times))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--collect", type=Path, help="directory with pinned baseline inputs")
    parser.add_argument("--reference", type=Path, help="also compare with the previous executable")
    args = parser.parse_args()
    if args.collect:
        rows = list(measure(args.collect, args.reference))
        report(rows)
        with args.csv.open("x") as fp:
            writer = csv.DictWriter(fp, list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    else:
        with args.csv.open() as fp:
            report(list(csv.DictReader(fp)))
