"""Check policy transfer to new indices from the ten training families."""
from collections import Counter
import gzip
import json
import multiprocessing
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile

from collect import SOLVER
from corpus import check_model, dimacs
from general_corpus import FAMILIES, COUNT, formula
from general_policy import reward

sys.path.insert(0, str(SOLVER.parents[1]/"tests"))
from validate import checker_verified

MODES = ("default", "general", "general-hybrid")


def validate(key):
    family, index = key
    n, clauses = formula(family, index)
    results = {}
    with tempfile.TemporaryDirectory() as tmp:
        path, proof = Path(tmp)/"input.cnf", Path(tmp)/"proof"
        path.write_text(dimacs(n, clauses))
        known = 0
        order = list(MODES)
        random.Random(index).shuffle(order)
        for mode in order:
            proof.unlink(missing_ok=True)
            p = subprocess.run([SOLVER, "--profile", mode, "-c", "1500", "--seed=13", "--stats",
                                "--binary-proof", "--proof", proof, path],
                               capture_output=True, text=True, timeout=30)
            status = p.returncode
            if status == 10:
                check_model(n, clauses, p.stdout)
            elif status == 20:
                checked = subprocess.run([SOLVER.parents[1]/"checker", path, proof],
                                         capture_output=True, text=True, timeout=60)
                if not checker_verified(checked):
                    raise ValueError((key, mode, checked.stdout[-300:]))
            elif status or "s UNKNOWN" not in p.stdout:
                raise ValueError((key, mode, p.stderr))
            if status and known and known != status:
                raise ValueError(key)
            known = status or known
            stats = {k: int(v) for k, v in re.findall(r"^c (\w+) +: (\d+)", p.stdout, re.M)}
            work = stats["Propagations"] + 5*stats["Decisions"] + 20*stats["Conflicts"]
            counts = next((s.split(":", 1)[1].split() for s in p.stdout.splitlines()
                           if s.startswith("c General advice ")), ["0"]*10)
            results[mode] = [status, work, *map(int, counts[:8:2]), float(counts[8])]
    return family, index, results


def run(out):
    totals = {m: Counter() for m in MODES}
    keys = [(f, i) for i in range(9500, COUNT) for f in FAMILIES]
    with multiprocessing.Pool(10) as pool, gzip.open(out/"validation.gz", "wt") as fp:
        for family, index, results in pool.imap(validate, keys, chunksize=4):
            print(json.dumps([family, index, results]), file=fp)
            for m, row in results.items():
                totals[m].update([str(row[0])])
                totals[m].update(dict(scored=int(row[2]>0), active=int(any(row[3:6])),
                                      reward=reward(results["default"][:2], row[:2])))
    print(json.dumps(totals, indent=2))


if __name__ == "__main__":
    run(Path(sys.argv[1]))
