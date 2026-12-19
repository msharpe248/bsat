"""Causal single-decision study. Identity, timing and splits are fixed before fitting."""
from collections import Counter
from diverse import placement, SEEN
from diverse_report import training_panel

FAMILIES = ("uniform", "planted", "balanced", "coloring", "timetable", "packing")
ACTIONS = ("hold", "branch", "phase", "restart")
FORCED = tuple("decision-"+a for a in ACTIONS)
FIT = ("decision-collect", FORCED, (503, 509), .085)
TEST = ("decision-test", ("default", *FORCED, "decision-rule", "decision-linear",
                          "decision-net", "decision-repeat", "kissat"), (521, 523), .20)


# Independent replication after the first test. Same mixture at twice the budget.
REPEAT = ("decision-replicate", TEST[1], (541, 547), .40)


def candidates():
    pilot, extra = training_panel()
    for r in pilot+extra:
        if r["split"] != "train":
            continue
        runs = [t for t in r["runs"] if t["mode"] == "default"]
        # Sample by prior costs alone. Use new seeds in all paired replays.
        active = any(not t["status"] or t["work"][0] >= 32 for t in runs)
        yield r, runs, active


def plan(stage):
    if stage == FIT[0]:
        # Cap each stratum before inspecting the new labels.
        counts = Counter()
        for r, _, active in candidates():
            f = r["family"]
            if not active or f not in FAMILIES or counts[f] >= 600:
                continue
            part = "validation" if counts[f] % 5 == 4 else "train"
            counts[f] += 1
            yield f, r["index"], part
    elif stage in (TEST[0], REPEAT[0]):
        # A natural mixture, including easy formulas and two held-out families.
        start = 3000 if stage == TEST[0] else 3100
        for i in range(start, start+100):
            for family in (*FAMILIES, "nae", "latin"):
                yield family, i, "test"
    else:
        raise ValueError(stage)


if __name__ == "__main__":
    rows = list(candidates())
    for family in SEEN:
        subset = [(rr, active) for r, rr, active in rows if r["family"] == family]
        runs = [t for rr, _ in subset for t in rr]
        active = [t for rr, flag in subset if flag for t in rr]
        print(family, len(subset), len(active)//2, "active PAR-2 share %.1f%%" %
              (100*sum(t["par2"] for t in active)/sum(t["par2"] for t in runs)))
    for stage in (FIT, TEST, REPEAT):
        cases = list(plan(stage[0]))
        print(stage[0], len(cases), Counter(p for _, _, p in cases),
              Counter(placement(f, i)[0] for f, i, _ in cases))


def design(stage):
    cases = [(f, i) for f, i, _ in plan(stage)]
    if stage == FIT[0]:
        pin = "70a5c3c3ab870e28b27e99abaa06c30a9b672b1e36996e86f47c895b3c5a86fc"
        return cases, *FIT[1:], pin
    if stage == REPEAT[0]:
        pin = "f239908e372e732bb5dd1960a0e4860b6c742cb5c9dad75df58ec7d6e471deb6"
        return cases, *REPEAT[1:], pin
    pin = "bf09f70fcecd0a6095fb29c4e19b1dc763d23aadbeb598a11b3138ae63fca97e"
    return cases, *TEST[1:], pin
