"""Exact backbone labels from generated SAT inputs. Run after make shared."""
import ctypes as c
from functools import lru_cache
import gzip
import itertools
import json
from multiprocessing import Pool
from pathlib import Path
import random
import sys

FAMILIES = ("planted", "listcolor")
SPLITS = {"train": (0, 2048, 60), "test": (10000, 256, 90)}


def generate(family, index, n):
    rng = random.Random(f"backbone1/{family}/{index}/{n}")
    cnf = []
    if family == "planted":
        target = [rng.choice((-1, 1)) for _ in range(n)]
        while len(cnf) < round(4.5*n):
            clause = [x*rng.choice((-1, 1)) for x in rng.sample(range(1, n+1), 3)]
            if any(x*target[abs(x)-1] > 0 for x in clause):
                cnf.append(clause)
    elif family == "listcolor" and n % 3 == 0:
        colors = [rng.randrange(3) for _ in range(n//3)]
        for i, color in enumerate(colors):
            choices = [3*i+j+1 for j in range(3)]
            if rng.random() < .3:
                choices.pop((color+rng.choice([1, 2])) % 3)
            cnf.append(choices)
            cnf.extend([-x, -y] for x, y in itertools.combinations(range(3*i+1, 3*i+4), 2))
        edges = [(i, j) for i, j in itertools.combinations(range(n//3), 2) if colors[i] != colors[j]]
        for i, j in rng.sample(edges, min(len(edges), round(.78*n))):
            cnf.extend([-(3*i+k), -(3*j+k)] for k in (1, 2, 3))
    else:
        raise ValueError((family, n))
    # Signed permutations prevent a constant negative phase from exploiting
    # the one-hot encoding and keep all variants of a graph in one split.
    perm = [i*rng.choice((-1, 1)) for i in range(1, n+1)]
    rng.shuffle(perm)
    rng.shuffle(cnf)
    return [[perm[abs(v)-1]*(1 if v > 0 else -1) for v in row] for row in cnf]


@lru_cache(None)
def library():
    ext = "dylib" if sys.platform == "darwin" else "so"
    lib = c.CDLL(str(Path(__file__).resolve().parents[1]/f"bin/libbsat_release.{ext}"))
    ptr = c.c_void_p
    lib.bsat_create.argtypes = [c.c_uint32, c.c_uint32]
    lib.bsat_create.restype = ptr
    lib.bsat_add_clause.argtypes = lib.bsat_solve.argtypes = [ptr, c.POINTER(c.c_int), c.c_size_t]
    lib.bsat_value.argtypes = [ptr, c.c_int]
    lib.bsat_destroy.argtypes = [ptr]
    lib.bsat_destroy.restype = None
    return lib


def backbone(n, cnf):
    """Intersect models until no candidate can be flipped by another model."""
    lib = library()
    s = lib.bsat_create(1, 1)
    if not s:
        raise MemoryError

    def add(row):
        if not lib.bsat_add_clause(s, (c.c_int*len(row))(*row), len(row)):
            raise ValueError("cannot add clause")

    try:
        for row in cnf:
            add(row)
        current = None
        while True:
            status = lib.bsat_solve(s, None, 0)
            if status == 20 and current is not None:
                break
            if status != 10:
                raise ValueError(("expected SAT or complete backbone", status))
            model = {lib.bsat_value(s, i) for i in range(1, n+1)}
            if not all(any(l in model for l in row) for row in cnf):
                raise ValueError("invalid assignment")
            updated = model-{0} if current is None else current & model
            if updated == current:
                raise ValueError("blocking clause violated")
            current = updated
            if not current:
                break
            add([-v for v in sorted(current)])
        return [int(i in current)-int(-i in current) for i in range(1, n+1)]
    finally:
        lib.bsat_destroy(s)


def instance(args):
    family, split, i, n = args
    cnf = generate(family, i, n)
    return dict(family=family, split=split, index=i, clauses=cnf, labels=backbone(n, cnf))


if __name__ == "__main__":
    with Pool(6) as pool, gzip.GzipFile(sys.argv[1], "wb", mtime=0) as out:
        for family in FAMILIES:
            for split, (start, count, size) in SPLITS.items():
                tasks = [(family, split, i, size) for i in range(start, start+count)]
                total = 0
                for row in pool.imap(instance, tasks, chunksize=8):
                    total += sum(map(abs, row["labels"]))
                    out.write((json.dumps(row, separators=(",", ":"))+"\n").encode())
                print(family, split, count, total, flush=True)
