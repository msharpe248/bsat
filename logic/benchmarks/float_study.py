"""Profile selected bit-vector circuits and alternate paired one-second decisions."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import subprocess

from fetch import CACHE, HERE, digest
from holdout import MANIFEST, ROOT, require
from holdout_run import CORES, SOLVER, parallel, save, trial
from run import BACKEND, LIMIT, LOGIC, MEMORY, classify, execute, source_digest

PROFILE = re.compile(rb"search ([\d.]+) conflicts (\d+) decisions (\d+) propagations (\d+)")
SEARCH_MS = 2000
DEADLINE = 15
REPEATS = 6


def selection():
    folder = LOGIC / "benchmark_results"
    columns = json.loads((folder / "columns-1-candidate-ai01.json").read_text())
    changed = json.loads((folder / "columns-1-changed.json").read_text())["rows"]
    result = {}
    for case in json.loads(MANIFEST.read_text())["files"]:
        key = case["sha256"]
        if key in changed and changed[key][0] == changed[key][1]:
            group = "both" if case["family"] == "float" else "repeat"
        elif case["family"] == "float":
            group = "profile" if key in columns["profiles"] else "other"
        elif case["family"] == "Brummayer" and Path(case["path"]).stem.startswith(("isqrt", "icbrt")):
            group = "roots"
        else:
            continue
        result[key] = [group, case["expected"]]
    return result


def profile(command, path, expected):
    m, out, err, late = execute([*command, "--cnf-stats", path], DEADLINE)
    counts = re.fullmatch(rb"variables (\d+) clauses (\d+)", out)
    require(counts and not (late or err or m["exit"]), (path, err[:100]))
    construction = m["cpu_s"]
    m, out, err, late = execute([*command, "--profile", "--sat-ms", str(SEARCH_MS), path], DEADLINE)
    status = classify(m["exit"], out, err, late, expected)
    p = PROFILE.fullmatch(err)
    require(p and status in ("match", "unknown"), (path, status, err[:100]))
    return dict(**m, reply=out.decode(), outcome=status, variables=int(counts[1]),
                clauses=int(counts[2]), construction_cpu_s=construction, search_s=float(p[1]),
                conflicts=int(p[2]), decisions=int(p[3]), propagations=int(p[4]))


def run(manifest, split, columns, output):
    require(not output.exists(), "choose a fresh output")
    cases = json.loads(manifest.read_text())
    subprocess.run(["cc", "-O2", "-std=c11", HERE / "measure.c", "-o", CACHE / "measure"], check=True)
    programs = {"split": split.resolve(), "columns": columns.resolve(), "candidate": SOLVER}
    header = dict(sources=source_digest(), backend=digest(BACKEND / "bin/libbsat_logic.so"),
                  runner=digest(Path(__file__)), selection=digest(manifest),
                  binaries={k: digest(p) for k, p in programs.items()}, cores=CORES,
                  address_space=MEMORY, limit_s=LIMIT, repeats=REPEATS, search_ms=SEARCH_MS,
                  deadline_s=DEADLINE)

    def measure(i, key, repeat=False):
        path = ROOT / (key + ".smt2")
        require(digest(path) == key, key)
        group, expected = cases[key]
        pair = ["split", "columns"] if repeat else ["columns", "candidate"]
        row = []
        for j in range(REPEATS if repeat else 1):
            sample = {}
            for name in pair[::(-1 if (i+j) % 2 else 1)]:
                r = trial([programs[name], "--simplify"], path, expected)
                require(r[0] in ("match", "timeout") and r[1] in ("", expected), (key, name, r))
                sample[name] = r
            row.append(sample)
        return key, row

    def inspect(i, key):
        path = ROOT / (key + ".smt2")
        return key, {n: profile([programs[n], "--simplify"], path, cases[key][1])
                     for n in ["columns", "candidate"][::(-1 if i % 2 else 1)]}

    rows = dict(parallel([k for k, v in cases.items() if v[0] != "repeat"], measure))
    repeats = dict(parallel([k for k, v in cases.items() if v[0] in ("repeat", "both")],
                            lambda i, k: measure(i, k, True)))
    profiles = dict(parallel([k for k, v in cases.items() if v[0] == "profile"], inspect))
    save(output, header, rows=rows, repeats_by_case=repeats, profiles=profiles)
    print(Counter((cases[k][0], name, r[0]) for k, runs in rows.items()
                  for sample in runs for name, r in sample.items()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--run", nargs=3, type=Path, metavar=("SPLIT", "COLUMNS", "OUTPUT"))
    args = parser.parse_args()
    if args.run:
        run(args.manifest, *args.run)
    else:
        with args.manifest.open("x") as stream:
            stream.write(json.dumps(selection(), indent=2) + "\n")
