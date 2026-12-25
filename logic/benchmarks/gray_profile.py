"""Measure inclusive SAT pass times and option sensitivity on retired Gray queries."""
import argparse
from pathlib import Path
import platform
import re
import subprocess
import tempfile

from fetch import digest
from holdout import require
from holdout4 import ROOT
from holdout_run import CORES, parallel, save
from release import FOURTH, files
from run import BACKEND, LOGIC, source_digest
import timed

BASE = "025ec33e614909a1838c249b53ea1fe85b9ed1f9b19eaff55254696f6c07aff1"
OPTIONS = {"ordinary": "", "no_probe": "o.probing=false;", "no_bve": "o.var_elim=false;",
           "no_subsume": "o.subsumption=false;", "no_congruence": "o.no_congruence=true;",
           "no_gauss": "o.no_gauss=true;", "no_symmetry": "o.sym=false;"}


def instrument(folder):
    # Relink the unmodified release objects with one private API wrapper.
    # Nothing in the shared library or production CLI changes.
    src = (BACKEND / "src/bsat.c").read_text()
    options = ["    o.accounting=true;", '    const char *mode = getenv("BSAT_PROFILE_OPTION");',
               "    if (!mode) abort();", "    switch (atoi(mode)) {"]
    options += [f"    case {i}: {code} break;" for i, code in enumerate(OPTIONS.values())]
    options.append("    default: abort(); }")
    for site, code in [("    o.quiet=true;", "\n".join(options)),
                       ("    bool searched=s->core->stats.start_time>=start;", "    solver_print_accounting(s->core);")]:
        require(src.count(site) == 1, site)
        src = src.replace(site, code + "\n" + site)
    wrapper = folder / "profile.c"
    wrapper.write_text(src)
    objects = sorted(p for p in (BACKEND / "build/lib-logic").glob("*.o") if p.name != "bsat.o")
    release = LOGIC / "build/release"
    exe = folder / "profile"
    subprocess.run(["cc", "-O3", "-std=c11", "-D_POSIX_C_SOURCE=200809L", "-DNDEBUG", "-I", BACKEND / "src",
                    "-I", BACKEND / "include", wrapper, *objects, *sorted((release / "smt").glob("*.o")),
                    release / "libbsat_logic.a", "-lm", "-pthread", "-o", exe], check=True)
    return exe


def measure(output):
    require(source_digest() == BASE and not output.exists(), "use lesson 59 sources and a new output")
    items = [r for r in files(FOURTH) if r["family"] == "Gray"]
    timed.setup(False)
    with tempfile.TemporaryDirectory() as tmp:
        exe = instrument(Path(tmp))

        def inspect(i, item):
            key = item["sha256"]
            path = ROOT / (key + ".smt2")
            require(digest(path) == key, key)
            trials = {}
            modes = list(OPTIONS)
            start = i % len(modes)
            for mode in modes[start:] + modes[:start]:
                argv = ["/usr/bin/env", f"BSAT_PROFILE_OPTION={modes.index(mode)}", exe, "--simplify", "--profile", path]
                metrics, out, err, late = timed.linux(argv, 10)
                phases = {k.decode(): [float(t), int(n)] for k, t, n in re.findall(
                    rb"^c Inclusive phase (\w+): ([\d.]+) seconds, (\d+) calls$", out, re.M) if int(n)}
                m = re.fullmatch(rb"search ([\d.]+) conflicts (\d+) decisions (\d+) propagations (\d+)", err)
                require(not late and not metrics["exit"] and m and phases and
                        out.splitlines()[-1] == item["expected"].encode(), (key, mode, out[-200:], err[:200]))
                trials[mode] = dict(reply=item["expected"], solve_s=float(m[1]), conflicts=int(m[2]),
                                    decisions=int(m[3]), propagations=int(m[4]), phases=phases)
            return key, trials

        header = dict(host=platform.node().split(".")[0], sources=BASE, manifest=FOURTH["manifest"],
                      runner=digest(Path(__file__)), probe=digest(exe), cores=CORES, options=OPTIONS)
        save(output, header, rows=dict(parallel(items, inspect)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    measure(parser.parse_args().output)
