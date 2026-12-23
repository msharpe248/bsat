"""Paired development checks on the retired sample, including memory failures."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess

from fetch import HERE, CACHE, digest, references
from gate_study import SCORES, selection, trial
from holdout import inputs, require
from holdout_run import SOLVER, check, parallel, save, trial as decision
from run import BACKEND, MEMORY, source_digest


def groups():
    reports = [json.loads(p.read_text()) for p in SCORES]
    files = check(reports[0])
    check(reports[1])
    chosen = dict(selection())
    for case in files:
        key = case["sha256"]
        if case["family"] in ("Wienand", "log-slicing"):
            chosen[key] = case["family"]
        if any(rep["rows"][key][mode][0] in ("resource", "error")
               for rep in reports for mode in ("default", "simplify")):
            # Some previous gains are cases where the default ran out of memory.
            chosen.setdefault(key, "memory")
    return chosen


def run(output):
    require(not output.exists(), "choose a new output path")
    selected = groups()
    files = {c["sha256"]: (c, p) for c, p in inputs()}
    ref = references()["bitwuzla"]
    subprocess.run(["cc", "-std=c11", "-O2", HERE / "measure.c", "-o", CACHE / "measure"], check=True)
    header = dict(scores=[digest(p) for p in SCORES], sources=source_digest(), runner=digest(Path(__file__)),
                  backend=digest(BACKEND / "bin/libbsat_logic.so"), address_space=MEMORY,
                  binary=digest(SOLVER), bitwuzla=digest(ref), limit_s=1, diagnostic_s=5)
    modes = {"default": [SOLVER], "simplify": [SOLVER, "--simplify"], "bitwuzla": [ref]}

    def run_case(i, key):
        case, path = files[key]
        row = {"group": selected[key]}
        order = list(modes)
        for name in order[i % 3:] + order[:i % 3]:
            status, reply, code, wall, cpu, rss, diag = decision(modes[name], path, case["expected"])
            require(reply in ("", case["expected"]) and status in ("match", "resource", "timeout", "error"),
                    (case["path"], name, status, reply, diag))
            row[name] = dict(outcome=status, reply=reply, exit=code, wall_s=wall, cpu_s=cpu,
                             rss_kib=rss, diagnostic=diag)
        if row["group"] in ("memory", "loss", "gain"):
            row["profile"] = {n: trial(modes[n], path, case["expected"], 5)
                              for n in ("default", "simplify")}
        return key, row

    rows = dict(parallel(list(selected), run_case))
    save(output, header, rows=rows)
    for group in sorted(set(selected.values())):
        cases = [r for r in rows.values() if r["group"] == group]
        print(group, len(cases), *(Counter(r[n]["outcome"] for r in cases) for n in modes))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output)
