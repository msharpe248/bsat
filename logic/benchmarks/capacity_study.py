"""Sample BSAT-owned storage on the six memory cases using a private Linux build."""
import argparse
from collections import Counter
import os
from pathlib import Path
import subprocess
import tempfile

from fetch import HERE, digest
from holdout import inputs, require
from holdout_run import SOLVER, parallel, save
from holdout_verify import proof_check, setup, timed
from memory_study import selection
from run import BACKEND, LOGIC, MEMORY, classify, source_digest
from test_mixed import main as check_mixed

PROBE = HERE / "capacity_probe.c"
FIELDS = ["submitted", "buffer", "complete", "arena", "watches", "input", "variables",
          "references", "elimination", "local_search", "other", "total"]
LIMIT = 8


def build(folder):
    src = (LOGIC / "src/solve.c").read_text()
    edits = [
        ('#include "bsat.h"', '\nvoid trace_capacity(const bsat *, const char *, size_t, size_t);'),
        ("    for (size_t i = start; i < count; ++i) {",
         '\n        if (i % 1000000 == 0) trace_capacity(solver, "import", i, f.capacity * sizeof(*f.clauses));'),
        ("        if (!bsat_add_clause(solver, row, n)) {",
         '\n            trace_capacity(solver, "failure", i, f.capacity * sizeof(*f.clauses));'),
        ("    errno = 0;\n    int status = incremental ?", ""),
        ("    bool oom = reported_oom();",
         '\n    trace_capacity(solver, "end", count, f.capacity * sizeof(*f.clauses));')]
    for site, more in edits:
        require(src.count(site) == 1, f"review measurement site {site}")
        if not more:
            more = '    trace_capacity(solver, "search", count, f.capacity * sizeof(*f.clauses));\n'
            src = src.replace(site, more + site)
        else:
            src = src.replace(site, site + more)
    path = folder / "bridge.c"
    path.write_text(src)
    release = LOGIC / "build/release"
    objects = sorted(p for p in (BACKEND / "build/lib-logic").glob("*.o") if p.name != "bsat.o")
    exe = folder / "probe"
    subprocess.run(["cc", "-std=c11", "-O2", "-DNDEBUG", "-D_POSIX_C_SOURCE=200809L",
                    "-I", LOGIC / "include", "-I", LOGIC / "src", "-I", BACKEND / "include",
                    "-I", BACKEND / "src", path, PROBE, *sorted((release / "smt").glob("*.o")),
                    release / "libbsat_logic.a", *objects, "-Wl,--wrap=malloc,--wrap=calloc,--wrap=realloc",
                    "-pthread", "-lm", "-o", exe], check=True)
    check_mixed(exe)
    return exe


def measure(exe, path, expected, export):
    with tempfile.TemporaryDirectory() as tmp:
        cnf, drat = Path(tmp) / "query.cnf", Path(tmp) / "proof.drat"
        command = [exe, "--simplify"]
        if export:
            command.extend(["--proof", cnf, drat])
        row, out, err, late = timed([*command, path], LIMIT)
        stages, failures, errors = [], [], []
        for line in err.replace(str(path).encode(), b"input").decode().splitlines():
            if line.startswith("capacity "):
                _, phase, *values = line.split()
                require(len(values) == len(FIELDS), "snapshot")
                stages.append([phase, *map(int, values)])
            elif line.startswith("failed "):
                _, kind, size = line.split()
                failures.append([kind, int(size)])
            else:
                errors.append(line)
        status = classify(row["exit"], out, err, late, expected)
        require(status in ("match", "timeout", "resource") and out in (b"", expected.encode()),
                (path, out, errors))
        if export and status == "match":
            ok, metrics = proof_check(cnf, drat, LIMIT)
            require(ok, "proof check")
            row["verified_s"] = metrics["wall_s"]
        return dict(**row, reply=out.decode(), diagnostic="\n".join(errors), outcome=status,
                    stages=stages, failures=failures)


def run(output, tmp):
    require(not output.exists(), "choose a new output path")
    setup()
    exe = build(tmp)
    files = {c["sha256"]: (c, p) for c, p in inputs()}
    os.environ["BSAT_MEASURE_CAPACITY"] = "1"
    header = dict(sources=source_digest(), runner=digest(Path(__file__)), probe=digest(PROBE),
                  binary=digest(SOLVER), backend=digest(BACKEND / "bin/libbsat_logic.so"),
                  instrumented=digest(exe), address_space=MEMORY, fields=FIELDS, limit_s=LIMIT)

    def sample(i, key):
        case, path = files[key]
        modes = ["decision", "proof"] if case["expected"] == "unsat" else ["decision"]
        return key, {n: measure(exe, path, case["expected"], n == "proof") for n in modes}

    rows = dict(parallel(selection(), sample))
    save(output, header, rows=rows)
    for name in ("decision", "proof"):
        print(name, Counter(r[name]["outcome"] for r in rows.values() if name in r))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    with tempfile.TemporaryDirectory() as tmp:
        run(parser.parse_args().output, Path(tmp))
