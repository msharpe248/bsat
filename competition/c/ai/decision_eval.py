"""Report paid CDCL interventions and the predetermined stop/continue test."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from statistics import mean

from decision_data import ACTIONS, FIT, FORCED, REPEAT, TEST
from decision_report import groups, parameters, predict, rule
from diverse import manifest
from diverse_eval import paired
from diverse_report import load, RESULTS, training_panel

NET = "decision-net"


def check_choice(mode, point, params):
    if mode == "decision-rule":
        action = rule(point[5:])
    else:
        scores = predict("linear" if mode == "decision-linear" else "net", params, point[5:])
        action = scores.index(max(scores))
    if action != point[4]:
        raise ValueError(("CPU prediction disagreement", mode, point))


def report(rows, stage):
    params = parameters()
    pairs, totals = [], defaultdict(list)
    formulas, gains, losses = Counter(), Counter(), Counter()
    choices = defaultdict(Counter)
    changed = defaultdict(list)
    solved = Counter()
    for r in rows:
        costs = defaultdict(list)
        finished = set()
        for g in groups(r, stage[2]):
            for mode, t in g.items():
                for p in t.get("points", []):
                    if mode not in FORCED:
                        check_choice(mode, p, params)
                    choices[mode][ACTIONS[p[4]]] += 1
                costs[mode].append(t["par2"])
                totals[mode].append(t["par2"])
                if t["status"]:
                    finished.add(mode)
                    solved[mode] += 1
                    gains[mode] += not g["default"]["status"]
                elif g["default"]["status"]:
                    losses[mode] += 1
            # Separate effects of each selected action on the same search
            # prefix. Replay excludes model overhead and later interventions.
            for mode in ("decision-rule", "decision-linear", NET):
                if g[mode]["points"]:
                    pick = g[mode]["points"][0][4]
                    changed[mode, ACTIONS[pick]].append(
                        g[FORCED[0]]["par2"]-g[FORCED[pick]]["par2"])
        formulas.update(finished)
        pairs.append((r["family"], {k: mean(v) for k, v in costs.items()}))
    print("per-seed gains and losses vs default")
    for mode in stage[1]:
        print(mode, "formulas", formulas[mode], "solves", solved[mode],
              "+%d -%d" % (gains[mode], losses[mode]),
              "PAR-2 ms %.4f" % (1000*mean(totals[mode])), dict(choices[mode]))
    print("forced replay, aggregate seconds saved vs hold on selected actions")
    for k, values in sorted(changed.items()):
        print(*k, len(values), round(sum(values), 4))
    passes = True
    for ref in ("default", "decision-rule", "decision-linear", "decision-hold", "kissat"):
        gain, lo, hi = paired(pairs, ref, NET)
        print(NET, "vs", ref, "%.3f%% [%.3f, %.3f]" % (gain, lo, hi))
        if ref in ("default", "decision-rule"):
            passes &= gain >= 2 and lo > 0 and solved[NET] >= solved[ref]
        elif ref == "decision-linear":
            passes &= gain > 0
    print("decision-repeat vs default %.3f%% [%.3f, %.3f]" % paired(pairs, "default", "decision-repeat"))
    for mode in ("decision-phase", "decision-restart", "decision-branch"):
        print(mode, "vs default %.3f%% [%.3f, %.3f]" % paired(pairs, "default", mode))
    print("decision-net vs phase %.3f%% [%.3f, %.3f]" % paired(pairs, "decision-phase", NET))
    print("continue" if passes else "stop")
    print("family, net gains, losses and PAR-2 ms for default, net and Kissat")
    for family in sorted({f for f, _ in pairs}):
        subset = [g for r in rows if r["family"] == family for g in groups(r, stage[2])]
        print(family, sum(bool(g[NET]["status"]) and not g["default"]["status"] for g in subset),
              sum(bool(g["default"]["status"]) and not g[NET]["status"] for g in subset),
              *[round(1000*mean(g[m]["par2"] for g in subset), 3) for m in ("default", NET, "kissat")])


if __name__ == "__main__":
    meta = json.loads((RESULTS/"decision.json").read_text())
    if (meta["archive"] != sha256((RESULTS/(FIT[0]+".jsonl.gz")).read_bytes()).hexdigest()
            or tuple(meta["actions"]) != ACTIONS):
        raise ValueError("model source mismatch")
    pilot, extra = training_panel()
    previous = pilot + extra + load("diverse-confirm")
    for stage in (TEST, REPEAT):
        if stage == REPEAT and not (RESULTS/(stage[0]+".jsonl.gz")).exists():
            break
        rows = load(stage[0])
        previous.extend(rows)
        manifest(previous)
        print(stage[0], Counter(t["status"] for r in rows for t in r["runs"]))
        report(rows, stage)
