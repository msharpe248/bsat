"""Recheck one sequential wrapper against the inputs in three paired panels."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path
import re
from statistics import mean

import entry_panel
import separate_panel
from entry_panel import inputs, validate_result
from separate_panel import LIMIT, WORKERS, batches, digest
from suite_runner import run_one

PANELS = {"development": "adaptive-60", "mixed": "separate-adaptive",
          "holdout": "separate-holdout"}


def jobs(host):
    for index, case in inputs().items():
        yield "development", index, (index // 6) % 6, case
    for panel in ("mixed", "holdout"):
        for batch in batches(host, panel):
            for index, core, _, solver, case in batch:
                if solver == "entry":
                    yield panel, index, core, case


def collect(host, root, folders):
    paths = {"entry": root / "candidate/competition/c/bin/competition/bsat",
             "wrapper": root / "candidate/run.sh", "archive": root / "wide.tar.gz",
             "checker": root / "checker"}
    hashes = {k: digest(p) for k, p in paths.items()}
    groups = [[] for _ in range(WORKERS)]
    for job in jobs(host):
        groups[job[2]].append(job)

    def batch(group):
        rows = []
        for panel, index, core, case in group:
            path = folders[panel] / (case["gbd"] + ".cnf.xz")
            if digest(path) != case["sha256"]:
                raise ValueError(path)
            instance = dict(abs_path=str(path), rel_path=case["name"], family=case["family"])
            command = ["taskset", "-c", str(core), str(paths["wrapper"]), "{input}", "{proof_dir}"]
            row = run_one("entry", command, instance, LIMIT, checker=str(paths["checker"]),
                          check_timeout=600, save_failures=root / "failures")
            if row["status"] not in ("SAT", "UNSAT", "UNKNOWN"):
                raise ValueError(row)
            rows.append(dict(panel=panel, index=index, core=core, **row))
        return rows

    with ThreadPoolExecutor(WORKERS) as pool:
        rows = [r for group in pool.map(batch, groups) for r in group]
    if any(digest(p) != hashes[k] for k, p in paths.items()):
        raise ValueError("build changed")
    return dict(host=host, hashes=hashes, limit=LIMIT, rows=rows)


def validate(data):
    if data["host"] not in ("ai01", "ai02") or data["limit"] != LIMIT:
        raise ValueError("wrong run")
    hashes = data["hashes"]
    if (set(hashes) != {"archive", "wrapper", "entry", "checker"}
            or not all(re.fullmatch("[0-9a-f]{64}", h) for h in hashes.values())):
        raise ValueError("missing build hashes")
    expected = {(p, i, core): c for p, i, core, c in jobs(data["host"])}
    for row in data["rows"]:
        key = row["panel"], row["index"], row["core"]
        if key not in expected or row["solver"] != "entry":
            raise ValueError("unexpected job")
        validate_result(row, expected.pop(key), LIMIT, {})
    if expected:
        raise ValueError("incomplete panel")


def compare(data, directory):
    """Compare coverage against paired runs, keeping their timings separate."""
    validate(data)
    results = {}
    host = data["host"]
    for panel, prefix in PANELS.items():
        with gzip.open(directory / f"{prefix}-{host}.json.gz", "rt") as fp:
            paired = json.load(fp)
        if (paired["host"] != host or paired["limit"] != LIMIT
                or paired.get("panel", "development") != panel
                or paired.get("profiles", False)
                or paired["hashes"]["checker"] != data["hashes"]["checker"]):
            raise ValueError("incompatible reference")
        validate_panel = entry_panel.validate if panel == "development" else separate_panel.validate
        verdicts = validate_panel(paired)
        previous = {r["index"]: r for r in paired["rows"] if r["solver"] == "entry"}
        changes = []
        for row in data["rows"]:
            if row["panel"] != panel:
                continue
            i = row["index"]
            if row["verified"] and i in verdicts and row["status"] != verdicts[i]:
                raise ValueError("contradictory verdict")
            if row["status"] != previous[i]["status"]:
                changes.append((row["path"], previous[i]["status"], row["status"]))
        results[panel] = changes
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--collect", choices=("ai01", "ai02"))
    parser.add_argument("--compare", type=Path, help="Directory of paired result archives")
    for name in PANELS:
        parser.add_argument("--" + name, type=Path, default=Path.cwd())
    args = parser.parse_args()
    if args.collect:
        data = collect(args.collect, Path.cwd(), vars(args))
        validate(data)
        with gzip.open(args.file, "xt") as out:
            json.dump(data, out)
    else:
        with gzip.open(args.file, "rt") as inp:
            data = json.load(inp)
        validate(data)
    for name in PANELS:
        rows = [r for r in data["rows"] if r["panel"] == name]
        print(data["host"], name, "verified", sum(r["verified"] for r in rows),
              "proofs", sum(r["proof_checked"] for r in rows),
              "mean PAR-2", round(mean(r["par2"] for r in rows), 3))
    if args.compare:
        print("Coverage changes", compare(data, args.compare))
