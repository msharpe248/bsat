"""Audit study cells and estimate headroom from within-BSAT selection."""
from collections import Counter, defaultdict
import gzip
import json
import math
from pathlib import Path
from statistics import median
import re
import sys

from paired import pair, report, par2_reduction
from study import (TARGET_HOSTS, TARGET_RUNS, SHOP_HOSTS, GAP_PANELS, KISSAT_CONTROLS, KISSAT_MODES, FOCUS_PANELS, KISSAT_STATS, WORK_PANELS,
                   STARTUP_PANELS, BRANCH_PANELS, BUDGET_PANELS, SHOP_PANELS, SHARED_PROOFS, PROOF_METRICS)
from study import J30, archive_cases, PANELS, ROOT, FINAL, NATIVE, SPECIALIST, COST_MODES, MISSES, REPAIR_OPTIONS, digest, schedule


def check_decisions(key, rows):
    fixed = {"decision-hold": 0, "decision-branch": 1, "decision-restart": 3, "decision-phase": 2,
             "phase-transient": 2, "phase-sparse": 2}
    prefix = None
    for name, run in rows.items():
        point = run.get("point")
        if "flips" in run and (name != "phase-sparse" or point is None):
            raise ValueError(("unexpected flips", key, name))
        if point is None:
            continue
        if (name not in fixed and name != "decision-net" or len(point) != 5 or
                not all(type(x) is int for x in point) or point[0] < 32 or point[1] < 1 or
                min(point[2:4]) < 1 or point[2] == point[3] or
                point[4] not in range(4) or fixed.get(name, point[4]) != point[4]):
            raise ValueError(("bad action", key, name))
        if prefix is not None and prefix != point[:4]:
            raise ValueError(("different intervention prefix", key, name))
        prefix = point[:4]
        if name == "phase-sparse":
            flips = run.get("flips", [])
            if (not 1 <= len(flips) <= 4 or flips[0] != point[0] or
                    not all(type(x) is int for x in flips) or
                    any(b < a*8 for a, b in zip(flips, flips[1:]))):
                raise ValueError(("bad flip schedule", key))
    # A timeout can kill a process before it reaches the decision.
    if prefix is not None:
        for name, run in rows.items():
            if (name in fixed or name == "decision-net") and run["status"] and "point" not in run:
                raise ValueError(("missing decision", key, name))


def work_comparison(groups):
    """Compare deterministic search counters wherever both delays finished."""
    shared = [g for g in groups.values() if g["work"]["status"] and g["deferred"]["status"]]
    ignored = {"Startup conflicts", "Startup delay"}
    def signature(row):
        return {k: v for k, v in row["counters"].items() if k not in ignored}
    same = sum(signature(g["work"]) == signature(g["deferred"]) for g in shared)
    return len(shared), same


def startup_groups(groups):
    """Separate changes to startup work from delaying only the periodic pass."""
    by_budget = defaultdict(list)
    for group in groups.values():
        if all(group[m]["status"] for m in ("budget", "deferred", "no-pre")):
            by_budget[group["budget"]["counters"]["Startup budget"]].append(group)
    return by_budget


def project_sample(groups):
    # J30 has multiple CNF encodings and bounds per project. Resample the
    # three underlying project IDs, keeping all encodings and seeds together.
    projects = [r["name"].rsplit("_", 2)[0] for r in archive_cases(ROOT, "j30", J30)]
    return {("all", projects[i], (i, seed)): g for (_, i, seed), g in groups.items()}


def validated(stage, records, root=ROOT):
    plan = {tuple(sorted(k.items())) for k, _ in schedule(stage, root)}
    fields = tuple(k for k, _ in next(iter(plan)))
    by_limit = defaultdict(list)
    known = {}
    for row in records:
        key = tuple((k, row[k]) for k in fields)
        if key not in plan:
            raise ValueError(("duplicate or off plan", key))
        plan.remove(key)
        status, limit, cost = row["status"], row["seconds"], row["par2"]
        if status not in (0, 10, 20) or (status and known.setdefault(row["gbd"], status) != status):
            raise ValueError(("invalid verdict", key))
        if not (0 < cost <= limit if status else cost == 2*limit):
            raise ValueError(("invalid cost", key))
        if not math.isfinite(row["cpu"]) or row["cpu"] < 0 or row["rss_kib"] <= 0:
            raise ValueError(("invalid resources", key))
        if row["mode"].startswith("backbone") and "changed" in row:
            if not (0 <= row["changed"] <= row["phase"] <= row["scored"] and
                    math.isfinite(row["advice"]) and row["advice"] >= 0):
                raise ValueError(("invalid neural telemetry", key))
        if stage in ("special", "large", "target", "repeat") and status == 20:
            raise ValueError(("generated SAT problem refuted", key))
        if row["mode"] in KISSAT_CONTROLS and row.get("options") != KISSAT_CONTROLS[row["mode"]]:
            raise ValueError(("wrong Kissat options", key))
        if stage in SHOP_PANELS and status == 10 and row.get("schedule_checked") is not True:
            raise ValueError(("unchecked schedule", key))
        if stage == "repair" and row["mode"] == "family-policy":
            if row.get("options") != REPAIR_OPTIONS[row["family"]]:
                raise ValueError(("wrong family options", key))
            if status and row["family"] == "battleship" and (
                    type(row.get("direct")) is not bool or (row["direct"] and status != 10) or
                    type(row.get("moves")) is not int or not 0 <= row["moves"] <= 8192):
                raise ValueError(("invalid cover telemetry", key))
        if stage in (*SHOP_HOSTS, *TARGET_HOSTS):
            if status == 10 or (status == 20 and not re.fullmatch("[0-9a-f]{64}", row.get("proof_sha256", ""))):
                raise ValueError(("invalid job-shop refutation", key))
            if not status and "proof_sha256" in row:
                raise ValueError(("digest on incomplete search", key))
        if stage in PROOF_METRICS and status == 20:
            if (type(row.get("proof_bytes")) is not int or row["proof_bytes"] <= 0 or
                    not 0 < row.get("check_seconds", 0) < math.inf):
                raise ValueError(("missing proof measurements", key))
        if stage in ("cost", "runtime"):
            if stage == "cost":
                samples = row.get("samples", [])
                if len(samples) != 3 or sorted(samples, key=lambda s: s[0])[1] != [
                        cost, status, row["cpu"], row["rss_kib"]]:
                    raise ValueError(("wrong timing median", key))
                for t, result, cpu, rss in samples:
                    if (result not in (0, 10, 20) or not (0 < t <= limit if result else t == 2*limit)
                            or not math.isfinite(cpu) or cpu < 0 or rss <= 0
                            or result and known.setdefault(row["gbd"], result) != result):
                        raise ValueError(("invalid repeated timing", key))
            if row["family"] != "uniform" and known.get(row["gbd"]) == 20:
                raise ValueError(("generated SAT problem refuted", key))
            if row["mode"] == "walk-time" and row.get("action") not in COST_MODES:
                raise ValueError(("missing runtime selection", key))
        if stage == "mixed" and row["mode"] in ("mixed", "specialists"):
            expected = "paired-modes" if row["mode"] == "mixed" else "default"
            if row["family"] == "blockpuzzle":
                expected = "packing-sweep"
            elif row["family"] in ("battleship", "frb"):
                expected = "group-cover"
            if row.get("profile") != expected:
                raise ValueError(("unexpected mixed route", key, expected))
        if stage == "picks" and row["mode"] == "specialists":
            expected = "factored" if row["family"] == "pcmax" else "group-cover"
            if row.get("profile") != expected:
                raise ValueError(("wrong specialist", key))
        if stage in ("focus", "walk", "route"):
            if row["family"] in ("planted", "balanced") and status == 20:
                raise ValueError(("planted problem refuted", key))
            if row["mode"] == "specialist" and row.get("profile") != SPECIALIST[row["family"]]:
                raise ValueError(("wrong specialist", key))
            if row["mode"] in ("router", "router-rules") and row.get("profile") not in ("default", *SPECIALIST.values()):
                raise ValueError(("missing route", key))
            if "restarts" in row:
                events = row["restarts"]
                if ([e[0] for e in events] != [1, 4, 16, 64][:len(events)] or
                        any(not 0 <= changed <= chosen for _, chosen, changed in events)):
                    raise ValueError(("invalid restart intervention", key))
            if row.get("direct") and status not in (0, 10):
                raise ValueError(("invalid model result", key))
        by_limit[limit].append(row)
    if plan:
        raise ValueError(("missing cells", len(plan), next(iter(plan))))
    results = {limit: pair(rows, "default") for limit, rows in sorted(by_limit.items())}
    for groups, _ in results.values():
        selections = {}
        for key, rows in groups.items():
            if stage in ("fresh", "cdcl", "block", "school", "switch", "wide", "recheck", "picks", "reasons", "averages", "tiles", "grid", *PANELS):
                required = {"Conflicts", "Decisions", "Propagations", "Reductions",
                            "Deleted clauses", "Eliminated variables"}
                for mode, run in rows.items():
                    if mode in KISSAT_MODES and stage not in KISSAT_STATS:
                        continue
                    counts = run.get("counters", {})
                    expected = {"Conflicts", "Decisions", "Propagations"} if mode in KISSAT_MODES else required
                    if stage in GAP_PANELS and mode in KISSAT_MODES and run["status"]:
                        expected |= {"Factored", "Vivified"}
                        if (mode == "k-no-factor" and counts.get("Factored") or
                                mode == "k-no-vivify" and counts.get("Vivified")):
                            raise ValueError(("disabled Kissat pass ran", key))
                    if stage in ("j30", "calendar", "jobshop") and run["status"]:
                        if mode != "default" and "Binary covers" not in counts:
                            raise ValueError(("missing binary covers", key))
                        active = mode in ("cover-full", "cover-selective", "project-scheduling")
                        if active:
                            fields_needed = {"Closure calls", "Closure skipped", "Closure checks",
                                             "Closure removed", "Binary minimize removed"}
                            if (not fields_needed.issubset(counts) or
                                    counts["Closure checks"] > 256 * counts["Closure calls"] or
                                    counts["Closure removed"] > min(counts["Closure checks"],
                                                                    counts["Binary minimize removed"]) or
                                    (mode == "cover-full" and counts["Closure skipped"])):
                                raise ValueError(("invalid scheduling closure counts", key))
                        elif any(c.startswith("Closure ") for c in counts):
                            raise ValueError(("closure enabled in scheduling control", key))
                    if stage in ("closure", "closure-repeat") and run["status"]:
                        if "Binary minimize removed" not in counts:
                            raise ValueError(("missing binary minimization counts", key))
                        if mode in ("closure", "mixed-closure"):
                            if not {"Closure checks", "Closure removed"} <= counts.keys() or (
                                    counts["Closure removed"] > min(counts["Closure checks"],
                                                                  counts["Binary minimize removed"])):
                                raise ValueError(("invalid closure counts", key))
                        elif "Closure checks" in counts or "Closure removed" in counts:
                            raise ValueError(("closure enabled in control", key))
                    if mode in ("binary-cover", "cover-paired") and run["status"] and "Binary covers" not in counts:
                        raise ValueError(("missing binary covers", key))
                    if mode == "pair-resolution" and run["status"] and "Pair resolvents" not in counts:
                        raise ValueError(("missing resolution count", key))
                    work_only = mode in ("work", "v3-work", "work-no-probe", "work-no-sub")
                    if (stage in (*BUDGET_PANELS, *WORK_PANELS, "adaptive-check", *GAP_PANELS, *TARGET_RUNS, "shop-passes")
                            and (work_only or mode in ("budget", "both", "deferred")) and run["status"]):
                        budget = counts.get("Startup budget")
                        delay = counts.get("Startup delay")
                        extra = 32000000 if work_only else 0
                        if (budget not in (0, 250000, 1000000) or type(delay) is not int or
                                not (5000000 + extra <= delay <= 32000000 + extra if budget == 0 else delay == 0)):
                            raise ValueError(("invalid startup budget", key))
                        if stage in (*STARTUP_PANELS, *WORK_PANELS, *GAP_PANELS, *TARGET_RUNS, "shop-passes"):
                            expected = required | {"Startup conflicts", "Periodic passes", "First pass conflicts"}
                            gate = counts.get("Startup conflicts", -1)
                            first = counts.get("First pass conflicts", -1)
                            if ((work_only or mode == "deferred") and budget == 250000 or
                                    not (1024 <= gate <= 8192 if mode == "deferred" and budget == 0 else gate == 0) or
                                    first > counts.get("Conflicts", 0) or (not counts.get("Periodic passes") and first)):
                                raise ValueError(("invalid first periodic pass", key))
                    if stage in ("gripper", "gripper-check", "phase-controls", *FOCUS_PANELS) and run["status"]:
                        expected = required | {"Learned clauses", "Learned literals", "Restarts", "Reused levels"}
                        if mode == "root-restart" and counts.get("Reused levels") != 0:
                            raise ValueError(("unexpected restart reuse", key))
                        if mode == "periodic":
                            pairs = (counts.get("Learned clauses", 0) + 3072) // 4096
                            if (counts.get("Branch heap holds") != (pairs+1)//2 or
                                    counts.get("Branch queue holds") != pairs//2):
                                raise ValueError(("invalid periodic holds", key))
                    if (stage in (*BRANCH_PANELS, *BUDGET_PANELS, "adaptive-check", "gripper", "phase-controls", *FOCUS_PANELS)
                            and mode in ("adaptive", "adaptive-focused", "both", "root-restart", "no-rephase", "saved", "triggers", "saved-triggers")
                            and run["status"]):
                        if (not {"Branch heap wins", "Branch queue wins", "Learned clauses"} <= counts.keys()
                                or counts["Branch heap wins"] + counts["Branch queue wins"] !=
                                (counts["Learned clauses"] + 3072) // 4096):
                            raise ValueError(("invalid branching samples", key))
                    if mode == "diversify" and run["status"] and "Stall restarts" not in counts:
                        raise ValueError(("missing stall count", key))
                    if (run["status"] and not expected.issubset(counts) or
                            any(type(x) is not int or x < 0 for x in counts.values())):
                        raise ValueError(("invalid CDCL counters", key, mode))
                if stage in ("closure", "closure-repeat"):
                    route = rows["mixed"].get("profile")
                    if route not in ("paired-modes", "packing-sweep", "pair-resolution", "factored", "group-cover") or (
                            route != rows["mixed-closure"].get("profile")):
                        raise ValueError(("inconsistent closure routes", key))
                if stage == "general" and rows["mixed"].get("profile") not in (
                        "paired-modes", "packing-sweep", "pair-resolution", "factored", "group-cover"):
                    raise ValueError(("missing mixed route", key))
                if stage in ("breadth", "endurance"):
                    direct = rows["specialists"].get("profile")
                    if direct not in ("default", "packing-sweep", "pair-resolution", "factored", "group-cover"):
                        raise ValueError(("invalid specialist", key))
                    fallback = direct == "default"
                    selected = "paired-modes" if fallback else direct
                    if rows["mixed"].get("profile") != selected:
                        raise ValueError(("inconsistent selectors", key))
                    if fallback and rows["mixed"]["status"] and "Binary covers" not in rows["mixed"]["counters"]:
                        raise ValueError(("missing fallback instrumentation", key))
                    control = rows["default" if fallback else "mixed"]
                    if rows["specialists"]["status"] and control["status"] and (
                            rows["specialists"]["counters"] != control["counters"]):
                        raise ValueError(("mismatched specialist control", key))
                if stage == "mixed":
                    # Wall limits can split a near-timeout pair. Compare
                    # deterministic work only when both runs finished.
                    fallback = rows["mixed"]["profile"] == "paired-modes"
                    control = rows["cover-paired" if fallback else "specialists"]
                    if rows["mixed"]["status"] and control["status"] and (
                            rows["mixed"]["counters"] != control["counters"]):
                        raise ValueError(("mixed search changed", key))
                matched = [rows[m]["counters"] for m in ("default", "watch-local", "sweep-only")
                           if m in rows and rows[m]["status"]]
                if any(x != matched[0] for x in matched):
                    raise ValueError(("watch maintenance changed search", key))
            if stage in ("classic", "phases", "extended"):
                check_decisions(key, rows)
            if stage == "runtime":
                chosen = rows["walk-time"]
                action = chosen["action"]
                if selections.setdefault(key[:2], action) != action:
                    raise ValueError(("nondeterministic runtime selection", key))
                control = rows[action]
                if action != "default" and chosen["status"] and (
                        "moves" not in chosen or "direct" not in chosen):
                    raise ValueError(("missing walk counters", key))
                if chosen["status"] and control["status"] and (
                        chosen.get("moves"), chosen.get("direct")) != (
                        control.get("moves"), control.get("direct")):
                    raise ValueError(("runtime action mismatch", key))
            for name in ("backbone-random", "backbone-target", "backbone-target-random"):
                if name not in rows:
                    continue
                a, b = rows["backbone" if "backbone" in rows else "backbone-target"], rows[name]
                if "changed" in a and "changed" in b and (a["scored"], a["phase"]) != (b["scored"], b["phase"]):
                    raise ValueError(("control coverage differs", key))
    return results


def selections(groups, modes):
    # A predictor cannot know which seed will be lucky. Keep both test
    # seeds out of training and use only the family ID at prediction time.
    arms = sorted(set(modes) - {"kissat"}, key=lambda m: (m != "default", m))
    cost = defaultdict(lambda: defaultdict(float))
    for (family, index, _), group in groups.items():
        for m in arms:
            cost[family, index][m] += group[m]["par2"]

    def best(keys):
        return min(arms, key=lambda m: sum(cost[k][m] for k in keys))

    fixed = best(list(cost))
    out = {}
    for test in cost:
        train = [k for k in cost if k != test]
        same = [k for k in train if k[0] == test[0]]
        global_pick = best(train)
        out[test] = {"loo-global": global_pick, "loo-family": best(same) if same else global_pick,
                     "oracle-formula": best([test])}
    selected = {}
    for key, group in groups.items():
        choices = dict(out[key[:2]])
        choices["oracle-run"] = min(arms, key=lambda m: group[m]["par2"])
        selected[key] = {**group, **{m: dict(group[p], selected=p) for m, p in choices.items()}}
    return fixed, selected, list(choices)


def audit(root=ROOT/"ai/results"):
    """Cross-check studies, including answers across budgets and frozen choices."""
    builds = json.loads((root/"study-builds.json").read_text())
    stages = {"baseline", "native", "special", "large", "graphs", "target",
              "repeat", "transfer", "neural", "final", "focus", "route", "walk", "cost", "runtime",
              "classic", "phases", "extended", "cdcl", "fresh", "repair", "block", "school", "switch", "tiles", "wide", "recheck", "picks", "reasons", "averages", "grid", "modes", "implications", "crosscheck", "scheduling", "mixed", "breadth", "endurance", "closure", "closure-repeat", "general", "j30", "proofs", "calendar", "refute", "jobshop", "refute-repeat", "jobshop-cost", "branching", "budgets", "adaptive-check", "focused-order", "budget-repeat", "gripper", "startup", "startup-repeat", "gripper-check", "phase-controls", "focus-transfer", "work-delay", "work-repeat", "focus-search", "shop-gap", "shop-passes", *SHOP_HOSTS, *TARGET_RUNS}
    if set(builds) != stages:
        raise ValueError("unexpected study inventory")
    fit = json.loads((root/"runtime.json").read_text())
    if tuple(fit["actions"]) != COST_MODES or fit["timings"] != digest(root/"study-cost.jsonl.gz"):
        raise ValueError("runtime fit does not match the timing archive")
    seen, counts, winners = {}, Counter(), {}
    for stage in sorted(stages):
        rows = list(records([root/f"study-{stage}.jsonl.gz"]))
        groups = validated(stage, rows)
        machines = builds[stage]
        if sorted(m["host"] for m in machines) != sorted({r["host"] for r in rows}):
            raise ValueError(("wrong hosts", stage))
        for m in machines:
            hashes = ["solver", "checker"] + (["source", "kissat"] if m["host"] != "local" else [])
            if stage in TARGET_RUNS:
                hashes.append("solver_v3")
            if any(not re.fullmatch("[0-9a-f]{64}", m.get(h, "")) for h in hashes):
                raise ValueError(("missing digest", stage))
        for row in rows:
            status, identity = row["status"], row["gbd"]
            if status and seen.setdefault(identity, status) != status:
                raise ValueError(("cross-study disagreement", identity))
            if stage == "cost":
                counts.update(s[1] for s in row["samples"])
            else:
                counts[status] += 1
        if stage in ("native", "baseline"):
            paired, modes = groups[5 if stage == "native" else 3]
            choices = NATIVE[1:] if stage == "native" else sorted(set(modes)-{"kissat"})
            winners[stage] = min(choices, key=lambda m: sum(g[m]["par2"] for g in paired.values()))
        print(stage, sum(len(row["samples"]) for row in rows) if stage == "cost" else len(rows))
    if set(FINAL) != {"default", "backbone", "kissat", *winners.values()}:
        raise ValueError(("holdout roster does not match screening", winners))
    print("Total", sum(counts.values()), "SAT", counts[10], "UNSAT", counts[20],
          "timeouts", counts[0], "screen winners", winners)


def intervention_report(stage, groups):
    if stage == "route":
        for m in ("router", "router-rules"):
            picks = Counter((k[0], g[m]["profile"]) for k, g in groups.items())
            print(m, "selections", dict(sorted(picks.items())))
        contrasts = [("router", "router-rules"), ("router", "specialist")]
    else:
        contrasts = [(m, "witness") for m in ("walk-neural", "walk-future", "walk-progress",
                                               "walk-patience", "walk-evolved")]
        contrasts.extend([("walk-progress", "walk-patience"),
                          ("restart-neural", "restart-random")])
        for m in ("restart-neural", "restart-random"):
            print(m, "runs with events", sum(bool(g[m].get("restarts")) for g in groups.values()))
        for m in ("witness", "walk-neural", "walk-future", "walk-progress",
                  "walk-patience", "walk-evolved"):
            runs = [g[m] for g in groups.values()]
            print(m, "direct", sum(r.get("direct", False) for r in runs),
                  "cuts logged", sum(r.get("cut", False) for r in runs),
                  "completed planted moves", sum(r.get("moves", 0) for r in runs
                                                 if r["family"] == "planted" and r["status"]))
    for mode, ref in contrasts:
        print(mode, "vs", ref, "PAR-2 reduction %.2f%% [%.2f, %.2f]" %
              par2_reduction(groups, mode, ref))


def head_to_head(groups, mode, reference="kissat"):
    """Separate coverage from speed on formulas both solvers finish."""
    only, missed = [], []
    wins = losses = ties = neither = 0
    for key, group in groups.items():
        a, b = group[mode], group[reference]
        if a["status"] and b["status"]:
            wins += a["par2"] < b["par2"]
            losses += a["par2"] > b["par2"]
            ties += a["par2"] == b["par2"]
        elif a["status"]:
            only.append(key)
        elif b["status"]:
            missed.append(key)
        else:
            neither += 1
    return dict(only=only, missed=missed, neither=neither, faster=wins, slower=losses, tied=ties)


def compare_searches(pairs):
    """Summarize matched runs without treating the timeout penalty as elapsed time."""
    common = [(a, b) for a, b in pairs if a["status"] and b["status"]]
    return dict(
        pairs=len(pairs), shared=len(common),
        left_only=sum(bool(a["status"]) and not b["status"] for a, b in pairs),
        right_only=sum(bool(b["status"]) and not a["status"] for a, b in pairs),
        neither=sum(not (a["status"] or b["status"]) for a, b in pairs),
        same_proof=sum(a["proof_sha256"] == b["proof_sha256"] for a, b in common),
        same_counters=sum(a["counters"] == b["counters"] for a, b in common),
        left_faster=sum(a["par2"] < b["par2"] for a, b in common),
        right_faster=sum(a["par2"] > b["par2"] for a, b in common),
        left_seconds=round(sum(a["par2"] for a, _ in common), 3),
        right_seconds=round(sum(b["par2"] for _, b in common), 3),
        median_ratio=round(median(a["par2"]/b["par2"] for a, b in common), 3) if common else None)


def host_comparison(stages, root=ROOT/"ai/results"):
    """Compare matched native or shared-target runs on the two Linux machines."""
    def load_panel(stage):
        rounds = validated(stage, list(records([root/f"study-{stage}.jsonl.gz"])))
        (panel, _), = rounds.values()
        return {(i, seed, mode): row for (_, i, seed), g in panel.items() for mode, row in g.items()}

    groups = {host: load_panel(stage) for stage, host in stages.items()}
    left, right = groups["ai01"], groups["ai02"]
    if left.keys() != right.keys() or any(
            (left[k]["core"], left[k]["gbd"], left[k]["seconds"]) !=
            (right[k]["core"], right[k]["gbd"], right[k]["seconds"]) for k in left):
        raise ValueError("unmatched host schedules")
    print("Left ai01, right ai02. Time ratio ai01 / ai02 on joint solves.")
    print("All", compare_searches([(left[k], right[k]) for k in left]))
    for mode in sorted({k[2] for k in left}):
        pairs = [(left[k], right[k]) for k in left if k[2] == mode]
        print(mode, compare_searches(pairs))
    for i in sorted({k[0] for k in left}):
        pairs = [(left[k], right[k]) for k in left if k[0] == i]
        print("Project", i, compare_searches(pairs))
    old, _ = validated("shop-gap", list(records([root/"study-shop-gap.jsonl.gz"])))[20]
    misses = [(i, seed, m) for (_, i, seed), g in old.items() for m, r in g.items() if not r["status"]]
    for key in misses:
        if key in left:
            print("Original timeout", *key, *[round(row["par2"], 3) if row["status"] else "timeout"
                                              for row in (left[key], right[key])])
    if stages == TARGET_HOSTS:
        builds = json.loads((root/"study-builds.json").read_text())
        print("Identical v3 binary", len({builds[s][0]["solver_v3"] for s in stages}) == 1)
        for label, modes in (("native", ("default", "work")), ("v3", ("v3", "v3-work"))):
            print(label, "across hosts", compare_searches([(left[k], right[k]) for k in left if k[2] in modes]))
        if "target-reverse" in builds:
            groups["ai02 reversed"] = load_panel("target-reverse")
            print("Same ai02 binaries on repeat", all(
                builds["target-ai02"][0][k] == builds["target-reverse"][0][k] for k in ("solver", "solver_v3")))
        for label, rows in groups.items():
            pairs = [(r, rows[i, seed, v3]) for native, v3 in (("default", "v3"), ("work", "v3-work"))
                     for (i, seed, m), r in rows.items() if m == native]
            print(label, "native vs v3", compare_searches(pairs))


def combined_panel(original, repeat):
    """Validate each schedule before pairing all seeds on the same formulas."""
    rows = []
    for stage, observations in (("wide", original), ("recheck", repeat)):
        groups, _ = validated(stage, observations)[60]
        rows.extend(r for g in groups.values() for r in g.values())
    return pair(rows, "default")


def report_seeds(groups, modes):
    seeds = sorted({k[2] for k in groups})
    for seed in seeds:
        subset = {k: g for k, g in groups.items() if k[2] == seed}
        report(subset, modes, "default", f"seed {seed}")
    report(groups, modes, "default", "All seeds")
    # Repeat the original seed-757 sensitivity check on the same two families.
    other = {k: g for k, g in groups.items() if k[0] not in ("mchess", "tseitingrid")}
    report(other, modes, "default", "Excluding mchess and tseitingrid")
    for mode in modes:
        hits = Counter(k[:2] for k, g in groups.items() if g[mode]["status"])
        print(mode, "solved on any seed", len(hits), "on all seeds",
              sum(n == len(seeds) for n in hits.values()))
        if mode != "kissat":
            print(mode, "vs kissat", head_to_head(groups, mode))
            print("PAR-2 reduction vs Kissat %.2f%% [%.2f, %.2f]" %
                  par2_reduction(groups, mode, "kissat"))


def analyze(stage, records):
    for limit, (groups, modes) in validated(stage, records).items():
        report(groups, modes, "default", f"{limit}s")
        for mode in modes:
            runs = [g[mode] for g in groups.values()]
            print(mode, "SAT", sum(r["status"] == 10 for r in runs),
                  "UNSAT", sum(r["status"] == 20 for r in runs),
                  "peak MiB", round(max(r["rss_kib"] for r in runs)/1024, 1))
            if mode.startswith("backbone"):
                events = [r for r in runs if "changed" in r]
                print("  events", len(events), "changed runs", sum(bool(r["changed"]) for r in events),
                      "inference CPU", round(sum(r["advice"] for r in events), 4))
        if "backbone-target-random" in modes:
            print("target vs randomized target %.2f%% [%.2f, %.2f]" %
                  par2_reduction(groups, "backbone-target", "backbone-target-random"))
        sample = groups
        if stage in ("switch", "wide", "recheck"):
            for mode in modes:
                if mode == "default":
                    continue
                gains = [(i, seed) for (_, i, seed), g in groups.items()
                         if g[mode]["status"] and not g["default"]["status"]]
                losses = [(i, seed) for (_, i, seed), g in groups.items()
                          if not g[mode]["status"] and g["default"]["status"]]
                print(mode, "gains", gains, "losses", losses)
            completed = [g["diversify"] for g in groups.values() if g["diversify"]["status"]]
            print("Diversified among completed runs", sum(r["counters"]["Stall restarts"] > 0
                                                            for r in completed), "of", len(completed))
            union = sum(any(r["status"] for m, r in g.items() if m != "kissat") for g in groups.values())
            print("BSAT union (oracle upper bound)", union)
        if "kissat" in modes and stage in ("wide", "recheck", "reasons", "grid", *PANELS):
            for mode in modes:
                if mode != "kissat":
                    print(mode, "vs kissat", head_to_head(groups, mode))
        if stage == "repair":
            for family in REPAIR_OPTIONS:
                subset = {k: g for k, g in groups.items() if k[0] == family}
                report(subset, modes, "default", family)
                if family == "battleship":
                    print("direct covers", sum(g["family-policy"].get("direct", False)
                                               for g in subset.values()))
        if stage in SHARED_PROOFS:
            common = [g for g in groups.values() if all(r["status"] == 20 for r in g.values())]
            for mode in modes:
                print(mode, len(common), "shared refutations, total proof bytes",
                      sum(g[mode]["proof_bytes"] for g in common), "checker seconds",
                      round(sum(g[mode]["check_seconds"] for g in common), 2),
                      "solver seconds", round(sum(g[mode]["par2"] for g in common), 3))
                if mode != "kissat":
                    print(mode, "shared proof conflicts", sum(g[mode]["counters"]["Conflicts"] for g in common))
        if stage in PROOF_METRICS:
            for mode in modes:
                proofs = [g[mode] for g in groups.values() if g[mode]["status"] == 20]
                if stage == "tiles":
                    print(mode, {c: sum(r["counters"][c] for r in proofs)
                                 for c in ("Conflicts", "Decisions", "Propagations")})
                print(mode, len(proofs), "verified proofs, total MiB",
                      round(sum(r["proof_bytes"] for r in proofs)/2**20, 2),
                      "checker seconds", round(sum(r["check_seconds"] for r in proofs), 2))
        if stage == "fresh":
            print("watch-local vs sweep-only PAR-2 reduction %.2f%% [%.2f, %.2f]" %
                  par2_reduction(groups, "watch-local", "sweep-only"))
            for m in ("watch-local", "sweep-only"):
                complete = [g for g in groups.values() if g[m]["status"] and g["default"]["status"]]
                if complete:
                    saving = median(100*(1-g[m]["par2"]/g["default"]["par2"]) for g in complete)
                    print(m, len(complete), "completed pairs, median wall saving %.2f%%" % saving)
        if stage == "cdcl":
            # Most families have one instance. Draw whole formulas across
            # families and preserve both seeds in each bootstrap draw.
            sample = {("all", i, seed): g for (_, i, seed), g in groups.items()}
            for title, flag in (("historical misses", True), ("other families", False)):
                subset = {k: g for k, g in groups.items() if (k[1] in MISSES) == flag}
                report(subset, modes, "default", title)
        if stage in ("averages", *PANELS) and stage not in ("breadth", "proofs", "calendar", *SHOP_PANELS):
            # Several families contribute just one formula. Resample whole
            # formulas across families and keep seeds together.
            sample = {("all", i, seed): g for (_, i, seed), g in groups.items()}
        if stage in ("refute", "refute-repeat"):
            comparisons = [("heap-only", "default"), ("thin-short", "default")]
            if stage == "refute":
                comparisons.extend([("short", "default"), ("thin", "default"), ("thin-short", "thin")])
            else:
                comparisons.extend([("heap-thin-short", "heap-only"), ("heap-thin-short", "thin-short")])
            for variant, ref in comparisons:
                both = [g for g in groups.values() if g[ref]["status"] == g[variant]["status"] == 20]
                print(variant, "vs", ref, head_to_head(groups, variant, ref))
                for m in (ref, variant):
                    print(m, len(both), "joint proofs", sum(g[m]["proof_bytes"] for g in both),
                          "bytes", sum(g[m]["counters"]["Conflicts"] for g in both), "conflicts")
        if stage in ("gripper", "phase-controls"):
            # Estimate variation over solver seeds on this one input only.
            sample = {("seeds", seed, 0): g for (_, _, seed), g in groups.items()}
            print("Intervals over seeds on a single formula")
            for m in sorted(set(modes) - {"adaptive-focused"}):
                target = "adaptive-focused"
                shared = [g for g in groups.values() if g[m]["status"] == g[target]["status"] == 20]
                print(target, "vs", m, head_to_head(groups, target, m))
                print("PAR-2 reduction %.2f%% [%.2f, %.2f]" % par2_reduction(sample, target, m))
                for arm in (target, m):
                    r = [g[arm] for g in shared]
                    print(arm, len(r), "paired proofs", round(sum(x["par2"] for x in r), 3),
                          "seconds", sum(x["proof_bytes"] for x in r), "bytes")
                    if arm != "kissat":
                        print(arm, {k: sum(x["counters"][k] for x in r) for k in
                                    ("Conflicts", "Propagations", "Restarts", "Reused levels", "Learned literals")})
        if stage in ("phase-controls", *FOCUS_PANELS):
            comparisons = [("adaptive", "triggers"), ("saved", "saved-triggers"),
                           ("adaptive", "saved"), ("triggers", "saved-triggers")]
            if stage in FOCUS_PANELS:
                shared = [g for g in groups.values() if all(r["status"] for r in g.values())]
                for m in modes:
                    print(m, len(shared), "shared solves, seconds", round(sum(g[m]["par2"] for g in shared), 3))
                print("Periodic completed probe pairs on",
                      sum(g["periodic"]["counters"]["Learned clauses"] >= 1024 for g in shared),
                      "of", len(shared), "shared solves")
                comparisons.extend([("adaptive", "saved-triggers"), ("heap-only", "periodic"),
                                    ("adaptive-focused", "periodic"), ("adaptive", "adaptive-focused")])
            for reference, variant in comparisons:
                print(variant, "vs", reference, head_to_head(groups, variant, reference))
                print(variant, "vs", reference, "PAR-2 reduction %.2f%% [%.2f, %.2f]" %
                      par2_reduction(sample, variant, reference))
        if stage == "gripper-check":
            for i in PANELS[stage]:
                subset = {k: g for k, g in groups.items() if k[1] == i}
                report(subset, modes, "default", f"Gripper check {i}")
                shared = [g for g in subset.values() if all(r["status"] for r in g.values())]
                print(len(shared), "shared solves, conflicts",
                      {m: sum(g[m]["counters"]["Conflicts"] for g in shared)
                       for m in modes if m != "kissat"})
                print("adaptive-focused vs periodic", head_to_head(subset, "adaptive-focused", "periodic"))
        if stage in BRANCH_PANELS:
            for variant in ("adaptive", "adaptive-focused"):
                if variant not in modes:
                    continue
                completed = [g[variant]["counters"] for g in groups.values() if g[variant]["status"]]
                for field in ("Branch heap wins", "Branch queue wins"):
                    print(variant, field, "on completed runs", sum(c[field] for c in completed))
                for m in sorted(set(modes) - {variant, "kissat"}):
                    print(variant, "vs", m, head_to_head(groups, variant, m))
        if stage in (*BUDGET_PANELS, "adaptive-check"):
            variant = "deferred" if stage in STARTUP_PANELS else "both"
            for m in ("budget", variant):
                completed = [g[m]["counters"] for g in groups.values() if g[m]["status"]]
                print(m, "completed startup budgets", dict(Counter(c["Startup budget"] for c in completed)))
                if stage in STARTUP_PANELS:
                    print(m, "completed before first periodic pass", sum(not c["Periodic passes"] for c in completed))
            print(variant, "vs budget", head_to_head(groups, variant, "budget"))
            if stage in STARTUP_PANELS:
                for original, subset in sorted(startup_groups(groups).items()):
                    print("Original budget", original, len(subset), "matched solves, seconds",
                          {m: round(sum(g[m]["par2"] for g in subset), 4)
                           for m in ("budget", "deferred", "no-pre")})
                    counters = [g["deferred"]["counters"] for g in subset]
                    print("First pass before conflict threshold",
                          sum(1 for c in counters if c["Periodic passes"] and
                              c["First pass conflicts"] < c["Startup conflicts"]))
                for ref in ("no-pre", "budget"):
                    print("deferred vs", ref, "PAR-2 reduction %.2f%% [%.2f, %.2f]" %
                          par2_reduction(sample, variant, ref))
        if stage in (*GAP_PANELS, *TARGET_RUNS, "shop-passes"):
            reference = "kissat" if stage in GAP_PANELS else "work"
            for i in PANELS[stage]:
                subset = {k: g for k, g in groups.items() if k[1] == i}
                report(subset, modes, reference, f"Job shop {i}")
                for mode in modes:
                    if mode == reference:
                        continue
                    shared = [g for g in subset.values() if g[mode]["status"] and g[reference]["status"]]
                    print(mode, "vs", reference, head_to_head(subset, mode, reference))
                    for arm in (mode, reference):
                        print(arm, len(shared), "joint solves",
                              round(sum(g[arm]["par2"] for g in shared), 3), "seconds",
                              {k: sum(g[arm]["counters"][k] for g in shared)
                               for k in ("Conflicts", "Decisions", "Propagations")})
        if stage in WORK_PANELS:
            paired, same = work_comparison(groups)
            print("Matching work and deferred counters", same, "of", paired, "joint solves")
            print("work vs deferred", head_to_head(groups, "work", "deferred"))
            print("work vs deferred PAR-2 reduction %.2f%% [%.2f, %.2f]" %
                  par2_reduction(sample, "work", "deferred"))
        if stage in ("jobshop-cost", *BUDGET_PANELS, *WORK_PANELS, "adaptive-check"):
            common = [g for g in groups.values() if all(r["status"] for r in g.values())]
            for m in modes:
                print(m, len(common), "shared solves, seconds", round(sum(g[m]["par2"] for g in common), 3))
                if m != "kissat" or stage in KISSAT_STATS:
                    elim = "Eliminated" if m == "kissat" else "Eliminated variables"
                    for metric in ("Conflicts", "Decisions", "Propagations", elim):
                        if not all(metric in g[m]["counters"] for g in common):
                            continue
                        print(m, metric, sum(g[m]["counters"][metric] for g in common))
        if stage in ("calendar", "jobshop"):
            for ref, variant in (("cover-paired", "cover-selective"),
                                 ("cover-selective", "project-scheduling"),
                                 ("kissat", "project-scheduling")):
                print(variant, "vs", ref, head_to_head(groups, variant, ref))
                print("PAR-2 reduction %.2f%% [%.2f, %.2f]" %
                      par2_reduction(sample, variant, ref))
        if stage == "j30":
            sample = project_sample(groups)
            for ref, variant in (("cover-paired", "cover-full"),
                                 ("cover-paired", "cover-selective"),
                                 ("cover-full", "cover-selective"),
                                 ("cover-paired", "cover-stable"),
                                 ("cover-stable", "project-scheduling"),
                                 ("cover-selective", "project-scheduling"),
                                 ("kissat", "project-scheduling")):
                print(variant, "vs", ref, head_to_head(groups, variant, ref))
                print("PAR-2 reduction %.2f%% [%.2f, %.2f]" %
                      par2_reduction(sample, variant, ref))
            for mode in ("cover-full", "cover-selective", "project-scheduling"):
                done = [g[mode]["counters"] for g in groups.values() if g[mode]["status"]]
                print(mode, "completed", len(done), {k: sum(c[k] for c in done) for k in
                      ("Closure calls", "Closure skipped", "Closure checks", "Closure removed")})
        if stage in ("closure", "closure-repeat"):
            for ref, variant in (("default", "closure"), ("mixed", "mixed-closure")):
                report(groups, (ref, variant), ref, "Closure comparison")
                print(variant, "vs", ref, head_to_head(groups, variant, ref))
                # The common summary already compares each mode to default.
                for other in ([ref, "kissat"] if ref != "default" else ["kissat"]):
                    print(variant, "vs", other, "PAR-2 reduction %.2f%% [%.2f, %.2f]" %
                          par2_reduction(sample, variant, other))
                finished = [g[variant]["counters"] for g in groups.values() if g[variant]["status"]]
                print(variant, "completed runs", len(finished),
                      {k: sum(c[k] for c in finished) for k in
                       ("Closure checks", "Closure removed", "Binary minimize removed")})
        if stage == "general":
            print("Mixed routes", dict(Counter(g["mixed"]["profile"] for g in groups.values())))
            print("Mixed vs Kissat PAR-2 reduction %.2f%% [%.2f, %.2f]" %
                  par2_reduction(sample, "mixed", "kissat"))
        if stage in ("mixed", "breadth", "endurance"):
            for mode in ("specialists", "mixed"):
                print(mode, "routes", dict(Counter(g[mode]["profile"] for g in groups.values())))
        if stage in ("breadth", "endurance"):
            for ref in ("specialists", "kissat"):
                print("Mixed vs", ref, "PAR-2 reduction %.2f%% [%.2f, %.2f]" %
                      par2_reduction(sample, "mixed", ref))
            for desc, fallback in (("Fallback", True), ("Specialist", False)):
                subset = {k: g for k, g in groups.items()
                          if (g["specialists"]["profile"] == "default") == fallback}
                if subset:
                    report(subset, modes, "default", desc)
            other = {k: g for k, g in groups.items() if k[0] not in ("mchess", "tseitingrid")}
            if len(other) < len(groups):
                report(other, modes, "default", "Excluding mchess and tseitingrid")
        if stage == "mixed":
            checked = 0
            for g in groups.values():
                control = "cover-paired" if g["mixed"]["profile"] == "paired-modes" else "specialists"
                if g["mixed"]["status"] and g[control]["status"]:
                    checked += 1
            print("Mixed completed pairs with identical counters", checked)
            for reference in ("specialists", "cover-paired", "kissat"):
                report(groups, (reference, "mixed"), reference, "Selector comparison")
                print("Mixed vs", reference, "PAR-2 reduction %.2f%% [%.2f, %.2f]" %
                      par2_reduction(sample, "mixed", reference))
            other = {k: g for k, g in groups.items() if k[0] != "blockpuzzle"}
            report(other, modes, "default", "Excluding block puzzles")
        if "cover-paired" in modes:
            for mode in ("binary-cover", "cover-paired"):
                if mode not in modes:
                    continue
                additions = [g[mode]["counters"]["Binary covers"] for g in groups.values()
                             if g[mode]["status"]]
                print(mode, "completed runs with additions", sum(x > 0 for x in additions),
                      "of", len(additions), "at cap", additions.count(2048))
            for reference in ("paired-modes", "binary-cover"):
                if reference not in modes:
                    continue
                report(groups, (reference, "cover-paired"), reference, "Paired control")
                print("Combined vs", reference, "PAR-2 reduction %.2f%% [%.2f, %.2f]" %
                      par2_reduction(sample, "cover-paired", reference))
        if stage == "averages":
            report(groups, ("stable-conflicts", "focused-stable"), "stable-conflicts", "Stable control")
        if stage in ("cdcl", "repair", "block", "school", "tiles", "picks", "averages", "grid", *PANELS) and stage != "breadth":
            print("index seed", *modes)
            for (_, i, seed), g in sorted(groups.items()):
                print(i, seed, *["timeout" if not g[m]["status"] else round(g[m]["par2"], 3)
                                 for m in modes])
        if stage == "cdcl":
            both = [g for g in groups.values() if g["default"]["status"] and g["watch-local"]["status"]]
            if both:
                print("Matched completed searches", len(both), "median watch-local wall saving %.2f%%" %
                      median(100*(1-g["watch-local"]["par2"]/g["default"]["par2"]) for g in both))
        if stage in ("classic", "phases", "extended"):
            # The long panel has one formula per family. Resample whole
            # formulas across families there, keeping both seeds paired.
            if limit == 30:
                sample = {("all", i, seed): g for (_, i, seed), g in groups.items()}
            for mode in modes:
                if mode.startswith(("decision-", "phase-")):
                    print(mode, "actions", dict(Counter(g[mode]["point"][4]
                                                        for g in groups.values() if "point" in g[mode])))
            reached = [g["decision-phase"] for g in groups.values() if "point" in g["decision-phase"]]
            if reached:
                print("Flip reached", len(reached), "solved", sum(bool(r["status"]) for r in reached),
                      "median conflicts at first action", median(r["point"][0] for r in reached))
            if stage == "classic":
                for mode, ref in (("default", "kissat"), ("kissat", "default")):
                    print(mode, "exclusive vs", ref, dict(sorted(Counter(
                        key[0] for key, g in groups.items()
                        if g[mode]["status"] and not g[ref]["status"]).items())))
            if "decision-net" in modes:
                print("Net vs flip PAR-2 reduction %.2f%% [%.2f, %.2f]" %
                      par2_reduction(sample, "decision-net", "decision-phase"))
            if "decision-hold" in modes:
                print("Net vs hold PAR-2 reduction %.2f%% [%.2f, %.2f]" %
                      par2_reduction(sample, "decision-net", "decision-hold"))
            if stage == "phases":
                change = median(100*(1-g["watch-tight"]["rss_kib"]/g["default"]["rss_kib"])
                                for g in groups.values())
                print("Median paired RSS reduction with watch-tight %.2f%%" % change)
                print("flip counts", dict(Counter(len(g["phase-sparse"].get("flips", []))
                                                   for g in groups.values())))
        if stage in ("walk", "route"):
            intervention_report(stage, groups)
        if stage == "runtime":
            print("Selections", dict(Counter(g["walk-time"]["action"] for g in groups.values())))
            for mode, ref in (("walk-time", "witness"), ("walk-time", "walk-table"),
                              ("walk-time", "walk-future"), ("walk-table", "witness"),
                              ("walk-vector", "walk-future"), ("walk-table", "walk-future")):
                print(mode, "vs", ref, "PAR-2 reduction %.2f%% [%.2f, %.2f]" %
                      par2_reduction(groups, mode, ref))
        if stage in ("special", "graphs", "focus", "walk", "route", "cost", "runtime", "refute-repeat", "branching", "focused-order"):
            for family in sorted({k[0] for k in groups}):
                subset = {k: g for k, g in groups.items() if k[0] == family}
                report(subset, modes, "default", family)
                if stage == "focus":
                    direct = sum(g["specialist"].get("direct", False) and
                                 g["specialist"]["status"] == 10 for g in subset.values())
                    change = median(100*(1-g["lean"]["rss_kib"]/g["default"]["rss_kib"])
                                    for g in subset.values())
                    print(SPECIALIST[family], "direct solves", direct,
                          "median paired RSS reduction with lean %.2f%%" % change)
        if "kissat" in modes or stage in ("phases", "extended", "fresh", "switch"):
            solved = {m: {k[:2] for k, g in groups.items() if g[m]["status"]} for m in modes}
            print("Formula coverage", {m: len(ids) for m, ids in solved.items()})
            if stage in ("endurance", "closure", "closure-repeat", "j30", "calendar", *SHOP_PANELS,
                         "refute", "refute-repeat", *BRANCH_PANELS):
                missed = {m: {k[:2] for k, g in groups.items() if not g[m]["status"]} for m in modes}
                label = "Solved on all six seeds" if stage in ("refute-repeat", *GAP_PANELS, *BRANCH_PANELS) else "Solved on both seeds"
                print(label, {m: len(solved[m] - missed[m]) for m in modes})
        if "kissat" in modes:
            print("Default vs Kissat PAR-2 reduction %.2f%% [%.2f, %.2f]" %
                  par2_reduction(sample, "default", "kissat"))
        if stage == "baseline" and limit == 3:
            fixed, selected, derived = selections(groups, modes)
            report(selected, derived, fixed, "Selection")
            arms = [m for m in modes if m != "kissat"]
            for m in arms:
                complement = [k for k, g in groups.items() if g[m]["status"] and not g[fixed]["status"]]
                if complement:
                    print(m, "adds to", fixed, len(complement), "runs on", len({k[:2] for k in complement}), "formulas")
                unique = [key for key, group in groups.items() if group[m]["status"] and
                          sum(bool(group[a]["status"]) for a in arms) == 1]
                if unique:
                    print(m, "exclusive", unique)
            print("family vs global %.2f%% [%.2f, %.2f]" %
                  par2_reduction(selected, "loo-family", "loo-global"))
        else:
            for m in modes:
                if m != "default":
                    print(m, "PAR-2 reduction %.2f%% [%.2f, %.2f]" %
                          par2_reduction(sample, m, "default"))


def records(paths):
    for path in paths:
        with (gzip.open if path.suffix == ".gz" else open)(path, "rt") as f:
            yield from map(json.loads, f)


if __name__ == "__main__":
    stage = sys.argv[1]
    if stage == "audit":
        audit()
        sys.exit(0)
    if stage in ("shop-hosts", "shop-targets"):
        host_comparison(SHOP_HOSTS if stage == "shop-hosts" else TARGET_HOSTS)
        sys.exit(0)
    if stage == "seeds":
        report_seeds(*combined_panel(*(records([ROOT/f"ai/results/study-{s}.jsonl.gz"])
                                       for s in ("wide", "recheck"))))
        sys.exit(0)
    paths = list(map(Path, sys.argv[2:])) or [ROOT/f"ai/results/study-{stage}.jsonl.gz"]
    analyze(stage, records(paths))
