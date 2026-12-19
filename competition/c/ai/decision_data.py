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
    elif stage == TEST[0]:
        # A natural mixture, including easy formulas and two held-out families.
        for i in range(3000, 3100):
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
    for stage in (FIT, TEST):
        cases = list(plan(stage[0]))
        print(stage[0], len(cases), Counter(p for _, _, p in cases),
              Counter(placement(f, i)[0] for f, i, _ in cases))
