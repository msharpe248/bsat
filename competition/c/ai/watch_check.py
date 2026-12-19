"""Measure owned watch capacity at fixed work and check exact proof parity."""
from concurrent.futures import ProcessPoolExecutor
import csv
import json
import lzma
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from general_eval import SOLVER
from study import BASE, digest


def compare(item):
    folder, case = item
    source = folder/(case["gbd"]+".cnf.xz")
    if digest(source) != case["sha256"]:
        raise ValueError(source)
    row = {"gbd": case["gbd"]}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"input.cnf"
        path.write_bytes(lzma.decompress(source.read_bytes()))
        reference = None
        for mode in ("default", "compact"):
            proof = path.with_suffix(".drat")
            p = subprocess.run([SOLVER, "--profile", mode, "-c", "300", "--accounting", "--stats",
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
    return row


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    path = folder/"manifest.json"
    if digest(path) != BASE:
        raise ValueError("incorrect pack")
    with ProcessPoolExecutor(6) as pool:
        rows = list(pool.map(compare, [(folder, case) for case in json.loads(path.read_text())]))
    writer = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
