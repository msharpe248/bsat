"""Supervised, paired-action and trajectory labels on separate formula splits."""
from concurrent.futures import ProcessPoolExecutor
import gzip
import json
from pathlib import Path
import random
import sys

COUNT = 2560
WINDOW = 128


def formula(index, n, ratio):
    rng = random.Random(f"walk-v1/{index}/{n}/{ratio}")
    target = [rng.choice((False, True)) for _ in range(n+1)]
    clauses = []
    while len(clauses) < round(n*ratio):
        c = tuple(v*rng.choice((1, -1)) for v in rng.sample(range(1, n+1), 3))
        if any(target[abs(l)] == (l > 0) for l in c):
            clauses.append(c)
    return target, clauses


class Walk:
    def __init__(self, n, clauses):
        self.cnf = clauses
        self.occ = [[] for _ in range(2*n+1)]
        for i, c in enumerate(clauses):
            for l in c:
                self.occ[l].append(i)
        self.bits = [len(self.occ[v]) >= len(self.occ[-v]) for v in range(n+1)]
        self.count = [sum(self.bits[abs(l)] == (l > 0) for l in c) for c in clauses]
        self.bad = [i for i, x in enumerate(self.count) if not x]
        self.where = [0]*len(clauses)
        for i, c in enumerate(self.bad):
            self.where[c] = i

    def copy(self):
        other = Walk.__new__(Walk)
        other.cnf, other.occ = self.cnf, self.occ
        other.bits, other.count = self.bits.copy(), self.count.copy()
        other.bad, other.where = self.bad.copy(), self.where.copy()
        return other

    def features(self, l):
        # l is false in the selected clause. Flipping makes it true.
        lose, gain = self.occ[-l], self.occ[l]
        b = sum(self.count[i] == 1 for i in lose)
        m = sum(self.count[i] == 0 for i in gain)
        exposed = sum(self.count[i] == 2 for i in lose)
        saved = sum(self.count[i] == 1 for i in gain)
        return [b/4, m/4, exposed/8, saved/8, len(lose)/16, len(gain)/16]

    def flip(self, l):
        v = abs(l)
        self.bits[v] = not self.bits[v]
        for sign in (-1, 1):
            for i in self.occ[sign*v]:
                if self.bits[v] == (sign > 0):
                    if not self.count[i]:
                        last = self.bad[-1]
                        self.bad[self.where[i]] = last
                        self.where[last] = self.where[i]
                        self.bad.pop()
                    self.count[i] += 1
                else:
                    self.count[i] -= 1
                    if not self.count[i]:
                        self.where[i] = len(self.bad)
                        self.bad.append(i)

    def step(self, rng, c=None):
        if c is None:
            c = self.cnf[rng.choice(self.bad)]
        weights = [(1+sum(self.count[i] == 1 for i in self.occ[-l]))**-2.3 for l in c]
        self.flip(rng.choices(c, weights)[0])

    def outcome(self, l, seed):
        branch = self.copy()
        branch.flip(l)
        rng = random.Random(seed)
        for _ in range(23):
            if not branch.bad:
                break
            branch.step(rng)
        return len(branch.bad)


def trajectory(n, step, current, best, prev, stale):
    return [current/n, best/n, (current-prev)/n, min(stale, 16)/16,
            min(step/n, 32)/32, min(current, 32)/32]


def collect(i):
    rng = random.Random(613000+i)
    n = rng.choice((96, 180, 256, 384, 512))
    target, clauses = formula(i, n, rng.choice((3.9, 4.2, 4.5, 5.0)))
    w = Walk(n, clauses)
    actions, progress = [], []
    best = prev = len(w.bad)
    stale = 0
    for step in range(0, min(64*n, 16384), WINDOW):
        if not w.bad:
            break
        size, before = len(w.bad), best
        state = trajectory(n, step, size, best, prev, stale)
        for j in range(WINDOW):
            if not w.bad:
                break
            c = clauses[rng.choice(w.bad)]
            if not j and len(actions) < 48:
                seed = 500000*i+step
                # Each candidate sees the identical state and random streams.
                costs = [sum(w.outcome(l, seed+k) for k in range(2))/2 for l in c]
                correct = [int(target[abs(l)] == (l > 0)) for l in c]
                actions.append(([w.features(l) for l in c], correct, costs))
            w.step(rng, c)
            best = min(best, len(w.bad))
        progress.append((state, int(best < before)))
        prev, stale = size, 0 if best < before else stale+1
    return dict(index=i, actions=actions, progress=progress)


if __name__ == "__main__":
    with ProcessPoolExecutor(7) as pool, Path(sys.argv[1]).open("wb") as dest:
        with gzip.GzipFile(fileobj=dest, mode="wb", mtime=0, filename="") as out:
            for row in pool.map(collect, range(COUNT)):
                out.write((json.dumps(row, separators=(",", ":"))+"\n").encode())
