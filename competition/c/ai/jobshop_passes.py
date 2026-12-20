"""Profile periodic simplification on three previously verified job-shop refutations."""
import csv
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from compiler_build import unpack
from study import JOBSHOP, ROOT, archive_cases, digest
from validate import checker_verified


def measure(root, solver, checker):
    cases = archive_cases(ROOT, "jobshop", JOBSHOP)
    with tempfile.TemporaryDirectory() as tmp:
        path, proof = Path(tmp)/"input.cnf", Path(tmp)/"proof.drat"
        for i in (4, 6, 7):
            unpack(root/"jobshop", cases[i], path)
            for mode in ("work", "deferred"):
                proof.unlink(missing_ok=True)
                run = subprocess.run([solver, "--stats", "--accounting", "--binary-proof", "--proof",
                                      proof, "--seed=1553", f"--{mode}-preprocess", path],
                                     capture_output=True, text=True, timeout=120)
                if run.returncode != 20 or not checker_verified(subprocess.run(
                        [checker, path, proof], capture_output=True, text=True, timeout=180)):
                    raise ValueError(("unverified refutation", i, mode))
                final = run.stdout.split("c Accounting checkpoint: final")[-1]
                times = dict(re.findall(r"^c Inclusive phase (simplify|search|periodic_\w+): ([0-9.]+) seconds",
                                        final, re.M))
                if "periodic_vivify" not in times or float(times["simplify"]) <= 0:
                    raise ValueError(("missing periodic timers", i, mode))
                yield dict(project=i, mode=mode, seed=1553, proof_sha256=digest(proof), **times)


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit("usage: jobshop_passes.py PACK_DIR SOLVER CHECKER")
    rows = list(measure(*map(Path, sys.argv[1:])))
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
