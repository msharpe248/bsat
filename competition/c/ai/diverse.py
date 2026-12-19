"""Deterministic mixed CNFs. Each identity owns all of its solver trials."""
from hashlib import sha256
from itertools import combinations
import random

from corpus import dimacs, generate
from route_data import board, school

SEEN = ("uniform", "planted", "weak", "balanced", "coloring", "timetable", "school", "packing")
TRANSFER = ("nae", "latin")
FAMILIES = SEEN + TRANSFER
MODES = ("default", "router-rules", "random", "assignment")
SEEDS = (467, 479)
LIMIT = .15


def split(family, i):
    if i >= 2000:
        return "confirm"
    if family in TRANSFER:
        return "transfer"
    return "train" if i < 750 or i >= 1000 else "validation" if i < 875 else "test"


def placement(family, i):
    # Rotate the family-to-core mapping on each pass.
    slot = (11*i+FAMILIES.index(family)) % 18
    return ("ai01", slot+1) if slot < 7 else ("ai02", slot-6)


def triples(rng, family):
    n = rng.randint(500, 3600) if family == "planted" else rng.randint(90, 235)
    signs = [rng.choice((-1, 1)) for _ in range(n+1)]
    count = round(n*rng.uniform(3.8, 4.75))
    weights = {"planted": (1, 1, 1, 2, 2, 2, 3), "weak": (1, 1, 1, 1, 2, 2, 2, 2, 3),
               "balanced": (1, 2)}
    clauses = []
    for _ in range(count):
        group = rng.sample(range(1, n+1), 3)
        k = rng.choice(weights[family])
        clauses.append([v*signs[v]*(1 if j < k else -1) for j, v in enumerate(group)])
    return n, clauses


def latin(rng):
    # Latin square completion with a randomly sampled consistent partial grid.
    side = rng.randint(6, 13)
    values = list(range(side))
    rows, cols, symbols = [rng.sample(values, side) for _ in range(3)]
    cnf = []
    for a in values:
        for b in values:
            for group in ([1+(a*side+b)*side+c for c in values],
                          [1+(a*side+c)*side+b for c in values],
                          [1+(c*side+a)*side+b for c in values]):
                cnf.append(group)
                cnf.extend([-u, -v] for u, v in combinations(group, 2))
    for cell in rng.sample(range(side**2), rng.randint(side, side**2//3)):
        a, b = divmod(cell, side)
        cnf.append([1+side*cell+symbols[(rows[a]+cols[b]) % side]])
    return side**3, cnf


def formula(family, i):
    if family not in FAMILIES or i < 0:
        raise ValueError((family, i))
    rng = random.Random(f"diverse-v1/{family}/{i}")
    if family in ("uniform", "coloring", "timetable", "nae"):
        return generate(family, 310000+i, large=True)
    if family in ("planted", "weak", "balanced"):
        return triples(rng, family)
    if family == "latin":
        return latin(rng)
    if family == "packing":
        rows = rng.randint(12, 31)
        cols = rows+rng.randint(1, 6)
        n, cnf = board(rows, cols, rng.randint(2, 5))
        # Some cells are unavailable for placement.
        forbidden = rng.sample(range(1, n+1), rng.randint(rows//2, rows*2))
    else:
        slots, rooms = rng.randint(4, 9), rng.randint(2, 4)
        parts = rng.randint(slots+1, slots*rooms)
        teachers = rooms+rng.randint(0, 2)
        n, cnf = school(parts, slots, rooms, teachers)
        # Keep at least one possible period per course.
        forbidden = [parts*teachers+part*slots+rng.randint(1, slots) for part in range(parts)]
    cnf.extend([-v] for v in forbidden)
    return n, cnf


def instance(family, i):
    n, clauses = formula(family, i)
    text = dimacs(n, clauses).encode()
    # Ignore clause/literal order and repeated clauses for duplicate detection.
    canonical = sorted({tuple(sorted(c)) for c in clauses})
    return text, dict(family=family, index=i, split=split(family, i), variables=n,
                      clauses=len(clauses), sha256=sha256(text).hexdigest(),
                      canonical=sha256(dimacs(n, canonical).encode()).hexdigest())


def roster():
    return [(family, i) for i in range(1000) for family in FAMILIES]


def expansion():
    return [(family, i) for i in range(1000, 2000)
            for family in ("uniform", "coloring", "timetable", "packing")]


def confirmation():
    return [(family, i) for i in range(2000, 2100) for family in FAMILIES]


CONFIRM = "3fcaadfb6e27b45cf7bc59b60444dccd95fba697ca0d4b5038a70b5f5e8b0952"
CONFIRM_MODES = MODES + ("diverse-rules", "diverse", "kissat")
CONFIRM_SEEDS = (487, 491)
CONFIRM_LIMIT = .30


def identity(record):
    return (record["family"], record["index"], record["split"], record["variables"],
            record["clauses"], record["sha256"], record["canonical"])


def manifest(rows):
    import json
    fingerprints = [identity(r) for r in rows]
    if len(set(r[-1] for r in fingerprints)) != len(fingerprints):
        raise ValueError("duplicate normalized formula")
    return sha256(json.dumps(fingerprints, separators=(",", ":")).encode()).hexdigest()


EXTRA = "15464ccc7e2d82524913715456e9f2d01f1dd61ac26e08fbf052aff9bb207024"
PILOT = "425e52a40442fb69252f1389397c8c27e87277ede04a3398012a5530856036d6"


def regenerate(key):
    return instance(*key)[1]


if __name__ == "__main__":
    from concurrent.futures import ProcessPoolExecutor

    with ProcessPoolExecutor(6) as workers:
        rows = list(workers.map(regenerate, roster()+expansion()+confirmation(), chunksize=10))
    manifest(rows)
    if (manifest(rows[:10000]) != PILOT or manifest(rows[10000:14000]) != EXTRA
            or manifest(rows[14000:]) != CONFIRM):
        raise ValueError("generator drift")
    print("10,000 pilot, 4,000 extra and 1,000 confirmation formulas", PILOT, EXTRA, CONFIRM)
