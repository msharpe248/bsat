"""Attribute generated clauses to the word operation that first emitted them."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import subprocess
import tempfile

from fetch import digest
from float_study import selection
from holdout import ROOT, require
from holdout_run import save
from run import LOGIC, source_digest

TRACE = """
        size_t start = f->count;
        if (!encode(f, t)) goto failed;
        const char *group;
        switch (t->op) {
        case DIVREM: group = "divide"; break;
        case MUL: group = "multiply"; break;
        case ADD: case SUB: case BVNEG: group = "add"; break;
        case SHL: case LSHR: case ASHR: group = "shift"; break;
        case EQ: case SLT: case ULT: group = "compare"; break;
        default: group = "other";
        }
        fprintf(stderr, "%s %zu\\n", group, f->count - start);"""


def build(root, folder):
    logic = root / "logic"
    backend = root / "competition/c"
    release = logic / "build/release"
    source = (logic / "src/lower.c").read_text()
    anchor = "        if (!encode(f, t)) goto failed;"
    require(source.count(anchor) == 1, "check trace location")
    lower = folder / "trace.c"
    lower.write_text("#include <stdio.h>\n" + source.replace(anchor, TRACE))
    exe = folder / "trace"
    subprocess.run(["cc", "-std=c11", "-O2", "-I", logic / "include", "-I", logic / "src",
                    "-I", backend / "include", lower, *sorted((release / "smt").glob("*.o")),
                    release / "libbsat_logic.a", "-L", backend / "bin", "-lbsat_logic",
                    "-Wl,-rpath," + str(backend / "bin"), "-lm", "-pthread", "-o", exe], check=True)
    return exe


def inspect(exe, path):
    p = subprocess.run([exe, "--simplify", "--cnf-stats", path], check=True, capture_output=True,
                       text=True, timeout=15)
    totals = Counter()
    for line in p.stderr.splitlines():
        op, count = line.split()
        totals[op] += int(count)
    m = re.fullmatch(r"variables (\d+) clauses (\d+)", p.stdout.strip())
    totals["other"] += int(m[2]) - sum(totals.values())
    return dict(variables=int(m[1]), clauses=int(m[2]), costs=dict(totals))


def run(previous, output):
    roots = {"columns": previous.resolve(), "candidate": LOGIC.parent}
    header = dict(sources={n: source_digest(root) for n, root in roots.items()},
                  runner=digest(Path(__file__)))
    rows = {k: {} for k, (group, _) in selection().items() if group == "profile"}
    for name, root in roots.items():
        with tempfile.TemporaryDirectory() as tmp:
            exe = build(root, Path(tmp))
            for key, row in rows.items():
                path = ROOT / (key + ".smt2")
                require(digest(path) == key, key)
                row[name] = inspect(exe, path)
    save(output, header, rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    run(args.previous, args.output)
