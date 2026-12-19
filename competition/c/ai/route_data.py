"""Synthetic structure labels for the optional four-way CPU router."""
from itertools import combinations
import json
from pathlib import Path
import random
import sys

from corpus import generate
from walk_data import formula


def fingerprint(clauses):
    x = [0]*8
    for c in clauses:
        n = len(c)
        x[0] += n == 3
        x[1] += n == 2 and max(c) < 0
        x[2] += n > 3 and min(c) > 0
        x[3] += n == 2 and min(c) < 0 < max(c)
        x[4] += n == 4 and max(c[:3]) < 0 < c[3]
        x[5] += n == 4 and max(c[:2]) < 0 < c[2] and c[3] < 0
        x[6] += n == 1
        x[7] += n == 3 and min(c) > 0
    scales = [1, 1, 8, 64, 16, 16, 64, 4]
    return [min(1, a*b/len(clauses)) for a, b in zip(x, scales)]


def exclude(group):
    return [[-a, -b] for a, b in combinations(group, 2)]


def board(rows, cols, span):
    # Line segments that may be placed horizontally on a strip.
    cells = [[1+i*cols+j for j in range(cols)] for i in range(rows)]
    clauses = cells.copy()
    for group in [*cells, *zip(*cells)]:
        clauses.extend(exclude(group))
    for start in range(0, cols-span+1, span):
        for i in range(rows):
            for offset in range(span-1):
                a = cells[i][start+offset]
                if i+1 == rows:
                    clauses.append([-a])
                else:
                    b = cells[i+1][start+offset+1]
                    clauses.extend(([-a, b], [a, -b]))
                if not i:
                    clauses.append([-(a+1)])
    return rows*cols, clauses


def school(parts, slots, rooms, teachers):
    # One part per course, common rooms, one teacher per course.
    pool = iter(range(1, 1000000))
    def group(n):
        return [next(pool) for _ in range(n)]
    staff = [group(teachers) for _ in range(parts)]
    periods = [group(slots) for _ in range(parts)]
    occ = [[group(teachers) for _ in range(rooms)] for _ in range(slots)]
    clauses = staff+periods
    for row in staff:
        clauses.extend(exclude(row))
    for j in range(slots):
        place = [group(rooms) for _ in range(parts)]
        for col in zip(*place):
            clauses.extend(exclude(col))
        for col in zip(*occ[j]):
            clauses.extend(exclude(col))
        for row in occ[j]:
            clauses.extend(exclude(row))
        for i, row in enumerate(place):
            x = periods[i][j]
            clauses.append([-x, *row])
            clauses.extend(exclude(row))
            for r, room in enumerate(row):
                for teacher, u in zip(staff[i], occ[j][r]):
                    clauses.extend(([-x, -room, -teacher, u], [-x, -room, teacher, -u]))
    return next(pool)-1, clauses


def data():
    for i in range(400):
        rng = random.Random(9000+i)
        _, other = generate(("coloring", "queens", "timetable", "cover")[i%4], 8340+i)
        _, triples = formula(8400+i, rng.randint(48, 160), 4.25)
        n = rng.randint(6, 36) if i < 320 else rng.randint(37, 48)
        _, packing = board(n, n+rng.randint(0, 4), rng.randint(2, 5))
        _, classes = school(rng.randint(3, 10), rng.randint(3, 10), rng.randint(1, 4),
                            rng.randint(1, 5))
        for label, clauses in enumerate((other, triples, packing, classes)):
            yield [fingerprint(clauses), [int(k == label) for k in range(4)]]


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(json.dumps(list(data()), separators=(",", ":"))+"\n")
