"""Generate independent proofs for remaining UNSAT cases from BSAT's DIMACS."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time

from fetch import CACHE, HERE, digest
from holdout import inputs, require
from holdout_run import LOGIC, PROTOCOL, save
from run import source_digest

EXPORT = CACHE / "holdout-dimacs"


def missing(retries):
    return sorted({(key, mode) for path in retries
                   for key, row in json.loads(path.read_text())["rows"].items()
                   for mode, result in row.items() if result[0] == "production_failed"})


def check_independent(retries, report):
    require(report["retries"] == [digest(p) for p in retries] and report["sources"] == PROTOCOL["sources"],
            "independent sources")
    jobs = missing(retries)
    require(jobs == [(k, n) for k, row in report["rows"].items() for n in row], "independent coverage")
    for key, mode in jobs:
        row = report["rows"][key][mode]
        require(all(re.fullmatch("[a-f0-9]{64}", row[k]) for k in ("cnf", "drat"))
                and all(0 < row[k] < float("inf") for k in ("produce_s", "check_s")), key)
    return len(jobs)


def build_export():
    build = LOGIC / "build/release"
    backend = LOGIC.parent / "competition/c"
    source = HERE / "holdout_dimacs.c"
    subprocess.run(["cc", "-std=c11", "-O2", "-I", LOGIC / "include", "-I", backend / "include",
                    source, *(build / "smt" / (s + ".o") for s in ("reader", "names", "compile", "theory", "model")),
                    build / "libbsat_logic.a", "-L", backend / "bin", "-lbsat_logic",
                    "-Wl,-rpath," + str(backend / "bin"), "-lm", "-pthread", "-o", EXPORT], check=True)
    return source


def certify(retries, output, kissat, checker):
    require(source_digest() == PROTOCOL["sources"], "changed translation")
    source = build_export()
    files = {case["sha256"]: path for case, path in inputs()}
    header = dict(retries=[digest(p) for p in retries], runner=digest(Path(__file__)),
                  source=digest(source), exporter=digest(EXPORT), sources=source_digest(),
                  kissat=digest(kissat), checker=digest(checker), timeout_s=120)
    rows = {}
    for key, mode in missing(retries):
        command = [EXPORT] + (["--simplify"] if mode == "simplify" else [])
        with tempfile.TemporaryDirectory() as tmp:
            cnf, drat = Path(tmp) / "query.cnf", Path(tmp) / "query.drat"
            start = time.monotonic()
            with cnf.open("wb") as stream:
                subprocess.run([*command, files[key]], stdout=stream, check=True, timeout=120)
            p = subprocess.run([kissat, "-q", cnf, drat], capture_output=True, timeout=120)
            require(p.returncode == 20 and p.stdout.strip() == b"s UNSATISFIABLE", (key, p.stderr[:150]))
            middle = time.monotonic()
            p = subprocess.run([checker, cnf, drat, "-i"], capture_output=True, timeout=120)
            require(p.returncode == 0 and b"s VERIFIED" in p.stdout.splitlines(), ("proof", key))
            end = time.monotonic()
            row = dict(cnf=digest(cnf), drat=digest(drat), produce_s=middle-start, check_s=end-middle)
            print(key[:8], mode, row, flush=True)
            rows.setdefault(key, {})[mode] = row
    save(output, header, rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("retries", type=Path, nargs="+")
    parser.add_argument("output", type=Path)
    parser.add_argument("--kissat", type=Path)
    parser.add_argument("--checker", type=Path)
    args = parser.parse_args()
    if args.kissat and args.checker:
        certify(args.retries, args.output, args.kissat.resolve(), args.checker.resolve())
    elif args.kissat or args.checker:
        parser.error("provide both executables to regenerate proofs")
    print("Independent proofs", check_independent(args.retries, json.loads(args.output.read_text())))
