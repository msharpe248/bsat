"""Validate paired decision points before using their costs for learning."""
from collections import Counter
import math
from statistics import mean

from decision_data import FIT, TEST, FORCED, plan
from diverse_report import load


def groups(row, seeds):
    for seed in seeds:
        yield {t["mode"]: t for t in row["runs"] if t["seed"] == seed}


def check_points(row, seeds):
    for g in groups(row, seeds):
        stamp = None
        for mode, trial in g.items():
            if not mode.startswith("decision-"):
                continue
            last = None
            points = trial["points"]
            if len(points) > (8 if mode == "decision-repeat" else 1):
                raise ValueError(("too many interventions", mode))
            for p in points:
                if len(p) != 21 or not all(map(math.isfinite, p)) or not 0 < p[5] < 15:
                    raise ValueError(("bad features", p))
                # Factoring and bounded variable addition may introduce fresh IDs.
                # x[0] logs the live variable count at this search point.
                live = round(math.expm1(p[5]))
                if (live < row["variables"] or p[0] < 32 or p[1] < 1
                        or p[2] == p[3] or not all(1 <= v <= live for v in p[2:4])
                        or p[4] not in range(4) or last is not None and p[0] < last+256):
                    raise ValueError(("bad state", p))
                if mode in FORCED and p[4] != FORCED.index(mode):
                    raise ValueError(("wrong action", mode, p))
                if last is None:
                    key = p[:4]+p[5:]
                    if stamp is not None and stamp != key:
                        raise ValueError(("different prefixes", row["family"], row["index"]))
                    stamp = key
                last = p[0]
        for mode, t in g.items():
            if not t["status"] or mode == "kissat":
                continue
            points = t.get("points", [])
            if mode != "default" and bool(points) != bool(stamp):
                raise ValueError(("missing intervention", mode))
            if len(points) > 1:
                continue
            ref = g[FORCED[points[0][4] if points else 0]]
            if ref["status"] and t["work"] != ref["work"]:
                raise ValueError(("action did not reproduce", row["family"], row["index"], mode))


def examples():
    rows = load(FIT[0])
    parts = {"train": [], "validation": []}
    for r, (_, _, part) in zip(rows, plan(FIT[0])):
        for group in groups(r, FIT[2]):
            arms = [group[m] for m in FORCED]
            if all(a["points"] for a in arms):
                parts[part].append((arms[0]["points"][0][5:], [a["par2"] for a in arms]))
    return parts


if __name__ == "__main__":
    for part, pairs in examples().items():
        y = [times for _, times in pairs]
        print(part, len(y), "matched states", "different outcomes",
              sum(min(c) <= FIT[3] < max(c) for c in y))
        print("mean ms", [round(1e3*mean(c), 3) for c in zip(*y)],
              "oracle", round(1e3*mean(map(min, y)), 3))


def parameters():
    import re
    from diverse_report import RESULTS
    header = (RESULTS.parent/"models/decision.h").read_text()
    return {k: [float(v.strip().rstrip("f")) for v in body.split(",") if v.strip()]
            for k, body in re.findall(r"ai_pick_(\w+)\[\d+\] = \{(.*?)\};", header, re.S)}


def predict(model, params, x):
    def layer(name, values):
        b, w = params[name+"_bias"], params[name+"_weight"]
        return [v+sum(z*w[i*len(values)+j] for j, z in enumerate(values)) for i, v in enumerate(b)]
    if model == "linear":
        return layer("linear_0", x)
    return layer("net_2", [max(0, h) for h in layer("net_0", x)])


def rule(x):
    if x[6] > 1.15 and x[8] < .8:
        return 3
    if x[11] < -.25:
        return 1
    return 2 if x[13]*x[14] < -.25 else 0
