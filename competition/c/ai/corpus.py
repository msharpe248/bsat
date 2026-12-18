"""Small reproducible general-purpose CNF families for the pilot."""
import itertools
import random

TRAIN = ("uniform", "planted", "coloring", "timetable", "queens", "latin")
HELD_OUT = ("pigeonhole", "cover", "nae")


def generate(family, index, *, large=False):
    version = "v2" if large else "v1"
    rng = random.Random(f"bsat-{version}/{family}/{index}")
    clauses = []
    if family in ("uniform", "planted", "nae"):
        n = rng.randrange(145, 231) if large else rng.randrange(75, 151)
        if large and family == "planted":
            n = rng.randrange(225, 701)
        planted = [rng.choice([-1, 1]) for _ in range(n)]
        ratio = rng.uniform(1.8, 2.25) if family == "nae" else rng.uniform(3.8, 4.6)
        for _ in range(round(ratio * n)):
            c = [v * rng.choice([-1, 1]) for v in rng.sample(range(1, n+1), 3)]
            if family == "planted" and all(v * planted[abs(v)-1] < 0 for v in c):
                j = rng.randrange(3)
                c[j] *= -1
            clauses.append(c)
            if family == "nae":
                clauses.append([-v for v in c])
    elif family in ("queens", "latin"):
        # Permutation groups with pairwise exclusions.
        side = rng.randrange(9, 23) if family == "queens" else rng.randrange(5, 10)
        if large:
            side = rng.randrange(21, 48) if family == "queens" else rng.randrange(9, 19)
        n = side ** (2 if family == "queens" else 3)
        groups = {}
        for i, j in itertools.product(range(side), repeat=2):
            if family == "queens":
                cell = 1 + i*side + j
                for key in [(0, i), (1, j), (2, i-j), (3, i+j)]:
                    groups.setdefault(key, []).append(cell)
            else:
                for k in range(side):
                    cell = 1 + (i*side+j)*side + k
                    for key in [(0, i, j), (1, i, k), (2, j, k)]:
                        groups.setdefault(key, []).append(cell)
        for key, group in groups.items():
            if family == "latin" or key[0] < 2:
                clauses.append(group)
            clauses.extend([[-a, -b] for a, b in itertools.combinations(group, 2)])
    elif family == "cover":
        # Choose one of three vertices in each group to cover all edges.
        n = rng.randrange(15, 35) * 3
        for v in range(1, n, 3):
            clauses.extend([[-a, -b] for a, b in itertools.combinations(range(v, v+3), 2)])
        for _ in range(round(n * rng.uniform(.3, .75))):
            clauses.append(rng.sample(range(1, n+1), 2))
    else:
        if family == "pigeonhole":
            slots = 5 + index % 5
            jobs = slots + 1
            edges = list(itertools.combinations(range(jobs), 2))
        elif family in ("coloring", "timetable"):
            slots = 3 if family == "coloring" else rng.randrange(4, 7)
            jobs = rng.randrange(58, 140) if large else rng.randrange(24, 61)
            edges = rng.sample(list(itertools.combinations(range(jobs), 2)),
                               int(jobs * rng.uniform(1.9, 2.45) * (slots-2)))
        else:
            raise ValueError(family)
        n = jobs * slots
        for job in range(jobs):
            choices = [job * slots + k + 1 for k in range(slots)]
            if family == "timetable" and rng.random() < .5:
                choices.pop(rng.randrange(slots))
            clauses.append(choices)
            for a, b in itertools.combinations(choices, 2):
                clauses.append([-a, -b])
        for i, j in edges:
            clauses.extend([[-(i*slots+k+1), -(j*slots+k+1)] for k in range(slots)])
    rng.shuffle(clauses)
    return n, clauses


def dimacs(n, clauses):
    return f"p cnf {n} {len(clauses)}\n" + "".join(
        " ".join(map(str, c)) + " 0\n" for c in clauses)


def check_model(n, clauses, text):
    model = [int(v) for line in text.splitlines() if line.startswith("v ")
             for v in line.split()[1:] if int(v)]
    values = set(model)
    if (any(-v in values or abs(v) > n for v in model) or
            any(not values.intersection(c) for c in clauses)):
        raise ValueError("invalid SAT witness")
    return [int(v in values) for v in range(1, n+1)]
