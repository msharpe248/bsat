"""Linux checks of two scheduling policies and the frozen entry packages."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path
import re
from statistics import mean

import entry_recheck
from entry_panel import validate_result
from separate_panel import digest
from suite_runner import run_one

BASE = Path(__file__).resolve().parents[1]
RESULTS = BASE / "benchmark_results/cdcl"
PILOT = (("separate", 20), ("wide", 22), ("baseline", 73),
         ("holdout", 2), ("holdout", 6), ("separate", 5),
         ("separate", 6), ("separate", 1))
OLDER = (("holdout", 2), ("holdout", 3), ("holdout", 6), ("holdout", 7),
         ("separate", 1), ("separate", 2), ("separate", 5), ("separate", 6))
TRIALS = {"pilot": (60, ("base", "trial")),
          "older": (60, ("trial", "diversify")),
          "fresh": (120, ("base", "entry", "kissat")),
          "queue": (120, ("base", "entry", "kissat")),
          "mixed-queue": (120, ("entry", "kissat"))}


def source(key):
    local = ("holdout", "separate", "fresh", "queue", "mixed-queue")
    path = (RESULTS / f"{key}-inputs.json" if key in local
            else BASE / f"ai/results/study-{key}.json")
    return json.loads(path.read_text())


def inputs(panel):
    if panel == "pilot":
        return [source(key)[i] for key, i in PILOT]
    if panel == "older":
        return [source(key)[i] for key, i in OLDER]
    if panel == "queue":
        development = source("fresh")
        return source(panel) + [development[i] for i in (1, 7)]
    return source(panel)


def jobs(host, panel):
    modes = TRIALS[panel][1]
    for i, case in enumerate(inputs(panel)):
        offset = (i + int(host[-1])) % len(modes)
        order = modes[offset:] + modes[:offset]
        yield [(i, j, name, case) for j, name in enumerate(order)]


def collect(root, host, panel):
    limit, modes = TRIALS[panel]
    paths = {"checker": root / "checker"}
    commands = {}
    for mode in ("base", "entry", "kissat"):
        if mode not in modes and not (mode == "base" and "trial" in modes):
            continue
        if mode == "kissat":
            paths[mode] = root / "kissat"
            commands[mode] = [str(paths[mode]), "{input}", "{proof}"]
        else:
            paths[mode] = root / mode / "competition/c/bin/competition/bsat"
            paths[mode + "_wrapper"] = root / mode / "run.sh"
            paths[mode + "_archive"] = root / (mode + ".tar.gz")
            commands[mode] = [str(paths[mode + "_wrapper"]), "{input}", "{proof_dir}"]
    hashes = {k: digest(p) for k, p in paths.items()}

    def batch(group):
        rows = []
        for i, pos, name, case in group:
            path = root / (case["gbd"] + ".cnf.xz")
            if digest(path) != case["sha256"]:
                raise ValueError(path)
            if name in ("trial", "diversify"):
                flags = (["--no-alternating", "--vsids"] if case["family"] == "pcmax"
                         else ["--no-reuse-trail", "--no-chrono"])
                profile = "diversify" if name == "diversify" else "competition-adaptive"
                reader = ["--fast-input"] if panel == "older" else []
                cmd = [str(paths["base"]), "--profile", profile, *reader, *flags,
                       "--quiet", "--binary-proof", "--proof", "{proof}", "--", "{input}"]
            else:
                cmd = commands[name]
            instance = dict(abs_path=str(path), rel_path=case["name"], family=case["family"])
            row = run_one(name, ["taskset", "-c", str(i), *cmd], instance, limit,
                          checker=str(paths["checker"]), check_timeout=600,
                          save_failures=root / "failures")
            if row["status"] not in ("SAT", "UNSAT", "UNKNOWN"):
                raise ValueError(row)
            rows.append(dict(index=i, position=pos, core=i, sha256=case["sha256"], **row))
        return rows

    with ThreadPoolExecutor(len(inputs(panel))) as pool:
        rows = [r for group in pool.map(batch, jobs(host, panel)) for r in group]
    if any(digest(p) != hashes[k] for k, p in paths.items()):
        raise ValueError("build changed")
    return dict(host=host, panel=panel, limit=limit, hashes=hashes, rows=rows)


def validate(data):
    host, panel = data["host"], data["panel"]
    if host not in ("ai01", "ai02") or panel not in TRIALS or data["limit"] != TRIALS[panel][0]:
        raise ValueError("wrong panel")
    files = {"checker"}
    modes = TRIALS[panel][1]
    if "base" in modes or "trial" in modes:
        files.update(("base", "base_wrapper", "base_archive"))
    if "entry" in modes:
        files.update(("entry", "entry_wrapper", "entry_archive", "kissat"))
    if (set(data["hashes"]) != files or
            not all(re.fullmatch("[0-9a-f]{64}", h) for h in data["hashes"].values())):
        raise ValueError("invalid build hashes")
    expected = [job for batch in jobs(host, panel) for job in batch]
    if not expected or len(data["rows"]) != len(expected):
        raise ValueError("incomplete panel")
    verdicts = {}
    for r, (i, pos, mode, case) in zip(data["rows"], expected):
        if (r["index"], r["core"], r["position"], r["solver"], r["sha256"]) != (
                i, i, pos, mode, case["sha256"]):
            raise ValueError("unexpected job")
        validate_result(r, case, data["limit"], verdicts)
    return verdicts


def regression(directory, host, queue=False):
    """Compare two wrapper reruns and the earlier reference on the same inputs."""
    def read(prefix):
        with gzip.open(directory / f"{prefix}-{host}.json.gz", "rt") as fp:
            data = json.load(fp)
        if data["host"] != host:
            raise ValueError("wrong host")
        return data

    comparison = read("queue-evaluation" if queue else "scheduling-fresh")
    validate(comparison)
    if comparison["panel"] != ("queue" if queue else "fresh"):
        raise ValueError("wrong comparison")
    hashes = comparison["hashes"]
    records = {}
    prefixes = (("scheduling-recheck", "queue-recheck") if queue else
                ("adaptive-recheck", "scheduling-recheck"))
    for mode, prefix in zip(("base", "entry"), prefixes):
        run = read(prefix)
        if run["hashes"] != dict(entry=hashes[mode], archive=hashes[mode + "_archive"],
                                 wrapper=hashes[mode + "_wrapper"], checker=hashes["checker"]):
            raise ValueError("wrong build")
        entry_recheck.compare(run, directory)
        records[mode] = {(r["panel"], r["index"]): r for r in run["rows"]}
    reference = records["kissat"] = {}
    for panel, prefix in entry_recheck.PANELS.items():
        paired = read(prefix)
        if paired["hashes"]["kissat"] != hashes["kissat"]:
            raise ValueError("wrong reference")
        for row in paired["rows"]:
            if row["solver"] == "kissat":
                reference[panel, row["index"]] = row
    for key in records["base"]:
        solved = {rows[key]["status"] for rows in records.values() if rows[key]["verified"]}
        if len(solved) > 1:
            raise ValueError("contradictory verdict")
    return records


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--collect", choices=("ai01", "ai02"))
    parser.add_argument("--panel", choices=TRIALS, default="pilot")
    parser.add_argument("--regression", choices=("ai01", "ai02"),
                        help="Read the 74-case results from the supplied directory")
    args = parser.parse_args()
    if args.regression:
        records = regression(args.file, args.regression, queue=args.panel == "queue")
        for mode, rows in records.items():
            print(mode, sum(r["verified"] for r in rows.values()), "solves",
                  round(mean(r["par2"] for r in rows.values()), 3), "mean PAR-2")
        for key, row in records["entry"].items():
            previous = records["base"][key]
            if row["status"] != previous["status"]:
                print(*key, row["path"], previous["status"], "->", row["status"])
        raise SystemExit
    if args.collect:
        data = collect(Path.cwd(), args.collect, args.panel)
        validate(data)
        with gzip.open(args.file, "xt") as fp:
            json.dump(data, fp)
    else:
        with gzip.open(args.file, "rt") as fp:
            data = json.load(fp)
        validate(data)
    groups = [(data["panel"], data["rows"])]
    if data["panel"] == "queue":
        split = len(source("queue"))
        groups = [("new", [r for r in data["rows"] if r["index"] < split]),
                  ("development", [r for r in data["rows"] if r["index"] >= split])]
    for label, group in groups:
        for mode in TRIALS[data["panel"]][1]:
            rows = [row for row in group if row["solver"] == mode]
            print(data["host"], label, mode, sum(r["verified"] for r in rows), "solves",
                  round(mean(r["par2"] for r in rows), 3), "mean PAR-2")
