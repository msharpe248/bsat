"""Replay frozen policies on untouched data and report the paid C confirmation."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
import random
from statistics import mean
import sys

from diverse import CONFIRM_MODES, FAMILIES, MODES, manifest
from diverse_report import RESULTS, load, training_panel


def prediction(params, x):
    def layer(k, values):
        return [b+sum(a*w for a, w in zip(values, weights))
                for b, weights in zip(params[k+".bias"], params[k+".weight"])]
    h = [max(0, v) for v in layer("0", x)]
    return layer("2", h)


def choice(params, row):
    scores = prediction(params, row["features"])
    return MODES[max(range(len(scores)), key=scores.__getitem__)]


def rule(row):
    # Compare with a hand-coded choice using the pilot training observations.
    x = row["features"]
    if (x[5] == 1 and row["variables"] > 250) or (x[4] > .9 and x[3] > 0):
        return "router-rules"
    return "random"


def fit_record():
    meta = json.loads((RESULTS/"diverse.json").read_text())
    if tuple(meta["actions"]) != MODES:
        raise ValueError("action order")
    for stage in ("collect", "expand"):
        path = RESULTS/f"diverse-{stage}.jsonl.gz"
        if sha256(path.read_bytes()).hexdigest() != meta["data"][stage]:
            raise ValueError("training data changed")
    if meta["selected"] != min(("pilot", "expanded"),
                               key=lambda k: meta["trials"][k]["validation_par2"]):
        raise ValueError("invalid validation selection")
    return meta


def paired(pairs, ref, mode="diverse"):
    # Preserve the two seeds together and resample formulas within family.
    blocks = defaultdict(list)
    for family, times in pairs:
        blocks[family].append((times[mode], times[ref]))

    def gain(sample):
        a, b = map(sum, zip(*sample))
        return 100*(1-a/b)

    rng = random.Random(23911)
    draws = sorted(gain(p for block in blocks.values() for p in rng.choices(block, k=len(block)))
                   for _ in range(2000))
    return gain(p for block in blocks.values() for p in block), draws[49], draws[1949]


def report(rows, meta, paid=False):
    pairs = []
    totals = defaultdict(list)
    formulas = Counter()
    wins, losses = Counter(), Counter()
    counts = Counter()
    changes = 0
    for r in rows:
        picks = {name: choice(model, r) for name, model in meta["parameters"].items()}
        changes += picks["pilot"] != picks["expanded"]
        picks["diverse-rules"] = rule(r)
        picks["diverse"] = picks[meta["selected"]]
        counts[picks["diverse"]] += 1
        by_mode = defaultdict(list)
        for t in r["runs"]:
            if paid and "action" in t and picks[t["mode"]] != t["action"]:
                raise ValueError(("C and replay differ", r["family"], r["index"], t))
            by_mode[t["mode"]].append(t)
        if not paid:
            by_mode.update({mode: by_mode[action] for mode, action in picks.items()})
        pairs.append((r["family"], {m: mean(t["par2"] for t in trials)
                                    for m, trials in by_mode.items()}))
        reference = {t["seed"] for t in by_mode["router-rules"] if t["status"]}
        for m, trials in by_mode.items():
            solved = {t["seed"] for t in trials if t["status"]}
            formulas[m] += bool(solved)
            wins[m] += len(solved - reference)
            losses[m] += len(reference - solved)
            totals[m].extend(trials)
    print("formulas", len(rows), "selected", dict(counts))
    print("gains and losses relative to router-rules, per seed")
    for mode in CONFIRM_MODES if paid else (*MODES, "diverse-rules", "pilot", "expanded"):
        trials = totals[mode]
        verdicts = Counter(t["status"] for t in trials)
        print(mode, "formulas", formulas[mode], "runs", verdicts[10]+verdicts[20], "of", len(trials),
              "+%d -%d" % (wins[mode], losses[mode]), "SAT", verdicts[10],
              "UNSAT", verdicts[20], "PAR-2 ms %.3f" % (1000*mean(t["par2"] for t in trials)))
    if not paid:
        print("formulas with a changed choice after expansion", changes)
        print("expanded vs pilot %.2f%% [%.2f, %.2f]" % paired(pairs, "pilot", "expanded"))
    if paid:
        for ref in ("router-rules", "diverse-rules", "default", "kissat"):
            print("diverse vs", ref, "%.2f%% [%.2f, %.2f]" % paired(pairs, ref))
        print("mean PAR-2 ms", *CONFIRM_MODES)
        for family in FAMILIES:
            print(family, *[round(1000*mean(t[m] for f, t in pairs if f == family), 2)
                            for m in CONFIRM_MODES])


if __name__ == "__main__":
    pilot, extra = training_panel()
    meta = fit_record()
    print("validation selected", meta["selected"])
    if sys.argv[1:] == ["confirm"]:
        rows = load("diverse-confirm")
        manifest(pilot+extra+rows)
        report(rows, meta, paid=True)
    else:
        for part in ("validation", "test", "transfer"):
            print(part, "replay excluding selector overhead")
            report([r for r in pilot if r["split"] == part], meta)
