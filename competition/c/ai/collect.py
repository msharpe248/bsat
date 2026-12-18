import concurrent.futures
import json
import re
import subprocess
import tempfile
from pathlib import Path

from corpus import TRAIN, check_model, dimacs, generate

ARMS = ("competition", "structured", "coloring", "scheduling", "random")
SOLVER = Path(__file__).resolve().parents[1] / "bin" / "bsat"


def run(path, n, clauses, profile, trace):
    args = [SOLVER, "--profile", profile, "--stats", "-c", "4000"]
    if trace:
        args.extend(["--training-trace", "--reduce-interval", "100", "--preprocess-budget", "0"])
    p = subprocess.run([*args, path], text=True, capture_output=True, timeout=30)
    if p.returncode not in (0, 10, 20):
        raise RuntimeError(p.stderr or p.stdout)
    stats = {k: int(v) for k, v in re.findall(r"^c (\w+) +: (\d+)", p.stdout, re.M)}
    cost = stats["Propagations"] + 5 * stats["Decisions"] + 20 * stats["Conflicts"]
    row = dict(status=p.returncode, work=cost)
    if p.returncode == 10:
        row["phase"] = check_model(n, clauses, p.stdout)
    if trace:
        row["samples"] = []
        for line in p.stdout.splitlines():
            if line.startswith(("c features ", "c activity ", "c sample ")):
                _, name, *data = line.split()
                values = [float(x) for x in data]
                if name == "sample":
                    row["samples"].append(values)
                else:
                    row[name] = values
    return row


def example(key):
    family, index, task = key
    n, clauses = generate(family, index)
    with tempfile.NamedTemporaryFile(mode="w", suffix=".cnf") as file:
        file.write(dimacs(n, clauses))
        file.flush()
        trace = run(file.name, n, clauses, "scheduling", True)
        if task == "selector":
            runs = [run(file.name, n, clauses, arm, False) for arm in ARMS]
            if len({r["status"] for r in [trace, *runs]} - {0}) > 1:
                raise ValueError("disagreeing solvers")
            trace["runs"] = [[r["status"], r["work"]] for r in runs]
            trace.pop("activity")
        else:
            trace.pop("samples")
        return dict(family=family, index=index, **trace)


def collect(task):
    keys = [(f, i, task) for i in range(180) for f in TRAIN
            if f not in ("queens", "latin") or (task == "selector" and i < 60)]
    path = Path("scratch") / (task + ".jsonl")
    with concurrent.futures.ThreadPoolExecutor(6) as pool, path.with_suffix(".tmp").open("w") as fp:
        for i, row in enumerate(pool.map(example, keys)):
            print(json.dumps(row), file=fp)
            if i % 100 == 0:
                print("examples", i)
    path.with_suffix(".tmp").replace(path)
    print("completed", len(keys), task)
