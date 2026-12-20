"""Paired tests of signed symmetry and row search on historical competition families."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
import random
import re
from pathlib import Path
from threading import Lock

from restart_work import METRICS, SPLIT, inputs_for, measure, order, validate_result

FAMILIES = ("clqcolor", "fclqcolor", "php", "rphp", "clqcl", "clique", "php_sudoku")
MISSES = (174, 275, 291, 324, 521)
MODES = {"default": [], "exact": ["--signed-rows"], "choices": ["--signed-choices"]}
EXTRA = ("Signed swaps", "Signed exclusions")
REFLECTIONS = {"mirror": ["--mirror-choices"], "partial": ["--partial-mirror"],
               "relaxed": ["--relaxed-mirror"]}
RELATION_MODES = {"relations", "coupled"}
ROW_MODES = {"rows", "fallback"} | RELATION_MODES
COLOR_MODES = {"combined"} | RELATION_MODES
AUTO_MODES = {"auto"} | COLOR_MODES
EXCLUSION_MODES = {"choices", "color"} | AUTO_MODES
SWAP_MODES = {"exact"} | EXCLUSION_MODES
PROOF_PANELS = ("early", "families", "family-repeat", "family-check", "family-final")


def panel(host, test):
    if host not in (1, 2):
        raise ValueError("expected host 1 or 2")
    if test in ("fixed-profile", "walk-long"):
        modes = {"default": [], "relations": ["--profile", "relations", "--fast-input"]}
        if test == "fixed-profile":
            return [("wide", i, 2073+host) for i in range(len(inputs_for("wide")))], modes, 4
        cases = [("combined", i, 2075+host)
                 for i, case in enumerate(inputs_for("combined")) if case["family"] == "connm"]
        return cases, modes, 10
    if test in ("walk", "walk-transfer"):
        if test == "walk":
            cases = [("combined", i, seed) for seed in (2067+host, 2069+host)
                     for i, case in enumerate(inputs_for("combined")) if case["family"] == "connm"]
        else:
            cases = [("walk-controls", i, 2071+host)
                     for i in range(len(inputs_for("walk-controls")))]
        modes = {"default": [], "off": ["--no-choice-walk"],
                 "adaptive": ["--adaptive-choice-walk"],
                 "relations": ["--profile", "relations", "--fast-input"]}
        return cases, modes, 2
    if test == "color-clock":
        # Repeat the two original seeds and add an independent seed per host.
        cases = [("combined", i, seed)
                 for seed in ((2065 if host == 1 else 2053), 2065+host)
                 for i, case in enumerate(inputs_for("combined")) if case["family"] == "sgen"]
        flags = ["--profile", "relations", "--fast-input"]
        modes = {"default": [], "coupled": [*flags, "--no-isolate-colors"], "relations": flags}
        return cases, modes, 2
    if test in ("family-check", "family-final"):
        # Swap hosts for the second seed, restore them for the third.
        machine, repeat = (3-host, 2065) if test == "family-check" else (host, 2068)
        cases, _, limit = panel(machine, "families")
        modes = {"default": [], "relations": ["--profile", "relations", "--fast-input"]}
        return [(g, i, repeat) for g, i, _ in cases], modes, limit
    if test == "orders":
        cases = [("combined", i, 2062+host) for i, case in enumerate(inputs_for("combined"))
                 if case["family"] == "gt-"]
        return cases, {"default": [], "relations": ["--profile", "relations"]}, 3
    if test == "family-repeat":
        pack = inputs_for("combined")
        skip = {pack[i]["family"] for i in MISSES}
        cases = [(g, i, 2060+host) for g, i, _ in panel(host, "outside")[0]
                 if pack[i]["family"] not in skip]
        modes = {"default": [], "fast": ["--fast-input"],
                 "relations": ["--fast-input", "--profile", "relations"]}
        return cases, modes, 3
    if test == "families":
        pack = inputs_for("combined")
        skip = {pack[i]["family"] for i in MISSES}
        cases = [("combined", i, 2053) for i, x in enumerate(pack) if x["family"] not in skip]
        modes = {"default": [], "combined": ["--auto-symmetry"], "relations": ["--profile", "relations"]}
        return cases[host-1::2], modes, 2
    if test in ("fallback", "outside"):
        modes = {"default": [], "rows": ["--profile", "row-search"],
                 "fallback": ["--profile", "row-mixed"]}
        if test == "fallback":
            cases, _, limit = panel(host, "recovery")
            return cases, modes, limit
        # New seeds on the 45 neighbors and one middle entry per other
        # filename group. Fix these controls by manifest order, not outcomes.
        pack = inputs_for("combined")
        same = {pack[i]["family"] for i in MISSES}
        groups = {}
        for i, case in enumerate(pack):
            groups.setdefault(case["family"], []).append(i)
        controls = [i for family, ids in groups.items()
                    for i in (ids if family in same else [ids[len(ids)//2]]) if i not in MISSES]
        return [("combined", i, 2030+host) for i in controls], modes, 3
    if test == "remaining":
        # Keep the original eight seeds and add eight new ones.
        cases = [("combined", i, seed) for seed in range(2021, 2037) for i in (291, 521)]
        return cases, {"default": [], "mixed": ["--profile", "mixed"],
                       "random": ["--random-phase"], "cover": ["--profile", "binary-cover"]}, 3
    if test == "neighbors":
        pack = inputs_for("combined")
        families = {pack[i]["family"] for i in MISSES}
        # Both hosts run the other 45 inputs, using different seeds.
        cases = [("combined", i, 2028+host) for i, case in enumerate(pack)
                 if case["family"] in families and i not in MISSES]
        return cases, {"default": [], "rows": ["--profile", "row-search"]}, 3
    if test in ("misses", "recovery"):
        cases = [("combined", i, seed) for seed in range(2021, 2029)
                 for i in MISSES[1:]]
        # Run the expensive reference proof check last.
        cases.append(("combined", MISSES[0], 2021))
        if test == "recovery":
            return cases, {"default": [], "rows": ["--profile", "row-search"]}, 3
        return cases, {"default": [], "stable": ["--stable-conflicts"]}, 3
    if test == "x9":
        _, modes, limit = panel(host, "combined")
        return [("combined", 492, seed) for seed in range(2021, 2029)], modes, limit
    if test == "early":
        cases, _, limit = panel(host, "combined")
        return cases, {"default": [], "combined": ["--auto-symmetry"]}, limit
    if test == "combined":
        cases = [("combined", i, 2021) for i in range(len(inputs_for("combined")))]
        modes = {"default": [], "auto": ["--auto-choices"], "combined": ["--auto-symmetry"]}
        return cases[host-1::2], modes, 3
    if test == "replicate":
        cases = [("transfer", i, 1982+host) for i in (1, 13, 14, 18)]
        return cases, {"default": [], "auto": ["--auto-choices"]}, 12
    if test in ("colors", "ordered", "shuffle"):
        cases = [(g, i, 1990+host) for g in ("transfer", "coloring")
                 for i, row in enumerate(inputs_for(g))
                 if g == "coloring" or row["family"] in ("color", "queen")]
        if test == "shuffle":
            cases = [(g, i, seed) for g, i, seed in cases
                     if (g == "transfer" and 45 <= i <= 47) or (g == "coloring" and i in (5, 6))]
        return cases, {"default": [], "color": ["--color-choices"]}, 5
    if test == "transfer":
        cases = [("transfer", i, 1981) for i in range(len(inputs_for("transfer")))]
        modes = {"default": [], "choices": MODES["choices"], "auto": ["--auto-choices"]}
        return cases[host-1::2], modes, 5
    if test == "reflect":
        cases = [(g, i, 1) for g in ("baseline", "fresh", "wide")
                 for i, row in enumerate(inputs_for(g)) if row["family"] == "Schur"]
        cases += [(g, i, 1970+host) for g, i in (("baseline", 120), ("baseline", 121),
                  ("fresh", 57), ("wide", 38), ("wide", 39))]
        return cases, REFLECTIONS, 16
    if test == "revised":
        cases, _, limit = panel(host, "broad")
        # Start long proof checks early on separate cores, preserving host
        # and seed assignments. Solver limits exclude proof checking.
        heavy = {("wide", 7), ("final", 25)}
        cases.sort(key=lambda job: job[:2] not in heavy)
        return cases, {"default": [], "auto": ["--auto-choices"]}, limit
    if test == "recheck":
        # All seven gains and the one loss in the original broad panel.
        cases = [(g, i, 1961 if host == 1 else 1974) for g, indices in
                 (("baseline", (14, 80, 81)), ("fresh", (9, 36)), ("wide", (2, 24)),
                  ("final", (25,))) for i in indices]
        return cases, {"default": [], "auto": ["--auto-choices"]}, 12
    if test == "broad":
        cases = [(group, i, 1961) for group in ("baseline", "fresh", "wide", "final")
                 for i in range(len(inputs_for(group)))]
        modes = {"default": [], "choices": MODES["choices"], "auto": ["--auto-choices"]}
        return cases[host-1::2], modes, 5
    if test == "matrix":
        cases = [(group, i, 1941) for group in ("baseline", "fresh", "wide", "final")
                 for i, row in enumerate(inputs_for(group)) if row["family"] in FAMILIES]
        return cases[host-1::2], MODES, 12
    if test in ("mirror", "confirm"):
        cases = [(group, i, 1829) for group in ("baseline", "fresh", "wide")
                 for i, row in enumerate(inputs_for(group)) if row["family"] == "Schur"]
        if test == "confirm":
            # Standard BSAT seed on the full pack and another seed on
            # the three gains plus two formulas missed by all solvers.
            cases = [(g, i, 1) for g, i, _ in cases]
            cases += [(g, i, 1950+host) for g, i in (("baseline", 120), ("baseline", 121),
                      ("fresh", 57), ("wide", 38), ("wide", 39))]
            return cases, {"default": [], "mirror": ["--mirror-choices"]}, 16
        cases += [("wide", 38, seed) for seed in (1921, 1922, 1923, 1924, 1931)]
        return cases, {"default": [], "mirror": ["--mirror-choices"]}, 24
    if test == "repeat":
        # All eight gains relative to default at twelve seconds.
        cases = [(g, i, 1942+host) for g, ids in (("baseline", (14, 15, 80, 81)),
                 ("fresh", (9, 36)), ("wide", (2, 24))) for i in ids]
        return cases, {"default": [], "choices": MODES["choices"]}, 30
    raise ValueError(test)


def annotate_walk(row, output, stats):
    annotate(row, output, stats)
    row["Choice moves"] = int(stats.get("Choice moves", 0))
    row["Choice stalled"] = int(stats.get("Choice stalled", 0))


def annotate(row, output, stats):
    if row["mode"] in RELATION_MODES:
        for key in ("Guarded width", "Order reductions"):
            row[key] = int(stats[key])
    if row["mode"] in ROW_MODES:
        row["route"] = re.search(r"^c route (\S+)$", output, re.M)[1]
        row["Support model"] = int(stats["Support model"])
        row["Pair resolvents"] = int(stats.get("Pair resolvents", 0))
        row["walk_model"] = bool(re.search(r"^c Assignment walk +: \d+ moves, solved$", output, re.M))
    if row["mode"] in AUTO_MODES:
        row["Choices selected"] = int(stats["Choices selected"])
    if row["mode"] in COLOR_MODES:
        row["Color core width"] = int(stats["Color core width"])
    if row["mode"] in ("partial", "relaxed"):
        for key in ("Mirror limit", "Mirror mismatches", "Partial conflicts", "Relaxed conflicts"):
            row[key] = int(stats[key])
    if row["mode"] in REFLECTIONS:
        for key in ("Mirror pairs", "Mirror conflicts", "Mirror model"):
            row[key] = int(stats[key])
    for name in EXTRA:
        row[name] = int(stats.get(name, 0))


def shuffle_colors(data, seed):
    """Rename variables, flip signs and permute the one-clause-per-line inputs."""
    rng = random.Random(seed)
    header, *lines = data.decode("ascii").splitlines()
    p, cnf, variables, count = header.split()
    names = [v*rng.choice((1, -1)) for v in range(1, int(variables)+1)]
    rng.shuffle(names)
    clauses = [list(map(int, line.split())) for line in lines if line.strip()]
    if (p, cnf) != ("p", "cnf") or len(clauses) != int(count):
        raise ValueError(header)
    rng.shuffle(clauses)
    result = [header]
    for row in clauses:
        if row.pop() != 0 or not all(row):
            raise ValueError("unexpected clause layout")
        mapped = (names[abs(x)-1] * (1 if x > 0 else -1) for x in row)
        result.append(" ".join(map(str, mapped))+" 0")
    return ("\n".join(result)+"\n").encode("ascii")


def collect(path, root, solver, checker, kissat, host, test, matching_checker=None):
    cases, modes, limit = panel(host, test)
    if (kissat is None) != (test in ("revised", "early")):
        raise ValueError("only the two-way timing panels omit Kissat")
    if (matching_checker is not None) != (test in PROOF_PANELS):
        raise ValueError("provide the matching checker for early or family panels")
    lock = Lock()

    def permute(data):
        return shuffle_colors(data, 2000+host)

    def worker(core):
        for group, index, seed in cases[core::8]:
            for row in measure(index, core, seed, root, solver, checker, kissat, group,
                               flags=modes, limit=limit, wall_limit=True,
                               annotate=annotate_walk if test in ("walk", "walk-transfer") else annotate,
                               transform=permute if test == "shuffle" else None,
                               matching_checker=matching_checker, proof_stats=test in PROOF_PANELS):
                with lock:
                    out.write(json.dumps(dict(row, host=host, group=group))+"\n")
                    out.flush()
                    print(group, index, row["mode"], row["status"], row["seconds"], flush=True)

    with gzip.open(path, "xt") as out, ThreadPoolExecutor(8) as pool:
        list(pool.map(worker, range(8)))


def validate(rows, host, test):
    cases, modes, limit = panel(host, test)
    expected, builds = {}, {}
    for slot, (group, index, seed) in enumerate(cases):
        for pos, mode in enumerate(order(index, seed, test not in ("revised", "early"), modes)):
            expected[group, index, seed, mode] = slot % 8, pos
    for row in rows:
        mode = row["mode"]
        key = row["group"], row["index"], row["seed"], mode
        solver = "kissat" if mode == "kissat" else "bsat"
        if (row["host"] != host or expected.pop(key, None) != (row["core"], row["position"])
                or builds.setdefault(solver, row["solver"]) != row["solver"]):
            raise ValueError(("wrong job or build", key))
        validate_result(row, True, limit, False, (*METRICS, *SPLIT, *EXTRA), True)
        if test in ("walk", "walk-transfer") and row["status"] and mode != "kissat":
            moves, cut = row["Choice moves"], row["Choice stalled"]
            if (type(moves) is not int or not 0 <= moves <= 2000000 or (mode == "off" and moves)
                    or type(cut) is not int or cut not in (0, 1)
                    or (cut and (mode not in ("adaptive", "relations") or moves < 16384))):
                raise ValueError(("invalid choice walk", key))
        elif {"Choice moves", "Choice stalled"}.intersection(row):
            raise ValueError(("unexpected choice walk", key))
        if mode in RELATION_MODES and row["status"]:
            width, steps = row["Guarded width"], row["Order reductions"]
            if (type(width) is not int or not 0 <= width <= 192 or type(steps) is not int
                    or not 0 <= steps <= 96*95 or (width and (row["status"] != 20 or row["Conflicts"]))):
                raise ValueError(("invalid relation counters", key))
        elif {"Guarded width", "Order reductions"}.intersection(row):
            raise ValueError(("unexpected relation counters", key))
        if mode in ROW_MODES and row["status"]:
            route = row["route"]
            model, walk, pairs = row["Support model"], row["walk_model"], row["Pair resolvents"]
            if (route not in ("default", "pair-resolution", "direct-walk", "paired-modes")
                    or (route == "paired-modes" and mode != "fallback")
                    or (route == "default" and mode == "fallback")
                    or type(model) is not int or model not in (0, 1) or type(walk) is not bool
                    or type(pairs) is not int or (model and walk)
                    or (walk and route != "direct-walk")
                    or ((model or walk) and (row["status"] != 10 or row["Conflicts"]))
                    or pairs < 0 or (pairs and route != "pair-resolution")):
                raise ValueError(("bad row search", key))
        elif {"route", "Support model", "walk_model", "Pair resolvents"}.intersection(row):
            raise ValueError(("unexpected row search", key))
        swaps, exclusions = (row.get(k, 0) for k in EXTRA)
        if mode in AUTO_MODES and row["status"]:
            if row["Choices selected"] not in (0, 1) or (swaps and not row["Choices selected"]):
                raise ValueError(("bad activation", key))
        elif "Choices selected" in row:
            raise ValueError(("unexpected activation", key))
        if mode in COLOR_MODES and row["status"]:
            width = row["Color core width"]
            if (type(width) is not int or not 0 <= width <= 64
                    or (width and (swaps or row["status"] != 20 or row["Conflicts"]))):
                raise ValueError(("invalid color witness", key))
        elif "Color core width" in row:
            raise ValueError(("unexpected color witness", key))
        if test in PROOF_PANELS and row["status"] == 20:
            kind = "matching" if row.get("Color core width", 0) > 30 else "drat"
            digest = row["checker"]
            if (not re.fullmatch("[a-f0-9]{64}", digest) or builds.setdefault(kind, digest) != digest
                    or builds.get("drat") == builds.get("matching")
                    or type(row["proof_bytes"]) is not int or row["proof_bytes"] <= 0
                    or not 0 < row["check_seconds"] <= 1201):
                raise ValueError(("bad proof check", key))
        elif {"checker", "proof_bytes", "check_seconds"}.intersection(row):
            raise ValueError(("unexpected proof measurement", key))
        if (exclusions > swaps or (exclusions and mode not in EXCLUSION_MODES)
                or (swaps and mode not in SWAP_MODES)):
            raise ValueError(("invalid symmetry counts", key))
        if (mode not in REFLECTIONS or not row["status"]) and any(k.startswith("Mirror ") for k in row):
            raise ValueError(("unexpected trial statistics", key))
        if mode in REFLECTIONS and row["status"]:
            success = row["Mirror model"]
            if mode != "mirror":
                if (not 0 <= row["Mirror mismatches"] <= row["Mirror limit"] <= 32
                        or (row["Mirror mismatches"] and not success)
                        or row["Partial conflicts"] != (row["Mirror conflicts"] if mode == "partial" else 0)
                        or row["Relaxed conflicts"] != (row["Mirror conflicts"] if mode == "relaxed" else 0)):
                    raise ValueError(("invalid relaxation", key))
            if (success not in (0, 1) or not 0 <= row["Mirror conflicts"] <= 350000
                    or row["Mirror pairs"] < 0 or (success and (row["status"] != 10
                    or not row["Mirror pairs"] or row["Conflicts"]))):
                raise ValueError(("invalid mirror trial", key))
    if expected:
        raise ValueError(("incomplete panel", len(expected)))


def read(paths, test, host=None):
    hosts = [host] if host else [1, 2]
    if len(paths) != len(hosts):
        raise ValueError("use two archives in host order or one with --host")
    rows, answers = [], {}
    for machine, path in zip(hosts, paths):
        with gzip.open(path, "rt") as f:
            batch = list(map(json.loads, f))
        validate(batch, machine, test)
        for row in batch:
            key, code = (row["group"], row["index"]), row["status"]
            if code and answers.setdefault(key, code) != code:
                raise ValueError(("answer mismatch", key))
        rows.extend(batch)
    return rows


def activation_cases(sample="broad"):
    return [case for host in (1, 2) for case in panel(host, sample)[0]]


def collect_activation(path, root, solver, checker, sample="broad"):
    # A wall timeout kills the stats printer. Ask BSAT for a short internal
    # CPU limit instead. A zero conflict cap keeps the normal startup path.
    def run(case):
        group, index, seed = case
        for seconds in (0.25, 4):
            flags = {"auto": ["--auto-choices", "-t", str(seconds)]}
            row, = measure(index, None, seed, root, solver, checker, group=group,
                           flags=flags, annotate=annotate, cap=0)
            if row["status"] or row["Choices selected"] or row["Startup work"] or row["Conflicts"]:
                break
        return dict(row, group=group, budget=seconds)

    with gzip.open(path, "xt") as f, ThreadPoolExecutor(6) as pool:
        for row in pool.map(run, activation_cases(sample)):
            f.write(json.dumps(row)+"\n")


def read_activation(path, sample="broad"):
    with gzip.open(path, "rt") as f:
        rows = list(map(json.loads, f))
    expected = set(activation_cases(sample))
    for r in rows:
        case = r["group"], r["index"], r["seed"]
        if (case not in expected or r["budget"] not in (0.25, 4) or r["mode"] != "auto"
                or r["position"] or r["core"] or r["solver"] != rows[0]["solver"]):
            raise ValueError(("unexpected activation job", case))
        expected.remove(case)
        validate_result(r, False, 0, False, (*METRICS, *SPLIT, *EXTRA), True, cap=None)
        if (r["Choices selected"] not in (0, 1) or r["Signed exclusions"] > r["Signed swaps"]
                or (r["Signed swaps"] and not r["Choices selected"])):
            raise ValueError(("invalid activation", case))
    if expected:
        raise ValueError(("missing activation jobs", len(expected)))
    return rows


def audit_choices(rows):
    # Compare deterministic output and work on completed pairs. Timeouts
    # have no end-of-run counters and cannot establish selection.
    matched = {}
    cases = {(row["group"], row["index"], row["mode"]): row for row in rows}
    for r in rows:
        if r["mode"] != "auto" or not r["status"]:
            continue
        ref = "choices" if r["Choices selected"] else "default"
        other = cases.get((r["group"], r["index"], ref))
        checks = matched.setdefault(ref, [0, 0, 0])
        checks[0] += 1
        if not other or not other["status"]:
            continue
        checks[1] += 1
        keys = ("model", "proof", *METRICS, *SPLIT, *EXTRA)
        if all(r[k] == other[k] for k in keys):
            checks[2] += 1
    return matched


def original_cases(test):
    if test == "transfer":
        return {("transfer", i) for i, r in enumerate(inputs_for("transfer"))
                if r["family"] in FAMILIES}
    return {(g, i) for h in (1, 2) for g, i, _ in panel(h, "matrix")[0]}


def report(rows, test):
    _, modes, limit = panel(1, test)
    times = {m: {} for m in modes}
    if test not in ("revised", "early"):
        times["kissat"] = {}
    for row in rows:
        key = row["group"], row["index"], row["host"], row["seed"]
        times[row["mode"]][key] = row["seconds"] if row["status"] else 2*limit
    if test in ("walk", "walk-transfer"):
        group = "combined" if test == "walk" else "walk-controls"
        pack = inputs_for(group)
        print("subset trials", *times)
        subsets = {pack[k[1]]["family"] for k in times["default"]}
        for family in sorted(subsets):
            keys = [k for k in times["default"] if pack[k[1]]["family"] == family]
            print(family, len(keys), *(sum(t[k] <= limit for k in keys) for t in times.values()))
        if test == "walk":
            keys = [k for k in times["default"] if k[1] in (150, 151, 152)]
            print("three misses", len(keys), *(sum(t[k] <= limit for k in keys) for t in times.values()))
        for m in ("adaptive", "relations"):
            print(m, "cuts on completed runs", sum(r.get("Choice stalled", 0) for r in rows if r["mode"] == m))
    if test in ("families", "family-check", "family-final", "family-repeat", "orders", "color-clock"):
        pack = inputs_for("combined")
        base = times["default"]
        outside = {k for k in base if pack[k[1]]["family"] not in ("php", "fphp", "rphp")}
        print("outside php/fphp/rphp", len(outside),
              {m: sum(t[k] <= limit for k in outside) for m, t in times.items()})
        for mode in modes:
            if mode == "default":
                continue
            both = [k for k in base if max(base[k], times[mode][k]) <= limit]
            print("joint solves and seconds", "default", mode, len(both),
                  *(round(sum(t[k] for k in both), 3) for t in (base, times[mode])))
            if mode == "relations" and test in ("families", "family-check", "family-final"):
                rest = [k for k in both if k in outside and pack[k[1]]["family"] != "gt-"]
                print("joint except pigeonholes and orders", len(rest),
                      *(round(sum(t[k] for k in rest), 3) for t in (base, times[mode])))
        if test == "families":
            auto, relations = times["combined"], times["relations"]
            print("relations gains/losses vs auto-symmetry",
                  sum(relations[k] <= limit < auto[k] for k in base),
                  sum(auto[k] <= limit < relations[k] for k in base))
        changed = {}
        for key, seconds in times["relations"].items():
            delta = int(seconds <= limit) - int(base[key] <= limit)
            if delta:
                name = pack[key[1]]["family"]
                changed[name] = changed.get(name, 0) + delta
        print("net change in solves by family", dict(sorted(changed.items())))
        print("runs using order reduction with zero conflicts",
              sum(bool(r.get("Order reductions")) and not r["Conflicts"] for r in rows))
    if test in ("misses", "recovery", "neighbors", "remaining", "fallback", "outside"):
        pack = inputs_for("combined")
        print("family runs-per-mode", *times)
        for i in MISSES:
            family = pack[i]["family"]
            keys = [k for k in times["default"] if pack[k[1]]["family"] == family]
            if keys:
                print(family, len(keys), *(sum(t[k] <= limit for k in keys) for t in times.values()))
        if test == "outside":
            control = {pack[i]["family"] for i in MISSES}
            keys = [k for k in times["default"] if pack[k[1]]["family"] not in control]
            print("other-families", len(keys), *(sum(t[k] <= limit for k in keys) for t in times.values()))
        elif test != "neighbors":
            original = [k for k in times["default"] if k[3] == 2021]
            print("original-seed", len(original), *(sum(t[k] <= limit for k in original)
                                                    for t in times.values()))
            if test == "remaining":
                new = [k for k in times["default"] if k[3] >= 2029]
                print("additional-seeds", len(new), *(sum(t[k] <= limit for k in new)
                                                       for t in times.values()))
        print("distinct formulas", *(len({k[1] for k, v in t.items() if v <= limit})
                                     for t in times.values()))
        for mode in ("rows", "fallback"):
            if mode in modes:
                batch = [r for r in rows if r["mode"] == mode]
                print(mode, "models from supports and direct walks",
                      sum(r.get("Support model", 0) for r in batch), sum(r.get("walk_model", 0) for r in batch))
    if test in ("combined", "early"):
        print("verified matching proofs", sum(bool(r.get("Color core width")) for r in rows))
    if test == "early":
        print("large matching proofs", sum(r.get("Color core width", 0) > 30 for r in rows))
    if test == "combined":
        print("combined gains/losses vs automatic signed choices",
              sum(t <= limit < times["auto"][k] for k, t in times["combined"].items()),
              sum(t <= limit < times["combined"][k] for k, t in times["auto"].items()))
    if test in ("broad", "revised", "transfer"):
        print("reference auto-solves joint-solves identical-output-and-work")
        for ref, counts in sorted(audit_choices(rows).items()):
            if ref in modes:
                print(ref, *counts)
            else:
                print(ref, counts[0], "not compared")
        original = original_cases(test)
        for label, selected in (("previous families", True), ("other families", False)):
            counts = {m: sum(v <= limit for k, v in t.items() if (k[:2] in original) == selected)
                      for m, t in times.items()}
            print(label, counts)
    if test in ("colors", "ordered", "shuffle"):
        for group in ("transfer", "coloring"):
            print(group, {m: sum(t <= limit for key, t in data.items() if key[0] == group)
                          for m, data in times.items()})
    if test == "reflect":
        hits = [r for r in rows if r.get("Mirror model")]
        for r in sorted(hits, key=lambda r: (r["group"], r["index"], r["host"], r["seed"], r["mode"])):
            print(r["group"], r["index"], r["host"], r["seed"], r["mode"],
                  "trial conflicts", r["Mirror conflicts"], "mismatched pairs",
                  r.get("Mirror mismatches", 0), "of", r.get("Mirror limit", 0))
    print("gains and losses against", "mirror" if test == "reflect" else "default")
    print("mode solved runs mean-PAR2 gains losses")
    for mode, panel_times in times.items():
        base = times["mirror" if test == "reflect" else "default"]
        gains = [k for k, t in panel_times.items() if t <= limit < base[k]]
        losses = [k for k, t in panel_times.items() if base[k] <= limit < t]
        print(mode, sum(t <= limit for t in panel_times.values()), len(panel_times),
              round(sum(panel_times.values())/len(panel_times), 3), len(gains), len(losses))
        for k in sorted(gains):
            print("  +", *k, round(panel_times[k], 3))
        for k in sorted(losses):
            print("  -", *k, round(base[k], 3))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("test", choices=("fixed-profile", "walk-long", "walk", "walk-transfer", "family-final", "color-clock", "family-check", "orders", "family-repeat", "families", "fallback",
                                    "outside", "remaining", "recovery", "neighbors", "misses", "x9",
                                    "early", "combined", "colors", "ordered", "shuffle", "replicate", "transfer",
                                    "selection", "revised", "recheck", "activation", "reflect", "broad",
                                    "matrix", "repeat", "mirror", "confirm"))
    p.add_argument("archives", type=Path, nargs="+")
    p.add_argument("--matching-checker", type=Path, help="addition-only checker for large matching proofs")
    p.add_argument("--host", type=int, choices=(1, 2))
    p.add_argument("--collect", type=Path, nargs="+", metavar="PATH",
                   help="pack root, solver, checker and (except for activation, selection, revised and early) Kissat")
    args = p.parse_args()
    diagnostic = args.test in ("activation", "selection")
    if args.collect and len(args.collect) != (3 if diagnostic or args.test in ("revised", "early") else 4):
        p.error("provide ROOT SOLVER CHECKER and, except for activation, selection, revised and early, KISSAT")
    if diagnostic:
        if args.host or len(args.archives) != 1:
            p.error("a selection diagnostic takes one local archive, without --host")
        path = args.archives[0]
        sample = "transfer" if args.test == "selection" else "broad"
        if args.collect:
            collect_activation(path, *args.collect, sample)
        rows = read_activation(path, sample)
        original = original_cases(sample)
        print("sample inputs selected with-swaps")
        for label, selected in (("previous", True), ("others", False)):
            group = [r for r in rows if ((r["group"], r["index"]) in original) == selected]
            print(label, len(group), sum(r["Choices selected"] for r in group),
                  sum(bool(r["Signed swaps"]) for r in group))
        return
    if args.collect:
        if not args.host or len(args.archives) != 1:
            p.error("collection needs one output path and --host")
        collect(args.archives[0], *args.collect[:3],
                None if args.test in ("revised", "early") else args.collect[3],
                args.host, args.test, args.matching_checker)
    report(read(args.archives, args.test, args.host), args.test)


if __name__ == "__main__":
    main()
