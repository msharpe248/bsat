"""Compare learned clauses and binary DRAT traces under equal conflict limits."""
import argparse
import gzip
import json
from pathlib import Path

import proof_gap as gap

METRICS = ("Analyzed clauses", "Analyzed literals", "Shrink attempts", "Shrink successes",
           "Shrink removed", "Recursive removed", "Binary minimize removed", "Final literals",
           "Final LBD sum", "Final low LBD", "Minimize budget hits")
OPTIONS = {"base": ["--accounting"], "closure": ["--accounting", "--binary-closure"],
           "default": [], "chains": ["--binary-closure"]}
OPTIONS["repeat"] = ["--accounting", "--factor", *gap.OPTIONS["repeat"]]
OPTIONS["combined"] = [*OPTIONS["repeat"], "--binary-closure"]
OPTIONS["expanded"] = ["--factor", *gap.OPTIONS["repeat"]]
OPTIONS.update({"plain": ["--accounting"], "disabled": ["--accounting", "--no-inprocess"],
                "forced": ["--accounting", "--factor"]})
PASSES = {"startup-off": "--preprocess-budget=0", "gates-off": "--no-congruence",
          "probing-off": "--no-probing", "subsumption-off": "--no-subsumption"}
OPTIONS.update({name: ["--accounting", flag] for name, flag in PASSES.items()})
OPTIONS["repeat-no-probing"] = [*OPTIONS["repeat"], "--no-probing"]
REFERENCE = ("clauses_learned", "literals_deduced", "literals_learned")
TIMED = ("suite", "expanded")
PANELS = {"probe": ("plain", "probing-off", "repeat-no-probing"),
          "passes": tuple(PASSES), "width": ("plain", "disabled", "kissat"),
          "expanded": ("expanded",), "factoring": ("repeat", "combined"),
          "comparison": ("base", "kissat"), "trial": ("closure",),
          "suite": ("default", "chains"), "gripper": ("default", "chains")}


def reference(row, stats):
    row.update({key: int(stats[key]) for key in REFERENCE})


def counters(row, stats):
    if row["group"] != "baseline":
        row.update({key: int(stats[key]) for key in METRICS})


def schedule(panel):
    modes = PANELS[panel]
    if panel in ("width", "passes"):
        for group, index in gap.CASES[:2]:
            controls = (*modes, "forced", "repeat") if panel == "width" and group == "refine" else modes
            for seed in gap.SEEDS.values():
                for pos, mode in enumerate(controls if seed == 1 else controls[::-1]):
                    yield dict(group=group, index=index, mode=mode, position=pos,
                               host=0, core=None, seed=seed, conflicts_limit=200000)
        return
    if panel == "gripper":
        for seed in range(211, 217):
            for pos, mode in enumerate(modes if seed % 2 else modes[::-1]):
                yield dict(group="baseline", index=48, mode=mode, position=pos,
                           host=0, core=None, seed=seed, conflicts_limit=gap.CAP)
        return
    if panel in TIMED:
        for family in range(24):
            for pos, mode in enumerate(modes if family % 2 == 0 else modes[::-1]):
                yield dict(group="baseline", index=6*family, mode=mode, position=pos,
                           host=3, core=None, seed=211, limit=2)
        return
    cases = gap.CASES[:3]
    if panel == "factoring":
        cases = cases[1:]
    elif panel == "probe":
        cases = cases[1:2]
    for group, index in cases:
        for seed in gap.SEEDS.values():
            for pos, mode in enumerate(modes if seed == 1 else modes[::-1]):
                yield dict(group=group, index=index, mode=mode, position=pos, host=0,
                           core=None, seed=seed, conflicts_limit=gap.CAP)


def read(path, panel):
    with gzip.open(path, "rt") as fp:
        rows = list(map(json.loads, fp))
    validate(rows, panel)
    return rows


def validate(rows, panel):
    common = []
    for r in rows:
        record = r.copy()
        if "--accounting" in OPTIONS.get(r["mode"], ()):
            if any(type(record.get(k)) is not int or record[k] < 0 for k in METRICS):
                raise ValueError("missing or invalid clause counters")
            removed = sum(record[k] for k in ("Shrink removed", "Recursive removed",
                                               "Binary minimize removed"))
            if (record["Analyzed literals"] != record["Final literals"] + removed
                    or record["Shrink successes"] > min(record["Shrink attempts"], record["Shrink removed"])
                    or record["Final low LBD"] > record["Analyzed clauses"]):
                raise ValueError("inconsistent clause accounting")
            for k in METRICS:
                del record[k]
        if panel == "width" and r["mode"] == "kissat":
            if (any(type(record.get(k)) is not int or record[k] <= 0 for k in REFERENCE)
                    or not record["clauses_learned"] <= record["literals_learned"] <= record["literals_deduced"]):
                raise ValueError("invalid reference counters")
            for k in REFERENCE:
                del record[k]
        common.append(record)
    gap.validate(common, 3 if panel in TIMED else 0, jobs=schedule(panel))


def report(rows):
    def ratio(value, count):
        return round(value / count, 4) if count else "-"

    gap.report(rows)
    if any("clauses_learned" in r for r in rows):
        print("pack index seed mode clauses mean-before mean-after fraction-removed")
        for r in rows:
            n = r.get("clauses_learned", r.get("Analyzed clauses"))
            before = r.get("literals_deduced", r.get("Analyzed literals"))
            after = r.get("literals_learned", r.get("Final literals"))
            print(r["group"], r["index"], r["seed"], r["mode"], n,
                  ratio(before, n), ratio(after, n), ratio(before - after, before))
    if not any("Analyzed clauses" in r for r in rows):
        return
    print("pack index seed mode mean-width mean-LBD LBD<=2 UIP-success UIP-removed recursive-removed binary-removed")
    for r in rows:
        if "Analyzed clauses" not in r:
            continue
        n = r["Analyzed clauses"]
        print(r["group"], r["index"], r["seed"], r["mode"],
              ratio(r["Final literals"], n), ratio(r["Final LBD sum"], n),
              ratio(r["Final low LBD"], n), ratio(r["Shrink successes"], r["Shrink attempts"]),
              r["Shrink removed"], r["Recursive removed"], r["Binary minimize removed"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--collect", nargs=4, type=Path, metavar=("ROOT", "BSAT", "CHECKER", "KISSAT"))
    parser.add_argument("--panel", choices=PANELS, default="comparison")
    args = parser.parse_args()
    if args.collect:
        gap.collect(args.archive, 3 if args.panel in TIMED else 0, *(p.resolve() for p in args.collect),
                    jobs=schedule(args.panel), options=OPTIONS, counters=counters,
                    force_factor=args.panel not in ("width", "passes", "probe"),
                    reference_counters=reference if args.panel == "width" else None)
    report(read(args.archive, args.panel))
