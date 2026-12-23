"""Compare carry, borrow, conditional order and cache changes on retired data."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import subprocess
import tempfile

from ablate import build
from fetch import CACHE, HERE, digest, references
from gate_study import selection, trial
from holdout import inputs, require
from holdout_run import CORES, SOLVER, parallel, save
from holdout_verify import CHECKER, TIME, model, proof, setup
from run import BACKEND, LOGIC, MEMORY, execute, source_digest

FAMILIES = ("ASP", "RWS", "Rubik")
# Restore one behavior at a time, keeping all other changes in place.
EDITS = {
    "old-carry": ("carry = f->direct_carry ? majority(f, a[i], right, carry) : choose(",
                  "carry = choose("),
    "old-borrow": ("if (f->direct_carry)\n                out[0] = majority(",
                   "if (false)\n                out[0] = majority("),
    "old-order": ("f->fits_cache ? choose(f, -a[0], c[i], b[i]) : choose(", "choose("),
    "old-probes": ("if (f->aliases || f->fits_cache", "if (f->aliases"),
}


def variants(source):
    for name, (site, replacement) in EDITS.items():
        require(source.count(site) == 1, f"review site for {name}")
        yield name, source.replace(site, replacement)


def compare(previous, scores, output, folder):
    require(not output.exists(), "choose a new output path")
    previous = previous.resolve()
    control = json.loads(scores.read_text())
    require(digest(previous) == control["binary"], "previous executable does not match scores")
    require(digest(BACKEND / "bin/libbsat_logic.so") == control["backend"], "backend changed")
    files = {c["sha256"]: (c, p) for c, p in inputs() if c["family"] in FAMILIES}
    losses = [k for k, kind in selection() if kind == "loss"]
    require(len(losses) == 3 and set(losses) <= files.keys(), "loss selection")
    subprocess.run(["cc", "-std=c11", "-O2", HERE / "measure.c", "-o", CACHE / "measure"], check=True)
    refs = references()
    setup()
    programs = {"before": previous, "after": SOLVER}
    for name, src in variants((LOGIC / "src/lower.c").read_text()):
        programs[name] = build(folder, name, src)
    header = dict(before=digest(scores), sources=source_digest(), runner=digest(Path(__file__)),
                  backend=control["backend"], binaries={n: digest(p) for n, p in programs.items()},
                  tools={k: digest(p) for k, p in refs.items()}, checker=digest(CHECKER),
                  address_space=MEMORY, limit_s=1, diagnostic_s=TIME, cores=CORES)

    def measure(i, key):
        case, path = files[key]
        row = {"before": [], "after": []}
        for repeat in range(3):
            for name in list(row)[::(-1 if (i + repeat) % 2 else 1)]:
                row[name].append(trial([programs[name], "--simplify"], path, case["expected"], 1))
            if not repeat and key not in losses and row["before"][0]["outcome"] == row["after"][0]["outcome"]:
                break
        return key, row

    rows = dict(parallel(list(files), measure))
    profiles = {key: {name: {} for name in programs} for key in losses}

    def profile(i, job):
        key, name = job
        case, path = files[key]
        argv = [programs[name], "--simplify"]
        m, out, err, late = execute([*argv, "--cnf-stats", path], timeout=TIME)
        stats = re.fullmatch(rb"variables (\d+) clauses (\d+)", out)
        require(stats and not (m["exit"] or err or late), (key, name))
        runs = [trial(argv, path, case["expected"], TIME) for _ in range(3)]
        profiles[key][name] = dict(variables=int(stats[1]), clauses=int(stats[2]), runs=runs)
        print(case["family"], name, runs[0].get("conflicts"), [round(r["wall_s"], 3) for r in runs])

    parallel([(k, n) for k in losses for n in programs], profile)

    def verify(i, key):
        case, path = files[key]
        with tempfile.TemporaryDirectory() as tmp:
            cmd = [SOLVER, "--simplify"]
            if case["expected"] == "sat":
                return key, model(cmd, path, Path(tmp), refs)
            return key, proof(cmd, path, Path(tmp))

    solved = [k for k, row in rows.items() if any(r["outcome"] == "match" for r in row["after"])]
    checked = dict(parallel(solved, verify))
    save(output, header, rows=rows, profiles=profiles, checked=checked)
    print("Evidence", Counter(r[0] for r in checked.values()))
    require(all(r[0] in (*refs, "drat-trim") for r in checked.values()), "unchecked answer")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("scores", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        compare(args.previous, args.scores, args.output, Path(tmp))
