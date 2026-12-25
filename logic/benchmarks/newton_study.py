"""Measure changes to individual arithmetic choices in a private lesson 33 build."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from fetch import CACHE, HERE, digest
from float_study import profile, SEARCH_MS, DEADLINE
from holdout import MANIFEST, ROOT, require
from holdout_run import CORES, SOLVER, parallel, save
from run import BACKEND, LOGIC, MEMORY, source_digest

NAMES = ("newton.7.1.i", "newton.8.1.i", "sine.3.0.i", "sine.5.0.i",
         "e3.c", "newton.6.2.i", "div2.c.20", "square.2.0.i", "sin2.c.2")


def selection():
    files = {Path(c["path"]).stem: c for c in json.loads(MANIFEST.read_text())["files"]
             if c["family"] == "float"}
    return [files[n] for n in NAMES]


def replace(s, old, new):
    require(s.count(old) == 1, old)
    return s.replace(old, new)


def variants(lower, solve):
    yield "source_order", replace(lower, "== CONSTANT || padded)", "== CONSTANT)"), solve
    yield "product_mux", replace(lower, "else if (padded) carry = majority(f, prior, bit, carry);", ""), solve
    yield "divider_mux", replace(lower, "width < n ? majority(f, bit, -b[i], carry) : ", ""), solve
    # Preserve the carry choice and the number of narrow operations counted
    # for the SAT policy, changing only the width of the restoring divider.
    wide = replace(lower, "width < n ? majority(f, bit,", "shortened ? majority(f, bit,")
    wide = replace(wide, "if (width < n) ++f->narrow;",
                   "bool shortened = width < n; if (shortened) ++f->narrow; width = n;")
    yield "full_width", wide, solve
    yield "inprocess", lower, replace(solve, "f.narrow >= 3 && f.count >= 65536", "false")


def build(folder, name, lower, solve):
    src = [folder / (name + suffix) for suffix in ("-lower.c", "-solve.c")]
    for path, code in zip(src, (lower, solve)):
        path.write_text(code)
    exe = folder / name
    release = LOGIC / "build/release"
    subprocess.run(["cc", "-std=c11", "-O2", "-I", LOGIC / "src", "-I", LOGIC / "include",
                    "-I", BACKEND / "include", *src, *sorted((release / "smt").glob("*.o")),
                    release / "libbsat_logic.a", "-L", BACKEND / "bin", "-lbsat_logic",
                    "-Wl,-rpath," + str(BACKEND / "bin"), "-lm", "-pthread", "-o", exe], check=True)
    return exe


def run(folder, output):
    require(not output.exists(), "choose a new output")
    CACHE.mkdir(exist_ok=True, parents=True)
    subprocess.run(["cc", "-std=c11", "-O2", HERE / "measure.c", "-o", CACHE / "measure"], check=True)
    programs = {"original": SOLVER}
    for name, lower, solve in variants(*[(LOGIC / "src" / n).read_text() for n in ("lower.c", "solve.c")]):
        programs[name] = build(folder, name, lower, solve)
    header = dict(sources=source_digest(), runner=digest(Path(__file__)), manifest=digest(MANIFEST),
                  backend=digest(BACKEND / "bin/libbsat_logic.so"), cores=CORES, address_space=MEMORY,
                  search_ms=SEARCH_MS, deadline_s=DEADLINE, binaries={n: digest(p) for n, p in programs.items()})

    def compare(i, case):
        key = case["sha256"]
        path = ROOT / (key + ".smt2")
        require(digest(path) == key, key)
        order = list(programs)
        start = i % len(order)
        row = {n: profile([programs[n], "--simplify"], path, case["expected"])
               for n in order[start:] + order[:start]}
        print(NAMES[i], {n: round(row[n]["wall_s"], 3) if row[n]["outcome"] == "match" else None
                         for n in programs}, flush=True)
        return key, row

    save(output, header, rows=dict(parallel(selection(), compare)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp), parser.parse_args().output)
