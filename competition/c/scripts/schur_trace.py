"""Replay the last reset in the winning Schur trace using a temporary Kissat build."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import lzma
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from propagation import load_case
from suite_runner import verify_model_streaming

# Rephase schedule indices for the supplied Kissat 4.0.4 release.
VARIANTS = {"original": 5, "inverted": 2, "best": 0, "walk": 1}


def reflected(cnf, model):
    # Independent check on wide 38. Positive clauses 0..3 overlap.
    # Each negative triple connects three options of the same color.
    clauses = [list(map(int, line.split()[:-1])) for line in cnf.read_text().splitlines()
               if line and line[0] not in "cp"]
    rows = [c for c in clauses if all(x > 0 for x in c)]
    parent = {v: v for row in rows for v in row}

    def color(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for c in clauses:
        if len(c) == 3 and max(c) < 0:
            a, b, d = map(lambda x: color(-x), c)
            parent[a] = parent[b] = d
    true = {int(x) for line in model.splitlines() for x in line.split()[1:]}
    colors = [{color(v) for v in row if v in true} for row in rows]
    if len(rows) != 159 or any(len(s) != 1 for s in colors[4:]):
        raise ValueError("unexpected row structure")
    return sum(colors[i] == colors[157-i] for i in range(4, 79))


def collect(root, source):
    if (source/"VERSION").read_text().strip() != "4.0.4":
        raise ValueError("use Kissat 4.0.4")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        tree = work/"kissat"
        shutil.copytree(source, tree, ignore=shutil.ignore_patterns(".git", "build", "makefile"))
        src = tree/"src/rephase.c"
        old = "rephase_schedule[select](solver)"
        code = src.read_text()
        if code.count(old) != 1:
            raise ValueError("unexpected rephase implementation")
        # Change only the dispatch at the eighteenth call. The control
        # explicitly chooses the ordinary sixth entry in the cycle.
        new = ('rephase_schedule[count == 18 && getenv("BSAT_RESET") ? '
               '(unsigned) atoi(getenv("BSAT_RESET")) % size_rephase_schedule : select](solver)')
        src.write_text("#include <stdlib.h>\n" + code.replace(old, new))
        for cmd in (["./configure"], ["make", "-sj4"]):
            subprocess.run(cmd, cwd=tree, check=True, stdout=subprocess.DEVNULL)
        exe = tree/"build/kissat"
        digest = sha256(exe.read_bytes()).hexdigest()
        cnf = work/"input.cnf"
        cnf.write_bytes(lzma.decompress(load_case("wide", 38, root)))

        def run(mode):
            p = subprocess.run([exe, "-s", "-v", "--seed=1829", "--conflicts=600000",
                                cnf, work/(mode+".drat")], text=True, capture_output=True,
                               env=dict(os.environ, BSAT_RESET=str(VARIANTS[mode])), timeout=240)
            if p.returncode not in (0, 10) or p.stderr:
                raise ValueError((mode, p.returncode, p.stderr))
            if p.returncode and not verify_model_streaming(cnf, p.stdout)[0]:
                raise ValueError(("bad model", mode))
            model = "\n".join(re.findall("^v .*", p.stdout, re.M))
            resets = [[line[2], int(line.split()[9])] for line in p.stdout.splitlines()
                      if re.match(r"^c [BWIO] +[0-9]", line)]
            conflicts = int(re.search(r"^c conflicts: +(\d+)", p.stdout, re.M)[1])
            return dict(mode=mode, solver=digest, status=p.returncode, conflicts=conflicts,
                        resets=resets, model=sha256(model.encode()).hexdigest(),
                        matches=reflected(cnf, model) if p.returncode else None)

        with ThreadPoolExecutor(4) as pool:
            return list(pool.map(run, VARIANTS))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    print(json.dumps(collect(args.root, args.source), indent=2))
