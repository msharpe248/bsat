"""Time complete Calysto queries by phase in a private build and replay every SAT model."""
import argparse
from pathlib import Path
import platform
import re
import subprocess
import tempfile

from calysto_study import cases
from fetch import digest
from holdout import require
from holdout3 import ROOT
from holdout_run import CORES, parallel, save
from run import LOGIC, BACKEND, source_digest
import timed

BASE = "38d9828946f7e79a7699d17e7aabcd36243ca1c82987ba21e7d12e059b5e6b93"


def instrument(folder):
    release = LOGIC / "build/release"
    main = (LOGIC / "src/smt/main.c").read_text()
    bridge = (LOGIC / "src/solve.c").read_text()
    prefix = '#include <time.h>\n#include <stdio.h>\n'
    ticks = [
        ('    if (!bl_lower(ctx, root, &f)) {', '    clock_t lower = clock();'),
        ('    count = f.count;', '    clock_t lowered = clock();'),
        ('    for (size_t i = start; i < count; ++i) {', '    clock_t submit = clock();'),
        ('    if (incremental && f.variables > ctx->introduced) {', '    clock_t submitted = clock();'),
        ('    int status = incremental ? bsat_solve', '    clock_t solve = clock();'),
        ('    bsat_stats_v1 stats;', '    clock_t solved = clock();'),
        ('    bsat_destroy(solver);\n    bl_release(&f);', r'''    fprintf(stderr, "phase %ld %ld %ld %ld %ld %ld %d %zu\n",
            (long)lower, (long)(lowered-lower), (long)(submitted-submit), (long)(solved-solve),
            (long)(clock()-solved), (long)CLOCKS_PER_SEC, f.variables, count);''')]
    for site, code in ticks:
        require(bridge.count(site) == 1, site)
        bridge = bridge.replace(site, code + "\n" + site)
    site = '    if (is(head, "get-value")) return model_request(s, head, arg);'
    require(main.count(site) == 1, "get-value")
    main = main.replace(site, r'''    if (is(head, "get-value")) {
        clock_t t = clock();
        bool ok = model_request(s, head, arg);
        fflush(stdout);
        fprintf(stderr, "output %ld\n", (long)(clock()-t));
        return ok;
    }''')
    (folder / "main.c").write_text(prefix + main)
    (folder / "solve.c").write_text(prefix + bridge)
    binary = folder / "profile"
    version = (BACKEND / "VERSION").read_text().strip()
    objs = sorted(p for p in (release / "smt").glob("*.o") if p.name != "main.o")
    subprocess.run(["cc", "-std=c11", "-O2", f'-DBSAT_VERSION_STRING="{version}"',
                    "-I", LOGIC / "src/smt", "-I", LOGIC / "src",
                    "-I", LOGIC / "include", "-I", BACKEND / "include", folder / "main.c", folder / "solve.c",
                    *objs, release / "libbsat_logic.a", "-L", BACKEND / "bin", "-lbsat_logic",
                    f"-Wl,-rpath,{BACKEND / 'bin'}", "-lm", "-pthread", "-o", binary], check=True)
    return binary


def profile(path):
    commands = timed.setup(False)
    with tempfile.TemporaryDirectory() as tmp:
        exe = instrument(Path(tmp))
        commands["probe"] = [exe, "--simplify", "--profile"]
        header = dict(host=platform.node().split(".")[0], cores=CORES, sources=source_digest(),
                      runner=digest(Path(__file__)), backend=digest(BACKEND / "bin/libbsat_logic.so"),
                      probe=digest(exe), checker=digest(commands["z3"][0]), wall_s=10)
        items = cases()
        rows = {c["sha256"]: [] for c in items}

        def trial(i, item):
            def measure(argv, limit):
                if argv[0] != exe:
                    return timed.linux(argv, limit)
                stats, out, err, late = timed.linux(argv, header["wall_s"])
                m = re.fullmatch(rb"phase (\d+) (\d+) (\d+) (\d+) (\d+) (\d+) (\d+) (\d+)\n"
                                 rb"search [\d.]+ conflicts (\d+) decisions (\d+) propagations (\d+)"
                                 rb"(?:\noutput (\d+))?", err)
                require(m and not late and not stats["exit"], (stats, err[:300]))
                vals = list(map(int, m.groups(b"0")))
                names = ("frontend_s", "lower_s", "submit_s", "solve_s", "replay_s", "output_s")
                stats.update({k: v / vals[5] for k, v in zip(names, vals[:5] + vals[-1:])})
                stats.update(zip(("variables", "clauses", "conflicts", "decisions", "propagations"), vals[6:11]))
                return stats, out, b"", late

            row = timed.run_case(item, ["probe"], commands, measure, ROOT)
            require(row["runs"]["probe"]["outcome"] == "match", item["path"])
            return row

        require(not path.exists(), "choose a new report")
        for _ in range(3):
            for trials, result in zip(rows.values(), parallel(items, trial)):
                trials.append(result)
        save(path, header, rows=rows)
        print(header["host"], len(rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    profile(parser.parse_args().report)
