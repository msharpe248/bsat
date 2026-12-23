"""Attribute newly emitted variables and clauses to each internal operation."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile

from ablate import build
from fetch import CACHE, HERE, digest
from holdout import inputs, require
from holdout_run import SOLVER, parallel, save
from memory_study import SCORES, selection
from run import BACKEND, LOGIC, MEMORY, execute, source_digest


def instrument(source):
    # Count a shared gate once, at the term that actually emitted it.
    edits = [
        ("    f->variables = 1;", """    size_t terms[DIVREM + 1] = {0}, vars[DIVREM + 1] = {0}, rows[DIVREM + 1] = {0};
    f->variables = 1;"""),
        ("        if (!encode(f, ctx->terms[i])) goto failed;", """        size_t start = f->count;
        int previous = f->variables;
        if (!encode(f, ctx->terms[i])) goto failed;
        bl_op op = ctx->terms[i]->op;
        terms[op]++;
        vars[op] += f->variables - previous;
        rows[op] += f->count - start;"""),
        ("    int query = wires(f, root)[0];\n    if (f->cache", r"""    if (getenv("BSAT_COUNT_OPERATORS"))
        for (int j = 0; j <= DIVREM; ++j)
            if (terms[j]) fprintf(stderr, "%d %zu %zu %zu\n", j, terms[j], vars[j], rows[j]);
    int query = wires(f, root)[0];
    if (f->cache""")]
    for site, replacement in edits:
        require(source.count(site) == 1, f"review operator measurement at {site}")
        source = source.replace(site, replacement)
    return source


def operators():
    header = (LOGIC / "src/internal.h").read_text()
    names = re.search(r"typedef enum \{([A-Z_,\s]+)\} bl_op;", header)
    require(names, "review operation names")
    return [item.strip() for item in names[1].split(",")]


def run(output, tmp):
    require(not output.exists(), "choose a new output path")
    files = {case["sha256"]: path for case, path in inputs()}
    subprocess.run(["cc", "-std=c11", "-O2", HERE / "measure.c", "-o", CACHE / "measure"], check=True)
    probe = build(tmp, "operators", instrument((LOGIC / "src/lower.c").read_text()))
    names = operators()
    os.environ["BSAT_COUNT_OPERATORS"] = "1"

    def measure(i, key):
        args = ["--simplify", "--cnf-stats", files[key]]
        m, out, err, late = execute([probe, *args], timeout=5)
        stats = re.fullmatch(rb"variables (\d+) clauses (\d+)", out)
        require(stats and not late and not m["exit"], key)
        normal, plain, diagnostic, late = execute([SOLVER, *args], timeout=5)
        require(not late and not normal["exit"] and not diagnostic and out == plain, key)
        by_op = {}
        for line in err.splitlines():
            index, terms, variables, clauses = map(int, line.split())
            by_op[names[index]] = [terms, variables, clauses]
        variables, clauses = map(int, stats.groups())
        other = [variables - sum(a[1] for a in by_op.values()),
                 clauses - sum(a[2] for a in by_op.values())]
        require(other[0] >= 1 and other[1] >= 2, "query overhead")
        return key, dict(variables=variables, clauses=clauses, operators=by_op, overhead=other)

    header = dict(sources=source_digest(), runner=digest(Path(__file__)), binary=digest(SOLVER),
                  backend=digest(BACKEND / "bin/libbsat_logic.so"), probe=digest(probe),
                  scores=[digest(p) for p in SCORES], address_space=MEMORY,
                  fields=["terms", "variables", "clauses"], limit_s=5)
    rows = dict(parallel(selection(), measure))
    save(output, header, rows=rows)
    for key, row in rows.items():
        leading = sorted(row["operators"].items(), key=lambda pair: -pair[1][2])
        print(key[:8], row["clauses"], [(n, round(x[2]*100/row["clauses"], 1)) for n, x in leading[:3]])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    with tempfile.TemporaryDirectory() as folder:
        run(parser.parse_args().output, Path(folder))
