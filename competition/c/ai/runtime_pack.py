"""Reproducible 3-CNF panels and the eight static features available at deployment."""
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
import lzma
import math
from pathlib import Path
import random
import sys
from corpus import dimacs

FAMILIES = ("planted", "balanced", "uniform", "weak")
SIZES = {"planted": (1200, 3000, 5000, 7500, 10000, 12000),
         "balanced": (100, 150, 200, 240, 280, 340),
         "uniform": (90, 120, 150, 180, 210, 240),
         "weak": (110, 135, 175, 215, 255, 300)}


def features(n, clauses):
    pos, neg = [0]*(n+1), [0]*(n+1)
    for c in clauses:
        for l in c:
            (pos if l > 0 else neg)[abs(l)] += 1
    imbalance = pure = tied = 0
    for a, b in zip(pos[1:], neg[1:]):
        imbalance += (a-b)**2/max(1, a+b)
        pure += min(a, b) == 0
        tied += a == b
    hist = [0]*4
    for c in clauses:
        hist[sum((pos[abs(l)] >= neg[abs(l)]) == (l > 0) for l in c)] += 1
    m = len(clauses)
    return [math.log2(n)/15, m/n-4.25, imbalance/n-1, pure/n, tied/n,
            hist[0]/m, hist[1]/m, hist[3]/m]


def case(job):
    folder, split, i = job
    rng = random.Random(f"wall-v1/{split}/{i}")
    family = FAMILIES[i % 4]
    n = SIZES[family][(i//4) % 6] + rng.randrange(0, 10)
    signs = [rng.choice((-1, 1)) for _ in range(n+1)]
    ratio = rng.uniform(3.95, 4.65)
    clauses = []
    while len(clauses) < round(n*ratio):
        group = rng.sample(range(1, n+1), 3)
        if family == "uniform":
            c = [v*rng.choice((-1, 1)) for v in group]
        else:
            k = rng.choice({"balanced": (1, 2), "planted": (1, 1, 1, 2, 2, 2, 3),
                            "weak": (1, 1, 1, 1, 2, 2, 2, 2, 3)}[family])
            c = [v*signs[v]*(1 if j < k else -1) for j, v in enumerate(group)]
        clauses.append(c)
    gbd = f"{split}-{family}-{i}"
    data = lzma.compress(dimacs(n, clauses).encode(), preset=1)
    (folder/(gbd+".cnf.xz")).write_bytes(data)
    return dict(family=family, gbd=gbd, sha256=sha256(data).hexdigest(),
                features=features(n, clauses))


def make(root):
    with ProcessPoolExecutor(6) as pool:
        for split, count in (("cost", 216), ("runtime", 72)):
            folder = root/split
            folder.mkdir(exist_ok=True)
            rows = list(pool.map(case, ((folder, split, i) for i in range(count))))
            data = (json.dumps(rows, indent=2)+"\n").encode()
            (folder/"manifest.json").write_bytes(data)
            print(split, sha256(data).hexdigest())


if __name__ == "__main__":
    make(Path(sys.argv[1]))
