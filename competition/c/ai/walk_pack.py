"""Fresh walk transfer panel, separate from training, evolution and development."""
from hashlib import sha256
import json
import lzma
from pathlib import Path
import random
import sys
from corpus import dimacs
from walk_data import formula


def case(i):
    # One problem of each type per worker core.
    if i < 18:
        n = (1500, 3000, 4500, 6000, 7500, 9000)[i % 6]
        return "planted", n, formula(30000+i, n, 4.5)[1]
    rng = random.Random(71000+i)
    if i < 36:
        # The number of true literals has mean 1.5, so the hidden solution
        # has no expected majority polarity. Every clause remains satisfiable.
        n = (80, 110, 140, 170, 200, 230)[i % 6]
        target = [rng.choice((-1, 1)) for _ in range(n+1)]
        clauses = []
        for _ in range(round(4.25*n)):
            group = rng.sample(range(1, n+1), 3)
            k = rng.choice((1, 2))
            clauses.append([x*target[x]*(1 if j < k else -1) for j, x in enumerate(group)])
        return "balanced", n, clauses
    n = (90, 120, 150, 180, 210, 240)[i % 6]
    clauses = [[x*rng.choice((-1, 1)) for x in rng.sample(range(1, n+1), 3)]
               for _ in range(round(4.28*n))]
    return "uniform", n, clauses


def make(folder):
    folder.mkdir(exist_ok=True)
    rows = []
    for i in range(54):
        family, n, clauses = case(i)
        data = lzma.compress(dimacs(n, clauses).encode(), preset=1)
        name = f"walk-{family}-{i}"
        (folder/(name+".cnf.xz")).write_bytes(data)
        rows.append(dict(family=family, gbd=name, sha256=sha256(data).hexdigest()))
    manifest = (json.dumps(rows, indent=2)+"\n").encode()
    (folder/"manifest.json").write_bytes(manifest)
    print(sha256(manifest).hexdigest())


if __name__ == "__main__":
    make(Path(sys.argv[1])/"walk")
