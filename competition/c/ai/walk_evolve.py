"""Evolve a small integer residual for the break-count walk, offline."""
from concurrent.futures import ProcessPoolExecutor
import json
import math
from pathlib import Path
import random
import sys

from walk_data import Walk, formula

BASE = (0, 0, 0, 0, 0)


def weight(features, rule):
    b, m, exposed, saved, lost, gained = features
    terms = [4*b, 4*m-1, 8*exposed, 8*saved, 16*(gained-lost)]
    z = max(-8, min(8, sum(a*x for a, x in zip(rule, terms))))
    return (1+4*b)**-2.3 * 2**(z/4)


def cost(job):
    rule, index = job
    n = [96, 160, 240, 320][index % 4]
    _, clauses = formula(index, n, (4.2, 4.5, 4.8)[index % 3])
    w = Walk(n, clauses)
    rng = random.Random(91000+index)
    for step in range(n*24):
        if not w.bad:
            return step
        c = clauses[rng.choice(w.bad)]
        weights = [weight(w.features(l), rule) for l in c]
        w.flip(rng.choices(c, weights)[0])
    return n*24 if not w.bad else n*48


def evaluate(pool, rules, indices):
    raw = list(pool.map(cost, ((r, i) for r in rules for i in indices)))
    n = len(indices)
    return [(sum(math.log1p(x) for x in raw[k*n:k*n+n])/n, rule)
            for k, rule in enumerate(rules)]


def run(output):
    rng = random.Random(997)
    history, population = [], [BASE]
    with ProcessPoolExecutor(7) as pool:
        for gen in range(6):
            candidates = population.copy()
            while len(candidates) < 12:
                child = list(rng.choice(population))
                for j in rng.sample(range(5), rng.randint(1, 3)):
                    child[j] = max(-4, min(4, child[j]+rng.choice((-2, -1, 1, 2))))
                if tuple(child) not in candidates:
                    candidates.append(tuple(child))
            ranking = sorted(evaluate(pool, candidates, range(12000, 12024)))
            history.append(ranking)
            population = [r for _, r in ranking[:3]]
            print(gen, ranking[0], flush=True)
        winner = population[0]
        # Report disjoint confirmation only after freezing the final rule.
        confirm = evaluate(pool, [BASE, winner], range(13000, 13096))
        print("confirmation", confirm)
        output.write_text(json.dumps(dict(rule=winner, history=history, confirmation=confirm),
                                     separators=(",", ":"))+"\n")


if __name__ == "__main__":
    run(Path(sys.argv[1]))
