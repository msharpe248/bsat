"""Isolate the dot product regression without adding experimental switches to the API."""
import json
import os
from pathlib import Path
import platform
import re
import statistics
import subprocess
import sys
import tempfile

from compare import BACKEND, CACHE, HERE, LOGIC, SOLVER, execute, require, source_digest
from fetch import cases, digest
from test_mixed import main as check_mixed


def variants(source):
    # Make only temporary copies. Fail if a source change invalidates an edit.
    hit = "if (g->result) return g->result;"
    order = "if (t->a->op == CONSTANT) {"
    require(source.count(hit) == 3 and source.count(order) == 1, "review variant sites")
    source = source.replace(order, "if (t->a->op == CONSTANT || "
                            "(f->cache && !constant && t->a->id > t->b->id)) {")
    yield "all", source
    yield "without-sharing", source.replace(hit, "")
    shared, n = re.subn(r"if \(f->cache\) \{\n        if \((?:x ==|cond ==).*?\n        g = lookup",
                        "if (f->cache) {\n        g = lookup", source, flags=re.S)
    require(n == 3, "review simplification sites")
    yield "without-folding", shared


def build(folder, name, source):
    path = folder / (name + ".c")
    path.write_text(source)
    exe = folder / name
    release = LOGIC / "build/release"
    subprocess.run(["cc", "-std=c11", "-O2", "-I", LOGIC / "src", "-I", LOGIC / "include",
                    "-I", BACKEND / "include", path, *(release / "smt" / (s + ".o") for s in ("main", "compile", "names", "reader", "theory", "model")),
                    release / "libbsat_logic.a", "-L", BACKEND / "bin", "-lbsat_logic",
                    "-Wl,-rpath," + str(BACKEND / "bin"), "-lm", "-pthread", "-o", exe], check=True)
    check_mixed(exe)
    return exe


def measure(folder, output):
    os.sched_setaffinity(0, {2})
    inputs = list(cases())
    path, = [p for _, p in inputs if p.name == "dot_product.4_bit.smt2"]
    subprocess.run(["cc", "-std=c11", "-O2", HERE / "measure.c", "-o", CACHE / "measure"], check=True)
    programs = {"original": [SOLVER], "without-reordering": [SOLVER, "--simplify"]}
    for name, source in variants((LOGIC / "src/lower.c").read_text()):
        programs[name] = [build(folder, name, source), "--simplify"]
    cpu = next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
               if line.startswith("model name"))
    report = dict(input=path.name, sha256=digest(path), sources=source_digest(), cpu=cpu,
                  kernel=platform.release(), core=2, limit_s=3, script=digest(Path(__file__)), rows={})
    for name, program in programs.items():
        row, out, err, late = execute([*program, "--cnf-stats", path])
        require(not late and not row["exit"] and not err, name)
        report["rows"][name] = dict(cnf=out.decode(), runs=[])
    names = list(programs)
    for _ in names[:]:
        for name in names:
            row, out, err, late = execute([*programs[name], "--profile", path], timeout=3)
            match = re.fullmatch(rb"search ([\d.]+) conflicts (\d+) decisions (\d+) propagations (\d+)", err)
            require(not late and not row["exit"] and out == b"unsat" and match, (name, row, out, err))
            row.update(search_s=float(match[1]), conflicts=int(match[2]), decisions=int(match[3]),
                       propagations=int(match[4]), reply=out.decode())
            report["rows"][name]["runs"].append(row)
        names.append(names.pop(0))
    for name, row in report["rows"].items():
        print(name, row["cnf"], statistics.median(run["wall_s"] for run in row["runs"]),
              row["runs"][0]["conflicts"])
    output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        measure(Path(folder), Path(sys.argv[1]))
