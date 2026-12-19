"""Compare held-out model accuracy with deterministic controls on identical snapshots."""
import gzip
import json
from pathlib import Path
from statistics import mean
import sys


def controls(path):
    rows = list(map(json.loads, gzip.open(path)))
    if [r["index"] for r in rows] != list(range(2560)):
        raise ValueError("unexpected formulas")
    test = rows[2048:]
    metrics = json.loads((Path(__file__).parent/"results/walk.json").read_text())
    scores = dict(flip=[], future=[], progress=[])
    for row in test:
        for x, signs, costs in row["actions"]:
            # Resolve break-count ties uniformly, taking their exact expectation.
            choices = [i for i in range(3) if x[i][0] == min(v[0] for v in x)]
            scores["flip"].append(mean(signs[i] for i in choices))
            scores["future"].append(mean(costs[i] == min(costs) for i in choices))
        for x, improved in row["progress"]:
            scores["progress"].append((x[3] == 0) == bool(improved))
    for name, results in scores.items():
        if len(results) != metrics[name]["test"]:
            raise ValueError(name)
        print(name, len(results), "control %.4f model %.4f" %
              (mean(results), metrics[name]["accuracy"]))


if __name__ == "__main__":
    controls(Path(sys.argv[1]))
