"""Measure clause storage on Linux in temporary, instrumented solver builds."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import tempfile

from ablate import build
from fetch import digest
from holdout import inputs, require
from holdout_run import parallel, save
from holdout_verify import TIME, proof_check, setup, timed
from run import BACKEND, LOGIC, MEMORY, classify, source_digest

SCORES = [LOGIC / f"benchmark_results/slices-1-after-{h}.json" for h in ("ai01", "ai02")]
VARIANTS = ("control", "compact", "release", "both", "blocks")
# Read without allocating a stdio buffer, even at the address-space limit.
TRACE = r"""
#include <fcntl.h>
#include <unistd.h>
static void trace_memory(const char *stage, const bl_cnf *f, size_t sent) {
    if (!getenv("BSAT_TRACE_MEMORY")) return;
    int saved = errno;
    char buf[256];
    int fd = open("/proc/self/statm", O_RDONLY);
    ssize_t size = read(fd, buf, sizeof buf - 1);
    close(fd);
    if (size <= 0) abort();
    buf[size] = 0;
    unsigned long pages, resident, unit = sysconf(_SC_PAGESIZE) / 1024;
    if (sscanf(buf, "%lu %lu", &pages, &resident) != 2) abort();
    fprintf(stderr, "memory %s %lu %lu %zu %zu %zu\n", stage, pages * unit,
            resident * unit, f->capacity * sizeof(*f->clauses), f->count, sent);
    errno = saved;
}
"""
COMPACT = """
    if (!incremental && f.count < f.capacity) {
        void *p = realloc(f.clauses, f.count * sizeof(*f.clauses));
        if (p) {
            f.clauses = p;
            f.capacity = f.count;
        }
    }
"""
RELEASE = """
    if (!incremental) {
        free(f.clauses);
        f.clauses = NULL;
        f.capacity = 0;
    }
"""
# Simulate a block-based translator without changing the public library.
# The temporary copy raises the initial peak. Submission order is unchanged.
BLOCKS = """
    if (!incremental) {
        nblocks = (f.count + BLOCK - 1) / BLOCK;
        blocks = calloc(nblocks, sizeof(*blocks));
        if (!blocks) goto done;
        for (size_t i = 0; i < nblocks; ++i) {
            size_t n = f.count - i * BLOCK;
            if (n > BLOCK) n = BLOCK;
            blocks[i] = malloc(n * sizeof(*f.clauses));
            if (!blocks[i]) goto done;
            memcpy(blocks[i], f.clauses + i * BLOCK, n * sizeof(*f.clauses));
        }
        free(f.clauses);
        f.clauses = NULL;
        f.capacity = f.count;
    }
"""
DROP_BLOCK = """
        if (blocks && ((i + 1) % BLOCK == 0 || i + 1 == count)) {
            free(blocks[i / BLOCK]);
            blocks[i / BLOCK] = NULL;
            f.capacity = count - i - 1;
        }
"""


def instrument(source, variant):
    def insert(text, site, addition):
        require(text.count(site) == 1, f"review memory probe at {site}")
        return text.replace(site, addition + "\n" + site)
    source = insert(source, "/* Arithmetic replay", TRACE)
    if variant == "blocks":
        source = insert(source, "    bl_cnf f = {0};", """
    enum { BLOCK = 65536 };
    int (**blocks)[3] = NULL;
    size_t nblocks = 0;""")
        source = insert(source, "    if (!solver) solver = bsat_create", BLOCKS)
        row = "const int *row = f.clauses[i];"
        require(source.count(row) == 1, "review clause access")
        source = source.replace(row, "const int *row = blocks ? blocks[i / BLOCK][i % BLOCK] : f.clauses[i];")
        source = insert(source, "    }\n    if (incremental && f.variables", DROP_BLOCK)
        source = insert(source, "    if (incremental && solver && answer", """
    if (blocks) {
        for (size_t i = 0; i < nblocks; ++i) free(blocks[i]);
        free(blocks);
    }""")
    compact = COMPACT if variant in ("compact", "both") else ""
    release = RELEASE if variant in ("release", "both") else ""
    source = insert(source, "    count = f.count;", '    trace_memory("lower", &f, 0);' + compact)
    source = insert(source, "    for (size_t i = start; i < count; ++i)",
                    '    trace_memory("submit", &f, 0);')
    source = insert(source, '            bl_fail(ctx, reported_oom() ? "SAT clause',
                    '            trace_memory("failed", &f, i);')
    source = insert(source, "    int status = incremental ?", release +
                    '    trace_memory("search", &f, count);\n    errno = 0;')
    return insert(source, "    bsat_stats_v1 stats;", '    trace_memory("end", &f, count);')


def selection():
    failures = []
    for path in SCORES:
        data = json.loads(path.read_text())
        failures.append([k for k, row in data["rows"].items() if row["group"] == "memory"
                         and row["profile"]["simplify"]["outcome"] == "resource"])
    require(failures[0] == failures[1] and len(failures[0]) == 6, "memory sample")
    return failures[0]


def trial(program, path, expected, export):
    with tempfile.TemporaryDirectory() as folder:
        cnf, drat = Path(folder) / "result.cnf", Path(folder) / "proof.drat"
        args = ["--proof", cnf, drat] if export else []
        row, out, err, late = timed([program, "--simplify", *args, path])
        snapshots, diagnostic = {}, []
        for line in err.replace(str(path).encode(), b"input").decode().splitlines():
            if line.startswith("memory "):
                _, stage, *values = line.split()
                snapshots[stage] = list(map(int, values))
            else:
                diagnostic.append(line)
        status = classify(row["exit"], out, err, late, expected)
        require(status in ("resource", "timeout", "match") and out in (b"", expected.encode()),
                (path, status, out, err))
        if export and status == "match":
            ok, metrics = proof_check(cnf, drat)
            require(ok, "proof verification")
            row["verified_s"] = metrics["wall_s"]
        return dict(**row, outcome=status, reply=out.decode(), diagnostic="\n".join(diagnostic),
                    stages=snapshots)


def run(output, folder):
    require(not output.exists(), "choose a new output path")
    files = {case["sha256"]: (case, path) for case, path in inputs()}
    keys = selection()
    setup()
    source = (LOGIC / "src/solve.c").read_text()
    programs = {n: build(folder, n, instrument(source, n)) for n in VARIANTS}
    header = dict(scores=[digest(p) for p in SCORES], sources=source_digest(),
                  backend=digest(BACKEND / "bin/libbsat_logic.so"), runner=digest(Path(__file__)),
                  binaries={n: digest(p) for n, p in programs.items()}, limit_s=TIME,
                  address_space=MEMORY, fields=["virtual_kib", "resident_kib", "capacity_bytes",
                                               "clauses", "submitted"])

    def measure(i, key):
        case, path = files[key]
        modes = list(programs)
        if case["expected"] == "unsat":
            modes += ["control-proof", "both-proof", "blocks-proof"]
        samples = {}
        for name in modes[i:] + modes[:i]:
            samples[name] = trial(programs[name.split("-")[0]], path, case["expected"],
                                  name.endswith("-proof"))
        return key, {n: samples[n] for n in modes}

    os.environ["BSAT_TRACE_MEMORY"] = "1"
    rows = dict(parallel(keys, measure))
    save(output, header, rows=rows)
    for name in (*VARIANTS, "control-proof", "both-proof", "blocks-proof"):
        print(name, Counter(row[name]["outcome"] for row in rows.values() if name in row))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        run(args.output, Path(tmp))
