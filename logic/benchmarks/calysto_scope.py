"""Locate every input eligible for direct equations and compare CNF sizes."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import subprocess
import tempfile

import external
import fetch
from fetch import digest
import holdout
from holdout import require
import holdout2
import holdout3
from holdout_run import SOLVER, save
from mask_profile import compile_probe
from release import THIRD, files
from run import LOGIC, source_digest


def suites():
    yield "dev", list(fetch.cases())
    yield "external", list(external.inputs())
    yield "holdout-1", list(holdout.inputs())
    for group, module, items in [("holdout-2", holdout2, files()), ("holdout-3", holdout3, files(THIRD))]:
        yield group, [(item, module.ROOT / (item["sha256"] + ".smt2")) for item in items]


def probe(folder):
    # Link the instrumented lower.c first so the archive supplies only
    # terms and solve. Stop before constructing any gates.
    text = (LOGIC / "src/lower.c").read_text()
    site = "    if (f->reduce_words) {\n        if (top_test) path_facts"
    require(text.count(site) == 1, "decision point moved")
    return compile_probe(folder, text.replace(site, '    puts(f->direct_equations ? "yes" : "no"); exit(0);\n' + site))


def measure(control, output):
    require(source_digest(control) == THIRD["sources"] and not output.exists(), "control or output")
    baseline = control / "logic/build/release/bsat-smt"
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(3) as pool:
        binary = probe(Path(tmp))

        def inspect(pair):
            item, path = pair
            require(digest(path) == item["sha256"], path)

            def stats(exe):
                run = subprocess.run([exe, "--simplify", "--cnf-stats", path], timeout=30, capture_output=True)
                if run.returncode == 1 and not run.stdout and run.stderr:
                    return run.stderr
                require(not run.returncode and not run.stderr, (path, run.stderr[:160]))
                return run.stdout.strip()

            decision = stats(binary)
            if decision not in (b"yes", b"no"):
                require(path.parent == external.ROOT and decision == stats(baseline) == stats(SOLVER),
                        (path, decision[:120]))
                return "same diagnostic"
            if decision == b"no":
                return None
            sizes = []
            for solver in (baseline, SOLVER):
                match = re.fullmatch(rb"variables (\d+) clauses (\d+)", stats(solver))
                require(match, path)
                sizes.append([int(n) for n in match.groups()])
            return sizes

        header = dict(runner=digest(Path(__file__)), sources=source_digest(), control=source_digest(control),
                      before=digest(baseline), after=digest(SOLVER), probe=digest(binary))
        reports = {}
        for name, items in suites():
            reports[name] = {item["sha256"]: sizes for (item, _), sizes in zip(items, pool.map(inspect, items))}
            print(name, Counter(v is not None for v in reports[name].values()), flush=True)
        save(output, header, **reports)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("control", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    measure(args.control, args.output)
