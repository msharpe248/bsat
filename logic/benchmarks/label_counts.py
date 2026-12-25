"""Count clauses emitted while encoding each divider on the retired fifth sample."""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile

from fetch import digest
from holdout import require
from holdout5 import ROOT
from holdout_run import SOLVER, save
from label_recheck import SOURCE
from release import FIFTH, files
from run import BACKEND, LOGIC, source_digest


def probe(folder):
    text = (LOGIC / "src/lower.c").read_text()
    site = "    case DIVREM: return divider(f, out, a, b, t->a->width);"
    require(text.count(site) == 1, "changed divider")
    lower = folder / "lower.c"
    lower.write_text('#include <stdio.h>\n' + text.replace(site, r'''    case DIVREM: {
        size_t before = f->count;
        if (!divider(f, out, a, b, t->a->width)) return false;
        fprintf(stderr, "%u %zu\n", t->a->width, f->count - before);
        return true;
    }'''))
    release = LOGIC / "build/release"
    exe = folder / "counts"
    subprocess.run(["cc", "-O2", "-std=c11", "-I", LOGIC / "src", "-I", LOGIC / "include",
                    lower, *sorted((release / "smt").glob("*.o")), release / "libbsat_logic.a",
                    "-L", BACKEND / "bin", "-lbsat_logic", f"-Wl,-rpath,{BACKEND / 'bin'}",
                    "-lm", "-pthread", "-o", exe], check=True)
    return exe


def measure(output):
    require(source_digest() == SOURCE and not output.exists(), "build or output")
    rows = {}
    with tempfile.TemporaryDirectory() as tmp:
        exe = probe(Path(tmp))
        for case in files(FIFTH):
            key = case["sha256"]
            path = ROOT / (key + ".smt2")
            require(digest(path) == key, "changed input")
            flags = ["--simplify", "--expand-let-names", "--cnf-stats", path]
            p = subprocess.run([exe, *flags], capture_output=True, check=True, timeout=20)
            m = re.fullmatch(rb"variables (\d+) clauses (\d+)\n", p.stdout)
            require(m and subprocess.check_output([SOLVER, *flags], timeout=20) == p.stdout, key)
            dividers = [list(map(int, line.split())) for line in p.stderr.splitlines()]
            rows[key] = dict(variables=int(m[1]), clauses=int(m[2]), dividers=dividers)
    save(output, dict(sources=SOURCE, runner=digest(Path(__file__)), manifest=FIFTH["manifest"],
                      fields=["operand_width", "clauses"]), rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    measure(parser.parse_args().output)
