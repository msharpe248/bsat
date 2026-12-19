"""Generate signed, permuted graceful-label CNFs with two encodings."""
from itertools import combinations, count
import random


def graphs():
    for size in (8, 10, 12, 14):
        yield "path", size, [(i, i+1) for i in range(size)]
    for size in (8, 11, 12, 15):
        yield "cycle", size, [(i, (i+1) % size) for i in range(size)]
    for m, n in ((3, 3), (3, 4), (3, 5), (4, 4)):
        yield "bipartite", 10*m+n, [(x, m+y) for x in range(m) for y in range(n)]
        yield "grid", 10*m+n, [(v, v+d) for v in range(m*n) for d in (1, n)
                               if (v % n < n-1 if d == 1 else v+n < m*n)]


def generate(edges, split, seed):
    """Require distinct labels 0..m and every difference 1..m exactly once."""
    rng = random.Random(seed)
    vertices = 1 + max(max(e) for e in edges)
    m = len(edges)
    ids = count(1)
    inputs = [[next(ids) for _ in range(m+1)] for _ in range(vertices)]
    outputs = [[next(ids) for _ in range(m)] for _ in edges]
    clauses = inputs + outputs + list(map(list, zip(*outputs)))
    for row in clauses + list(zip(*inputs)):
        clauses.extend([-x, -y] for x, y in combinations(row, 2))
    if split:
        # The high halves of the input domains constrain the direction
        # of the difference. Equal halves leave both directions open.
        high = [next(ids) for _ in inputs]
        for row, bit in zip(inputs, high):
            clauses.extend([-x, bit if a > m//2 else -bit] for a, x in enumerate(row))
    for (u, v), row in zip(edges, outputs):
        if split:
            gate = next(ids)
            clauses.extend([[-high[u], high[v], gate], [high[u], -high[v], -gate]])
        for a, x in enumerate(inputs[u]):
            for b, y in enumerate(inputs[v]):
                if a == b:
                    continue
                z = row[abs(a-b)-1]
                if split:
                    direction = gate if a > b else -gate
                    clauses.extend([[-x, -y, direction], [-x, -y, -direction, z]])
                else:
                    clauses.append([-x, -y, z])
    n = next(ids)-1
    perm = list(range(1, n+1))
    rng.shuffle(perm)
    perm = [0] + [rng.choice((x, -x)) for x in perm]
    rows = [[perm[abs(x)] * (1 if x > 0 else -1) for x in c] for c in clauses]
    for row in rows:
        rng.shuffle(row)
    rng.shuffle(rows)
    return n, rows


def cases(pinned):
    if pinned:
        import lzma
        from pathlib import Path
        from competition import inputs
        from validate import parse_cnf
        pack, i, case = next(inputs({"satcomp-multiseed": (83,)}))
        n, rows = parse_cnf(lzma.decompress(Path(case["abs_path"]).read_bytes()).decode())
        yield pack, i, n, rows
        return
    for family, index, edges in graphs():
        for split in (False, True):
            n, rows = generate(edges, split, f"{family}-{index}-{int(split)}")
            yield family + ("-split" if split else "-direct"), index, n, rows


def compare(cfg):
    import json
    import tempfile
    from pathlib import Path
    from corpus import dimacs
    from evaluate import trial, summarize
    modes = {"competition": [], "labels": ["--label-tables"], "kissat": []}
    results = []
    rng = random.Random(712)
    with tempfile.TemporaryDirectory() as tmp, cfg.out.open("w") as log:
        path = Path(tmp)/"input.cnf"
        for family, index, n, rows in cases(cfg.pinned):
            path.write_text(dimacs(n, rows))
            for seed in cfg.seeds:
                for name in rng.sample(list(modes), len(modes)):
                    status, score = trial(cfg, name, modes[name], seed, path, n, rows)
                    if status == 20:
                        raise ValueError(f"Unexpected UNSAT on {family}/{index}")
                    results.append(dict(family=family, index=index, seed=seed,
                                        mode=name, status=status, par2=score))
                    print(json.dumps(results[-1]), file=log, flush=True)
    summarize(modes, results)


if __name__ == "__main__":
    import argparse
    from pathlib import Path
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pinned", action="store_true",
                        help="use the one archived graph-labeling case instead of generated graphs")
    parser.add_argument("--solver", default="bin/bsat")
    parser.add_argument("--kissat", required=True)
    parser.add_argument("--checker", required=True)
    parser.add_argument("--seconds", type=float, default=1)
    parser.add_argument("--seeds", type=int, nargs="+", default=[1, 2])
    parser.add_argument("--out", type=Path, required=True)
    cfg = parser.parse_args()
    if cfg.seconds <= 0 or len(set(cfg.seeds)) != len(cfg.seeds):
        parser.error("use a positive cutoff and distinct seeds")
    compare(cfg)
