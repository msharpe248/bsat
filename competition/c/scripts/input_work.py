"""Compare parser CPU time with exact input checks on the 55-family panel."""
import argparse
import gzip
from hashlib import sha256
import json
import lzma
import math
from pathlib import Path
import re
import subprocess
import tempfile

from matrix_work import inputs_for, panel
from propagation import load_case


def indices():
    return sorted(i for host in (1, 2) for _, i, _ in panel(host, "families")[0])


def collect(path, root, bench):
    digest = sha256(bench.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory() as folder, gzip.open(path, "xt") as f:
        cnf = Path(folder)/"input.cnf"
        for i in indices():
            cnf.write_bytes(lzma.decompress(load_case("combined", i, root)))
            p = subprocess.run([bench, cnf], check=True, capture_output=True, text=True, timeout=60)
            for order, line in enumerate(p.stdout.splitlines()):
                size, slow, fast = line.split()
                row = dict(index=i, order=order, size=int(size), build=digest,
                           regular=float(slow), fast=float(fast))
                f.write(json.dumps(row)+"\n")


def read(path):
    with gzip.open(path, "rt") as f:
        rows = list(map(json.loads, f))
    expected = [(i, j) for i in indices() for j in range(2)]
    if [(r["index"], r["order"]) for r in rows] != expected:
        raise ValueError("incomplete or reordered timing panel")
    sizes = {}
    for r in rows:
        if (r["build"] != rows[0]["build"] or not re.fullmatch("[a-f0-9]{64}", r["build"])
                or type(r["size"]) is not int or not 0 < r["size"] == sizes.setdefault(r["index"], r["size"])
                or any(not math.isfinite(r[k]) or r[k] <= 0 for k in ("regular", "fast"))):
            raise ValueError(("invalid comparison", r["index"]))
    return rows


def report(rows):
    pack = inputs_for("combined")
    families = {}
    for row in rows:
        name = pack[row["index"]]["family"]
        families.setdefault(name, []).append(row)

    def times(batch):
        return tuple(sum(r[key] for r in batch) / 2 for key in ("regular", "fast"))

    regular, fast = times(rows)
    print("inputs regular-seconds fast-seconds reduction-percent")
    print(len(rows)//2, round(regular, 4), round(fast, 4), round(100*(1-fast/regular), 2))
    print("families faster", sum(times(b)[0] > times(b)[1] for b in families.values()), len(families))
    print("inputs faster", sum(times(rows[i:i+2])[0] > times(rows[i:i+2])[1]
                               for i in range(0, len(rows), 2)))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    p.add_argument("--collect", type=Path, nargs=2, metavar=("PACK_ROOT", "BENCH"))
    args = p.parse_args()
    if args.collect:
        collect(args.archive, *args.collect)
    report(read(args.archive))
