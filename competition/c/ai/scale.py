"""Larger constraint models for end-to-end profile training and evaluation."""
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
import json
from pathlib import Path
import random
import tempfile

from corpus import dimacs
from generalize import formula
from measure import FAMILIES as ORIGINAL, LIMIT as ORIGINAL_LIMIT, timed

FAMILIES = ("lessons", "latin-grid", "rooks", "traffic", "independent")
LIMIT = 1.5


def generate(family, index):
    if family == "independent":
        # Keep the first 192 transfer indices and subsequent controls separate.
        return formula(family, 10000 + index)
    rng = random.Random(f"scale-v1/{family}/{index}")
    clauses = []
    n = 0

    def fresh(count):
        nonlocal n
        n += count
        return list(range(n-count+1, n+1))

    def at_most_one(row):
        if len(row) <= 6:
            clauses.extend([-x, -y] for x, y in combinations(row, 2))
            return
        # Prefix indicators for the sequential at-most-one encoding.
        prefix = fresh(len(row)-1)
        for x, flag in zip(row, prefix):
            clauses.append([-x, flag])
        for x, prev in zip(row[1:], prefix):
            clauses.append([-x, -prev])
        for prev, flag in zip(prefix, prefix[1:]):
            clauses.append([-prev, flag])

    def choose(row):
        clauses.append(row)
        at_most_one(row)

    if family == "lessons":
        # Schedule each lesson once. A teacher or class can attend at most
        # one lesson per slot. A hidden timetable guarantees feasibility.
        slots = rng.choice([10, 12, 15, 20, 25, 30, 40])
        groups = rng.randrange(10, 52)
        load = rng.uniform(.54, .94)
        lessons = []
        for t in range(slots):
            count = round(groups * load)
            pupils = rng.sample(range(groups), count)
            teachers = rng.sample(range(groups), count)
            lessons.extend((p, q, t) for p, q in zip(pupils, teachers))
        rng.shuffle(lessons)
        resources = {}
        for p, q, t in lessons:
            allowed = [s for s in range(slots) if s == t or rng.random() < .85]
            row = fresh(len(allowed))
            choose(row)
            for s, v in zip(allowed, row):
                for r in (p, groups+q):
                    resources.setdefault((r, s), []).append(v)
        for row in resources.values():
            at_most_one(row)
    elif family == "timetable":
        # Holdout only. Each teacher and class has one lesson in every slot.
        # Switch endpoints to randomize a simple regular bipartite graph.
        # Sample allowed times independently, without planting a schedule.
        slots = rng.randrange(12, 23)
        groups = rng.randrange(slots+3, 2*slots+1)
        edges = [(p, (p+i) % groups) for p in range(groups) for i in range(slots)]
        present = set(edges)
        for _ in range(8*len(edges)):
            i, j = rng.sample(range(len(edges)), 2)
            p, t = edges[i]
            q, u = edges[j]
            if (p, u) in present or (q, t) in present:
                continue
            present.difference_update((edges[i], edges[j]))
            edges[i], edges[j] = (p, u), (q, t)
            present.update((edges[i], edges[j]))
        density = rng.uniform(.50, .80)
        resources = {}
        for p, t in edges:
            allowed = [s for s in range(slots) if rng.random() < density]
            if len(allowed) < 2:
                allowed = rng.sample(range(slots), 2)
            row = fresh(len(allowed))
            clauses.append(row)
            for s, v in zip(allowed, row):
                for r in (p, groups+t):
                    resources.setdefault((r, s), []).append(v)
        for row in resources.values():
            rng.shuffle(row)
            at_most_one(row)
        ids = [0] + rng.sample(range(1, n+1), n)
        for row in clauses:
            row[:] = [ids[v] if v > 0 else -ids[-v] for v in row]
            rng.shuffle(row)
    elif family in ("latin-grid", "rooks"):
        # Latin square completion, or a smaller set of nonattacking rook
        # layers with disjoint squares. Random forbidden cells retain a witness.
        side = rng.randrange(9, 27) if family == "latin-grid" else rng.randrange(14, 38)
        layers = side if family == "latin-grid" else rng.randrange(5, side//2)
        banned = rng.uniform(.05, .65)
        perm = rng.sample(range(side), side)
        cols, cells = {}, {}
        for layer in range(layers):
            for i in range(side):
                allowed = [j for j in range(side)
                           if (perm[i]+layer) % side == j or rng.random() > banned]
                row = fresh(len(allowed))
                choose(row)
                for j, v in zip(allowed, row):
                    cols.setdefault((layer, j), []).append(v)
                    cells.setdefault((i, j), []).append(v)
        for row in (*cols.values(), *cells.values()):
            at_most_one(row)
    elif family == "traffic":
        # Multi-agent path finding on a grid. Agents may wait but cannot
        # share a vertex or swap positions across an edge in one step.
        side = rng.randrange(4, 8)
        sites = side**2
        agents = int(sites*rng.uniform(.45, .85))
        steps = rng.randrange(side+1, 2*side+3)
        edges = [(i, j) for i, j in combinations(range(sites), 2)
                 if j-i == side or (j-i == 1 and j % side)]
        neighbors = [[i] for i in range(sites)]
        for i, j in edges:
            neighbors[i].append(j)
            neighbors[j].append(i)
        positions = [[fresh(sites) for _ in range(agents)] for _ in range(steps+1)]
        for t, frame in enumerate(positions):
            for row in frame:
                choose(row)
            for col in zip(*frame):
                at_most_one(col)
            if not t:
                continue
            prev = positions[t-1]
            for a, row in enumerate(frame):
                for i, v in enumerate(prev[a]):
                    clauses.append([-v] + [row[j] for j in neighbors[i]])
            for i, j in edges:
                # One direction bit per undirected edge and step.
                direction, = fresh(1)
                for old, new in zip(prev, frame):
                    clauses.append([-old[i], -new[j], direction])
                    clauses.append([-old[j], -new[i], -direction])
        for frame in (positions[0], positions[-1]):
            for row, j in zip(frame, rng.sample(range(sites), agents)):
                clauses.append([row[j]])
    else:
        raise ValueError(family)
    rng.shuffle(clauses)
    return n, clauses


def example(key):
    family, index = key
    n, clauses = generate(family, index)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "input.cnf"
        path.write_text(dimacs(n, clauses))
        row = timed(path, n, clauses, family, index, limit=LIMIT)
        return dict(family=family, index=index, variables=n, clauses=len(clauses), **row)


def collect(host):
    start = {"ai01": 0, "ai02": 1}[host]
    keys = [(f, i) for i in range(start, 80, 2) for f in FAMILIES]
    path = Path("scratch") / "scale.jsonl"
    temp = path.with_suffix(".tmp")
    with ProcessPoolExecutor(8) as pool, temp.open("w") as fp:
        for i, row in enumerate(pool.map(example, keys), 1):
            print(json.dumps(row), file=fp)
            if i % 10 == 0:
                fp.flush()
                print("measured", i, "of", len(keys))
    temp.replace(path)


def validate_split(rows, families, indices, limit):
    expected = {(f, i) for f in families for i in indices}
    for row in rows:
        key = row["family"], row["index"]
        if key not in expected or row["limit"] != limit:
            raise ValueError(("unexpected or duplicate training example", key))
        expected.remove(key)
        if key[0] in ("lessons", "latin-grid", "rooks"):
            if any(status == 20 for runs in row["runs"].values() for status, _, _ in runs):
                raise ValueError(("lost planted solution", key))
    if expected:
        raise ValueError(("incomplete training set", len(expected)))


def merge(odd):
    base = Path("scratch")
    batches = [(base/"timed.jsonl", ORIGINAL, range(100), ORIGINAL_LIMIT),
               (base/"scale.jsonl", FAMILIES, range(0, 80, 2), LIMIT),
               (odd, FAMILIES, range(1, 80, 2), LIMIT)]
    dest = base/"scaled.jsonl"
    tmp = dest.with_suffix(".tmp")
    with tmp.open("w") as fp:
        for path, families, indices, cap in batches:
            rows = [json.loads(s) for s in path.read_text().splitlines()]
            validate_split(rows, families, indices, cap)
            for row in rows:
                print(json.dumps(row), file=fp)
    tmp.replace(dest)


if __name__ == "__main__":
    import sys
    if sys.argv[1] == "merge":
        merge(Path(sys.argv[2]))
    else:
        collect(sys.argv[1])
