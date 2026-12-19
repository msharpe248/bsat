"""Validate complete panels, including answers, placements, duplicates and rollups."""
from collections import Counter
import gzip
import json
import math
from pathlib import Path
import re
from statistics import mean
import sys

from diverse import (CONFIRM, CONFIRM_LIMIT, CONFIRM_MODES, CONFIRM_SEEDS, EXTRA, LIMIT,
                     MODES, PILOT, SEEDS, SEEN, confirmation, expansion, manifest, placement,
                     roster, split)

RESULTS = Path(__file__).resolve().parent/"results"


def design(action):
    if action.startswith("decision-"):
        from decision_data import design as decision_design
        return decision_design(action)
    if action == "diverse-collect":
        return roster(), MODES, SEEDS, LIMIT, PILOT
    if action == "diverse-expand":
        return expansion(), MODES, SEEDS, LIMIT, EXTRA
    if action == "diverse-confirm":
        return confirmation(), CONFIRM_MODES, CONFIRM_SEEDS, CONFIRM_LIMIT, CONFIRM
    raise ValueError(action)


def validate(row, modes=MODES, seeds=SEEDS, limit=LIMIT):
    family, i = row["family"], row["index"]
    if (row["split"] != split(family, i) or row["variables"] <= 0 or row["clauses"] <= 0
            or len(row["features"]) != 10 or not all(map(math.isfinite, row["features"]))):
        raise ValueError(("bad input", family, i))
    expected = {(s, m) for s in seeds for m in modes}
    verdicts = set()
    choices = {}
    runs = {}
    for run in row["runs"]:
        key = run["seed"], run["mode"]
        if key not in expected:
            raise ValueError(("duplicate or unexpected observation", key))
        expected.remove(key)
        runs[key] = run
        code, cost, cpu = run["status"], run["par2"], run["cpu"]
        if (code not in (0, 10, 20) or not (0 < cost <= limit if code else cost == 2*limit)
                or not math.isfinite(cpu) or cpu < 0 or run["rss_kib"] <= 0):
            raise ValueError(("bad cost or status", family, i, run))
        if code:
            verdicts.add(code)
            if run["mode"] == "kissat":
                continue
            if len(run["work"]) != 3 or not all(isinstance(v, int) and v >= 0 for v in run["work"]):
                raise ValueError(("bad counters", run))
    if expected or len(verdicts) > 1:
        raise ValueError(("incomplete or conflicting", family, i))
    for (seed, mode), run in runs.items():
        if not mode.startswith("diverse"):
            continue
        action = run.get("action")
        if action is None and not run["status"]:
            continue  # Timeout before the choice was printed.
        if action not in MODES or choices.setdefault(mode, action) != action:
            raise ValueError(("inconsistent selection", mode, family, i))
        ref = runs[seed, action]
        if run["status"] and ref["status"] and run["work"] != ref["work"]:
            raise ValueError(("different search counters", family, i, mode, action))
    if 20 in verdicts and family in ("planted", "balanced", "weak", "latin"):
        raise ValueError(("known SAT instance refuted", family, i))


def checked(action, machines, rows):
    cases, modes, seeds, seconds, pin = design(action)
    if set(machines) != {"ai01", "ai02"}:
        raise ValueError("missing machine")
    for host, meta in machines.items():
        if "kissat" in modes and not re.fullmatch("[0-9a-f]{64}", meta["kissat"]):
            raise ValueError("missing Kissat build")
        if (meta["host"] != host or tuple(meta["modes"]) != modes or tuple(meta["seeds"]) != seeds
                or meta["seconds"] != seconds or not all(re.fullmatch("[0-9a-f]{64}", meta[k])
                                                       for k in ("source", "solver", "checker"))):
            raise ValueError(("incompatible build", host))
    if [(r["family"], r["index"]) for r in rows] != cases or manifest(rows) != pin:
        raise ValueError("panel drift")
    for r in rows:
        validate(r, modes, seeds, seconds)
        if action.startswith("decision-"):
            from decision_report import check_points
            check_points(r, seeds)
    return rows


def save(action, folder):
    builds, by_id = {}, {}
    for host in ("ai01", "ai02"):
        prefix = folder/f"{action}-{host}"
        with prefix.with_suffix(".jsonl").open() as f:
            builds[host] = dict(json.loads(next(f)), folder=prefix.with_suffix(".folder").read_text().strip())
            for line in f:
                r = json.loads(line)
                k = r["family"], r["index"]
                if k in by_id or placement(*k)[0] != host:
                    raise ValueError(("duplicate or misplaced", k))
                by_id[k] = r
    cases = design(action)[0]
    if set(by_id) != set(cases):
        raise ValueError("incomplete inventory")
    rows = checked(action, builds, [by_id[k] for k in cases])
    output = RESULTS/f"{action}.jsonl.gz"
    with output.open("xb") as f, gzip.GzipFile(fileobj=f, mode="wb", mtime=0) as out:
        for row in [builds, *rows]:
            out.write((json.dumps(row, separators=(",", ":"), sort_keys=True)+"\n").encode())
    print(output, len(rows))


def load(action):
    with gzip.open(RESULTS/f"{action}.jsonl.gz") as f:
        return checked(action, json.loads(next(f)), list(map(json.loads, f)))


def training_panel():
    pilot, extra = load("diverse-collect"), load("diverse-expand")
    manifest(pilot + extra)
    return pilot, extra


def costs(row, modes=MODES):
    return [mean(t["par2"] for t in row["runs"] if t["mode"] == mode) for mode in modes]


def summary(rows, modes=MODES):
    times = [costs(row, modes) for row in rows]
    fixed = list(map(mean, zip(*times)))
    best = min(fixed)
    oracle = mean(map(min, times))
    different = sum(any(len({t["status"] for t in r["runs"] if t["seed"] == seed}) > 1
                        for seed in {t["seed"] for t in r["runs"]}) for r in rows)
    print(len(rows), "best", modes[fixed.index(best)], "ms", *[round(v*1e3, 3) for v in fixed],
          "oracle gain %.2f%%" % (100*(1-oracle/best)), "solved differences", different)


def report(rows):
    print("formulas", Counter(r["split"] for r in rows))
    print("launches", Counter(t["status"] for r in rows for t in r["runs"]))
    train = [r for r in rows if r["split"] == "train"]
    print("training only", MODES)
    summary(train)
    for family in SEEN:
        print(family, end=" ")
        summary([r for r in train if r["family"] == family])


if __name__ == "__main__":
    if sys.argv[1:] and sys.argv[1] == "save":
        save(sys.argv[2], Path(sys.argv[3]))
    else:
        pilot = load("diverse-collect")
        report(pilot)
        if (RESULTS/"diverse-expand.jsonl.gz").exists():
            extra = load("diverse-expand")
            manifest(pilot + extra)
            print("extra", len(extra), Counter(t["status"] for r in extra for t in r["runs"]))
            summary(extra)
