"""Build disjoint graph batches and retain search events in disposable storage."""
from collections import Counter
import gzip
import hashlib
import json
import multiprocessing
from pathlib import Path
import subprocess
import sys
import tempfile
import zlib

import numpy as np

from collect import SOLVER
from corpus import check_model, dimacs
from general_corpus import FAMILIES, COUNT, formula

DATA = Path("scratch/general")


def graph(n, clauses):
    sizes = np.array(list(map(len, clauses)), dtype=np.int32)
    lit = np.array([v for c in clauses for v in c], dtype=np.int32)
    cid = np.repeat(np.arange(len(clauses), dtype=np.int32), sizes)
    var = abs(lit)-1
    pos = lit > 0
    length = sizes[cid]
    fraction = np.bincount(cid, pos)[cid] / length
    degree = np.bincount(var, minlength=n)

    def mean(weights):
        return np.bincount(var, weights, minlength=n) / np.maximum(1, degree)

    x = np.column_stack([np.log1p(degree)/3, mean(pos), mean(length == 2),
                         mean(length == 3), mean(1/length), mean(pos/length),
                         mean(fraction), mean(np.where(pos, fraction, 1-fraction))])
    return x.astype('f'), lit, cid


def labels(n, clauses, status, trace):
    y = np.zeros((n, 6), dtype='f')
    if status == 10:
        y[:, 0] = check_model(n, clauses, trace)
        y[:, 3] = 1
    jumps, credit, used = [], [], []
    for line in trace.splitlines():
        if line.startswith("c jump "):
            jumps.extend(map(int, line.split()[6:]))
        elif line.startswith("c credit "):
            vs = list(map(int, line.split()[3:]))
            credit.extend(vs)
            if line.split()[2] == '1':
                used.extend(vs)
    if jumps:
        hits = np.bincount(jumps, minlength=n+1)[1:n+1]
        y[:, 1] = hits > hits.mean()
        y[:, 4] = 1
    if credit:
        total = np.bincount(credit, minlength=n+1)[1:n+1]
        y[:, 2] = np.bincount(used, minlength=n+1)[1:n+1] / np.maximum(total, 1)
        y[:, 5] = total > 0
    return y


def example(key):
    family, index, *extra = key
    if extra:
        expected, n, clauses = extra
    else:
        n, clauses = formula(family, index)
    content = dimacs(n, clauses)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"input.cnf"
        path.write_text(content)
        result = subprocess.run([SOLVER, "--training-trace", "--stats", "--preprocess-budget",
                                 "0", "--reduce-interval", "32", "-c", "384", path],
                                capture_output=True, text=True, timeout=30)
    status = result.returncode
    if status not in (0, 10, 20) or (extra and status and status != (10 if expected == "SAT" else 20)):
        raise ValueError((family, index, status, result.stderr))
    trace = result.stdout
    y = labels(n, clauses, status, trace)
    x, lit, cid = graph(n, clauses)
    canonical = sorted(tuple(sorted(c)) for c in clauses)
    digest = hashlib.sha256(str((n, canonical)).encode()).hexdigest()
    meta = [family, index, status, digest, trace.count("c jump "), trace.count("c restart "),
            trace.count("c credit "), trace.count("c credit 1 ")]
    return meta, x, y, lit, cid, zlib.compress(trace.encode(), 1)


def save(path, rows):
    xs, ys, lits, ids = [], [], [], []
    nv = nc = 0
    for _, x, y, lit, cid, _ in rows:
        xs.append(x)
        ys.append(y)
        lits.append(lit + np.sign(lit)*nv)
        ids.append(cid + nc)
        nv += len(x)
        nc += int(cid[-1])+1
    np.savez(path, x=np.vstack(xs), y=np.vstack(ys), lit=np.concatenate(lits),
             cid=np.concatenate(ids), lengths=[len(x) for x in xs])


def collect(run):
    DATA.mkdir(exist_ok=True)
    (DATA/"complete.json").unlink(missing_ok=True)
    for pattern in ("train-*.npz", "valid-*.npz"):
        for stale in DATA.glob(pattern):
            stale.unlink()
    keys = [(f, i) for i in range(COUNT) for f in FAMILIES]
    with gzip.open(SOLVER.parents[1]/'supplement.jsonl.gz', 'rt') as stream:
        keys.extend(map(json.loads, stream))
    counts, seen = Counter(), set()
    batches = {"train": [], "valid": []}
    with multiprocessing.Pool(14) as pool, gzip.open(run/"manifest.gz", "wt") as manifest, \
            (DATA/"events.bin").open("wb") as events:
        for j, row in enumerate(pool.imap(example, keys, chunksize=12), 1):
            (f, i, status, digest, jumps, restarts, credit, used), *_, record = row
            if digest in seen:
                raise ValueError(("duplicate", f, i))
            seen.add(digest)
            split = "valid" if f in FAMILIES and i >= 9500 else "train"
            print(json.dumps(row[0]+[split, events.tell(), len(record)]), file=manifest)
            events.write(record)
            counts.update({split: 1, str(status): 1, "jumps": jumps, "restarts": restarts,
                           "samples": credit, "used": used})
            batch = batches[split]
            if extra_case := (f not in FAMILIES):
                if batch:
                    save(DATA/f"{split}-{j:06}-tail.npz", batch)
                    batch.clear()
            batch.append(row)
            if len(batch) == 128 or extra_case:
                save(DATA/f"{split}-{j:06}.npz", batch)
                batch.clear()
            if j % 10000 == 0:
                print(j, counts)
        for split, batch in batches.items():
            if batch:
                save(DATA/f"{split}-last.npz", batch)
    (DATA/"complete.json").write_text(json.dumps(counts))
    print("complete", counts)


if __name__ == "__main__":
    collect(Path(sys.argv[1]))
