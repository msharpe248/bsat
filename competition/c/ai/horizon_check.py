"""Independent fixed-conflict evaluation. Check certificates before recording data."""
import csv
import multiprocessing
from pathlib import Path
import random
import re
import resource
import subprocess
import sys
import tempfile

from horizon import ACTIONS, FAMILIES, FIRST, SPAN, SOLVER, dimacs, problem, validate

sys.path.insert(0, str(SOLVER.parents[1]/"tests"))
from validate import checker_verified

TEST_FAMILIES = (*FAMILIES, "nae")
MODES = ("default", "horizon", "horizon-heap")
FIELDS = ("host", "family", "index", "seed", "mode", "status", "conflicts",
          "work", "cpu", "advice", *ACTIONS)
LIMIT = FIRST+4*SPAN


def child_seconds():
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    return r.ru_utime+r.ru_stime


def trial(path, n, cnf, mode, seed, *, details=False, limit=LIMIT, checker=None):
    proof = path.with_suffix(".drat")
    proof.unlink(missing_ok=True)
    base = mode.removesuffix("-reset")
    profile = ["horizon-heap", "--heap-after", base[5:]] if base.startswith("heap@") else [base]
    if mode != base:
        profile.append("--no-reuse-trail")
    args = [SOLVER, "--profile", *profile, "--stats", f"--seed={seed}", "-c", str(limit),
            "--binary-proof", "--proof", proof, path]
    before = child_seconds()
    p = subprocess.run(args, capture_output=True, text=True, timeout=120)
    cpu = child_seconds()-before
    validate(n, cnf, p)
    if p.returncode == 20:
        check = subprocess.run([checker or SOLVER.parents[1]/"checker", path, proof],
                               capture_output=True, text=True, timeout=180)
        if not checker_verified(check):
            raise ValueError((mode, seed, check.stdout[-300:]))
    stats = {k: int(v) for k, v in re.findall(r"^c (\w+) +: (\d+)", p.stdout, re.M)}
    cost = stats["Propagations"]+5*stats["Decisions"]+20*stats["Conflicts"]
    if not p.returncode and stats["Conflicts"] < limit:
        raise ValueError((mode, "premature stop"))
    windows = [0]*4
    elapsed = 0.
    if base != "default":
        raw = next(s.split(":", 1)[1].split() for s in p.stdout.splitlines()
                   if s.startswith("c Horizon windows "))
        windows = list(map(int, raw[0:8:2]))
        elapsed = float(raw[8])
        if profile[0] == "horizon-heap" and sum(windows) != windows[1]:
            raise ValueError((mode, windows))
    extra = {}
    if details:
        for label in ("Decisions", "Propagations", "Restarts", "Learned literals", "Glue clauses"):
            match = re.search(r"^c " + label + r" +: (\d+)", p.stdout, re.M)
            if not match:
                raise ValueError((mode, label, p.stdout[-500:]))
            extra[label.lower().replace(" ", "_")] = int(match[1])
    return dict(mode=mode, seed=seed, status=p.returncode, conflicts=stats["Conflicts"], **extra,
                cpu=round(cpu, 7), work=cost, advice=elapsed, **dict(zip(ACTIONS, windows)))


def check(key, *, modes=MODES, details=False, limit=LIMIT, checker=None):
    family, index = key
    n, cnf = problem(family, index)
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"input.cnf"
        path.write_text(dimacs(n, cnf))
        for seed in (1, 13):
            order = random.Random(f"{family}/{index}/{seed}").sample(modes, len(modes))
            for mode in order:
                result = trial(path, n, cnf, mode, seed, details=details, limit=limit, checker=checker)
                rows.append(dict(family=family, index=index, **result))
    if len({row["status"] for row in rows if row["status"]}) > 1:
        raise ValueError((family, index, "disagreement"))
    return rows


def evaluate(host, run):
    offset = int(host == "ai02")
    keys = [(f, i) for i in range(10000+offset, 10080, 2) for f in TEST_FAMILIES]
    with multiprocessing.Pool(10 if offset else 8) as pool, (run/"results.csv").open("x") as fp:
        writer = csv.DictWriter(fp, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        for i, rows in enumerate(pool.imap(check, keys), 1):
            writer.writerows(dict(host=host, **r) for r in rows)
            if i % 20 == 0:
                fp.flush()
                print(i, "of", len(keys))


if __name__ == "__main__":
    evaluate(sys.argv[1], Path(sys.argv[2]))
