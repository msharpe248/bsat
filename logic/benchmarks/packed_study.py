"""Check packed arithmetic and trace how unrolled logical shifts lose their top bit."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import tempfile

from ablate import build
from fetch import digest
from gate_study import PROFILE
from holdout import inputs, require
from holdout_run import CORES, SOLVER, parallel, save
from holdout_verify import CHECKER, proof, setup, timed
from ripple_study import CERTIFICATE, DEADLINE, SEARCH_MS
from run import BACKEND, LOGIC, MEMORY, classify, source_digest

# Count a test x - ((y << 1) >> 1) = 0 only when the low wires agree
# and the other top bit is zero. No name or benchmark ID is involved.
TRACE = r"""
                if (getenv("BL_TRACE_SHIFT") && y->op == LSHR && y->a->op == SHL &&
                    literal_word(y->b, 1) && literal_word(y->a->b, 1)) {
                    unsigned top = x->width - 1;
                    int shared = b[top] == -1 && !memcmp(a, b, top * sizeof(int));
                    fprintf(stderr, "shift %u %d\n", x->width, shared);
                }
"""


def group(c):
    name = Path(c["path"]).stem
    if c["family"] == "log-slicing" and name.startswith(("bvmul_", "bvudiv_", "bvurem_", "bvsrem_")):
        return "packed"
    if name.startswith(("SRL-SAFE-", "SRLI-SAFE-", "maxxormaxorand")):
        return "search"


def run(previous, scores, output, tmp):
    baseline = json.loads(scores.read_text())
    backend = digest(BACKEND / "bin/libbsat_logic.so")
    require(not output.exists() and digest(previous) == baseline["binary"]
            and backend == baseline["backend"], "check control and output")
    setup()
    src = (LOGIC / "src/lower.c").read_text()
    guard = "f->reduce_words = choices && carries && variables > SMALL_CACHE;"
    site = "                b = wires(f, y);"
    require(src.count(guard) == src.count(site) == 1, "review sites")
    expanded = src.replace(guard, "f->reduce_words = choices && carries;")
    commands = {"before": previous.resolve(), "after": SOLVER, "expanded": build(tmp, "expanded", expanded)}
    trace = build(tmp, "trace", expanded.replace(site, site + TRACE))
    files = {c["sha256"]: (group(c), p) for c, p in inputs() if group(c) and c["expected"] == "unsat"}
    require(Counter(g for g, _ in files.values()) == {"packed": 6, "search": 29}, "review sample")
    header = dict(sources=source_digest(), before=digest(scores), runner=digest(Path(__file__)),
                  backend=backend, binaries={k: digest(v) for k, v in commands.items()}, cores=CORES,
                  checker=digest(CHECKER), address_space=MEMORY, search_ms=SEARCH_MS,
                  deadline_s=DEADLINE, proof_s=CERTIFICATE, trace=digest(trace))

    def measure(i, key):
        category, path = files[key]
        names = ["before", "after"] if category == "packed" else ["after", "expanded"]
        row = {}
        for name in names[::(-1 if i % 2 else 1)]:
            argv = [commands[name], "--simplify"]
            m, out, err, late = timed([*argv, "--cnf-stats", path], DEADLINE)
            counts = re.fullmatch(rb"variables (\d+) clauses (\d+)", out)
            require(counts and not (m["exit"] or err or late), (path, name, err[:100]))
            m, out, err, late = timed([*argv, "--profile", "--sat-ms", str(SEARCH_MS), path], DEADLINE)
            result = classify(m["exit"], out, err, late, "unsat")
            p = PROFILE.fullmatch(err)
            require(result in ("match", "unknown") and p, (path, result, err[:100]))
            row[name] = dict(**m, reply=out.decode(), outcome=result, variables=int(counts[1]),
                             clauses=int(counts[2]), search_s=float(p[1]), conflicts=int(p[2]),
                             decisions=int(p[3]), propagations=int(p[4]))
        return key, row

    rows = dict(parallel(list(files), measure))

    def sample(i, key):
        _, path = files[key]
        m, out, err, late = timed([trace, "--simplify", "--cnf-stats", path], DEADLINE)
        r = rows[key]["expanded"]
        require(out.decode() == "variables %d clauses %d" % (r["variables"], r["clauses"])
                and not (m["exit"] or late), key)
        seen = err.splitlines()
        require(all(re.fullmatch(rb"shift \d+ [01]", s) for s in seen), err[:100])
        return key, [len(seen), sum(s.endswith(b" 1") for s in seen)]

    os.environ["BL_TRACE_SHIFT"] = "1"
    traces = dict(parallel([k for k, r in rows.items() if "expanded" in r], sample))
    jobs = [(k, n) for k, row in rows.items() for n, r in row.items() if r["outcome"] == "match"]

    def verify(i, job):
        key, name = job
        with tempfile.TemporaryDirectory() as folder:
            evidence = proof([commands[name], "--simplify"], files[key][1], Path(folder), timeout=CERTIFICATE)
        rows[key][name]["proof"] = evidence
        print(key[:8], name, evidence[:3])

    parallel(jobs, verify)
    save(output, header, rows=rows, traces=traces)
    require(all(rows[k][n]["proof"][0] == "drat-trim" for k, n in jobs), "unchecked proof")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("scores", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        run(args.previous, args.scores, args.output, Path(tmp))
