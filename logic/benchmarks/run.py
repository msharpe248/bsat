"""One pinned, sequential Linux development run. No network or package installs."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import tempfile

from fetch import CACHE, HERE, MANIFEST, REFERENCES, cases, digest, references

LOGIC = HERE.parent
BACKEND = LOGIC.parent / "competition" / "c"
LIMIT = 1.0
MEMORY = 1024**3


def execute(argv, timeout=LIMIT, measure=CACHE / "measure", *, memory=MEMORY):
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        command = [measure, str(timeout), str(memory), str(out.fileno()), *argv]
        metrics = subprocess.check_output(command, stdin=subprocess.DEVNULL, stderr=err,
                                          pass_fds=(out.fileno(),), timeout=timeout + 5)
        wall, cpu, rss, code = metrics.split()
        row = dict(wall_s=float(wall), cpu_s=float(cpu), rss_kib=int(rss), exit=int(code))
        out.seek(0)
        err.seek(0)
        return row, out.read().strip(), err.read().strip(), row["wall_s"] > timeout


def classify(code, out, err, late, expected):
    if late:
        return "timeout"
    if code == 0 and out in (b"sat", b"unsat", b"unknown"):
        if out == b"unknown":
            return "unknown"
        return "match" if out.decode() == expected else "disagreement"
    msg = (err + b" " + out).lower()
    if any(s in msg for s in (b"resource:", b"out of memory", b"bad_alloc", b"allocation",
                              b"memory exhausted", b"cannot allocate")):
        return "resource"
    if code < 0:
        return "crash"
    if b"unsupported" in msg or b"not supported" in msg:
        return "unsupported"
    if any(s in msg for s in (b"syntax:", b"parse error", b"arity:", b"sort:", b"symbol:")):
        return "input_error"
    return "error" if code else "invalid_output"


def solve(program, path, expected):
    row, out, err, late = execute([program, path])
    row["outcome"] = classify(row["exit"], out, err, late, expected)
    if out:
        row["stdout"] = out[:256].decode(errors="replace")
    if err:
        row["stderr"] = err[:256].decode(errors="replace")
    return row


def size(program, path):
    row, out, err, late = execute([program, "--cnf-stats", path])
    counts = re.fullmatch(rb"variables (\d+) clauses (\d+)", out)
    if row["exit"] or err or late or not counts:
        return {"failure": classify(row["exit"], out, err, late, "")}
    return dict(variables=int(counts[1]), clauses=int(counts[2]))


def summary(rows, name):
    runs = [r["runs"][name] for r in rows]
    counts = Counter(r["outcome"] for r in runs)
    costs = [r["wall_s"] if r["outcome"] == "match" else 2 * LIMIT for r in runs]
    return dict(counts=counts, mean_par2_s=None if counts["disagreement"] else
                round(sum(costs) / len(runs), 6), max_rss_kib=max(r["rss_kib"] for r in runs))


def source_digest(root=LOGIC.parent):
    h = hashlib.sha256()
    for pattern in ("logic/Makefile", "logic/src/**/*.[ch]", "logic/include/*.h",
                    "competition/c/Makefile", "competition/c/VERSION", "competition/c/src/*.[ch]",
                    "competition/c/include/*.h", "competition/c/ai/walk_table.h",
                    "competition/c/ai/models/*.h"):
        for path in sorted(root.glob(pattern)):
            h.update(f"{path.relative_to(root)} {digest(path)}\n".encode())
    return h.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    args = parser.parse_args()
    os.sched_setaffinity(0, {args.cpu})
    inputs = list(cases())
    subprocess.run(["cc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Wpedantic",
                    HERE / "measure.c", "-o", CACHE / "measure"], check=True)
    solvers = {"bsat": LOGIC / "build/release/bsat-smt", **references()}
    control = LOGIC / "examples/metadata.smt2"
    checks = {name: solve(exe, control, "sat") for name, exe in solvers.items()}
    if any(r["outcome"] != "match" for r in checks.values()):
        raise SystemExit(f"SAT control failed: {checks}")
    cpu = next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
               if line.startswith("model name"))
    report = dict(started=datetime.now(timezone.utc).isoformat(), cpu=cpu, core=args.cpu,
                  kernel=platform.release(), python=platform.python_version(),
                  compiler=subprocess.check_output(["cc", "--version"], text=True).splitlines()[0],
                  limit_s=LIMIT, address_space_bytes=MEMORY, manifest_sha256=digest(MANIFEST),
                  references_sha256=digest(REFERENCES), runner_sha256=digest(Path(__file__)),
                  measurement_sha256=digest(HERE / "measure.c"),
                  sources_sha256=source_digest(), backend_sha256=digest(BACKEND / "bin/libbsat_logic.so"),
                  executables={name: digest(exe) for name, exe in solvers.items()},
                  control_sha256=digest(control), sat_control=checks, rows=[])
    names = list(solvers)
    failures = False
    for case, path in inputs:
        expected = case["expected"]
        runs = {n: solve(solvers[n], path, expected) for n in names}
        counts = size(solvers["bsat"], path)
        report["rows"].append(dict(file=path.name, family=case["family"], expected=expected,
                                   cnf=counts, runs=runs))
        print(path.name, *(f"{n}={r['outcome']}" for n, r in runs.items()), flush=True)
        failures |= "failure" in counts or any(
            r["outcome"] not in ("match", "timeout", "unknown") for r in runs.values())
        names.append(names.pop(0))
    report["summary"] = {n: summary(report["rows"], n) for n in solvers}
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report["summary"], indent=2))
    return int(failures)


if __name__ == "__main__":
    raise SystemExit(main())
