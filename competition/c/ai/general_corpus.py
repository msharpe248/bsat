"""Deterministic N1 formulas. No benchmark/test input is needed to generate them."""
from itertools import combinations
from random import Random

from corpus import generate

FAMILIES = ("uniform", "planted", "coloring", "timetable", "matching",
            "route", "packing", "miter", "exact", "labels")
HOLDOUT = ("nae", "cover", "queens")
COUNT = 10000


def formula(family, index):
    if family not in FAMILIES + HOLDOUT:
        raise ValueError(family)
    rng = Random(f"general-v1/{family}/{index}")
    if family in FAMILIES[:4] + HOLDOUT:
        n, cnf = generate(family, index + 1000000)
        if family == "queens":
            cnf.extend([-v] for v in rng.sample(range(1, n+1), n//8))
        return n, cnf

    cnf = []

    def exactly(group):
        cnf.append(group)
        cnf.extend([-a, -b] for a, b in combinations(group, 2))

    if family == "miter":
        # Compare two gate networks on common inputs with an optional stuck fault.
        n = rng.randint(6, 16)
        wires = [(v, v) for v in range(1, n+1)]
        fault = rng.choice([None, rng.randrange(12)])
        for i in range(rng.randint(24, 65)):
            left, right = rng.sample(wires, 2)
            op = rng.choice([-1, 1])
            for j in range(2):
                a, b, c = op*left[j], op*right[j], op*(n+j+1)
                if j and i == fault:
                    cnf.append([-c])
                else:
                    cnf.extend([[-a, -b, c], [a, -c], [b, -c]])
            wires.append((n+1, n+2))
            n += 2
        a, b = wires[-1]
        cnf.extend([[a, b], [-a, -b]])
    elif family == "exact":
        n = rng.randint(50, 130)
        groups = [[] for _ in range(rng.randint(20, 40))]
        for v in range(1, n+1):
            for g in rng.sample(groups, 3):
                g.append(v)
        for g in groups:
            if g:
                exactly(g)
    else:
        width = rng.randint(7, 13)
        steps = width + rng.randint(-2, 1)
        if family == "labels":
            steps, width = rng.randint(20, 38), rng.randint(4, 6)
        elif family == "packing":
            width = rng.randint(10, 15)
            steps = width//2
        n = width*steps
        rows = [list(range(i*width+1, (i+1)*width+1)) for i in range(steps)]
        for row in rows:
            exactly(row)
        if family == "route":
            # Layered directed path, with time-dependent edges.
            for row, nxt in zip(rows, rows[1:]):
                for v in row:
                    cnf.append([-v] + rng.sample(nxt, rng.randrange(4)))
            cnf.extend([[rng.choice(rows[0])], [rng.choice(rows[-1])]])
        elif family == "labels":
            for a, b in rng.sample(list(combinations(rows, 2)), 3*steps):
                gap = rng.randint(1, 2)
                cnf.extend([-u, -v] for u in a for v in b if abs(u % width - v % width) < gap)
        else:
            if family == "matching":
                cnf.extend([-v] for v in rng.sample(range(1, n+1), n//3))
            # Injective placement or decision version of maximum independent set.
            edges = set()
            if family == "packing":
                edges = set(rng.sample(list(combinations(range(width), 2)), width*2))
            for row, other in combinations(rows, 2):
                cnf.extend([-a, -b] for a, b in zip(row, other))
                for i, j in sorted(edges):
                    cnf.extend([[-row[i], -other[j]], [-row[j], -other[i]]])
    rng.shuffle(cnf)
    return n, cnf
